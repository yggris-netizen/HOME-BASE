from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
import re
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
    is_reparse_point,
    normalize_text,
    parse_frontmatter,
    safe_resolve_inside,
    sha256_text,
)


def _split_fm_raw(raw_text: str) -> tuple[list[str], str]:
    norm = normalize_text(raw_text)
    lines = norm.split("\n")
    if lines and lines[0] == "---":
        for i in range(1, len(lines)):
            if lines[i] == "---":
                return lines[1:i], "\n".join(lines[i + 1 :])
    return [], norm


def _set_fm_scalar(fm_lines: list[str], key: str, value: str) -> list[str]:
    out: list[str] = []
    replaced = False
    for line in fm_lines:
        if line.startswith(f"{key}:"):
            out.append(f"{key}: {value}")
            replaced = True
        else:
            out.append(line)
    if not replaced:
        out.append(f"{key}: {value}")
    return out


def _rebuild_md(fm_lines: list[str], body: str) -> str:
    fm_block = "\n".join(fm_lines)
    clean_body = body.lstrip("\n")
    return f"---\n{fm_block}\n---\n{clean_body}"


def _parse_sections(body: str) -> dict[str, str]:
    sections: dict[str, list[str]] = {}
    cur: str | None = None
    for line in normalize_text(body).split("\n"):
        if line.startswith("## "):
            cur = line.strip()
            sections[cur] = []
        elif cur is not None:
            sections[cur].append(line)
    return {k: "\n".join(v).strip() for k, v in sections.items()}


def _is_empty_section(txt: str) -> bool:
    s = txt.strip()
    if not s:
        return True
    lines = [l.strip().lstrip("-").strip().lower() for l in s.split("\n") if l.strip()]
    return len(lines) == 1 and lines[0] in {"нет", "none", "—", ""}


