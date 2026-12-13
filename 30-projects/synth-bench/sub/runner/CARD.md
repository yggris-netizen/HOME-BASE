---
type: card
description: Карточка подпроекта runner для проверки сессий и смен моделей
status: draft
author: ai
repo: .
branch: master
provides: []
consumes: []
---

## Назначение
Тестовый конвейер проверки открытия/закрытия сессий, смены моделей и метрик контекста.

## Наружу
Обновлённые `STATE.md`, `HISTORY.md`, `handoff/*` и сводка замеров в `knowledge/model-matrix.md`.

## Как проверить
Запустить `lint.py` и `ctx.py synth-bench/runner T-001 --stats`.
