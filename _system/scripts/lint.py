"""Проверка хранилища: frontmatter, допустимые значения, битые ссылки, размер STATE, просроченный review.
Код выхода 1, если есть ошибки (ERR). Предупреждения (WARN) не роняют."""
import re
import sys
from datetime import date
from common import VAULT, iter_notes, read_frontmatter, utf8_console

utf8_console()
REQUIRED = ["type", "description", "status", "author"]
TYPES = {"note", "pattern", "tool", "concept", "decision", "source", "project", "moc"}
STATUSES = {"draft", "verified", "stale"}
AUTHORS = {"human", "ai"}
STATE_MAX = 60

errors, warns = [], []
names = {p.stem.lower() for p in VAULT.rglob("*.md") if ".obsidian" not in p.parts}
names |= {p.relative_to(VAULT).with_suffix("").as_posix().lower()
          for p in VAULT.rglob("*.md") if ".obsidian" not in p.parts}
files_any = {p.name.lower() for p in VAULT.rglob("*") if p.is_file()}

for p in iter_notes():
    rel = p.relative_to(VAULT).as_posix()
    fm, text = read_frontmatter(p)
    if fm is None:
        errors.append(f"{rel}: нет frontmatter")
        fm = {}
    else:
        for k in REQUIRED:
            if not fm.get(k):
                errors.append(f"{rel}: пустое поле '{k}'")
        if fm.get("type") and fm["type"] not in TYPES:
            errors.append(f"{rel}: type='{fm['type']}' не из {sorted(TYPES)}")
        if fm.get("status") and fm["status"] not in STATUSES:
            errors.append(f"{rel}: status='{fm['status']}' не из {sorted(STATUSES)}")
        if fm.get("author") and fm["author"] not in AUTHORS:
            errors.append(f"{rel}: author='{fm['author']}' не из {sorted(AUTHORS)}")
        rv = fm.get("review", "")
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", rv) and rv < date.today().isoformat():
            warns.append(f"{rel}: просрочен review {rv}")
    if rel.startswith("10-notes/") and fm.get("status") == "draft":
        warns.append(f"{rel}: draft в 10-notes (место черновика — inbox/)")
    body = re.sub(r"```.*?```", "", text, flags=re.S)
    for link in re.findall(r"\[\[([^\]|#]+)", body):
        t = link.strip()
        if t.lower() in names or t.lower() in files_any or t.lower().removesuffix(".md") in names:
            continue
        errors.append(f"{rel}: битая ссылка [[{t}]]")

state = VAULT / "00-context" / "STATE.md"
if state.exists():
    n = len(state.read_text(encoding="utf-8-sig").splitlines())
    if n > STATE_MAX:
        errors.append(f"00-context/STATE.md: {n} строк > {STATE_MAX}")

for w in warns:
    print("WARN", w)
for e in errors:
    print("ERR ", e)
print(f"lint: ошибок {len(errors)}, предупреждений {len(warns)}")
sys.exit(1 if errors else 0)
