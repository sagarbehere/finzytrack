# S0250: `changes.list` by account subtree

## Brief
- Goal: `changes.list` takes `account_match: exact | subtree` beside `account` (as `transactions.list` does). With `subtree`, a change is listed when one of its record's accounts is the account or below it. Which record names are in the subtree is answered by the mirror's one subtree SQL (`app.mirror.listing`, the predicate `transactions.list` uses), and the record's accounts are then matched exactly against those names; nothing tests a name by hand (EP-23, the concept counter). Consumer: S-U2's Activity filter by account ("Expenses:Food (and sub-accounts)").
- Vertical design: `design/specs/verticals/S-U2-changes-activity.md` (lane `lane/shared-fe`, approved by the owner 2026-12-06): slice row U2-2a, Part B B.2 item 1 (`account_match`), the technical review's T5 ("U2-2a: BL-0414 alone").
- Implements: BL-0414; shared-layer §3.2 "Finding changes", §5 (the filter's words, cursors bound to the filters).
- Capabilities: CAP-AI-PROPOSALS (the list's note), CAP-ACT-PAGE (consumer, S-U2).
- Invariants touched: INV-13 (findable changes), INV-22 (never a silent short list: an unresolvable subtree is refused, not answered empty).
- Kind: product code (shipped), a read; no ledger byte, no money. Weight Light (review budget: verifier, one round).
- Risk class / lane: Medium / light.
- The bytes it protects: none (a read). The outcome it keeps truthful: the list's selection (a subtree list is never silently short).
- Which real setup needs this, and can a policy forbid the rest? Every ledger with nested accounts (the Activity page's account filter offers parents, S0245). Nothing rare to forbid.
- Has this mechanism or its family needed two or more fix rounds before? Yes: `changes.list` had five rounds in S0240 (fail closed, paging, outside rows). So the change is kept to one input, its validation, one mirror call and the exact match; the scan, the status rule, the outside rows and the cursor codec are untouched.
- Acceptance tests (new, failing on a08faf79):
  - `tests/changes/test_list_operation.py`: subtree lists the account and its children, never a name that only shares the prefix (`Expenses:FoodX`); a parent nobody opened; a renamed account's earlier changes (the record's name no longer in the ledger); exact stays exact; `account_match` alone selects everything; a cursor of exact used with subtree, and of another subtree, is `CURSOR_MISMATCH`; outside rows are left out under the filter; the mirror unreadable answers `MIRROR_UNAVAILABLE`, never a short list, while exact never reads the mirror; an unknown match is `VALIDATION_FAILED`; the MCP tool's input schema has `account_match`.
  - `tests/mirror/` (the listing): `in_subtree` answers exactly the names the transaction filter's subtree predicate selects, on names with `%`, `_`, non-ASCII and the root itself.
  - `tests/changes/test_activity.py`: the pure filter takes a set of names (one of the record's accounts is one of them, exactly).
- Expected doc impact: shared-layer §3.2 (filters), `app.changes.operations` / `activity` docstrings, the tool summary, BL-0414's row, `contracts/openapi.json`, `contracts/operations.json` and the frontend's generated API files (generators' write mode). The MCP server's instructions already say parents are for filters "with account_match subtree"; that sentence now holds for `changes_list` too, so no change.
- Neighbours (IMP-0100):
  - After an internal error: the subtree resolve failing (mirror gone, not a mirror, out of memory) answers `MIRROR_UNAVAILABLE` (the reader's own refusal, `unavailable`), never the list unfiltered or empty (test: mirror's meta dropped). A trail that cannot be read is still `TRAIL_UNREADABLE`/`TRAIL_RECORDS_DAMAGED` first: the trail is read before the mirror is asked (existing tests). Exact never asks the mirror (test).
  - Stale or racing: the resolve runs on the generation the call pinned (`ctx.read()`, the same as `transactions.list`); it depends on no account set of the mirror (see Decisions), so a mirror one generation behind the trail lists the same. Cursors: `account_match` is part of the filters' digest, so a cursor from another match or account is `CURSOR_MISMATCH` (test). A renamed or deleted account (ADR-0049): its earlier changes name the old name, which the subtree still finds (test). A closed account stays declared, so nothing changes for it (no own test; the resolve reads no account table).
  - Outside rows: §3.2 lists them only with no filter but `since`/`until`; an account filter of either match leaves them out (test).
  - The MCP tool: `changes_list`'s input schema gains `account_match` from the same model (test); its summary names the subtree filter.
  - Keyboard only: no UI in this slice (S-U2's U2-5 builds the field).
  - What must stay silent: an empty subtree (a typo, a name with no changes) is an empty list, as `transactions.list` answers; no `ACCOUNT_UNKNOWN`.
- Open questions: none (the choice below is implementation structure, rubric "agents decide alone").

## Decisions
- **The subtree test runs over the record's own names, not over the ledger's current names** (agent; journal decision, not an ADR: BL-0414's "resolve through the mirror's subtree SQL, then match exactly" is kept, only the set the SQL is run over differs). Resolving the ledger's current names (`m_accounts` with `m_account_parents`) would miss every change of an account later renamed or deleted (ADR-0049 renames the whole subtree and every reference, so the record's name is gone from the ledger) under a parent that still exists: a silently short list (INV-22). Running the same predicate over the trail's distinct record names finds them, and on names the ledger still has it answers exactly what the ledger's names would (the predicate is the same; the record's names are matched exactly against its answer). It also makes the answer independent of the mirror's generation. The mirror's one subtree predicate is factored into one fragment that `transactions.list`, `transactions.totals` and this call share, so "below an account" has one implementation in the backend.
- `account_match` without `account` selects everything, as in `transactions.list` (one shape for one filter across the two lists); it still enters the cursor's digest.
- `MIRROR_UNAVAILABLE` stays implied (every workspace operation may answer it, `ops.op.WORKSPACE_ERRORS`), so `changes.list`'s declared errors are unchanged.
- Stated limit: a record's account name holding a lone surrogate (only another program writing in the app folder can put one there, ADR-0062; the writer never does) cannot be handed to SQLite, and a subtree list then answers `INTERNAL` (fail closed); exact matching is unaffected.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse, each with its must-not-pass test:
  - `ListChanges.account_match` (`Literal["exact", "subtree"]`) refuses any other value before the trail is read → `test_an_input_outside_the_contract_is_refused_before_the_trail_is_read[a match it does not take, a match in another case]`.
  - `activity._account` (one of the record's accounts is one of the names, exactly; an empty set selects none) → `test_each_filter_selects_the_changes_it_names[a parent is not the account, no names select nothing, never everything]`, `test_a_subtree_lists_the_account_and_below_it_never_a_name_that_only_starts_alike` (no `Expenses:FoodX`).
  - `listing._under` / `in_subtree` (the account or below it) → `test_the_subtree_is_the_root_and_its_children_only`, `test_the_names_are_those_the_transaction_filters_subtree_selects[*]` (7 roots over 13 names, against `transactions.list`'s own filter), `test_a_file_that_is_not_a_mirror_is_unavailable_never_no_names`.
  - `operations._accounts` (exact never asks the mirror; a subtree the mirror cannot answer is refused) → `test_a_subtree_the_mirror_cannot_resolve_is_refused_never_a_short_list`, `test_an_exact_account_never_asks_the_subtree`, `test_exact_stays_exact_and_is_the_default`.
  - `Filters.on_records` (outside rows only with no filter but time) → `test_outside_rows_are_left_out_under_a_subtree_filter`, `test_outside_rows_are_listed_with_no_filter_or_a_time_filter_only` (the empty set added).
  - The cursor's filters digest now holds `account_match` → `test_a_cursor_of_another_account_or_match_is_a_mismatch[*]`.
- Self-mutation (`scripts/mutants.py`, plans `s0250/plan.toml` and `plan2.toml` in the session scratchpad; the copy's `backend/src` first on `PYTHONPATH`; the list, activity, subtree, transactions list and totals tests): 9 tried / 8 killed. Survivor `subtree-case-folded` (the exact half of `_under` folding case): the comparison test checks both filters against each other, so a shared mutation passed; test added (`test_the_subtree_is_the_root_and_its_children_only`: the lower-case look-alike is another account). Rerun with a second case mutant on the child half: 2 tried / 2 killed. Final: 11 tried / 11 killed.
- Population: none claimed.

## Verifier (round 1, head 0ea5bc913e1b22beeef363d0f0abb196aca4f348)
- PASS WITH FINDINGS: one Low (d); no High or Medium. Risk class Medium, not raised. Ten attacks (prefix look-alikes, `%`/`_`, case, NUL and non-BMP names; 200,000 names through `json_each` in 0.11 s; the lone surrogate fails closed as `INTERNAL`; mirror failure between pin and open is `MIRROR_UNAVAILABLE`; paging and the digest; the shared `_under` refactor, 870 passed in `tests/architecture`, `tests/mirror`, `tests/transactions`; a plain-prefix mutant of `_under` killed by 4 tests; tests fail on the base by construction; renames; generated files).
- Ruling on the Decisions entry (record names, not the ledger's): **sound**; strictly better for INV-22, the same answer on names the ledger still has; the surrogate limit is accurate.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| L1 | Low | d | shared-layer §3.2 said a renamed account's changes are found "under its parent"; that holds only when the parent's name is unchanged (a change saved under `Expenses:Groceries` is not under `Expenses:Food` after a move to `Expenses:Food:Groceries`). Reworded in §3.2 and BL-0414's row: found under the parent its name had when the change was saved. Docs only; no further round. |

## Retro
- Verifier rounds 1, findings H0/M0/L1 (d), no fix round (Light). Cheaper gate: none; the wording came from the Decisions entry's own rename case stated one step too broadly. Checks fired: generated 0 catch / 0 false positive, invariants 0/0, capabilities 0/0, deferrals 0/0, push gate 0/0.
