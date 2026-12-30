# S3007: three published versions of a journal in the privacy scan's history list

## Brief
- Policy question (PROCESS.md §3.1): none; no mechanism is added. `privacy_scan.HISTORY_BASELINE` exists for findings already in v0.4's public history (S0031).
- Goal: the known history passes the range scan again (`test_push_gate`'s `FloorHistoryPart3`), which S3005's stricter rule broke: three old versions of `S0027-demo-generator.md` name a commit of this repository after "Base SHA:", without backticks.
- Implements: S3005's landing escape. Invariants touched: INV-23 (its scan).
- Kind and weight: tooling, Light; it touches a guard of real-data privacy, so a verifier reads it.
- Write path: none. Dependencies added: none. Boards: none.
- Acceptance tests: `FloorHistoryPart1` to `3`; the rest of the scripts' meta-tests.
- Expected doc impact: none.
- Open questions: none.

## Decisions
- Each row names one exact blob and the entropy rule, as the four before it. All three blobs are on origin, and the only value the rule finds in them is `7188a88268d7244c5869525f225a0c500d5d9165`, a public commit here. The rule itself is unchanged: such a line in a new file is refused. (agent)

## Hand-off
- Tests first: `FloorHistoryPart3` failed at 9990a23f with these three findings alone.
- New regexes: none. Population: the findings of the range from the floor to 796353ab: 3 new, 3 rows.

## Retro
- Cheaper gate: S3005 ran the scan's three test files and not the scripts' whole meta-tests, which take 2 minutes and scan the known history; a change to a scan rule runs them before its landing.
