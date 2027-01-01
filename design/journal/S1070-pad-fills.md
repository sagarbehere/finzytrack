# S1070: The pad fills only where they are asked, from one reader of Beancount's padding (BR-8)

## Brief
- **Policy question** (PROCESS.md §3.1; IMP-0148):
  1. *Which real setup needs each mechanism, can a policy forbid the rest?*
     - **M1 fills on request:** only the balance mutators use "what the plan's pads fill" (`balance.add`'s advice,
       `balance.edit`/`balance.delete`'s changed and gone fills). Every other mutator (txn.add, txn.batch, data.undo,
       account.edit) has no use for them, so they are not computed there at all: nothing to forbid. The setup that
       broke them (broad review A-1, CONFIRMED): a `pad`, then a `balance` that carries a user `lineno:` metadata line,
       a shape Beancount accepts. Today every preview on such a ledger is refused as an internal `fault`.
     - **M2 one reader of Beancount's padding** (kernel): which `pad` and which `balance` each padding transaction
       (flag `P`) belongs to, read from what Beancount states on it. The mirror's `balance_assertions.pad_date` /
       `pad_source_account` and the contract's fills both project from it (today two readers with two place rules,
       A-2).
     - **M3 a named refusal**: where the fills are needed and Beancount's padding does not say which check a fill is
       for (two checks share a place: a user `lineno:`/`filename:` line, or a plugin's checks; or no check is at the
       place), the balance mutator is refused by a named reason, `PAD_FILLS_UNKNOWN`, never `fault`, and no other
       mutator ever meets it. Can a policy forbid the setup? It is the refusal itself: we do not guess, we refuse the
       one write that needs the answer (refuse first, §3.1).
     - **Outcomes:** none new. A propose writes nothing (INV-13); `PAD_FILLS_UNKNOWN`'s outcome is "not saved"
       (refused before any plan is kept, S1052's rule: raised where nothing was written).
  2. *Two or more fix rounds before?* **Yes, the family:** S2000's pad fills (`S2000-add-balance-check.md`, five
     rounds) and S2006's M4 (`S2006-ac4b.md`, three rounds). This slice does not change what a fill is or which fills
     are reported; it changes where they are computed and which entries are linked, and narrows "fault" to a named
     refusal. The simplification (fills only for the mutators that read them) is this slice's design.
  3. *What does a rule infer that the data does not state?* Every place rule, old and new:
     - **Today, contract (`pads.plan_fills`):** a check is linked by Beancount's own place only (`place.Place.of`:
       text `filename`, `int` `lineno`); a user's `lineno: 7` (a `Decimal`) makes the link "unknown" and **raises**
       (A-1); two checks at one place: the last wins, a guess (A-2).
     - **Today, mirror (`rows.pad_pairing`, v0.2.2's rule):** `place.location`, the line cut to an `int` (a user's
       `7.5` reads as 7, the same as a real line 7), any commodity; two paddings for one place: the first wins; two
       pads at one place: the last wins. All guesses.
     - **New rule (stated facts only):** Beancount's `ops/pad.py` (3.2.3, pinned) builds each padding transaction as
       `Transaction(pad.meta.copy(), pad.date, "P", …, [Posting(pad.account, units, …, check.meta),
       Posting(pad.source_account, -units, …, check.meta)])`. So the stated facts are: the transaction's place
       (`filename`, `lineno` as written, `place.key`) is its pad's; its date, first and second accounts are the pad's
       date, account and source; its postings' place is its check's, and the units' commodity is the check's. The
       reader links a padding transaction to **every** pad and every check that matches **all** of those facts:
       - its pads: every `pad` with the transaction's place, date, account and source (all alike in what a fill
         names; none: it is not padding, e.g. a user's own `P` transaction);
       - its checks: every `balance` whose place equals the postings' place, in the units' commodity. One check, or
         several alike in the account and date a fill names: told. None, or several that differ: **unknown**
         (flagged, never guessed).
       - What it no longer infers: Beancount's own line type (a user's `lineno:` is a stated place like any other;
         A-1's ledger is told), "the last/first wins" (unknown instead), a check in another commodity at the same
         place.
     - **Which entries the plan inserted** (`new_pad`, `new_check`): by Beancount's own place (`Place.of`) in the
       plan's inserted lines, as today. An entry whose place a user's metadata line overrides is never the plan's:
       stated by the producers (`balance.add` writes no metadata; `balance.edit`/`delete` refuse a target whose line
       a `lineno:` key overrides, `target_not_editable`). Kept, with a test that pins the producers' fact.
     - **The mirror's projection of an unknown check** (the one remaining choice): `pad_date` keeps v0.2.2's answer
       (every check at that place in that commodity shows the first padding's pad) rather than NULL, which would
       claim "not padded" just as much. No interpretation of a told ledger changes; only the guesses listed above
       narrow (the commodity, the line not cut, the pad's date and accounts). Recorded under Decisions; no owner
       question: the owner's standing rule (stated facts, flag the rest; 2026-12-28) decides the contract, and the
       mirror keeps ADR-0048's v0.2.2 values wherever a fact does not refute them.
- **Goal:** BR-8 (broad review 2026-12-30, A-1 + A-2; owner triage "Yes", 2026-12-31): no preview of a non-balance
  mutator ever computes the fills, so a ledger Beancount accepts can be edited; one pure kernel reader of Beancount's
  padding result (`kernel/padding.py`) that the mirror and the contract both project from; the balance mutators refuse
  an unknown fill by name. *Example:* `2020-01-01 pad Assets:Cash Equity:Opening`, then `2020-01-05 balance
  Assets:Cash 100.00 USD` with the line `  lineno: 7` under it. Today adding an unrelated food expense is refused
  "write refused, check failed"; after this slice it plans, and a new EUR balance check on Assets:Cash plans with the
  2020-01-01 pad named as filling it (the pad is still active for EUR).
- **Vertical design:** none (A-accounts B.4's `balance.*` rows unchanged; this is the engine's contract).
- **Implements:** ADR-0067 (integrity blocks, accounting advises: advice must not block an integrity-neutral write),
  ADR-0008 as amended (the contract's steps; the fills are not one of them), ADR-0031's spirit (no "Beancount accepts
  it, Finzytrack refuses"), ADR-0048 (the mirror's v0.2.2 values), ADR-0039 (one error registry), S1052's outcome rule.
- **Capabilities:** CAP-ACCT-ASSERTIONS (note), CAP-DATA-MIRROR (the pad pairing's rule).
- **Invariants touched:** INV-22 (fail closed: an unknown fill is a refusal, never a dropped fill or a guess), INV-02
  (Beancount's own result is read, never re-derived), INV-19 (mirror README "Pad pairing", ARCHITECTURE, the engine
  CLAUDE.md updated), INV-13 (a propose writes nothing).
- **Kind and weight:** product code (shipped), engine + backend; **Full** (the write contract's prepare, a new refusal
  on the balance mutators): verifier + data-safety red team; mutants on the reader, `plan_fills`' relevance and
  unknown rule, the contract's "asked" switch and the sidecar's mapping.
- **Write path, the bytes it protects:** none new are written. It protects (1) that a preview never refuses an
  integrity-neutral write for a reason that is advice (ADR-0067), and (2) that a balance mutator's advice and refusals
  are never built from a guessed fill: a fill reported for the wrong check or the wrong pad would hide a pad that
  creates or moves money (S2000's securities rule, S2006's gone-fill advice). Every ledger byte stays the contract's.
- **Dependencies added:** none.
- **Boards:** none (no screen).
- **Acceptance tests** (fail on the base 60ff7490, run as old code, IMP-0128):
  - engine `tests/kernel/test_padding.py` (new): the reader on Beancount loads: a told pad and check; a user
    `lineno:` on the check and on the pad; a `filename:` line; two checks at one place differing (unknown) and alike
    (told); a check in another commodity at the same place (not a candidate); a user's own `P` transaction (no
    pad); a pad whose place another pad shares with another date or source.
  - engine `tests/ledger/test_pad_fills.py`: A-1's ledger through `balance.add` names the fill; two checks sharing a
    place refuse `fills_unknown` when the fill is the plan's and are skipped when it is not; `watch` reaches an unknown.
  - engine `tests/ledger/test_fills_asked.py` (new): on A-1's ledger (and on the ambiguous
    one) the test producer, `txn.add` and `account.edit` prepare with `pads == ()`; every producer in
    `preview.PRODUCERS` but the three balance ones asks for no fills (inventory test).
  - engine `tests/mirror/`: `balance_assertions.pad_date` on A-1's ledger, the commodity at a shared place.
  - engine `tests/architecture/test_kernel_homes.py`: the padding flag `"P"` read only in `kernel/padding.py`.
  - backend `tests/platform/test_preview_job.py`: `("errors", "fills_unknown")` is `PAD_FILLS_UNKNOWN` for the
    balance mutators and stays `WRITE_REFUSED_CHECK_FAILED {errors}` for any other; registry and contract pins.
  - backend real engine `tests/accounts/test_pad_fills_real_engine.py` (new): on A-1's ledger `transactions.add`
    plans and saves and its `changes.propose_undo` plans; `reconcile.propose_check` plans; on the untold ledger
    `transactions.add` plans and `reconcile.propose_check` with a pad is refused `PAD_FILLS_UNKNOWN`. (`txn.batch`
    and `account.edit` are covered by the engine's inventory and contract tests: `account.edit` has no operation yet,
    and `txn.batch` asks for no fills by the inventory test.)
- **Expected doc impact:** mirror README "Pad pairing" (the rule), ARCHITECTURE (kernel list; the contract's fills),
  engine CLAUDE.md (kernel `padding`), the error registry and its generated contracts (`openapi.json`,
  `operations.json`, `openapi.ts`, `errors.gen.ts`), the CAP-DATA-MIRROR note (CAP-ACCT-ASSERTIONS is lane/accounts'
  row, shared-layer §7.2: not edited here), a backlog row for the backend's
  SQL pairing joins (`listing._PADDING`, `_PAD_AT`, `_CHECK_AT`): a third copy of the rule, consistent with this one
  where it is told (BL-1190). No ADR (the triage decided the direction; no ADR is amended). No user docs (a refusal of a
  rare shape).
- **Neighbours** (IMP-0100):
  - *Ways in:* every mutator's preview (seven producers; inventory test), the mirror build (open, rebuild), S2006's
    `check_edits` (changed and gone fills, `PAD_AMBIGUOUS` before the engine), S2000's `checks.advise`
    (`EarlierPadFills`, `PAD_NOT_OFFERED {pads_security}`, `EARLIER_PAD_FILLS_SECURITY`). Each keeps its tests green
    (`test_pad_fills.py`, `test_balance_edit.py`, `test_propose_check*.py`, `test_propose_check_edit*.py`).
  - *Shared:* the protocol's `pads` list (empty for every non-balance mutator, as its docstring already says of a
    plan with no pad), the decision record's `pads` count, the backend's SQL pairing (`padding_of`, `targets`,
    `_PADDING`: same facts, place and commodity; consistent where told; the engine refuses where not), the mirror's
    checksums and INV-21 goldens (must not change: no corpus has a shared place).
  - *Must stay silent:* every fill S2000's and S2006's tests list (same values, same flags), the mirror's `pad_date`
    on every corpus (checksums unchanged), the producers' property test.
- **Open questions:** none for the owner (Decisions). The refusal's words go to the daily batch.

## Decisions
- **Fills are asked for by the producer** (agent): `sd.Produced.watch` becomes `frozenset[str] | None`, None (the
  default) meaning "no fills". `balance.add` asks with an empty set (the plan's own fills), `balance.edit`/`delete` with
  the account and those above it. A flag on the registration was the alternative; the producer already carries `watch`
  and is the only place that knows its own needs.
- **The reader lives in the kernel** (agent; BR-8's direction): `ledger_engine/kernel/padding.py`, pure, over the
  port's directive types (as `kernel.values` and `kernel.grammar` already use the port). `mirror.core.rows` and
  `ledger.core.pads` project from it; the padding flag is read nowhere else.
- **The mirror keeps v0.2.2's answer for an unknown check** (agent; Brief item 3, last point).
- **The refusal is step `errors`, reason `fills_unknown`** (agent): no new protocol step (the fills have run in step
  `errors` since S2000), so no protocol version change; the sidecar maps it to `PAD_FILLS_UNKNOWN` for the three
  balance mutators only; from another mutator (none asks) it keeps the existing default, `WRITE_REFUSED_CHECK_FAILED
  {errors}`.
- **No account-subtree filter on a padding's checks** (agent): Beancount fills a check of the pad's account or one
  under it, but that is its rule, not a fact the padding states; the reader matches only stated facts (place and
  commodity), so two checks at one place on unrelated accounts are "not told" rather than told by a rule we
  re-implement (mirror README: read Beancount's result, never re-derive it).
- **The words of `PAD_FILLS_UNKNOWN`** (agent, for the owner's daily batch; reworded in fix round 1, V6, so they are
  true of every case): "Finzytrack cannot tell which balance check a pad fills here. Nothing was changed." Next step:
  "This happens when balance checks or pads carry lineno or filename metadata lines, or when a plugin adds or changes
  them. Remove those lines, then try again." One generic honest text (PROCESS.md §3.5 item 1).
- **Fails on the base 60ff7490** (IMP-0128: a `git archive` tree of the base with the new and changed tests copied
  in; engine `PYTHONPATH=<tree>/engine/src:<tree>/engine`, `ledger_engine.__file__` in the tree; backend
  `PYTHONPATH=<tree>/backend/src:<tree>/backend`, `app.__file__` in the tree, and the real-engine file spawning the
  tree's own engine venv, `uv sync --locked` in `<tree>/engine`, `ledger_engine.__file__` in the tree): engine
  `test_padding.py` fails to collect (no `kernel.padding`); `test_pad_fills.py` 3 failed (each `errors` `fault`
  `ValueError`), `test_fills_asked.py` 9 of 9 failed (the seven prepares and the balance check: `errors` `fault`
  `ValueError`; the inventory: `balance.add` did not ask), `test_rows.py` 2 failed (`7.5` paired as line 7; the EUR
  check paired), `test_kernel_homes.py[padding]` failed (two readers of `"P"`); backend real engine 4 of 4 failed
  (the three plans `WRITE_REFUSED_CHECK_FAILED`, A-1 confirmed end to end; the named refusal absent).
  `test_checks_sharing_a_place_keep_v022s_answer` is a `@regression-guard` (passes on the base by design).

## Hand-off (PROCESS.md §3.4; ADR-0057)
- **Checks that accept, tag or refuse, each with its must-not-pass test:**
  - The contract computes fills only when the producer asks (`watch` not None) →
    `test_fills_asked.py::test_an_edit_prepares_with_no_fills`, `::test_a_transaction_added_prepares_with_no_fills`,
    `::test_an_account_edit_prepares_with_no_fills` (A-1's and the untold ledger),
    `::test_a_producer_that_does_not_ask_prepares_even_when_it_inserts_a_pad` (computing with an empty set would
    refuse it); which producers ask → `::test_only_the_balance_checks_producers_ask_for_fills` (inventory of
    `preview.PRODUCERS`, its oracle the sidecar's three readers).
  - The reader's pad match (place, date, account, source) → `test_padding.py::test_a_p_transaction_claiming_a_pads_place_with_other_accounts_is_no_padding`,
    `::test_two_pads_at_one_place_are_told_apart_by_their_day_and_accounts`, `::test_a_transaction_the_ledger_flags_p_itself_is_no_padding`.
  - The reader's check match (place as written, commodity) and "not told" → `::test_a_users_lineno_on_the_check_is_a_place_like_any_other`,
    `::test_a_check_in_another_commodity_at_the_same_place_is_not_its_check`,
    `::test_two_checks_that_share_a_place_and_differ_are_not_told`, `::test_two_checks_that_share_a_place_and_name_the_same_account_and_day_are_told`,
    `::test_the_reader_reads_only_what_beancount_states`.
  - `plan_fills` refuses an untold fill it needs, skips one it does not →
    `test_pad_fills.py::test_a_fill_of_the_plans_pad_whose_check_is_not_told_is_refused_by_name`,
    `::test_a_padding_the_plan_does_not_touch_is_not_read_even_when_not_told`, `::test_a_check_whose_lineno_a_user_line_sets_is_told`;
    every S2000 and S2006 fill test unchanged (`test_pad_fills.py`, `test_balance_edit.py`).
  - The sidecar's mapping → `test_preview_job.py::test_a_fill_the_engine_cannot_tell_is_pad_fills_unknown_for_the_mutators_that_ask`
    (three mutators; another mutator keeps `WRITE_REFUSED_CHECK_FAILED`), `::test_another_errors_refusal_of_a_balance_mutator_keeps_its_code`.
  - End to end → `test_pad_fills_real_engine.py` (4 cases).
  - The mirror's pairing → `test_rows.py::test_a_check_whose_lineno_a_user_line_sets_is_paired_by_that_place`,
    `::test_a_check_in_another_commodity_at_the_same_place_is_not_paired`, `::test_checks_sharing_a_place_keep_v022s_answer`
    and the four pairing tests before it; the corpora's mirror checksums unchanged (`check_generated.py`).
  - One reader of the padding flag → `test_kernel_homes.py::test_each_value_has_one_home_and_only_reviewed_sites_beside_it[padding]`
    with its plants `::test_a_second_reader_of_the_padding_is_refused` (4).
- **Population:** the producers (`preview.PRODUCERS`, 7: txn.add, data.undo, txn.batch, account.edit, balance.add,
  balance.edit, balance.delete; 3 ask, 4 do not), read from the registry by the inventory test; the readers of the
  padding flag in `src/ledger_engine` (2 before: `rows.pad_pairing`, `pads.plan_fills`; 1 after: `kernel/padding.py`).
- **Self-mutation** (`scripts/mutants.py`, plans `engine.toml` and `backend.toml` in the session scratchpad
  `s1070/mut/`, each command run in the copy with `PYTHONPATH` set to it and `ledger_engine.__file__` / `app.__file__`
  checked to lie in it; through `heavy_gate.py`): engine 11 tried, 11 killed (`reader-pad-by-place-only`,
  `reader-first-check-wins`, `reader-no-pad-still-padding`, `fills-unknown-dropped`, `fills-new-check-ignored`,
  `fills-watch-ignored`, `contract-always-computes`, `contract-never-computes`, `contract-unknown-is-fault`,
  `mirror-pairs-any-commodity`, `balance-add-does-not-ask`); backend 3 tried, 3 killed (`fills-unknown-any-mutator`,
  `fills-without-edit`, `fills-any-errors-reason`). No survivor.
- **New regexes:** none.
- **Stated limits:** a padding transaction whose pad a plugin changed in place after Beancount's `pad` ran (another
  place, date or account) is no padding to the reader, as before (`plan_fills` and the mirror skip it); an entry with
  a user's `filename:` line naming a text that is no ledger file is never "the plan's" (`Place.of` reads it as a
  place in another file; no producer writes such a line); the backend's SQL pairing stays a second copy (BL-1190).

## Verifier
- Round 1, head 4f636ad8: PASS WITH FINDINGS (0 High, 2 Medium, 4 Low; scratch `s1070-verify1/`).
- Data-safety red team round 1, head 4f636ad8: PASS WITH FINDINGS (0 High, 1 Medium, 2 Low; scratch `s1070-rt1/`).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V1 | Medium | c | Single-field mutants of the reader's check rule (account only, date only) and pad rule (date, source, account dropped) survived. Added one case per field to `test_padding.py`; all five mutants killed (fix round 1 mutants). |
| V2 | Medium | c | No test of `watch` reaching an untold fill, nor of the plan's own check at a claimed place (P4, P5 survived). `test_pad_fills.py::test_a_watched_pads_untold_fill_is_refused`, `::test_the_plans_own_check_at_a_place_another_check_claims_is_refused`; P4, P5 killed. |
| V3 | Low | b (implementer's reading: a wrong `new_pad` can drop the plan's fill) | `new_pad` read only the first of the padding's pads. Now any of them, as `new_check`; `::test_the_plans_pad_is_new_whichever_of_its_twins_comes_first`. |
| V4 | Low | e | A plugin's extra posting on a padding made `pad_date` NULL (v0.2.2 paired it). The reader now reads Beancount's first two postings and ignores later ones (place and date alone would lose the source and account facts that tell twin pads apart, V1); a reordered padding stays unpaired, stated in the mirror README. `test_padding.py::test_a_posting_a_plugin_adds_after_beancounts_two_is_not_read`. |
| V5 | Low | d | The intent table's `balance.add`/`edit`/`delete` refusal lists lacked `PAD_FILLS_UNKNOWN`. Added; `.md` regenerated. |
| V6 | Low | d | A misnamed test and words true of one case only. Renamed, the brief's Assets:Cash example added as a test; the message reworded for every case. |
| RT1-1 | Medium | c | Same as V1 (the check's account-only rule, m1). Covered by V1's cases. |
| RT1-2 | Low | c | Same as V1 (the pad's date, source, account, m2-m4). Covered by V1's cases. |
| RT1-3 | Low | b (pre-existing: false advice) | An older pad or check whose `filename:` line names a real ledger file at the plan's line counted as the plan's. The engine has no other link than metadata between a loaded entry and a line, so "the plan's" is now where an entry the plan wrote begins (`pads.entry_heads`), and two pads or checks claiming such a line make the fill unknown (`PAD_FILLS_UNKNOWN`), never guessed; `::test_an_older_entry_whose_filename_line_claims_the_plans_line_is_refused` (pad, check), `::test_an_older_pad_claiming_a_blank_line_inside_the_plan_is_not_the_plans`, `::test_the_plans_entries_begin_on_their_dated_lines`. |

- Round 2, head 3841c999: PASS WITH FINDINGS (0 High, 0 Medium, 4 Low; scratch `s1070-verify2/`).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V2-1 | Low | c | No test that a shared place the plan did not write leaves a told watched fill listed (mutant MF survived). `test_pad_fills.py::test_a_shared_place_the_plan_did_not_write_does_not_refuse_a_told_watched_fill`; MF killed. |
| V2-2 | Low | c | No test of line counting with a U+2028 and a form feed above the plan (mutant MI, `splitlines`, survived). `::test_the_plans_lines_are_counted_as_beancount_counts_them`; MI killed. |
| V2-3 | Low | a | A padding a plugin reshaped (reordered, added or removed postings) of the plan's own pad and check was dropped (no fill, no refusal). Fix round 2: read by place with `Padding.exact` False; the mirror pairs it as v0.2.2 did, and a fill the plan needs from it is refused `PAD_FILLS_UNKNOWN`. |
| V2-4 | Low | d | `contract.test.ts`' comment named one case of `PAD_FILLS_UNKNOWN`. Now all three. |

Options note: owner, 2026-12-31, in session, on V2-3 (the orchestrator's options: 1 "Land S1070 without this fix (stated limit + backlog row)", Cheapest, the remove option; 2 "Keep the fix (refuse by name), run one short review on it, then land", Cleanest and the simplify option, Recommended; 3 "Land the fix without the review"). Owner: "2".

- Round 3, head 0632ce3e: FAIL (1 Medium, 3 Low; scratch `s1070-verify3/`).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V3-1 | Medium | a | Round 2's relevance counted every account of a padding's postings against `watch`, so a pad whose SOURCE is the edited account gave false `EarlierPadFills` advice (and, for a security, an `EARLIER_PAD_FILLS_SECURITY` refusal) on ordinary ledgers. Fix round 3: only the pads' own accounts are watched (S2006's M4, as `listing.padding_of`); `test_pad_fills.py::test_a_pad_whose_source_is_watched_is_not_the_edits_fill`, real engine `test_propose_check_edit_real_engine.py::test_an_edit_gives_no_advice_about_a_pad_whose_source_is_the_edited_account`. |
| V3-2 | Low | a | Same root: a plugin's leg on a watched account refused an unrelated check edit. The same line; `::test_a_plugin_leg_on_a_watched_account_does_not_refuse_an_unrelated_check_edit`. |
| V3-3 | Low | b | A reshaped padding at a place two pads share showed the first pad there in the mirror. Now the pads at its place dated the padding's own day (a stated fact) before all of them; `test_padding.py::test_a_reshaped_padding_at_a_place_two_pads_share_names_the_pad_of_its_own_day`. |
| V3-4 | Low | c | No test told "the pads' accounts" from "the postings' accounts" (mutants Ma, Mb). `::test_a_reshaped_padding_of_a_watched_pad_is_refused_whatever_its_postings_name` kills Mb; Ma is the fix itself. |

Options note: owner, 2026-12-31, in session, for fix round 3 (offered: 1 "Fix it: the one-line fix (count only each Pad's own account against watch), the two pinning tests, and two small extras (the mirror picks the right Pad by the padding's own date; a test for each account rule); then one more short review, then land", Cleanest, Recommended; 2 "Undo round 2's code change; back to round 1's code; the rare plugin-reshaped case as a stated limit", Cheapest, the remove option; 3 "Refuse any balance-check edit on a ledger with an unusually shaped padding anywhere", the simplify option, not recommended). Owner: "1".

- Round 4, head 8a55394a: PASS WITH FINDINGS (0 High, 0 Medium, 3 Low; scratch `s1070-verify4/`).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V4-1 | Low | a | A plugin that re-dated a reshaped padding onto another pad's day at the same place made the day preference name only that pad, so an edit of the padding's own pad's check skipped it (no refusal). Fix round 4: a reshaped padding is watched through every pad at its place (`Padding.placed`), so it only ever refuses more; `test_pad_fills.py::test_a_padding_a_plugin_redated_onto_another_pads_day_is_refused_for_its_own_pad`. |
| V4-2 | Low | c | No test of two same-day pads at one place under a reshaped padding (mutant M6, watch only the first pad, survived). `::test_two_same_day_pads_at_one_place_under_a_reshaped_padding_are_refused_for_either_account`; M6 killed. |
| V4-3 | Low | d | The mirror README did not state the day preference, and `Padding.pad`'s "all alike" was untrue for a reshaped padding. Both stated. |

Options note: owner, 2027-01-01, in session, for fix round 4 (offered: 1 "Fix it: for a padding in an unusual shape, watch every Pad at that place, not just the one matching the date; only ever refuses more; then one short review, then land", Cleanest, Recommended; 2 "Land now and record it as a known limit plus a backlog row", Cheapest, the remove option). Owner: "1".

- Round 5, head c3974583: PASS WITH FINDINGS (0 High, 0 Medium, 3 Low; scratch `s1070-verify5/`). Owner, 2027-01-01, in session (offered: 1 "Apply the same rule (every Pad at a reshaped padding's place) to the plan-inserted side, then one short review, with a stop rule", Cleanest, Recommended; 2 "Land now, recording this case as a known limit plus a backlog row", Cheapest): "2". No product code changed after round 5; the dispositions are tests and docs only (PROCESS.md §3.5 item 2: no new round).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V5-1 | Low | a | A plan-inserted pad whose padding a plugin re-dates onto the day of an older pad whose `lineno:` line claims the plan's pad's line reads as not the plan's, and its fill may be dropped. Stated limit (the owner's "2"): `pads.py`'s docstring and the mirror README "Pad pairing"; BL-1198 holds the fix (the plan-inserted side reads `placed` when not exact) with the reviewer's repro. |
| V5-2 | Low | c | No test that an exact padding is watched through its own pads only (mutant B, `placed` always, survived). `test_pad_fills.py::test_an_exact_padding_at_a_shared_place_is_not_another_accounts_fill`; B killed (`s1070/mut/engine-r5.toml`, 1 tried, 1 killed). |
| V5-3 | Low | d | `pads.py`'s docstring said `lineno:` claims were counted with `filename:` ones; only `filename:` claims (Beancount's own `int` lines) are, and a `lineno:` claim (a `Decimal`) is caught as a check not told or is a pad alike in all a fill names. Reworded. |

## Decisions, fix round 1
Options note: not needed: the first fix round of this slice (PROCESS.md §3.5 item 3; S1070's mechanisms had no round before).
- **V4: Beancount's two postings, plugin's extras ignored** (agent): matching the pad by place and date alone keeps
  more plugin shapes paired but drops two stated facts (the pad's account and source), which V1's and RT1-2's cases
  need to tell two pads at one place apart. A reordered padding is a stated limit (mirror README).
- **RT1-3: "the plan's" decided from the plan's own lines, with claims seen** (agent): a loaded entry carries no place
  but its metadata, so it cannot be tied to a splice's line otherwise. Two narrowings, both stated facts: only lines
  where an entry the plan wrote begins count (a dated line of the plan's text: Beancount places an entry at its first
  line), and a line two loaded pads or checks claim is unknown (refused by name when a fill needs it), not guessed.
  Stated limit kept: an entry with a `filename:` line naming a text that is no ledger file is never the plan's.

## Hand-off, fix round 1
- **Fails on the round's base 4f636ad8** (a `git archive` tree of 4f636ad8 with the changed test files copied in,
  `PYTHONPATH` to it, `ledger_engine.__file__` in it): 8 failed (V4's posting case, V3's twin, RT1-3's two claims, the
  blank-line near miss, `entry_heads`' three cases). V1's, RT1-2's and V2's cases pass there by design: they pin
  behaviour 4f636ad8 already had, and their power is shown by the mutants below.
- **Self-mutation on the changed lines and the reviewers' mutants** (plan `s1070/mut/engine-r1.toml`, run in a copy
  with `PYTHONPATH` set to it, through `heavy_gate.py`): 12 tried, 12 killed (V1/RT1's `M1-check-account-only`,
  `M2-check-date-only`, `M3-pad-no-date`, `M4-pad-no-source`, `M5-pad-no-account`; V2's `P4-watched-unknown-skipped`,
  `P5-new-check-unknown-skipped`; `V3-new-pad-first-only`; `V4-exactly-two-postings`; RT1-3's `RT3-shared-ignored`,
  `RT3-heads-every-line`, `RT3-heads-any-first-char`). No survivor. The backend changed only in words: no mutant.
## Decisions, fix round 2
- **A reshaped padding is read by place, never as Beancount's statement** (agent, V2-3; owner's pick "2" above):
  `kernel.padding` reads every `P` transaction at a pad's place; one with exactly two postings matching a pad's date,
  account and source is Beancount's shape (`exact`), any other is paired by place for the mirror (v0.2.2's answer)
  and refused by name wherever a balance change needs its fill (its pad or check is the plan's, or any of its
  postings' or pads' accounts is watched). Round 1's stated limit (a reordered padding unpaired) is gone.

## Hand-off, fix round 2
- **Fails on the round's base 3841c999** (a `git archive` tree with the changed tests copied in, `PYTHONPATH` to it,
  `ledger_engine.__file__` in it): 7 failed (the four reshaped cases of
  `test_pad_fills.py::test_a_padding_a_plugin_reshaped_is_refused_where_the_plan_needs_it`, and `test_padding.py`'s
  reordered, appended and claiming-`P` cases). V2-1's and V2-2's cases pass there by design (their power: MF, MI).
- **Self-mutation** (plans `s1070/mut/engine-r2.toml`, `engine-r2b.toml`, through `heavy_gate.py`): 6 tried, 6 killed
  (`MF-claims-any-place`, `MI-heads-splitlines`, `V23-shape-ignored`, `V23-reshaped-dropped`,
  `V23-any-two-postings-exact`, and `V23-watch-first-posting-only`, which survived the first run and is killed by the
  watched case added to the reshaped test).

## Decisions, fix round 3
- **Watched means the pad's own account** (agent, V3-1; owner's pick "1" above): round 2 widened `watch` to every
  posting's account, which round 2's decision line states; that was wrong. A pad's fill depends on the pad's own
  account (and those under it), never on its source, so only the pads' accounts meet `watch`, as S2006's M4 and the
  sidecar's `padding_of` read the generation's padding. A reshaped padding of a watched pad is still refused whatever
  its postings name.
- **A reshaped padding's pad is the one of its own day first** (agent, V3-3): Beancount dates the padding its pad's
  day, a stated fact; the pads at the place with that date are its pads, else (a plugin changed the date too) every
  pad there, as before.

## Hand-off, fix round 3
- **Fails on the round's base 0632ce3e:** the two V3-1/V3-2 engine tests and V3-3's reader test (run before the fix
  in this checkout at 0632ce3e's code), and the real-engine test (`EarlierPadFills` advice on Assets:Bank:Savings,
  `account='Assets:Bank:Savings'`, before the fix). V3-4's test passes there by design (round 2 also watched the
  pad's account); its power is mutant Mb.
- **Self-mutation** (plan `s1070/mut/engine-r3.toml`, a copy with `PYTHONPATH` set to it, through `heavy_gate.py`):
  4 tried, 4 killed (`Mb-watch-postings-only`, `round2-pads-and-postings`, `Me-into-account-only`,
  `V33-dated-ignored`). Ma (pads only) is the fix, not a mutant.

## Decisions, fix round 4
- **A reshaped padding is watched through every pad at its place** (agent, V4-1; owner's pick "1" above): the day
  preference (V3-3) chooses the pad the mirror shows; which pads a change may be about is every pad at the place,
  since a plugin may have changed the date too. It can only refuse more, never skip.

## Hand-off, fix round 4
- **Fails on the round's base 8a55394a:** V4-1's test (returned `()`, no refusal; run before the fix at 8a55394a's
  source). V4-2's passes there by design (both pads share one day); its power is mutant M6.
- **Self-mutation** (plan `s1070/mut/engine-r4.toml`, a copy with `PYTHONPATH` set to it, through `heavy_gate.py`):
  2 tried, 2 killed (`M6-first-pad-only`, `V41-day-preferred-only`, the round's base rule).

## Landing
- Merged `next` at c8f75471 (S1071's records, S1072's lane merges, S1073, S1075) in 68612ed8; the generated files
  regenerated with their own commands, the backlog's rows of both sides kept. BL-1198 filed (V5-1's limit); BL-1190
  stays open (the backend's SQL pairing). The pre-commit hook of the merge took 41 s, over the 30 s T0 budget (the
  machine loaded; noted, not acted on).

## Retro
- Build 1 day, fix 4 rounds, 5 verifier rounds plus 1 data-safety red-team round, findings 0H/4M/19L (round 1: 0H/2M/4L
  verifier, 0H/1M/2L red team; round 2: 0H/0M/4L; round 3: 0H/1M/3L; round 4: 0H/0M/3L; round 5: 0H/0M/3L). Owner
  touches: 4 (options notes for fix rounds 2, 3 and 4; the landing with a stated limit after round 5). Cheaper gate:
  single-field mutants on every fact a matcher compares, run at the hand-off, would have found V1/RT1-1/RT1-2 and V4-2
  before review. Process checks: mutants 39 tried / 38 killed at first run, 1 survivor turned into a test (round 2);
  check_fix_rounds 0 catch / 0 false positive; node-id-guard xdist flake 1 sighting (round 2, backend suite at load
  above 12 after the launchd storm; passed on rerun).
- For the owner's daily batch: `PAD_FILLS_UNKNOWN`'s words ("Finzytrack cannot tell which balance check a pad fills
  here. Nothing was changed." / "This happens when balance checks or pads carry lineno or filename metadata lines, or
  when a plugin adds or changes them. Remove those lines, then try again.") are the agent's; change them if they read
  badly.
