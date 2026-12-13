from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

from store_common import (
    EXIT_ERROR,
    EXIT_LOCKED,
    EXIT_OK,
    NAME_RE,
    TASK_ID_RE,
    acquire_subproject_lock,
    atomic_write_text,
    configure_utf8_stdio,
    is_none_line,
    is_reparse_point,
    list_handoffs,
    normalize_text,
    parse_frontmatter,
    parse_sections,
    parse_verdict,
    read_text_safe,
    safe_resolve_inside,
    sha256_text,
)

REQUIRED_SECTIONS = (
    "## Сделано",
    "## Проверено",
    "## Не проверено",
    "## Отвергнутые варианты",
    "## Сверка",
    "## Открыто",
    "## Следующий шаг",
)
HANDOFF_LIMIT = 3000
FINAL_STATE = {"done": "done", "partial": "open", "blocked": "blocked"}


class Refusal(Exception):
    """Проверка не пройдена: файлы не меняются, код 1."""


def _split_fm_raw(raw_text: str) -> tuple[list[str], str]:
    norm = normalize_text(raw_text)
    lines = norm.split("\n")
    if lines and lines[0] == "---":
        for i in range(1, len(lines)):
            if lines[i] == "---":
                return lines[1:i], "\n".join(lines[i + 1 :])
    return [], norm


def _set_fm(raw_text: str, values: dict[str, str]) -> str:
    fm_lines, body = _split_fm_raw(raw_text)
    for key, value in values.items():
        new_line = f"{key}: {value}".rstrip()
        for i, line in enumerate(fm_lines):
            if line.startswith(f"{key}:"):
                fm_lines[i] = new_line
                break
        else:
            fm_lines.append(new_line)
    block = "\n".join(fm_lines)
    body = body.lstrip("\n")
    return f"---\n{block}\n---\n{body}"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read(path: Path) -> str:
    text = read_text_safe(path)
    if text is None:
        raise Refusal(f"E01: файл не читается как UTF-8: {path.name}")
    return text


def _file_sha(path: Path) -> str:
    return sha256_text(_read(path)) if path.exists() else ""


def _constraints(tfm: dict[str, object]) -> list[str]:
    value = tfm.get("constraints")
    return [str(x).strip() for x in value if str(x).strip()] if isinstance(value, list) else []


def _release_task(task_path: Path, result: str) -> None:
    """Задача пишется последней и является точкой фиксации."""
    raw = _read(task_path)
    tfm, _, _ = parse_frontmatter(raw)
    want = {"state": FINAL_STATE[result], "owner": "", "claimed_at": ""}
    if tfm and all(str(tfm.get(k, "")).strip() == v for k, v in want.items()):
        return
    atomic_write_text(task_path, _set_fm(raw, want))


def _append_history(sub_dir: Path, handoff_name: str, note: str) -> None:
    path = sub_dir / "HISTORY.md"
    text = _read(path) if path.exists() else (
        "---\ntype: note\ndescription: Журнал подпроекта (только дописывается)\nstatus: draft\nauthor: ai\n---\n"
    )
    if handoff_name in text:
        return
    sep = "" if text.endswith("\n") or not text else "\n"
    atomic_write_text(path, f"{text}{sep}- {handoff_name}: {note}\n")


def _baseline_version(proj_dir: Path) -> int:
    try:
        data = json.loads(normalize_text(_read(proj_dir / "project.json")))
        return int(data["baseline"]["version"])
    except (Refusal, ValueError, KeyError, TypeError):
        return 0


def _new_handoff_path(handoff_dir: Path, task_id: str) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    path = handoff_dir / f"{task_id}-{stamp}.md"
    counter = 1
    while path.exists():
        path = handoff_dir / f"{task_id}-{stamp}-{counter}.md"
        counter += 1
    return path


def _handoff_template(task_id: str, agent: str, version: int, state_sha: str, started: str, constraints: list[str]) -> str:
    checks = "\n".join(f"- {c}: нужно решение — не проверено" for c in constraints) or "- нет"
    return (
        "---\n"
        "type: handoff\n"
        f"description: {task_id}, in_progress, старт задачи\n"
        "status: draft\n"
        "author: ai\n"
        f"task: {task_id}\n"
        f"agent: {agent}\n"
        "result: in_progress\n"
        f"baseline_version: {version}\n"
        "commit: не проверено\n"
        f"state_sha: {state_sha}\n"
        f"started_at: {started}\n"
        "---\n"
        "## Сделано\n- нет\n\n"
        "## Проверено\n- нет\n\n"
        "## Не проверено\n- нет\n\n"
        "## Отвергнутые варианты\n- нет\n\n"
        f"## Сверка\n{checks}\n\n"
        "## Открыто\n- нет\n\n"
        f"## Следующий шаг\n- Выполнить работу по задаче {task_id}.\n"
    )


