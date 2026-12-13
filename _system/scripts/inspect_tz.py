from pathlib import Path

vault = Path(r"E:\HOME-BASE")
tz_path = vault / "inbox" / "TZ-context-store-v1.2.md"
print("TZ_EXISTS:", tz_path.exists())
if tz_path.exists():
    for i, line in enumerate(tz_path.read_text(encoding="utf-8").splitlines(), 1):
        if line.startswith("#") or line.strip().startswith(("0.", "1.", "2.", "3.", "4.", "5.", "6.", "7.", "8.", "9.")):
            print(f"{i}: {line}")