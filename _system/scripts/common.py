"""Общие функции для build_index.py и lint.py. Только стандартная библиотека."""
import re
import sys
from pathlib import Path

VAULT = Path(__file__).resolve().parents[2]
NOTE_DIRS = ["00-context", "10-notes", "20-maps", "30-projects",
             "40-decisions", "50-sources", "60-journal", "inbox"]
SKIP_PARTS = {"daily", "history"}  # дневник пользователя и архив журнала не индексируем


def utf8_console():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass


def iter_notes():
    for d in NOTE_DIRS:
        base = VAULT / d
        if not base.exists():
            continue
        for p in sorted(base.rglob("*.md")):
            if SKIP_PARTS & set(p.relative_to(VAULT).parts):
                continue
            yield p


def read_frontmatter(path):
    """Возвращает (dict|None, текст). Простой разбор `key: value` без PyYAML."""
    text = path.read_text(encoding="utf-8-sig")
    m = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n?", text, re.S)
    if not m:
        return None, text
    fm = {}
    for line in m.group(1).splitlines():
        if ":" in line and not line.startswith((" ", "\t", "-")):
            k, v = line.split(":", 1)
            fm[k.strip()] = v.strip().strip('"').strip("'")
    return fm, text
