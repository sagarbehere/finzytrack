# A spreadsheet amount whose number format has conditions and shows Dr or Cr: list it, read it, or state it?
- Asked: 2026-12-13 by the orchestrator (S0320/S0321 verifier round 3, V3-1)
- blocks: S0320, S0321 (landing); lane/import's next slices wait behind them
- Rubric item: 2 (finance semantics a user sees: the sign of an imported amount); also ADR-0068 D6 (a third fix round on one mechanism needs the owner's options note)
- ADRs checked: `design/decisions/` for sign, Dr/Cr, number format, conditions: none covers it. Earlier answers: `answered/20261212-dr-word-under-flip-text-vs-number.md` ("(b) for F1": a Dr or Cr word names its side as written) and `answered/20261213-flip-on-split-or-indicator.md` (refuse flip on split and Dr/Cr-indicator layouts).

## Context (plain language, a concrete example first)
A spreadsheet cell holds the number +500, and its number format is `[>0]#,##0.00" Dr";[<0]#,##0.00" Cr"` (a format with conditions in square brackets). Excel shows it as `500.00 Dr`, which means money out. Finzytrack reads it as **+500, money in**, silently. The same row exported as CSV (`500.00 Dr`) reads -500. So one statement can give opposite signs depending on the file type, which goes against your "(b) for F1". It happens in every layout (single column with or without flip, debit/credit columns, indicator column).

Why: since S0296 (the spreadsheet reader), a format with conditions is not judged for a sign: working out which section Excel would use means evaluating the conditions. Formats with conditions *and* a Dr/Cr word are hand-made and rare; none is in our fixtures, templates or seed rules. Every other format (the usual `#,##0.00" Dr";#,##0.00" Cr"` without conditions) reads correctly after the fix rounds.

## Options (cheapest first; mark Cheapest and Cleanest; PROCESS.md §5, IMP-0114)
1. **List such a cell (Cheapest; Recommended).** In an amount, debit or credit column, a number whose format has conditions and shows Dr or Cr is listed ("the format's Dr/Cr cannot be checked; change the column's format or export as CSV"), never read. Loud, never a wrong sign; a few lines and tests. Policy: your standing "refuse rare setups; list, never read".
2. **Read it correctly (Cleanest).** Evaluate the format's conditions the way Excel does to pick the section, then judge its word. Reads every such file right, but adds a condition evaluator (comparison operators, section fallbacks, Excel's quirks) to a finance parser: more code and review in a mechanism that has had 3 rounds already.
3. **State it as a limit.** Reword A-import IR13 (c) and keep reading the stored sign. Leaves a silent wrong sign; not recommended.

## Recommendation
Option 1: it ends the silent wrong sign at once, in a case no known export produces, and option 2 can follow later if a real statement ever needs it. Mechanism history (the spreadsheet sign judging): S0296 (4 fix rounds, RT3-2/RT3-3, V3-6), S0320 + S0321 (2 fix rounds after your answers; verifier rounds 1-3; this is the first High, class (b), predating S0320). Report: finzytrack-design session-1213/reviews/S0320-S0321-verifier-r3.md, repro reviews/s0320-v3/probe_r3b.py.

## Answer (owner, verbatim, with date)
"As recommended for all 5 open questions." (owner, 2026-12-14, in session). For this note that is option 1: in an amount, debit or credit column, a number whose format has conditions and shows Dr or Cr (or Db, Debit, Credit) in any section is listed, never read.

As built in S0320/S0321 fix round 3: `sheet_rows.shows_unchecked_side` (a `NumberFormat` fact, worked out once), `SheetCell.unchecked_side`, and `table` lists the cell with `format_side_unchecked` ("The cell's number format has conditions and shows Dr or Cr, which cannot be checked. Change the column's number format, or export the statement as CSV."). A Balance and other columns read the value, as before (A-import IR13 c). The CSV reader is unchanged; the two readers never give opposite signs.