def _check_finish(raw_handoff: str, body: str, constraints: list[str], result: str) -> None:
    if len(normalize_text(raw_handoff)) > HANDOFF_LIMIT and "## Восстановление" not in body:
        raise Refusal(f"E07: handoff превышает {HANDOFF_LIMIT} символов")
    sections = {title: [l for l in lines if l.strip()] for title, lines in parse_sections(body)}
    for name in REQUIRED_SECTIONS:
        if not sections.get(name):
            raise Refusal(f"отказ: пустой или отсутствующий раздел {name} (если нечего писать, напишите «нет»)")

    verdicts: dict[str, list[str]] = {}
    for line in sections["## Сверка"]:
        if is_none_line(line):
            continue
        parsed = parse_verdict(line)
        if parsed is None:
            raise Refusal(f"отказ: строка сверки не по формату «- I1: ok — доказательство»: {line.strip()}")
        verdicts.setdefault(parsed[0], []).append(parsed[1])
    for code in constraints:
        if code not in verdicts:
            raise Refusal(f"отказ: отсутствует вердикт по ограничению {code}")

    if result == "done":
        bad = sorted(code for code, found in verdicts.items() if any(v != "ok" for v in found))
        if bad:
            raise Refusal(f"отказ: при done все вердикты должны быть ok, не ok: {', '.join(bad)}")
        if all(is_none_line(l) for l in sections["## Проверено"]):
            raise Refusal("отказ: при done раздел ## Проверено не может быть «нет»")


def _start(args: argparse.Namespace, proj_dir: Path, sub_dir: Path, task_path: Path) -> int:
    raw_task = _read(task_path)
    tfm, _, terr = parse_frontmatter(raw_task)
    if terr or tfm is None:
        raise Refusal(f"E01: ошибка frontmatter задачи: {terr}")
    state = str(tfm.get("state", "")).strip()

    for other in sorted((sub_dir / "tasks").glob("*.md")):
        if other.name == task_path.name or is_reparse_point(other):
            continue
        ofm, _, _ = parse_frontmatter(_read(other))
        if ofm and str(ofm.get("state", "")).strip() == "claimed":
            raise Refusal("E10: в подпроекте уже есть захваченная задача")

    handoff_dir = sub_dir / "handoff"
    active = [h for h in list_handoffs(handoff_dir) if str(h[1].get("result", "")).strip() == "in_progress"]
    claim = {"state": "claimed", "owner": args.agent, "claimed_at": _now()}
    if active:
        _, hfm, _ = active[0]
        resumable = (
            len(active) == 1
            and str(hfm.get("task", "")).strip() == args.task_id
            and str(hfm.get("agent", "")).strip() == args.agent
            and state in {"open", "blocked"}
        )
        if not resumable:
            raise Refusal("E15: уже существует handoff со статусом in_progress")
        atomic_write_text(task_path, _set_fm(raw_task, claim))
        print(f"start: {args.task_id} захвачена ({args.agent}), прерванный start доведён")
        return EXIT_OK

    if state not in {"open", "blocked"}:
        raise Refusal(f"отказ: задача {args.task_id} в состоянии {state}")

    handoff_dir.mkdir(parents=True, exist_ok=True)
    atomic_write_text(
        _new_handoff_path(handoff_dir, args.task_id),
        _handoff_template(
            args.task_id, args.agent, _baseline_version(proj_dir),
            _file_sha(sub_dir / "STATE.md"), claim["claimed_at"], _constraints(tfm),
        ),
    )
    atomic_write_text(task_path, _set_fm(raw_task, claim))
    print(f"start: {args.task_id} -> claimed ({args.agent})")
    return EXIT_OK


def _finish(args: argparse.Namespace, sub_dir: Path, task_path: Path) -> int:
    tfm, _, terr = parse_frontmatter(_read(task_path))
    if terr or tfm is None:
        raise Refusal(f"E01: ошибка frontmatter задачи: {terr}")
    mine = [h for h in list_handoffs(sub_dir / "handoff") if str(h[1].get("task", "")).strip() == args.task_id]
    if not mine:
        raise Refusal("отказ: у задачи нет handoff")
    path, hfm, body = mine[-1]
    recorded = str(hfm.get("result", "")).strip()

    if recorded != "in_progress":
        if recorded != args.result:
            raise Refusal(f"отказ: записан другой результат handoff ({recorded})")
        _append_history(sub_dir, path.name, args.result)
        _release_task(task_path, args.result)
        print(f"finish: {args.task_id} подтверждён ({args.result})")
        return EXIT_OK

    raw = _read(path)
    _check_finish(raw, body, _constraints(tfm), args.result)
    if not args.state_unchanged and _file_sha(sub_dir / "STATE.md") == str(hfm.get("state_sha", "")).strip():
        raise Refusal("отказ: STATE не изменился с начала задачи (обновите STATE или укажите --state-unchanged)")

    atomic_write_text(path, _set_fm(raw, {"result": args.result, "description": f"{args.task_id}, {args.result}, завершение"}))
    _append_history(sub_dir, path.name, args.result)
    _release_task(task_path, args.result)
    print(f"finish: {args.task_id} -> {args.result} (state={FINAL_STATE[args.result]})")
    return EXIT_OK


