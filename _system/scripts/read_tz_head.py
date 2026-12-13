from pathlib import Path

text = Path(r"E:\HOME-BASE\inbox\TZ-context-store-v1.2.md").read_text(encoding="utf-8")
lines = text.splitlines()
print("\n".join(f"{i}: {line}" for i, line in enumerate(lines[9:85], 10)))
print("--- SECTION 7 ---")
print("\n".join(f"{i}: {line}" for i, line in enumerate(lines[320:375], 321)))