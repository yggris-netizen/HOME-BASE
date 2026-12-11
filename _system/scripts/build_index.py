"""Собирает 00-context/INDEX.md: одна строка на заметку (ссылка — description)."""
from datetime import date
from common import VAULT, iter_notes, read_frontmatter, utf8_console

utf8_console()
OUT = VAULT / "00-context" / "INDEX.md"

groups = {}
count = 0
for p in iter_notes():
    if p == OUT:
        continue
    fm, _ = read_frontmatter(p)
    fm = fm or {}
    rel = p.relative_to(VAULT)
    desc = fm.get("description") or "⚠ нет description"
    meta = ", ".join(x for x in (fm.get("type"), fm.get("status")) if x)
    groups.setdefault(rel.parts[0], []).append(
        f"- [[{rel.with_suffix('').as_posix()}|{p.stem}]] — {desc}" + (f" ({meta})" if meta else ""))
    count += 1

lines = ["---", "type: note",
         "description: Автоиндекс всех заметок — генерируется build_index.py, руками не править",
         "status: verified", "author: ai", f"updated: {date.today()}", "---",
         "# INDEX", "", f"Заметок: {count}. Обновлено: {date.today()}.", ""]
for g in sorted(groups):
    lines += [f"## {g}", *groups[g], ""]

OUT.write_text("\n".join(lines), encoding="utf-8")
print(f"INDEX.md: {count} заметок -> {OUT}")
