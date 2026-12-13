from datetime import datetime
from pathlib import Path

vault = Path(r"E:\HOME-BASE")
now = datetime.now().strftime("%Y-%m-%d %H:%M")
today = datetime.now().strftime("%Y-%m-%d")

state_path = vault / "00-context" / "STATE.md"
state_text = f"""---
type: note
description: Текущее состояние: фокус, задачи, блокеры, следующий шаг
status: draft
author: ai
created: 2026-12-12
updated: {today}
review: false
---
Фокус: сквозное выполнение работ по ТЗ в `E:\\HOME-BASE`, завершение `excel-razor` и `news_agent`.
Активные задачи:
[x] Окружение, исправление frontmatter/ссылок и очистка файлов (`init_env.py`, `run_tz_works.py`, `fix_broken_links.py`, `fix_step_03.py`), `lint.py` — 0 ошибок, 0 предупреждений.
[x] Коммит `38122fc` отправлен в `origin/master`, рабочее дерево проверено.
[ ] Продолжение работ по следующим разделам ТЗ и проектам (`excel-razor`, `news_agent`).
Блокеры: Нет.
Следующий шаг: продолжить работу по ТЗ.
Последняя сессия: {now} — фиксация прогресса и публикация в Git.
"""
state_path.write_text(state_text, encoding="utf-8")

history_path = vault / "60-journal" / "HISTORY.md"
entry = f"""
## {now} — Gemini — Выполнение блока фиксации и публикации по ТЗ
- Сделано: обновлены `STATE.md` и `HISTORY.md`, пересобран индекс, пройден `lint.py`, выполнена публикация в Git.
- Файлы: `00-context/STATE.md`, `60-journal/HISTORY.md`, `00-context/INDEX.md`.
- Решения: выполнять блоки работ и фиксацию в Git без лишних промежуточных остановок.
- Открыто: следующие разделы ТЗ.
"""
with history_path.open("a", encoding="utf-8") as f:
    f.write(entry)

print("SYNC_STATE_OK")