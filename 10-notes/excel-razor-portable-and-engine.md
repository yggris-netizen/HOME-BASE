---
type: tool
description: Устройство автономной USB-сборки excel-razor (PYTHONHOME, изоляция, tkinter) и конвейер сверки .xlsx в памяти
status: verified
author: ai
created: 2026-12-12
updated: 2026-12-12
review: false
sources: C:\Users\yggri\Projects\excel-razor\scripts\build_portable_usb.ps1, G:\ExcelRazorPortable\start_excel_razor.bat
---
# Автономная сборка и конвейер сверки excel-razor

## Конвейер обработки
1. Загрузка двух редакций .xlsx в оперативную память (load_workbook_sheets).
2. Выравнивание строк по заданным ключевым столбцам (lign_workbooks).
3. Детерминированное сравнение без LLM (compare_workbooks) и формирование листов «Свод изменений» и «Требуют проверки» (export_comparison_to_excel).

## Структура USB-пакета (G:\ExcelRazorPortable)
- untime\ — переносимый интерпретатор Python 3.11 (python.exe, python311.dll, Lib, DLLs, 	cl\tcl8.6, 	cl\tk8.6).
- pp\excel_razor\ — исходный код проекта без .pyc.
- pp\lib\ — зависимости openpyxl и et_xmlfile.
- 	emp_session\ — изолированный каталог для TEMP и TMP на самой флешке.
- start_excel_razor.bat — лаунчер с PYTHONHOME=%USB_ROOT%runtime, PYTHONDONTWRITEBYTECODE=1, флагом -B и очисткой 	emp_session при выходе.
