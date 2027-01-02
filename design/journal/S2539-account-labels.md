# S2539: account labels from the engine (BC12c)

## Brief
- Policy question (PROCESS.md §3.1):
  1. *Which setup needs it, can a policy forbid the rest?* Every card that names accounts. v0.3's treemap split names at `:` in the window; a second home of the account grammar is what M10 forbids. The engine states the path below the root and its segments; the backend only picks and composes.
  2. *Family history*: the mirror's columns (S0318, S0322: no second fix round); the `ledger` step (S2522, two; S2533, one; S2532, five, none of them on names).
  3. *What a rule could infer*, and what it acts on instead: the table below.
  4. *Supported setups* (IMP-0157): one GUI window per workspace (EP-34); a local sidecar that answers or stops; one mirror generation, built whole by this build's engine. An AI app through MCP asks the same operation.
  5. *One mechanism* (IMP-0158): one fact (the path and its segments) from the grammar's home through two columns to one composing function. No write path, no store, no guard.

| # | Case | What could be guessed | What happens instead |
|---|---|---|---|
| 1 | Renamed roots (`option "name_expenses" "Ausgaben"`) | the root from a list of names | The root is the first component, as Beancount's `account.root` and `sans_root` have it, whatever it is called: `Ausgaben:Insurance:Health` is `Insurance:Health`. A root option with a `:` in it is Beancount's own error (`Invalid root account name`); the path is still what follows the first component |
| 2 | An account that is only a root (Beancount's parser refuses `open Expenses`; a plugin can make one; each root is a parent row) | `Expenses`, or an empty text | Null in both columns: nothing is below the root. The label is null too, unless the `open` has a `display-name` |
| 3 | A name with an empty part (only a plugin can make `Assets::Bank` or `Assets:`) | a label with a hole | Null in both columns |
| 4 | `display-name` on the account's own `open` | that it stands in front of, or behind, the path; that it is inherited by accounts below it | It is the whole label, and the label's one part: `label_parts` says where the label may break, and a person's own words have no such place. `Expenses:Insurance:Health` with `display-name: "Family cover"` is `Family cover`, `["Family cover"]`. It names that account alone |
| 5 | A `display-name` that is empty, spaces alone, without a value, or no text (`TRUE`, `10 USD`) | a blank label, or `TRUE` | It gives no name: the path is the label. A number or a date is its own text (`2026`), which the mirror does not tell from a text |
| 6 | An account with postings and no `open` (Beancount's error) | its path, by taking the name apart in the backend | Null: the mirror has no row for it, so `account_label` and `label_parts` are empty and `account` has the full name, which the screen shows. `LEDGER_ERRORS` already says the ledger has an error |
| 7 | A parent no `open` names (`Expenses:Food` when only `Expenses:Food:Dining` is opened), a row with `account_level` and of BB0's tree | its path, from a child's | The engine writes the same two columns on `m_account_parents` (Decisions 1) |
| 8 | Two accounts with one label (`Assets:Health` and `Expenses:Health`; two equal `display-name`s) | a mark, a number or a root added to one of them | Nothing is added. `account`, the full name, is in every such row and is unique: a screen keys rows, links and read-outs by it. A function that groups by `account_label` would add two accounts, so the catalog says to group by `account` |
| 9 | Segments in other scripts (`Vermögen:Café`, `Банк:Счёт`, `現金`) | a case or a width | Split at the separator alone; no character is changed |
| 10 | Which rows are `<label> itself` | from the rows a card happens to have | From the accounts the step chooses and the ledger's tree: the row of an account with accounts below it, when of the chosen accounts it takes in that one alone. Never from the postings, the period or the other rows, so a series does not say `Car` in March and `Car itself` in April. With `account_level` a row that one account below counts in too is plain (corrected in fix round 1, F1) |

- Goal: `dashboards.run` gives each row of a `ledger` step by `account` its label and the places it may break, and no code outside `kernel.grammar` takes an account name apart.
- Vertical design: `B-dashboards-core.md` B.4 Dimensions, B.7 Frames, B.15 row BC12c, B.15a M10; `B-dashboards-boards.md` Part 1 "Account names on cards", B.8 item 19 (b), B.8b edits 15, 19, 20; conventions §3 and §6.
- Implements: ADR-0015 (the mirror is a cache: a new DDL is a rebuild), ADR-0024 (Beancount decides; custom roots), ADR-0048 (no released view changes), EP-23.
- Capabilities: CAP-DASH-LEDGER-STEP, CAP-DATA-MIRROR.
- Invariants touched: INV-02 (Beancount's `sans_root` is the oracle), INV-05 (the mirror's surface; old mirrors rebuilt), INV-09 (labels are untrusted text, for the window and an AI app), INV-19 (generated files).
- Kind and weight: product code (shipped); **Full** (mirror surface): verifier, a data-safety look at the mirror, mutants.
- Write path: the ledger's bytes are not written ("none"); the mirror is rebuilt once per workspace.
- Dependencies added: none. Boards: none (backend); the words are those of B-boards boards 2 and 3.
- Acceptance tests: M10's must-not-pass (no split at `:` in `app/`; `Expenses:Insurance:Health` is `Insurance:Health` with `[Insurance, Health]`, also under a renamed root); each row of the table; every account of every corpus ledger against Beancount's `sans_root` and `split`; a mirror of the old DDL is never answered from; an AI app gets every part marked untrusted.
- Expected doc impact: `surface.toml` and `.md`, the mirror README, shared-layer §7.2's list, B-core B.4 as built and B.7, B-boards B.8 item 19, the catalog and contracts, capability rows, roadmap. User docs: none (BC22).
- Neighbours: (1) ways in: the open's build and the rebuild after a save, both through `rows.table_rows`; `run`, `check_only`, HTTP and MCP. (2) shared: a frame's cells (`text_list`, new: the functions, a card's memory and bytes, the AI app's encoder and its budget). (3) silent: `accounts.list`, `accounts.get`, `query.sql` and the released views answer as before; a step without `by: account` shows no label (the run reads the paths and names once with its accounts, whatever its steps: corrected in fix round 1, F5).
- Not here: the `tree` key, subtree totals, `join`, `pivot`'s new arguments (BB0).
- Waiting on an answer (EP-33): none.
- Open questions: none hits the rubric.

## Decisions
1. **The two columns are on `m_account_parents` too** (agent; the design says `m_accounts`). A parent most ledgers never open (`Expenses:Food`) is a row with `account_level` and of BB0's tree; with `m_accounts` alone its label would be null, or put together in the backend from a child's segments, which is the grammar's second home. Same function, same DDL step; a later slice would cost a second rebuild of every mirror.
2. **Both are internal columns** (agent): not in `r_accounts`, as the key digests. SQL authors and AI apps get labels from the `ledger` step; a public column is a promise for good, and making one public later costs one rebuild.
3. **`label_parts` of a `display-name` is that one text, and `itself` stands in the last part** (agent): the parts are the label, cut where it may break. `Food:Groceries itself` is `["Food", "Groceries itself"]`.
4. **A list is not compared and makes no groups** (agent): `sortBy`, `where`, `groupBy` and a pivot refuse `label_parts` with a reason, rather than find nothing.
5. **The account-kind dimension, `accounts.list`'s `segment` and `query.sql` are unchanged** (agent): `segment` finds a name's place among names the build wrote (reviewed in S0329), and no label is asked there yet.

## Hand-off (PROCESS.md §3.4; ADR-0057)
- **Built.** Engine: `kernel.grammar.below_root`; `path_below_root` and `path_segments_json` on `m_accounts` and `m_account_parents`, `EXPORT_VERSION` changed by the DDL it hashes. Backend: `MeasuredAccounts.paths`, `app.domain.account_labels` (`label_of`, `itself`), the columns `account_label` and `label_parts` after `account` in every `ledger` step by account, the frame type `text_list`.
- **Checks, each with its must-not-pass test:**
  - a path only below a root, no part empty → `test_a_root_alone_and_a_name_with_an_empty_part_have_neither`;
  - a mirror of the DDL before is not fresh, so it is rebuilt → `test_a_mirror_of_the_ddl_before_the_account_paths_is_rebuilt` (the published file turned into the older one: same ledger, day and engine build, and the version hash of that DDL, which equals 79f4144b's `EXPORT_VERSION`); if it were read it is no answer → `test_a_mirror_without_the_columns_is_no_answer`;
  - segments the engine never writes → `test_segments_the_engine_never_writes_are_no_answer`;
  - no split at `:` in `app/` → the concept counter's `account-grammar` over the whole tree (`test_the_product_code_has_one_home_per_concept`), and `AccountLabels`, which plants four ways to split in each of the five modules a label goes through;
  - a blank or non-text `display-name` → `test_a_display_name_that_is_no_text_gives_no_name`;
  - `itself` only for a row of own postings → `test_a_row_at_the_level_holds_all_below_it_and_is_plain`;
  - a list compared or grouped → `test_a_list_is_not_compared_and_makes_no_groups`;
  - an AI app's parts marked → `test_an_ai_app_gets_each_part_marked`.
- **Tests first:** on 79f4144b's code (its own `app` and `ledger_engine` by `PYTHONPATH`, files printed) 11 of the 12 selected engine tests and 27 of the 31 selected backend ones fail. The others: the columns are in no view (a guard), and the four refusals of a list, which the base refused for want of the column; they now name the reason.
- **Population:** every `open` and every parent of every corpus ledger that loads, `path_below_root` and its segments against Beancount's `account.sans_root` and `account.split` (at least 250 names with a path and 100 roots without). In the corpus checksums only `accounts`, `account_parents` and `meta` changed.
- **Self-mutation:** 19 loosening mutants (the grammar's three refusals, null for none, the segments; the blank and the non-text name, the parts of a name and of `itself`, who is `itself`, the level, the mirror's shape check, the parents' paths, the two refusals of a list, a list's memory): 19 killed, 0 survived.
- **Stated limits:** an account with postings and no `open` has no label; two accounts may have one label, and a `groupBy` or pivot by it adds them; a number or a date written as `display-name` is its text; a split by slicing at a counted length is not seen by the counter (`listing.segment_of`, reviewed).
- **Rows filed:** BL-2565 (`display-name` is not in the registry of account keys).
- **False positive of a guard:** the privacy scan reads a 64-digit version hash as a secret; the test derives it from the DDL instead.

## Golden changes
- `corpora/ledgers/mirror-checksums.json`, `contracts/mirror-ddl.sql`, the catalog and the API contracts: generated, the new columns and the type `text_list`.
- `test_the_columns_say_what_they_hold`, `test_the_columns_stand_in_one_order_whatever_the_step_writes`, `test_balances_of_the_one_day_of_a_step_add_up`: two more columns after `account` (this brief). `test_an_account_with_no_row_does_not_settle_the_type` names its column instead of its place. `test_v03_sums` gives v0.3's calls the frame without the two, as they were recorded.

## Verifier
- Round 1, head 27a28a70: PASS WITH FINDINGS, 0 High, 1 Medium, 4 Low. The three decisions (the parents' columns, who is `itself` by the ledger and not by the card's rows, a list refused) judged right.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Medium | b | With `account_level` a row of the parent's own postings alone was called `Food` (8.00 of 20.00). The step's chosen accounts decide now: `test_a_rolled_row_of_the_parents_own_postings_alone_is_itself`, `test_a_rolled_row_that_one_account_below_counts_in_is_plain_in_every_month` |
| F2 | Low | a | A `display-name` of U+200B or U+FEFF gave a blank label. The import's one list of characters that show nothing moved to `app.domain.invisible`, which both ask: `test_a_blank_display_name_is_none` |
| F3 | Low | c | The test of the splits claimed every form. It now says which the counter knows; SQL's `instr(…, ':')` is one of them |
| F4 | Low | e | `display-name` was read for each step. It is read once with the run's accounts: `test_a_run_reads_the_names_once_whatever_its_steps` |
| F5 | Low | d | The brief's sentence on a step without `by: account` corrected |

## Decisions, fix round 1
Options note: not needed: the first fix round.
1. **One name for the rows of one account** (agent): by metadata, a balance's row may hold Food's own money alone (`group: x`) beside one of Dining's. Both are `Food`: the metadata cell says which part, and a flow's rows by the same key are made by postings, which never decide a name.
2. **`INVISIBLE` keeps its name in `html_text`** (agent), which imports it: the email's code and its test against Unicode's lists are unchanged.

## Hand-off, fix round 1
- **A product-code fix of a Medium on a Full slice: a fresh verifier round follows** (PROCESS.md §3.5).
- **Changed:** `app.measures.ledger` (`own_alone`, `_names`), `MeasuredAccounts.display_names`, `app.domain.invisible` (moved), `scripts/concept_counters.py` (one more form). The engine, the mirror's DDL and the contracts are as at 27a28a70.
- **For BB0's tree:** ask `own_alone(rows, parent)`, where `rows` gives each account the step chose the row it counts in (`_Rows.shown`). In the tree that is the nearest it may roll up to: a parent's node is a plain `Car` when a chosen account below it counts in it, and the row of its own postings beside it is always `itself(label)`. When no chosen account is below it there is no subtree to show: one row, `Car itself`, `match: exact`. Never by depth, nor by which rows have postings.
- **Self-mutation (changed lines):** 10 (the three parts of who is `itself`, the text-only name, what shows nothing, the counter's two forms): 10 killed, 0 survived.
- **Stated limit:** a plain name does not say that all below the account is in the figure (`not_under` may leave some out, and `where` picks postings and never changes a name).

## Verifier, round 2
- Round 2, head 3b73f376: PASS WITH FINDINGS, 0 High, 0 Medium, 3 Low; F1 to F5 closed. Attacks: a sweep of 5,953 rows against an oracle written from the brief, 0 wrong labels; its mutants, one survivor (V3). All Low, so no confirming round (IMP-0157); rows split by payee, tag or metadata keeping one name accepted.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V1 | Low | d | B.4 did not say that `where` never changes the name. It says so now, with both figures, and `test_a_filter_of_postings_changes_the_figure_and_never_the_name` pins it |
| V2 | Low | c | The counter's docstring names what its `instr` form does not see and what it reports too; no wider pattern |
| V3 | Low | c | A mutant lived for want of a parent between the two: `test_a_rolled_row_that_only_a_middle_account_counts_in_is_plain` kills it |

## Retro
- Build 120 min, fix 60 min, 2 verifier rounds, findings 0H/1M/7L. Cheaper gate: a sweep of every account filter with every `account_level` over amounts that are powers of two, so that each figure says which accounts are in it, would have found F1 before the hand-off. Process checks: privacy_scan 0 catch / 1 false positive (a version hash in a test), pyright 1 catch / 0 false positive
