from pathlib import Path

vault = Path(r"E:\HOME-BASE")

tz_path = vault / "inbox" / "TZ-context-store-v1.2.md"
if tz_path.exists():
    raw = tz_path.read_text(encoding="utf-8")
    if not raw.lstrip().startswith("---"):
        fm = """---
type: source
description: Техническое задание на построение и проверку базы контекста
status: draft
author: human
created: 2026-12-12
updated: 2026-12-13
review: false
---
"""
        tz_path.write_text(fm + raw, encoding="utf-8")

nr_path = vault / "30-projects" / "news_agent" / "README.md"
if nr_path.exists():
    nr_text = nr_path.read_text(encoding="utf-8")
    nr_path.write_text(nr_text.replace("[[PASSPORT]]", "`[[PASSPORT]]`"), encoding="utf-8")

print("WORKS_TZ_OK")
