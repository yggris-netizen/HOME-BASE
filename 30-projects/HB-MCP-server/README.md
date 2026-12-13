---
type: note
description: Обзор проекта hb-mcp-server, выполненные работы по этапам 1–8 и ссылки на документацию
status: draft
author: ai
created: 2026-12-12
updated: 2026-12-12
sources:
  - "30-projects/hb-mcp-server/01-access-and-interfaces.md"
  - "30-projects/hb-mcp-server/02-mcp-interface-spec.md"
  - "30-projects/hb-mcp-server/03-session-8-and-clients.md"
---

# hb-mcp-server

Независимый Python MCP-сервер (STDIO) для безопасной работы с хранилищем Obsidian `E:\HOME-BASE` (код проекта в `C:\Users\yggri\Projects\hb-mcp-server`).

## Документы проекта
- [[30-projects/hb-mcp-server/01-access-and-interfaces|01-access-and-interfaces]] — точки доступа к Obsidian и границы контроля доступа (Этап 1)
- [[30-projects/hb-mcp-server/02-mcp-interface-spec|02-mcp-interface-spec]] — интерфейс взаимодействия MCP с хранилищем (Этап 2)
- [[30-projects/hb-mcp-server/03-session-8-and-clients|03-session-8-and-clients]] — итоги Этапа 8, тесты, STDIO-конфигурация и матрица клиентов

## Выполненные работы
- **Этап 1–2 (архитектура, доступ и спецификация):** зафиксированы принципы минимальных полномочий, безопасности по умолчанию и независимости от Obsidian; разграничены зоны `DENY`, `READ_ONLY` и контролируемой записи (`inbox`, `30-projects/hb-mcp-server`), описаны двухфазная запись, проверка SHA-256 и лимиты вывода.
- **Этап 3–4 (стек и каркас сервера):** подготовлен проект под Python 3.11.9 в `C:\Users\yggri\Projects\hb-mcp-server` (`pyproject.toml`, `.venv`, `ServerConfig`, `AccessPolicy`, валидация путей и базовый STDIO-сервер).
- **Этап 5–6 (чтение, поиск и безопасная запись):** реализованы инструменты чтения/поиска Markdown и двухфазная запись (`plan` -> `apply` с подтверждением) с атомарным сохранением.
- **Этап 7 (исправления и проверки качества):**
  - Обновлён `src/hb_mcp/config.py` (`ServerConfig` с `env_prefix="HB_MCP_"`) для корректного чтения `HB_MCP_VAULT_ROOT`, `HB_MCP_AUDIT_LOG_PATH` и `HB_MCP_TWO_PHASE_WRITE_REQUIRED` при сохранении приоритета явных параметров конструктора в тестах.
  - Исправлена атомарная запись в `src/hb_mcp/vault/writer.py` (`_atomic_write_bytes`): временный файл создаётся в целевом каталоге на том же томе (`dir=str(parent)`) с очисткой в `finally`, что устранило `[WinError 17]` при переносе между томами (`C:` -> `E:`).
  - Проведены проверки `ruff format src tests`, `ruff check src tests` и `pytest` (`34 passed, 1 skipped`).
- **Этап 8 (подключение по STDIO и аудит):** настроен локальный сервер `hb-mcp-server` в `%APPDATA%\Claude\claude_desktop_config.json` (`.venv\Scripts\python.exe -m hb_mcp.server`), проверены цепочка `initialize` -> `notifications/initialized` -> `tools/call` (`server_status`, `self_check`) и запись событий с `operation_id` в `audit.jsonl`; зафиксирована совместимость с локальными STDIO-клиентами и ограничения веб-чатов (ChatGPT, DeepSeek, Gemini).
- **Гигиена хранилища:** заметка итогов сессии перенесена через двухфазную процедуру в `30-projects/hb-mcp-server/03-session-8-and-clients.md`, обновлены `00-context/STATE.md`, `60-journal/HISTORY.md` и `00-context/INDEX.md`, проверка `lint.py` пройдена с результатом `ошибок 0, предупреждений 0`.

## Статус этапов
- [x] **Этап 1.** Изучены требования `HOME-BASE`, точки доступа и границы безопасности.
- [x] **Этап 2.** Определён интерфейс взаимодействия MCP с хранилищем (`resources`, `tools`, схемы, контроль доступа).
- [x] **Этап 3.** Выбраны Python-библиотеки с учётом окружения (Python 3.11.9).
- [x] **Этап 4.** Реализован базовый MCP-сервер в `C:\Users\yggri\Projects\hb-mcp-server`.
- [x] **Этап 5.** Добавлены инструменты чтения и поиска Markdown.
- [x] **Этап 6.** Добавлены безопасное создание и редактирование заметок (двухфазная запись и атомарная запись).
- [x] **Этап 7.** Проведены проверки `ruff` и `pytest` (`34 passed, 1 skipped`) и исправлены `config.py` и `writer.py`.
- [x] **Этап 8.** Настроено подключение по STDIO для Claude Desktop и проверена запись в `audit.jsonl`.