def _find_handoffs_for_task(handoff_dir: Path, task_id: str) -> list[Path]:
    if not handoff_dir.exists() or is_reparse_point(handoff_dir):
        return []
    found: list[Path] = []
    for p in sorted(handoff_dir.glob("*.md")):
        if not p.is_file() or is_reparse_point(p):
            continue
        fm, _, err = parse_frontmatter(p.read_text(encoding="utf-8"))
        if not err and fm and str(fm.get("task", "")).strip() == task_id:
            found.append(p)
    return found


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

    if "/" not in args.target:
        print("E01: ожидается <project>/<sub>", file=sys.stderr)
        return EXIT_ERROR
    proj_name, sub_name = args.target.split("/", 1)
    if not NAME_RE.match(proj_name) or not NAME_RE.match(sub_name) or not TASK_ID_RE.match(args.task_id):
        print("E01: некорректные аргументы", file=sys.stderr)
        return EXIT_ERROR

    proj_dir = safe_resolve_inside(vault, f"30-projects/{proj_name}")
    sub_dir = safe_resolve_inside(vault, f"30-projects/{proj_name}/sub/{sub_name}")
    if proj_dir is None or sub_dir is None or not sub_dir.exists():
        print("E01: подпроект не найден", file=sys.stderr)
        return EXIT_ERROR

    task_path = sub_dir / "tasks" / f"{args.task_id}.md"
    if not task_path.exists() or is_reparse_point(task_path):
        print(f"E01: задача {args.task_id} не найдена", file=sys.stderr)
        return EXIT_ERROR

    try:
        lock_ctx = acquire_subproject_lock(sub_dir)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_ERROR

    try:
        with lock_ctx:
            raw_task = task_path.read_text(encoding="utf-8")
            tfm, _, terr = parse_frontmatter(raw_task)
            if terr or tfm is None:
                print(f"E01: ошибка frontmatter задачи: {terr}", file=sys.stderr)
                return EXIT_ERROR

            tasks_dir = sub_dir / "tasks"
            handoff_dir = sub_dir / "handoff"
            handoff_dir.mkdir(parents=True, exist_ok=True)
            sub_state_path = sub_dir / "STATE.md"
            sub_hist_path = sub_dir / "HISTORY.md"

            if args.cmd == "start":
                t_state = str(tfm.get("state", "")).strip()

                for tp in tasks_dir.glob("*.md"):
                    if tp.resolve() == task_path.resolve() or not tp.is_file() or is_reparse_point(tp):
                        continue
                    other_fm, _, _ = parse_frontmatter(tp.read_text(encoding="utf-8"))
                    if other_fm and str(other_fm.get("state", "")).strip() == "claimed":
                        print("E10: в подпроекте уже есть захваченная задача", file=sys.stderr)
                        return EXIT_ERROR

                in_prog: list[tuple[Path, dict[str, object]]] = []
                for hp in sorted(handoff_dir.glob("*.md")):
                    if not hp.is_file() or is_reparse_point(hp):
                        continue
                    hfm, _, _ = parse_frontmatter(hp.read_text(encoding="utf-8"))
                    if hfm and str(hfm.get("result", "")).strip() == "in_progress":
                        in_prog.append((hp, hfm))

                if in_prog:
                    same_agent_this_task = [
                        (hp, hfm)
                        for hp, hfm in in_prog
                        if str(hfm.get("task", "")).strip() == args.task_id
                        and str(hfm.get("agent", "")).strip() == args.agent
                    ]
                    if len(same_agent_this_task) == 1 and len(in_prog) == 1 and t_state in {"open", "claimed"}:
                        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                        fm_lines, body_rest = _split_fm_raw(raw_task)
                        fm_lines = _set_fm_scalar(fm_lines, "state", "claimed")
                        fm_lines = _set_fm_scalar(fm_lines, "owner", args.agent)
                        fm_lines = _set_fm_scalar(fm_lines, "claimed_at", now_iso)
                        atomic_write_text(task_path, _rebuild_md(fm_lines, body_rest))
                        print(f"start: {args.task_id} захвачена ({args.agent})")
                        return EXIT_OK
                    print("E15: уже существует handoff со статусом in_progress", file=sys.stderr)
                    return EXIT_ERROR

                if t_state not in {"open", "blocked"}:
                    print(f"отказ: задача {args.task_id} в состоянии {t_state}", file=sys.stderr)
                    return EXIT_ERROR

                now_dt = datetime.now(timezone.utc)
                now_iso = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
                stamp = now_dt.strftime("%Y%m%d-%H%M%S")
                ho_path = handoff_dir / f"{args.task_id}-{stamp}.md"
                counter = 1
                while ho_path.exists():
                    ho_path = handoff_dir / f"{args.task_id}-{stamp}-{counter}.md"
                    counter += 1

                state_sha = sha256_text(sub_state_path.read_text(encoding="utf-8")) if sub_state_path.exists() else ""
                constraints = tfm.get("constraints")
                c_list = [str(x).strip() for x in constraints if str(x).strip()] if isinstance(constraints, list) else []
                check_lines = "\n".join(f"- {c}: нужно решение — не проверено" for c in c_list) if c_list else "- нет"

                ho_content = (
                    f"---\n"
                    f"type: handoff\n"
                    f"description: {args.task_id}, in_progress, старт задачи\n"
                    f"status: draft\n"
                    f"author: ai\n"
                    f"task: {args.task_id}\n"
                    f"agent: {args.agent}\n"
                    f"result: in_progress\n"
                    f"baseline_version: 0\n"
                    f"commit: не проверено\n"
                    f"state_sha: {state_sha}\n"
                    f"started_at: {now_iso}\n"
                    f"---\n"
                    f"## Сделано\n- нет\n\n"
                    f"## Проверено\n- нет\n\n"
                    f"## Не проверено\n- нет\n\n"
                    f"## Отвергнутые варианты\n- нет\n\n"
                    f"## Сверка\n{check_lines}\n\n"
                    f"## Открыто\n- нет\n\n"
                    f"## Следующий шаг\n- Выполнить работу по задаче {args.task_id}.\n"
                )
                atomic_write_text(ho_path, ho_content)

                fm_lines, body_rest = _split_fm_raw(raw_task)
                fm_lines = _set_fm_scalar(fm_lines, "state", "claimed")
                fm_lines = _set_fm_scalar(fm_lines, "owner", args.agent)
                fm_lines = _set_fm_scalar(fm_lines, "claimed_at", now_iso)
                atomic_write_text(task_path, _rebuild_md(fm_lines, body_rest))
                print(f"start: {args.task_id} -> claimed ({args.agent})")
                return EXIT_OK

            if args.cmd == "finish":
                t_state = str(tfm.get("state", "")).strip()
                t_owner = str(tfm.get("owner", "")).strip()
                t_claimed = str(tfm.get("claimed_at", "")).strip()

                ho_files = _find_handoffs_for_task(handoff_dir, args.task_id)
                in_prog_files = [
                    p for p in ho_files
                    if (parse_frontmatter(p.read_text(encoding="utf-8"))[0] or {}).get("result") == "in_progress"
                ]
                matching_result_files = [
                    p for p in ho_files
                    if (parse_frontmatter(p.read_text(encoding="utf-8"))[0] or {}).get("result") == args.result
                ]

                expected_final_state = {"done": "done", "partial": "open", "blocked": "blocked"}[args.result]

                if not in_prog_files and matching_result_files:
                    other_res = [
                        str((parse_frontmatter(p.read_text(encoding="utf-8"))[0] or {}).get("result", ""))
                        for p in ho_files
                    ]
                    if any(r not in {"in_progress", args.result} for r in other_res):
                        print("отказ: записан другой результат handoff", file=sys.stderr)
                        return EXIT_ERROR
                    ho_target = matching_result_files[-1]
                    hist_text = sub_hist_path.read_text(encoding="utf-8") if sub_hist_path.exists() else ""
                    if ho_target.name not in hist_text:
                        sep = "" if hist_text.endswith("\n") or not hist_text else "\n"
                        atomic_write_text(sub_hist_path, hist_text + sep + f"- {ho_target.name}: finish ({args.result})\n")
                    if t_state != expected_final_state or t_owner or t_claimed:
                        fm_lines, body_rest = _split_fm_raw(raw_task)
                        fm_lines = _set_fm_scalar(fm_lines, "state", expected_final_state)
                        fm_lines = _set_fm_scalar(fm_lines, "owner", "")
                        fm_lines = _set_fm_scalar(fm_lines, "claimed_at", "")
                        atomic_write_text(task_path, _rebuild_md(fm_lines, body_rest))
                    print(f"finish: {args.task_id} подтверждён ({args.result})")
                    return EXIT_OK

                if not in_prog_files:
                    print("отказ: нет активного handoff in_progress", file=sys.stderr)
                    return EXIT_ERROR

                ho_path = in_prog_files[-1]
                raw_ho = ho_path.read_text(encoding="utf-8")
                hfm, hbody, herr = parse_frontmatter(raw_ho)
                if herr or hfm is None:
                    print(f"E01: некорректный handoff: {herr}", file=sys.stderr)
                    return EXIT_ERROR

                if len(normalize_text(raw_ho)) > 3000 and "## Восстановление" not in hbody:
                    print("E07: handoff превышает 3000 символов", file=sys.stderr)
                    return EXIT_ERROR

                secs = _parse_sections(hbody)
                req_secs = [
                    "## Сделано",
                    "## Проверено",
                    "## Не проверено",
                    "## Отвергнутые варианты",
                    "## Сверка",
                    "## Открыто",
                    "## Следующий шаг",
                ]
                for rs in req_secs:
                    if rs not in secs or _is_empty_section(secs[rs]):
                        print(f"отказ: пустой или отсутствующий раздел {rs}", file=sys.stderr)
                        return EXIT_ERROR

                constraints = tfm.get("constraints")
                c_list = [str(x).strip() for x in constraints if str(x).strip()] if isinstance(constraints, list) else []
                verdict_lines = [l.strip() for l in secs["## Сверка"].split("\n") if l.strip().startswith("-")]
                for c in c_list:
                    matched = [l for l in verdict_lines if re.search(rf"\b{re.escape(c)}\b", l)]
                    if not matched:
                        print(f"отказ: отсутствует вердикт по ограничению {c}", file=sys.stderr)
                        return EXIT_ERROR
                    for mline in matched:
                        if "—" not in mline and "-" not in mline.split(":", 1)[-1]:
                            print(f"отказ: вердикт по {c} без доказательства", file=sys.stderr)
                            return EXIT_ERROR
                        if args.result == "done":
                            low = mline.lower()
                            if "ok" not in low or any(bad in low for bad in ("отклонение", "нужно решение", "fail")):
                                print(f"отказ: при done вердикт по {c} должен быть ok", file=sys.stderr)
                                return EXIT_ERROR

                if args.result == "done" and _is_empty_section(secs["## Проверено"]):
                    print("отказ: при done раздел ## Проверено не может быть пустым", file=sys.stderr)
                    return EXIT_ERROR

                recorded_sha = str(hfm.get("state_sha", "")).strip()
                cur_sha = sha256_text(sub_state_path.read_text(encoding="utf-8")) if sub_state_path.exists() else ""
                if recorded_sha and cur_sha != recorded_sha and not args.state_unchanged:
                    print("отказ: STATE изменился (нужен --state-unchanged или обновление STATE)", file=sys.stderr)
                    return EXIT_ERROR

                ho_fm_lines, ho_body_rest = _split_fm_raw(raw_ho)
                ho_fm_lines = _set_fm_scalar(ho_fm_lines, "result", args.result)
                ho_fm_lines = _set_fm_scalar(ho_fm_lines, "description", f"{args.task_id}, {args.result}, завершение")
                atomic_write_text(ho_path, _rebuild_md(ho_fm_lines, ho_body_rest))

                hist_text = sub_hist_path.read_text(encoding="utf-8") if sub_hist_path.exists() else ""
                if ho_path.name not in hist_text:
                    sep = "" if hist_text.endswith("\n") or not hist_text else "\n"
                    atomic_write_text(sub_hist_path, hist_text + sep + f"- {ho_path.name}: {args.result}\n")

                fm_lines, body_rest = _split_fm_raw(raw_task)
                fm_lines = _set_fm_scalar(fm_lines, "state", expected_final_state)
                fm_lines = _set_fm_scalar(fm_lines, "owner", "")
                fm_lines = _set_fm_scalar(fm_lines, "claimed_at", "")
                atomic_write_text(task_path, _rebuild_md(fm_lines, body_rest))
                print(f"finish: {args.task_id} -> {args.result} (state={expected_final_state})")
                return EXIT_OK

            if args.cmd == "recover":
                if len(args.reason) > 200:
                    print("отказ: --reason длиннее 200 символов", file=sys.stderr)
                    return EXIT_ERROR

                ho_files = _find_handoffs_for_task(handoff_dir, args.task_id)
                in_prog_files = [
                    p for p in ho_files
                    if (parse_frontmatter(p.read_text(encoding="utf-8"))[0] or {}).get("result") == "in_progress"
                ]
                t_state = str(tfm.get("state", "")).strip()

                if not in_prog_files:
                    existing_results = [
                        str((parse_frontmatter(p.read_text(encoding="utf-8"))[0] or {}).get("result", ""))
                        for p in ho_files
                    ]
                    conflicting = [r for r in existing_results if r and r != args.result]
                    if conflicting:
                        print("отказ: задача уже завершена с другим результатом", file=sys.stderr)
                        return EXIT_ERROR
                    if t_state == "open" and not str(tfm.get("owner", "")).strip():
                        print(f"recover: {args.task_id} уже восстановлен ({args.result})")
                        return EXIT_OK

                now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                rec_block = f"\n## Восстановление\n- кто: {args.agent}, когда: {now_iso}, причина: {args.reason}\n"
                if len(rec_block) > 300:
                    print("отказ: блок восстановления длиннее 300 символов", file=sys.stderr)
                    return EXIT_ERROR

                if in_prog_files:
                    ho_path = in_prog_files[-1]
                elif ho_files:
                    ho_path = ho_files[-1]
                else:
                    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
                    ho_path = handoff_dir / f"{args.task_id}-{stamp}.md"
                    atomic_write_text(
                        ho_path,
                        f"---\ntype: handoff\ndescription: {args.task_id}, {args.result}, восстановление\nstatus: draft\nauthor: ai\ntask: {args.task_id}\nagent: {args.agent}\nresult: {args.result}\nbaseline_version: 0\ncommit: не проверено\nstate_sha: \nstarted_at: {now_iso}\n---\n## Сделано\n- нет\n\n## Проверено\n- нет\n\n## Не проверено\n- требуется сверка состояния после прерывания\n\n## Отвергнутые варианты\n- нет\n\n## Сверка\n- нет\n\n## Открыто\n- нет\n\n## Следующий шаг\n- Продолжить работу по {args.task_id}.\n",
                    )

                raw_ho = ho_path.read_text(encoding="utf-8")
                ho_fm_lines, ho_body_rest = _split_fm_raw(raw_ho)
                ho_fm_lines = _set_fm_scalar(ho_fm_lines, "result", args.result)
                if "## Восстановление" not in ho_body_rest:
                    ho_body_rest = ho_body_rest.rstrip() + rec_block
                atomic_write_text(ho_path, _rebuild_md(ho_fm_lines, ho_body_rest))

                hist_text = sub_hist_path.read_text(encoding="utf-8") if sub_hist_path.exists() else ""
                if ho_path.name not in hist_text:
                    sep = "" if hist_text.endswith("\n") or not hist_text else "\n"
                    atomic_write_text(sub_hist_path, hist_text + sep + f"- {ho_path.name}: recover -> {args.result}\n")

                next_state = "open" if args.result == "partial" else "blocked"
                fm_lines, body_rest = _split_fm_raw(raw_task)
                fm_lines = _set_fm_scalar(fm_lines, "state", next_state)
                fm_lines = _set_fm_scalar(fm_lines, "owner", "")
                fm_lines = _set_fm_scalar(fm_lines, "claimed_at", "")
                atomic_write_text(task_path, _rebuild_md(fm_lines, body_rest))
                print(f"recover: {args.task_id} -> {args.result} (state={next_state})")
                return EXIT_OK

        return EXIT_OK
    except TimeoutError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_LOCKED
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
