---
type: request
description: Требования к инструментам записи MCP для контекста задач и handoff
status: draft
author: ai
from: mcp
to: scripts
state: open
---
## Что нужно
- Учесть, что 30-projects/HB-MCP-server/02-mcp-interface-spec.md сейчас держит _system/ и AGENTS.md в READ_ONLY и не описывает контролируемую запись задач и handoff.
- Определить безопасные зоны и параметры для инструментов get_context, claim_task и write_handoff.

## Зачем
- Позволить MCP-интеграции работать с пакетами контекста и жизненным циклом задач без обхода блокировок и правил целостности.

## Ответ
- Ожидает согласования со стороны подпроекта scripts.
