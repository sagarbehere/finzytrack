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
| 10 | Which rows are `<label> itself` | from the rows a card happens to have | From the ledger's accounts: a row that counts an account's own postings alone, of an account that has accounts below it. Not from the other rows, so a series does not say `Car` in March and `Car itself` in April. With `account_level` the row at that depth holds all below it and is plain |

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
- Neighbours: (1) ways in: the open's build and the rebuild after a save, both through `rows.table_rows`; `run`, `check_only`, HTTP and MCP. (2) shared: a frame's cells (`text_list`, new: the functions, a card's memory and bytes, the AI app's encoder and its budget). (3) silent: `accounts.list`, `accounts.get`, `query.sql` and the released views answer as before; a step without `by: account` reads no labels.
- Not here: the `tree` key, subtree totals, `join`, `pivot`'s new arguments (BB0).
- Waiting on an answer (EP-33): none.
- Open questions: none hits the rubric.

## Decisions
1. **The two columns are on `m_account_parents` too** (agent; the design says `m_accounts`). A parent most ledgers never open (`Expenses:Food`) is a row with `account_level` and of BB0's tree; with `m_accounts` alone its label would be null, or put together in the backend from a child's segments, which is the grammar's second home. Same function, same DDL step; a later slice would cost a second rebuild of every mirror.
2. **Both are internal columns** (agent): not in `r_accounts`, as the key digests. SQL authors and AI apps get labels from the `ledger` step; a public column is a promise for good, and making one public later costs one rebuild.
3. **`label_parts` of a `display-name` is that one text, and `itself` stands in the last part** (agent): the parts are the label, cut where it may break. `Food:Groceries itself` is `["Food", "Groceries itself"]`.
4. **A list is not compared and makes no groups** (agent): `sortBy`, `where`, `groupBy` and a pivot refuse `label_parts` with a reason, rather than find nothing.
