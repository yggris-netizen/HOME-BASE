---
type: concept
description: Ролевой цикл, гибридная маршрутизация моделей, контроль памяти и откат изменений в RelayForge
status: verified
author: ai
created: 2026-12-12
updated: 2026-12-12
review: true
---

# Архитектура и маршрутизация RelayForge

## Ролевой цикл и память проекта
* Роли: `Architect` (рамки, критерии приёмки, ADR), `Prompt-Engineer` (сжатие промптов и `SKILL.md`), `Coder` (точечные правки через `SEARCH/REPLACE` или `unified diff` и запуск тестов), `Reviewer` (проверка диффа и тестов, `APPROVED` или список `BLOCKER`).
* Состояние хранится в `memory/workspace.db` (SQLite WAL + FTS5) и Markdown-файлах (`STATE.md` с лимитом до 50–60 строк, `HANDOFF.md`, `DECISIONS.md`) с проверкой лимитов через `core/memory_guard.py`.

## Маршрутизация и фолбэки (`core/model_router.py`, `core/runner.py`)
* Описаны провайдеры: локальные (`ollama`, `lmstudio`) и облачные/шлюзы (`openrouter`, `deepseek`, `qwen`, `litellm`, `gemini`, `groq`, `mistral`) с поддержкой `daily_free_limit_rpd`, цепочек фолбэков и профилей контекста (`compact` / `full`).
* При ошибках применения патчей (`patch_apply_failed`), исчерпании циклов правок (`BLOCKED_MAX_CYCLES`) или сбоях маршрутизации используются чекпоинты с откатом (`rollback_to_latest_checkpoint`) и фиксация событий в телеметрии (`core/telemetry_report.py`, `core/mcp_workspace_server.py`).

## Ограничения и расхождения (требуют проверки)
* В части шаблонов (`project.yaml.tmpl`) ранее встречались устаревшие модели и порт `localhost:4000/v1`; актуальность текущих конфигов после правок не проверена в рамках этой выгрузки.
* Стабильность прохождения вызова OpenRouter через `core/runner.py` после устранения `NameError: name 'effective_api_key' is not defined` помечается как «не проверено».

## Связи и источники
* [[30-projects/relayforge/README|README]]
* [[10-notes/ai-providers-setup|ai-providers-setup]]
* Sources: notebook `project-RelayForge` (`RelayForge_002`, `RelayForge_004`, `RelayForge_005`, `Продолжение проекта RelayForge`)
