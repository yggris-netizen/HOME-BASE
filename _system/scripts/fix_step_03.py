from pathlib import Path

vault = Path(r"E:\HOME-BASE")
CR = chr(13)
TAB = chr(9)
BEL = chr(7)

replacements = {
    "60-journal/HISTORY.md": [
        ("uff format", "ruff format"),
        ("uff check", "ruff check"),
        ("udit.jsonl", "audit.jsonl"),
        (" 0-context/", " 00-context/"),
        (" 60-journal/", " 60-journal/"),
        (" pp" + TAB, " app" + TAB),
        ("unner.py", "runner.py"),
        (BEL, ""),
    ],
    "30-projects/excel-razor/README.md": [
        (TAB + "kinter", "tkinter"),
        (TAB + "cl" + TAB + "k8.6", "tcl\\tk8.6"),
        (TAB + "cl\\tk8.6", "tcl\\tk8.6"),
        (CR + "obocopy", "robocopy"),
        (BEL, ""),
    ],
    "10-notes/excel-razor-portable-and-engine.md": [
        (" lign_workbooks", " align_workbooks"),
        (CR + "untime", "runtime"),
        (" pp\\excel_razor", " app\\excel_razor"),
        (" pp\\lib", " app\\lib"),
        (TAB + "emp_session", "temp_session"),
        (TAB + "cl\\tcl8.6", "tcl\\tcl8.6"),
        (TAB + "cl\\tk8.6", "tcl\\tk8.6"),
        (TAB + "kinter", "tkinter"),
        (BEL, ""),
        (TAB, ""),
    ],
}

for rel, pairs in replacements.items():
    p = vault / rel
    if p.exists():
        text = p.read_text(encoding="utf-8")
        for old, new in pairs:
            text = text.replace(old, new)
        p.write_text(text, encoding="utf-8")

print("STEP_03_CLEAN_OK")