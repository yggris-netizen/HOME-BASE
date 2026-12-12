---
type: project
description: Обзор утилиты детерминированной сверки таблиц Excel (excel-razor), модули, автономный USB-режим и статус
status: verified
author: ai
created: 2026-12-12
updated: 2026-12-12
review: false
sources: C:\Users\yggri\Projects\excel-razor, G:\ExcelRazorPortable
---
# excel-razor

## Цель
Локальный детерминированный инструмент на Python 3.11 для построчной и поколоночной сверки двух книг Excel (.xlsx) без использования LLM и без записи кэша на целевой ПК.

## Состав и архитектура
- src/excel_razor/excel_loader.py — загрузка листов и нормализация заголовков.
- src/excel_razor/aligner.py — сопоставление строк по ключевым столбцам (--key-cols).
- src/excel_razor/comparator.py — сравнение значений ячеек и фиксация расхождений.
- src/excel_razor/reporter.py — выгрузка отчёта в .xlsx («Свод изменений», «Требуют проверки») и .json.
- src/excel_razor/gui.py — автономный интерфейс на 	kinter с обработкой в памяти и ручным сохранением результата.
- scripts/build_portable_usb.ps1 — сборка автономного пакета на флешку (G:\ExcelRazorPortable).

## Статус
- Реализовано ядро сверки, CLI и графический интерфейс на 	kinter.
- Собрана автономная портативная версия в G:\ExcelRazorPortable со встроенным Python 3.11, openpyxl и et_xmlfile.

## Следующие шаги
- Зафиксировать в scripts/build_portable_usb.ps1 копирование DLLs, 	cl\tk8.6 и библиотек через obocopy.
- Прогнать тесты pytest в C:\Users\yggri\Projects\excel-razor и зафиксировать релизный коммит.
