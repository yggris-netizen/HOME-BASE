---
type: note
description: Архитектура и границы проекта context-store
status: draft
author: ai
---
## Границы
- Хранилище работает только с локальными файлами на стандартной библиотеке Python 3.11.
- Код существующих проектов (hb-mcp-server, excel-razor, news_agent, RelayForge) не изменяется.
- Межподпроектное взаимодействие идёт через карточки CARD.md, контракты shared/contracts/ и запросы shared/requests/.
