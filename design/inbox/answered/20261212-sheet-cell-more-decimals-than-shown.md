# When a spreadsheet cell holds more decimals than it shows, which amount should Import read?
- Asked: 2026-12-12 by the implementer of S0296 (Import I2, the spreadsheet reader), from the verifier's finding V3
- blocks: nothing (S0296 lands with today's behaviour, marked in A-import B.2 as pending this answer)
- Rubric item: 2 (finance semantics: what an imported number means)
- ADRs checked: ADR-0027 (one tabular reader; says nothing on rounding), INV-06 (money is exact and "the written scale is preserved"; it does not say which of the two figures below is "written"), A-import B.2 "Spreadsheets" (the "never rounded" rule was written by S0296 itself, without you). None settles it.

## Context (plain language, a concrete example first)
A spreadsheet stores a number and separately a format that says how to show it. A bank's interest cell can be a formula, say balance x rate / 12, whose stored result is **312.416666666667** while the format `0.00` shows **312.42**. The bank's printed statement, its running balance and what you see in Excel all say 312.42.

- v0.3 read what the sheet shows: **312.42**.
- v0.4 today reads the stored number: **312.416666666667** INR, a 12-decimal amount that matches neither the statement nor the bank's balance, so the statement check would show a break of about 0.003 on that row.

Most bank exports store amounts already rounded to two decimals, so this only bites when a cell is a formula, or the bank's software stores unrounded values.

## Options (cheapest first; Cheapest and Cleanest marked)
1. **Read at the scale the format shows, as the user and the bank see it** (312.42), rounding half up as Excel shows it; the stored value is recorded nowhere. Small (a few lines, tests). Matches v0.3, the printed statement and the running balance. *Cheapest and Cleanest*: one rule says what an amount is (the figure the sheet shows), and the statement check, the ledger and the bank agree.
2. **List such rows** ("the cell holds more decimals than it shows"): the user decides each one in the review. Small too. Never silent either way, but every interest row of such a bank would need a click on every import.
3. **Keep reading the stored value unrounded** (today's behaviour): exact to the file's stored number, but the ledger gets an amount that matches nothing the bank prints.

## Recommendation
Option 1: the amount a bank statement means is the one it shows and prints, and its own balances are computed from it, so reading 312.42 keeps the statement check whole and matches v0.3. Option 2 is safer only where the shown and stored figures can mean different money, which for a two-decimal currency format is not the case. Review history: the cell reader is new in S0296 (round 1 found this, V3; no fix round on it yet).

## Answer (owner, verbatim, with date)
"What the sheet shows (Recommended)" (owner, 2026-12-12, in session): read at the scale the format shows, rounding half up as Excel shows it.
