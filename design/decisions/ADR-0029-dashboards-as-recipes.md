# ADR-0029: Dashboards are user-authored recipes, run on the backend; budgets as measures

This record decides the recipe invariant, the recipe engine, how the format evolves, and budget semantics.

- **Status:** Accepted. Amended 2026-12-14 (no widget library, format 3, strict checks, budgets state their goal) and again 2026-12-14 (S0335: budgets' three answers and direction, conversion only when asked, written prices, `dashboards.run`).
- **Date:** 2026-10-24
- **Deciders:** owner
- **Area:** recipes, dashboards, budgets

## Context

Dashboards are a non-negotiable product principle: users author them. v0.3 interpreted recipes in the browser, had three divergent validators, nine hand-copied net-worth folds with two price rules, silently dropped unknown arguments, and overstated nested budgets (review:14).

## Decision

(owner, 2026-10-24)
- **Invariant (INV-08):** a dashboard is a **non-executable JSON recipe** of arbitrary user queries, a catalog of generic server-side functions, a catalog of transforms, a catalog of visualization widgets, and shared steps. Each catalog grows as needed; nothing is baked in. The one deliberate limit: option strings are data; ECharts template strings are fine, raw HTML and JavaScript formatters are not.
- **The interpreter runs on the backend** (`recipes/`, `POST /api/w/{ws}/recipes:run`): one strict validator with located issues (warn-first period, unknown args rejected), generators, the step DAG, transforms, typed per-currency money columns. The UI, the AI and any future builder use the same validator and `run`.
- **Evolution:**
  1. **A semantic `ledger` step is the primary vocabulary:** measures (balance, flow, value, cost, unrealized/realized gain, income, budget, budget actual) by dimensions (account with level, account kind, currency, period, payee, tag, metadata keys), with as-of, filters and conversion, built on the kernel.
  2. **SQL stays first-class** (hybrid): arbitrary SQL over the versioned `r_*` surface, SQL over earlier steps' outputs (the in-memory `steps` schema), and SQL helpers (`dsum`, `price_asof`) (ADR-0016). BQL steps are allowed under the statement allowlist.
  3. **A widget library with overrides:** dashboards reference shipped widgets by id and override what changes; full copy-and-edit stays available.
  4. **Shared steps stay** as a reuse and naming feature; a backend memo (keyed on ledger version plus a transitive hash of step inputs and parameters) runs them once per board. The frontend shared-steps query is dropped.
- **Self-describing catalogs** (args schema, input/output frame shape, description) generate the docs, the AI guide and a future GUI builder's pickers. `run` can execute a single widget or a partial recipe and returns column metadata. Stable ids and lossless round-trip of recipe JSON. A GUI builder is not planned, but must stay possible.
- **One viz registry** as the extension contract; responses are gzipped.
- **Budgets:** `custom "budget"` directives; budget numbers are `ledger`-step measures. Income budgets are supported and sign-normalized (over target is good; income totals stay separate from expense totals). Nested parent and child budgets are not double-counted. **Negative carry-forward** is kept and documented (it conserves money without a "to be budgeted" pool). Asset/Liability goals are a different instrument (CAP-BUD-GOALS, open).
- **Seed fixes for edited seed dashboards:** a notice with one-click replace (with backup); a modified copy is never overwritten.
- v0.2.2 table and function names keep working (ADR-0048).

## Alternatives considered and rejected

- **Baked-in, code-defined dashboards.** Rejected: violates the invariant.
- **A pure semantic layer with no SQL.** Rejected: users would wait for new measures.
- **Dashboard-level `extends`.** Rejected: beyond the decided widget-library model.
- **Interpreting recipes in the browser.** Rejected: the AI could not run what it writes, and finance logic split across sides.

## Consequences

- Only 1 of 74 seed widgets loses a purely client-side refresh.
- The partial-run and SQL-over-steps capabilities are release-blocking (ADR-0043).

## Amendment (2026-12-14): self-contained dashboards, format 3, strict checks, budget goals

Owner, 2026-12-14, in session, during Lane B's design (`design/specs/verticals/` B-core, drafted in the private design archive; v0.3 inventory and compatibility map there):
- **No widget library** (owner: "amend ADR-0029 to drop the widget library and keep dashboards self-contained as in v0.3 (option A)"). Decision item 3 is withdrawn: a dashboard holds its widgets inline, as v0.3 has since its "dashboards-only collapse" (June 2026: "Widgets are never stored or referenced standalone"). Shared finance meaning lives in the catalogs and the `ledger` step, so a copied widget copies layout and labels, not logic. Full copy-and-edit stays. CAP-DASH-WIDGET-LIBRARY is cut.
- **Format 3** (owner, on "keep version 2 and v0.3's step names" vs "version 3 with renamed kinds": "I'd actually go with (b) the cleaner version… (a) would leave "cruft" in the recipes, just for compatibility's sake"): one step kind per engine (names settled in the B-core design), the cruft v0.3's format carries removed, each item listed with its reason. A version 2 recipe is read forever and upgraded on load, losslessly, written as version 3 only on its next save (ADR-0019: nothing is written on open).
- **Strict from the start** (owner: "as recommended" for Q4 (b)): format 3 refuses unknown keys and arguments with located issues; the "warn-first period" of the Decision is withdrawn for format 3. A version 2 file's mechanical cases are carried by the upgrader.
- **Seeds** (owner: Q2 (a), Q3 "as recommended"): the shipped dashboards keep their layouts, titles and visualizations; wrong or dropped steps are rewritten. An edited copy that uses a dropped item fails with a message naming its replacement, and the newer-version notice offers the shipped one.
- **Budgets state their goal** (owner: "I think we should support Income budgets properly. I myself won't even set an Income budget, but why impose my views on the users, unless we really need to?"). The Budgets bullet's "Income budgets are supported and sign-normalized (over target is good…)" is replaced: a `custom "budget"` line may state whether it is a limit or a target and how its postings count (as stored or negated), as metadata; neither is ever read from the account's kind (conventions §3); lines already in a ledger are never rewritten, the facts are added only on the user's answer; totals are split by stated goal, never one mixed figure. Nested budgets still count each pot once.

## Amendment (2026-12-14, second): budgets' three answers and direction, conversion only when asked, written prices, `dashboards.run`

Owner, 2026-12-14, in session, on the re-read of the B-core design (`design/specs/verticals/B-dashboards-core.md`, S0335): "I am tending to accept all ten as recommended"; on conversion, after asking "When will we convert currency? My expectation is that normally, we never convert currencies.. we just keep everything in their original currencies": "Yes, A."; on foreign spending in a budget: "a".
- **Budgets, three answers.** A `custom "budget"` entry's `goal` may be `"limit"`, `"target"` or `"none"` ("Don't judge it"): a `none` entry is shown with plain numbers, never judged, totalled apart ("Not judged"), and not asked about again. The first amendment named only limit and target. How postings count stays `counts: "as-stored"` (the default) or `"negated"`.
- **Budgets, the amount's own direction.** An entry is judged by its counted actual times the sign of its amount (a zero amount counts as positive), against the amount's size; so a negative, Fava-style entry (−5,000.00 on postings of −5,200.00) is judged the right way round: a target 200.00 over, a limit 200.00 over.
- **Budgets, later writes keep the facts.** Every Finzytrack write that adds a budget entry for an account (a new amount from a date; a merge's move) copies `goal` and `counts` from the entry in effect for that account on the new entry's date.
- **Conversion only when asked.** By default nothing is converted: each figure stays in its own currency, side by side. A `ledger` step converts only when its recipe names a currency (`convert`); then balances, values and costs at the last rate on or before the as-of day, flows per posting at its date's rate or at the posting's own `@` price, a series per period end, budgets at the last rate on or before the earlier of the period's end and today; a figure with no rate stays in its own currency, marked, never 0. The Decision's "with as-of, filters and conversion" is read this way.
- **Budgets count a written price.** With no conversion asked, a posting counts toward a budget in the entry's currency by its units when they are in that currency, else by its weight when the weight is in that currency (the price written in the ledger: `100 EUR @ 1.10 USD` counts 110.00 USD toward a USD budget; a posting held at cost weighs its cost, as in Beancount). That price is the ledger's own fact, not a looked-up rate, so this is not a conversion. Any other posting is listed as not counted ("not counted: 100.00 EUR"), never dropped and never 0.
- **The run's route.** The Decision's `POST /api/w/{ws}/recipes:run` is the operation `dashboards.run` (ADR-0073; `conventions.md` §4: "recipe" is the file's word, not a second area); `dashboards.validate` keeps its name.
- **Unchanged:** the rest of this record and its first amendment.

## Note (2026-12-17; S1007): Year Summary and Month Summary gain a header Currency and the owner's picked extras

The first amendment's "the shipped dashboards keep their layouts, titles and visualizations" holds, with additions the owner picked. **Extras** (owner, 2026-12-15, on B-boards draft 1: "Pivot as account tree (1.5 d), Income breakdown (0.25 d), Savings rate (0.5–1 d)"): a Savings rate card on Year Summary, an income breakdown table on Month Summary, and Year Summary's expenses pivot with the account tree as its rows. **A header Currency** (2026-12-17, on the B-boards reviews: "Can we have one Currency choice in the dashboard header that cascades to the cards when it is selected/changed, but still retain the card-level currency selector, in case the user wants to temporarily override a specific card only?"): Year Summary and Month Summary gain a dashboard parameter **Currency**. Choosing it sets every single-currency card to it and clears every card override; a card's own Currency picker, kept from v0.3, overrides that card only, says so on the card, and is kept in the tab's URL until the header's Currency changes or the tab closes. v0.3's own cascade (a dashboard currency setting the widget pickers) already allowed this shape. The design: `design/specs/verticals/B-dashboards-boards.md` (Part A1 "Currency in the header, and on a card"; B.8 item 21, the widget parameter's `inherits`).

## Amendment (2026-12-19): the other shipped dashboards improved, budget dashboards one per philosophy

Owner, 2026-12-19, in session, on the design pass of the six other shipped dashboards and Budgets (`design/specs/verticals/B-dashboards-part2.md`, which replaces `B-dashboards-boards.md` Part A2 and is the Budgets design; committed by S1034): asked "Are we simply going to imitate the v0.3 dashboards? Or improve on them?", chose "Design pass, with Budgets (Rec.)", and on how far to depart from v0.3's layouts answered, in a question dialog, "Recommended + more".
- **The first amendment's "the shipped dashboards keep their layouts, titles and visualizations"** now holds for Year Summary and Month Summary (with the note of 2026-12-17) and is replaced for the other shipped dashboards by their design: each keeps its title and purpose; cards are added, removed or redrawn where its design names a fault or a question v0.3 left open. Financial Overview gains net worth over time, the change since last month and since the end of last year, an As of date and a converted value (converted only on that choice, by the second amendment's rules), and draws its breakdowns as ranked bars; Holdings & Performance groups by institution as the Investments page does, states total return, shows each price's date and state, adds value by institution over time and drops the bar chart that repeated its table; Returns & Income is renamed Interest, Dividends & Gains (its id `returns-income` kept); it gains a Year with income by month and income by institution; Cash & Deposits lists only maturities after its as-of day and groups by institution.
- **One header Currency on every dashboard** (owner, 2026-12-20, question dialog, verbatim: "Every time the header currency is set, it should cascade to all cards in the dashboard. When the user picks a currency in a particular card, that should override the header selection."): the note of 2026-12-17's header Currency extends to every shipped dashboard; its values are Each currency, each ledger currency and one converted value into the default currency (ADR-0052); budget dashboards offer no converted value; a card's own choice moves into its ⋯ and shows as a chip; a header change resets the cards.
- **Budget dashboards, one per budgeting philosophy** (owner, verbatim: "Each budget dashboard in v0.3 was supposed to exemplify a different budgeting philosophy. We want to retain that idea while making any worthwhile improvements. So collapsing to one dashboard is not preferred."): Budget: Overview (a fresh budget each month), Envelopes (unspent money carries over), Zero-based (every dollar a job; its total may be a budget on an account, the default, or the period's income) and History (review and adjust) stay four dashboards, each refined toward what its method's follower decides.
- **The Budgets page stays data entry** (owner: "Data entry only"), with one Save for every change and a column for how each entry is judged.
- **Unchanged:** the rest of this record, its amendments and its note.

## References

review:14 §0, §0a, §1, §2, §3; review:15 §2 (content packs); ADR-0016, ADR-0025, ADR-0043, ADR-0048; INV-08, INV-09; CAP-DASH-SQL-OVER-STEPS, CAP-DASH-GUI-BUILDER.
