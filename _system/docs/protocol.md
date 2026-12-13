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

## Команды
Путь к скриптам: `E:\HOME-BASE\_system\scripts\`. Запуск через `py -3.11`.

```text
ctx.py <project>/<sub> [T-NNN] [--stats]
task.py start <project>/<sub> T-NNN --agent NAME
task.py finish <project>/<sub> T-NNN --result done|partial|blocked [--state-unchanged]
task.py recover <project>/<sub> T-NNN --result partial|blocked --agent NAME --reason TEXT   # только по просьбе пользователя
lint.py
build_index.py
release.py --out E:\HOME-BASE-review.zip
approve_baseline.py <project>   # запускает только человек
```

Строка сверки: `- I1: ok — чем доказано`; вердикты `ok`, `отклонение`, `нужно решение`. Пустой раздел handoff пишется как «нет».

## Перед заметкой
- Проверить `INDEX.md` поиском на дубль; похожую заметку дополнить, а не создавать новую.
- Всё важное записывать в STATE или HISTORY, на память чата не полагаться.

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
