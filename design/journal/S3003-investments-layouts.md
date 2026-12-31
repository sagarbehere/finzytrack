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
- **The table's other readings are built as written** (it is the owner-accepted design), and what they still infer is **Q2, BL-3007**: row 8, row 6 beside a cash account elsewhere in the tree, and the general sentence "a class moves only to or from `unclear`". Every one-step addition (an account, a security, a folio) to every institution of up to three accounts, two parents and two folios was tried with a throwaway script: 12 pairs of rows move one layout to another (13: V5 below). The ten listed cases hold.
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

### What they change (built 2026-12-30)
- **Weight: more than Light, by PROCESS.md §3.5's table read strictly, for one part.** Answer 3 changes which accounts' balances add up to a section's cash (`investments.holdings`' `cash`): a changed meaning of a money figure, the "computes money: a new finance meaning or input" row, so Full for that part (verifier, finance red team, mutants). The sum itself, the units and every other figure are unchanged; the rest stays Light.
- **Finance meaning, corrected.** An institution's cash per currency: the money positions of its accounts that hold securities and of the money accounts marked by `cash-position`, at the end of the day. Harbor's `Cash` marked: 10,522.95 USD, as before. Not marked: no cash row for Harbor, and `cash_not_marked: [{account: Assets:US:Harbor:Cash, institution: Harbor}]`.
- **1. BL-3007.** Row 8 is gone, and with it the read of balances and the `as_of` input, whose only reason it was: the input is the design's `{institution | kind}` again. A layout is answered only when every account read fits it. Of the 13 pairs of rows between which a one-step change moved one layout to another (12 in the first hand-off: V5), **two remain**, each stated by the ledger:
  - `account` to `account_and_cash`: a cash account the user marked now stands beside the securities (its mark, its parent);
  - `holding` to `mixed`: an account that has held several securities now stands beside two or more that have held one each (their postings).
  The other eleven now pass through `unclear`: two of them by row 8's end; one single beside one of several is `unclear` (was `account`); rows 1, 2 and 3 need every folio account to fit. `test_every_one_step_change_of_a_small_institution` tries them all and names the two. The design's general sentence is replaced by this.
  - Row 6 needs no other money account: `cash_elsewhere` for a marked one elsewhere, `cash_not_marked` for one the ledger says nothing of (a bank's own, by `account-type`, is no question).
  - **What rows 4, 6 and 7 still read**, for the verifier: they describe the accounts as they stand. Two accounts of one different security each, under one parent, are `holding`; a user with two broker accounts of one fund each would be read so too, and only a stored choice (option C, not taken) would tell them apart.
- **2. BL-3005.** `exchanged` stays; [R11-T15]'s sentence is dropped from B.2 and D3.
- **3. BL-3003: which fact says it.** `cash-position`, on the account's own `open`. ADR-0026 defines it as "a commodity the broker's statement lists as cash", on any Assets account; a currency is a commodity, so `cash-position: USD` on a money account says exactly that. Not `account-type: cash` ("grouping your cash and deposits": a wallet is that too), nor the absence of a bank id. **No key is added; its use for a plain currency is new**, so ADR-0026 and ADR-0028 have an amendment with the owner's words, and the key's hint in the shared vocabulary now says it. The alternative, if the owner prefers a word to a code: a new `account-type` value, a shared vocabulary change.
  - The mark decides alone: the old conditions (an institution that holds a security, no bank id, no checking or savings type, no empty account) existed to guess, and are gone.
  - Readers of the rule: `investment_accounts` (`investments.holdings`; `investments.get`, which used it only for an account's institution and now reads that fact itself, so an unmarked account keeps its institution's name), `investments.layouts`. In the design: §1, `inv.events`' cash accounts, Accounts' ⌥B, Import's hand-over and Reconcile holdings' scope (I-investments, A-accounts, A-import, ADR-0028), none built. §1's name proposal ("Where are your accounts held?") keeps its own guard: it proposes a grouping to save and counts nothing.
  - **What the user is told** about an account counted before and not now: `investments.holdings` names it in `cash_not_marked` with its institution, and `investments.layouts` says `cash_not_marked`. No released version and no screen ever showed the old figure. The screen's words and its Mark action are BL-3008.
- **4. BL-3006.** `pedantic` is listed with both checks. Beancount's other bundle, `auto`, runs `auto_accounts` and `implicit_prices` only; over all the plugins the installed Beancount ships, exactly three run either check.

### Hand-off of this part
- Tests first: 65 failed and 2 files failed to import before the code of the owner's answers, 6 failed before fix round 1's; the engine's pin of Beancount's plugins passed at once (it pins a fact of Beancount, not our code).
- Checks and their must-not-pass tests: the mark → `test_money_is_investment_cash_only_where_the_account_is_marked`, `test_money_not_marked_is_left_out_and_named`, `test_cash_is_the_marked_account_and_nothing_else`; the accounts named → `test_the_money_accounts_not_counted_are_named`; each row, with its near misses → `test_each_row_of_the_table`; the moves → `test_every_one_step_change_of_a_small_institution`; `CHECKS` → `test_the_two_plugins_as_the_ledger_writes_them`, `test_the_bundle_runs_the_checks_it_is_read_as` (a real load), `engine/tests/ledger/test_bundled_plugins.py`.
- Superseded above by the owner's answers and fix round 1: the decisions on row 8, on the cash account, and on moves between layouts, and the hand-off's test names for them.

## Verifier
- Round 1, on bb9a29af (before the owner's answers were built; 26e9cf98 read only in part): **PASS WITH FINDINGS**, 0 High, 1 Medium, 6 Low. Fix round 1 is built together with the owner's answers; a fresh reviewer then judges the whole.

| ID | Severity | Disposition |
|---|---|---|
| V1 | Medium | Fixed. An account that bought two securities apart was `exchanged` after one switch between them. Now an exchange counts only when it brings in a security the account never had before, in the load's order (`listing.exchanges`): one it had was a second holding already, whatever the transaction was. "An account that has held several however the exchange is read is unaffected" (Decisions) was untrue for that case and is true now. `test_an_exchange_for_a_holding_already_there_says_nothing_new`: a broker's and a fund house's account, each buying order, each order of the switch's two postings. Bought again only *after* the switch, it stays `exchanged` (a merger, then more of the new holding) |
| V2 | Low | Fixed. An institution is read only when an account holds or allows a security or carries a folio; an I Bond account, or a `cd` account holding a security, beside a marked cash account is `none`; an `open` listing only an I Bond is left out. `test_deposits_and_i_bonds_are_left_out` |
| V3 | Low | Tests added: a fund house's cash account with no folio (row 2), one account in doubt beside one of several, a folio written twice, two sales in one transaction, an account with only a folio (whose `cash` is now null; it said cash-only before); the chain of exchanges was tested in the first hand-off (domain) and stays. None became meaningless; `cash_only` is now `cash` |
| V4 | Low | Fixed: an empty `institution` is refused like a blank one (422) |
| V5 | Low | The missing pair: `account_and_cash` to `account`, the cash account itself taking a security, which our script never tried. The method is now a test, `test_every_one_step_change_of_a_small_institution`, with that step and a folio added to any account: two moves remain on the table as it is now. Not tried: a fact taken away (a mark or a folio deleted), which can undo any stated layout |
| V6 | Low | Fixed, simply: a transaction of n securities out and m in gives n + m - 1 pairs, not n times m, and the groups are walked once; each account reads only its own pairs (3,000 out and 3,000 in: 0.01 s; 400,000 postings: 0.4 s). `test_one_transaction_of_many_securities_is_read_in_a_few_rows` |
| V7 | Low | Fixed: every `why` code is described in the operation's output schema |
| BL-3006 | row | A user's own plugin that runs the two is stated as a limit in the row and the operation's docstring |

- A stated limit beside V1: an account that switched only part of a holding, so held both at once after it, is still `exchanged`; saying otherwise needs the balances after each transaction.

## Self-mutation of the final code
- 45 tried over the rule, the mark, the accounts named, the exchanges and the input, 40 killed; the 5 survivors (cash named at a bank holding only a deposit; a security only allowed counted as held; two accounts of several folios; the mark on an account typed checking; cash codes among an exchange's pairs) each got a test, then run again: 5 killed. The first hand-off's mutants are superseded with the code they changed.

## The owner's answer on the mark (2026-12-30)
Asked: "How should you mark an account as investment cash? The note goes on the line that opens the account in your ledger. A. `cash-position: USD` (recommended): Finzytrack already has this note, meaning 'the broker's statement lists this as cash'. It's what's built, and it adds nothing new to learn. B. A new account type, such as 'brokerage cash': the name is clearer, but every part of Finzytrack would have to learn it." Answer: "A".

## Fresh review, round 2, and the owner's choices (2026-12-30)
- Head bc279633: PASS WITH FINDINGS (0 High, 4 Medium, 6 Low). R2-1: `cash-position: FALSE` (any text) marks an account. R2-2: money in an account that holds a security counts without a mark. R2-3: `holding` or `mixed` though an unused account does not fit. R2-4: the key cannot name both a currency and a sweep fund. R2-5: two holdings sold for a third in one transaction read `exchanged`. R2-6 to R2-10: tests and words.
- Options note: the owner was asked, with an option to remove the rule. Each question was answered with its option A ("A for all").
  1. Asked: "When an account that holds investments also has money in it, does that money count as investment cash without a mark? A. No, only with the mark (recommended): one simple rule. You'd mark each brokerage account once, and unmarked money is listed. B. Yes, unless it's marked as checking or savings. C. Yes, as now."
  2. Asked: "How should an account say that both its dollars and its money market fund are cash? A. Allow a list, such as `cash-position: "USD SPAXX"` (recommended): you can remove one without losing the other. B. Let the fund replace the currency."
  3. Asked: "How should I handle two more cases in the rule that works out how accounts are arranged? One suggests an arrangement that an unused account doesn't fit. The other says 'unclear' when it needn't. A. Fix the wrong suggestion and accept the extra 'unclear' (recommended). B. Fix both. C. Remove the rule: you choose once for each institution, and Finzytrack saves it in your ledger."

## Fix round 2 (2026-12-30)
Built after the options note above, each question's option A. The mark was simplified (one rule for every account, one reading of the key), not hardened.

- **1. Cash only by the mark.** `cash_position` (`app.domain.investments.holdings`) is the one reading of the key: a list of commodity codes by Beancount's own rule for a code, or no mark. Exactly those commodities are the account's cash, beside securities or not.
  - Where S3001's "a security account's money counts" was: `_Rows` (`investments.holdings`' cash rows), `CashRow`'s and `Holdings`' text, the module docstring, I-investments §1 ("A section's cash is every currency balance in its accounts"), B.2's as-built line, `inv.events`' cash accounts (a one-account broker's `open` now needs the mark too), ADR-0028 (what Reconcile holdings compares), BL-3008. All changed.
  - **Finance meaning, replacing the one under "What they change":** an institution's cash is, per commodity, the sum over its listed accounts of what each holds of the commodities its own `cash-position` names, at the end of the day. A one-account broker of 2 VOO, 200.00 USD, 50.00 INR and 70 SPAXX: unmarked, no cash and `cash_not_marked` INR and USD; `USD`, cash 200.00 USD and INR named; `"USD SPAXX"`, cash 200.00 USD and 70 SPAXX, two rows, never added together, and SPAXX no longer among the holdings (it would be shown twice).
  - `cash_not_marked` now says which currencies, and names money rather than accounts: a currency other than zero at the end of the day, so an emptied account is no longer named. (Which accounts it covers was wrong here, R3-1: an institution whose only securities account is closed is still listed when it has a marked cash account. The rule is fix round 3's.)
  - `investments.layouts`: `marked` is this same rule, so a mark for another currency is `not_marked`. Money inside a securities account does not change a layout.
- **2. A list.** ADR-0026's second amendment of the day; the vocabulary's `cash-position` is `many` and its hint says so. I-investments §3 and `open_meta` add or remove one code (`add_cash`, `remove_cash`, for IE2). **The shared vocabulary needs no more than that. The accounts' metadata editor (AC3) is not built**, and nothing in the backend or the window validates a key's value yet; this is the first `commodity` field that holds several, so AC3's form needs a picker for that (BL-3008).
- **3. R2-3** built for rows 2, 4 and 7. It is as strict as rows 5 and 6: an account opened for one new holding makes a per-holding institution `unclear` until its first purchase. **R2-5** is a stated limit (the module, B.2).
- **"None" across a kind** when institutions exist and all are `unclear`: now `unclear`, `all_unclear`. `none` opens a new ledger's default (one account), which would be a suggestion the ledger does not support.

| ID | Severity | Disposition |
|---|---|---|
| R2-1 | Medium | Fixed: `test_a_mark_is_a_list_of_commodity_codes_and_nothing_else`; as a ledger writes them, `test_cash_mark_real_engine.py` |
| R2-2 | Medium | Fixed: `test_only_the_commodities_the_mark_names_are_cash`, `test_money_not_counted_is_named_with_its_commodities` |
| R2-3 | Medium | Fixed: `test_each_row_of_the_table`'s three "an unused account" rows; the enumeration tries unused accounts |
| R2-4 | Medium | Fixed: the list, as above |
| R2-5 | Low | Accepted by the owner; a stated limit |
| R2-6 | Low | Tests for `h-type-blocks`, `x-held-side`, `l-apart-len`, `l-ibond-held`, and a mark that is not inherited (`mark-inherit-any` itself changes nothing: it ends in `and False`). Without meaning now: `n-heldonly` (money is named by its amount), `n-every-open-only` (the listed accounts decide, tested), `l-row2-fund` and `l-empty-apart` (an unused account ends those rows) |
| R2-7 to R2-10 | Low | Fixed: the words; B.2's stale `as_of` input; "none" across a kind, above; `account_keys`' docstring; the enumeration's shapes (an unused account, a folio with nothing held, a folio's cash), the same two moves remain |

- Tests first: 23 failed and one file failed to import before the code.
- Against Beancount: 12 random ledgers of 45 institutions, three days each, both groupings, closed accounts shown or not (the reviewer's harness, its oracle rewritten to this rule from the ADR's text, not the code): cash per institution and commodity, holdings and the money named with its currencies all equal. A throwaway run, not in the repo.
- Self-mutation over the changed rule (the mark's reading, the roles, the money named, the rows, the exchanges): 59 tried, 58 killed; the survivor was equivalent (a deposit is always listed, so the test for its type could never decide) and the test was removed.

## Finance review, round 3, and the owner's choice (2026-12-30)
- Head 115e8f90: PASS WITH FINDINGS (0 High, 2 Medium, 3 Low); every figure matched the reviewer's Beancount sums (15,486 amounts). R3-1 (Medium): money goes missing unsaid at an institution listed only through a marked cash account. R3-2 (Medium): no test adds cash over two accounts. R3-3 to R3-5 (Low).
- Options note: the owner was asked, with an option to remove the list. Asked: "Which money should Finzytrack list as 'not counted' on the investments page? A. All unmarked money at any institution shown there, except accounts you've marked as checking or savings (recommended). B. The same, with no exceptions: the simplest version of the rule, but your everyday checking account would always be listed if its bank is also your broker. C. Remove the list: the least code, but Finzytrack would leave money out and never tell you." Answer: "A and A" (the second A is this question's).

## Fix round 3 (2026-12-30)
Built after the options note above (option A).

| ID | Severity | Disposition |
|---|---|---|
| R3-1 | Medium | Fixed, with one condition in place of the securities one: an account's money is named when the account is listed or its institution is, however that came to be (a security, a marked cash account, a deposit), unless it is typed checking or savings; the exception now covers a listed account holding securities too, which was named before. `test_all_money_not_counted_at_every_institution_listed_is_named` (real engine): Harbor's 5,000 USD, Kaveri's 900 USD and another account's 3 EUR; `test_money_not_counted_is_named_with_its_commodities` |
| R3-2 | Medium | `test_an_institutions_cash_adds_its_marked_accounts`: 100.10 + 0.25 = 100.35 USD, both accounts named, another institution's apart |
| R3-3, R3-4 | Low | Stated limits (B.2, the module), BL-3009; no code |
| R3-5 | Low | The words of the rule corrected in I-investments §1, ADR-0026, ADR-0028, the docstrings and the field, which now says that accounts typed checking or savings are not listed |

- Tests first: 2 failed before the code (the cash of two accounts was already right: its test kills the two mutants instead). Self-mutation on the changed condition, with the reviewer's two survivors: 11 tried, 11 killed.

R3-5, as the review gave it (the orchestrator's correction): the operation's summary says "cash per currency or fund", and B.2's `metadata.vocabulary` names `cash-position` beside `folio` for `many`.

## Last review, round 4, and landing
- Head b1ba38f4: PASS WITH FINDINGS (0 High, 0 Medium, 1 Low). 73 random real-engine ledgers against the reviewer's own Beancount sums, about 53,000 rows, no difference; the merge of S3004 done again.
- R4-1 (Low): two mutants of `may_hold_cash` survived (`>=` for `>` on the opening day; `cd` and `bond` left out like bank types). Both cases are now in `test_money_not_counted_is_named_with_its_commodities`; both mutants, put in by hand, fail it. No product code changed.

## Retro
- 4 review rounds, 3 fix rounds. The first design worked layouts and cash out from the shape of accounts; every round found another shape. The owner's answers replaced each guess by a stated fact (the mark) or by `unclear`, and the figures have not been wrong since. Cheaper gate: ask the owner about each inference in the design pass, before the slice.
