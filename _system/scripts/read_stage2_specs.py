from pathlib import Path

vault = Path(r"E:\HOME-BASE")
tz_lines = (vault / "inbox" / "TZ-context-store-v1.2.md").read_text(encoding="utf-8").splitlines()

def show_range(label: str, start: int, end: int) -> None:
    print(f"=== {label} ({start}..{end}) ===")
    for i in range(max(1, start), min(len(tz_lines), end) + 1):
        print(f"{i}: {tz_lines[i - 1]}")

show_range("0-3", 14, 83)
show_range("4-5", 84, 198)
show_range("6-7", 199, 371)

prog = vault / "_system" / "build" / "PROGRESS.md"
print("=== PROGRESS.md ===")
print(prog.read_text(encoding="utf-8") if prog.exists() else "<missing>")