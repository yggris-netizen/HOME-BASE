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
[x] `excel-razor`: коммит `88d6301`, портативная сборка проверена.
[x] `news_agent`: создан `30-projects/news_agent/README.md`, исправлены ссылки.
Блокеры: Нет.
Следующий шаг: проверить `lint.py` и выполнить `git push` в `excel-razor` и `HOME-BASE`.
Последняя сессия: {now} — инициализация окружения и обновление журнала.

AKB (12-12): pdfflow шаги 1–5 в git (тесты 485). Правки 5c/5d: оглавление по Y, `needs_review` снижен до 10.
Не подтверждено: Groq не проверялся, Gemini 503.

Геополитрук (12-12): ветка `feature/merge-bots` (`2536df5`). В `seen_videos.db` 6 задач в `processing`.
Не подтверждено: старт бота на текущем `.env`, хвост `config.py`.
"""
state_path.write_text(state_text, encoding="utf-8")

history_path = vault / "60-journal" / "HISTORY.md"
entry = f"""
## {now} — Gemini — Инициализация окружения и обновление состояния
- Сделано: выполнен `init_env.py` для структуры каталогов, `.gitignore` и `.env.local`; обновлены `STATE.md` и `HISTORY.md`.
- Файлы: `_system/scripts/init_env.py`, `00-context/STATE.md`, `60-journal/HISTORY.md`.
- Решения: локальное окружение подготавливается скриптами из корня репозитория.
- Открыто: проверка `build_index.py` и `lint.py`, затем `git push`.
"""
with history_path.open("a", encoding="utf-8") as f:
    f.write(entry)

print("LOG_STEP_OK")
