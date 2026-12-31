# May the generated draft fold vectors be named as a synthetic file, so the staged-file guard lets them in?
- Asked: 2026-12-31 by the implementer of S1074 (BL-1178, Θ9a)
- blocks: S1074's hand-off (everything else is built and its tests pass locally; the file is not committed)
- Rubric item: "always the owner's": loosening a gate (the staged-file guard)
- ADRs checked: none decides it; the guard's named exemptions are owner approvals recorded as IMP-0058, IMP-0112 (a synthetic JSON file in `corpora/`), IMP-0117, IMP-0122, IMP-0127 (mock-ups).

## Context
Your OQ-1 "C" (2026-12-31) keeps the draft's fold in the window and in the server, held equal by cases the server makes at random and the window replays. S1074 built that: `backend/scripts/gen_draft_fold_vectors.py` invents 200 cases (transactions such as `2024-01-05 * "Shop" "lunch"` with postings like `Assets:Cash 10.00 USD`, then edits, undos and the server's result) and writes them to `corpora/vectors/draft_fold/draft_fold.json`. The window's test reads that file.

The commit guard reads the file as a bank statement (each case is a line with dates beside amounts) and refuses it. It is a false positive: every row is invented by the generator from a fixed seed, nothing comes from a ledger, the privacy scan finds nothing in it, and `scripts/check_generated.py` refuses any version that is not the generator's own output. Exempting a file from the guard is a loosening, so it needs your words, as the trail's golden record did (IMP-0112, 2026-12-07: "Exempt this one file").

Reformatting the file so the guard no longer sees dates and amounts on one line would hide its content from a guard; the implementer did not do that.

## Options (cheapest first)
1. **Exempt this one file (Cheapest and Cleanest).** Add the exact path `corpora/vectors/draft_fold/draft_fold.json` to the guard's named synthetic files (`SYNTHETIC_ASSETS` in `scripts/check_staged.py`), as IMP-0112 did. It must still parse as JSON; near names are still sniffed; the privacy scan still runs on it; `check_generated.py` still proves it is the generator's output. A test pins the list. About 15 minutes.
2. **Do not commit the cases; the window's test makes them when it runs** (it would start the backend's Python to run the generator into a temporary file). No exemption, but the window's unit tests then need the backend's Python environment, on every machine and in CI's frontend job, and a frontend test run gets slower. About half a day, and a new coupling between the two suites.
3. **Drop the shared random cases** and keep the fold's equality to hand-written window tests. That goes back on OQ-1 "C".

## Recommendation
Option 1: the same kind of file and exemption you approved in IMP-0112, one exact path, every other check still on; option 2 buys nothing for privacy (the content is invented either way) and couples the suites. The mechanism it serves (the random cases) is new in S1074, no review rounds yet; the guard's exemption list has had five owner-approved entries and no escape.

## Answer (owner, verbatim, with date)
2026-12-31, in session (relayed by the orchestrator), choosing option A, offered as "Add this one exact file (corpora/vectors/draft_fold/draft_fold.json) to the guard's list of known test files; any other name stays refused, and the file must still read as test data": "A". Recorded as IMP-0156.
