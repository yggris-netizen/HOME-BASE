from pathlib import Path

vault = Path(r"E:\HOME-BASE")
for rel in ["00-context", "10-notes", "20-maps", "30-projects", "40-decisions", "50-sources", "60-journal", "inbox", "_archive", "_system/scripts", "_system/templates"]:
    (vault / rel).mkdir(parents=True, exist_ok=True)

gitignore = vault / ".gitignore"
rules = [".env", ".env.*", "!.env.example", "_archive/", ".obsidian/workspace*.json", ".obsidian/cache/", ".trash/", "__pycache__/"]
existing = gitignore.read_text(encoding="utf-8").splitlines() if gitignore.exists() else []
merged = existing + [r for r in rules if r not in existing]
gitignore.write_text("\n".join(merged) + "\n", encoding="utf-8")

env_local = vault / ".env.local"
if not env_local.exists():
    env_local.write_text("# Локальные переменные окружения (не коммитится)\n", encoding="utf-8")

print("ENV_INIT_OK")
