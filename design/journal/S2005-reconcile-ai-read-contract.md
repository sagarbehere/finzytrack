# S2005: Reconcile's AI read contract: one way in, one read per session, a stop

## Brief
- Goal: commit, on `lane/accounts`, item 10 of the AI Assistant design's joint read, Part 2.3 ("On `lane/accounts`"): the `reconcile.statement.fill_from_ai` row of A-accounts B.4 gains `session_id?` (without it, `account` and `commodity` are required and the call starts the reconciliation as `reconcile.statement.stage` does, answering `{job, session_id}`), one AI read per session (`AI_READ_RUNNING`), its progress through `reconcile.sessions.get`, its stop `reconcile.ai_reads.stop {session_id}` (window only), and the PDF password as a `Secret` left out of the answer book's digest; the errors cell gains `AI_CANNOT_READ_IMAGES`, `AI_READ_RUNNING`, `RECONCILE_IN_PROGRESS`, `RECONCILE_SESSIONS_FULL`. Source: the IMP-0124 re-read of draft 5 (T5, T6, T26) and the orchestrator's decision of 2026-12-19 ("one way in, as `stage`"; recorded in the design archive's draft-6 notes) that item 10 is committed on `lane/accounts` now. Items 1-9 landed in S2004 and are not reapplied.
- Vertical design: `design/specs/verticals/A-accounts.md`, B.4's reconcile operations table, the row `reconcile.statement.fill_from_ai`.
- Implements: the joint read's item 10; L-assistant T5, T6, T26. `design/specs/verticals/L-assistant.md` is committed on `next` by S1026 (37437a78); the row's references to L-assistant resolve on this lane after it merges `next`.
- Capabilities: CAP-RECON-AI-READ (row on `next`, as in S2004); no row changes here.
- Invariants touched: none (records only). INV-23: the password is named only as a type.
- Kind: records (design text); no code.
- Risk class / lane: Low / light (docs push mode).
- Acceptance tests: none (no behaviour); the record gates.
- Expected doc impact: `A-accounts.md` (one row), this journal.
- Neighbours: the same decision's other halves (shared-layer §2.1's `*.ai_reads.stop` as window only, I-investments' `reconcile.holdings.fill_from_ai` with the same shape) are on `next`; nothing of theirs is written here (shared-layer §7.2). The builder is L-assistant AS6c (after RC3a, re-read T8), the tab AS6d.
- Open questions: none.

## What changed
- `design/specs/verticals/A-accounts.md` B.4: item 10's two replacements in the row `reconcile.statement.fill_from_ai`. Each old text was asserted to occur exactly once at a296ef74 before replacing; afterwards a script extracted item 10's new texts from the joint read and found each once in the file, the old texts none.

## Decisions
- Applied verbatim, no wording adapted (agent). The row now says "window only" twice: once for the stop (in its parenthesis) and once for the operation itself, as item 10 words it.
- No backlog row: item 10 asks for none (its builders are L-assistant AS6c and AS6d).

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse: none added or changed (records only).
- Self-mutation: not applicable (no check).
- Population: none claimed.

## Verifier
- Round 1, head 8840900a: PASS WITH FINDINGS (3 Low, d). Fixed in this commit, which lands the slice (the orchestrator's call; Light records slice, no round 2).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F-1 | Low | d | The row's errors left out the start path's codes. Added `ACCOUNT_UNKNOWN`, `ACCOUNT_NOT_RECONCILABLE {why: kind \| closed \| holds_security}` and `RECONCILE_IN_PROGRESS` with `reconcile.statement.stage`'s payloads, scoped to "when it starts the reconciliation". |
| F-2 | Low | d | "Progress through `reconcile.sessions.get`" had no field there, and the stop had no row. `get` now answers `ai_read?: {job, state, error?}` (AS6c settles the shape), and B.4 gains a `reconcile.ai_reads.stop {session_id}` row as L-assistant on `next` gives it (`{stopping}`, `SESSION_UNKNOWN`). |
| Q-1 | Low | d | A failed or stopped read must leave nothing behind. The orchestrator decided on 2026-12-19: the reconciliation the press started is discarded, and one that existed before stays as it was. Recorded in the row and in §3 From AI's failure sentence. |

## Retro
- Build 15 min, fix 10 min, 1 verifier round, findings 0H/0M/3L. Cheaper gate: the joint read's item could have named the neighbour rows (`sessions.get`, the stop) that its sentence relies on, so the verifier would not have to find them. Process checks: none fired.
