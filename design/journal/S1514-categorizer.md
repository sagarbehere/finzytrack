# S1514: the categorizer as its own package (A-import I9a, part 1)

## Brief
- Policy question (PROCESS.md §3.1):
  1. **Which setup needs it?** Every import and every uncategorised posting: a line has one side the statement gives and one side only the user knows. A policy cannot forbid it; the owner asked for all three kinds of suggestion (Q4, 2026-12-09: "Both: rules, last time, then classifier (Cleanest)"; D8, 2026-12-27: I9a whole before U3). The slice reports no write outcome: a suggestion is an answer a caller puts in a draft, never a save.
  2. **Two or more fix rounds before?** No earlier categorizer journal. The nearest family, Import's matcher (S1510), had seven, most of them on inferences ("the same line", "already in your ledger"); the owner's rule there, "Show, don't pair", is taken here as: say the evidence, never a conclusion.
  3. **What a rule here could infer that the data does not state, and what it acts on instead** (IMP-0148):

     | # | The inference | What is acted on |
     |---|---|---|
     | N1 | Two different payee texts are one merchant (v0.3 dropped words with digits, `com`, `aplpay`, punctuation) | The payee as written; only letter case and runs of white space are ignored. `SHOP 0142` and `SHOP 0187` are two payees. No likeness, no cleaning |
     | N2 | A line with no payee is from the merchant its narration names | No payee: "last time" does not answer |
     | N3 | Which posting of a past transaction is "the category" (v0.3: its first Income or Expenses posting) | Only transactions with exactly two postings, both written by the user, in one commodity with no cost or price, of opposite signs: the other side is then the only other posting. Everything else teaches nothing |
     | N4 | A refund goes where the purchase went | Money in and money out are remembered apart; the other direction does not answer (L4-08). ADR-0027's refund default is the caller's draft rule, not a suggestion of this package |
     | N5 | A transfer's other side is the same for each of your accounts | A past transaction between two Assets or Liabilities accounts teaches only lines on the same account of yours; one with an income, expense or equity side teaches the payee on any account |
     | N6 | The most recent, or the most frequent, choice is the one wanted (ADR-0027 rejects "last account wins") | One account every time: the slot is filled, with how many times. More than one: ranked choices offered, nothing filled, and no later tier asked |
     | N7 | Which account is "uncategorised" (v0.3: `Expenses:Unknown` built in) | Only the account the caller passes from Settings; none set, none assumed (INV-15, J-D5). It is never learned from and never suggested |
     | N8 | Which posting to fill when a transaction has several candidates | Exactly one posting is empty or on the uncategorised account; none or several is answered as such, untouched (R2-D24 (a); v0.3 the same) |
     | N9 | An account is usable because history or a rule names it | Declared, open on the line's date and taking its currency, by its `open` and `close`; and not the line's own account |
     | N10 | The classifier (part 2) is an inference by nature | Kept by the owner's Q4 answer, last in the order, always labelled with its confidence, only for lines the first two tiers leave without an answer. Whether an unsure guess may fill a slot is part 2's question (below) |

     **Corrected 2026-12-29 (verifier round 1, F1 and F2):** N3's last sentence, "Everything else teaches nothing", was wrong by half. Such a transaction teaches no account, but it does say that its payee did not plainly go to one account every time, so it stops the fill and the known choices are offered. And N3's conditions hold for the line asked about as for the ones learned from: one commodity, no cost or price, each stated by the caller, or "last time" does not answer. **N10 answered 2026-12-29:** a guess never fills a slot (owner: "only suggest it").

     No inference outside the owner's quoted answers is kept, so part 1 has no owner question.
