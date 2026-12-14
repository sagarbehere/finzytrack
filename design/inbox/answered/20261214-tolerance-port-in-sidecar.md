# May the main sidecar hold its own copy of Beancount's balance-check tolerance rule?
- Asked: 2026-12-14 by the implementer of S0328 (A-accounts RC1)
- blocks: S0328 (RC1); through it RC2a, RC2b, AC4 and every later reconcile slice that compares a statement figure (A-accounts B.10), and BL-0570
- Rubric item: 4 (changing an ADR, and the enforcement line of an invariant)
- ADRs checked: ADR-0024 (decides it, the other way: see Context), ADR-0054 (the main sidecar never imports Beancount; it asks the engine), INV-02 (its "Enforced by" line), A-accounts design T7 and T12 (the owner's "Apply all (Recommended)" on the technical review). T7's review row is "Tolerance exactly as Beancount": it settled *what* the number is, not *where* the code lives; no review weighed it against ADR-0024.

## Context (plain language, a concrete example first)

When you write `2026-12-01 balance Assets:Bank:Checking 6992.00 EUR`, Beancount does not demand an exact match. Because the amount is written with two decimals, it allows a small slack, the **tolerance**: 2 × 0.5 × 0.01 = 0.01 EUR (0.5 is the ledger's `tolerance_multiplier` option). So a ledger at 6,992.008 "agrees"; one at 6,992.02 does not. Written as `6992` (no decimals), the slack is 0; written `6992.00 ~ 0.1`, it is 0.1.

Reconciliation needs this slack for figures that are **not** balance checks in your ledger yet: a statement's day-end balances, the closing you type, a check Finzytrack is about to write. The accepted A-accounts design (T7) says: one small pure function in the main sidecar, `balance_tolerance(amount, multiplier, explicit)`, that copies Beancount's `get_balance_tolerance` rule (four lines in Beancount 3.2).

Two accepted records say the main sidecar does not hold such a copy:
- **ADR-0024:** "Tolerance: the backend wraps `infer_tolerances` / `compute_residual`." Under "Alternatives rejected": "Own validators, regexes and tolerance math. Rejected: every re-implementation drifted." Its one allowed exception is a **frontend** live indicator, "a port pinned by vectors generated from Beancount".
- **INV-02** ("Finzytrack never reimplements them"), enforced by the concept counters: the tolerance has one home, in the engine (`ledger.beancount_port`); the counter refuses the copy's shapes (`scaleb` of an exponent) anywhere else. ADR-0054 then has the main sidecar ask the engine.

So building T7 as designed changes ADR-0024 and INV-02's enforcement line, which only you decide. The Beancount-generated vectors that would pin a copy already exist (`corpora/vectors/`, the `balance` family: exact, the 0.01 boundary, over it, an integer's 0, an explicit `~`, a multiplier of 0.6).

## Options (cheapest first; PROCESS.md §5, IMP-0114)

1. **Amend ADR-0024: a second pinned port, in the main sidecar's domain kernel** (Cheapest; the design as accepted). `app.domain.tolerance.balance_tolerance` is the main sidecar's one tolerance home (`@concept tolerance` on its side in the concept counters, as `number-format` already has one per side); it must reproduce every vector of the Beancount-generated `balance` family, run in the backend suite, exactly as ADR-0024 already requires of the frontend port. INV-02's rule is unchanged; its "Enforced by" line names this port beside the frontend one. A Beancount upgrade that changes the rule fails the vectors. Cost: none beyond RC1's estimate.
2. **Keep ADR-0024: the engine computes every tolerance with Beancount's own function** (Cleanest by the letter of ADR-0024: one implementation, Beancount's). A check in your ledger gets its tolerance as a mirror column filled at build time by `beancount_port.balance_tolerance` (BL-0570); every statement comparison (the agreement series, the arithmetic, the check dialog's live "agrees") sends its figures to the engine in one batched request. Cost: about +1.5 to 2 agent days (a mirror surface change with its rebuild, a new engine request with its protocol and fault tests), and each reconcile read waits for an engine slot (the reads of this design otherwise use only the mirror).
3. **Keep ADR-0024 and skip the slack for statement figures** (compare exactly). Not offered as a real choice: it would say "your ledger needs +0.008" where Beancount passes, the design's must-not-pass case.

## Recommendation

**Option 1.** The rule is four lines with no state and is already pinned by Beancount-generated vectors, the guard ADR-0024 itself accepts for the frontend port; option 2 buys the same number with a mirror change and an engine round trip on every reconcile read. ADR-0024's worry ("every re-implementation drifted") was about unpinned copies; this one fails the build the day it drifts. Review history: a tolerance port has never been built here (no slices, rounds or Highs); the concept counters (S0104, 28 of 28 mutants killed) and the vectors (S0024) it would rely on are landed.

If you pick option 1, S0328 records it as an ADR-0024 amendment quoting your words, updates INV-02's "Enforced by" line and the concept counters' home table in the same slice.

## Answer (owner, verbatim, with date)
Owner, 2026-12-14, in session (relayed by the orchestrator; one answer to the five open questions of that day): "As recommended for all 5 open questions."
For this note: **option 1**, a second pinned port. `app.domain.tolerance.balance_tolerance` is the main sidecar's one tolerance home (its own entry in `scripts/concept_counters.py`), reproducing every vector of the Beancount-generated `balance` family; INV-02's rule unchanged, its "Enforced by" line names the port. Recorded as ADR-0024's amendment of 2026-12-14 and built in S0328 (A-accounts RC1).
