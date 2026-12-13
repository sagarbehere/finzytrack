# May the Accounts mock-up be exempt from the staged-file guard's statement check, as Import's is?
- Asked: 2026-12-12 by the S0309 implementer
- blocks: committing `design/specs/verticals/assets/A-accounts/mockup.html` (the owner's "Yes, do that for Accounts", 2026-12-12); nothing else in S0309, which lands without the file
- Rubric item: loosening a gate (the staged-file guard, INV-23)
- ADRs checked: none decides it. IMP-0117 (on `lane/import`, S0277) exempted only `assets/A-import/mockup.html`, by name, with the owner's words; it says "each entry is a loosening".

## Context (plain language, a concrete example first)
The Accounts mock-up shows invented rows with dates and amounts, such as an Activity row in which Tallyfox (connected AI app) reconciled the card through the end of November and the statement lines of the worked example. The staged-file guard (`scripts/check_staged.py`) refuses any text file with five or more dated lines with amounts, because that is what a real bank statement looks like. So `git commit` refuses the mock-up. The privacy scan finds nothing in it (two date-and-time false positives carry its allow mark).

Import's mock-up had the same problem; the owner approved naming that one path in the guard (`STATEMENT_SNIFF_EXEMPT`, IMP-0117). That list exists only on `lane/import` so far; `next` has no such list until the lane merges.

## Options (cheapest first)
1. **Wait for `lane/import` to merge into `next`, then add the Accounts path to its `STATEMENT_SNIFF_EXEMPT`** (one line in the guard and its meta-test, quoting your approval), and commit the mock-up. **Cheapest and Cleanest**: one mechanism, one more named path; no duplicate code. It waits for S0307's landing and the lane's merge.
2. **Port the exemption list to `next` now** (the same code as `lane/import`), with the Accounts path. Available today, but it changes a data guard on `next` in a docs slice (a tooling review round) and conflicts with the lane's copy at the merge.
3. **Keep the mock-up out of the repo**: agents read the design text only. No loosening, but it goes against your "Yes, do that for Accounts".

## Recommendation
Option 1: it is the same loosening you approved for Import, on one more named path, with no duplicate guard code. The Accounts UI slices start only after the reads and writes (AC1a onward), so the short wait costs nothing. Mechanism history: IMP-0117 (S0277), no finding since.

## Answer (owner, verbatim, with date)
"Exempt this one path (Recommended)" (owner, 2026-12-12, in session). Recorded as BL-0527: the path joins `STATEMENT_SNIFF_EXEMPT` after `lane/import` is merged into `next`.
