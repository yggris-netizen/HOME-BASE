from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
import sys

from store_common import (
    DATE_RE,
    EXIT_ERROR,
    EXIT_OK,
    VALID_HANDOFF_RESULTS,
    VALID_REQUEST_STATES,
    VALID_TASK_STATES,
    charter_items,
    compute_baseline_sha256,
    configure_utf8_stdio,
    is_forbidden_rel_path,
    is_reparse_point,
    iter_files,
    normalize_text,
    parse_frontmatter,
    parse_sections,
    read_text_safe,
    scan_secret_lines,
)

GLOBAL_STATE_LINE_LIMIT = 30
MAX_MESSAGES = 30

SCAN_ROOTS = ["00-context", "10-notes", "20-maps", "30-projects", "40-decisions", "50-sources", "60-journal", "inbox"]
EXCLUDED_DIRS = {"daily", "history", "_archive", "_system", "_private", ".git", ".obsidian"}
WIKI_LINK_RE = re.compile(r"!?\[\[([^\]]+)\]\]")


def _strip_fenced(text: str) -> str:
    """Заменяет блоки кода пустыми строками, номера строк сохраняются."""
    out: list[str] = []
    fence = ""
    for line in normalize_text(text).split("\n"):
        s = line.lstrip()
        if not fence and (s.startswith("```") or s.startswith("~~~")):
            fence = s[:3]
            out.append("")
        elif fence:
            if s.startswith(fence):
                fence = ""
            out.append("")
        else:
            out.append(line)
    return "\n".join(out)


def _control_char(line: str) -> str | None:
    if "\r" in line:
        return "одиночный CR"
    if "\t" in line.lstrip(" \t"):
        return "TAB посреди строки"
    for ch in line:
        if ch != "\t" and (ord(ch) < 32 or ord(ch) == 127):
            return f"управляющий символ 0x{ord(ch):02x}"
    return None


def _git(cwd: Path, *args: str) -> bytes | None:
    try:
        r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def _head(cwd: Path) -> str | None:
    out = _git(cwd, "rev-parse", "HEAD")
    return out.decode("ascii", "replace").strip() if out else None


def _fm(path: Path) -> dict[str, object] | None:
    raw = read_text_safe(path)
    if raw is None:
        return None
    fm, _, _ = parse_frontmatter(raw)
    return fm


def _md_files(folder: Path) -> list[Path]:
    if not folder.is_dir() or is_reparse_point(folder):
        return []
    return [p for p in sorted(folder.glob("*.md")) if p.is_file() and not is_reparse_point(p)]


def _as_list(value: object) -> list[str]:
    return [str(x).strip() for x in value if str(x).strip()] if isinstance(value, list) else []


def _find_reparse_points(vault: Path, folder: Path, errors: list[str]) -> None:
    try:
        entries = sorted(folder.iterdir())
    except OSError:
        return
    for p in entries:
        rel = p.relative_to(vault).as_posix()
        if rel in {".git", "_system/cache"} or p.name == "_private":
            continue
        if is_reparse_point(p):
            errors.append(f"E16: {rel}: символическая ссылка или junction")
        elif p.is_dir():
            _find_reparse_points(vault, p, errors)


def _check_links(rel: str, text: str, paths: set[str], names: dict[str, list[str]], errors: list[str]) -> None:
    for m in WIKI_LINK_RE.finditer(re.sub(r"`+[^`\n]*`+", "", text)):
        raw = m.group(1)
        target = re.split(r"\\\||\||#", raw, maxsplit=1)[0].strip()
        if not target:
            continue
        key = target.lstrip("/").lower()
        if "/" in target:
            if key not in paths and f"{key}.md" not in paths:
                errors.append(f"E04: {rel}: битая ссылка [[{raw}]]")
        else:
            found = names.get(key[:-3] if key.endswith(".md") else key, [])
            if not found:
                errors.append(f"E04: {rel}: битая ссылка [[{raw}]]")
            elif len(found) > 1:
                errors.append(f"E05: {rel}: неоднозначная ссылка [[{raw}]]")