- Goal: `app.categorizer`, one package both Import (I9) and Transactions (TS35) call: which posting to fill, the tiers in their fixed order, "last time" from the ledger's mirror, tier 1 behind the `CategoryRules` port with its empty adapter.
- **Split** (the row is 5-6 d; a slice is at most about two): part 1 is this slice. Part 2 (BL-1560): the classifier (scikit-learn, its training text with payee-less entries, L4.M2, direction and amount features), trained on a worker single-flight per workspace and ledger version (B-J6), the `state_registry` entry that holds it and the "last time" map (L4-13), and `/health` answering meanwhile. The cut is there because part 1 is pure over one mirror read and needs no dependency, thread or state; part 2 is all three. Both land before U3 (D8).
- Vertical design: `design/specs/verticals/A-import.md` on `lane/import`: B.7 I9a; B.2 Categorization and Tier 1; B-J4, B-J6, J-D3, J-D5, J-D9, Q4; A-transactions "Suggest categories" (Δ17, R2-D24), B.2.2 `transactions.suggest_categories`; L-assistant §A.3.1 Categories, CR3a.
- Implements: ADR-0027 (tiers; amendment of 2026-12-19: rules in order, the first match wins).
- Capabilities: CAP-IMP-AUTOCAT (part).
- Invariants touched: INV-15 (no account invented), INV-12 (layers), INV-10 (nothing held in part 1), INV-06 (amounts stay Decimal; only their sign is read).
- Kind and weight: product code, Light (no money computed, no ledger write).
- Write path: none.
- Dependencies added: none (scikit-learn 1.9.1 comes with part 2).
- Caps (one per input): no input enters the app here. The callers bring theirs: Import's session (64 MiB), Transactions' page, CR1's rules (500 rules of 500 characters). An offer lists at most 5 accounts and states how many there are.
- Boards: none (nothing visible).
- Acceptance tests: `backend/tests/categorizer/`: L4-01 and L4-08 at the package, N1-N9 each with its must-not-pass, the tiers' order, v0.3's one-target rule characterised, the mirror read, linear cost; the layer and purity contracts.
- Expected doc impact: ARCHITECTURE §2.2, §2.4 (the package and its layer), shared-layer's layer line, the capability row, the backlog; "As built" text for A-import below. No user docs (nothing visible).
- Neighbours: (1) ways in: Import I9 and Transactions TS35, later. (2) Shared: the mirror's read connection, one per call, on the caller's worker thread. (3) Silent: a mirror that cannot be read is `MirrorUnavailable`, never "no suggestion".
- Open questions: none for part 1. For part 2, before its code: **below what confidence does the classifier leave the slot open?** The capability row says "confidence floor"; no owner answer gives one.

