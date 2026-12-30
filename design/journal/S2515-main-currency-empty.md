# S2515: a main currency with no income or expenses is shown, empty

## Brief
- Policy question: none. No mechanism is added and nothing is written; one rule of S2513 (F1) is corrected for one case. What is acted on is stated: the ledger's first `operating_currency` (ADR-0052). Nothing is inferred from the postings.
- Goal: when the ledger states a main currency, it is a value of the `currencies` source and the default also when nothing is posted in it. A card, inheriting or not, shows it (empty): never `PARAM_UNSET`, never another currency by itself. It is listed, so the user can switch away and back.
- Vertical design: `B-dashboards-boards.md` A1 and B.8 items 15 and 21; `B-dashboards-core.md` B.1 "Generators", B.7 "Params".
- Implements: ADR-0052.
- Capabilities: CAP-GEN-VALUE, CAP-GEN-OPTIONS-FROM (both stay `partial`: a run uses them from S2514).
- Invariants touched: INV-24.
- Kind and weight: product code (shipped); Light.
- Write path: none. Dependencies added: none. Boards: none (no screen).
- Acceptance tests (new): `test_params.py::test_a_main_currency_with_nothing_posted_is_the_default_and_can_be_chosen`, `::test_a_card_that_inherits_a_main_currency_with_nothing_posted_shows_it`; `test_sources.py::test_only_the_main_currency_is_offered_with_nothing_posted_in_it`.
- Expected doc impact: B-boards A1, B.8 item 15 and its test list; B-core B.1, B.7; two capability rows; the catalog's words for `currencies` (a generated contract). User docs: none (BC22).
- Unchanged: several currencies and none stated as main, the card asks; only one, that one; a card whose own fixed options leave out the dashboard's value asks (S2513 F1); another operating currency with nothing posted is not listed.
- Neighbours: the one other way in is a value in the address: the main currency there is now accepted, where it was `rejected`. The workspace's override has no reader yet (S2513), so the ledger's option is what is read.
- Open questions: none.

## Decisions
- **What a one-currency card shows** (owner, 2026-12-29). Asked: "Your ledger's main currency is INR, but it has no income or expenses in INR. What should a one-currency card show? A. Empty, in INR (recommended): you can still switch currency. B. Ask you to choose: how it works now." Answer (verbatim, with the answer to another question first): "B and A", so A here.
- **The rule is in the list, not in `inherits`** (agent): with the main currency an option, every card takes it by the rule that was there; no second exception.
- **Two older expectations corrected, not one** (agent): the two inheriting rows of S2513's F1 test that asserted asking (one now has fixed options without INR, so F1 stays tested for a currency), and `test_sources.py`'s list, which left out a main currency with nothing posted.

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Tests first, at 0db71a89: 4 failed (the two new tests of `test_params.py`, three cases, and the corrected list). `test_only_the_main_currency_is_offered_with_nothing_posted_in_it` passes there: it holds what must not be offered.
- Checks, each with its must-not-pass test: the list → that test; the card → the two tests of `test_params.py`; F1 kept → `test_a_card_that_cannot_take_the_dashboards_value_asks_and_never_uses_its_own_default`.
- Self-mutation: not run (Light; no ledger data, privacy or security).
- Population: none claimed. New regexes: none.
- Contracts: `dashboard-catalog.json` (the words of `currencies` and the catalog's version). No operation, error or schema changed.

## Verifier
- Round 1, head bb20e618 (and 0db71a89): PASS WITH FINDINGS (0 High, 0 Medium, 2 Low). Attacks: 5 (12 ledgers through the engine's mirror; fixed options; an unlisted currency in the address; 7 mutants, all killed; the new tests on the base).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V1 | Low | e | `option "operating_currency" ""` gave a blank default and a blank option. An empty one is left out: `test_an_empty_operating_currency_states_none`. |
| V2 | Low | d | B-core B.1 cited BL-2513 for the override that nothing reads. The row is BL-2520, filed now. |

## Retro
- Build about 15 min, fix 5 min, 1 verifier round, findings 0H/0M/2L. Cheaper gate: an owner's answer is applied to the question it answered; S2513 stretched "ask me for currency" to ledgers that state a main one.
