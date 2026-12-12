# What should the Import page say for an OFX file's closing balance when the file holds lines on the as-of day, or counts its balance the other way?
- Asked: 2026-12-12 by the S0304 implementer (Import I3, the OFX reader)
- blocks: nothing (the reader keeps every fact both answers need; the screen that shows the balance is slice I10/I11)
- Rubric item: 2 (finance semantics a user sees: what a number means)
- ADRs checked: ADR-0028 ("an OFX `DTASOF` is often the download time, so the last fully closed day is used") and A-import D16 (the balance "is shown at the end of the day before `DTASOF`'s civil date"). Neither says what to do when lines of that same day are in the file, nor how the balance's sign is set apart from the amounts' sign.

## Context
An OFX file states one closing balance (LEDGERBAL): an amount and the moment it was taken (DTASOF), often the moment you downloaded the file. The design shows it "at the end of the day before", because that day is surely over.

**Case 1: lines on the as-of day.** You download on 16 March at 09:12. The file says the balance is 1,000.00 at that moment, and it also holds a coffee of −4.50 dated 16 March (already posted that morning). The balance at the end of 15 March was really 1,004.50, but the page would say "1,000.00 at the end of 2026-03-15": wrong by the coffee. Many banks date lines without a time, so this happens whenever you download on a day with a posted line.

**Case 2: a card file whose balance counts the other way.** OFX says a card purchase is negative (you owe more). Some card issuers follow that for the lines but write the balance as a positive "amount you owe" (or the reverse). The one sign flip then turns the lines right but the balance wrong, so "you owe 142.50" shows as "in credit 142.50". The CSV reader has a separate `balance_sign` for exactly this; OFX has no running balance to detect it from.

Today nothing is written from this number (the balance assertion is BL-0486, after v0.4); it is shown only.

## Options (cheapest first)
Case 1:
1. **Show it as the design says, and state the limit.** Wrong by the day's lines when there are some. **Cheapest.**
2. **Subtract the file's own lines dated on the as-of day** (and later days, if any) from the balance, and say so in the details ("1,000.00 at 09:12 on 16 March, less 1 line of that day"). Exact when the bank's balance includes the lines it lists for that day, which is what a ledger balance means. Small code: the reader already counts those lines and their sum. **Cleanest.**
3. **Show the balance at its own moment** ("1,000.00 at 09:12 on 2026-03-16") whenever the file holds lines of that day, and at the end of the day before otherwise. Never wrong, but no closed day to compare with in that case.

Case 2:
1. **One flip for both, stated.** **Cheapest.**
2. **A separate balance sign for OFX**, as the CSV rule's `balance_sign`, stored with the flip. **Cleanest.**

## Recommendation
Case 1: option 2: it is exact under the ledger-balance meaning, costs a few lines, and keeps "the last fully closed day" that ADR-0028 asks for. Case 2: option 1 now (a display-only number, rare, and the details show the file's own figure), option 2 when the OFX flip gets its storage (the slice that stores it). The reader built in S0304 keeps the balance in the file's sign, the as-of moment, and the count and sum of lines on or after the as-of day, so any answer needs no change to the reader.

## Answer (owner, verbatim, with date)
