---
type: project
description: Обзор реализации локального оркестратора LLM-разработки RelayForge, архитектура, статус и следующие шаги
status: draft
author: ai
created: 2026-12-12
updated: 2026-12-12
review: false
---

# RelayForge

Локальный оркестратор и изолированное многопроектное рабочее пространство (`C:\Projects\RelayForge`) для LLM-разработки с ролевым циклом (`Architect`, `Prompt-Engineer`, `Coder`, `Reviewer`), контролем бюджета контекста, точечными diff-патчами и гибридной маршрутизацией моделей (локальные **Ollama** / **LM Studio** + облачные **OpenRouter**, **LiteLLM**, **DeepSeek**, **Qwen**, **Gemini**, **Groq**, **Mistral**).

## Цели (по состоянию на 2026-12-10)
* **(A)** Довести ядро оркестратора (`core/`, `shared/`, `infra/`) до стабильного сквозного цикла выполнения задач, маршрутизации, отката и телеметрии независимо от внутренних проектов.
* **(B)** Обеспечить изолированное подключение и сопровождение управляемых проектов (`projects/*`, например `demo-app`, `demo-app-exp`, `news-agent`) через единую панель управления, MCP и регламент передачи контекста.

## Структура и ключевые модули
* `core/` — модули ядра: `init_project.py`, `model_router.py`, `router_adapter.py`, `repo_map.py`, `context_compiler.py`, `diff_applier.py`, `runner.py`, `task_loop.py`, `memory_guard.py`, `mcp_workspace_server.py`, `telemetry_report.py`, `dashboard.py`, `attach_repo.py`, `session_exit.py`.
* `shared/templates/` и `shared/skills/` — шаблоны workspace (`AGENTS.md.tmpl`, `project.yaml.tmpl`, `roomodes.json.tmpl`, `STATE.md.tmpl`, `HANDOFF.md.tmpl`, `DECISIONS.md.tmpl`) и общие навыки (`diff-only-edit`).
* `infra/` — конфигурации `infra/litellm/config.yaml` и оркестрации `infra/n8n/relayforge-orchestrator.json`.
* `projects/` — изолированные каталоги проектов со своими настройками и памятью `memory/` (`STATE.md`, `HANDOFF.md`, `DECISIONS.md`, `workspace.db` с SQLite WAL + FTS5).

## Текущий статус и открытые вопросы
* Базовый каркас ядра, SQLite WAL + FTS5, чекпоинты, телеметрия и MCP-сервер реализованы и опробованы на тестовых проектах.
* При проверке вызова `core/runner.py` с OpenRouter зафиксирована ошибка `NameError: name 'effective_api_key' is not defined` (требует проверки после правки `runner.py`).
* Требуется согласовать и доработать удобное подключение внешних репозиториев (`--source-repo`), актуализировать шаблоны провайдеров/моделей и унифицировать управление (веб-панель / CLI / Roo Code / MCP).

## Связи и источники
* [[20-maps/MOC-home|MOC-home]]
* [[10-notes/ai-providers-setup|ai-providers-setup]]
* [[10-notes/relayforge-architecture-and-routing|relayforge-architecture-and-routing]]
* [[10-notes/relayforge-implementation-log|relayforge-implementation-log]]
* Sources: notebook `project-RelayForge` (`PASSPORT.md`, `HISTORY.md`, `STATE.md`, `AGENTS.md`, `RelayForge_002`–`RelayForge_005`, `Продолжение проекта RelayForge`)
