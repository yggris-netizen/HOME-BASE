from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

from store_common import (
    EXIT_ERROR,
    EXIT_HASH,
    EXIT_LIMIT,
    EXIT_LOCKED,
    EXIT_OK,
    NAME_RE,
    TASK_ID_RE,
    acquire_subproject_lock,
    atomic_write_text,
    compute_baseline_sha256,
    configure_utf8_stdio,
    is_reparse_point,
    normalize_text,
    parse_frontmatter,
    safe_resolve_inside,
)

MAX_PACKAGE_CHARS = 12000


def _read_md(path: Path) -> tuple[dict[str, object], str]:
    raw = path.read_text(encoding="utf-8")
    fm, body, err = parse_frontmatter(raw)
    if err or fm is None:
        raise ValueError(f"{path}: {err or 'E01'}")
    return fm, body.strip()


def _extract_section(body: str, heading: str) -> str:
    lines = normalize_text(body).split("\n")
    target = heading.strip()
    start = None
    for idx, line in enumerate(lines):
        if line.strip() == target:
            start = idx + 1
            break
    if start is None:
        return ""
    out: list[str] = []
    for line in lines[start:]:
        if line.startswith("## "):
            break
        out.append(line)
    return "\n".join(out).strip()


def _extract_g_items(charter_body: str) -> list[str]:
    items: list[str] = []
    for line in normalize_text(charter_body).split("\n"):
        s = line.strip()
        if re.match(r"^-\s+G[0-9]+\b", s):
            items.append(s)
    return items


def _compact_sections(body: str, filter_ok_verdicts: bool) -> str:
    lines = normalize_text(body).split("\n")
    sections: list[tuple[str, list[str]]] = []
    cur_title: str | None = None
    cur_lines: list[str] = []
    for line in lines:
        if line.startswith("## "):
            if cur_title is not None:
                sections.append((cur_title, cur_lines))
            cur_title = line.strip()
            cur_lines = []
        elif cur_title is not None:
            cur_lines.append(line)
    if cur_title is not None:
        sections.append((cur_title, cur_lines))

    kept: list[str] = []
    for title, sec_lines in sections:
        cleaned = [l.rstrip() for l in sec_lines if l.strip()]
        if not cleaned:
            continue
        if len(cleaned) == 1 and cleaned[0].lstrip("- ").strip().lower() in {"нет", "none", "—", "-"}:
            continue
        if filter_ok_verdicts and title == "## Сверка":
            filtered: list[str] = []
            for item in cleaned:
                low = item.lower()
                if "ok" in low and not any(k in low for k in ("отклонение", "нужно решение", "не-ok", "fail")):
                    continue
                filtered.append(item)
            if not filtered:
                continue
            kept.append(title)
            kept.extend(filtered)
        else:
            kept.append(title)
            kept.extend(cleaned)
    return "\n".join(kept).strip()


