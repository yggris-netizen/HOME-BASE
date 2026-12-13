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
Фокус: подготовка окружения `HOME-BASE`, `news_agent` и завершение `excel-razor`.
Активные задачи:
[x] Инициализировано окружение в `E:\\HOME-BASE` (`init_env.py`, `.gitignore`, `.env.local`).
[x] Исправлены frontmatter и ссылки по ТЗ (`run_tz_works.py`, `fix_broken_links.py`), `lint.py` прошёл (0 ошибок, 0 предупреждений).
[x] `excel-razor`: коммит `88d6301`, портативная сборка проверена.
[x] `news_agent`: создан `30-projects/news_agent/README.md`, исправлены ссылки.
Блокеры: Нет.
Следующий шаг: выполнить `git push` в `excel-razor` и `HOME-BASE`, разобрать зависшие `processing` в `news_agent`.
Последняя сессия: {now} — исправление ошибок `lint.py` и обновление журналов.

AKB (12-12): pdfflow шаги 1–5 в git (тесты 485). Правки 5c/5d: оглавление по Y, `needs_review` снижен до 10.
Не подтверждено: Groq не проверялся, Gemini 503.

Геополитрук (12-12): ветка `feature/merge-bots` (`2536df5`). В `seen_videos.db` 6 задач в `processing`.
Не подтверждено: старт бота на текущем `.env`, хвост `config.py`.
"""
state_path.write_text(state_text, encoding="utf-8")

history_path = vault / "60-journal" / "HISTORY.md"
entry = f"""
## {now} — Gemini — Исправление ошибок lint.py по ТЗ
- Сделано: выполнены `run_tz_works.py` и `fix_broken_links.py`, обновлены `STATE.md` и `HISTORY.md`, пересобран индекс и пройден `lint.py` (0 ошибок, 0 предупреждений).
- Файлы: `inbox/TZ-context-store-v1.2.md`, `30-projects/news_agent/README.md`, `00-context/STATE.md`, `60-journal/HISTORY.md`, `00-context/INDEX.md`.
- Решения: сохранять содержание ТЗ для проверки, устраняя ошибки frontmatter и ссылок скриптами.
- Открыто: `git push` в `excel-razor` и `HOME-BASE`, разбор зависших задач `news_agent`.
"""
with history_path.open("a", encoding="utf-8") as f:
    f.write(entry)

print("LOG_LINT_OK")