## Decisions
- The package sits between `workspaces` and `mirror`, not just under the slices: part 2's model is held by the workspace container, which may not import upwards (agent).
- A rule's matching is behind the port: `CategoryRules.matching(payee, narration)` answers the matching rules in order with their numbers, not a rule list, so RE2 and "one run per text" stay in CR1's code, and an empty answer is the empty adapter (agent).
- "Last time" learns from two-posting transactions only. L-assistant's match preview names "the posting Suggest categories would fill" as the one posting outside Assets and Liabilities, whatever the count; for a loan payment (bank, loan, interest) that would teach the interest account for the whole amount, so it is not used for learning (agent).
- A payee once put on two accounts is offered, never filled, however lopsided the counts, and the classifier is not asked: ADR-0027, "a mixed merchant offers ranked one-click choices and stays open" (agent, applying the ADR).
- The learned map keeps the uncategorised account's postings and the lookup leaves them out, so changing the setting never needs a new map (agent).
- Not built from the design's sentence "payee normalized, or the rule's reference field": the reference field. The ledger does not keep which part of a payee was a reference, so there is nothing stated to learn from (agent; a stated limit: banks that put a new number in every payee get no "last time"; BL-1561).
- L4-01, L4-08 and L4-14 stay open: their users are Import's I9 and Transactions' TS35 (the P1 test `backend/tests/integrity/test_import.py` names Import's half); L4-13 and L4.M2 are BL-1560 (agent).

## As built, for A-import.md (B.2 Categorization; that file is `lane/import`'s)
**As built (S1514, I9a part 1):** the package `app.categorizer`, below the slices. `core.suggest.to_fill(accounts, uncategorised)` names the one posting to fill, or `none` or `several`. `ledger.read_ledger(reader)` reads one mirror generation: the declared accounts and what "last time" learns. `core.suggest.suggest(lines, rules, history, classifier, accounts, uncategorised)` answers each line in order: a `Fill` (`ByRule {account, number}` or `ByHistory {account, times, last}`), an `Offered {choices (at most 5), total}`, which never fills, or nothing. The classifier's guess is only ever a choice inside an `Offered` (`ByClassifier {account, confidence}`). The caller states each other posting (`Leg {account, amount, currency, cost_or_price}`) and the empty one's currency; None is "not known". Tier 1 is the port `CategoryRules` (`rules.NoCategoryRules` until CR3a). **"Last time" acts on stated facts only:** the payee as written, letter case and runs of spaces aside (no digits or bank words dropped, no likeness); learned from transactions with exactly two written postings, in one commodity, without cost or price; money in and out apart; a transaction between two of your own accounts teaches only lines on the same account; no payee, no answer. The line asked about must meet the same conditions, as stated; a fact given as not known gets no "last time". One account every time fills. Several are offered, and so is a single one when the payee, in that direction, also has a transaction that teaches nothing (a split, a cost or a price, a posting at no written place); choices are ranked by times, then latest, and the classifier is not asked. An account is suggested only when it is declared, open on the line's date and takes its currency, and is neither the uncategorised account nor among the line's other accounts. **Stated limits:** a split teaches nothing and is not answered by "last time" (a rule still is); a bank that writes a new number in every payee gets no "last time"; the reference field is not used (BL-1561). I9a part 2 (the classifier, its training and holder) is BL-1560.

- The classifier (BL-1560) only offers, never fills (owner: "only suggest it", 2026-12-29; the options and the question are quoted in the row).

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Base run: the tests against `64f3fe24`'s source (`PYTHONPATH` on an export of it, `app.__file__` checked there) fail at import, `No module named 'app.categorizer'`.
- Checks that accept or refuse, each with its must-not-pass test (`backend/tests/categorizer/`; `test_suggest.py` unless named):
  - the one posting to fill → `test_several_postings_to_fill_are_never_chosen_between`, `test_INV_15_no_uncategorised_account_is_assumed`, `test_v03_target_rule_is_kept` (v0.3's own four cases);
  - an account is usable → `test_N9_…`, `test_a_rule_with_an_unusable_account_is_skipped_for_the_next`, `test_a_guess_on_an_unusable_account_is_no_answer`;
  - what teaches → `test_N3_…` in both files, `test_N2_…`, `test_two_transactions_with_one_id_stay_two` (`test_ledger.py`);
  - when it fills → `test_N1_…`, `test_N4_L4_08_…`, `test_N5_…`, `test_N6_…`, `test_N7_J_D5_…`;
  - the mirror's values → `test_a_mirror_that_cannot_be_read_is_said_never_an_empty_answer`, `test_an_amount_the_mirror_never_writes_is_said` (`test_ledger.py`);
  - layers and purity → four plants in `backend/tests/architecture/test_contracts.py`.
- Characterised from v0.3 (tag `legacy-final`): the target rule only, from its own test's cases. v0.3 had no rules and no "last time"; its classifier's behaviour goes with BL-1560.
- Self-mutation: not run (Light; no ledger data, finance result, privacy or security check here).
- On a real mirror (the 54k demo ledger built by the engine, 54,018 entries, 108,241 postings): the read and the learning took 0.51 s of CPU, 53,759 transactions qualified, and asking for all of them took 0.11 s. The demo repeats a few payees, so this shows cost and that the engine's columns read as expected, not accuracy.
- New regexes: none. Amounts are read by `app.domain.money.exact_sum`.

## Verifier
- Round 1, head b5a9f57d: PASS WITH FINDINGS (0 High, 3 Medium, 3 Low). Attacks: seven cases on splits, holdings, unbalanced and mixed payees, and 21 mutants (nine survived).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Medium | a | "Last time" answered a line whose known side is a holding or in another commodity. Fixed: `Leg` states its commodity and whether it has a cost or price, and a fact not known gets no answer (`test_N3_holds_for_the_line_asked_about_as_for_the_ones_learned`, `test_N3_an_empty_side_whose_currency_is_not_known_yet_…`). |
| F2 | Medium | a | A payee seen mostly in splits and once plainly was filled. Fixed: a transaction that teaches nothing makes its payee unclear, so the known choices are offered (`test_N3_a_payee_also_seen_in_a_split_is_offered_never_filled`, `test_N3_any_other_shape_teaches_nothing`). |
| F3 | Medium | a | On a split, the line's own accounts could be suggested. Fixed for every tier in the one check they share (`test_N9_no_tier_suggests_an_account_the_line_already_has`). |
| F4 | Low | c | Nine mutants survived. Fixed in tests: cost and price as written and as booked, each alone; what the rules port is asked; a known side of another kind; a currency not known yet. |
| F5 | Low | d | The owner's "only suggest it" was not in the types, and the capability row still said "confidence floor". Fixed: a guess is a choice inside an `Offered`, outside `Fill` (`test_a_guess_is_an_offer_never_a_fill`), and the row states the answer. |
| F6 | Low | d | The reference field as merchant key was left out without a row. Recorded with its reason in BL-1561. |

The verifier's question for I9 (both halves of a transfer and the holding account last used, A-J10 (b)) is in BL-1561, not built.

## Decisions, fix round 1
- **Which transactions stop the fill (F2):** every one with the payee that teaches no account. The ledger states that the payee was there and does not state one other side, so "one account every time" is not known to be true (agent):
  - splits: yes, whatever their number;
  - a cost or a price, two commodities: yes. A purchase abroad or a buy of shares went somewhere, and N3 does not say where. The price is that a shop always paid in another currency is offered, not filled;
  - a posting at no written place: yes. It may be a plugin's own, or the user's with its place dropped by a plugin; the mirror cannot tell them apart, and an offer is the safe side;
  - a pad: never, because Beancount gives a padding transaction no payee, so it is not read.
- An unclear transaction counts in the direction its Assets and Liabilities postings state, so a split refund does not stop purchases (N4); for both when one has no amount; for none when no such account moved. It counts for lines on every account, unlike a transfer's teaching (N5): fewer fills, never a wrong one (agent).
- An empty side whose currency is not known gets no "last time", even beside a plain known side: one commodity is a condition, and it is not stated (agent). A rule still answers there.
- `Leg`'s two new fields have no default, so a caller that forgets them fails its type check, and None says "not known" (agent).
- Stated limit: shares moved in kind (one commodity, no cost written) meet N3, so past cash moves with the same payee can answer them; an account whose `open` names its currencies refuses it (agent).

## Hand-off, fix round 1
- Base run, `b5a9f57d`'s source and tests with the verifier's repro (`app.__file__` checked there): the four cases of F1, F2 and F3 fail. The new tests fail there at import (`UnclearTransaction`, `Fill`).
- Checks and their must-not-pass tests: the Verifier table.
- Mutants on the changed lines and round 1's: 31 run, 30 killed; the one survivor only swaps the order in which two maps are merged, which changes nothing (equivalent).
- New regexes: none.

## Retro
- Process checks: meta-tests 2 catch / 0 false positive (EP-23, INV-06: a second amount reader in `mirror/past.py`, replaced by `exact_sum`). Cheaper gate: `check_money_dates` before the first commit. Process: one base run was started while the load rule said wait (`;` for `&&`); its result was dropped and the run repeated under the rule.
- Verifier 1 round, findings 0H/3M/3L. Cheaper gate: ask each condition of an inference list twice, once of what is learned and once of what is asked. Process checks: pyright 1 catch / 0 false positive (annotations of the new `Unclear` legs, found after the first commit of the round). Flake: `scripts/tests/test_heavy_gate.py` `TheMonitor.test_a_monitor_killed_outright_is_replaced_and_the_pause_still_ends` errored in the third of three whole meta-test runs (start load 11.3); the first had one error too (10.9), its log not kept: `tearDown` kills a monitor that has already ended (`ProcessLookupError`). No file of `scripts/` is changed in this slice.
