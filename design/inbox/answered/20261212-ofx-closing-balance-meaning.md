# What should the Import page say for an OFX file's closing balance when the file holds lines of the as-of day or later, or counts its balance the other way?
- Asked: 2026-12-12 by the S0304 implementer (Import I3, the OFX reader); corrected in S0304 fix rounds 1 (red team F3), 2 (verifier R2-1), 3 (verifier R3-3) and 4 (verifier round 4, F2)
- blocks: nothing (the reader keeps the facts each option below needs; the screen that shows the balance is slice I10/I11)
- Rubric item: 2 (finance semantics a user sees: what a number means)
- ADRs checked: ADR-0028 ("an OFX `DTASOF` is often the download time, so the last fully closed day is used") and A-import D16 (the balance "is shown at the end of the day before `DTASOF`'s civil date"). Neither says what to do when lines of that same day, or of later days, are in the file, nor how the balance's sign is set apart from the amounts' sign.

## Context
An OFX file states one closing balance (LEDGERBAL): an amount and the moment it was taken (DTASOF). OFX calls it the ledger balance: what the account held at that moment, counting what was posted up to then. The design (D16) shows it "at the end of the day before DTASOF", because that day is surely over. Two things make that figure wrong in some files, and the file does not always say which case it is.

**What the file lets the reader see** (S0304, checked against the code):
- DTASOF's date, and its time of day when the file writes one. A file may write `20260316` (no time; below, `+` joins a date and the time written right after it), `20260316`+`091200` (09:12), or a placeholder such as `20260316`+`000000` or `20260316`+`120000` that is not the real moment; the reader cannot tell a placeholder from a real time.
- Each line's date only. OFX lines may carry a time too (DTPOSTED), but the reader keeps the date, so nothing can say whether a line of DTASOF's day was posted before or after DTASOF's time. Many banks write no real time on lines anyway.
- How many lines are dated on DTASOF's day and after it, with their sums; the statement's last day (DTEND) when the file states it; and the lines it could not read (listed for you to check), whose dates it cannot know.

**Case 1a: lines on the as-of day.** You download on 16 March at 09:12. The file says 1,000.00 at that moment and holds a coffee of −4.50 dated 16 March, posted that morning, so it is in the 1,000.00. The balance at the end of 15 March was 1,004.50; the design's figure "1,000.00 at the end of 15 March" is wrong by the coffee.

**Case 1b: the same file shape, the other answer.** DTASOF is `20260316`+`000000` (the start of the 16th, or a placeholder) and the file again holds a −4.50 line dated 16 March. If 00:00 is real, the balance holds nothing of the 16th: "1,000.00 at the end of 15 March" is right, and subtracting the coffee (1,004.50) would be wrong. The reader sees the same facts in 1a and 1b (one line on DTASOF's day, a stated time); only the bank knows which is true.

**Case 1c: lines after the as-of day, or a list that stops too early.** A file may take the balance at a cut-off (15 March) and still list lines dated after it (−100.00 on 20 March): those are not in the balance and must never be subtracted. And the file's list may stop before DTASOF's moment: with DTEND 14 March and DTASOF 16 March, the balance may hold lines of the 15th and 16th the file does not list. The same holds when DTEND is on DTASOF's own day: DTEND `20260316` (or `20260316`+`120000`) with DTASOF at 18:00 on the 16th and no line dated the 16th, a −4.50 posted on the 16th after DTEND is in the bank's 1,000.00 but not in the file, so the end-of-15th figure would be 1,004.50. The reader keeps only DTEND's date, so it cannot tell DTEND at 00:00 from DTEND at 23:59 on that day.

**Case 2: a card file whose balance counts the other way.** OFX says a card purchase is negative (you owe more). Some card issuers follow that for the lines but write the balance as a positive "amount you owe" (or the reverse). The one sign flip then turns the lines right but the balance wrong, so "you owe 142.50" shows as "in credit 142.50". The CSV reader has a separate `balance_sign` for exactly this; OFX has no running balance to detect it from.

How often: I have no real files to count from. Placeholder times and date-only DTASOFs are common in bank exports; a line dated on the download day happens whenever you download during a day on which the bank posted something; a list that stops before DTASOF is less common. Today nothing is written from this number (the balance assertion is BL-0486, after v0.4); it is shown only.

## Options (cheapest first)
Case 1:
1. **Show it as the design says** ("the bank's balance at the end of the day before DTASOF"), and state the limit. Wrong in case 1a and in case 1c's short list; right in 1b by chance. No new code. **Cheapest.**
2. **Claim a closed day only when the file proves it; otherwise show the bank's figure at its own moment.** The page says "1,000.00 at the end of 15 March" only when all three hold: no line is dated on DTASOF's day; no line was listed as unreadable; and DTEND (the statement's last day) is a day **after** DTASOF's day, so the list covers the whole of DTASOF's day. Otherwise it says "1,000.00 on 16 March, as the bank states it (time given: 09:12)", adds "1 line of 16 March may or may not be in this figure" when there is one, and names lines dated after DTASOF ("2 lines dated after 16 March are not in it"). The page uses the reader's `stated`, `stated_time`, `day_lines`, `after_lines`, `end` and the listed rows; the reader needs no change. **Cleanest.**
   Why the closed-day figure is then right: the list covers DTASOF's whole day and holds no line of it, so nothing was posted on that day before DTASOF, and the bank's balance at DTASOF equals the balance at the end of the day before. What this rests on, which the reader cannot check: that the bank lists every line posted up to DTEND, and that its DTPOSTED, DTEND and DTASOF are written in one time zone (the reader reads each date as the file writes it). In 1a, 1b and the 1c cases it never claims a closed day; it shows the bank's figure at the bank's stated moment.
3. **Subtract the lines of DTASOF's day whenever a time is stated.** Right in 1a (1,004.50 at the end of 15 March), wrong in 1b (shows 1,004.50; 1,000.00 is right), and the reader cannot tell the two apart. The page uses `day_sum`; the reader needs no change.

Case 2:
1. **One flip for both, stated.** **Cheapest.**
2. **A separate balance sign for OFX**, as the CSV rule's `balance_sign`, stored with the flip. The reader keeps the balance in the file's sign, so the page can apply it; storing the switch belongs to the slice that stores the flip. **Cleanest.**

## Recommendation
Case 1: option 2. On what the reader keeps, it shows a closed-day figure only when the file itself proves it (a list that covers the whole of DTASOF's day and holds no line of that day, and no unreadable line), and in every other case the bank's own figure at the bank's own moment, so it is never wrong unless the bank's file contradicts itself (a missing line, mixed time zones). It keeps "the last fully closed day" that ADR-0028 asks for wherever the file proves it, for a few conditions on the page. Its cost: a download whose DTEND is the download day (a common shape, though I have no real files to count) gets the bank's figure at its moment, not a closed day. Case 2: option 1 now (a display-only number, rare, and the details show the file's own figure), option 2 when the OFX flip gets its storage.

## Answer (owner, verbatim, with date)
"Closed day only if proven (Recommended)" (owner, 2026-12-12, in session): case 1 option 2 (a closed-day figure only when the file proves it; otherwise the bank's figure at its own moment); case 2 option 1 now (one flip, stated), option 2 when the OFX flip gets its storage.
