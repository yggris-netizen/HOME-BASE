---
type: note
description: Этап 1 hb-mcp-server — интерфейсы доступа к Obsidian E:\HOME-BASE и зоны контроля доступа
status: draft
author: ai
created: 2026-12-12
updated: 2026-12-12
sources:
  - "AGENTS.md"
  - "00-context/STACK.md"
---
# 01 — Интерфейсы и модель доступа к Obsidian (HOME-BASE)

Связанный проект: [[30-projects/hb-mcp-server/README|hb-mcp-server]].

## 1. Точки доступа к хранилищу
- **Корень хранилища:** `E:\HOME-BASE` (локальная файловая система Windows).
- **Каталог кода MCP-сервера:** `C:\Users\yggri\Projects\hb-mcp-server` (вне корня хранилища `HOME-BASE`).
- **Режим взаимодействия:** прямой файловый доступ к Markdown-файлам хранилища без модификации `.obsidian/`, `_system/scripts/` и `AGENTS.md`.

## 2. Зоны контроля доступа
- **Закрыты (ни чтение, ни запись):** `_private/`, `.env*` (включая `.env.local`), `.git/`, `.obsidian/`, `.claude/`.
- **Только чтение:** `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `00-context/`, `_system/`, `_archive/`, а также проверенные разделы при стартовом этапе.
- **Контролируемая запись:** `inbox/` (черновики) и разрешённые пути проектной документации в `30-projects/` с проверкой нормализованного пути (`resolve()`) и запретом удаления файлов через MCP.
