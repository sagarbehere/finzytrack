# Under a rule's sign flip, should "500.00 Dr" in one amount column mean the same thing in a CSV and in a spreadsheet?
- Asked: 2026-12-12 by the S0296 implementer (fix round 5; verifier round 5, R5-1)
- blocks: nothing (S0296 lands with option 1 stated as a limit; the answer may need a small follow-up slice)
- Rubric item: 2 (finance semantics a user sees: a sign convention)
- ADRs checked: `design/decisions/` searched for sign flip, `negate_amounts`, `dr_cr` and Dr: no ADR covers it. The present behaviour comes from the orchestrator's disposition in S0296 fix round 4 (journal), not from an owner answer.

## Context
Some banks print a side word next to each amount: "Dr" (debit: money out of your bank account, or a purchase on your card) and "Cr" (credit: money in, or a payment to the card). A rule can also have a **sign flip** (`sign: flip`). It turns every amount around, which suits card statements that print purchases as positive numbers.

Today the same-looking cell reads with **opposite signs**, depending on how the file stores it. Take a card rule with `sign: flip` and one amount column:

- **In a spreadsheet, as a number** (500, formatted to show "500.00 Dr"): the reader takes the number +500. The flip makes it −500, a purchase. The "Dr" agrees, so the row reads as **−500.00**.
- **As text** (a CSV line, or a text cell in a sheet, "500.00 Dr"): the CSV reader takes "Dr" as the number's own minus, so it reads −500. The flip then makes it **+500.00**, a payment.

Neither row is listed for you to check. If one rule serves both a bank's CSV export and its XLSX export (a rule may), and you set the flip so the XLSX reads correctly, its CSV purchases import as payments without any warning. Under `as_written` (no flip), the number cell is listed and the text reads −500.

It is unlikely: it needs a bank that writes Dr/Cr words in a single amount column, plus a flip, plus either both exports through one rule or a sheet that mixes number and text cells. But when it happens, the amounts are silently wrong. (Repro: the verifier's `probe_text_vs_number.py`: `flip ['LINE -500.00', 'LINE 500.00']`.)

## Options (cheapest first; mark Cheapest and Cleanest; PROCESS.md §5, IMP-0114)
1. **Keep it as now and state it** (IR13 c, the rule docs). Nothing changes in code. A shared rule can still read one export with the wrong sign, silently. **Cheapest.**
2. **List every Dr/Cr word in a single amount column under `flip`, in both readers** (a number's format or text). Dr/Cr can then never be misread silently. But a card XLSX whose purchases are +500 shown "Dr" can no longer be imported at all: `flip` lists it under this option, and `as_written` lists it already (+500 contradicts Dr). It has no debit/credit column to map instead.
3. **Judge the spreadsheet's word before the flip, as the CSV reader does.** Dr then always means "the number's minus". The same card XLSX is blocked as in option 2, and under `flip` the CSV text "500.00 Dr" still reads +500 with no warning.
4. **One meaning for Dr everywhere: Dr is money out (a purchase on a card), Cr is money in, as the ledger counts it. A row whose result contradicts its word is listed, in both readers.** For a number cell this is today's rule (the card XLSX reads −500 under `flip`). For text under `flip`, "500.00 Dr" reads +500, which contradicts Dr, so the CSV reader lists it instead of reading it silently: under `flip`, **every** row of a single amount column whose text carries Dr or Cr is listed. Under `as_written` nothing changes. About half a day, in the CSV reader only. **Cleanest** (one meaning, never silent, nothing real blocked).

## Recommendation
**Option 4.** It removes the silent misread, as option 2 does, but keeps the card XLSX importable, and the change is one check in one reader. A listed row never puts wrong money in the ledger. (The verifier suggested option 2 as the cleanest. I recommend option 4 instead: options 2 and 3 both block the XLSX shape that today's rule reads correctly.)

Mechanism history: the sheet's sign check (`sheet_rows._sign_fault`) was built in S0296 fix rounds 2-4 (verifier rounds 2-6; no High on this check: rounds 2 and 3 had four, on format length, number range, an unknown encoding and a number's exponent). The CSV side (`parse.WrittenSign`, the Dr/Cr contradiction checks) landed in S0282. Option 4 adds one branch to the CSV reader's single-column path. Until you answer, the behaviour stays as option 1, stated in IR13 (c).

## Answer (owner, verbatim, with date)
"Dr = money out (Recommended)" (owner, 2026-12-12, in session): option 4, one meaning for Dr everywhere; a row whose result contradicts its word is listed, in both readers (the CSV reader's single-column path under flip).

## Superseded in part (owner, 2026-12-13)
Option 4's "list, never read" rested on "blocks nothing real". The finance red team of S0320/S0321 (F1) found a real shape it blocks: Indian card CSVs (HDFC/SBI style) print purchases plain and payments and refunds with `Cr` in one amount column (`500.00`, `1,000.00 Cr`). Under `flip` every payment was listed; under `as_written` every purchase read as money in. No rule setting read the file, while the same bank's XLSX read correctly under `flip`.

Asked in session: "Should Dr/Cr be read as written in every layout, with the flip applied only to amounts that carry no Dr/Cr word (option b)?" Option (b) as put: a Dr or Cr word names its side as written (Dr = money out, Cr = money in) and the rule's `sign: flip` applies only to amounts that carry no Dr/Cr word; in both readers (CSV/tabular and spreadsheet, the sheet's `_sign_fault` included) and in every layout (single amount column, split debit/credit columns, `dr_cr` indicator).

Answer (owner, 2026-12-13, in session, verbatim): "(b) for F1"

What stays: "Dr = money out" everywhere, in both readers. What changes: such a row is read as its word says, never listed for the flip (`amount_word_contradicts_sign_flip` is removed). As built in S0321 fix round 1: a `dr_cr` column's indicator counts as the row's word; a spreadsheet's number shown with a Dr or Cr word alone is read as the same text; in a split layout an amount with no word is still flipped (BL-0538 asks whether to refuse `flip` there).

Later (owner, 2026-12-13, in session: "Rules should refuse split on flip ie Option B"; `20261213-flip-on-split-or-indicator.md`, S0321 fix round 2): a rule with debit and credit columns or a `dr_cr` column is refused a flip, so the word-or-indicator reading under `flip` is now that of a single amount column only.