def _find_latest_handoff(handoff_dir: Path, task_id: str | None) -> Path | None:
    if not handoff_dir.exists() or is_reparse_point(handoff_dir):
        return None
    candidates: list[tuple[str, str, Path]] = []
    for p in handoff_dir.glob("*.md"):
        if not p.is_file() or is_reparse_point(p):
            continue
        try:
            fm, _ = _read_md(p)
        except ValueError:
            continue
        if task_id and str(fm.get("task", "")).strip() != task_id:
            continue
        started = str(fm.get("started_at", "")).strip()
        candidates.append((started, p.name, p))
    if not candidates and task_id:
        for p in handoff_dir.glob("*.md"):
            if not p.is_file() or is_reparse_point(p):
                continue
            try:
                fm, _ = _read_md(p)
            except ValueError:
                continue
            started = str(fm.get("started_at", "")).strip()
            candidates.append((started, p.name, p))
    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0], item[1]))
    return candidates[-1][2]


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(prog="ctx.py")
    parser.add_argument("--vault", default=None)
    parser.add_argument("target")
    parser.add_argument("task_id", nargs="?")
    parser.add_argument("--stats", action="store_true")
    args = parser.parse_args(argv)

    vault = Path(args.vault).resolve() if args.vault else Path(__file__).resolve().parents[2]
    if "/" not in args.target:
        print("E01: ожидается формат <project>/<sub>", file=sys.stderr)
        return EXIT_ERROR
    proj_name, sub_name = args.target.split("/", 1)
    if not NAME_RE.match(proj_name) or not NAME_RE.match(sub_name):
        print("E01: некорректное имя проекта или подпроекта", file=sys.stderr)
        return EXIT_ERROR
    if args.task_id and not TASK_ID_RE.match(args.task_id):
        print("E01: некорректный идентификатор задачи", file=sys.stderr)
        return EXIT_ERROR

    proj_dir = safe_resolve_inside(vault, f"30-projects/{proj_name}")
    if proj_dir is None or not proj_dir.exists() or not proj_dir.is_dir():
        print("E01: проект не найден", file=sys.stderr)
        return EXIT_ERROR
    sub_dir = safe_resolve_inside(vault, f"30-projects/{proj_name}/sub/{sub_name}")
    if sub_dir is None or not sub_dir.exists() or not sub_dir.is_dir():
        print("E01: подпроект не найден", file=sys.stderr)
        return EXIT_ERROR

    cache_path = vault / "_system" / "cache" / f"{proj_name}__{sub_name}.md"

    def _cleanup_cache() -> None:
        if cache_path.exists() and not is_reparse_point(cache_path):
            try:
                cache_path.unlink()
            except OSError:
                pass

    try:
        lock_ctx = acquire_subproject_lock(sub_dir)
    except RuntimeError as exc:
        _cleanup_cache()
        print(str(exc), file=sys.stderr)
        return EXIT_ERROR

    try:
        with lock_ctx:
            card_path = sub_dir / "CARD.md"
            arch_path = proj_dir / "baseline" / "ARCHITECTURE.md"
            charter_path = proj_dir / "baseline" / "CHARTER.md"
            pjson_path = proj_dir / "project.json"

            if not card_path.exists() or is_reparse_point(card_path):
                _cleanup_cache()
                print("E01: отсутствует CARD.md", file=sys.stderr)
                return EXIT_ERROR
            if not arch_path.exists() or is_reparse_point(arch_path):
                _cleanup_cache()
                print("E01: отсутствует baseline/ARCHITECTURE.md", file=sys.stderr)
                return EXIT_ERROR

            try:
                card_fm, card_body = _read_md(card_path)
                _, arch_body = _read_md(arch_path)
            except ValueError as exc:
                _cleanup_cache()
                print(str(exc), file=sys.stderr)
                return EXIT_ERROR

            boundaries = _extract_section(arch_body, "## Границы")
            if not boundaries:
                _cleanup_cache()
                print("E01: отсутствует раздел ## Границы в ARCHITECTURE.md", file=sys.stderr)
                return EXIT_ERROR

            baseline_ver = 0
            expected_sha = ""
            if pjson_path.exists() and not is_reparse_point(pjson_path):
                try:
                    pjson = json.loads(normalize_text(pjson_path.read_text(encoding="utf-8")))
                    b_info = pjson.get("baseline", {}) if isinstance(pjson, dict) else {}
                    baseline_ver = int(b_info.get("version", 0) or 0)
                    expected_sha = str(b_info.get("sha256", "") or "")
                except Exception:
                    _cleanup_cache()
                    print("E13: некорректный project.json", file=sys.stderr)
                    return EXIT_ERROR

            actual_sha = compute_baseline_sha256(proj_dir)
            if baseline_ver > 0 and expected_sha != actual_sha:
                _cleanup_cache()
                print("E06: хеш baseline не совпал при version > 0", file=sys.stderr)
                return EXIT_HASH

            g_items: list[str] = []
            if charter_path.exists() and not is_reparse_point(charter_path):
                try:
                    _, charter_body = _read_md(charter_path)
                    g_items = _extract_g_items(charter_body)
                except ValueError:
                    pass

            tasks_dir = sub_dir / "tasks"
            handoff_dir = sub_dir / "handoff"
            claimed_tasks: list[str] = []
            task_records: dict[str, tuple[dict[str, object], str]] = {}
            if tasks_dir.exists() and not is_reparse_point(tasks_dir):
                for tp in sorted(tasks_dir.glob("*.md")):
                    if not tp.is_file() or is_reparse_point(tp):
                        continue
                    try:
                        tfm, tbody = _read_md(tp)
                    except ValueError:
                        continue
                    tid = str(tfm.get("id", tp.stem)).strip()
                    task_records[tid] = (tfm, tbody)
                    if str(tfm.get("state", "")).strip() == "claimed":
                        claimed_tasks.append(tid)

            in_progress_handoffs: list[str] = []
            if handoff_dir.exists() and not is_reparse_point(handoff_dir):
                for hp in sorted(handoff_dir.glob("*.md")):
                    if not hp.is_file() or is_reparse_point(hp):
                        continue
                    try:
                        hfm, _ = _read_md(hp)
                    except ValueError:
                        continue
                    if str(hfm.get("result", "")).strip() == "in_progress":
                        in_progress_handoffs.append(str(hfm.get("task", "")).strip())

            inconsistent = False
            if bool(claimed_tasks) != bool(in_progress_handoffs):
                inconsistent = True
            for tid in claimed_tasks:
                if tid not in in_progress_handoffs:
                    inconsistent = True

            ver_line = f"версия линии: {baseline_ver}" + (" (ЛИНИЯ НЕ УТВЕРЖДЕНА)" if baseline_ver == 0 else "")
            sec1 = f"# 1. Контекст\nпроект: {proj_name} | подпроект: {sub_name} | {ver_line}"

            sec2_lines = ["## 2. Генеральная линия (G)"]
            sec2_lines.extend(g_items)
            sec2 = "\n".join(sec2_lines)

            sec3 = f"## 3. Границы\n{boundaries}"

            card_lines = ["## 4. Карточка подпроекта"]
            for k in ("repo", "branch", "provides", "consumes"):
                v = card_fm.get(k)
                if isinstance(v, list) and v:
                    card_lines.append(f"{k}: {', '.join(str(x) for x in v)}")
                elif isinstance(v, str) and v.strip():
                    card_lines.append(f"{k}: {v.strip()}")
            if card_body:
                card_lines.append(card_body)
            sec4 = "\n".join(card_lines)

            sec5_lines = ["## 5. Задача"]
            read_if_needed_refs: list[str] = []
            if args.task_id:
                if args.task_id not in task_records:
                    _cleanup_cache()
                    print(f"E01: задача {args.task_id} не найдена", file=sys.stderr)
                    return EXIT_ERROR
                tfm, tbody = task_records[args.task_id]
                for field in ("id", "description", "state", "owner", "claimed_at", "serves", "constraints", "check"):
                    val = tfm.get(field)
                    if isinstance(val, list):
                        if val:
                            sec5_lines.append(f"{field}: {', '.join(str(x) for x in val)}")
                    elif isinstance(val, str) and val.strip():
                        sec5_lines.append(f"{field}: {val.strip()}")
                if tbody:
                    sec5_lines.append(tbody)
                rif = tfm.get("read_if_needed")
                if isinstance(rif, list):
                    read_if_needed_refs = [str(x).strip() for x in rif if str(x).strip()]
            else:
                open_tasks = [
                    (tid, tfm)
                    for tid, (tfm, _) in sorted(task_records.items(), key=lambda item: item[0])
                    if str(tfm.get("state", "")).strip() == "open"
                ]
                for tid, tfm in open_tasks:
                    desc = str(tfm.get("description", "")).strip()
                    sec5_lines.append(f"- {tid}: {desc}")
            sec5 = "\n".join(sec5_lines)

            sec6_lines = ["## 6. Состояние подпроекта"]
            sub_state_path = sub_dir / "STATE.md"
            if sub_state_path.exists() and not is_reparse_point(sub_state_path):
                try:
                    sfm, sbody = _read_md(sub_state_path)
                    s_commit = str(sfm.get("commit", "")).strip()
                    if s_commit:
                        sec6_lines.append(f"commit: {s_commit}")
                    comp_s = _compact_sections(sbody, filter_ok_verdicts=False)
                    if comp_s:
                        sec6_lines.append(comp_s)
                except ValueError:
                    pass
            sec6 = "\n".join(sec6_lines)

            sec7_lines = ["## 7. Handoff"]
            latest_ho = _find_latest_handoff(handoff_dir, args.task_id)
            if latest_ho is not None:
                try:
                    hfm, hbody = _read_md(latest_ho)
                    for hfield in ("result", "agent", "commit", "started_at"):
                        hval = str(hfm.get(hfield, "")).strip()
                        if hval:
                            sec7_lines.append(f"{hfield}: {hval}")
                    comp_h = _compact_sections(hbody, filter_ok_verdicts=True)
                    if comp_h:
                        sec7_lines.append(comp_h)
                except ValueError:
                    pass
            sec7 = "\n".join(sec7_lines)

            sec8_lines = ["## 8. Запросы и ссылки"]
            req_dir = proj_dir / "shared" / "requests"
            if req_dir.exists() and not is_reparse_point(req_dir):
                open_reqs: list[tuple[int, str, str]] = []
                for rp in sorted(req_dir.glob("*.md")):
                    if not rp.is_file() or is_reparse_point(rp):
                        continue
                    try:
                        rfm, _ = _read_md(rp)
                    except ValueError:
                        continue
                    if str(rfm.get("to", "")).strip() == sub_name and str(rfm.get("state", "")).strip() == "open":
                        m_num = re.search(r"([0-9]+)", rp.stem)
                        num = int(m_num.group(1)) if m_num else 999999
                        desc = str(rfm.get("description", "")).strip()
                        open_reqs.append((num, rp.stem, desc))
                open_reqs.sort(key=lambda x: (x[0], x[1]))
                for _, stem, desc in open_reqs:
                    sec8_lines.append(f"- запрос {stem}: {desc}")

            for rel_ref in read_if_needed_refs:
                target_p = safe_resolve_inside(proj_dir, rel_ref)
                if target_p and target_p.exists() and target_p.is_file():
                    try:
                        rfm, rbody = _read_md(target_p)
                        rdesc = str(rfm.get("description", "")).strip()
                        rlen = len(normalize_text(rbody))
                        sec8_lines.append(f"- {rel_ref}, {rdesc}, {rlen}")
                    except ValueError:
                        rlen = len(normalize_text(target_p.read_text(encoding="utf-8")))
                        sec8_lines.append(f"- {rel_ref}, , {rlen}")

            consumes = card_fm.get("consumes")
            if isinstance(consumes, list):
                for c_item in sorted(str(x).strip() for x in consumes if str(x).strip()):
                    c_name = c_item.split("@", 1)[0]
                    c_path = safe_resolve_inside(proj_dir, f"shared/contracts/{c_name}.md")
                    if c_path and c_path.exists() and c_path.is_file():
                        try:
                            cfm, cbody = _read_md(c_path)
                            cdesc = str(cfm.get("description", "")).strip()
                            clen = len(normalize_text(cbody))
                            cver = cfm.get("version", "")
                            sec8_lines.append(f"- shared/contracts/{c_name}.md (v{cver}), {cdesc}, {clen}")
                        except ValueError:
                            pass
            sec8 = "\n".join(sec8_lines)

            sections_map = [
                ("1", sec1),
                ("2", sec2),
                ("3", sec3),
                ("4", sec4),
                ("5", sec5),
                ("6", sec6),
                ("7", sec7),
                ("8", sec8),
            ]
            body_parts = [s for _, s in sections_map]
            if inconsistent:
                body_parts.insert(0, "НЕСОГЛАСОВАНО: нужен finish или recover")
            package_text = "\n\n".join(body_parts).strip() + "\n"

            if len(package_text) > MAX_PACKAGE_CHARS:
                _cleanup_cache()
                print(f"E07: превышен лимит пакета ({len(package_text)} > {MAX_PACKAGE_CHARS})", file=sys.stderr)
                for sec_id, s_txt in sections_map:
                    print(f"раздел {sec_id}: {len(s_txt)} символов", file=sys.stderr)
                return EXIT_LIMIT

            benchmarks = {
                "1": 200,
                "2": 700,
                "3": 1000,
                "4": 1500,
                "5": 2800,
                "6": 2000,
                "7": 3000,
                "8": 800,
            }
            for sec_id, s_txt in sections_map:
                lim = benchmarks[sec_id]
                if len(s_txt) > lim:
                    print(f"W: раздел {sec_id} превышает ориентир ({len(s_txt)} > {lim})", file=sys.stderr)

            atomic_write_text(cache_path, package_text, encoding="utf-8")
            if args.stats:
                print(f"пакет: {cache_path}")
                for sec_id, s_txt in sections_map:
                    print(f"раздел {sec_id}: {len(s_txt)}")
            else:
                sys.stdout.write(package_text)
            return EXIT_OK
    except TimeoutError as exc:
        _cleanup_cache()
        print(str(exc), file=sys.stderr)
        return EXIT_LOCKED
    except RuntimeError as exc:
        _cleanup_cache()
        print(str(exc), file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
