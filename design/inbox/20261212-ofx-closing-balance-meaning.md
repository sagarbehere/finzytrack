# What should the Import page say for an OFX file's closing balance when the file holds lines of the as-of day or later, or counts its balance the other way?
- Asked: 2026-12-12 by the S0304 implementer (Import I3, the OFX reader); corrected in S0304 fix round 1 (red team F3)
- blocks: nothing (the reader keeps the facts each option below needs; the screen that shows the balance is slice I10/I11)
- Rubric item: 2 (finance semantics a user sees: what a number means)
- ADRs checked: ADR-0028 ("an OFX `DTASOF` is often the download time, so the last fully closed day is used") and A-import D16 (the balance "is shown at the end of the day before `DTASOF`'s civil date"). Neither says what to do when lines of that same day, or of later days, are in the file, nor how the balance's sign is set apart from the amounts' sign.

## Context
An OFX file states one closing balance (LEDGERBAL): an amount and the moment it was taken (DTASOF), often the moment you downloaded the file. OFX calls it the ledger balance: what the account held at that moment, counting what was posted up to then. The design shows it "at the end of the day before", because that day is surely over.

**Case 1a: lines on the as-of day.** You download on 16 March at 09:12. The file says the balance is 1,000.00 at that moment, and it also holds a coffee of −4.50 dated 16 March (posted that morning, so it is in the 1,000.00). The balance at the end of 15 March was 1,004.50, but the page would say "1,000.00 at the end of 2026-03-15": wrong by the coffee. Many banks date lines without a time, so this happens whenever you download on a day with a posted line.

**Case 1b: lines after the as-of day.** Some files take the balance at a cut-off (the statement's closing date, 15 March) and still list lines dated after it (a payment of −100.00 dated 20 March). That −100.00 is not in the balance taken on 15 March, so it must never be subtracted from it. The page would say "1,000.00 at the end of 2026-03-14", which is right only if no line of 15 March is in the file (case 1a again).

**Case 2: a card file whose balance counts the other way.** OFX says a card purchase is negative (you owe more). Some card issuers follow that for the lines but write the balance as a positive "amount you owe" (or the reverse). The one sign flip then turns the lines right but the balance wrong, so "you owe 142.50" shows as "in credit 142.50". The CSV reader has a separate `balance_sign` for exactly this; OFX has no running balance to detect it from.

Today nothing is written from this number (the balance assertion is BL-0486, after v0.4); it is shown only. For each statement the reader (S0304) keeps the balance in the file's sign and in the ledger's, DTASOF's civil date and the day before it. It also keeps two separate counts and sums: the statement's lines dated on DTASOF's day, and those dated after it. Lines it listed as unreadable are not counted.

## Options (cheapest first)
Case 1 (a and b):
1. **Show it as the design says, and state the limit.** Wrong by the as-of day's lines when there are some; nothing said about lines after it. No new code in the reader or the page. **Cheapest.**
2. **Subtract the file's own lines dated on the as-of day, and say so; say that lines dated after it are not in the balance.** "1,004.50 at the end of 15 March (the bank's 1,000.00 at 09:12 on 16 March, less 1 line of that day)". Lines after that day are named in the details ("2 lines dated after 16 March are not in this balance") and never subtracted. Exact when the bank's balance holds the lines it lists for its own day, which is what a ledger balance means. The page subtracts the reader's same-day sum; the reader needs no change. **Cleanest.**
3. **Show the balance at its own moment** ("1,000.00 at 09:12 on 2026-03-16") whenever the file holds lines of that day, and at the end of the day before otherwise; lines after it named as in option 2. Never wrong, but then there is no closed day to compare with. The reader needs no change.

Case 2:
1. **One flip for both, stated.** **Cheapest.**
2. **A separate balance sign for OFX**, as the CSV rule's `balance_sign`, stored with the flip. The reader keeps the balance in the file's sign, so the page can apply it; storing the switch belongs to the slice that stores the flip. **Cleanest.**

## Recommendation
Case 1: option 2. It is exact under the ledger-balance meaning, costs a few lines on the page, and keeps "the last fully closed day" that ADR-0028 asks for; lines after the as-of day are never subtracted. Case 2: option 1 now (a display-only number, rare, and the details show the file's own figure), option 2 when the OFX flip gets its storage.

## Answer (owner, verbatim, with date)