def _check_typed(rel: str, fm: dict[str, object], errors: list[str], warnings: list[str], now: datetime) -> None:
    f_type = fm.get("type")
    if f_type == "task":
        state = str(fm.get("state", "")).strip()
        if state not in VALID_TASK_STATES:
            errors.append(f"E03: {rel}: недопустимый state задачи '{state}'")
        serves = _as_list(fm.get("serves"))
        if not serves:
            errors.append(f"E02: {rel}: пустое поле serves")
        for code in serves:
            if code[:1] not in {"G", "M"}:
                errors.append(f"E03: {rel}: в serves допустимы только G и M, не '{code}'")
        for code in _as_list(fm.get("constraints")):
            if code[:1] not in {"I", "N"}:
                errors.append(f"E03: {rel}: в constraints допустимы только I и N, не '{code}'")
        claimed_at = str(fm.get("claimed_at", "")).strip()
        if state == "claimed" and claimed_at:
            try:
                dt = datetime.fromisoformat(claimed_at.replace("Z", "+00:00"))
                dt = dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
                if (now - dt).total_seconds() > 86400:
                    warnings.append(f"W04: {rel}: захват задачи старше 24 часов")
            except ValueError:
                errors.append(f"E03: {rel}: неверный claimed_at '{claimed_at}'")
    elif f_type == "handoff":
        result = str(fm.get("result", "")).strip()
        if result not in VALID_HANDOFF_RESULTS:
            errors.append(f"E03: {rel}: недопустимый result handoff '{result}'")
    elif f_type == "request":
        state = str(fm.get("state", "")).strip()
        if state not in VALID_REQUEST_STATES:
            errors.append(f"E03: {rel}: недопустимый state запроса '{state}'")


def _check_size(rel: str, name: str, f_type: object, text: str, body: str, errors: list[str]) -> None:
    size = len(text)
    limit, label = 0, ""
    if name == "CARD.md" and "/sub/" in rel:
        limit, label = 1500, "CARD.md"
    elif "/tasks/" in rel and f_type == "task":
        limit, label = 2000, "задача"
    elif "/sub/" in rel and name == "STATE.md":
        limit, label = 2000, "STATE подпроекта"
    elif "/handoff/" in rel and "## Восстановление" not in body:
        limit, label = 3000, "handoff без Восстановления"
    elif "/shared/contracts/" in rel:
        limit, label = 8000, "контракт"
    if limit and size > limit:
        errors.append(f"E07: {rel}: {label} длиннее {limit} символов ({size})")
    if rel == "00-context/STATE.md":
        lines = len(text.splitlines())
        if lines > GLOBAL_STATE_LINE_LIMIT:
            errors.append(f"E07: {rel}: строк {lines} > лимита {GLOBAL_STATE_LINE_LIMIT}")


