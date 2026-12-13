from pathlib import Path

vault = Path(r"E:\HOME-BASE")

for rel in ["30-projects/news_agent/README.md", "inbox/TZ-context-store-v1.2.md"]:
    p = vault / rel
    if p.exists():
        s = p.read_text(encoding="utf-8")
        s = s.replace("[[PASSPORT]]", "30-projects/news_agent/README.md")
        s = s.replace("[[...]]", "[...]")
        p.write_text(s, encoding="utf-8")

print("LINKS_FIXED")
