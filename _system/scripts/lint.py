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
    NAME_RE,
    VALID_HANDOFF_RESULTS,
    VALID_REQUEST_STATES,
    VALID_TASK_STATES,
    compute_baseline_sha256,
    configure_utf8_stdio,
    is_forbidden_rel_path,
    is_reparse_point,
    normalize_text,
    parse_frontmatter,
    safe_resolve_inside,
    scan_secret_lines,
)

GLOBAL_STATE_LINE_LIMIT = 60

SCAN_ROOTS = [
    "00-context",
    "10-notes",
    "20-maps",
    "30-projects",
    "40-decisions",
    "50-sources",
    "60-journal",
    "inbox",
]

EXCLUDED_DIRS = {
    "daily",
    "history",
    "_archive",
    "_system",
    "_private",
    ".git",
    ".obsidian",
}

WIKI_LINK_RE = re.compile(r"!?\[\[([^\]]+)\]\]")
ITEM_DEF_RE = re.compile(r"^-\s+([GNIM][0-9]+)\b", re.MULTILINE)


def _is_excluded_rel(rel_posix: str) -> bool:
    parts = [p for p in rel_posix.replace("\\", "/").split("/") if p]
    return any(part in EXCLUDED_DIRS for part in parts)


def _strip_code_blocks_and_inline(text: str) -> str:
    norm = normalize_text(text)
    lines = norm.split("\n")
    out_lines: list[str] = []
    in_fence = False
    fence_char = ""
    for line in lines:
        s = line.lstrip()
        if not in_fence:
            if s.startswith("```") or s.startswith("~~~"):
                in_fence = True
                fence_char = s[:3]
                out_lines.append("")
                continue
        else:
            if s.startswith(fence_char):
                in_fence = False
                fence_char = ""
                out_lines.append("")
                continue
            out_lines.append("")
            continue
        # Remove inline code spans `...`
        cleaned = re.sub(r"`+[^`]*`+", "", line)
        out_lines.append(cleaned)
    return "\n".join(out_lines)


def _extract_section_body(body: str, heading: str) -> str | None:
    lines = normalize_text(body).split("\n")
    target = heading.strip()
    start = None
    for i, line in enumerate(lines):
        if line.strip() == target:
            start = i + 1
            break
    if start is None:
        return None
    buf: list[str] = []
    for line in lines[start:]:
        if line.startswith("## "):
            break
        buf.append(line)
    return "\n".join(buf)