def _check_project(vault: Path, pdir: Path, errors: list[str], warnings: list[str]) -> None:
    prel = f"30-projects/{pdir.name}"
    bdir = pdir / "baseline"
    pjson_p = pdir / "project.json"
    sub_root = pdir / "sub"
    actual_subs = sorted(d.name for d in sub_root.iterdir() if d.is_dir() and not is_reparse_point(d)) \
        if sub_root.is_dir() and not is_reparse_point(sub_root) else []
    if not (pjson_p.exists() or bdir.exists() or actual_subs):
        return

    if bdir.is_dir() and not is_reparse_point(bdir):
        for f in iter_files(bdir):
            if f.suffix != ".md":
                errors.append(f"E06: {f.relative_to(vault).as_posix()}: недопустимый файл в baseline/")

    data: object = None
    if not pjson_p.is_file():
        errors.append(f"E13: {prel}: нет project.json")
    else:
        try:
            data = json.loads(normalize_text(read_text_safe(pjson_p) or ""))
        except ValueError:
            errors.append(f"E13: {prel}/project.json: не разбирается как JSON")
    if isinstance(data, dict):
        baseline = data.get("baseline")
        problems = []
        if data.get("schema") != 1:
            problems.append("schema должна быть 1")
        if data.get("project") != pdir.name:
            problems.append("project не равен имени папки")
        subs = data.get("subprojects")
        if not isinstance(subs, list) or sorted(str(x) for x in subs) != actual_subs:
            problems.append("subprojects не совпадает с sub/")
        if not isinstance(baseline, dict) or not isinstance(baseline.get("version"), int) \
                or not isinstance(baseline.get("sha256"), str):
            problems.append("baseline должен содержать version и sha256")
        elif baseline["version"] > 0 and baseline["sha256"] != compute_baseline_sha256(pdir):
            errors.append(f"E06: {prel}: хеш baseline не совпал")
        errors.extend(f"E13: {prel}/project.json: {p}" for p in problems)
    elif data is not None:
        errors.append(f"E13: {prel}/project.json: ожидается объект")

    defined: set[str] = set()
    charter = bdir / "CHARTER.md"
    if charter.is_file() and not is_reparse_point(charter):
        _, body, _ = parse_frontmatter(read_text_safe(charter) or "")
        defined = set(charter_items(body))
    arch = bdir / "ARCHITECTURE.md"
    if arch.is_file() and not is_reparse_point(arch):
        _, body, _ = parse_frontmatter(read_text_safe(arch) or "")
        boundaries = dict(parse_sections(body)).get("## Границы")
        if boundaries is None:
            errors.append(f"E01: {prel}/baseline/ARCHITECTURE.md: отсутствует ## Границы")
        elif len("\n".join(boundaries).strip()) > 1000:
            errors.append(f"E07: {prel}/baseline/ARCHITECTURE.md: ## Границы > 1000 символов")

    cards: dict[str, dict[str, object]] = {}
    for sname in actual_subs:
        cards[sname] = _fm(sub_root / sname / "CARD.md") or {}

    contracts: dict[str, int] = {}
    for cp in _md_files(pdir / "shared" / "contracts"):
        cfm = _fm(cp)
        if cfm is None:
            continue
        crel = cp.relative_to(vault).as_posix()
        try:
            version = int(str(cfm.get("version", "")))
        except ValueError:
            version = 0
        if version < 1:
            errors.append(f"E12: {crel}: version должен быть >= 1")
        contracts[cp.stem] = version
        provider = str(cfm.get("provider", "")).strip()
        if provider not in cards:
            errors.append(f"E12: {crel}: неизвестный поставщик '{provider}'")
        elif cp.stem not in _as_list(cards[provider].get("provides")):
            errors.append(f"E12: {crel}: поставщик '{provider}' без provides {cp.stem}")

    for sname in actual_subs:
        sdir = sub_root / sname
        card_rel = f"{prel}/sub/{sname}/CARD.md"
        for name in _as_list(cards[sname].get("provides")):
            if name not in contracts:
                errors.append(f"E12: {card_rel}: provides '{name}' без контракта")
        for spec in _as_list(cards[sname].get("consumes")):
            name, _, ver = spec.partition("@")
            if name not in contracts:
                errors.append(f"E12: {card_rel}: неизвестный контракт '{name}'")
            elif not ver.isdigit():
                errors.append(f"E12: {card_rel}: неверная версия '{spec}'")
            elif int(ver) > contracts[name]:
                errors.append(f"E12: {card_rel}: consumes {spec} выше версии {contracts[name]}")
            elif int(ver) < contracts[name]:
                warnings.append(f"W03: {card_rel}: отставание от контракта {name} (v{ver} < v{contracts[name]})")

        handoffs = []
        for hp in _md_files(sdir / "handoff"):
            hfm = _fm(hp)
            if hfm:
                handoffs.append((str(hfm.get("task", "")).strip(), str(hfm.get("result", "")).strip()))

        claimed: list[str] = []
        for tp in _md_files(sdir / "tasks"):
            tfm = _fm(tp)
            if not tfm:
                continue
            trel = tp.relative_to(vault).as_posix()
            tid = str(tfm.get("id", tp.stem)).strip()
            state = str(tfm.get("state", "")).strip()
            if state == "claimed":
                claimed.append(tid)
            for field in ("serves", "constraints"):
                for code in _as_list(tfm.get(field)):
                    if code not in defined:
                        errors.append(f"E08: {trel}: {field} ссылается на несуществующий пункт '{code}'")
            for ref in _as_list(tfm.get("read_if_needed")):
                target = pdir / ref
                if ".." in ref.split("/") or is_forbidden_rel_path(ref) or not target.is_file() or is_reparse_point(target):
                    continue
                text = read_text_safe(target)
                if text is not None and len(normalize_text(text)) > 8000:
                    errors.append(f"E07: {prel}/{ref}: файл из read_if_needed длиннее 8000 символов")
            if state == "done" and (tid, "done") not in handoffs:
                errors.append(f"E09: {trel}: задача {tid} в состоянии done без handoff done")

        srel = f"{prel}/sub/{sname}"
        if len(claimed) > 1:
            errors.append(f"E10: {srel}: несколько задач claimed ({', '.join(claimed)})")
        active = [task for task, result in handoffs if result == "in_progress"]
        if sorted(claimed) != sorted(active):
            errors.append(f"E15: {srel}: несогласованность claimed и handoff in_progress")

        state_p = sdir / "STATE.md"
        commit = str((_fm(state_p) or {}).get("commit", "")).strip() if state_p.is_file() else ""
        if commit and commit != "не проверено":
            repo = str(cards[sname].get("repo", "") or ".").strip()
            head = _head(vault / repo)
            if head is None:
                warnings.append(f"W05: {srel}/STATE.md: репозиторий недоступен, commit не сверен")
            elif not head.startswith(commit):
                warnings.append(f"W05: {srel}/STATE.md: commit {commit} не равен HEAD")

    for rqp in _md_files(pdir / "shared" / "requests"):
        rfm = _fm(rqp)
        if rfm is None:
            continue
        for key in ("from", "to"):
            name = str(rfm.get(key, "")).strip()
            if name not in actual_subs:
                errors.append(f"E12: {rqp.relative_to(vault).as_posix()}: неизвестный адресат {key}='{name}'")


