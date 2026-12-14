# May Finzytrack bundle xlrd, whose licence has an "advertising" clause, to read old .xls statements?
- Asked: 2026-12-11 by the implementer of S0296 (Import I2, the spreadsheet reader)
- blocks: BL-0512 (reading the old binary .xls of Excel 97-2003; S0296 lands XLSX and refuses old .xls with what to do)
- Rubric item: 4 (the licence allowlist of ADR-0042 as amended by ADR-0054) and 5 (v0.3 opened old .xls files)
- ADRs checked: ADR-0042 and ADR-0054 decision 5 (the main sidecar is distributed under GPLv3 and judged by the shared allowlist; GPL-incompatible or attribution licences are the owner's, as TatSu-LTS was, ADR-0054 amendment of 2026-10-26); A-import B.6 names "xlrd 2.0.2 (BSD) for XLS", which this note corrects. None settles it.

## Context (plain language, a concrete example first)
Many Indian banks give statements as `.xls` files in Excel's old binary format (Excel 97-2003). v0.3 opened them in the browser with SheetJS. The design picked the Python library **xlrd 2.0.2** to read them in v0.4, describing its licence as "BSD".

Reading xlrd's licence file, it has two parts. The main one is an ordinary 3-clause BSD licence (fine). The second covers "some earlier work" by David Giffin and adds two clauses: **(3)** "All advertising materials mentioning features or use of this software must display the following acknowledgment: 'This product includes software developed by David Giffin'", and **(4)** every redistribution must keep that acknowledgment. Clause 3 is the "BSD advertising clause", which the Free Software Foundation calls **incompatible with the GPL**. Finzytrack's main sidecar is distributed under GPLv3, so bundling xlrd is a licence question, not a coding one. Our licence check refuses it today ("its licence requires an acknowledgment in every redistribution").

You already have the same kind of question pending with a lawyer: TatSu-LTS (with its own acknowledgment clause) went on a "reviewed, pending legal advice" list by your decision: "I don't want functionality to be compromised during development because of legal questions." (ADR-0054 amendment, 2026-10-26; that list judges the ledger engine.)

What S0296 does meanwhile: XLSX files are read. An old `.xls` file is refused with: "Finzytrack cannot read this kind of spreadsheet yet: an old .xls file (Excel 97-2003) or a password-protected one. Open it in a spreadsheet program and save it as XLSX without a password, or download the bank's CSV." The xlrd-based reader was written and tested in S0296 (v0.3 read both formats identically on every test file) and set aside, so option 1 is about half a day.

## Options (cheapest first)
1. **Bundle xlrd, pending legal advice**: add it to a reviewed list for the main sidecar with its exact licence text, put the Giffin acknowledgment in `THIRD_PARTY_NOTICES` (as for TatSu-LTS), and add the lawyer question to BL-0085's bundle review. About half a day (the reader is written). *Cheapest of the options that keep old .xls.* If the lawyer says no, option 2 or 3 replaces it.
2. **Keep refusing old .xls**: the user saves the file as XLSX once per statement, or uses the bank's CSV download. No work, no licence question. Costs a step every month for a bank that only offers old `.xls`.
3. **Use python-calamine instead** (MIT, Rust's calamine library; reads old .xls and XLSX): no licence question, about a day. Cost: it is a compiled extension (built per platform), and it does not report a cell's number format, so a number cell shown as `1,234.50` would read as `1234.5` (the right value, but without the scale the sheet shows; INV-06 keeps the scale "as written").
4. **Write our own old-.xls reader** (the OLE2 container and the BIFF8 records): no licence question and no new dependency, but about 3-4 days and a new parser of hostile files to secure and review. *Cleanest* in licence terms.

## Recommendation
Option 1: it keeps v0.3's old-.xls import working now, matches how you decided TatSu-LTS ("functionality not compromised during development because of legal questions"), and leaves the legal answer to the review already planned before v0.4.0. If the review says no, option 3 is the fallback (a day), not option 4. Review history: the xlrd reader is new (written in S0296, no review rounds yet); the tabular reader it feeds had S0282 rounds 1-9 and S0290 rounds 1-3 on its row rules, which this does not touch.

## Answer (owner, verbatim, with date)
"Bundle xlrd, ask lawyer (Recommended)" (owner, 2026-12-12, in session). To build: restore the set-aside xlrd reader (BL-0512), add xlrd to the reviewed list with its exact licence text, the Giffin acknowledgment in THIRD_PARTY_NOTICES, and the question to BL-0085's bundle review; fallback python-calamine if the lawyer says no.

## Later (2026-12-14, session 5)
The fallback named above, python-calamine, does not work for us: it exposes no number format for an .xls cell (the scale as written, INV-06, is lost) and it panics, aborts or allocates over 1 GB on crafted files (check of 2026-12-14). The owner then chose to keep xlrd and build an own reader only if the legal review says no or a new High appears against xlrd: BL-0635.
