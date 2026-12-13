from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
import sys

from store_common import (
    EXIT_OK,
    atomic_write_text,
    configure_utf8_stdio,
    is_forbidden_rel_path,
    is_reparse_point,
    parse_frontmatter,
    read_text_safe,
)

SCAN_DIRS = [
    "00-context",
    "10-notes",
    "20-maps",
    "30-projects",
    "40-decisions",
    "50-sources",
    "60-journal",
    "inbox",
]


def _should_skip(rel_posix: str, is_sub_history: bool) -> bool:
    parts = [p for p in rel_posix.replace("\\", "/").split("/") if p]
    if any(part in {"tasks", "handoff", "_system", "_private", "_archive", ".git"} for part in parts):
        return True
    if is_sub_history:
        return True
    if is_forbidden_rel_path(rel_posix):
        return True
    return False


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(prog="build_index.py")
    parser.add_argument("--vault", default=None)
    args = parser.parse_args(argv)

    vault = Path(args.vault).resolve() if args.vault else Path(__file__).resolve().parents[2]
    entries: list[tuple[str, str]] = []

    for root_name in SCAN_DIRS:
        rdir = vault / root_name
        if not rdir.exists() or is_reparse_point(rdir):
            continue
        for md in sorted(rdir.rglob("*.md"), key=lambda p: p.relative_to(vault).as_posix()):
            if not md.is_file() or is_reparse_point(md):
                continue
            rel = md.relative_to(vault).as_posix()
            if rel == "00-context/INDEX.md":
                continue
            is_sub_hist = "/sub/" in rel and md.name == "HISTORY.md"
            if _should_skip(rel, is_sub_hist):
                continue
            raw = read_text_safe(md)
            if raw is None:
                continue
            fm, _, err = parse_frontmatter(raw)
            if err or not fm:
                continue
            desc = str(fm.get("description", "")).strip()
            entries.append((rel, desc))

    entries.sort(key=lambda x: x[0])
    body_lines = [f"- [[{rel}]] — {desc}" if desc else f"- [[{rel}]]" for rel, desc in entries]
    body_text = "\n".join(body_lines) + ("\n" if body_lines else "")

    index_path = vault / "00-context" / "INDEX.md"
    if index_path.exists():
        old_fm, old_body, old_err = parse_frontmatter(index_path.read_text(encoding="utf-8"))
        if not old_err and old_fm and old_body.strip() == body_text.strip():
            print(f"INDEX.md: {len(entries)} заметок (без изменений)")
            return EXIT_OK

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    full_text = (
        f"---\n"
        f"type: map\n"
        f"description: Индекс заметок и документов хранилища\n"
        f"status: draft\n"
        f"author: ai\n"
        f"updated: {today}\n"
        f"---\n"
        f"{body_text}"
    )
    atomic_write_text(index_path, full_text)
    print(f"INDEX.md: {len(entries)} заметок -> {index_path}")
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