def _recover(args: argparse.Namespace, proj_dir: Path, sub_dir: Path, task_path: Path) -> int:
    if len(args.reason) > 200:
        raise Refusal("отказ: --reason длиннее 200 символов")
    block = f"\n\n## Восстановление\n- кто: {args.agent}, когда: {_now()}, причина: {args.reason}\n"
    if len(block.strip()) > 300:
        raise Refusal("отказ: блок восстановления длиннее 300 символов")

    tfm, _, terr = parse_frontmatter(_read(task_path))
    if terr or tfm is None:
        raise Refusal(f"E01: ошибка frontmatter задачи: {terr}")
    state = str(tfm.get("state", "")).strip()
    handoff_dir = sub_dir / "handoff"
    mine = [h for h in list_handoffs(handoff_dir) if str(h[1].get("task", "")).strip() == args.task_id]
    latest = mine[-1] if mine else None
    recorded = str(latest[1].get("result", "")).strip() if latest else ""

    if latest and recorded != "in_progress":
        if recorded != args.result:
            raise Refusal(f"отказ: задача уже завершена с другим результатом ({recorded})")
        _append_history(sub_dir, latest[0].name, args.result)
        _release_task(task_path, args.result)
        print(f"recover: {args.task_id} уже восстановлен ({args.result})")
        return EXIT_OK

    if latest:
        path = latest[0]
        raw = _read(path)
    else:
        if state != "claimed":
            raise Refusal("отказ: нечего восстанавливать: нет ни захвата, ни handoff")
        handoff_dir.mkdir(parents=True, exist_ok=True)
        path = _new_handoff_path(handoff_dir, args.task_id)
        raw = _handoff_template(
            args.task_id, args.agent, _baseline_version(proj_dir),
            _file_sha(sub_dir / "STATE.md"), _now(), _constraints(tfm),
        ).replace("## Не проверено\n- нет", "## Не проверено\n- требуется сверка состояния после прерывания")

    updated = _set_fm(raw, {"result": args.result, "description": f"{args.task_id}, {args.result}, восстановление"})
    if "## Восстановление" not in updated:
        updated = updated.rstrip() + block
    atomic_write_text(path, updated)
    _append_history(sub_dir, path.name, f"recover -> {args.result}")
    _release_task(task_path, args.result)
    print(f"recover: {args.task_id} -> {args.result} (state={FINAL_STATE[args.result]})")
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(prog="task.py")
    parser.add_argument("--vault", default=None)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_start = sub.add_parser("start")
    p_start.add_argument("target")
    p_start.add_argument("task_id")
    p_start.add_argument("--agent", required=True)

    p_fin = sub.add_parser("finish")
    p_fin.add_argument("target")
    p_fin.add_argument("task_id")
    p_fin.add_argument("--result", required=True, choices=["done", "partial", "blocked"])
    p_fin.add_argument("--state-unchanged", action="store_true")

    p_rec = sub.add_parser("recover")
    p_rec.add_argument("target")
    p_rec.add_argument("task_id")
    p_rec.add_argument("--result", required=True, choices=["partial", "blocked"])
    p_rec.add_argument("--agent", required=True)
    p_rec.add_argument("--reason", required=True)

    args = parser.parse_args(argv)
    vault = Path(args.vault).resolve() if args.vault else Path(__file__).resolve().parents[2]

    # Переносы строк позволили бы вписать в handoff свои ключи и разделы
    for name in ("agent", "reason"):
        value = getattr(args, name, None)
        if value is not None and (not value.strip() or not value.isprintable()):
            print(f"E01: недопустимое значение --{name}", file=sys.stderr)
            return EXIT_ERROR

    if "/" not in args.target:
        print("E01: ожидается <project>/<sub>", file=sys.stderr)
        return EXIT_ERROR
    proj_name, sub_name = args.target.split("/", 1)
    if not NAME_RE.match(proj_name) or not NAME_RE.match(sub_name) or not TASK_ID_RE.match(args.task_id):
        print("E01: некорректные аргументы", file=sys.stderr)
        return EXIT_ERROR

    proj_dir = safe_resolve_inside(vault, f"30-projects/{proj_name}")
    sub_dir = safe_resolve_inside(vault, f"30-projects/{proj_name}/sub/{sub_name}")
    if proj_dir is None or sub_dir is None or not sub_dir.is_dir():
        print("E01: подпроект не найден", file=sys.stderr)
        return EXIT_ERROR

    task_path = sub_dir / "tasks" / f"{args.task_id}.md"
    if not task_path.is_file() or is_reparse_point(task_path):
        print(f"E01: задача {args.task_id} не найдена", file=sys.stderr)
        return EXIT_ERROR

    try:
        with acquire_subproject_lock(sub_dir):
            if args.cmd == "start":
                return _start(args, proj_dir, sub_dir, task_path)
            if args.cmd == "finish":
                return _finish(args, sub_dir, task_path)
            return _recover(args, proj_dir, sub_dir, task_path)
    except TimeoutError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_LOCKED
    except (Refusal, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
