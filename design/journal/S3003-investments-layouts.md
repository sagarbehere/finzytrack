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
