# S3003: How each institution's accounts are kept, `investments.layouts` (I-investments D3)

## Brief
- Policy question (PROCESS.md §3.1): no write and no write outcome. (1) Setups: every ledger with a broker, a fund house or a demat account; nothing to forbid. (2) No fix-round history (S3001, which this builds on, had one round). (3) **What the rule could infer, and the stated fact it acts on instead** (IMP-0148; a layout is by nature read from how accounts are used, so the list is long):

  | # | What could be inferred | What is used |
  |---|---|---|
  | 1 | Which accounts belong to an institution, from account names or a shared parent | The `institution` fact on the account's `open` or the nearest one above it (`app.domain.institution`) |
  | 2 | Broker or fund house, from the institution's name or what it sells | `folio` on the accounts' own `open`. Accounts with securities, some with a folio and some without: neither kind, `unclear` (question Q3) |
  | 3 | That two folio texts are one folio (`99887766/0` and `99887766`) | The texts as written, split at spaces (ADR-0026) |
  | 4 | What is a security | `app.domain.securities` (the row's mark, else the currency rule) |
  | 5 | A deposit or an I Bond, from its name or code | `account-type` cd or bond on the `open`; `asset-class: i-bond` on the commodity. An I Bond whose kind is not written counts as a security |
  | 6 | That a sweep fund is cash, because it is a money-market fund | `cash-position` on that account's `open`, naming the commodity |
  | 7 | That a money account is the broker's cash | §1's rule through `investment_accounts` (institution fact, no bank id, no checking or savings type); an unmarked checking account passes it, BL-3003 (question Q4) |
  | 8 | A merger (one holding replaced) from the shape of a transaction | **No fact in the ledger says it.** A switch between two funds, or a sale and a purchase written as one transaction, has the same shape. Nothing is claimed: where one-or-several depends on it, `unclear`, naming the account (question Q1) |
  | 9 | One account for everything, from one security and cash in one account | The table's row 8, the design's own reading, built as written (question Q2) |
  | 10 | Which plugins run, from the shape of the ledger or its errors | The root file's `plugin` lines as Beancount kept them (`ledger_options`), name and configuration as written |
  | 11 | The layout a user would want when they keep two | None: `mixed`; `unclear` institutions are not counted |
- Goal: `investments.layouts`, read-only: how the ledger keeps one institution's accounts, or every institution of a kind, so that Bring in, Buy and the CAS matcher follow the ledger's own layout and never impose one.
- Vertical design: `design/specs/verticals/I-investments.md` B.2 (`investments.layouts` and its table), §1 ("What counts as an investment", "Ledger plugins Finzytrack adapts to", "An institution's cash account"), §3 (`cash-position`), §5b step 3 (its first reader), B.3 (the loaded plugins), B.10 D3, B.10a.
- Implements: ADR-0026 (`institution`, `folio`, `cash-position`, `demat-account`, `onecommodity`), ADR-0025 (what is a security), ADR-0077 (the rule in `domain/`, the slice shapes it), ADR-0073 (operation and MCP tool, then the screen).
- Capabilities: CAP-INV-BRING-IN and CAP-INV-MCP (this read only), CAP-INV-INSTITUTION.
- Invariants touched: INV-15 (structure and metadata, never a name), INV-02 (Beancount's inventory decides "holds cash"), INV-07 (the day is the caller's), INV-09 (ledger text untrusted), INV-10 (no cache).
- Kind and weight: product code, **Light** as the spec says, checked against PROCESS.md §3.5: no ledger byte, no figure computed or shown (whether an account's cash is zero is read from S3001's units), no security surface. Not raised.
- **The bytes it protects:** none.
- **What D3 waited for (BL-3001), each confirmed in this tree:** AC1c, `app.domain.account_keys`; AC1d, `metadata.vocabulary`; the `ledger_options` read (`Reader.booking_method`); UI1b's marker (S0337) and S0334 (BL-0603), which D3 does not use. LP1, W1 and AC2a are U2's, not D3's.
- **The plugins question, answered: the mirror already carries them; no addition is needed.** The build writes every option of the load into `ledger_options`, and Beancount keeps the ledger's `plugin` lines in its option `plugin`: one row, `[["beancount.plugins.onecommodity", "Assets:Broker:.*"], ["beancount.plugins.nounused", null]]`. No schema, DDL or version change; only a backend read was missing. Beancount runs the root file's `plugin` lines only, and the option holds only those, so the row and the run agree on an included file. Limits: a plugin that failed to import is named there and its failure is a load error; `beancount.plugins.pedantic` runs both plugins under its own name (question Q5).
- What this slice builds: `app/domain/investments/layouts.py` (pure: which accounts count, the table, the combination over a kind); `listing.exchanges`, `listing.plugin_lines`, `Reader.layouts` (one read of one generation); `app/investments/layouts.py` (the operation), an MCP job. Input `{as_of, institution | kind}`: `as_of` is added because the table's row 8 reads "the as-of day" and the day is the caller's. Output adds, to B.2's `{layout, accounts, why}`, the institutions one by one (§5b's help names how each is kept) and `plugins`.
- Acceptance tests (fail on `436a4fde`: the modules do not exist): `backend/tests/domain/test_layouts.py` (every row, order, never-flips per row, the inferences refused), `backend/tests/investments/test_layouts.py` (the operation over a synthetic mirror), `backend/tests/investments/test_layouts_real_engine.py` (plugins, an included file's plugin, a merger and an empty cash account, through the real build).
- Carried findings (B.10a): [RR-T9] and [R10-T5] (rows in order, evidence that does not flip), [R11-T14] (cash by structure). [R11-T15] (the conversion) is **not built as written**: row 8 of the list above, Q1.
- Neighbours: after an internal error, a row not of its column's kind is `MIRROR_UNAVAILABLE`; stale or racing, one generation on one connection, no cache; no UI. Ways in: the window's GET and the MCP tool, one operation.
- Dependencies added: none.
- Expected doc impact: I-investments B.2 and B.10 D3 (as built), ARCHITECTURE's `investments/` line, shared-layer §7.1, capabilities, backlog, generated contracts. No user docs (no screen).
- Open questions: Q1 to Q5, under Decisions.

## Decisions
- **An exchange of two securities is flagged, not read as a merger** (agent; the owner's rule, stated facts only; departs from [R11-T15]'s must-not-pass "row 7 still matches"): the account answers `unclear`, `exchanged`, when it has held several securities only if the two sides of such a transaction are two holdings. An account that has held several however the exchange is read is unaffected. The answer still moves only to `unclear`. **Q1, BL-3005.**
- **The table's other readings are built as written** (it is the owner-accepted design), and what they still infer is **Q2, BL-3007**: row 8, row 6 beside a cash account elsewhere in the tree, and the general sentence "a class moves only to or from `unclear`". Every one-step addition (an account, a security, a folio) to every institution of up to three accounts, two parents and two folios was tried with a throwaway script: 12 pairs of rows move one layout to another. The ten listed cases hold.
- **Folios on only some accounts with securities: `unclear`** (**Q3**, in BL-3007): the design defines a fund house by its folios and is silent here; reading the rows in order would turn a broker into a fund house as a folio is added.
- **A cash account is `investments.holdings`' cash account** (one rule), so BL-3003's answer (**Q4**) also decides row 5.
- **The commodity an account's `cash-position` names is its cash** (agent): the design's "held only currencies" would move `account_and_cash` to `account` when a broker's cash account buys its sweep fund; the ledger states that fund is cash there.
- **Row 8 needs the institution's only account with a security** (agent): two accounts of one security each, apart in the tree, say nothing, and the design's text ("one account") allows both readings; the narrower one answers `unclear`.
- **An account that only carries a `folio`** (nothing posted yet) counts for rows 1 and 2, which read the stated folio alone.
- **`plugins` in this answer** (agent): B.2 gives the plugins no place; D3's row asks for the read, and Bring in and Set institution…, its readers, read the layouts too. Only the two names the design adapts to, as written. `pedantic` is **Q5, BL-3006**.
- **A missing or malformed `plugin` option is `MIRROR_UNAVAILABLE`**, never "no plugin": Beancount always has the option.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks, each with its must-not-pass test (`tests/domain/test_layouts.py` unless named):
  - each row and their order: `test_each_row_of_the_table`, `test_one_folio_in_two_accounts_wins_over_an_account_per_folio`; the listed changes: `test_a_listed_change_never_moves_one_layout_to_another`;
  - which accounts count: `test_deposits_and_i_bonds_are_left_out`, `test_an_institution_is_only_the_stated_fact`, `test_an_account_opened_after_the_day_does_not_count`, `test_cash_only_is_the_opens_list_or_what_it_has_held`, `test_a_sweep_fund_is_cash_only_where_the_account_says_so`;
  - what is not claimed: `test_one_transaction_that_exchanges_two_securities_is_not_read_as_a_merger`, `test_a_switch_in_a_folio_is_not_two_funds`, `test_folios_on_some_accounts_only_say_neither_kind`, and over the mirror `test_an_exchange_in_one_transaction_is_flagged_not_read_as_a_merger` (`tests/investments/test_layouts.py`);
  - the plugin row: `test_the_two_plugins_as_the_ledger_writes_them`, `test_a_plugin_option_not_as_the_build_writes_it_is_not_a_mirror`; the real load, an included file's `plugin` line and a merger: `test_layouts_real_engine.py`;
  - the input (one of institution and kind): `test_an_input_not_of_its_form_is_refused`.
- Run as old code: at `436a4fde` the domain tests fail to import (`ModuleNotFoundError: app.domain.investments.layouts`), run before any code was written; the other two files need the operation and `Reader.layouts`, absent there.
- Self-mutation (`scripts/mutants.py` through `heavy_gate.py`, each run importing `app` from its own copy, checked): 30 tried on the first tests, 24 killed; the 6 survivors (`day`, an `open` allowing a security, row 3 with one folio, row 8 beside another account, an exchange across two accounts, across two transactions) each got a test, the six then run again: 6 killed, 0 survived.
- Population: `why` has 15 codes: 9 rows, 3 rules for one institution, 3 across a kind. Agent-visible operations 40 to 41.
- Time: `listing.exchanges` over 400,000 postings, 300,000 of them in the account asked: 0.3 s.
- Stated limits: a folio written with spaces inside it reads as several folios (ADR-0026's list form); an I Bond with no `asset-class` counts as a security; a cash account opened with no list and never used says nothing ([R11-T14]).
- Shared files changed: `mirror/listing.py` and `mirror/reader.py` (additions), `mcp/jobs.py` (one job), `main.py` (the registry line). No engine, DDL or protocol change.

## The owner's answers (2026-12-30)
Four questions, each answered with its option A ("A for all").
1. BL-3007. Asked: "When your ledger doesn't clearly show an arrangement, what should Finzytrack do? For example, one stock plus some cash in one account could mean 'everything in one account', or just the first of several. A. Say it's unclear and ask you (recommended). B. Suggest the most likely one, as designed. C. Work nothing out: you choose once per institution and Finzytrack saves that in your ledger."
2. BL-3005. Asked: "What about an account where one holding turned into another? A merger and a switch between two funds look the same in a ledger. A. Say it's unclear and ask (recommended): no extra work. B. Have Finzytrack mark mergers it records itself."
3. BL-3003. Asked: "Your checking account has no bank ID or type set, and sits under an institution that also has your brokerage. Is it investment cash? A. Only if you mark it as cash for investments (recommended): everyday money never shows up among your holdings by mistake, but you'd have to mark real brokerage cash accounts once. B. Yes, unless you mark it as a checking or savings account (as designed)."
4. BL-3006. Asked: "Beancount's strict bundle of checks, `pedantic`, includes two that limit how accounts can be arranged. Should Finzytrack notice them when you use the bundle? A. Yes (recommended): it avoids suggesting something your own checks would reject. B. No."
