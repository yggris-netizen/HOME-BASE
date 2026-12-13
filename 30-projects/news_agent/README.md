---
type: project
description: Обзор проекта Геополитрук (news_agent): Telegram-бот для разбора YouTube-роликов, диаризации спикеров и извлечения прогнозов.
status: draft
author: ai
created: 2026-12-12
updated: 2026-12-12
review: false
---

# Проект: Геополитрук (news_agent)

## Цель
Автоматический выпуск в Telegram коротких разборов свежих роликов выбранных YouTube-каналов: транскрипт, спикеры по голосовому отпечатку, выжимка, проверяемые прогнозы.

## Текущий статус
- **Ветка:** `feature/merge-bots` (коммит `2536df5`, 2026-11-20).
- **Конвейер:** Очередь, Whisper, диаризация, выжимка, пост, прогнозы — код на месте.
- **Фактчекинг:** Не начат (флаги `FACT_CHECK_*` и ключ Tavily в коде есть, но не вызываются).
- **Состояние:** Бот не запускался в текущей сессии. В базе 6 задач висят в статусе `processing` (причина не разобрана). Старый корневой `README.md` в репозитории неактуален.

## Архитектура и стек
- **Язык:** Python 3.11+
- **Фреймворк:** aiogram (polling)
- **База данных:** SQLite (`seen_videos.db`), таблицы: `task_queue`, `voice_profiles`, `pending_voices`, `processed_videos`, `predictions`, `transcripts_cache`, `transcripts_raw`, `video_summaries`, `experts_seen_today`, `token_usage`.
- **Внешние сервисы:** 
  - Groq API (Whisper `whisper-large-v3`, LLM каскад: `openai/gpt-oss-20b` → `openai/gpt-oss-120b` → `qwen/qwen3.8-27b`).
  - SpeechBrain ECAPA (кластеризация голосов, порог 0.8, фильтрация шума <30с).
  - yt-dlp (загрузка аудио).
- **Конфигурация:** `config.py` (каналы: Александр Шелест, Руслан Бортник, Politeka Online, Дикий live, КАТАРСИС; лимиты, модели).

## Команды управления
Все команды выполняются из корня проекта `C:\Users\yggri\Projects\News_agent` с использованием `.venv-1`:
- Запуск бота: `.\.venv-1\Scripts\python.exe bot.py`
- Просмотр очереди: `python bot.py --queue`
- Обработка одного ролика вне очереди: `python bot.py --process <url>`
- Разметка голоса: `python scripts/register_voice.py --video <url> --start N --end M --name "..." --role author|guest`

## Следующие шаги
1. Разобраться с 6 зависшими задачами в статусе `processing` в `seen_videos.db` (сделать копию базы перед изменениями).
2. Принять решение по архитектуре: вливать фактчекинг (Бот 3) в текущий монолит или чинить конвейер выпуска как есть.
3. Переписать корневой `README.md` проекта на основе актуального паспорта.

## Связи
- `30-projects/news_agent/README.md` — детальная архитектура, карта файлов и команды.
- `00-context/STATE.md` — текущее состояние, цифры и блокеры.
- `60-journal/HISTORY.md` — хронология разработки.
