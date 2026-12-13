---
type: card
description: Скрипты управления пакетами контекста, задачами, проверкой и релизом
status: draft
author: ai
repo: .
branch: master
provides: [vault-layout]
consumes: []
---
## Назначение
- Реализация CLI-утилит ctx.py, task.py, lint.py, build_index.py, approve_baseline.py и release.py.

## Наружу
- Контракт vault-layout версии 1 и пакеты контекста _system/cache/<project>__<sub>.md.

## Как проверить
- py -3.11 -m unittest discover -s _system/tests
