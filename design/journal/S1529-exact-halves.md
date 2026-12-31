# S1529: a transfer's other half is found by the exact opposite amount (BR-27)

## Brief
- Policy question (PROCESS.md §3.1): none; no mechanism is added and no outcome reported. No inference: two amounts are opposite or they are not.
- Goal: `domain.match.transfer_halves` compares exactly at any number of digits, and can be stopped. The broad review of 2026-12-30, BR-27 (class (a), latent: nothing calls the function before I8); the owner's triage: "Yes" (2026-12-31), a slice at once on `lane/import`.
- Vertical design: `A-import.md` Flow 2, T1. Implements: ADR-0023. Capabilities: none changed.
- Invariants touched: INV-06 (its check gains a rule).
- Kind and weight: product code (a comparison of money, no new finance meaning) and a gate tightened: Light.
- Write path: none. Dependencies added: none. Boards: none.
- Acceptance tests: `backend/tests/domain/test_match.py::test_two_halves_of_thirty_digits_are_told_apart_exactly`, `scripts/tests/test_check_money_dates.py`.
- Expected doc impact: the check's own docstring. Open questions: none.

## Decisions
- `lane/import` was an ancestor of `next` at 6dc10234 (S1072), so the lane moves forward to it with this slice: no merge commit, nothing to resolve. (agent)
- The rule reads a minus sign before `.amount` in `app/domain` and `app/importing`, as the review asked; `core/statement.py`'s `-a` runs in `exact_context()` (S1503) and stays. (agent)

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Must-not-pass tests: 30 digits of which the last differ taken for the other half (failed before); a search that never asks whether to stop → `test_a_search_for_other_halves_stops_when_asked`; `-line.amount` in either folder → `test_a_minus_sign_before_an_amount_is_refused_where_amounts_are_worked_with`.
- Population: a minus sign before `.amount` in the two folders: one, this one (`check_money_dates.py` over both trees). New regexes: none.

## Verifier
- Round 1 (Light), head 4a71dd44: PASS WITH FINDINGS (0 High, 0 Medium, 3 Low). 4,624 pairs of amounts against exact fractions (0 wrong; 38 at the base), 1,500 random imports the same as before, stopping, the gate's shapes over both trees, 11 mutants (3 survived, one equivalent).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V-1 | Low | d | INV-06's "Enforced by" did not name the new rule: it does. |
| V-2 | Low | c | The rule's test did not hold it to a minus sign: `not a.amount` is a case now. |
| V-3 | Low | c | No test of the window's last day (older): `test_the_last_day_of_the_window_counts`. |

- Its question (`0 - x`, `abs(x)`) is a stated limit in the check's docstring.

## Retro
- Build 15 min, fix 5 min, 1 verifier round, findings 0H/0M/3L. Cheaper gate: the rule this slice adds to `check_money_dates.py`.