def _get_head_commit(vault: Path) -> str | None:
    try:
        r = subprocess.run(
            ["git", "-C", str(vault), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if r.returncode == 0:
            return r.stdout.strip()
    except Exception:
        pass
    return None


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(prog="lint.py")
    parser.add_argument("--vault", default=None)
    args = parser.parse_args(argv)

    vault = Path(args.vault).resolve() if args.vault else Path(__file__).resolve().parents[2]
    errors: list[str] = []
    warnings: list[str] = []

    # Check reparse points across vault
    for p in vault.rglob("*"):
        rel = p.relative_to(vault).as_posix()
        if ".git/" in rel or rel == ".git" or "_system/cache/" in rel:
            continue
        if is_reparse_point(p):
            errors.append(f"E16: {rel}: символическая ссылка или junction")

    # Collect scanned .md files
    scanned_files: list[Path] = []
    for root_name in SCAN_ROOTS:
        root_dir = vault / root_name
        if not root_dir.exists() or is_reparse_point(root_dir):
            continue
        for md in sorted(root_dir.rglob("*.md")):
            if not md.is_file() or is_reparse_point(md):
                continue
            rel = md.relative_to(vault).as_posix()
            if _is_excluded_rel(rel) or is_forbidden_rel_path(rel):
                continue
            scanned_files.append(md)

    # Index of basename (without .md) -> list of rel paths
    name_index: dict[str, list[str]] = {}
    for root_name in SCAN_ROOTS:
        root_dir = vault / root_name
        if not root_dir.exists() or is_reparse_point(root_dir):
            continue
        for md in root_dir.rglob("*.md"):
            if not md.is_file() or is_reparse_point(md):
                continue
            rel = md.relative_to(vault).as_posix()
            if _is_excluded_rel(rel) or is_forbidden_rel_path(rel):
                continue
            name_index.setdefault(md.stem.lower(), []).append(rel)

    for root_md in vault.glob("*.md"):
        if root_md.is_file() and not is_reparse_point(root_md):
            name_index.setdefault(root_md.stem.lower(), []).append(root_md.name)

    head_sha = _get_head_commit(vault)
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    now_dt = datetime.now(timezone.utc)

    parsed_cache: dict[str, tuple[dict[str, object] | None, str, str | None]] = {}

    for md in scanned_files:
        rel = md.relative_to(vault).as_posix()
        raw = md.read_text(encoding="utf-8")
        norm = normalize_text(raw)

        # E11: control chars, single CR, TAB inside line outside code blocks
        stripped_code = _strip_code_blocks_and_inline(raw)
        for lineno, line in enumerate(stripped_code.split("\n"), 1):
            if "\r" in line or "\t" in line:
                errors.append(f"E11: {rel}:{lineno}: одиночный CR или TAB вне блока кода")
                break
            for ch in line:
                code = ord(ch)
                if code < 32 or code == 127:
                    errors.append(f"E11: {rel}:{lineno}: управляющий символ 0x{code:02x}")
                    break

        is_sub_history = rel.startswith("30-projects/") and "/sub/" in rel and rel.endswith("/HISTORY.md")
        fm, body, fm_err = parse_frontmatter(raw)
        parsed_cache[rel] = (fm, body, fm_err)
        if not is_sub_history and (fm_err or fm is None):
            code_prefix = (fm_err or "E01").split(":", 1)[0]
            errors.append(f"{code_prefix}: {rel}: {fm_err or 'ошибка frontmatter'}")
        elif fm is None:
            continue
        else:
            f_type = str(fm.get("type", ""))
            f_status = str(fm.get("status", ""))
            if f_type == "task":
                t_state = str(fm.get("state", "")).strip()
                if t_state not in VALID_TASK_STATES:
                    errors.append(f"E03: {rel}: недопустимый state задачи '{t_state}'")
                claimed_at = str(fm.get("claimed_at", "")).strip()
                if t_state == "claimed" and claimed_at:
                    try:
                        dt = datetime.fromisoformat(claimed_at.replace("Z", "+00:00"))
                        if dt.tzinfo is None:
                            dt = dt.replace(tzinfo=timezone.utc)
                        if (now_dt - dt).total_seconds() > 86400:
                            warnings.append(f"W04: {rel}: захват задачи старше 24 часов")
                    except ValueError:
                        pass
            elif f_type == "handoff":
                h_res = str(fm.get("result", "")).strip()
                if h_res not in VALID_HANDOFF_RESULTS:
                    errors.append(f"E03: {rel}: недопустимый result handoff '{h_res}'")
            elif f_type == "request":
                r_state = str(fm.get("state", "")).strip()
                if r_state not in VALID_REQUEST_STATES:
                    errors.append(f"E03: {rel}: недопустимый state запроса '{r_state}'")

            if rel.startswith("10-notes/") and f_status == "draft":
                warnings.append(f"W01: {rel}: заметка в 10-notes/ со статусом draft")

            rev_val = str(fm.get("review", "")).strip()
            if rev_val and DATE_RE.match(rev_val):
                if rev_val < today_str:
                    warnings.append(f"W02: {rel}: просроченный review ({rev_val})")

        # Links outside code blocks
        for m in WIKI_LINK_RE.finditer(stripped_code):
            target_raw = m.group(1)
            target = re.split(r"\||\#", target_raw, maxsplit=1)[0].strip()
            if not target:
                continue
            if "/" in target:
                cand_rel = target[1:] if target.startswith("/") else target
                p_exact = safe_resolve_inside(vault, cand_rel)
                p_md = safe_resolve_inside(vault, f"{cand_rel}.md") if not cand_rel.endswith(".md") else None
                exists_exact = p_exact is not None and p_exact.exists() and p_exact.is_file()
                exists_md = p_md is not None and p_md.exists() and p_md.is_file()
                if not exists_exact and not exists_md:
                    errors.append(f"E04: {rel}: битая ссылка [[{target_raw}]]")
            else:
                matches = name_index.get(target.lower(), [])
                if len(matches) == 0:
                    errors.append(f"E04: {rel}: битая ссылка [[{target_raw}]]")
                elif len(matches) > 1:
                    errors.append(f"E05: {rel}: неоднозначная ссылка [[{target_raw}]]")

        # E07 file limits
        norm_len = len(norm)
        if md.name == "CARD.md" and norm_len > 1500:
            errors.append(f"E07: {rel}: CARD.md длиннее 1500 символов ({norm_len})")
        if "/tasks/" in rel and f_type == "task" and norm_len > 2000:
            errors.append(f"E07: {rel}: задача длиннее 2000 символов ({norm_len})")
        if "/sub/" in rel and md.name == "STATE.md" and norm_len > 2000:
            errors.append(f"E07: {rel}: STATE подпроекта длиннее 2000 символов ({norm_len})")
        if "/handoff/" in rel and norm_len > 3000 and "## Восстановление" not in norm:
            errors.append(f"E07: {rel}: handoff без Восстановления длиннее 3000 символов ({norm_len})")
        if "/shared/contracts/" in rel and norm_len > 8000:
            errors.append(f"E07: {rel}: контракт длиннее 8000 символов ({norm_len})")

        if rel == "00-context/STATE.md":
            line_cnt = len(norm.split("\n"))
            if line_cnt > GLOBAL_STATE_LINE_LIMIT:
                errors.append(f"E07: {rel}: строк {line_cnt} > лимита {GLOBAL_STATE_LINE_LIMIT}")

        if fm and isinstance(fm.get("commit"), str):
            c_val = str(fm["commit"]).strip()
            if c_val and c_val != "не проверено" and head_sha:
                if not head_sha.startswith(c_val):
                    warnings.append(f"W05: {rel}: commit {c_val} не равен HEAD")

    # E07 combined AGENTS.md + GEMINI.md limit (5000)
    agents_p = vault / "AGENTS.md"
    gemini_p = vault / "GEMINI.md"
    total_rule_chars = 0
    if agents_p.exists() and not is_reparse_point(agents_p):
        total_rule_chars += len(normalize_text(agents_p.read_text(encoding="utf-8")))
    if gemini_p.exists() and not is_reparse_point(gemini_p):
        total_rule_chars += len(normalize_text(gemini_p.read_text(encoding="utf-8")))
    if total_rule_chars > 5000:
        errors.append(f"E07: AGENTS.md + GEMINI.md = {total_rule_chars} > 5000 символов")

    # Project-level checks (E06, E08, E09, E10, E12, E13, E15, W03)
    projects_root = vault / "30-projects"
    if projects_root.exists() and not is_reparse_point(projects_root):
        for pdir in sorted(projects_root.iterdir()):
            if not pdir.is_dir() or is_reparse_point(pdir):
                continue
            pname = pdir.name
            pjson_p = pdir / "project.json"
            bdir = pdir / "baseline"
            if bdir.exists() and not is_reparse_point(bdir):
                for bf in bdir.rglob("*"):
                    if bf.is_file() and bf.suffix != ".md":
                        errors.append(f"E06: {bf.relative_to(vault).as_posix()}: недопустимый файл в baseline/")

            defined_items: set[str] = set()
            charter_p = bdir / "CHARTER.md"
            if charter_p.exists() and not is_reparse_point(charter_p):
                cfm, cbody, _ = parse_frontmatter(charter_p.read_text(encoding="utf-8"))
                if cbody:
                    for m in ITEM_DEF_RE.finditer(normalize_text(cbody)):
                        defined_items.add(m.group(1))

            arch_p = bdir / "ARCHITECTURE.md"
            if arch_p.exists() and not is_reparse_point(arch_p):
                _, abody, _ = parse_frontmatter(arch_p.read_text(encoding="utf-8"))
                b_sec = _extract_section_body(abody, "## Границы")
                if b_sec is None:
                    errors.append(f"E01: 30-projects/{pname}/baseline/ARCHITECTURE.md: отсутствует ## Границы")
                elif len(normalize_text(b_sec)) > 1000:
                    errors.append(f"E07: 30-projects/{pname}/baseline/ARCHITECTURE.md: ## Границы > 1000 символов")

            sub_root = pdir / "sub"
            actual_subs = sorted(
                d.name for d in sub_root.iterdir() if d.is_dir() and not is_reparse_point(d)
            ) if sub_root.exists() and not is_reparse_point(sub_root) else []

            pjson_data: dict[str, object] | None = None
            if pjson_p.exists():
                try:
                    pjson_data = json.loads(normalize_text(pjson_p.read_text(encoding="utf-8")))
                except Exception:
                    errors.append(f"E13: 30-projects/{pname}/project.json: не разбирается как JSON")
                    pjson_data = None
                if isinstance(pjson_data, dict):
                    declared_subs = pjson_data.get("subprojects")
                    if not isinstance(declared_subs, list) or sorted(str(x) for x in declared_subs) != actual_subs:
                        errors.append(f"E13: 30-projects/{pname}/project.json: subprojects не совпадает с sub/")
                    b_meta = pjson_data.get("baseline", {})
                    b_ver = int(b_meta.get("version", 0) or 0) if isinstance(b_meta, dict) else 0
                    b_sha = str(b_meta.get("sha256", "") or "") if isinstance(b_meta, dict) else ""
                    if b_ver > 0 and b_sha != compute_baseline_sha256(pdir):
                        errors.append(f"E06: 30-projects/{pname}: хеш baseline не совпал")

            # Contracts map
            contracts_dir = pdir / "shared" / "contracts"
            contracts_ver: dict[str, int] = {}
            if contracts_dir.exists() and not is_reparse_point(contracts_dir):
                for cp in sorted(contracts_dir.glob("*.md")):
                    if not cp.is_file() or is_reparse_point(cp):
                        continue
                    cfm, _, cerr = parse_frontmatter(cp.read_text(encoding="utf-8"))
                    if cerr or not cfm:
                        continue
                    cname = cp.stem
                    try:
                        cver = int(cfm.get("version", 0))
                    except Exception:
                        cver = 0
                    if cver < 1:
                        errors.append(f"E12: {cp.relative_to(vault).as_posix()}: version должен быть >= 1")
                    contracts_ver[cname] = cver

            # Subproject checks
            for sname in actual_subs:
                sdir = sub_root / sname
                card_p = sdir / "CARD.md"
                provides_set: set[str] = set()
                if card_p.exists() and not is_reparse_point(card_p):
                    card_fm, _, _ = parse_frontmatter(card_p.read_text(encoding="utf-8"))
                    if card_fm:
                        prov = card_fm.get("provides")
                        if isinstance(prov, list):
                            for item in prov:
                                iname = str(item).strip()
                                if iname not in contracts_ver:
                                    errors.append(f"E12: {card_p.relative_to(vault).as_posix()}: provides '{iname}' без контракта")
                                provides_set.add(iname)
                        cons = card_fm.get("consumes")
                        if isinstance(cons, list):
                            for item in cons:
                                spec = str(item).strip()
                                if "@" in spec:
                                    cname, v_str = spec.split("@", 1)
                                    if cname not in contracts_ver:
                                        errors.append(f"E12: {card_p.relative_to(vault).as_posix()}: неизвестный контракт '{cname}'")
                                    else:
                                        try:
                                            req_v = int(v_str)
                                            if req_v > contracts_ver[cname]:
                                                errors.append(f"E12: {card_p.relative_to(vault).as_posix()}: consumes {spec} выше версии {contracts_ver[cname]}")
                                            elif req_v < contracts_ver[cname]:
                                                warnings.append(f"W03: {card_p.relative_to(vault).as_posix()}: отставание от контракта {cname} (v{req_v} < v{contracts_ver[cname]})")
                                        except ValueError:
                                            errors.append(f"E12: {card_p.relative_to(vault).as_posix()}: неверная версия '{spec}'")
                                else:
                                    if spec not in contracts_ver:
                                        errors.append(f"E12: {card_p.relative_to(vault).as_posix()}: неизвестный контракт '{spec}'")

                # Collect handoffs
                ho_dir = sdir / "handoff"
                handoffs: list[tuple[str, str]] = []
                if ho_dir.exists() and not is_reparse_point(ho_dir):
                    for hp in sorted(ho_dir.glob("*.md")):
                        if not hp.is_file() or is_reparse_point(hp):
                            continue
                        hfm, _, _ = parse_frontmatter(hp.read_text(encoding="utf-8"))
                        if hfm:
                            handoffs.append((str(hfm.get("task", "")).strip(), str(hfm.get("result", "")).strip()))

                claimed_ids: list[str] = []
                t_dir = sdir / "tasks"
                if t_dir.exists() and not is_reparse_point(t_dir):
                    for tp in sorted(t_dir.glob("*.md")):
                        if not tp.is_file() or is_reparse_point(tp):
                            continue
                        trel = tp.relative_to(vault).as_posix()
                        tfm, _, _ = parse_frontmatter(tp.read_text(encoding="utf-8"))
                        if not tfm:
                            continue
                        tid = str(tfm.get("id", tp.stem)).strip()
                        tstate = str(tfm.get("state", "")).strip()
                        if tstate == "claimed":
                            claimed_ids.append(tid)

                        for field in ("serves", "constraints"):
                            arr = tfm.get(field)
                            if isinstance(arr, list):
                                for ref_code in arr:
                                    rc = str(ref_code).strip()
                                    if rc and rc not in defined_items:
                                        errors.append(f"E08: {trel}: {field} ссылается на несуществующий пункт '{rc}'")

                        rif = tfm.get("read_if_needed")
                        if isinstance(rif, list):
                            for rpath in rif:
                                rp_str = str(rpath).strip()
                                if rp_str:
                                    resolved_r = safe_resolve_inside(pdir, rp_str)
                                    if resolved_r and resolved_r.exists() and resolved_r.is_file():
                                        r_len = len(normalize_text(resolved_r.read_text(encoding="utf-8")))
                                        if r_len > 8000:
                                            errors.append(f"E07: {rp_str}: файл из read_if_needed длиннее 8000 символов ({r_len})")

                        if tstate == "done":
                            has_done_ho = any(ht == tid and hr == "done" for ht, hr in handoffs)
                            if not has_done_ho:
                                errors.append(f"E09: {trel}: задача {tid} в состоянии done без handoff done")

                if len(claimed_ids) > 1:
                    errors.append(f"E10: 30-projects/{pname}/sub/{sname}: несколько задач claimed ({', '.join(claimed_ids)})")

                in_prog_tasks = [ht for ht, hr in handoffs if hr == "in_progress"]
                if set(claimed_ids) != set(in_prog_tasks):
                    errors.append(f"E15: 30-projects/{pname}/sub/{sname}: несогласованность claimed и handoff in_progress")

            # Requests checks (E12)
            req_dir = pdir / "shared" / "requests"
            if req_dir.exists() and not is_reparse_point(req_dir):
                for rqp in sorted(req_dir.glob("*.md")):
                    if not rqp.is_file() or is_reparse_point(rqp):
                        continue
                    rqfm, _, _ = parse_frontmatter(rqp.read_text(encoding="utf-8"))
                    if rqfm:
                        to_sub = str(rqfm.get("to", "")).strip()
                        if to_sub and to_sub not in actual_subs:
                            errors.append(f"E12: {rqp.relative_to(vault).as_posix()}: неизвестный адресат '{to_sub}'")

    # E14 secret scan on git ls-files -co --exclude-standard
    try:
        ls_res = subprocess.run(
            ["git", "-C", str(vault), "ls-files", "-co", "--exclude-standard"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if ls_res.returncode == 0:
            for rel_line in ls_res.stdout.splitlines():
                rel_p = rel_line.strip()
                if not rel_p or is_forbidden_rel_path(rel_p):
                    continue
                fp = vault / rel_p
                if not fp.is_file() or is_reparse_point(fp):
                    continue
                try:
                    content = fp.read_text(encoding="utf-8")
                except UnicodeDecodeError:
                    continue
                for lineno, sig_name in scan_secret_lines(content):
                    errors.append(f"E14: {rel_p}:{lineno}: обнаружена сигнатура {sig_name}")
    except Exception:
        pass

    for msg in (errors + warnings)[:30]:
        print(msg)
    print(f"lint: ошибок {len(errors)}, предупреждений {len(warnings)}")
    return EXIT_ERROR if errors else EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())

STATE_MAX_LINES = 30

def _check_global_state_limit(root: Path) -> list[str]:
    st = root / '00-context' / 'STATE.md'
    if not st.exists():
        return []
    cnt = len(st.read_text(encoding='utf-8', errors='replace').splitlines())
    if cnt > STATE_MAX_LINES:
        return [f'E07: 00-context/STATE.md: превышен лимит строк ({cnt} > {STATE_MAX_LINES})']
    return []

