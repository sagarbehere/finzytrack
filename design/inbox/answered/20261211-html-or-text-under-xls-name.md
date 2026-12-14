# Should Import open a web page or a text file that a bank saves under an ".xls" name?
- Asked: 2026-12-11 by the implementer of S0296 (Import I2, the spreadsheet reader)
- blocks: nothing (the refusal below is built; only reading such files waits for this answer)
- Rubric item: 5 (scope: v0.3 opened these files; refusing them cuts something v0.3 did)
- ADRs checked: ADR-0027 (one tabular reader; names CSV, XLS/XLSX and OFX, not HTML), A-import B.6 (openpyxl for XLSX, xlrd for XLS; no HTML reader), ARCHITECTURE §10 (no HTML parser pinned); review:L4 §3.1 raised it ("Indian bank '.xls' downloads are often an HTML table, legacy BIFF or CSV under an .xls name") and no decision followed. None settles it.

## Context (plain language, a concrete example first)
Some banks offer "Download as Excel" but the file they send is not a spreadsheet: it is a web page holding a table (HTML), or plain text with tabs between the columns, given an `.xls` name so that Excel opens it. Excel and v0.3 (its SheetJS library) open such a file as if it were a sheet.

v0.3 read them badly: in a table like `Date | Amount` / `02-03-2026 | -12.50`, SheetJS took `02-03-2026` for a US date (3 February) and showed it as `2/3/26`, so a rule with the date format `%d-%m-%Y` dropped every row without a word (checked on 2026-12-11 with v0.3's own library). So v0.3 "supported" these files only for month-first dates, or by luck.

S0296 reads real spreadsheets in XLSX (the old binary XLS of Excel 97-2003 waits for your answer on its library's licence, `20261211-xlrd-licence-old-xls.md`). A file whose bytes are a web page or text is refused with: "The file is not an XLS or XLSX spreadsheet. If your bank's file is a web page or text, open it in a spreadsheet program and save it as XLSX, or download the bank's CSV." Nothing is read wrong; the user is told what to do.

What I do not know: whether your banks' "Excel" downloads (Axis, ICICI) are real spreadsheets. If you open one in a text editor and it starts with `<html` or `<table`, or reads as plain text, it is one of these files.

## Options (cheapest first)
1. **Keep the refusal** (built). The user saves the file as XLSX once, or uses the bank's CSV download with a CSV rule. *Cheapest.* No new input to secure.
2. **Read the text kind with the CSV reader**: a tab-separated text under an `.xls` name is read as CSV with a tab separator. Small (about half a day), no new parser; the web-page kind stays refused.
3. **Add an HTML-table reader** (Python's own `html.parser`, no new dependency): the first table of the page becomes the sheet, every cell as its text, and the rule's `date_format` reads the dates as written (no US guessing, unlike v0.3). About 1.5-2 days with its security tests (a new input format, a red-team run). *Cleanest*: every file a bank calls "Excel" reads through the same rule and reader.

## Recommendation
Option 1 now, Option 3 when a bank you use sends such files. Refusing costs one "Save as XLSX" per file and reads nothing wrong, while v0.3's reading of these files already dropped day-first rows silently, so nothing that worked well is lost. If your Axis or ICICI downloads are web pages, Option 3 becomes worth its 1.5-2 days, since you would hit it every month. Review history: the spreadsheet reader is new in S0296 (no rounds yet); the tabular reader it feeds had S0282 rounds 1-9 and S0290 rounds 1-3 on its row rules, which an HTML reader would not touch.

## Answer (owner, verbatim, with date)
"Refuse now, reader later (Recommended)" (owner, 2026-12-12, in session). The built refusal stays; the HTML-table reader is built only when a bank the owner uses sends such files.
