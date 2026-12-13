from datetime import datetime
from pathlib import Path
import json
import subprocess

vault = Path(r"E:\HOME-BASE")
now = datetime.now().strftime("%Y-%m-%d %H:%M")
today = datetime.now().strftime("%Y-%m-%d")

cli_ver = "не проверено"
for cmd in [["gemini", "--version"], ["agy", "--version"]]:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
        if r.returncode == 0 and (r.stdout.strip() or r.stderr.strip()):
            cli_ver = f"{cmd[0]}: {(r.stdout or r.stderr).strip().splitlines()[0]}"
            break
    except Exception:
        pass

progress_path = vault / "_system" / "build" / "PROGRESS.md"
progress_path.parent.mkdir(parents=True, exist_ok=True)
progress_text = f"""# PROGRESS (Этап 0)
- Сделано: выполнен fix_step_03.py, lint.py — 0 ошибок, коммит 21b566b отправлен в origin/master; обновляются правила доступа 0.4.
- Проверено: оболочка PowerShell; CLI — {cli_ver}; build_index.py (20 заметок) и lint.py (0 ошибок).
- Не проверено: замер токенов и проверка двойной загрузки AGENTS.md в новой сессии; оригиналы 0.3 в _archive/.
- Следующий шаг: замерить токены в новой сессии по 0.0 и перейти к Этапу 1.
"""
progress_path.write_text(progress_text, encoding="utf-8")

claude_cfg = vault / ".claude" / "settings.json"
if claude_cfg.exists():
    data = json.loads(claude_cfg.read_text(encoding="utf-8"))
    perms = data.setdefault("permissions", {})
    deny = perms.setdefault("deny", [])
    for rule in ["Read(./.env)", "Read(./.env.*)", "Edit(./.env*)"]:
        if rule not in deny:
            deny.append(rule)
    claude_cfg.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

gem_ign = vault / ".geminiignore"
lines = gem_ign.read_text(encoding="utf-8").splitlines() if gem_ign.exists() else []
for rule in [".env", ".env.*"]:
    if rule not in lines:
        lines.append(rule)
gem_ign.write_text("\n".join(lines) + "\n", encoding="utf-8")

state_path = vault / "00-context" / "STATE.md"
state_path.write_text(
    f"""---
type: note
description: Текущее состояние: фокус, задачи, блокеры, следующий шаг
status: draft
author: ai
created: 2026-12-12
updated: {today}
review: false
---
Фокус: завершение Этапа 0 и переход к Этапу 1 по `inbox/TZ-context-store-v1.2.md`.
Активные задачи:
[x] Шаги 0.1–0.3, `lint.py` — 0 ошибок, коммит `21b566b` в `origin/master`.
[x] Записан `_system/build/PROGRESS.md` (0.0) и обновлены `.claude/settings.json` / `.geminiignore` (0.4).
[ ] Замер токенов в новой сессии (0.0) и выполнение Этапа 1.
Блокеры: Нет.
Следующий шаг: замер токенов в новой сессии и старт Этапа 1.
Последняя сессия: {now} — PROGRESS.md и правила доступа 0.4.
""",
    encoding="utf-8",
)

history_path = vault / "60-journal" / "HISTORY.md"
with history_path.open("a", encoding="utf-8") as f:
    f.write(
        f"""
## {now} — Gemini — Этап 0: PROGRESS.md и настройки доступа (0.0, 0.4)
- Сделано: создан `_system/build/PROGRESS.md`, добавлены правила `.env` в `.claude/settings.json` и `.geminiignore`.
- Файлы: `_system/build/PROGRESS.md`, `.claude/settings.json`, `.geminiignore`, `00-context/STATE.md`, `60-journal/HISTORY.md`, `00-context/INDEX.md`.
- Решения: фиксировать прогресс Этапа 0 в `_system/build/PROGRESS.md` и закрыть правила доступа 0.4.
- Открыто: замер токенов в новой сессии и переход к Этапу 1.
"""
    )

print("STAGE_0_STEP_OK")