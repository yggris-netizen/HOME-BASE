---
type: note
description: Хронология реализации RelayForge (2026-12-07..2026-12-10), чекпоинты, телеметрия и выявленные проблемы
status: verified
author: ai
created: 2026-12-12
updated: 2026-12-12
review: true
---

# Журнал реализации RelayForge

## Хронология работ
* **2026-12-07** — Создана структура `C:\Projects\RelayForge` (`core/`, `shared/`, `infra/`, `projects/`), схема SQLite WAL + FTS5, шаблоны, `task_loop.py`, `runner.py`, `memory_guard.py`, `telemetry_report.py`, `mcp_workspace_server.py`; проведены первые прогоны цикла и MCP-проверок на `projects/demo-app`.
* **2026-12-08** — Добавлены `attach_repo.py`, `outer_adapter.py`, `session_exit.py`, расширен `dashboard.py`; разобраны расхождения маршрутизации, фолбэки при HTTP 429 и ограничение циклов `BLOCKED_MAX_CYCLES`; созданы `projects/demo-app-exp` и `projects/news-agent`.
* **2026-12-10** — Сформирован единый корневой `AGENTS.md` и обновлены документы в `docs/` (`STATE.md`, `PASSPORT.md`, `ORCHESTRATOR_PLAN.md`, `HISTORY.md`), синхронизированные с блокнотом `project-RelayForge`.

## Наблюдения по чекпоинтам и телеметрии
* В `projects/demo-app` зафиксированы чекпоинты (`CKPT-...` и `CKPT-SESSION-...` по ролям `Coder` и `SessionExit` с моделями `qwen2.5-coder:7b`, `deepseek-r1:7b`, `nvidia/nemotron-3.5-lightning:free`, `local-workspace`).
* В одном из прогонов `telemetry_report.py` для `demo-app` зафиксировано 5 вызовов (`calls=5`, `errors=4`, `tokens=1759`), а при запуске `core/runner.py` с `--base-url "https://openrouter.ai/api/v1"` возникло исключение `NameError: name 'effective_api_key' is not defined`.

## Связи и источники
* [[30-projects/relayforge/README|README]]
* [[10-notes/relayforge-architecture-and-routing|relayforge-architecture-and-routing]]
* Sources: notebook `project-RelayForge` (`HISTORY.md`, `PASSPORT.md`, `RelayForge_004`, `Продолжение проекта RelayForge`)
