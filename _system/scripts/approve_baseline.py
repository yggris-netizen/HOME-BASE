#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from store_common import (
    atomic_write_text,
    compute_baseline_sha256,
    configure_utf8_stdio,
    is_reparse_point,
    parse_frontmatter,
)

NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Утверждение baseline проекта")
    parser.add_argument("project", help="Имя проекта в 30-projects/")
    parser.add_argument("--vault", default=None, help="Путь к корню хранилища")
    args = parser.parse_args(argv)

    if not NAME_RE.match(args.project):
        print("E01: некорректное имя проекта", file=sys.stderr)
        return 1

    if not sys.stdin.isatty():
        print("отказ: требуется интерактивный терминал", file=sys.stderr)
        return 1

    vault = Path(args.vault).resolve() if args.vault else Path(__file__).resolve().parents[2]
    proj_dir = vault / "30-projects" / args.project
    pjson_path = proj_dir / "project.json"
    bdir = proj_dir / "baseline"
    if not pjson_path.exists() or not bdir.exists() or is_reparse_point(bdir):
        print("E01: проект или baseline не найден", file=sys.stderr)
        return 1

    data = json.loads(pjson_path.read_text(encoding="utf-8"))
    cur_ver = int(data.get("baseline", {}).get("version", 0))
    next_ver = cur_ver + 1

    if cur_ver >= 1:
        dec_dir = proj_dir / "decisions"
        has_adr = False
        if dec_dir.exists() and not is_reparse_point(dec_dir):
            for dp in dec_dir.glob("*.md"):
                if dp.is_file() and not is_reparse_point(dp):
                    dfm, _, derr = parse_frontmatter(dp.read_text(encoding="utf-8"))
                    if not derr and dfm and str(dfm.get("baseline_version", "")).strip():
                        has_adr = True
                        break
        if not has_adr:
            print("отказ: после версии 1 требуется ADR с полем baseline_version", file=sys.stderr)
            return 1

    md_files = sorted(
        [f for f in bdir.rglob("*.md") if f.is_file() and not is_reparse_point(f)],
        key=lambda x: x.relative_to(bdir).as_posix(),
    )
    digest = compute_baseline_sha256(proj_dir)

    print(f"Проект: {args.project}")
    print(f"Новая версия baseline: {next_ver}")
    print(f"SHA-256: {digest}")
    print("Файлы baseline:")
    for f in md_files:
        print(f"  - {f.relative_to(bdir).as_posix()}")

    try:
        typed = input("Введите имя проекта для подтверждения: ").strip()
    except EOFError:
        typed = ""

    if typed != args.project:
        print("отмена: имя проекта не совпало", file=sys.stderr)
        return 1

    data["baseline"] = {"version": next_ver, "sha256": digest}
    atomic_write_text(pjson_path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    print(f"Утверждён baseline v{next_ver}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
