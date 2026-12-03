# ADR-0004: Python 3.13 and Beancount 3.2.0 are pinned for v0.4.0

This record pins the Python runtime and the Beancount version, and states when they move.

- **Status:** Accepted
- **Date:** 2026-10-24
- **Deciders:** agent (proposal), owner (accepted with the final-review corrections)
- **Area:** stack

## Context

- The overlay loader (ADR-0010) is a replica of Beancount 3.2.0's `_parse_recursive`. Its equivalence with `load_file` was shown on 3.2.0.
- Beancount 3.2.0 ships wheels only for CPython 3.9–3.13. Beancount 3.2.3 adds 3.14.
- The legacy oracle runs Beancount 3.2.0 on Python 3.13. Comparing old and new apps on different Beancount versions would add noise to every divergence.
- Python 3.15.0 was released on 2026-10-09, too new for the 14-day rule (ADR-0050).

## Decision

- **Python 3.13.16**, managed by uv 0.13.0 with `exclude-newer = "14 days"`.
- **`beancount==3.2.0` exactly**, and `beanquery` 0.2.0. Only `ledger.beancount_port` imports Beancount.
- **After v0.4.0**, the first slice moves to **Python 3.14 + Beancount 3.2.3**. It re-mirrors the overlay replica if the loader changed, and it lands only when the D2 equivalence suite is green (ADR-0010, guardrail 2).
- While the oracle comparison runs, the new and the legacy app stay on the same Beancount version.

## Alternatives considered and rejected

- **Python 3.14 + Beancount 3.2.3 from the start.** Rejected: version noise in every oracle comparison, and a re-mirror of the overlay replica in the middle of the riskiest milestone.
- **Python 3.15.** Rejected: released less than 14 days before the pins were set.

## Consequences

- Any Beancount upgrade, including security fixes, is its own slice with the full T1 suite plus the D2 equivalence suite.
- The overlay module carries a header naming Beancount 3.2.0 and the function it mirrors.

## Amendment (2026-12-03): Beancount 3.2.3 before v0.4.0; Python stays 3.13 (S0213, BL-0370)

The owner moved Beancount ahead of the Python move (2026-12-02, in session, to "a small slice to move to 3.2.3 ... after S0212 and before step 7. Want me to add it to the plan?": "Yes"), and then chose, to the options "3.2.3, legacy on 3.2.0 (Recommended)" / "Move legacy too": **"3.2.3, legacy on 3.2.0 (Recommended)"**, whose text was "Pin v0.4 at exactly 3.2.3; Python stays 3.13 until after v0.4.0; the legacy app and its oracle environment stay on 3.2.0. If any behaviour pinned by our tests turns out to differ, the slice stops and brings you options."

- **`beancount==3.2.3` exactly** in the engine and in v0.4's oracle environment (`scripts/oracle`, pinned to the app's version so the write corpus, the vectors and the goldens are checked with the Beancount the app runs). **Python stays 3.13.16** until after v0.4.0; that later slice moves Python alone.
- **The legacy app keeps 3.2.0** (its own environment in the legacy worktree). The owner confirmed this reading of "its oracle environment" (2026-12-03, in session, to "Confirming your ADR-0004 answer "3.2.3, legacy on 3.2.0": we read "its oracle environment" as the legacy app's own environment, which stays on 3.2.0. v0.4's own oracle scripts (scripts/oracle ...) move to 3.2.3 with the engine; a test requires the two to match. Is that what you meant?"): **"Yes, as read (Recommended)"**. The decision above that both apps stay on one Beancount while the oracle runs is replaced by this: 3.2.3's default behaviour is 3.2.0's (S0213 compared the two releases' sources): the loader functions the overlay mirrors are byte-identical, the C grammar and lexer sources are unchanged, and no number changes unless a ledger sets the new option `use_precise_interpolation` (3.2.0 refused it as an invalid option). Other changes exist outside the load: the `allow_pipe_separator` deprecation message ("temporarily" for "temporary", shown as Beancount words it); the printer (tags and links spaced, a zero balance tolerance and a currency-only cost printed); `DisplayContext.quantize` (12 extra digits, was 9); `bean-example` (an entry on the end date kept); `bean-check --json`; a new `ops.find_prices.find_unpriced_currencies`; `tools/treeify`'s account pattern. Neither the engine nor `scripts/oracle` uses any of them except the message, which Beancount reports, and the printer, which only the oracle harness calls, on both sides with one version.
- **Not 3.2.1 or 3.2.2:** they made the finer fill the default, which changes filled-in amounts of existing ledgers; 3.2.3 made it opt-in again.
- The engine follows the new option where it reproduces Beancount's fill (`beancount_port.quantize_fill`, ADR-0024), and the `(10/0) USD` stop of the C parser (BL-0236) is pinned by a test, so the next upgrade shows whether it changed. The D2 run on copies of the owner's ledgers was skipped by the owner's choice ("Skip it (Recommended)", 2026-12-02).

## References

review:25 §10 and §14 item 2; review:F §3.10; ADR-0010, ADR-0050; INV-02.