def _check_secrets(vault: Path, errors: list[str]) -> None:
    out = _git(vault, "ls-files", "-z", "-co", "--exclude-standard")
    if out is None:
        # без git проверяются все файлы: молча пропускать проверку нельзя
        rels = [p.relative_to(vault).as_posix() for p in iter_files(vault) if p.name != ".lock"]
        rels = [r for r in rels if not r.startswith("_system/cache/")]
    else:
        rels = [r for r in out.decode("utf-8", "surrogateescape").split("\0") if r]
    for rel in rels:
        if is_forbidden_rel_path(rel):
            continue
        path = vault / rel
        if not path.is_file() or is_reparse_point(path) or path.name == ".lock":
            continue
        try:
            text = path.read_bytes().decode("utf-8", "replace")
        except OSError:
            errors.append(f"E14: {rel}: файл не прочитан, проверка секретов не выполнена")
            continue
        for lineno, rule in scan_secret_lines(text):
            errors.append(f"E14: {rel}:{lineno}: обнаружена сигнатура {rule}")


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(prog="lint.py")
    parser.add_argument("--vault", default=None)
    args = parser.parse_args(argv)
    vault = Path(args.vault).resolve() if args.vault else Path(__file__).resolve().parents[2]
    errors: list[str] = []
    warnings: list[str] = []
    now = datetime.now(timezone.utc)

    _find_reparse_points(vault, vault, errors)

    all_files = [p.relative_to(vault).as_posix() for p in iter_files(vault)]
    paths = {r.lower() for r in all_files}
    scanned = [
        r for r in all_files
        if r.endswith(".md") and r.split("/")[0] in SCAN_ROOTS and not EXCLUDED_DIRS.intersection(r.split("/")[:-1])
    ]
    names: dict[str, list[str]] = {}
    for rel in scanned + [r for r in all_files if "/" not in r and r.endswith(".md")]:
        names.setdefault(Path(rel).stem.lower(), []).append(rel)

    for rel in scanned:
        raw = read_text_safe(vault / rel)
        if raw is None:
            errors.append(f"E01: {rel}: файл не читается как UTF-8")
            continue
        text = normalize_text(raw)
        unfenced = _strip_fenced(text)
        for lineno, line in enumerate(unfenced.split("\n"), 1):
            problem = _control_char(line)
            if problem:
                errors.append(f"E11: {rel}:{lineno}: {problem}")
                break

        sub_history = rel.startswith("30-projects/") and "/sub/" in rel and rel.endswith("/HISTORY.md")
        fm, body, err = parse_frontmatter(raw)
        if fm is None:
            if not (sub_history and not text.startswith("---")):
                code = (err or "E01").split(":", 1)[0]
                errors.append(f"{code}: {rel}: {(err or 'ошибка frontmatter').split(': ', 1)[-1]}")
        else:
            _check_typed(rel, fm, errors, warnings, now)
            if rel.startswith("10-notes/") and fm.get("status") == "draft":
                warnings.append(f"W01: {rel}: заметка в 10-notes/ со статусом draft")
            review = str(fm.get("review", "")).strip()
            if DATE_RE.match(review) and review < now.strftime("%Y-%m-%d"):
                warnings.append(f"W02: {rel}: просроченный review ({review})")
        _check_links(rel, unfenced, paths, names, errors)
        _check_size(rel, rel.rsplit("/", 1)[-1], (fm or {}).get("type"), text, body or "", errors)

    rules = sum(
        len(normalize_text(read_text_safe(vault / n) or ""))
        for n in ("AGENTS.md", "GEMINI.md")
        if (vault / n).is_file() and not is_reparse_point(vault / n)
    )
    if rules > 5000:
        errors.append(f"E07: AGENTS.md + GEMINI.md = {rules} > 5000 символов")

    projects = vault / "30-projects"
    if projects.is_dir() and not is_reparse_point(projects):
        for pdir in sorted(projects.iterdir()):
            if pdir.is_dir() and not is_reparse_point(pdir):
                _check_project(vault, pdir, errors, warnings)

    _check_secrets(vault, errors)

    for msg in (errors + warnings)[:MAX_MESSAGES]:
        print(msg)
    print(f"lint: ошибок {len(errors)}, предупреждений {len(warnings)}")
    return EXIT_ERROR if errors else EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
