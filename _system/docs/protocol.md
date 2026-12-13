---
type: note
description: Протокол заметок, форматов, карты каталогов и длинных сессий
status: draft
author: ai
---
# Протокол хранилища HOME-BASE

## Заметки и форматы
- Имена заметок: латиница, `kebab-case.md`, уникальные.
- Обязательные поля frontmatter: `type`, `description`, `status` (`draft|verified|stale`), `author` (`human|ai`).
- Типы: существующие (`note`, `pattern`, `tool`, `concept`, `decision`, `source`, `project`, `moc`, `map`, `journal`) плюс `charter`, `card`, `task`, `handoff`, `contract`, `request` (`STATE`, `HISTORY`, `ARCHITECTURE` и `knowledge/` — `type: note`).
- Шаблоны лежат в `_system/templates/`. Заметки `draft` и `stale` не считать установленным фактом; ссылки оформлять как `[[ссылки]]`, источники указывать в `sources`, решения — `40-decisions/ADR-NNNN-slug.md`.
- Новую заметку создавать с `author: ai` и `status: draft`; в `10-notes/` она переносится после «ок» пользователя со статусом `verified`.

## Карта каталогов
- `00-context/` — `STATE.md`, `STACK.md`, `INDEX.md` (генерируется `build_index.py`).
- `10-notes/` — проверенные атомарные заметки без подпапок.
- `20-maps/` — карты содержания (`MOC-home.md`).
- `30-projects/<slug>/` — проекты; при наличии `project.json` поддерживаются `baseline/`, `shared/`, `sub/<sub>/`.
- `40-decisions/` — ADR; `50-sources/` — источники; `60-journal/` — `daily/` и `HISTORY.md`.
- `inbox/` — черновики; `_archive/YYYY-MM-DD/` — вместо удаления; `_private/` — закрыто.

## Длинные сессии и история
- Сверять работу с целью из `STATE.md`; при смене темы или долгих сессиях обновлять `STATE.md`.
- `HISTORY.md` только дописывается; при росте больше 300 строк старые месяцы переносятся в `60-journal/history/YYYY-MM.md` с согласия пользователя.
