# A: Accounts and Reconciliation, design

- **Status:** **design accepted (owner, 2026-12-11); the mock-up is next.** Copied into `design/` on 2026-12-11 with the joint review's changes to the neighbour designs applied on `next` (Transactions, S-U2, conventions, the shared layer, the intent table, the backlog, ADR-0026 and ADR-0028 amendments, `capabilities.toml`); the Import items are applied on `lane/import` separately. In this copy the follow-on points are named FR1-FR5 and one session field is renamed `failed_check`, so that no retired term of `ARCHITECTURE.md` §0 appears (the session record keeps the old names). History of the draft: the owner's picks applied (2026-12-11). The owner answered all 23 discussion points (Q1-Q23, quoted verbatim in Reviews, "Owner discussion (2026-12-11)"); each answer is applied in the text and marked **[Qn]** where it changes what the first draft said. Five answers departed from the draft's recommendation (Q1 C, Q2 C, Q12, Q22; Q6 matched it). The four follow-on choices (FR1-FR4) are answered too (one departs: FR2 "Both kept"). A cross-check against the private legacy review (its note in the session record, 2026-12-11) found fifteen items at risk (B1-B15) and two more; each is applied and marked **[Lx]** with its review ID. **The two persona reviews ran on 2026-12-11** (the UX and finance review of Part A, D1-D29; the technical review of Part B, T1-T36 and four questions) and the owner picked (Reviews, "Persona reviews (2026-12-11)"): Q2 and FR2 revisited ("Save, no waiting": no waiting state; FR1 and FR2 superseded), Q4 revisited ("Adjustment only"), the code home ("Inside Import": no `statements/` package), D13 ("One at a time"), D14 ("Offer it, unticked"), D29 ("Keep Accounts-only"), and "Apply all" for every other item, which also settles FR5 (the "Also allow / Also open" offer that falls back to advice). Each change is marked **[Dn]** or **[Tn]**. **The joint review ran on 2026-12-11** (UX seams J1-J37, technical seams T1-T29 and four questions, against Transactions, Import, S-U2, the shared layer and conventions); the owner picked "Several ids allowed", "Drop Import's green", "Per currency" grouping and "Apply all" for the rest. Changes to this design are marked **[JA-n]** (the UX seams) and **[JB-n]** (the technical seams); changes that fall on the other designs, conventions and the shared layer are listed in Reviews, "Joint review (2026-12-11): changes for the neighbour designs", for the docs passes on `next` and `lane/import`. No open point remains; the first slice can be briefed once those passes land.
- **Name:** one combined design for the Accounts view and Reconciliation (owner, 2026-12-11: "One combined design"). Reconciliation is lane A's (roadmap §1: A2 `reconcile.status` and `find_gaps`, then `reconcile.propose_fix`); Accounts is listed as a later lane ("Accounts, currencies and the like"), but its code folders are lane A's (`shared-layer.md` §7.1: `accounts/`, `account_*` producers, `features/accounts/`) and reconciliation starts from it (ADR-0028 amendment of 2026-12-10), so the file takes lane A's letter.
- **Capabilities built here:** CAP-ACCT-TREE, CAP-ACCT-PERIOD-BAL, CAP-ACCT-FILTERS, CAP-ACCT-CREATE, CAP-ACCT-EDIT, CAP-ACCT-RENAME, CAP-ACCT-MERGE, CAP-ACCT-DELETE, CAP-ACCT-CLOSE, CAP-ACCT-ASSERTIONS, CAP-ACCT-BREAKDOWN, CAP-ACCT-DRAWER, CAP-ACCT-DRILL, CAP-ACCT-DOC-COUNT, CAP-ACCT-CUSTOM-ROOTS, CAP-DOC-ACCOUNT, CAP-RECON-STATEMENT, CAP-RECON-THROUGH, CAP-RECON-AUTO-ACCEPT (the reconcile flow's half, Q6), the Accounts half of CAP-AI-LEDGER-WRITES ("create/update an account, … reconcile"), the write half of CAP-IMP-OFX-DETECT (`accounts.propose_edit`, which Import's I14 calls), the account half of CAP-UI-PICKERS and CAP-UI-MONEY-FORMAT. **CAP-ACCT-STATEMENT** is met by Transactions' one-account mode (Part A, parity §5; Q15). **Proposed new rows** (not in `capabilities.toml`; the end of this file): CAP-ACCT-WHERE-YOU-STAND, CAP-ACCT-KEYBOARD, CAP-ACCT-NOTES, CAP-RECON-TICKOFF, CAP-RECON-AGREEMENT, CAP-RECON-RESUME, CAP-RECON-WRITE-OFF, CAP-RECON-MCP. **Not here:** CAP-ACCT-CARDS (cut), **CAP-ACCT-NEW-FROM-PICKER (cut by the owner, Q12: "Go to Accounts"; the row edit is proposed under Capabilities)**, CAP-RECON-IMPORT-CHECK's recording half (BL-0486), CAP-RECON-ASSISTANT (the built-in assistant lane), CAP-INV-OPEN-DEPOSIT and CAP-INV-SETUP-META (Investments).
- **ADRs and invariants relied on:** ADR-0028 and both amendments (reconcile mode of the import pipeline; reached from Accounts; the import balance off by default, which leaves the reconcile flow's default to this design), ADR-0027 and its 2026-12-09 amendment (the pipeline, the matcher, tiers, bank ids on `open`; never merge two statement lines), ADR-0026 (the metadata contract: `account_number`, `ofx-bank-id`, `txn-date`, `import-key`; pending derived), ADR-0049 and its two amendments (one move-postings primitive; rename covers the subtree; what a merge leaves), ADR-0067 (integrity blocks, accounting advises), ADR-0073 and its amendments (operations, MCP first, the trail, Undo once; AI priorities 3 and 4), ADR-0033 as kept by J-D7 (its trust-level line superseded by ADR-0076, 2026-12-12: agents finish, you review afterwards), ADR-0024 (kinds from the Ledger Profile), ADR-0052 (the operating currency lives in the ledger), ADR-0047 (product defaults), ADR-0017 (machine-local state), ADR-0072 (parity, one design pass), ADR-0071 (mock-up before build), ADR-0023 (dates, grouping), ADR-0035 (the UI kit); INV-02, INV-13, INV-14, INV-15, INV-16, INV-18, INV-22, INV-33.
- **Conventions:** written against `specs/conventions.md`. Departures, each with the owner's word: ⌥N reads "New account" on this page (**[Q13]** owner: "⌥N (Recommended)"; conventions §5's ⌥N row becomes "New <the page's item>", from the owner's "⌥N = New everywhere"); ⌥B is given its first meaning, Reconcile… (free since Import's D17); on the account tree, which is never editable, a bare letter is type-ahead and `*` expands siblings (the WAI-ARIA tree keys; conventions §5's "a bare printable key on an editable cell types" does not apply to a read-only tree); ⌥L (Add balance check…), ⌥Y (take a finding's fix) and ⌥P (pair or unpair) are given their first meanings (**[D28]**, **[D11]**, **[D3]**); Space keeps conventions' "Select" on Reconcile's table (**[D11]**). **[D23, T31]** Declared departures from conventions §1's one verb: the account writes keep their own button words ("Open account", "Close account", "Write it off…") and their specific past-tense toasts ("Opened…", "Closed…", "Renamed…", "Deleted…", "Reopened…", "Reconciled … through …"), which say more than "Saved"; Reconcile's button reads "Save and mark reconciled through <date>", so it starts with Save; conventions §1 gains a line allowing a specific past-tense toast for a write that is not a draft save. The operation names `reconcile.add_blank` and `reconcile.sessions.take_over` follow Import's (`import.add_blank`, `import.sessions.take_over`), as conventions §4's precedent. "Leave it" and "Keep as pending" are renamed so no word sits beside "Leave out" with the opposite meaning (**[D11]**).
- **Neighbour designs** (for the joint review): `A-transactions.md` (the grid, the draft and the one-account mode; the account field's stated limit, BL-0494), `A-import.md` on `lane/import` (readers, rules, matcher, session store, categorizer, the bank-id write, BL-0500), `S-U2-changes-activity.md` (ChangeView rows for entries that are not transactions, BL-0475; the band and bell; ⌥H), and Investments (not designed: the boundary is stated at the end).
- **v0.3 evidence:** the inventory [`A-accounts-v03-inventory.md`](A-accounts-v03-inventory.md) (271 items in sections 1-12, 13 "worked well", S "broken", O "observed"; cited "V 9.21") and its eighteen screenshots, taken on a copy of the synthetic demo ledger (kept in the private archive); the owner's own screenshots and words (private archive, session of 2026-12-11).
- **Mock-up:** not built yet; the boards to make are listed under "The mock-up" (faithful and re-imagined, roadmap §3.3).

---

## Part A: what the user can do, and how

### The view in one sentence
A tree of your accounts with their balances on a date, each bank and card account saying how far it agrees with the bank, and the place where you open, change, close and reconcile them. The register of one account (its lines, running balance and balance checks between rows) is not rebuilt here: it is Transactions' one-account mode, and Enter on a row goes there.

### What the owner asked for (the brief for reconciliation)
Owner, 2026-12-11 (verbatim): "Reconciling in v0.3 was very painful. I would open up the bank's statement in one window (PDF or Excel) and in Finzytrack, the account statement.. and then manually try to see which transactions were missing in Finztytrack, if the account balances did not match. I do not want it to be painful at all in v0.4 My ideal user experience would be: If the account balances do not match, I'll find the last date where the balances did match, then throw a bank statement from that date (or, starting a few days earlier from that date) to Finzytrack and basically say, "Here's the bank statement. Figure out what needs to be modified in the ledger.. and Finzytrack can correct transactions, tell me which transactions are missing either in the ledger or in the bank statement, etc.)." and finzytrack will then offer a very pleasant, efficient, and pain-free UX/UI to do the reconciliation. Am open to suggestions on how this can be done."

This design answers it with one screen, **Reconcile**, opened from an account:
1. **Finzytrack finds where the ledger and the bank last agreed**, so you do not have to: the newest balance check that still passes, and, when the statement prints a running balance, the last day whose end-of-day balance agrees ("Your ledger agrees with the statement up to the end of 2026-11-07. From 2026-11-08 they differ."). A statement that starts a few days earlier is fine: the overlap simply matches.
2. **You hand over the statement** the way you have it: a CSV, XLS or OFX file read by your Import rules; a PDF or screenshot read by your agent (Claude Desktop); or, from a PDF or paper, just the closing balance (and the opening one if printed), marking each line that is on the statement in the same review table (**[D15]**).
3. **Finzytrack compares line by line** with Import's matcher and lists, grouped: what needs you first (an amount that differs, a line missing from the ledger, a line in the ledger the bank does not show, a pending line, a line dated on the wrong side of the statement's end), then everything that matched, collapsed. Beside it, always, the arithmetic: statement, ledger, difference, what each finding explains, and what is still unexplained.
4. **Each finding has its fix one key away**: correct the amount to the statement's, add the missing line (categorised as in Import), delete a duplicate, move a line to the date it cleared, settle a pending one. The arithmetic updates as you go until it says "agrees".
5. **One Save writes every fix and the balance check** that records "reconciled through 30 November", as one change with one Undo in Activity.
6. **It survives a break**: the reconciliation in progress is kept on this computer until you save or discard it, as an import is.

### Jobs
Each with its capability row. "You" is the person at the window; "an agent" is an outside AI client over MCP.

| # | Job | How often | Capability |
|---|---|---|---|
| J1 | **See where you stand**: what you have, what you owe, and whether any of it disagrees with the bank | daily to weekly | CAP-ACCT-WHERE-YOU-STAND (proposed), CAP-ACCT-TREE |
| J2 | **Read the account tree and its balances** at the end of any day, and income and expenses over a period | weekly | CAP-ACCT-TREE, CAP-ACCT-PERIOD-BAL, CAP-ACCT-BREAKDOWN, CAP-ACCT-CUSTOM-ROOTS |
| J3 | **Spot what needs attention**: a failing balance check, a reconciliation left half done, a closed account still holding money, and every account sorted by how long since it was reconciled (the Reconciled column, **[D22]**) | weekly | CAP-RECON-THROUGH |
| J4 | **Reconcile an account against a statement** (file, agent-read, or paper) and fix the differences in one save | monthly per account | CAP-RECON-STATEMENT, CAP-RECON-AGREEMENT, CAP-RECON-TICKOFF, CAP-RECON-WRITE-OFF (proposed) |
| J5 | **Leave a reconciliation and come back to it** | monthly | CAP-RECON-RESUME (proposed) |
| J6 | **Open a new account**, with its bank ids and, optionally, its starting balance | a few times a year | CAP-ACCT-CREATE |
| J7 | **Edit an account's details**: currencies, booking method, open date, bank ids (so Import finds it), description, any metadata | rarely | CAP-ACCT-EDIT, CAP-IMP-OFX-DETECT (write) |
| J8 | **Rename or move an account** in the tree, with its sub-accounts | rarely | CAP-ACCT-RENAME |
| J9 | **Close and reopen** an account | yearly | CAP-ACCT-CLOSE |
| J10 | **Merge or delete** an account, safely | rarely | CAP-ACCT-MERGE, CAP-ACCT-DELETE |
| J11 | **Keep balance checks by hand**: add, edit or delete one (with an optional `pad`), and see their history | monthly, briefly | CAP-ACCT-ASSERTIONS |
| J12 | **Keep an account's documents and notes** (a statement PDF, "card replaced on 2026-12-20") | rarely | CAP-DOC-ACCOUNT, CAP-ACCT-NOTES (proposed) |
| J13 | **Go from an account to its lines, its changes, or an import** | daily | CAP-ACCT-DRILL |
| J14 | **Do all of it from the keyboard** | always | CAP-ACCT-KEYBOARD (proposed), INV-33 |
| J15 | **Let an agent do any of the above**: "open an account for my new HDFC card", "here is my November statement, find out why Checking is wrong and fix it" | whenever preferred | CAP-AI-LEDGER-WRITES, CAP-RECON-MCP (proposed) |

### What did not work well in v0.3
The inventory's S-list, each fixed or answered. None of these is a question unless it names one.

| Fix | v0.3 (inventory) | v0.4 | Decided by |
|---|---|---|---|
| S.1 | Equity summed as a period flow (Equity:OpeningBalances reads 0 for YTD, O.3), while the tooltip and the drill-through call it cumulative | Equity is a balance at the end date, like Assets and Liabilities; only Income and Expenses are period totals; the drill-through follows the same rule | CAP-ACCT-PERIOD-BAL v04_note ("Equity not treated as a flow") |
| S.2 | Delete defaults to deleting every transaction; the count is postings in the page's period, so it can say "none" and then refuse, or under-state | An all-time preview (lines, date span, sub-accounts, checks, notes, documents); one question with no default, "Move them to…" or "Delete them"; Close always offered | ADR-0049, CAP-ACCT-DELETE |
| S.3 | Delete leaves `balance`, `pad`, `note`, `document` and budget entries pointing at an account that no longer exists (O.11: 8 errors) | Delete removes or re-points every entry of the account, as the intent rows `account.delete-reassign` and `account.delete-with-transactions` list | ADR-0049 |
| S.4 | Clearing the currency list in Edit does nothing (`[]` read as "unchanged", O.13) | "Any currency" is a choice of its own; an empty list sent means "remove the constraint", and the review shows the `open` line before and after | CAP-ACCT-EDIT |
| S.5 | Clearing a close date in Edit fails (422); Edit cannot reopen | The close date is edited only on a closed account; "Reopen" is its own action (removes the `close`), from the row menu and the details panel | CAP-ACCT-CLOSE |
| S.6 | The balance-check amount is prefilled from the page's end date and rolled-up balance, as a float | The prefill is the ledger's balance at the end of the check's own day, in that currency, exact; changing the date or currency recomputes it; the field is MoneyInput (no float) | CAP-ACCT-ASSERTIONS v04_note |
| S.7 | "+N more" sorts smallest first | The breakdown lists the ledger's operating currencies first (in the ledger's order), then the rest by code; a sort on either column still works. "Largest first" across currencies has no meaning (1,799,461.67 USD and 40,92,502.00 INR are not comparable without prices), so it is not the default | CAP-ACCT-BREAKDOWN ("sort fixed"); this design |
| S.8 | A failing balance check is announced as a "parsing error" in a banner with no account and no link | A failing check shows on its account's row in red ("Check at the end of 2026-11-30 fails: off by 60.00 EUR, the ledger has less"), in the strip's attention line, in the details panel, and in Transactions' one-account mode; the shell's load-errors notice (CAP-NOTIFY-SERVER) names the account and links to it | conventions §2; this design |
| S.9 | A failing check's message is matched by line number alone across files | The verdict and the difference come from the mirror's `balance_assertions` row (`passed`, `diff_number`) of that very directive, not from text matching | `surface.toml` `balance_assertions` |
| S.10 | Default dates are UTC (before 05:30 IST the default is yesterday) | Every default date is the computer's civil date (INV-07) | INV-07 |
| S.11 | OFX auto-create opens the account today, after the lines being imported | Import never creates accounts (J-D3) and pickers hold existing accounts only (**[Q12]**); **[L4-10, L9.M-4; FR3; JA-2]** New account opened from the "no account matches" link of Import or Transactions takes the typed name and **prefills the open date from the line that raised the link, or from the file's earliest line** (with the file's OFX account id and currency in Import's anchor case), saying so ("Your file's lines start on 2026-01-02"); opened otherwise it defaults to today. An account that exists but opens after the line gets "Change its open date…" instead. That Import's commit lists (as advice, ADR-0067) a line dated before its account's open is Import's, for the joint review | J-D3, INV-15, Q12, FR3 |
| S.12 | "View transactions" and the statement dialog match by substring (`Assets:Bank` also finds `Assets:BankTwo`) | Enter opens Transactions with `account` and `account_match: subtree` (`backend/src/app/transactions/operations.py:88-89`), never `account_contains` | CAP-ACCT-DRILL |
| S.13 | The type comes from the English root name with a silent "Assets" fallback | The kind is the mirror's `account_kind` (ADR-0024), so `option "name_assets" "Vermoegen"` works; an account whose root is none of the five is listed under "Other" with its error, never guessed | ADR-0024, CAP-ACCT-CUSTOM-ROOTS |
| S.14 | Liabilities and Income show Beancount's negative sign with no explanation; the drawer colours a normal card balance red | Amounts keep Beancount's signs and no colour (J-D8); words carry the meaning where a sign would have to be read: the strip says "What you owe 1,212.65", a card row's help and the details say "you owe 1,212.65", Income's section header says "Earned" | conventions §2, §3 |
| S.15 | "Reconciled" means three different things (flag `*` in bulk edit, a dead ✓, CAS fund matching) | "Reconciled" means only "a passing balance check covers this date". Transactions already words flags "* Cleared", "! Pending" | ADR-0028, conventions §1 |
| S.16 | Close and a changed open date never warn; the errors surface later in the banner | The review lists what follows as advice before saving: money left in the account, lines dated after the close or before the new open date, open sub-accounts (ADR-0067: "Save anyway") | ADR-0067 |
| O.4, O.5 | The period's From/To stay blank on a direct link; the drawer's note says "For 2015-01-01 to …" after All Time | The period control is the shared PeriodControl (S0227), whose URL and dates are its own and tested | A-transactions B.1.6 |
| Owner's screenshot 1 | "The page is very long; no summary of where the user stands"; closed CDs shown inline at 0.00; "-0.00 USD" | The strip (J1); closed accounts hidden by default; zero is shown as 0.00 without a sign (`domain/format.ts` never prints −0) | this design |
| Owner's screenshot 1 | The "Liquid" subtree drawn twice | Not reproduced on the demo ledger (the inventory found no cause). In v0.4 the tree comes from `accounts.list`, whose parents the server lists once by name (S0243), so the frontend never builds a parent twice; the owner's ledger is checked on a copy in the first UI slice (UI1) | S0243, EP-23 |

### The parity list
The appendix [`A-accounts-v03-inventory.md`](A-accounts-v03-inventory.md) lists 271 items. Each is **kept** as v0.3 has it, **changed** (how, and by what), or **cut** (why). A slice brief cites the numbers it builds.

| Items | v0.4 |
|---|---|
| **1. Page, filters, layout** | |
| 1.1 route and nav item | changed: `/w/:ws/accounts`, sidebar "Accounts" ⌘4 (visual-language §5) |
| 1.2 header and subtitle | changed: "Accounts", helper "Your accounts, their balances, and how far each agrees with the bank." |
| 1.3 filter card | changed: the shared FilterBar (A-transactions B.1.6) |
| 1.4, 1.5 period presets, YTD default | kept, as the shared PeriodControl (All, Year to date, Month to date, Last 90 days; More: Last month, Last quarter, Last year, Last 30 days; a range); **the period's end is the "as of" date** (Finance meaning 1); default Year to date |
| 1.6 All Time fills dates | changed: "All" keeps no dates in the URL; the header line says "at the end of <today>" |
| 1.7 a range never hides accounts | kept |
| 1.8 search | changed: one text field (⌘F), live after 150 ms, matching the full name and metadata values (an account number finds its account) |
| 1.9 Type listbox | kept as the "Kind" chip ("+ Filter"), from the server's kinds (ADR-0024) |
| 1.10 Status listbox | changed: "Show closed accounts" (off by default) plus the Status chip (Open, Closed) |
| 1.11 filters in the URL, replaced not pushed | kept (CAP-ACCT-FILTERS; R2-D31's Back rule) |
| 1.12 `?expanded=1` | kept |
| 1.13 global search lists accounts | kept (CAP-UI-GLOBAL-SEARCH, BL-0332): a pick opens this page with the account focused and its branch expanded |
| 1.14 Refresh, Expand All, Collapse All | changed: Expand all, Collapse all kept (also `*` and ⇧← on the tree); Refresh dropped (the shell's ⌘R and the version tracker read again) |
| 1.15 spinner on first load only | changed: the shared loading look (nothing for 300 ms, skeleton rows, "Still working…") |
| 1.16 "No accounts found" | changed: "No accounts match these filters. Clear a filter." with Clear filters; an empty ledger: "No accounts yet." with New account |
| 1.17 errors as a toast, page empty | changed: the shared error card with Try again; a failed re-read keeps the rows ("Could not update the accounts. Showing what was read at 14:32.") |
| 1.18 expansion kept for the session | changed: kept per workspace on this computer, across restarts |
| 1.19 search expands matches | kept |
| 1.20 card list below 768 px | cut (CAP-ACCT-CARDS, ADR-0036): the table scrolls |
| 1.21 reload after each write | changed: the version tracker reads again after any saved change, from any page or agent |
| 1.22 document counts | changed: a field of `accounts.balances`' rows (CAP-ACCT-DOC-COUNT), no raw SQL |
| **2. The tree table** | |
| 2.1 columns, no sorting or resizing | changed: Account, Balance, Reconciled (Assets and Liabilities), then in the column menu Kind, Allowed currencies, Opened, Last line, Documents; widths and order per the shared column menu; sorting by Account, Balance (within one currency) or Reconciled, siblings sorted within their parent |
| 2.2 indent and chevrons | kept (16 px per level in the compact density, 24 px comfortable) |
| 2.3 last segment shown | kept; the full name in the tooltip, the focused row's accessible name and the details panel |
| 2.4 click the name opens the drawer | changed: Enter opens Transactions (the row's main act); ⌥O or the ⋯ menu's Details opens the docked panel; a click selects the row |
| 2.5 parents with no `open` muted, no actions | changed: muted, with the actions that make sense for a group: Show in Transactions (the subtree), New account under it, Rename (moves the whole group, ADR-0049 amendment), Expand |
| 2.6 paperclip with count | kept |
| 2.7 type badge per row | changed: the badge is on each root row; Kind is a column in the menu, off by default (the root is the kind, ADR-0024) |
| 2.8 Open/Closed badge | changed: a closed account shows "Closed 2024-03-01" in muted text when shown; open shows nothing |
| 2.9 currencies posted in range | changed: the Balance column already lists them; the declared constraint ("Any" or the list) is the menu's "Allowed currencies" column and the details panel |
| 2.10 two currencies, "1,234.56 USD, 7.00 EUR" | changed: up to two figures, operating currencies first (S.7), each at its commodity's display precision from the ledger's `dcontext`, served by `accounts.balances` (**[L3-08]**: a sum of `1234.5 USD` lines shows 1,234.50 USD; no `0.00 BTC`; S0222's `format.ts` formats it), "+3" opens the breakdown |
| 2.11 balance links to Transactions | changed: Enter on the row (and a click on the balance) |
| 2.12 "+N more" breakdown | kept (§6) |
| 2.13 the drill-through's dates | changed: Assets, Liabilities, Equity: `date_to` = as of; Income, Expenses: the period; subtree match (S.1, S.12) |
| 2.14 ⓘ on Balance | changed: the header line under the filter bar says both meanings in words: "Balances at the end of 2026-12-11 · Income and expenses from 2026-01-01 to 2026-12-11" |
| 2.15 five action icons per row | changed: the row's ⋯ menu (Shift+F10, right-click, the focused row's ⋯ button): Show in Transactions, Reconcile…, Details, Edit…, Rename or move…, Close… or Reopen…, Merge into…, Delete…, Add balance check…, Import a statement…, Show in Activity; each with its key where it has one |
| 2.16 hover tint, no selection | changed: no hover tint (Δ16 of Transactions); one focused row; no multi-select (v0.3 had none) |
| 2.17 tree built from the flat list | changed: built from `accounts.list` with its parents (S0243); the frontend never makes a parent |
| 2.18 type from the English root | changed (S.13) |
| 2.19 sort order of roots and children | kept: Assets, Liabilities, Equity, Income, Expenses (ADR-0024's order), children by name |
| 2.20 roll-up in units, no conversion | kept, computed on the server exactly (Finance meaning 3) |
| 2.21 all collapsed by default | changed: the first visit opens the roots one level; later visits keep what you left |
| 2.22 filtering keeps ancestors | kept |
| 2.23 Status filter on parents | changed: a parent shows when any child matches |
| 2.24 Type filter = root | kept (from the server's kind) |
| 2.25 `filename`, `lineno` stripped | kept |
| 2.26 nothing marks a failing check, a stale or closed-with-balance account | changed: the Reconciled column and the attention line (J3) |
| 2.27 no totals, no net worth line | changed: root rows carry their totals; the strip says what you have, owe and net per currency (no conversion, Q9) |
| 2.28 plain table, no virtualisation | changed: the DataTable's tree rows, virtualised |
| **3. What each number means** | |
| 3.1 date-filtered balances | kept, as `accounts.balances {as_of, period_from}` |
| 3.2 A/L cumulative to the end date | kept |
| 3.3 Equity as a flow | changed (S.1) |
| 3.4 no end date means today; future-dated excluded | kept; **[L3 Q8]** "include scheduled" is a custom period ending after today: future-dated lines up to that end count, and the header line says so ("Balances at the end of 2027-03-31, including 4 scheduled lines") |
| 3.5 All Time uses realize() | changed: one computation for every period, exact `Decimal` |
| 3.6 units, never value | kept (Investments values holdings) |
| 3.7 Beancount's signs, no colour | kept for figures; words added (S.14) |
| 3.8 `pad` amounts count | kept (Beancount counts them); a padded account shows "includes 160,455.01 from padding" in its details |
| 3.9 float sums | changed: exact `Decimal` sums (INV-02) |
| 3.10 always 2 decimals | changed: each commodity at its own precision (CAP-UI-MONEY-FORMAT) |
| 3.11 roll-up in exact decimal | kept (on the server) |
| 3.12 "transaction count" counts postings | changed: the details say "312 lines in 298 transactions" (both counted, each named) |
| 3.13 drawer balance coloured | changed: no colour (S.14); the as-of line under it |
| 3.14 statement's running balance of the exact account | changed: Transactions' one-account mode, with sub-accounts, as Beancount's check counts (A-transactions R2-T9) |
| 3.15 assertion prefill from the page | changed (S.6) |
| 3.16 AI context balances | changed: agents read `accounts.balances` at any date |
| **4. Detail drawer** | |
| 4.1 right drawer over a backdrop | changed: a panel docked beside the tree, no backdrop, following the focused row after 150 ms (as Transactions' details panel, R2-D6, R2-T28) |
| 4.2 header: path, type, status | kept |
| 4.3 opened, closed, currencies ("Any") | kept, plus booking method (shown, editable: 10.12) |
| 4.4 balance with the period note | kept, without colour, with the pending part (Finance meaning 4) |
| 4.5, 4.6 budget and "Manage" | kept, read from lane B's budget read when it exists; until then "Budgets" links to the Budgets page |
| 4.7 banking details | kept, plus `ofx-bank-id` (ADR-0026) |
| 4.8 custom fields title-cased | changed: keys shown as written (`branch-name`), values typed (ADR-0026) |
| 4.9 notes (`description`) | kept, as "Description"; Beancount `note` entries get their own list (CAP-ACCT-NOTES) |
| 4.10-4.12 documents, upload, detach | kept, through the copy-file step of Transactions (TS27-TS28): attach by path (dialog or drop), saved as a change with Undo; detach is a change with Undo (no confirm, since Undo is there; CAP-DOC-ACCOUNT's "detach gets a confirm" is Q16) |
| 4.13 empty-metadata line | kept: "No other details. Edit… to add some." |
| 4.14 footer "Edit Account" | kept as "Edit…" |
| 4.15 read-only apart from documents; no assertions, no activity | changed: the panel lists balance checks (§9), notes, the reconciliation status per currency, counts, and links |
| 4.16 investment keys among custom fields | changed: recognised keys grouped under "Investment details", from the backend's vocabulary (CAP-ACCT-DRAWER v04_note) |
| 4.17 silent load errors | changed: "Could not read this account's details." with Try again |
| 4.18 upload errors | changed: "Not saved." with the reason, as every save |
| 4.19 Esc closes the preview first | kept |
| 4.20 no previous/next | changed: the panel follows ↑ ↓ on the tree |
| **5. Account statement dialog** | changed as a whole: **replaced by Transactions' one-account mode** (Enter on the row), which has everything the dialog had and more (Q15) |
| 5.1 title, path | the Transactions page with the chip "Account: Checking (and sub-accounts)" |
| 5.2 its own period from All Time | Transactions' period, set from this page's |
| 5.3 search payee or narration | Transactions' search (wider) |
| 5.4 currency toggles | Transactions' currency chip; the balance column shows every commodity (R2-D2) |
| 5.5 "Showing N of M", Refresh | "Showing 100 of 4,213" |
| 5.6 columns, date sort | kept there (date sort either way) |
| 5.7 amount coloured | neutral amounts (R2-D42) |
| 5.8 running balance unaffected by filters | kept ("Balance (all postings)", R2-D2) |
| 5.9 50,000-row cap | cut: no cap (A-transactions Δ7) |
| 5.10 order within a day by id | changed: Beancount's order |
| 5.11 no `balance` or `note` rows | changed: balance checks appear between the rows (R2-D28) |
| 5.12 states | Transactions' states |
| 5.13 read-only, no link | changed: the rows are the editable grid |
| 5.14 no roll-up on a parent | changed: with sub-accounts |
| 5.15 Close button | Back (⌘[) returns to the account row |
| 5.16 silent failure | Transactions' error states |
| 5.17 not for parents | changed: works on a parent (subtree) |
| **6. Balance breakdown** | |
| 6.1-6.5 | kept as a popover from "+3" (search, two sortable columns, empty state), no colour |
| 6.6 wrong sort | fixed (S.7) |
| **7. Create and edit** | |
| 7.1 one form for create and edit | kept |
| 7.2, 7.3 the name field and its front-end rules | changed: a **Parent** picker plus a **Name** field, and the full name shown live ("Liabilities:Card:HDFC"); the full name can also be typed; validity from Beancount's grammar on the server (accepts `401k`, `Café`; CAP-ACCT-CREATE v04_note) |
| 7.4 five English roots only | changed (S.13) |
| 7.5 "Account already exists" | kept as the form's own message |
| 7.6 open date, UTC default | changed: civil date (S.10) |
| 7.7 close date when closed | kept |
| 7.8 currencies with free text | changed: the commodity combobox lists the ledger's commodities; a new code is accepted only through "Declare a new currency…", which checks the grammar (CAP-UI-PICKERS); "Any currency" is a choice (S.4) |
| 7.9 description | kept |
| 7.10 banking details | kept, plus "OFX account id" (`ofx-bank-id`) |
| 7.11-7.15 investment details by scope | kept (the backend serves the applicable keys, kebab-case per ADR-0026: `account-type`, `interest-rate`, `maturity-date`, `interest-account`, `income-type`, `dividend-of`); owned with Investments, which may extend them (Neighbour designs, Investments) |
| 7.16, 7.17 custom fields; a key with no value dropped silently | changed: a row with a key and no value says "Give it a value or remove the row." (never dropped silently) |
| 7.18 Cancel and Create/Save | changed: Cancel and "Open account" / "Save" (one verb, conventions §1) |
| 7.19 one `open`; booking not settable | changed: booking method settable (CAP-INV-BOOKING-METHODS' account half; changing it on an account with sales opens Investments' re-booking preview, `inv.booking-method`) |
| 7.20 toast | changed: "Opened Liabilities:Card:HDFC. Undo" |
| 7.21 edit prefill of currencies | changed: an unconstrained account shows "Any currency" (CAP-ACCT-EDIT v04_note) |
| 7.22 metadata as a diff | kept (13.5) |
| 7.23 rename warning | changed: renaming is its own action, "Rename or move…", with a preview of every account renamed and every line changed (ADR-0049) |
| 7.24 rename rewrites every reference | kept (13.4; ADR-0049 amendment) |
| 7.25 rename onto an existing name refused, no merge | changed: "That account exists. Merge into it instead?" with Merge into… |
| 7.26 toasts | changed: "Renamed Assets:Liquid to Assets:Cash (3 accounts, 1,204 lines). Undo" |
| 7.27 open date change written with errors | changed: listed first as advice (S.16) |
| 7.28 close date edit | kept |
| 7.29 full re-print through the atomic path | changed: the write contract (ADR-0008, ADR-0009): only the targeted entries change, byte for byte elsewhere |
| 7.30 no undo | changed: every account change is one change in Activity with Undo once |
| 7.31 errors as toasts, dialog open | changed: "Not saved." with the reason in the dialog; the dialog stays |
| 7.32 the same dialog from Investments | kept (Investments may open this form) |
| 7.33 create resets fields | kept |
| 7.34 "Saving…" barely shows | changed: the shared `useProposal` states |
| 7.35 no parent picker, no templates | changed: a parent picker (no templates: INV-15) |
| 7.36 routed by Fava's `insert-entry` | kept (ADR-0009) |
| **8. Close, reopen, delete** | |
| 8.1 close dialog | kept, plus the advice in S.16 |
| 8.2 close validation | changed: "Close date must be on or after the open date" is a field rule; an already-closed account is never offered Close |
| 8.3 `close` with `reason` | kept |
| 8.4 no warnings | changed (S.16) |
| 8.5 reopen at once, no confirm | changed: Reopen saves at once with "Reopened Assets:Old. Undo" (Undo is the safety; no confirm, INV-16's "undo where possible") |
| 8.6 reopen of an open account | kept as a refusal (`target: A is not closed`) |
| 8.7-8.10 delete dialog with the default-ticked checkbox and the period count | changed (S.2) |
| 8.11-8.14 what delete removes; sub-accounts stay | changed: S.3; delete is blocked while sub-accounts exist (ADR-0049) |
| 8.15 toast | changed: "Deleted Expenses:Old. 34 lines moved to Expenses:Misc. Undo" |
| 8.16 delete offered for every account | kept, always with "Close instead" |
| 8.17 closed accounts hidden from dropdowns | kept (AccountCombobox `openOn`) |
| **9. Balance checks and pads** | |
| 9.1 its own dialog | changed: the list lives in the details panel ("Balance checks"); "Add balance check…" opens a small dialog |
| 9.2 columns, oldest first | changed: newest first; each row: the day ("at the end of 2026-11-30", written dated 2026-12-01), amount and currency, "agrees" or "off by 60.00 EUR, the ledger has less", "with pad from Equity:Opening-Balances" when padded |
| 9.3 Pass / Fail with the error | changed: in words (above); the error's text in its details |
| 9.4 fail from diff or a line match | changed (S.9) |
| 9.5 empty, loading | kept in words: "No balance checks yet. Reconcile this account to add one." |
| 9.6, 9.7 add form and prefill | changed (S.6): the prefill is the ledger's balance at the end of the chosen day; the form shows the difference live ("Your ledger has 6,962.00 at the end of that day: off by 60.00 EUR, the ledger has less") before saving (9.20) |
| 9.8 currency choices and warning | kept: constrained accounts offer their currencies; otherwise the commodities the account holds, then any |
| 9.9, 9.10 pad option with a source account | kept ("Fill any difference with `pad` from…", the source picked, never defaulted, INV-15); written as v0.3 (`pad` dated the day before) |
| 9.11 failing check written anyway | kept (ADR-0067: the review lists it, "Save anyway") |
| 9.12, 9.13 edit, with the pad paired | kept |
| 9.14 delete with the pad | changed: delete is a change with Undo; "Also delete its pad" ticked when there is one |
| 9.15 Beancount's pad pairing | kept (13.6) |
| 9.16 toasts | changed: "Saved balance check for the end of 2026-11-30. Undo" |
| 9.17 Close hidden while a form is open | moot (the form is its own dialog) |
| 9.18 tree reload after | the version tracker |
| 9.19 one currency per check | changed: one dialog can enter several currencies of the account on one date, each written as its own `balance` line |
| 9.20 no difference before saving | changed: shown live (9.6) |
| 9.21 the prefill's wrong day | changed (S.6) |
| 9.22 no statement workflow | changed: Reconcile (J4) |
| 9.23 no help finding the missing line | changed: Reconcile's comparison, and its paper path in the same table (**[D15]**) |
| 9.24 only pad as a fix | changed: fixes per finding; an adjustment line or `pad` for a residual (Q4) |
| 9.25 nothing stored beyond the check | kept by decision (ADR-0028: the check is the record); "reconciled through" is derived |
| 9.26, 9.27 dead ✓, "Reconciled (*)" | changed (S.15): Transactions feeds the reconciled mark from the checks (A-transactions S.1) |
| 9.28 no history view | changed: the panel's list and the Reconciled column |
| 9.29 the "parsing errors" banner | changed (S.8) |
| 9.30 the tree shows nothing about checks | changed: the Reconciled column |
| 9.31 imports never write checks | kept for now (BL-0486, deferred by the owner); Q14 offers the link from Import |
| 9.32 demo pad + balance pairs | kept (the demo ledger is unchanged) |
| 9.33, 9.34 CAS import's checks and fund reconciliation | moved to Investments (ADR-0032) |
| **10. Account writing elsewhere** | |
| 10.1 setup wizard starter ledger and "Go to Accounts" | kept as a link to `?expanded=1` (the wizard is the Workspaces lane's) |
| 10.2 OFX `confirm()` creates the account | cut (CAP-IMP-OFX-CREATE-ACCT; J-D3); you open the account on Accounts first (**[Q12]** owner: "Go to Accounts") |
| 10.3 typed new names refused later | changed: pickers hold existing accounts only; a name that matches nothing says so with a link to Accounts that opens New account filled in (**[Q12]**; FR3, owner: "Link to Accounts (Recommended)") |
| 10.4 existence check ignores dates | changed: AccountCombobox's `openOn` (A-transactions B.1.9) |
| 10.5 transaction editing open accounts only | kept |
| 10.6-10.8 Open Deposit, Setup & Metadata | Investments (CAP-INV-OPEN-DEPOSIT, CAP-INV-SETUP-META) |
| 10.9 CAS refuses a missing holding account | Investments |
| 10.10 Budgets link back by `?account=` | kept: `/w/:ws/accounts?focus=<account>` |
| 10.11 close/reopen/delete only here | kept |
| 10.12 booking method, notes, commodity links not editable | changed: booking method and notes here (commodities: Q17) |
| **11. Metadata and settings** | |
| 11.1 keys the form writes | kept, kebab-case for the unreleased vocabulary (ADR-0026) |
| 11.2 `reason` on close | kept |
| 11.3 recognised keys from a vocabulary | kept (served by the backend) |
| 11.4 key grammar | kept, checked on the server |
| 11.5 booking read, never shown | changed: shown and editable |
| 11.6 Settings' default currency and unknown account | changed: the currency is the ledger's (ADR-0052); the uncategorised account is Settings' slot (J-D5), shown here as a strip link when it has lines |
| 11.7 operating currencies | kept (the ledger's, ADR-0052) |
| 11.8 hard-coded roots | changed (S.13) |
| 11.9 duplicate `open`: earliest wins | kept (the mirror's rule, `accounts.list`), and the error shows on the account |
| 11.10 no per-account reconcile settings | kept: none (no fixed "stale after N days": the date is shown and the column sorts by it) |
| **12. Keyboard and AI** | |
| 12.1-12.5 no page keys; Tab through icons; dialogs | changed: the treegrid and the keyboard maps below (INV-33) |
| 12.6, 12.7 AI reads accounts and balances | changed: agents call `accounts.list`, `accounts.get`, `accounts.balances`, `reconcile.status` |
| 12.8 AI "unknown account" check | moved to the assistant lane |
| 12.9 AI rule writing accepts new names | changed: existing accounts only (J-D3) |
| 12.10 AI never writes accounts or checks | changed: agents propose every action here (The AI path) |
| **13. What worked well** | 13.1-13.10 kept as principles: one table for both meanings (13.1), URL filters (13.2), one-key drill-through (13.3), rename that rewrites everything (13.4), metadata as a diff (13.5), Beancount's pad pairing (13.6), running balance per currency (13.7, in Transactions), one place for an account's details (13.8), a "will be written" preview (13.9: every save here has ChangeView's diff), typed investment fields kept visible until cleared (13.10) |

### Improvement candidates
Each beyond parity. "Cost" in agent days over the parity build. The larger ones were discussion points, now decided (Reviews, "Owner discussion (2026-12-11)").

| ID | Change | Value | Cost | Q |
|---|---|---|---|---|
| IC1 | **Where you stand**: a strip above the tree, per currency, "What you have · What you owe · Net", then one attention line | J1 in five seconds; words instead of signs | +1-1.5 d | Q9 |
| IC2 | **The Reconciled column** on Assets and Liabilities rows, problems first, sortable by the reconciled-through date | J3: the honest signal of how much to trust a balance | +1.5-2 d (after `reconcile.status`) | — (CAP-RECON-THROUGH) |
| IC3 | **Where the ledger and the bank last agreed**, found by Finzytrack (the newest passing check; the last agreeing day-end of a statement's running balance) | The owner's "I'll find the last date where the balances did match", done for him | +2-3 d | Q1 |
| IC4 | **The paper path** for a PDF or paper statement: every window line in the one review table, "On the statement" marks it (**[D15]**) | Works with any statement, even with no file | +1-2 d | Q10 |
| IC5 | **Fixes inside the reconciliation, one save** (correct, add, delete, move, settle, write off, and the check) | One change, one Undo; never half reconciled | included in CAP-RECON-STATEMENT | Q2-Q4 |
| IC6 | **A reconciliation kept until saved or discarded**, with the sidebar dot and the row's "in progress" | An evening's work in two sittings | +1-1.5 d (Import's session store) | — (J-D2's rule) |
| IC7 | **Starting balance when opening an account**, as an explicit opening transaction (or `pad`) | A new account is right from day one | +1-1.5 d | Q7 |
| IC8 | ~~"New account…" in every account picker~~ | — | — | **[Q12]** rejected, owner: "Go to Accounts" |
| IC9 | **Notes on an account** (Beancount `note`), added and listed in the details panel | "Card replaced on 2026-12-20", kept in the books | +1 d | Q16 |
| IC10 | **Rename a group** (a parent with no `open`): moves every account under it | Reorganising the tree in one step | included (ADR-0049's subtree rename) | — |
| IC11 | **Import's "Reconcile with this statement…"** after a save when the file gave a closing balance (BL-0500) | Import, then reconcile, without re-entering anything | +1 d | Q14 |
| IC12 | **Closed with money left** shown on the row and in the attention line even while closed accounts are hidden | A forgotten 12.40 EUR does not vanish | +0.25 d | — |

### Screens and flows
Two pages: **Accounts** (`/w/:ws/accounts`, the list-page template) and **Reconcile** (`/w/:ws/accounts/reconcile/:sessionId`, the detail-page template with Back to the account). Dialogs: New account and Edit, Rename or move, Merge into, Delete, Close, Add or edit balance check, Add note, Discard reconciliation. Every write goes through `useProposal` (direct save, or the review when something needs a look, S-U2), so every save here is one change in Activity with Undo once.

#### 1. The Accounts page

**Layout, top to bottom:**
1. **Header:** "Accounts" and the helper line; the button **New account** (⌥N, Q13) on the right.
2. **Where you stand** (IC1, Q9): one line per currency the Assets and Liabilities hold at the as-of date, operating currencies first:
   "EUR · What you have 17,042.00 · What you owe 1,212.65 · Net, without investments 15,829.35"
   "INR · What you have 22,96,187.30 · What you owe 0.00 · Net, without investments 22,96,187.30"
   then, when Assets hold commodities that are not currencies: "Also held: 10 VTI · 25 VOO · 12.345 DSP-MULTIASSET-RG" (units, never value; "Show in Investments" once Investments exists, **[JA-30]**). **[D17]** The strip's help: "Cash and debts only. Investments are valued in Investments." Under it, **the attention line**, each part a link that filters the tree: "1 balance check fails · 1 reconciliation in progress · 1 closed account still holds money · 14 lines in your uncategorised account". With nothing to say: "Every balance check passes." (A ledger with no checks: "No account has been reconciled yet. Reconcile one from its row.") What has a part: a failing check (red text, the count), a reconciliation in progress, a closed account with money left (IC12), the uncategorised account's line count (Settings' slot, J-D5; the link opens Transactions filtered to it, where ⌥C works). Not counted: "not reconciled for a while" (no fixed rule; sort the Reconciled column instead, owner's "no arbitrary limits").
3. **The filter bar** (shared): the period (PeriodControl), the text field "Find an account (name, account number…)", "+ Filter" (Kind, Status, Needs attention), and the toggle "Show closed accounts (12)". Under it, the header line in words: "Balances at the end of 2026-12-11 · Income and expenses from 2026-01-01 to 2026-12-11" (Finance meaning 1), with a help button (and its key-reachable tooltip) that also says why the five root totals do not add to zero (**[Q22]**, Finance meaning 15).
4. **The tree** (the DataTable in row mode with tree rows, a WAI-ARIA treegrid), in one card, with "Expand all · Collapse all" above its right edge.

**Columns** (default; Kind, Allowed currencies, Opened, Last line and Documents in the column menu):

| Column | Shows |
|---|---|
| Account | chevron, the last segment ("Checking"), a paperclip with the count when the account has `document` entries; a parent with no `open` in muted text; a closed account's name with "Closed 2024-03-01" muted after it; a root row with its kind badge |
| Balance | Assets, Liabilities, Equity: the balance at the end of the as-of day; Income, Expenses: the total over the period. Up to two commodities, operating currencies first, then "+3" (the breakdown popover). The pending part when there is one: "6,962.00 · −45.00 pending" (Finance meaning 4). No colour (J-D8). A parent: the roll-up; expanded with postings of its own, a muted first child row "(own lines) 5.00" so the children visibly add up |
| Reconciled (Assets and Liabilities only; blank on other kinds) | problems first, in words: red "Check at the end of 2026-11-30 fails: off by 60.00 EUR, the ledger has less" (**[JA-7]** a check is named by the end of the day it confirms; its written date, 2026-12-01, appears in the details only); "Reconciliation in progress"; "Reconciled through 2026-11-30 · 23 lines since"; "Reconciled through 2026-10-31 · 1 line waits for the bank" (muted; the `!` lines after that date, **[D20]**); "Reconciled through 2026-11-30 (difference filled automatically)" for a check fed by a `pad` (**[D18]**); "Never reconciled" in muted text (**[D27]**: red and amber stay for what fails and what needs you). **[JA-20]** An account with no bank ids and no balance check ever (a holding account such as `Assets:Transfer`, cash) shows only "—", muted; the signal is the presence of bank ids or a check, never a name (INV-15). Several currencies: one line each ("EUR through 2026-11-30 · USD never"). A parent: its children's oldest date ("Oldest: 2026-09-30") |

**The row menu** (⋯; Shift+F10; right-click; the focused row's ⋯ button): Show in Transactions (Enter) · Reconcile… (⌥B; Assets and Liabilities) · Details (⌥O) · Edit… · Rename or move… · Add balance check… (⌥L) · Import a statement… (opens Import with this account chosen; Assets and Liabilities) · Close… or Reopen · Merge into… · Delete… (⌘⌫) · Show in Activity (⌥H). A parent with no `open`: Show in Transactions, New account under it, Rename or move… (the group), Expand.

**Closed accounts** are hidden unless "Show closed accounts" is on or the Status chip says Closed; a parent whose children are all closed hides with them. A closed account that still holds money at the as-of date is shown anyway, with "Closed 2025-06-30 · still holds 12.40 EUR" (IC12).

**The details panel** (⌥O; docked at the right, no backdrop; follows the focused row after 150 ms; Tab enters it, Esc returns to the row, as Transactions' panel R2-D6):
- **Header:** the full name, the kind badge, "Open since 2019-01-01" or "Closed on 2024-03-01 (reason: card cancelled)"; buttons Edit…, Reconcile… (A and L), ⋯ (the row menu).
- **Balance:** per commodity at the as-of date, **[D10]** with the cleared figure written out ("6,835.00 · cleared 6,880.00 · pending −45.00"; the tree's cell keeps "6,835.00 · −45.00 pending" with help "cleared 6,880.00"), and "includes 160,455.01 USD from padding" when a `pad` fed it (V 3.8); "312 lines in 298 transactions, 2019-01-02 to 2026-12-10".
- **Reconciliation:** per currency "Reconciled through 2026-11-30 (check of 2026-12-01: 6,992.00 EUR)", the lines since, a reconciliation in progress with Continue and Discard….
- **Balance checks** (J11): newest first, as parity 9.2; each row has Edit… and Delete (⌘⌫ on the focused check; a change with Undo; **[D21]** the toast says what it does to the date: "Deleted the check at the end of 2026-11-30. Checking is now reconciled through 2026-10-31. Undo"); "Add balance check…" (⌥L, **[D28]**). A check that passed before and fails now names the change that broke it: "Broken by the change at 14:32 on 2026-12-08 by [agent icon] Claude Desktop. Show in Activity" (**[JA-35]** S-U2's agent marker, "(agent)" where only text fits; read through `changes.list`, **[JB-21]**).
- **Details:** allowed currencies ("Any currency" or the list), booking method ("The ledger's default (STRICT)" or the method), description, banking details (account number, IFSC, SWIFT/BIC, OFX account id), investment details (grouped, recognised keys), other metadata (keys as written, values typed).
- **Notes** (Beancount `note`, IC9): dated lines, newest first; "Add note…".
- **Documents:** the `document` entries (file name, date; "missing" when the file is gone); "Attach file…" (by path, as Transactions R2-D29; a drop on the panel); Detach (a change with Undo); a click opens v0.3's simple preview. **[L-I3]** A document Beancount found in the ledger's documents folder (a file under `docs/Assets/Bank/…`, which has no line in a ledger file) is listed with "Found in docs/Assets/Bank/" and no Detach ("Remove the file there to detach it."); only written `document` lines can be detached.
- **Budget:** what lane B's read gives ("1,000.00 EUR a month since 2026-01-01"), with "Show in Budgets".
- **Links:** Show in Transactions, Show in Activity, Import a statement….

**States:** loading (the shared look; the strip shows "computing…" on its own); empty ledger ("No accounts yet. Open your first account." with New account); empty filters ("No accounts match these filters. Clear a filter." with Clear filters); a failed re-read keeps the rows with "Could not update the accounts. Showing what was read at 14:32." and Try again; balances that fail alone: the Balance column says "Could not read the balances." with Try again, the tree still drawn; a ledger with load errors: the shell's notice names the accounts (S.8).

**Flow 1: see where you stand and drill in** (J1, J2, J13). Open Accounts (⌘4): the strip, the attention line, the roots expanded one level. ↓ to `Liabilities:Card`, Enter: Transactions opens with "Account: Liabilities:Card (and sub-accounts)", the period's end as `date_to`, the running balance and the checks between the rows. ⌘[ returns to the row.

**Flow 2: something disagrees** (J3, J4). The attention line says "1 balance check fails"; clicking it (or ⌥J from the tree) focuses `Assets:Bank:Checking`, whose Reconciled cell reads "Check at the end of 2026-11-30 fails: off by 157.00 EUR, the ledger has less". ⌥B opens Reconcile (§3).

#### 2. The account forms

**New account** (⌥N, the header button, "New account under it" on a parent; **[Q12]** never from a picker, owner: "Go to Accounts"; **[FR3; JA-2; JB-19]** from the link in Transactions' and Import's "No account matches. Open new accounts before categorising. Open "Liabilities:Card:HDFC" on the Accounts page…" (Import shows it in the category cell and in the anchor's "Which account is this statement for?"), which goes to Accounts by the route `/w/:ws/accounts?new=<name>&open=<date>[&ofx=<id>&currency=<code>]` with this form open and filled in; the source page computes the fields (the Accounts page reads no other page's state); the draft or import is kept (J-D2), and after the save ⌘[ returns focus to the cell that raised the link with the new account offered first. **[JA-2]** When the typed name exists but opens after the line, the text reads "Liabilities:Card:HDFC opens on 2026-02-01, after this line. Change its open date on the Accounts page…", by the route `?edit=<name>&open=<date>`, which opens Edit with the date filled in; **[L9 Q3]** superseded by Q12):
- **Parent:** a picker over the tree's accounts and parents ("Liabilities:Card"), or "At the top of Liabilities" (the root); prefilled when opened from a row.
- **Name:** the last segment ("HDFC"); the full name shown live under it ("Liabilities:Card:HDFC"); typing a colon in Name moves into a deeper path ("Card:HDFC" under Liabilities). Refused at the field from the server's grammar check, whose located error builds the text without restating the grammar (**[L3-04]**: names such as `日本` or `Éclair` are valid, so no "starts with a capital" rule is told): "Not a valid Beancount account name: part 2, 'my bank', has a space."; an existing name: "That account exists." with "Show it".
- **Open date:** a DateField, default today (civil, S.10), or, when opened from the "no account matches" link, **[JA-2]** the date of the line that raised it (a category cell) or the file's earliest line (Import's anchor choice, which also fills "OFX account id" and the currency from the file), so the next file is detected (A-import job 15). (A kept line cannot name an account that does not exist yet, so the first draft's "earliest kept line that names it" is replaced.) When ledger lines name the account before that date, the review says so as advice (S.11).
- **Currencies:** "Any currency" (default, Beancount's "empty means any") or a list from the commodity combobox; "Declare a new currency…" (Q17).
- **Booking method** (only under "More options"): "The ledger's default" or one of Beancount's methods, with one plain line each ("FIFO: sell the oldest lots first").
- **Starting balance** (optional; Q7): "Balance on the open date" (MoneyInput; "you owe" or "in credit" on a Liabilities account, under the sign rule below) and "Balance it against" (an Equity account picker, never prefilled, INV-15; it remembers your last choice in its list's first place). Written as an explicit opening transaction on the open date (Q7's recommended option).
- **Bank details** (collapsed): account number, IFSC, SWIFT/BIC, OFX account id ("So Import finds this account in your bank's OFX files.").
- **Investment details** (when the backend's vocabulary applies), **Description**, **Other details** (key and value rows; a key needs a value). **[28 §4.2, R6]** The vocabulary serves a key's released snake_case and kebab-case spellings as one field (`maturity_date` and `maturity-date`): the field shows whichever is written; **[T18]** an edit changes the value under the spelling already written (ADR-0026: keys found are kept; only the consented cleanup in Settings renames them, which replaces the in-place rename first written here), a newly added key is written in kebab case, and the second spelling is never added; an account carrying both shows "Two spellings of Maturity date: 2025-06-30 and 2025-07-31." with "Keep one". Must-not-pass: an edit that leaves two spellings of one key.
- Buttons: Cancel, **Open account** (⌘↵). It saves at once with the toast "Opened Liabilities:Card:HDFC. Undo", focus on the new row; the review opens only when something needs a look (a line dated before the open date, the account already opened, a new ledger error).

**Edit…** the same form on an existing account, without Name (renaming is its own action), with "Close date" on a closed account. Saves a diff (V 7.22): only changed keys, typed values kept (ADR-0026). Advice before saving (ADR-0067, S.16), in the review: "12 lines are dated before the new open date 2019-03-01.", "3 lines use USD, which this account no longer allows.". A bank id already on another account is refused at the field: "Assets:Bank:Old already uses this OFX account id." (two accounts with one id would make Import's detection ambiguous; integrity of Import's choice, CAP-IMP-OFX-DETECT). **[JA-13]** An account may hold **several OFX account ids** (owner: "Several ids allowed (Recommended)"): a replaced card keeps the old id, so older files are still detected, and gets the new one with "Add another id"; the field shows each id as a chip with ×. Import's "Remember this bank account" offers "Add as another id" when the account already holds a different one (in place of a refusal), and its refusal for an id another account holds offers "Open in Accounts" (Edit). The ADR-0026 amendment is proposed in Reviews. Changing the booking method of an account that has sales opens Investments' re-booking preview (`inv.booking-method`; until Investments exists, "This account has sales; change its booking method in Investments." and the field is read-only for it).

**The sign rule on fields with "you owe" / "in credit"** (**[L3-11]**; the starting balance, Add balance check, Reconcile's paper closing and opening, the write-off on a Liabilities account): the amount is typed without a sign and the choice says the direction. A typed sign that agrees with the choice is accepted and dropped; **a typed sign or suffix that contradicts the choice is refused at the field**, never multiplied in: "−250.00 and 'you owe' disagree. Type the amount without a sign and choose 'you owe' or 'in credit'." Every L3-11 form counts as a sign: a leading `-`, U+2212 `−`, a trailing minus (`250.00-`), parentheses, and a `Dr`/`Cr` suffix (on a Liabilities account `Dr` means in credit, `Cr` means you owe, as on a card statement). The review always shows the Beancount line to be written (`Liabilities:Card:HDFC −250.00 EUR`). Must-not-pass: each form with the contradicting choice saved; `-250` with "you owe" written as `+250.00`.

**Rename or move…** One field, the full new name ("Assets:Liquid:Checking:BofA" → "Assets:Bank:BofA"), with a parent picker beside it to move. The preview (always the review dialog: a structure change is never a direct save) lists every account renamed ("3 accounts: Assets:Liquid → Assets:Cash, Assets:Liquid:Checking → …"), then counts per kind ("1,204 lines, 14 balance checks, 3 pads, 2 notes, 5 documents, 2 budgets, 1 metadata value (`interest-account` on Assets:Bank:CD1)"), then the file diff. **[L-I3]** Documents found in an account-named folder are counted apart and never moved or refused: "2 documents in docs/Assets/Liquid/ stay under the old name; move the folder to keep them with the account." The same line appears in Merge and Delete. A target that exists: "That account exists. Merge into it instead?" with Merge into…. Toast "Renamed Assets:Liquid to Assets:Cash (3 accounts, 1,204 lines). Undo". **[JA-21]** When Undo is refused because a later change touched those lines, the refusal offers "Rename it back…", which opens Rename filled in reverse (a new change). **[JB-10]** The preview also advises when this computer holds unsaved work naming the account ("Your unsaved Transactions edits and your open import name Assets:Liquid"); those rows will not follow the rename (a stated limit).

**Merge into…** An account picker (every open account, **[D8]**); the preview (review dialog) states ADR-0049's rules in words: "Moves 34 lines, 2 notes and 1 document from Expenses:Food:Snacks to Expenses:Food. Drops its 1 budget. Expenses:Food:Snacks stays, empty, to close or delete later." and lists first **[L-I1, L-I11]** the moved lines the target cannot take (ADR-0049's preview rules: "12 lines are in USD, which Expenses:Food does not allow"; "3 lines are dated before Expenses:Food opened on 2021-01-01"), then the target's checks that newly fail. **[FR5 settled by "Apply all"; D8; T17]** The picker lists every open account. When the target does not allow a moved currency, the preview adds a ticked "Also allow USD on Expenses:Food"; when the target opened after the first moved line, a ticked "Also open Expenses:Food from 2019-04-02" (its `open` date moved earlier). Each is part of the same change and the same Undo (shown in the review's diff of the `open` line); unticked, the merge still saves, with the lines listed as advice that will be Beancount errors (ADR-0067, owner: "falling back to advice"). Holdings at cost with different booking methods: refused until confirmed ("They book sales differently (FIFO and STRICT). Merging changes how past sales are booked." with "Merge anyway"; intent row `consent`). Blocked while the account has sub-accounts: "Merge or move its sub-accounts first."

**Delete…** (⌘⌫; ConfirmDialog style, focus on Cancel, INV-16). Opens with the all-time preview, independent of the page's period (S.2): "Expenses:Old has 34 lines in 31 transactions, 2019-04-02 to 2023-10-30, 1 balance check, 2 notes, 1 document, 1 budget." Then **one question with no default**: "Move its lines to [account picker]" (**[L-I1, L-I11]** the same picker and the same preview rules as Merge, with "Also allow …" and "Also open … from …" offered ticked and falling back to advice, **[T17]**) or "Delete those transactions too (only for wrong data, such as a bad import)". The second lists the other accounts whose balances change and the checks that will newly fail ("Assets:Bank:Checking's check of 2023-11-01 will fail: off by 412.00 EUR"), each to acknowledge. Always the button **Close instead**. An account with no lines skips the question ("Expenses:Old has no lines. Delete it?"). Blocked while it has sub-accounts. Buttons: Cancel (focused), Close instead, **Delete** (red, enabled once a choice is made). Toast "Deleted Expenses:Old. 34 lines moved to Expenses:Misc. Undo".

**Close…** Date (default today; not before the open date), Reason (optional), then live advice in the dialog, as words (ADR-0067: never blocks): "Still holds 12.40 EUR at the end of 2026-12-11. Closing does not move it." "2 lines are dated after 2026-12-11." "1 sub-account is open: Liabilities:Card:HDFC:Addon." Button **Close account**. With advice, the review opens ("Save anyway"); otherwise it saves at once: "Closed Liabilities:Card:Old. Undo".

**[JA-6] What Activity says.** Each operation's summary names its act in the toast's past tense, for Activity's "What" column: "Opened Liabilities:Card:HDFC", "Edited Assets:Bank:Checking (OFX account id)", "Closed …", "Reopened …", "Renamed Assets:Liquid to Assets:Cash (3 accounts, 1,204 lines)", "Merged Expenses:Food:Snacks into Expenses:Food (34 lines)", "Deleted Expenses:Old (34 lines moved to Expenses:Misc)", "Saved balance check at the end of 2026-11-30", "Added a note to …", "Attached a statement to …", "Reconciled Assets:Bank:Checking through 2026-11-30". ChangeView shows the directives in its "Ledger entries" group (S-U2 change list).

**Reopen** (row menu or panel): saves at once, "Reopened Liabilities:Card:Old. Undo" (Beancount has no reopen directive; the `close` line is removed; its reason goes with it, stated in the menu item's help).

**Add balance check…** (row menu; the panel): "Balance at the end of [date]" (default the end of yesterday), per currency of the account an amount (MoneyInput, "you owe"/"in credit" on Liabilities), each prefilled with the ledger's balance at the end of that day and the live line "Your ledger: 6,962.00 · agrees" or "off by 60.00 EUR, the ledger has less"; "Fill any difference with pad from [account]" (unticked; INV-15). Saves `balance` dated the next day (the user never does the plus-one, ADR-0028), its amount written with at least the currency's precision (Finance meaning 8, **[L3-05]**). A check that would fail opens the review ("Save anyway" keeps it as a reminder, ADR-0067's own example). Pending lines on or before the date: the line "1 pending line on or before that day (−45.00 on 2026-11-29). The check may fail when it clears." (advice).

#### 3. Reconcile

Reached only from Accounts (ADR-0028 amendment; **[D29]** no link from Transactions, owner: "Keep Accounts-only (Recommended)"): the row's Reconcile… (⌥B), the details panel, the attention line's failing check, or Import's "Reconcile <account> with this statement…" (Q14; **[JA-4]** one per saved file that stated a closing balance, on Import's "Last import" line), which hands over the path, rule, account, period and closing before Import deletes its session, and opens this page with the file already in; with no path known (A-import's path rule: a plain browser) it opens step 1 with the period and closing filled and asks for the file. An account with a reconciliation in progress opens it where it was left. **One reconciliation per account and currency at a time, one statement per reconciliation** (**[D13]**, owner: "One at a time"; **[D20]**, owner: "Save, no waiting"). **[T27]** A closed account cannot be reconciled: "Liabilities:Card:Old is closed. Reopen it to reconcile its last statement." (a check dated after the close would be a Beancount error).

**Step 1: the statement in** (one card, three tabs):
- **A statement file** (the default tab): "Drop the statement here (CSV, XLS, XLSX, OFX, QFX) or choose a file… ⌥F". The file is read by Import's readers and your Import rules (A-import job 1: format and rule detected, the four choices pre-filled with "Choose…" where nothing was detected, "Make a rule…"), its account fixed to this one. The file's status sentence is Import's: dates, lines read, the statement check, unreadable lines listed with "Leave these out" (INV-14). **[D2]** Then the statement's period and closing, all editable: "Statement covers [2026-11-01] to [2026-11-30], closing balance at the end of [2026-11-30]: [6,992.00]", with the help "Lines in your ledger up to this date are compared." The dates are prefilled from the file when it states them (OFX's period, a header the rule reads), else from the first and last line; the closing from the file when it gives one (**[D24; JA-18]** the day's end by Import's same-day group rule, A-import D5, one function owned by Import, whichever order the file lists rows in; or OFX's `LEDGERBAL` as of the last fully closed day, A-import D16), so you confirm or correct what was read (ADR-0028 amendment of 2026-12-09); with none, the field is empty and required. **[L4 Q4]** When the statement's own check fails, the step says so and asks once: "Row 5 does not match the file's Balance column … Reconcile anyway" (recorded as acknowledged, B.2). **[D6]** A PDF or an image dropped here says "No rule reads a PDF. Read it with your agent →" and moves to the next tab with the request filled in, as Import does. **[D13]** Several files dropped at once: "One statement at a time: reconcile them in order, oldest first." **[JA-15]** When this computer holds unsaved lines for the account (the open import, the kept Transactions draft), step 1 says so before comparing: "Your open import has 37 unsaved lines for Checking (2026-11-01 to 11-30). Save it first, or they show as missing." with "Open Import" (or "Open Transactions"); the window reads its own kept state (`import.sessions.list`, `transactions.drafts.get`).
- **Read by your agent** (a PDF or a screenshot): as Import's With AI tab: "Your AI agent reads the statement and hands Finzytrack its lines." with a request to copy ("Read ~/Downloads/nov.pdf and reconcile it with Assets:Bank:Checking in Finzytrack."). The agent's lines arrive as a reconciliation of its own, shown live and read-only on this account's row ("Claude Desktop is preparing a reconciliation", Open); opening it takes it over (J-D1). Its source row says "Read by Claude Desktop".
- **Type the balance (PDF or paper)** (**[D6]**, renamed): "Statement covers [start] to [end]" (the start optional), "Closing balance [amount]" and optional "Opening balance [amount]" (with "you owe" or "in credit" on a Liabilities account; the sign rule of §2 applies, **[L3-11]**).
- **The currency:** an account allowed one currency has it fixed; otherwise **[D24]** it is detected from the file or the rule first, and asked only when that fails ("Currency: EUR ▾"; the account's currencies that are currencies, `is_currency`; a security's units are reconciled in Investments, ADR-0032).
- **[D16] From step 1 to step 2:** comparing starts by itself once the file is read with a detected rule and the closing is filled; otherwise the button **Compare ⌘↵**.

**Where they last agreed** (IC3, Q1), at the top of step 2, one sentence and a strip of days:
- From the ledger alone: "Last agreed: reconciled through 2026-10-31 (the check of 2026-11-01 for 5,000.00 EUR passes)." Or "Never reconciled: comparing from the statement's first day."
- With a running balance: each statement day's closing balance against the ledger's at the end of that day. **[D9]** The sentence names the first lasting difference and counts the timing differences before it: "Your ledger agrees with the statement up to the end of 2026-11-07 (1 timing difference on 11-02 settles itself). From 2026-11-08 they differ: off by 22.00 EUR, the ledger has less." The strip shows one cell per day with lines (agrees, timing, or off by, in words on focus; **[D25]** a list of days on a narrow screen).
- With an opening balance: "The statement's opening balance 5,000.00 agrees with your ledger at the end of 2026-10-31." or "Your ledger already differs at the statement's start, by 22.00 EUR. Use a statement that starts earlier, or reconcile anyway: the difference stays unexplained."
- **[Q1] A search of the ledger's history** (owner: "Also search history"): "Find when your ledger had…" takes an amount (the statement's opening balance, prefilled when there is one) and lists every day whose end-of-day balance equals it under Beancount's tolerance at the currency's scale (Finance meaning 16, **[D9]**, **[T7]**), newest first, runs of days with no line between shown as one ("2026-10-29 to 2026-10-31 · then 3 lines until the statement starts"). **A balance can equal an amount by chance, so the search only offers candidates: nothing is picked until you choose one** ("Start from the end of 2026-10-31"); the choice shows afterwards as "Start chosen by you from a search". It sets where the comparison begins; it writes nothing. No candidate: "Your ledger never had 5,000.00 EUR in this account at a day's end." It pages like every list.
- The statement may start before the last agreement: lines already covered match as usual and stay in Matched.

**Step 2: the review** (one table: the Transactions grid in its import mode for the lines to add, row mode for the rest; grouped, problems first; **[D15]** the paper path uses the same table and the same bar).

Above the table, the **arithmetic bar** (always visible, ADR-0028: "the residual shown, never hidden"):
- Assets: "Statement at the end of 2026-11-30: 6,992.00 · Your ledger: 6,835.00 · Off by 157.00 EUR, the ledger has less".
- **[D1]** Liabilities, in owe words everywhere, **[JA-1]** with the ledger as the subject: "Statement: you owe 1,212.65 · Your ledger: you owe 1,152.65 · Off by 60.00 EUR, your ledger says you owe less".
- Then, as you decide: "Your fixes explain 157.00 · Still unexplained: 0.00 · After saving, your ledger will have 6,992.00: agrees." **[D5]** Each finding shows "explains 22.00" (no sign) when its fix narrows the gap, and amber "widens the gap by 30.00" when it does not; when the parts go past the difference: "Your fixes go 30.00 too far: after saving your ledger would have 30.00 more than the statement."
- Paper path (**[D15]**): the same bar, plus "On the statement so far: 6,984.00 (last agreed 5,000.00 and 23 lines)".

The groups, each a heading row with its count (Enter on a heading folds it). **[D4; JA-33]** Each finding's choices are its ⋯ menu (Shift+F10), each with a letter; Enter on a paired finding compares (the letters work inside the comparison too), Enter on an unpaired one opens the menu; **⌥Y takes the proposed fix** (**[D11]**: Space stays Select, conventions §5). The letters below are the menu's.
1. **Pending lines to settle** (ADR-0028: no check while a `!` line falls on or before the end): every `!` line of this account dated on or before the end, **including lines before the statement's start** (a line kept waiting from an earlier reconciliation). Matched to a statement line (inside the period, or for an earlier line anywhere on this statement after its own date): "On the statement on 2026-12-02: mark it cleared (and move it to that date)" (**[T4]** settled as Import settles: the statement's element appended to its `import-key` when the line has a statement line, and `*` set; this is how "your next statement will settle it"). **[T5]** A settle is proposed (and taken by ⌥Y) only on a match by reference or by amount with the payee alike; an amount-only match is "Probably the same line" and nothing is taken for you. Not on the statement: the line also appears in group 4.
2. **Amounts that differ**: a ledger line paired with a statement line by reference, by date and payee (the leftover pass, B.3), or **[D3]** by you: "Corner Bakery, 2026-11-08: your ledger −38.00, the statement −16.00. Correct to the statement (explains 22.00)". Reference pairs are proposed with their fix; date-and-payee pairs wait ("Probably the same line"). **[JA-33]** Enter on a paired finding opens the comparison under it (the statement line beside yours), with the choices' letters inside it, as Import's comparison does; the choices are also the row's ⋯ menu (Shift+F10). A transaction with more than two postings needs you to choose which other posting takes the change: ⌘E opens the posting editor, which names the posting as written (`source_posting_index`, **[JB-1]**). **[L3-02, L3-03]** Priced and cost lines: the account's own posting must be a plain amount (else "Correct it in Transactions"); on the other posting only the money changes, never its units: a `@@` total is replaced by the statement's amount (`Expenses:Travel 25.00 USD @@ 2,140.55 INR` becomes `@@ 2,150.00 INR`, still 25.00 USD); an `@` price only when the new total divided by the units is exact at the price's written scale; a posting at cost (`{…}`) never (refused: "Correct it in Transactions"). Units, cost, cost date and lot label never change. Must-not-pass: a fix that changes the foreign units; an `@` price written rounded.
3. **On the statement, not in your ledger**: the statement's lines no ledger line matched, as Import's draft lines (A-import job 6: anchor read-only, the category to choose from existing accounts, J-D3; ⌥C, J-D5; ⌘D; "Put the remaining N in…"). Each "Add (explains 60.00)". ⌘⌫ leaves one out (it is then unexplained). **[D12; JA-5]** Import's transfer detection applies, but a statement line that is the other half of a transfer already in the ledger is a **match**: it goes to Matched with the note "the other half of the transfer of 2026-11-10", never "left out" (which would count it as unexplained); the left-out default is Import's alone, where it prevents a double save. **[D3]** "Pair with…" (P, or ⌥P) lists group 4's lines, nearest amount and date first; choosing one makes an amount- or date-differs finding.
4. **In your ledger, not on the statement**: ledger lines dated within the statement's period that no statement line matched. Enter's menu (**[D4]**), nothing chosen for you:
   - **Delete** (D, or ⌘⌫): a line typed twice, an import of the wrong file ("explains 30.00").
   - **Move to the date it cleared** (M; focus goes to the date field): a cheque or direct debit the bank booked after the end; the date becomes the clearing date and the date you entered is kept as `txn-date` (ADR-0026; "explains 45.00").
   - **Move to another account…** (A; **[L4 §4]**): only that posting's account changes; its category, payee, metadata and `import-key` stay.
   - **Pair with…** (P, or ⌥P; **[D3]**): a group-3 line.
   - **Wait for the bank (mark pending)** (W; **[D11]** renamed from "Keep as pending"; Q2, owner: "Also keep as pending"): the line stays where it is, flagged `!` (FR4), and explains nothing; see "Saving with a line still pending" below.
   - **Keep it (unexplained)** (K, or ⌥K; **[D11]** renamed from "Leave it").
   **[D12, T10]** A fix that moves a date or marks a line pending says, on the finding itself, what it does to the transaction's other account, since a Beancount transaction has one date and one flag: "This moves the Checking side too; Checking is reconciled through 2026-11-30 and would then be off by 500.00." / "Marking it pending also holds back Liabilities:Card's next check."
5. **Dated on the other side of the statement's end**: a matched pair whose dates straddle the end ("Your ledger 2026-12-01, the statement 2026-11-30"): "Use the statement's date" (proposed; it changes the balance at the end; **[D24]** the date you entered is kept as `txn-date`, as Move-date does). Matched pairs a few days apart inside the period are not findings (Q3).
6. **Made by Beancount** (**[T6]**): lines no file holds (a `pad`'s padding, a plugin's entry), "explained by its pad", no fixes; when the statement does not show them they stay in "Still unexplained".
7. **Matched** (folded): "38 lines match the statement." Each pair shows both dates when they differ and the bank's description beside your payee (never flagged, Q3); **[JA-16]** a pair Import would call a possible duplicate (same amount inside Import's window, no reference; Import's thresholds verbatim, defined by A-import I5, **[JB-18]**) carries the mark "Probably the same line" with ⌥P Unpair; a pending line's pair in group 1 is an offer, not a match, until taken (**[T5]**): untaken, its statement line counts in group 3 and the pending line in group 4; "Unpair" (⌥P; **[D3]**) sends both back to groups 3 and 4. In the paper path a line marked "On the statement" (⌥Y) moves here.

At the bottom, **what is left**: when "Still unexplained" is not zero after every finding is decided, a row "Unexplained 0.37 EUR" with **Write it off…**: an adjustment line for exactly that amount between this account and an account you pick ("Expenses:Bank-Fees"; never prefilled, INV-15). **[D19]** Adjustment only (owner, Q4 revisited: "Adjustment only (Recommended)"); `pad` stays in Add balance check. Without a write-off the check cannot agree.

**The bar at the window's bottom** (SaveBar, A-transactions TS18): on the left the open items ("2 lines need a category · 1 pair waits for you · Go to it"); above the button, **[D14]** an unticked "Keep this statement with Checking (a document dated 2026-11-30)" (owner: "Offer it, unticked (Recommended)"; window only, the agent never attaches; TS28's copy step in the same change). On the right:
- when it agrees (and Q6's conditions hold): **"Save and mark reconciled through 2026-11-30 ⌘S"** (**[D23]**; focus goes here on a month where everything agrees, **[D16]**, so a good month is ⌥B, ⌥F, the file, ⌘S);
- when every difference is explained but lines wait for the bank: **"Save 3 transactions ⌘S"** (**[JA-17]** the plan's count, conventions §1; the arithmetic bar keeps the word "fixes") with "1 line still pending: not marked reconciled";
- when it does not agree: **"Save 4 transactions ⌘S"** (the fixes alone; the reconciliation stays open with what is left), and in its menu "Save with a failing check…" (ADR-0067, through the review);
- with nothing to save: **[D24]** "Nothing to save yet: settle the pending line first." (or the reason that holds);
- Review… beside it; Discard… (asks first, focus on Cancel; **[D7]** its words follow what happened: "Discard this reconciliation? Your ledger has not been changed." before any save, "Discard this reconciliation? The 4 fixes you saved on 2026-12-08 stay in your ledger. Your choices since then are lost." after a partial save).

**Saving:** one change, one Undo (ADR-0073; `recon.proceed`). It saves at once when nothing needs a look: toast "Reconciled Assets:Bank:Checking through 2026-11-30. 1 added, 2 changed, 1 deleted, balance check written. Undo" (**[JA-17]** plan-native counts from the applied Proposal, B-J2) (**[D23]** the specific past-tense toast, a declared departure), then **[D26]** "Reconcile next: Liabilities:Card:HDFC (reconciled through 2026-10-31)" (the oldest-reconciled account among those with bank ids or an earlier check, **[JA-20]**; a sort, not a limit). The page returns to the account's row. The review opens when the plan breaks another reconciled balance, adds a ledger error, writes off a residual, attaches a ledger's first document, or an agent prepared it (Q5; a window save of a taken-over session; an agent's own save never waits for it, ADR-0076); its why-line names the reasons. **[JA-12; JB-9]** Deletes save at once, as on Transactions (Undo once); `deletes` is dropped. Counts come from the applied plan (B-J2). "Not saved." keeps the reconciliation as it was. **[T33]** Undo removes everything the save wrote, the check included, in one step (refused, as always, when a later change touched those lines); it does not bring the reconciliation back, which ended with the save: reconcile again to redo it.

**[JA-10] Cannot tell.** As ProposalReview's "Cannot tell", in Transactions' words (R2-D21) and Import's rules (A-J11): while a save is in flight or its outcome is unknown, the findings show "Saving…" and refuse changes ("This line is being saved."), Discard… waits for the outcome, and the session stays held (`SESSION_HELD`), so saving again cannot write twice. The account dialogs use ProposalReview's "Cannot tell" as every page does.

**[JA-11] A partial save undone elsewhere.** On opening or refocusing, the reconciliation compares again (as "Resuming" does) and reads its partial saves' outcomes (`changes.get`): fixes undone in Activity return as undecided with "Your saved fixes were undone in Activity", and Discard's text is rebuilt from what is still saved.

**[JA-34] The SaveBar's Steps popover and Show changes** work on Reconcile as on Transactions and Import: Steps lists the decisions and the line edits newest first, from one combined undo stack (⌘Z undoes the last of either, **[JB-15]**); Show changes shows each fixed row's old value struck through.

**Saving with a line still pending** (**[D20]**, owner, Q2 revisited: "Save, no waiting (Recommended)"; FR1 and FR2 superseded): the save writes the fixes and the `!` flag (FR4) as one change, writes no check, and **ends the reconciliation**: "Saved 3 transactions to Assets:Bank:Checking. Not marked reconciled: 1 line is still pending. Your next statement will settle it. Undo". Nothing waits on this computer. The account row reads from the ledger alone: "Reconciled through 2026-10-31 · 1 line waits for the bank" (muted; the count of `!` lines after the reconciled-through date, from `reconcile.status`). The next reconciliation lists the line in group 1 and settles it from the statement that shows it.

**Resuming** (IC6): leaving the page, switching the workspace or quitting keeps an open reconciliation on this computer (J-D2's rule): the row says "Reconciliation in progress", the sidebar's Accounts entry shows a dot, and Reconcile… or Continue opens it as left. When the ledger changed meanwhile, Finzytrack compares again on opening: findings the change settled leave their group; a decision on a line changed since is marked "Changed since you decided" with "Decide again" (as Transactions' Δ11). **[T11]** When the account itself was renamed, merged or deleted since, it says "Assets:Old was renamed to Assets:New. Discard this reconciliation and start again." (rename's preview lists the open reconciliation as advice).

**States of Reconcile:** reading ("Reading…"); comparing ("Comparing 41 lines with your ledger…", Esc returns to step 1); nothing to fix ("Your ledger agrees with the statement." with only "Save and mark reconciled through 2026-11-30 ⌘S"); a pending line blocks the check (group 1 opened, the Save text above); the statement does not add up (asked once in step 1); the day is not over ("The statement ends today. A balance check is written only for a day that has ended: choose yesterday or wait."); an agent's reconciliation open in the window ("Save or discard the open reconciliation of this account first."); a failed compare ("Could not compare. Try again." with Copy diagnostics).

**[D25] Narrow screens and touch** (EP-31): every text shown on hover or focus has a tap route (the full account name, a day cell's "off by", a finding's share); every drop area has "choose a file"; the details panel becomes a sheet; the day strip becomes a list; the row's ⋯ is always visible on touch.

#### Keyboard maps (INV-33)
The page's letter shortcuts take ⌥ and never fire while typing (conventions §5). Every key has a visible button or menu item.

**Accounts page (the tree: treegrid, row mode):**

| Keys | Meaning |
|---|---|
| ↑ ↓ · Home End · PageUp PageDown | Move between rows |
| → · ← | Expand the row, or go to its first child · collapse, or go to the parent (WAI-ARIA treegrid) |
| `*` (on the tree, not in a field) · ⇧← | Expand every sibling of the focused row · collapse all |
| A typed letter | Go to the next row whose name starts with it (type-ahead; the tree is not editable, so letters do not type) |
| Enter | Show in Transactions (account and sub-accounts, the period) |
| ⌥O | Details panel (open or close; focus stays on the row) |
| ⌥B | Reconcile… (Assets and Liabilities) |
| ⌥L | Add balance check… (**[D28]**) |
| ⌥J | Next account needing attention (a failing check, a reconciliation in progress, a closed account with money left) |
| ⌥H | Show in Activity (this account's subtree) |
| ⌥N | New account (**[Q13]**) |
| ⌘⌫ | Delete… (opens the preview; it asks) |
| ⌘F · Shift+F10 | The search field · the row's ⋯ menu |
| ⌥T · Esc · ? ⌘/ | The newest message · close a popup · all keys |

**Reconcile page (the review table):** the grid's keys (conventions §5; Space selects) plus:

| Keys | Meaning |
|---|---|
| ↑ ↓ | Move between rows; a group heading is a row (Enter folds it) |
| Enter | On a finding: its choices menu, each with a letter (**[D4]**); on a line to add: edit its cell |
| ⌥Y | Take the focused finding's proposed fix, or untake it; in the paper path, "On the statement" (**[D11]**) |
| ⌥P | Pair with… · Unpair (**[D3]**) |
| ⌘E | Edit postings (the posting editor, as Transactions) |
| ⌥J | Next row needing you (a finding without a decision, a line without a category) |
| ⌘⌫ | Delete the ledger line (group 4) · leave a statement line out (group 3) |
| ⌥K | Keep it (unexplained) (group 4) · keep a line the matcher left out |
| ⌥N | New transaction (a line the statement has; **[JA-3]** the grid's one label, conventions §1) |
| ⌥C · ⌘D | Suggest categories · fill down (lines to add) |
| ⌥F · ⌘↵ | Choose the statement file · Compare (step 1) |
| ⌘S · ⌘↵ · ⌘Z | Save · save from the review · undo the last decision |
| Esc | Close a popup; while reading, stop |

**Where focus goes:** after a save from Reconcile, the account's row on Accounts (the toast's "Reconcile next" is ⌥T away); after Discard, **[D24]** the account's row; after a dialog closes, the control that opened it; after Delete…'s save, the neighbour row; after New account's save, the new row (branch expanded).

### The AI path
Through MCP, the same operations the window calls (ADR-0073 decision 1). An agent never sees the review dialog; it proposes and applies by naming the plan (INV-13), and replies with the summary and the Activity link; it asks first only when the proposal has warnings (shared-layer §4.4).

**Reading** (free; **[L6 Q4]** the user docs of AC3's slice list exactly what an agent receives about an account, bank ids included: `account_number`, `ifsc_code`, `swift_bic`, `ofx-bank-id`, as decided "no in-app disclosure, the docs say what goes to the model"): `accounts_list`, `accounts_get`, `accounts_balances {as_of, period_from?}`, `reconcile_status`, `accounts_usage` (before a delete). "How much did I have in Checking on 31 March?", "Which accounts are not reconciled since September?".

**Account changes** (ADR-0073 AI priority 4): `accounts_propose_open`, `_edit`, `_rename`, `_merge`, `_delete`, `_close`, `_reopen`, `reconcile_propose_check` (and edit, delete), `accounts_propose_note`; then `changes_apply`. "Open an account for my new HDFC card": the agent proposes `Liabilities:Card:HDFC` (it follows the ledger's naming, INV-15's suggestion rule), the proposal names it, and the user's approval of the tool call is the human check (Q11). A delete always needs the move-or-delete choice in its input (no default, ADR-0049).

**Reconciliation** (ADR-0073 AI priority 3: "Here's a statement. Figure out why the Finzytrack balance for that account is wrong and do the needful", ending in a screen of the missing transactions):
1. With a file a rule reads: `reconcile_statement_stage {request_id, account, source: {path}}` (into a reconciliation of its own, J-D1); with a PDF it reads itself: `reconcile_statement_stage {…, source: {rows, sign, closing}}` (Import's `stage_rows` shape, the sign declared, T13).
2. `reconcile_find_gaps {session_id}` returns the arithmetic, where they last agreed and every finding.
3. The agent decides what it can (`reconcile_decisions_update`: take a fix, choose categories, `reconcile_drafts_fill_suggestions`), and explains the rest in its reply ("1 line of 0.37 is unexplained").
4. `reconcile_propose_fix {session_id}` returns the Proposal.
5. **It finishes in the AI** (ADR-0076; owner, 2026-12-12: "For AI changes, let's go with B.", which reverses Q5's "Waits for you (Recommended)" and J-D7 for reconciliation): the agent applies its own plan with `changes_apply` (`check: when_agrees`, so the account is marked reconciled only when the statement's balance agrees; `check: anyway` is window only), and replies "Reconciled Checking through 2026-11-30: 1 added, 1 corrected, 1 deleted, 1 moved; the ledger now agrees. Review or undo: <link>", or, when it does not agree, "Saved 3 fixes to Checking; 0.37 EUR is still unexplained, so it is not marked reconciled. <link>". The plan's `agent_reconcile` (and `agent_read`, `write_off`, `attach_by_agent`) are flags on the change in Activity, never a refusal; the change is "Not reviewed" with Undo once, and a broken reconciled balance elsewhere shows in the band. Advice (a new ledger error, a broken reconciled balance) comes back in Finzytrack's words for the agent to relay (shared-layer §4.4).
6. An agent may still record a plain balance check on its own when the ledger already agrees (`reconcile_propose_check`, then `changes_apply`), as any change.

**What the agent cannot do:** open an account the user did not ask for (INV-15), stage into the window's reconciliation (J-D1), write a failing balance check (`check: anyway`, window only; ADR-0076) or apply a plan another caller proposed (S0286), read documents (`documents.read` is window only), or apply before U2-11 on a real ledger.

### Finance meaning
Every number is exact `Decimal` per commodity, in units, never converted in this vertical (INV-02). One example ledger runs through: a EUR checking and savings account, a EUR card, some cash, a brokerage account with US shares, and the usual categories. Oracles: `bean-query` on the corpus and the demo ledger, Beancount's own `balance` verdicts (the mirror's `balance_assertions`), and v0.3 on copies where it agrees (V 3.2, 3.5); hand-checked fixtures for the reconciliation.

1. **Balance at a date (Assets, Liabilities, Equity).** The sum of every posting to the account (and its sub-accounts) dated **on or before** the as-of date, per commodity. The period control's end is the as-of date; "All" and "Year to date" end today. *Example:* Checking had 5,000.00 at the end of 31 October; salary +3,200.00, rent −1,200.00, bakery −38.00, two Market Hall −30.00, coffee −22.00 and a pending gym −45.00 in November: **6,835.00 EUR** at the end of 30 November. Oracle: `bean-query "SELECT sum(units(position)) WHERE account ~ '^Assets:Bank:Checking(:|$)' AND date <= 2026-11-30"`.
2. **Totals over a period (Income, Expenses).** The sum of the period's postings, not a balance: "what did I spend on groceries this year". Beancount's signs: income is negative (money comes *from* Income), expenses positive; the section header says it in words ("Earned 38,400.00 EUR"). *Example:* Year to date, `Expenses:Groceries` 4,310.20 EUR; `Income:Salary` −38,400.00 EUR. Equity is a balance (fix S.1; **[L3-06]**; L3 Q6's synthesized earnings line is superseded by Q22, "Leave it out"): `Equity:Opening-Balances` reads −2,000.00 at any date after the opening, never 0 because "nothing happened this year".
3. **Roll-up.** A parent's figure is its own postings plus all its descendants', per commodity; the expanded tree shows "(own lines)" when the parent has postings of its own. This is how Beancount's balance check on a parent counts. *Example:* `Assets:Bank` = Checking 6,992.00 + Savings 10,000.00 = 16,992.00 EUR; 5.00 of interest posted to `Assets:Bank` itself makes it 16,997.00 with "(own lines) 5.00".
4. **Pending part.** Lines flagged `!` count in the balance, as Beancount counts them and as its balance check does; the Balance cell shows "6,835.00 · −45.00 pending" and the details panel writes out the cleared balance, "cleared 6,880.00" (**[D10]**), the figure a statement printed before the payment cleared shows. "Pending" here means a `!` line (Transactions' "! Pending"); ADR-0026's narrower derived meaning (an `auth`-only `import-key`) is a subset of it.
5. **Units, not value.** A brokerage account shows "40.00 USD · 10 VTI", never "2,340.00 USD"; a lot at cost shows its units, never its cost (Beancount's checks count units). Value and net worth are Investments'.
6. **Where you stand** (per currency, at the as-of date): **What you have** = the sum of Assets balances in that currency; **What you owe** = minus the sum of Liabilities balances, shown positive with the words; **Net, without investments** = have − owe (**[D17]**: not net worth). Equity, Income and Expenses are not in it; securities are listed by units on their own line. *Example:* Assets 17,042.00 EUR (Checking 6,992.00, Savings 10,000.00, Cash 50.00); Liabilities −1,212.65 EUR: "EUR · What you have 17,042.00 · What you owe 1,212.65 · Net 15,829.35". An overdrawn account lowers "have" (it is still an asset with a negative balance); a card in credit lowers "owe".
7. **Reconciled through.** (**[review §4, D18]** A check fed by a `pad` passes by construction, so it says "Reconciled through 2026-11-30 (difference filled automatically)", with help "A later change before this date will not show up as a difference"; shared-layer §3.4's stated limit. **[T28]** An opening balance written as `pad` plus a check (the demo ledger, an older ledger) reads the same way at its open date: it was a typed figure, not a statement, and the words say it was filled. The column shows the status as of the period's end: with a past period it reads the newest check passing at that date, and its help says so.) A `balance` check states the balance at the **start** of its day, so the check dated 2026-12-01 confirms the balance at the end of 2026-11-30. **Reconciled through 2026-11-30** means the newest passing check of that account and currency is dated 2026-12-01: every line dated up to 30 November agrees with the bank. A failing check older than the newest passing one does not change the date (it is listed in red in the panel); a failing check newer than it is shown first ("Check at the end of 2026-11-30 fails: off by…", **[JA-7]**) with the older date after it. Finzytrack always says "at the end of 30 November" and writes the next day itself (ADR-0028). "23 lines since" counts the lines dated after the reconciled-through day. Oracle: the mirror's `balance_assertions.passed` per directive.
8. **Off by.** Statement (or check) balance minus the ledger's, at the end of the day, said in words with its currency, never a signed number (conventions §3, A-J18): "off by 60.00 EUR, the ledger has less" (the ledger is 60.00 short). **[T7] "Agrees" is exactly Beancount's verdict:** the check's own `tolerance` when written, else `2 × tolerance_multiplier × 10^(−decimals)` of the written amount (the ledger's `option "tolerance_multiplier"`, default 0.5, so one unit of the last written decimal), and 0 for an amount written with no decimals; one pure function, `balance_tolerance`, mirrors Beancount's `get_balance_tolerance` and is used by every "agrees" here (the check dialog, the arithmetic, the agreement series, the history search). **[L3-05, L3-09] The scale of a check is never looser than the currency's.** So `6992.5` tolerates 0.1 where `6992.50` tolerates 0.01. Every check Finzytrack writes (the dialog, Reconcile, an agent's) carries **at least the currency's precision**: the ledger's common display scale for that commodity (its `dcontext`), else the ISO 4217 minor units, else 2. Trailing zeros are added and nothing is ever rounded: a closing read from an XLS cell as the float `6992.5`, an agent's `6992.5` or OFX's `LEDGERBAL` is written `6992.50`; a user who typed more decimals keeps them (`6992.505` stays). The agreement series, the history search and every "agrees" use that same scale, never the scale of a number read from a file. Must-not-pass: an XLS closing of 6,992.50 written `6992.5`; a 0.08 difference at two decimals shown as "agrees"; a 0.008 difference at two decimals shown as "off by" (Beancount passes it, **[T7]**); a typed `6992.505` rounded; an integer amount given a non-zero tolerance. *Card example* (**[D1]** on Liabilities every figure and difference uses owe words; **[JA-1]** the ledger is always the subject and the difference is statement minus ledger, as conventions §3 now says: Assets "off by 60.00 EUR, the ledger has less" / "more"; Liabilities "off by 60.00 EUR, your ledger says you owe less" / "more"): the card statement prints "New balance 1,212.65"; you enter 1,212.65 with "you owe"; the ledger has `Liabilities:Card` at −1,152.65: "off by 60.00 EUR, your ledger says you owe less". **[JA-19]** In a sentence or a status a card's balance is the signed figure with the words, "−1,212.65 (you owe 1,212.65)"; a table cell stays signed with the words in its accessible name; the arithmetic bar, a sentence, keeps words only. The check written is `2026-12-01 balance Liabilities:Card -1212.65 EUR`.
9. **Where they last agreed** (IC3). For each statement day that has a stated closing balance S(d) (a running Balance column, or the closing): the ledger's L(d) = the balance at the end of d (definition 1); they agree when S(d) − L(d) is within Beancount's tolerance for S(d) written at the currency's scale (definition 8, **[T7]**). **[D9]** "Agrees up to the end of D0" names the last day before the first **lasting** difference; timing days before it are counted, not named as the break. *Example (the reconciliation below):* end of 11-03: statement 8,200.00, ledger 8,200.00, agree; end of 11-05: 7,000.00 and 7,000.00, agree; end of 11-08: 6,984.00 and 6,962.00: off by 22.00, the ledger has less. "Your ledger agrees with the statement up to the end of 2026-11-07." Days with no line on the statement carry the previous day's figure. A day that differs and a later day that agrees again with no fix between is "timing" (the same line booked a day apart on each side).
10. **The reconciliation's arithmetic.** Statement closing − ledger balance at the end of the statement's last day = the difference; each finding's fix explains a part (a line to add explains its own amount; a corrected amount the statement's minus yours; a deleted line minus its amount; a line moved past the end, or to another account, minus its amount; **[D5]** a part is shown without a sign as "explains" when it narrows the gap and "widens the gap by" when it does not); **still unexplained** = difference − the parts you chose; after the save the ledger has ledger + parts. *Worked example* (Checking, EUR; last passing check 2026-11-01 for 5,000.00; November statement with a running balance, closing **6,992.00** at the end of 2026-11-30):

    | Statement | Ledger | Finding | Explains |
    |---|---|---|---|
    | 11-03 Salary +3,200.00 | 11-03 Salary +3,200.00 | matched | |
    | 11-05 Rent −1,200.00 | 11-05 Rent −1,200.00 | matched | |
    | 11-08 Corner Bakery −16.00 | 11-08 Corner Bakery −38.00 | amount differs: correct to −16.00 | +22.00 |
    | 11-14 Market Hall −30.00 | 11-14 Market Hall −30.00 (twice) | one matched, one in your ledger only: delete the second | +30.00 |
    | 11-20 Refund Online Shop +60.00 | — | on the statement only: add (category from "Last 3 times") | +60.00 |
    | 11-27 Coffee −22.00 | 11-27 Coffee −22.00 | matched | |
    | — | 11-29 Gym −45.00 `!` | pending, in your ledger only: the bank took it on 2026-12-02: move it there (`txn-date: 2026-11-29` kept) | +45.00 |

    Ledger at the end of 11-30: 6,835.00. Difference: 6,992.00 − 6,835.00 = **157.00, the ledger has less**. Explained 22.00 + 30.00 + 60.00 + 45.00 = 157.00; unexplained 0.00. After saving, the ledger has 6,992.00 and the save writes `2026-12-01 balance Assets:Bank:Checking 6992.00 EUR`. The gym line, now dated 2026-12-02 and still `!`, falls after the end, so it no longer blocks the check (ADR-0028's pending rule).
    **[Q2, D20] The same example with the gym line marked "Wait for the bank"** instead of moved: the three other fixes explain 112.00; the gym's 45.00 explains nothing. The bar says "Every other difference is explained · 1 line still pending: −45.00 · not marked reconciled". Saving writes the three fixes and the gym's `!`, no check, and ends the reconciliation; the account stays "Reconciled through 2026-10-31 · 1 line waits for the bank". December's statement shows the gym on 2026-12-02: December's reconciliation lists it in group 1 ("On the statement on 2026-12-02: mark it cleared and move it to that date"), and December's check, at the end of 2026-12-31, covers November too.
11. **The paper path's figures** (**[D15]** the same table and bar). Every ledger line in the window starts in group 4; "On the statement" (⌥Y) moves it to Matched; **On the statement so far** = the last agreed balance + the lines marked; the bar's difference and "still unexplained" are definition 10's. *Example:* last agreed 5,000.00; salary +3,200.00 and rent −1,200.00 marked: so far 7,000.00; statement 6,984.00 (a statement ending 11-08); the bakery at −38.00 is the one unmarked line, and the statement shows −16.00: "Correct the amount" (Enter's menu, the amount typed) explains 22.00, then marking it gives 6,984.00, still unexplained 0.00.
12. **Write-off** (Q4; **[D19]** adjustment only). What is left unexplained after every finding is decided. Writing it off adds exactly that amount between the account and an account you pick, so the books agree with the bank and the gap is a line you can see and find. *Example:* 0.37 EUR left: `Assets:Bank:Checking −0.37 EUR / Expenses:Bank-Fees +0.37 EUR` dated the statement's last day (the second account your choice, INV-15). Reconcile offers no `pad` (owner, Q4 revisited: "Adjustment only (Recommended)"), since a padded check passes for ever and hides later changes; `pad` stays in Add balance check.
13. **Starting balance** (Q7). An explicit opening transaction on the open date: `Liabilities:Card:HDFC −250.00 EUR / Equity:Opening-Balances +250.00 EUR` for a card that starts with 250.00 owed. Equity is the counterweight that makes a starting balance balance; it is not a figure you act on.
14. **Holding accounts.** `Assets:Transfer` (named by you, never by Finzytrack) shows a non-zero balance while a transfer is between two statements and 0.00 once both sides are in; drawn like any balance, never coloured (conventions §2).
15. **[Q22] Why the five roots do not add to zero** (owner: "Leave it out"; no computed line). In double entry every transaction sums to zero, so all accounts together always sum to zero; but Income and Expenses keep everything since the books began, and Beancount moves their net into Equity only inside its reports (Fava's "Net profit"). So Assets + Liabilities + Equity on this page equals minus the all-time net of Income and Expenses, not zero. The help text says this in one sentence: "The totals do not add to zero: your income and expenses since the ledger began stay under Income and Expenses; reports move them into Equity, this page does not." With a period shorter than all time, Income and Expenses show only the period, so the roots add up even less; the same help says so.
16. **[Q1] The history search.** A candidate is a day d with L(d) equal to the amount within Beancount's tolerance for the amount written at the currency's scale (definition 8, **[T7, D9]**: a prefilled `5000` is compared as `5000.00`, never at scale 0) (definition 1's balance, with sub-accounts, in that commodity); a run of days with no line between is one candidate. *Example:* the statement opens with 5,000.00; the ledger had 5,000.00 at the end of 2026-10-29, 10-30 and 10-31 (no lines on those days) and also at the end of 2026-06-30: two candidates, "2026-10-29 to 2026-10-31" and "2026-06-30"; you choose the first. Oracle: `bean-query`'s balance at each day's end on the fixture.

### Out of scope
- **Converting currencies, net worth in one currency, market value, lots, cost basis, gains, prices, broker and fund reconciliation** (ADR-0032): Investments. The strip and the tree are per currency, in units (Q9). An investment account's row offers "Show in Investments" (**[JA-30]**) once that lane exists.
- **Charts, trends, budgets as figures, net worth over time:** Dashboards (lane B, recipes). The details panel shows the budget in effect and links to Budgets.
- **A separate "reconciled" mark stored per line:** the balance check is the record (ADR-0028, "A separate reconciliation store" rejected); Transactions derives the mark.
- **Year-end closing entries:** Beancount closes the books per report; writing closing transactions would fight every other tool.
- **Account templates, a chart-of-accounts wizard, a hard-coded account name:** INV-15 and the owner's rule; a new workspace starts from the user's ledger or the demo.
- **Bank connections, scheduled downloads, scheduled reconciliation:** none in the product.
- **Hiding an open account without closing it** (Q19, recommended no).
- **Recording the balance at Import's Save:** deferred by the owner (BL-0486); the reconcile flow records it.
- **Stamping matched lines with the statement's reference** (ADR-0028's "optionally"): with Import's BL-0487 (Q18).
- **Reconciling a security's units against a broker:** Investments (ADR-0032); a balance check on units can be added by hand here.
- **Reconciliation from Transactions or Import:** settled (ADR-0028 amendment); Import may link here (Q14).

---

## Part B: how it is built

Written 2026-12-11 against `next` at 9b2a0004 and `origin/lane/import` (a9c5c5fa when first written; **[T-note]** a966f53c when the technical review read it: S0289 and S0290 changed I1's files since, and nothing here depends on their insides), after reading `shared-layer.md` §2-§4 and §7, `conventions.md`, the intent table's `account.*`, `balance.*`, `doc.account-*` and `recon.proceed` rows, `A-transactions.md` B.2, `A-import.md` B.1-B.8, `S-U2-changes-activity.md`, and the code cited below. **Revised after the technical review** (T1-T36; owner: "Apply all (Recommended)", "Inside Import (Recommended)", "Save, no waiting (Recommended)").

### B.1 What exists and what is missing

**Built (do not design again):**

| Part | Where | Notes |
|---|---|---|
| `accounts.list`: declared accounts with kind (ADR-0024), open and close dates, and the parents no `open` names (`declared: false`) | `backend/src/app/accounts/operations.py:60-110` (S0231, S0243) | the tree's catalog; paged (`limit` is a page size) |
| Transactions' account filter with `account_match: exact \| subtree` | `backend/src/app/transactions/operations.py:88-89`; `transactions.totals` `:348` | the drill-through (S.12) and the uncategorised count (**[T20]**) |
| The mirror's `accounts` (`currencies_json`, `booking`, `metadata_json`; earliest `open`, latest `close` date, no `id`, no close metadata), `balance_assertions` (`passed`, `diff_*`, `tolerance`, `pad_date`, `pad_source_account`), `pad_directives`, `notes`, `documents`, `account_balances` (all-time), `commodities` (`is_currency`), `ledger_options` (JSON values) | `design/specs/mirror/surface.toml` (`balance_assertions` at :713); `engine/.../mirror/core/rows.py:416-441` (accounts), `option_rows` | **[T14, T35]** corrected: `accounts` has no ordinal id |
| `passed_assertions`, `in_subtree`, `account_kinds`, `known_accounts`; the guard's assertion identity `Assertion(date, account, amount, commodity)` | `backend/src/app/mirror/listing.py:580-656`; `backend/src/app/ops/guard.py:70` | **[T15]** a balance check target maps to the guard's tuple (B.2) |
| `changes.apply`, the trail (record bound `MAX_RECORD_BYTES` 32 MiB, `trail.py:141`), `changes.propose_undo`, Undo, ChangeView, ProposalReview, `useProposal`, Activity with the account filter | shared-layer §2.4, §3; S-U2 | |
| The promotion guard: `PROMOTED = {txn.add, data.undo}`; a plan has exactly one mutator | `backend/src/app/workspaces/writes.py:121, 280-282` | **[T3]** every write here is one mutator per plan |
| Intent rows `account.*`, `balance.*`, `doc.account-*` (decided); `recon.proceed` (draft) | `design/specs/write-path/intent-table.toml:116-340, 472-487` | amended in B.4 |
| DataTable, row and cell mode; AccountCombobox; FilterBar, PeriodControl, `useFilters`; MoneyText (it still colours by sign, `MoneyText.vue:21`), `format.ts` | `frontend/src/components/app/table/DataTable.vue:171` | no tree rows yet; **[T23]** the neutral tone is UI1c's |

**On `lane/import`:** only slice I1 is built (the tabular reader, buckets, the rule model). The session store (I4), `parse_file` (I4b), the XLS and OFX readers (I2, I3), the rules read and auto-match (I11), the matcher (I5), `stage_rows` (I6), the commit producer (I7), the categorizer (I9a) and the page (I10) are designed, not built. **[T13]** Every Reconcile path needs I4's session store, the paper path included; the file and agent paths also need I2, I3, I4b, I5, I6, I9 and I11 (**[T32]**).

**On `next`, designed in A-transactions and not built:** the as-written posting columns (TS1), the transaction builder and `txn.batch` with whole-entry edits (TS2-TS4), the draft model and the SaveBar (TS17, TS18), the copy-file step (TS27, TS28), **the running balance `balance_after` (TS32), which this design reads instead of building caches of its own** (**[T15, T24]**), the grid's import mode and the `DraftStore` port (TS37).

**Missing, built here:** the reconcile operations, **inside the `importing/` slice** (owner: "Inside Import (Recommended)"; ADR-0028's "reconcile mode of the import pipeline"; ARCHITECTURE.md:289 and :1306 already place "matcher, reconcile" there; **[T12]**: no `statements/` package, no move of Import's files); `accounts.get`, `accounts.balances`, `accounts.usage` and the account proposes in `accounts/`; the engine producers `account_*`, `balance_*` and `recon_*`; the matcher's leftover pass and the agreement series (`importing/core/`); mirror columns (AC1a); the DataTable's tree rows (shared); `features/accounts/` and `features/reconcile/`; the Proposal's rows for entries that are not transactions (BL-0475); the append core (**[T4]**, **[JB-4]**).

**Ownership** (**[T23]**; shared-layer §7.1 amended in the joint review): lane A owns `accounts/`, `importing/` (now with `reconcile.*`), `ledger/producers/{account_*,balance_*,recon_*}.py` and `features/{accounts,reconcile}/`. **Shared, integrator** parts, each its own slice or the integrator's step of one: the mirror columns (AC1a), the protocol's `entries.kind` and the trail format bump (AC8), the kernel's reconcile family count (RC2a), the `agent_reconcile` refusal in `changes.apply` (added to BL-0499, RC4c; dropped 2026-12-12 by ADR-0076, BL-0499 removed), the DataTable's tree rows (UI0a, UI0b), and the `balance_*` producers and `features/reconcile/` added to §7.1's table (**[JB-22]**). MoneyText's neutral tone is Transactions' TS12, which UI1c uses (**[JB-12]**); the append core (RC4b) is a lane-A producer.

### B.2 Operations (data and routes)
`accounts.*` in `backend/src/app/accounts/operations.py`; `reconcile.*` in `backend/src/app/importing/operations.py` (**[T12]**), sharing Import's matcher, readers, statement check and session store as its own use cases, not across slices. The Accounts page reads `reconcile.status` through the registry, as every client does. Every text from the ledger or a statement is `UntrustedText`. **No operation has a row, size or count cap** (owner's rule); pages are page sizes, **[Q4 of the technical review]** including `accounts.get`'s lists (the safe default: paged, so an account with years of checks or documents costs one page). Every stage call carries `request_id` and answers `session_revision` (shared-layer §2.8).

**References.** A transaction is `{id, content_hash}` (conventions §4). A directive that is not a transaction (an `open`, a `close`, a `balance`, a `pad`, a `note`, a `document`) is `{kind, account, date, key_digest}` (`entry_keys.digest` of the directive as parsed); a balance check's target also carries the guard's tuple `(date, account, amount, commodity)` so `breaks_reconciled` and the target name the same check (**[T15]**). Conventions §4 gains this entry (**[T30]**). **[T11; JB-10]** A rename changes the `content_hash` and fallback id of transactions whose hash includes a renamed source account, so a kept draft resolves them "not found" (a stated limit: the rename's preview advises when this computer holds unsaved work naming the account; there is no remap).

**Mirror additions (AC1a, engine and backend, Full on the mirror surface; [T14]):** `key_digest` on `balance_assertions`, `pad_directives`, `notes`, `documents`; `open_key_digest`, `close_key_digest` and the `close` entry's metadata (its `reason`, INV-21) on `accounts`; a `commodities.display_precision` from the engine's `dcontext` (**[L3-08]**; the backend never loads the ledger); a typed `tolerance_multiplier` on the ledger profile (**[T7]**); a `source: ledger | folder` mark on documents. **[JB-16]** "Made by Beancount" is derived, not a column: a posting with a NULL `source_posting_index` (TS1) or an entry with no `key_digest` (padding, a plugin's entry, as the mirror already answers). Each changes `surface.toml`, the DDL snapshot, the checksums and `EXPORT_VERSION`, in shared-layer §7.2's mirror order **TS1, BL-0122 (with this design's indexes), TS32, AC1a** (**[JB-11]**). **[JB-5; joint Q2]** The running balance per (ancestor account, commodity, posting), with a cleared running sum, and its indexes on `(account, commodity, date)` and `(account, commodity, units)` are TS32's (Transactions owns them); this design reads them.

**Queries**

| Operation | Input | Output | Errors |
|---|---|---|---|
| `accounts.list` (built; **[T20]** additive, version 1) | unchanged, plus `text?` (matches the name and the bank-id values) | each row also answers `currencies` (or null: any), `last_line` (date), `bank_ids` (`account_number`, `ofx-bank-id`, as found) | unchanged |
| `accounts.get` | `{account, cursor?}` | `{name, kind, declared, open: {date, currencies \| null, booking \| null, meta (typed, as found, ADR-0026), key_digest} \| null, close: {date, reason?, key_digest} \| null, counts: {lines, transactions, first, last}, checks: Page[{target, day_end, commodity, amount, tolerance (as Beancount computes it, T7), passes, off_by?, sense?, by_pad, pad?, broken_by? (from `changes.list`, **[JB-21]**)}], notes: Page, documents: Page[{target, date, path, source: ledger \| folder, state}], recognised: [{key, spellings, label, type, applies}]}` | `ACCOUNT_UNKNOWN`, `MIRROR_UNAVAILABLE`, `CURSOR_STALE` |
| `accounts.balances` (**Full: money**) | `{as_of, period_from?, cursor?}` | paged in `accounts.list`'s order: per account and commodity `{units, pending_units, cleared_units, own_units?}` (Assets, Liabilities, Equity: postings ≤ `as_of`; Income, Expenses: `period_from` ≤ date ≤ `as_of`; **[T35]** the kinds spelled out); per root and commodity the total; `stand: [{currency, have, owe, net}]`, `also_held`; `precision: {commodity: digits}`; `document_count`; `uncategorised_lines` (the Settings slot's count, **[T20]**); `ledger_version` | `MIRROR_UNAVAILABLE`, `CURSOR_STALE` |
| `accounts.usage` | `{account}` | all-time: `{lines, transactions, first, last, sub_accounts, checks, pads_own, pads_as_source, notes, documents (ledger / folder counted apart, [L-I3]), budgets, values_naming_it, other_accounts_affected_if_deleted, checks_failing_if_deleted, open_reconciliation?}` | `ACCOUNT_UNKNOWN` |
| `reconcile.status` (**Full: money**; **[T8]** a query with no effect; **[JB-6]** the reconciled-through mark only: Transactions' one-account list serves its own balance-check rows from the mirror's `passed`, and `tolerance.py` is for statement comparisons only, so one check never shows two verdicts) | `{accounts?, subtree?, as_of?}` (checks dated after `as_of + 1` ignored) | per account and commodity `{reconciled_through?, through_check?: {target, amount, by_pad}, newest_failing?: {target, expected, actual, off_by, sense}, lines_since, pending_after_through: count, in_progress?: {session_id, owner, started, revision}}`; **`in_progress` lists the caller's own reconciliations only**, the window also seeing agents' (as `sessions.list`; §2.8: another caller's id is never told); the attention counts; `ledger_version` | `MIRROR_UNAVAILABLE` |
| `reconcile.find_gaps` (task-level; **Full: money**; shared-layer §2.7 updated, **[T30]**) | `{session_id, cursor?}` | `{account, commodity, statement: {from, to, opening?, closing, closing_source, confirmed, failed_check, breaks_acknowledged}, ledger_balance, difference: {amount, sense}, agreement: {through?, by, timing_days, start_differs?, days}, findings: {pending, amount_differs, missing_in_ledger, missing_on_statement, crosses_end, generated, matched_count}, matched: Page, explained, residual, overshoot?, check_offered \| null, why_not?: pending \| day_not_over \| residual \| closing_unconfirmed \| statement_check \| closed_account, stale_decisions}` | `SESSION_UNKNOWN`, `CURSOR_STALE`, `MIRROR_UNAVAILABLE` |
| `reconcile.find_agreement` (**Full: money**; **[T15]** an indexed query over TS32's `balance_after`) | `{account, commodity, amount, before?, cursor?}` | candidate runs `{from, to, lines_after_until_before}`, newest first; candidates only | `ACCOUNT_UNKNOWN`, `CURSOR_STALE`, `MIRROR_UNAVAILABLE` |
| `reconcile.sessions.list`, `reconcile.sessions.get` | `{}` / `{session_id}` | the caller's own reconciliations; the window also gets agents', read-only (J-D1) | `SESSION_UNKNOWN` |

**Proposes** (each one plan with **one mutator**, **[T3]**; `changes.apply` saves it; each takes `reason?`)

| Operation | Input | Mutator | Errors (new codes in bold) |
|---|---|---|---|
| `accounts.propose_open` | `{name, date, currencies?, booking?, meta?, opening?: {amount, against}}` (**[D19 spirit; Q7]** the opening is a transaction; a `pad` opening is made with Add balance check) | `account.create` (amended, B.4) | **`ACCOUNT_EXISTS`**, `ACCOUNT_UNKNOWN`, `VALIDATION_FAILED` (with the located part, **[L3-04]**), `ACCOUNT_META_CONFLICT {key, why: taken_by, account}`, `WORKSPACE_NOT_READY`, `PLAN_QUOTA`. **[T21]** The server's open-date advice counts ledger lines only; the window computes the earliest date of its own kept draft and import lines and sends it as `date` (FR3) |
| `accounts.propose_edit` | `{account, base, set_meta?, remove_meta?, overwrite?: bool (default false), currencies?, open_date?, close_date?, booking?}` (**[T34]** no-overwrite is the default, so Import's I14 call `{account, set_meta}` never overwrites; the window's Edit form sends `overwrite: true` for keys the user changed) | `account.edit` (`inv.booking-method` for a booking change on an account with sales) | `ACCOUNT_UNKNOWN`, `TARGET_CHANGED`, **`ACCOUNT_META_CONFLICT {key, why: holds_other \| taken_by, account?}`** (**[T34]** "another account has this OFX id" is a detail of the one code; **[technical Q1]** checked only when the edit sets or changes a bank id, so a legacy ledger whose two accounts already share an id can still edit every other field), `IDENTITY_KEY`, **`BOOKING_NEEDS_PREVIEW`** |
| `accounts.propose_rename` | `{account, new_name}` | `account.rename` | `ACCOUNT_EXISTS {use: merge}`, `VALIDATION_FAILED`, `TARGET_NOT_EDITABLE {why: encrypted}` (**[T6]** entries Beancount makes from sources, padding and folder documents, are not refused: they regenerate), `ACCOUNT_UNKNOWN`; advice: an open reconciliation of the account (**[T11]**), folder documents that stay |
| `accounts.propose_merge` | `{account, into, confirm_booking?, also_allow?: [commodity], also_open_from?: date}` | `account.merge` (amended: the target's `open` currency list and date changed in the same plan, **[T3, T17]**) | **`ACCOUNT_HAS_SUBACCOUNTS`**, `ACCOUNT_UNKNOWN`, **`BOOKING_DIFFERS`** (consent), **`SAME_ACCOUNT`**; lines in a currency the target does not allow, or dated before it opens, are **advice** when not covered by `also_allow` / `also_open_from` (**[T17]**, FR5 settled: "falling back to advice") |
| `accounts.propose_delete` | `{account, lines: {move_to, also_allow?, also_open_from?} \| "delete"}` | `account.delete-reassign` / `account.delete-with-transactions` | `ACCOUNT_HAS_SUBACCOUNTS`, **`CHOICE_REQUIRED`**, `ACCOUNT_UNKNOWN`, `BOOKING_DIFFERS`; the move's advice as merge |
| `accounts.propose_close` | `{account, date, reason?}` | `account.close` | `ACCOUNT_UNKNOWN`; advice as warnings |
| `accounts.propose_reopen` | `{account}` | `account.reopen` | **`ACCOUNT_NOT_CLOSED`**; **[T3]** an account with several `close` lines has them all removed (the intent row amended; the review lists each) |
| `accounts.propose_note`, `accounts.propose_note_delete` | `{account, date, text}` / `{target}` | new `account.note-add`, `account.note-delete` | `ACCOUNT_UNKNOWN`, `TARGET_CHANGED` |
| `accounts.propose_attach`, `accounts.propose_detach` | `{account, path, date?}` / `{target}` (**[JB-8]** an agent's attach carries `attach_by_agent`, a flag in Activity since ADR-0076 (the agent applies it); a ledger's first attachment carries `first_attachment` and composes `doc.documents-option`, as `txn.batch` does) | `doc.account-attach` (TS28's copy step; **[JB-7]** the path stored relative to the folder of the file holding the directive; the name `documents/YYYY/YYYY-MM-DD-<account-last-segment>-statement-<hash8>.<ext>`, never an account-named folder, so Beancount's folder scan adds no second entry) / `doc.account-detach` | `FILE_UNREADABLE {why}`, `DOCUMENTS_OUTSIDE_FOLDER`, `TARGET_CHANGED`, **`DOCUMENT_FROM_FOLDER`** (detach of a folder document, **[L-I3]**) |
| `reconcile.propose_check` | `{account, day_end, amounts: [{number, commodity}], pad_from?}` | `balance.add` (amended: one `balance` per listed commodity, **[T3]**) | `ACCOUNT_UNKNOWN`; warnings as before |
| `reconcile.propose_check_edit`, `reconcile.propose_check_delete` | `{target, set?, pad?}` / `{target, with_pad}` | `balance.edit` / `balance.delete` | `TARGET_CHANGED`, `TARGET_AMBIGUOUS` |
| `reconcile.propose_fix` (task-level) | `{session_id, expected_revision, check: when_agrees \| anyway \| none, attach_statement?: bool}` (**[D14]** offered in the window, unticked; **[JB-8]** an agent may ask for it like Transactions' agent attach: the plan carries `attach_by_agent`, a flag; **ADR-0076** an agent applies its reconcile plan itself, and `anyway` is refused to an agent, `CHECK_NOT_OFFERED {why: agent}`) | `recon.proceed` (amended, B.4) | `SESSION_UNKNOWN`, `SESSION_STALE`, `DRAFTS_INCOMPLETE {draft_ids}`, **`DECISION_INCOMPLETE {finding, why: posting_needed \| amount_needed}`** (**[T2]**; postings named by `source_posting_index`, never booked order or `posting_id`, **[JB-1]**), **`DECISIONS_STALE {findings}`**, **`CHECK_NOT_OFFERED {why}`**, `TARGET_CHANGED`, `ACCOUNT_UNKNOWN`, `WORKSPACE_NOT_READY`, `PLAN_QUOTA` |

The Proposal of `propose_fix` adds the plan-native counts `{added, changed, deleted}` and `check \| null` (**[JA-17]**: the toast's words, B-J2; the finding kinds stay the arithmetic bar's), and `review_reasons` with payloads (**[JB-9]**): `agent_reconcile {read_by_agent: bool}` (it replaces `agent_read` on a reconcile plan), `write_off {amount, account}`, `first_attachment {}` and `attach_by_agent {paths}` (**[JB-8]**), and on account structure proposes `account_structure {kind: rename | merge | delete}`. `failing_check` (T29) and `deletes` (**[JA-12, JB-9]**) are dropped. **[Joint Q3]** shared-layer §2.4 lists the whole set; its declared subset that refused an agent's apply (`agent_read`, `agent_reconcile`, `attach_by_agent`) is **dropped by ADR-0076** (owner, 2026-12-12): on an agent's plan every reason is a flag, and BL-0499 is closed; the reasons are recorded with the change by TS6's record change. With `when_agrees` and lines marked "Wait for the bank" (`!` on or before the end), the plan saves the fixes without a check and the session **ends** on Saved (**[D20]**, owner: "Save, no waiting"). Account structure proposes carry `account_structure`; the rest save at once unless the Proposal has warnings.

**Stage** (the reconcile family of Import's session store; shared-layer §2.8)

| Operation | Input | Output | Errors |
|---|---|---|---|
| `reconcile.statement.stage` | `{request_id, session_id?, account, commodity?, source: {path, rule?} \| {rows, sign, date_order, statement?} \| {paper: {day_start?, day_end, closing, opening?}}, period?: {from, to}, closing_confirmed?: {day_end, amount}, statement_breaks_acknowledged?: true}` (**[D2]** the period is editable; **[T2]** the statement-check acknowledgement; **[D13]** one source per reconciliation: a second `path` replaces the first, never appends; agent `rows` batches append to the one source) | `{session_id, session_revision, source, statement}` | `FILE_UNREADABLE {why}`, `RULE_NONE_FITS`, `RULE_SEVERAL_FIT`, `SIGN_CONTRADICTS_BALANCE`, `ANCHOR_NOT_OPEN {account, dates}` (**[T34]**), `ACCOUNT_UNKNOWN`, **`ACCOUNT_NOT_RECONCILABLE {why: kind \| closed}`** (**[T27]**), **`COMMODITY_NEEDED`**, **`RECONCILE_IN_PROGRESS {session_id}`**, **`RECONCILE_SESSIONS_FULL`**, `SESSION_UNKNOWN` |
| `reconcile.decisions.update` | `{request_id, session_id, expected_revision, decisions: [{finding_id, choice: take \| untake \| delete \| keep \| wait_for_bank \| move {date} \| move_account {account} \| correct {amount, source_posting_index?} \| settle \| statement_date \| pair {target} \| unpair \| on_statement \| off_statement, source_posting_index?}], write_off?: {account} \| null, start_from?: {day_end, by: search}}` (**[T2]** `move_account`, `correct`; **[D11]** `keep` and `wait_for_bank` renamed; **[D19]** the write-off is an adjustment line only; **[D15]** `on_statement` is the paper path's mark) | `{changed, arithmetic: {explained, residual, overshoot?, after}, session_revision}` | `SESSION_UNKNOWN`, `SESSION_STALE`, **`FINDING_UNKNOWN`**, **`CHOICE_NOT_OFFERED {finding, choice}`** (for example `correct` on a cost posting, **[L3-02]**), `ACCOUNT_UNKNOWN` |
| `reconcile.drafts.update`, `reconcile.drafts.fill_suggestions`, `reconcile.add_blank` | as Import's, same use cases in the same slice | as Import's | as Import's |
| `reconcile.sessions.take_over` (window only) | `{request_id, session_id}` | the session, now the window's | `SESSION_UNKNOWN`, `SESSION_TAKE_OVER_REFUSED {why}` |
| `reconcile.sessions.discard` | `{request_id, session_id}` | `{}` | `SESSION_HELD` |

**Bank ids** (**[JA-13]**, owner: "Several ids allowed"): `ofx-bank-id` holds a set of ids (ADR-0026 amendment proposed in Reviews); `accounts.propose_edit` takes `add_bank_ids?` and `remove_bank_ids?`; `ACCOUNT_META_CONFLICT {key, why: holds_other}` stays for single-valued keys (`account_number`) only, and `taken_by` refuses an id another account holds. **[JB-14]** `base` stays required; Import's I14 reads `accounts.get`'s `open.key_digest` and sends it, and depends on AC3. **[JB-29]** `TARGET_NOT_EDITABLE {why, targets}` and `SESSION_TAKE_OVER_REFUSED {why: held | window_has_one_for_this_account}` take Transactions' and Import's shapes. **[JB-23]** `reconcile.statement.stage` on an existing session takes `expected_revision`. **[JA-9]** One statement shape for both stage families: `statement: {opening?, closing?, as_of?}`, the declared `sign` covering opening and closing as well as rows; a closing that agrees only with the opposite sign answers `SIGN_CONTRADICTS_BALANCE`. **[JA-29, JB-25]** Names: `reconcile.find_gaps` and `reconcile.status` keep the names ADR-0073 decision 1, roadmap A2 and shared-layer §2.7 give them; with `accounts.balances`, `accounts.usage` and `reconcile.find_agreement` they are declared departures under conventions §4's new "reads of one aspect" line.

**Window-only fields:** a statement line's `raw_line`, `RULE_NONE_FITS`'s `first_line` (Import's T15). **Agents** see every operation except `take_over`, and receive bank ids in `accounts.get` and `accounts.list` (**[L6 Q4]**, listed in AC3's docs). **[Joint Q1]** One reconciliation per account and commodity **across all callers**: the window and an agent never both hold one. A caller that is not the holder gets `RECONCILE_IN_PROGRESS {held_by: window | agent}` with no session id (§2.8: another caller's id is never told); the window may take an agent's over (J-D1). **[JB-26]** The AI count is 4 per client for this family, separate from its imports. **[Technical Q3]** An agent's prepared `recon.proceed` plan, not yet applied, is **dropped when the window takes the session over** (the window proposes afresh from the session, the agent's next apply of it answers the plan as gone, and dropping frees the agent's quota); untaken, it expires with the plan store's TTL. Since ADR-0076 the agent applies its own plan, so a take-over is the user's choice to finish what an agent left.

### B.3 The reconcile session, the matcher and the arithmetic

**Placement** (**[T12]**, owner: "Inside Import (Recommended)"): the pure cores (`match.py`, the leftover pass `pairs.py`, `agreement.py`, `arithmetic.py`, `tolerance.py`) live in `importing/core/`; the operations in `importing/operations.py`; the session store is Import's I4 with a second family. No package moves, no file of I1 moves.

**The session** (Import's store: `drafts.jsonl` immutable with `drafts.idx`, `edits.jsonl`, `session.json` atomic; read per call; no deletion by age), in `local/<key>/reconcile-sessions/<session_id>/` (ADR-0017). `session.json` holds the account, commodity, the statement's period and figures and their source, the source (path, sha256, rule), `breaks_acknowledged`, owner, revision, state, the ledger version of the last compare. The statement's lines are Import's Drafts; decisions are `edits.jsonl` lines keyed by finding id (a `draft_id`, a ledger target with its `key_digest`, or a pair). **[T16] Bounds:** the kernel declares the reconcile family's count: one reconciliation per account and commodity across all callers (**[joint Q1]**), each AI client 4, separate from its imports (**[JB-26]**); the queue map's entry is evicted when its session has no queued call and recreated per call, so it is bounded by calls in flight, not by sessions (**[JB-3]** Import's I4 adopts the same rule and takes the family as a parameter: folder, count key, statechart per family, fold keyed by edit target).

**The statechart** (**[T25]**, EP-17; one table with a test per row; **[D20]** no waiting state):

| From | Event | To |
|---|---|---|
| (none) | `statement.stage` | `reading` → `reviewing` (or `created` while choices are missing) |
| `reviewing` | a decision, a draft edit, a source change | `reviewing` (revision + 1) |
| `reviewing` | a newer ledger version at the owner's next call or open | `revalidating` → `reviewing` (stale decisions marked) |
| `reviewing` | `propose_fix` | `proposed` |
| `proposed` | any stage call | `reviewing` (the held plan dropped) |
| `proposed` | apply: Saved, with a check, or with lines waiting for the bank, or with all differences explained | `committed` → deleted |
| `proposed` | apply: Saved, the fixes only, still not agreeing (D7's partial save) | `reviewing` (the saved decisions folded away; `partial_saves` recorded for Discard's words) |
| `proposed` | apply: Not saved | `reviewing` |
| `proposed` | apply: Cannot tell | `proposed` (held; Discard refused `SESSION_HELD`) |
| any but held | `discard` | `discarded` → deleted |
| `reviewing` | the account renamed, merged or deleted (seen at revalidation) | `reviewing` with `account_gone` (Discard offered, propose refused `ACCOUNT_UNKNOWN`) (**[T11]**) |
| agent's session | `take_over` | the window's (the agent's held plan dropped, technical Q3) |
| `proposed` | the held plan is gone from the plan store (pushed out of the window's 4, or expired: `PLAN_UNKNOWN`, `PLAN_EXPIRED`) | `reviewing`, "Preview again" (**[JB-20]**; a row of the shared I4 statechart) |
| `reviewing` | a partial save's change undone elsewhere (seen at the owner's next call or refocus, `changes.get`) | `reviewing`, its decisions undecided again (**[JA-11]**) |

**[T33]** A committed session is deleted, so Undo of the save cannot reopen it (Part A, "Saving"). **[Technical Q2]** is moot with no waiting state.

**The ledger side** is read at each `find_gaps`, pinned per call: the postings of the account and its sub-accounts in the commodity dated from the statement's first day minus the narrow window to its last day plus it, **plus every `!` line of the account dated on or before the end** (group 1, including lines before the start), the newest passing check, and TS32's `balance_after` for day-ends (**[T15]**). Lines marked `generated` in the mirror (padding, plugin entries) are their own finding, "made by Beancount", with no fix (**[T6]**).

**Matching** (Import's matcher, then two passes of its own):
1. Import's matcher: exact by `import-key` or legacy key (wide window), possible by amount (narrow window), transfer counterpart (**[D12]** inherited, so a statement line that is the other half of a ledger transfer is left out by default); one to one. **[T5; JA-16; JB-18]** The thresholds are Import's own, defined by I5 with a mode parameter (import or reconcile): a pair Import would call a possible duplicate is matched here with the "Probably the same line" mark; `settle` is never taken by default on an amount-only match, and an untaken group-1 offer leaves both lines unmatched. **[JA-5]** A transfer counterpart is matched.
2. **The leftover pass** (`pairs.py`): unmatched statement lines and ledger lines, one to one: the same reference with another amount (`amount_differs`, proposed); same sign, dates inside the narrow window, payee alike (`amount_differs`, waiting). **[D3]** The user's `pair` and `unpair` decisions override both passes.
3. **Pending lines before the start** (`!`, dated before the statement's first day): paired with a statement line of the same amount dated on or after the line's own date, anywhere in this statement, ranked by payee likeness; a reference match is proposed, any other waits (**[T5]**).
4. **Classification** as Part A's groups; a matched pair straddling the end is `crosses_end`.

**The tolerance** (**[T7]**, `tolerance.py`, pure, **Full**): `balance_tolerance(amount_as_written, multiplier, explicit?)` returns the explicit `tolerance` when given, else `2 × multiplier × 10^exponent` for an amount with decimals, else 0, exactly as Beancount's `get_balance_tolerance`; the multiplier from the ledger profile's typed column (AC1a). Every comparison uses it on the amount written at the currency's scale (Finance meaning 8). Oracle: Beancount's own verdict on generated checks; must-not-pass: a 0.008 difference at two decimals reported "off by"; a 0.02 one reported "agrees".

**The agreement series** (`agreement.py`, **Full**): the statement's day-ends by Import's same-day group rule (**[JA-18]**, A-import D5's function), the ledger's from TS32's `balance_after` (the last posting's value on or before each day, or the balance before the window), compared with the statement's stated balances under `balance_tolerance`; `timing` on a differing day that a later day agrees after with no unmatched line between; `through` = the last agreeing day before the first non-timing difference; `timing_days` counted (**[D9]**).

**The arithmetic** (`arithmetic.py`, **Full**): `difference = closing − ledger_balance(day_end)`; each decision's part (Finance meaning 10); `residual = difference − Σ parts`; `overshoot` when the parts pass the difference (**[D5]**); `after = ledger_balance + Σ parts (+ write-off)`. `check_offered` when `after` agrees under `balance_tolerance`, no `!` line of the account and commodity stands on or before the end after the decisions, the day has ended, the closing is confirmed, the account is open (**[T27]**), and the statement's own check passed or was acknowledged (**[L4 Q4]**). Exact `Decimal`; the window adds no money.

**Saving** (`reconcile.propose_fix`): folds the session, checks categories (`DRAFTS_INCOMPLETE`) and complete decisions (`DECISION_INCOMPLETE`: a correction on a 3+ posting transaction with no `posting_index`, a paper-path correction with no amount; **[T2]**), re-matches against the pinned generation, builds the `recon.proceed` request (B.4) and returns the Proposal. The window's `ScreenFacts` are `{reachedOffScreen: false, heldKeys: ∅}`.

### B.4 Write paths and the bytes they protect

**Every producer emits whole-entry edits only** (BL-0471 (2)): `Insert`, a `Replace` of an entry's whole span, a `Delete` of it. A rename's intended change stays "only the account tokens change"; contract step 2 checks exactly that. The intent rows' `edits` change from `replace_token` to `replace` for `account.rename`, `account.merge` and `account.delete-reassign`. **[T22; JB-2]** Whole-entry replaces make a large rename's trail record bigger than token splices did; Transactions' TS9 and TS10 remove the fixed 32 MiB record bound for every record (records written and read in parts), so AC5a and AC8 depend on TS9 and TS10, there is no fallback and no refusal, and the rename's record size is measured only as a scale check (SC1). Splices are never narrower than their entry (BL-0471 (2)).

| Write | Target | The bytes it protects | Review row |
|---|---|---|---|
| `account.create` (+ the opening transaction by TS4's builder) | the routed insert file | every existing byte (inserts only); the `open` exactly as asked; no account the user did not name (INV-15); the outcome "Opened X" | **Full**; verifier + data-safety red team (+ finance for the opening amount); mutants; D1 corpus; v0.3 oracle |
| `account.edit` | the file holding the `open` (and `close`) | inside the entry every line not edited, byte for byte, **keys kept under the spelling found** (**[T18]**, ADR-0026: only the consented Settings cleanup renames keys); no overwrite unless `overwrite`; an identity key never removed (INV-21) | Full |
| `account.rename` | every file with a reference to the subtree | every byte except the renamed tokens and the values exactly equal to a renamed name; entries Beancount makes from sources (padding, folder documents) are not written and not refused (**[T6]**); refused before any effect for an encrypted file | **Full**; the corpus with multi-file, `include` globs, plugins, a padded account, a documents folder |
| `account.merge`, `account.delete-reassign` | every file with an entry of A | as rename for the moved postings, notes, documents and pad sources; A's own `balance`, `pad` and budgets removed exactly; **when asked, B's `open` currency list extended by exactly the listed commodities and B's `open` date moved earlier to exactly the given date** (**[T3, T17]**) | Full |
| `account.delete-with-transactions` | every file with an entry touching A | exactly the transactions with a leg on A, the pads from A, and A's own directives | **Full** + data-safety red team |
| `account.close`, `account.reopen` | the routed insert file / the files holding the `close` lines | one `close` inserted / **every** `close` of A removed (**[T3]**) | Full |
| `balance.add`, `balance.edit`, `balance.delete` (with the paired `pad`) | the routed insert file / the check's file | **one `balance` per listed commodity** (**[T3]**), dated `day_end + 1`, never below the currency's precision (**[L3-05]**) | Full; finance red team on the date rule, the scale and the pad pairing |
| `account.note-add`, `account.note-delete` (new) | the routed insert file / the note's file | one `note` as typed / that note removed | Full |
| `doc.account-attach`, `doc.account-detach` | the documents folder and the routed insert file | TS28's copy-step guarantees; a folder document is never detached | Full + security, inside TS28's design |
| **The append core** (**[T4; JB-4]**: one engine function that appends an element to an anchor's `import-key` without reordering or recomputing, used inside `recon.proceed` for a settle; it is the shared core of the existing rows `import.settle-pending` and `import.link-element`, which BL-0487 and Import's I15 reuse later; a lane-A producer, not integrator, **[JB-22]**) | the file of the settled entry | the statement's element appended to the anchor's `import-key` (ADR-0026's settle) and `*` set; nothing else in the entry; a settle with no statement line (paper path) sets `*` only, stated | Full; built in RC4b |
| `recon.proceed` (**amended**) | the routed insert file and the files of the fixed entries | the inserted lines as the session's Drafts (Import's key policy); each fixed transaction changed only in the fields decided: an amount on the account's posting and the chosen other posting (priced: the `@@` total or an exact `@` price, never units; **[L3-02, L3-03]**), a date with `txn-date` kept, **a posting's account (`move_account`)**, a flag (`!` for "Wait for the bank", FR4; `*` by the append core), every other field byte for byte; **deleted transactions removed whole**; the write-off adjustment transaction (**[D19]** never a `pad`); **the statement attached as a `document` when asked** (**[D14]**, TS28's copy step, named and stored by JB-7's rule, with `doc.documents-option` on a first attachment, **[JB-8]**); **one `balance`** dated `day_end + 1` at the scale rule, unless a line waits for the bank (**[T35]** one reconciliation is one commodity); identity keys never removed or changed (INV-21); the outcome texts (class (a)) | **Full**: verifier + data-safety red team + finance red team; mutants on the fold, the decision encoder and the arithmetic; D1 corpus; no v0.3 oracle |
| The reconcile session store | `local/<key>/reconcile-sessions/` | decisions and categories never lost or applied twice | **Full** (Import's I4 code, a second family) |

**Intent-table amendments** (**[T3]**, written into the rows by the slices that build each producer): `account.create` "and, when asked, one opening transaction on the open date"; `account.edit` "keys kept under the spelling found"; `account.rename`, `account.merge`, `account.delete-reassign` `replace_token` → `replace`, and merge and delete-reassign "and, when asked, B's `open` currency list extended by exactly the listed commodities and its date moved earlier to exactly the given date"; `account.reopen` "every `close` of A removed"; `balance.add` "one `balance` per listed commodity"; `recon.proceed` `edits = ["insert", "replace", "delete"]` (plus the copy step's create when attaching), its intent "the additions (as `import.commit`), the decided amount, date (with `txn-date`), posting-account, flag and deletion fixes (as `txn.batch`), settles by the append core (as `import.settle-pending`), the write-off as one adjustment transaction, the statement as a `document` when asked, then, unless a line waits for the bank, one `balance` dated closing + 1", its `meta` `import-key`, `txn-date`, `memo` (**`original` and `statement-amount` dropped**, with the reason: Reconcile neither adds foreign-currency lines (Import's FX lines wait for CAP-IMP-FX-PENDING) nor overrides a statement amount; it corrects the ledger to the statement); new rows `account.note-add`, `account.note-delete`; `doc.account-attach`'s `files` name the copy step and its intent stores the path **relative to the folder of the file holding the directive** (**[JB-7]**, as Beancount and Transactions' R2-T26 resolve it); `import.settle-pending`'s producer note names RC4b's append core (**[JB-4]**). **Promotion** (**[JB-8]**): `doc.account-attach` joins the order after `balance.*`, and TS31's check widens to "any plan with a create part" (it then covers `recon.proceed` with an attached statement).

**Reads that compute money** (Full: verifier + finance red team; mutants; oracle `bean-query` and Beancount's own verdicts): `accounts.balances`, `reconcile.status`, `find_agreement`, `find_gaps`' tolerance, agreement and arithmetic. **Promotion** order: `account.create`, `account.edit`, `account.close`, `account.reopen`, `balance.*`, `doc.account-attach`, then `recon.proceed`, then the structure writes.

**The Proposal's rows for entries that are not transactions** (BL-0475; Q23): `entries` gains `kind` with per-kind fields, ChangeView draws them in plain words in its "Ledger entries" group (**[JA-6]**); a rename lists its accounts and counts, with the headline "Renamed A → B (3 accounts, 1,204 lines)" in place of net-effect pills, and its changed transactions as Changed rows, under whatever rule TS9 sets for `entries` (**[JB-2]**). **[T23; JB-11]** This is a protocol bump and a trail format bump, both integrator steps of AC8, which follows TS5 in both orders (protocol: TS5, AC8, TS28, Import's; trail: TS5, TS6, TS9 and TS10, I8, AC8, I12).

### B.5 Neighbours, per mechanism (PROCESS.md §3 step 2, IMP-0100)

| Mechanism | (1) Ways in | (2) What it shares | (3) What stays silent | Tests |
|---|---|---|---|---|
| The tree and its reads (`accounts.list` + `accounts.balances` + `reconcile.status`) | the page opening; a period change; a filter; ⌘R; the version tracker after any saved change; a workspace switch | the mirror's indexes; TS32's `balance_after`; the version tracker; AccountCombobox's catalog | a newer period cancels the older read | the `bean-query` oracle (custom roots, multi-file, a pad, pending lines, sub-accounts, closed accounts, INR grouping); must-not-pass: a balance summed in the window, Equity summed over the period, a parent built by the window |
| Account proposes and saves (`useProposal`) | the forms' buttons, ⌘↵, Reopen, an agent's propose, an undo | the plan store's window quota, the engine queue, the toasts | a direct save shows only its toast | statechart rows (UI2c); must-not-pass: a delete proposed without the choice |
| Structure changes against kept work elsewhere | a rename, merge or delete saved while a Transactions kept draft, an Import session or a Reconcile session holds lines of the account, or an agent holds a plan | the drafts' bases (Δ11) and the plan's `targets` map (**[T11]**), the sessions' revalidation, the preview hash | another caller's state is never rewritten: **[JB-10]** a stated limit: a kept draft's rows whose ids changed resolve "not found" and its save refuses `TARGET_CHANGED` until those rows are dropped, and steps naming the old account refuse `ACCOUNT_UNKNOWN`; the rename's preview advises first (the window's own staged state); nothing is remapped; an import line whose category is no longer open shows "Needs a category" (Import's revalidation, JB-10); **a Reconcile session of the account itself shows `account_gone`** (**[T11]**); an agent's plan answers `PREVIEW_STALE` | must-not-pass: a draft step silently re-pointed; an import line saved to a gone account; a reconciliation proposed for a renamed account |
| The bank-id write (Import's I14) | Import's "Remember"; the Edit form; an agent | the `open`'s metadata; Import's OFX detection | no overwrite by default (**[T34]**) | must-not-pass: two accounts given one id by an edit that sets it; Import's call overwriting |
| The reconcile session store and its queue | every stage call, a retry, take-over, discard, a restart, a crash, a switch | Import's store and queue code; §2.8's rules; the kernel's family count (**[T16]**) | a session never visible to another caller | Import's I4 tests parametrised over the family; the statechart table (**[T25]**) |
| `find_agreement` | the search field; an agent | TS32's `balance_after` index | it never sets the start | oracle day-end balances; must-not-pass: a start set without a choice; a candidate at scale 0 for `5000` |
| `find_gaps` (matcher, passes, tolerance, agreement, arithmetic) | the review opening, each decision, a ledger version change (at the owner's next call), `propose_fix` | the pinned mirror read; the matcher's windows and threshold | a revalidation that changes nothing says nothing | fixtures: the worked example, a card (owe words), timing days, a duplicate, a pending line before the start, a padded account, a priced FX line, a transfer half, two 30.00 lines with an unrelated pending one (**[T5]**); property: parts plus residual equal the difference; must-not-pass: a likeness or amount-only settle taken by default, a pair across signs, a residual hidden, a generated line offered Delete |
| `propose_fix`, `recon.proceed`, the append core (**[JB-4]**) | the bar's Save, the review's ⌘↵, "Save with a failing check…", an agent's propose (refused apply), a second ⌘S | the engine queue; the guard (a date move or account move that breaks another account's reconciled balance opens the review, **[D12]**); `import.commit` (the settle producer) | a direct save shows only its toast | D1 corpus with apply/inverse; must-not-pass: a check written while a `!` line stands on or before the end; a moved line losing its `import-key`; a settle that does not append the statement element when it had one (**[T4]**); a pad in a write-off |
| The DataTable's tree rows | → ← `*` ⇧←, type-ahead, Enter, ⌥O, filters, pages | row mode's focus model, the column menu, `useTableSettings` | expansion never reads the server | `gridKeys` rows; e2e keyboard only, Chromium and WebKit |
| Keys (INV-33) | every key of the two maps | the key registry, conventions §5 | no letter shortcut while typing; type-ahead only on the tree | the maps' e2e; the registry's one-meaning check (⌥N, ⌥B, ⌥L, ⌥Y, ⌥P) |
| A closed account (**[T27]**) | Reconcile… on it, an agent's stage | `accounts.list`'s close date | — | `ACCOUNT_NOT_RECONCILABLE {why: closed}` before any session is made |

**After an internal error:** a read keeps the rows; a propose says "Not saved." and changes nothing; a stage leaves the session at its revision. **Stale or racing:** a ledger change between a decision and the save marks it or is the engine's "Preview again"; a switch flushes the page's queue first. **Keyboard only:** each row has its keyboard e2e.

### B.6 The two mechanism questions (IMP-0065), per mechanism

| Mechanism | Which real setup needs it, and can a policy forbid the rest? | Two or more fix rounds before? |
|---|---|---|
| Whole-entry account rewrites | every renamed or merged account; multi-file ledgers are the owner's. Policy: encrypted files are refused before any effect; entries Beancount regenerates from sources (padding, folder documents) are skipped, not refused (**[T6]**) | the undo splice family took four rounds (S0262; BL-0471): its lesson is adopted from the start; the record size is measured (**[T22]**) |
| The reconcile session store | every reconciliation; Import's own store with a second family | Import's family, Full (T5 of A-import); no rounds yet |
| The leftover pass and pending pairing | a typo in an amount; a line the bank booked later | new; nothing is taken by default except reference pairs (**[T5]**) |
| The agreement series and the history search | statements with a running balance; a PDF with an opening balance | new; built on TS32 (**[T15]**), day level only |
| The append core (**[JB-4]**) | every pending line a statement settles | new, the shared core of `import.settle-pending` and `import.link-element`, built once (**[T4]**) |
| `accounts.balances` exact sums | every page view | the S0234 totals family landed in one round |
| The tree rows | every Accounts view | the DataTable keyboard family needed several rounds: the tree rows reuse row mode and add only → ← `*` and type-ahead, in their own slice (UI0b) |

### B.7 Frontend structure
- `frontend/src/features/accounts/`: `AccountsPage.vue`, `StandStrip.vue`, `tree.ts` (pure), `columns.ts`, `reconciledWords.ts` and `standWords.ts` (pure; the owe-words rule of **[D1]** lives here once, shared with Reconcile), `details/AccountPanel.vue` (`BalanceChecks.vue`, `NotesList.vue`, `DocumentsList.vue`), `forms/AccountForm.vue` (the sign rule, `signRule.ts` pure, **[L3-11]**), `RenameDialog.vue`, `MergeDialog.vue`, `DeleteDialog.vue`, `CloseDialog.vue`, `CheckDialog.vue`, `NoteDialog.vue`, `useAccountSave.ts` (the page's one `useProposal` use, **[T19]**).
- `frontend/src/features/reconcile/`: `ReconcilePage.vue`, `StatementStep.vue` (Import's `SourceRow.vue` and `DropArea.vue` through `features/import`'s index: a new boundary edge `reconcile → import`), `PaperForm.vue`, `AgreementStrip.vue`, `HistorySearch.vue`, `ArithmeticBar.vue`, `findings.ts` (pure groups), `choiceMenu.ts` (pure: Enter's per-group choices and letters, **[D4]**), `reviewColumns.ts`, `useReconcileSession.ts`, `useReconcileSave.ts` (the page's one `useProposal` use). The lines to add use the grid's import mode with the `DraftStore` port's `session` side (TS37), which Import's I10 implements with the family as a parameter (**[T34]**).
- **Shared** (`components/app/`): the DataTable's tree rows; MoneyText's neutral tone comes from TS12 (**[JB-12]**). AccountCombobox is unchanged (Q12). The no-match link is a route contract, `/w/:ws/accounts?new=<name>&open=<date>[&ofx=<id>&currency=<code>]` and `?edit=<name>&open=<date>`, filled by the source page (**[T21; JB-19]**); AccountCombobox's no-match text changes in UI2a, Import's anchor picker in Import's I10.
- **The shell:** the sidebar dot on Accounts while the workspace has an open reconciliation.

### B.8 Dependencies
None new.

### B.9 What each step costs (**[T26]** corrected)
n = the statement's lines, m = the account's postings in the window, a = accounts, d = decisions, p = postings, r = entries referencing an account, M = all metadata values.

| Step | Time | Memory |
|---|---|---|
| `accounts.balances` | one indexed read per account of TS32's `balance_after` at `as_of` (and at `period_from` for flows), O(a × commodities × log p); no cache of its own (**[T24]**) | O(page) |
| `reconcile.status` | O(checks + postings after each account's newest passing check), by index | O(a) |
| `accounts.usage` | O(postings of A) by index, plus **O(M) for `values_naming_it`** | O(1) beyond the lists |
| `accounts.get` | O(page) per list; `broken_by` reads S-U2's `changes.list {account, account_match: exact, flagged: true}` and matches `breaks_reconciled[].key` (**[JB-21]**; the trail's own query, read in parts after TS10) | O(page) |
| Rename, merge, delete (engine) | O(r) splices; one candidate load; the trail record's bytes measured (**[T22]**) | O(files touched) |
| `find_gaps` | O(n log n + m log m) matching; O(n + m) for the passes, agreement and arithmetic | O(n + m) |
| A decision (`decisions.update`) | one appended line, **plus the arithmetic it answers: O(d) and one pinned ledger read** | O(d) |
| `find_agreement` | an indexed range read of `balance_after` | O(page) |
| `propose_fix` | O(n + e) to fold, plus matching | O(n) |

Nothing is quadratic; SC1 fails only on worse-than-linear growth, and measures record bytes for renames (**[T22]**).

### B.10 The slice plan
In ADR-0073's order: operations with tests, then MCP, then the UI. **[T19]** Each slice is about two days; saving (`useProposal` rows) is its own slice per page; rename and merge are separate; no slice batches a mechanism family with two or more fix rounds. Weights by the review budget. Estimates are ranges of agent days.

| # | Slice | Rows | Kind / weight | Depends on | Estimate |
|---|---|---|---|---|---|
| AC1a | Mirror columns: directive `key_digest`s, `open`/`close` digests and close metadata on `accounts`, `display_precision`, typed `tolerance_multiplier`, the document `source` mark (**[T14, T6, L3-08, T7]**); derived "made by Beancount" (**[JB-16]**) | (enables CAP-ACCT-*, CAP-RECON-*) | engine + backend / Full (mirror surface) | TS32 (mirror order TS1, BL-0122, TS32, AC1a, **[JB-11]**) | 2-2.5 |
| AC1b | `accounts.balances` on TS32 (balances, flows, roll-up, pending and cleared, the strip, precision, uncategorised count); pending and cleared from TS32's cleared running sum (**[JB-5]**) | CAP-ACCT-TREE (read), CAP-ACCT-PERIOD-BAL, CAP-ACCT-WHERE-YOU-STAND, CAP-ACCT-CUSTOM-ROOTS | backend / Full (money) | AC1a, TS32 | 2-2.5 |
| AC1c | `accounts.list` additions and `accounts.get` (paged lists, recognised keys with spellings) (**[T20]**) | CAP-ACCT-DRAWER (read) | backend / Light | AC1a | 1.5-2 |
| RC1 | `reconcile.status` (`as_of`, `by_pad`, own sessions only, **[T8]**) and `tolerance.py` (**[T7]**); the mark only, no check rows (**[JB-6]**) | CAP-RECON-THROUGH | backend / Full (money) | AC1a | 2-2.5 |
| AC2a | Engine `account.create` (with the opening transaction through TS4's builder), `account.close`, `account.reopen` (every `close`) | CAP-ACCT-CREATE, CAP-ACCT-CLOSE | engine / Full | AC1a, TS4 | 2-2.5 |
| AC2b | Engine `account.edit` (spellings as found, no overwrite by default) | CAP-ACCT-EDIT | engine / Full | AC1a (**[T32]**: targets by digest) | 2 |
| AC3 | `accounts.propose_open`, `_edit`, `_close`, `_reopen`; the agent-docs list (**[L6 Q4]**); several OFX ids (`add_bank_ids`, `remove_bank_ids`), `taken_by` (**[JA-13]**) | the same, CAP-IMP-OFX-DETECT (write) | backend / Full | AC2a, AC2b | 2.5 |
| AC4 | `balance.*` producers (one per commodity, the scale rule) and `reconcile.propose_check*` | CAP-ACCT-ASSERTIONS | engine + backend / Full | RC1 | 2-2.5 |
| AC5a | Engine `account.rename` and `accounts.propose_rename` (skipping regenerated entries; record bytes measured, **[T22]**); record size checked in SC1 only (**[JB-2]**) | CAP-ACCT-RENAME | engine + backend / Full | AC2b, TS9, TS10 (**[JB-2]**) | 2-2.5 |
| AC5b | Engine `account.merge` with "also allow / also open" and `accounts.propose_merge` (**[T17]**) | CAP-ACCT-MERGE | engine + backend / Full | AC5a | 2-2.5 |
| AC6a | Engine `account.delete-reassign` and `account.delete-with-transactions` | CAP-ACCT-DELETE | engine / Full | AC5b | 2 |
| AC6b | `accounts.usage` and `accounts.propose_delete` | CAP-ACCT-DELETE | backend / Full | AC6a | 1.5-2 |
| AC7a | Notes: `account.note-add`, `-delete` (new rows), producers and proposes | CAP-ACCT-NOTES | engine + backend / Full | AC2a | 1-1.5 |
| AC7b | Account documents on TS28's copy step; folder documents never detached; the path relative to the directive's file, the year-folder name, `first_attachment`, `attach_by_agent`, the preview through `documents.read`'s directive target (**[JB-7, JB-8]**) | CAP-DOC-ACCOUNT | backend / Full + security | TS27's design pass, TS28, TS29, TS26 (directive target), AC1a | 2-2.5 |
| AC8 | BL-0475's rows: `entries.kind`, the protocol and trail format bumps (integrator), ChangeView's words; the "Ledger entries" group and each operation's summary (**[JA-6]**) | S-U2 (shared) | shared / Full (engine list) + Light (words) | AC2a, TS5 (**[JB-11]**), TS9, TS10 (**[JB-2]**) | 2.5-3.5 |
| RC2a | The reconcile family on Import's session store (inside `importing/`), the kernel's family count, `reconcile.statement.stage` (paper and period), sessions list, get, discard, take_over, the statechart table (**[T16, T25]**); uniqueness across callers (**[joint Q1]**), `expected_revision` on a replaced statement (**[JB-23]**), the plan-gone and undone-partial-save rows (**[JB-20, JA-11]**) | CAP-RECON-RESUME | backend / Full (session store) | A-import I4 with its family parameter (**[JB-3]**), RC1 | 2.5-3 |
| RC2b | `find_gaps` for the paper path (arithmetic with overshoot, pending lines incl. before the start, `on_statement`), `reconcile.decisions.update` with every choice (**[T2]**) | CAP-RECON-TICKOFF | backend / Full (money) | RC2a | 2-2.5 |
| RC2c | `reconcile.find_agreement` on TS32 | CAP-RECON-AGREEMENT (search) | backend / Full (money) | RC1, TS32 | 1-1.5 |
| RC3a | File and agent sources through Import's readers and `stage_rows` checks; period and closing editable; the statement-check acknowledgement; one statement shape with the declared sign (**[JA-9]**), Import's same-day group rule (**[JA-18]**) | CAP-RECON-STATEMENT (in) | backend / Full | RC2a, A-import I2, I3, I4b, I6, I11 (**[T32]**) | 2.25-2.75 |
| RC3b | The matcher in reconcile mode, the leftover pass, pending pairing before the start, `pair`/`unpair`, generated lines, transfer halves, the agreement series (**[T5, T6, D3, D9, D12]**); Import's thresholds through I5's mode parameter (**[JA-16, JB-18]**), transfer counterparts matched (**[JA-5]**), `source_posting_index` (**[JB-1]**) | CAP-RECON-STATEMENT, CAP-RECON-AGREEMENT | backend / Full (money, matching) | RC3a, A-import I5, TS32 | 2.5-3 |
| RC3c | `reconcile.drafts.*` and `add_blank` (Import's use cases, family parameter) | CAP-RECON-STATEMENT (lines to add) | backend / Light | RC3a, A-import I6, I9 | 1 |
| RC4a | Engine `recon.proceed` (amended intent: inserts, whole-entry fixes incl. `move_account` and priced lines, deletes, `!`, `txn-date`, the adjustment write-off, the attached statement, the check); `source_posting_index` must-not-pass (**[JB-1]**); attach by JB-7's rule | CAP-RECON-STATEMENT (save), CAP-RECON-WRITE-OFF | engine / Full | TS2-TS4, TS27's design pass and TS29 (attach, **[JB-7]**), I7 (key policy) | 2-2.5 |
| RC4b | (**[T4]**) Renamed: the append core on `import.settle-pending` and `import.link-element` (**[JB-4]**) | CAP-RECON-STATEMENT, CAP-IMP-COMMIT (settle) | engine / Full | RC4a | 1-1.5 |
| RC4c | `reconcile.propose_fix` (check modes, counts, review reasons, `DECISION_INCOMPLETE`, the session's end) and `check: anyway` refused to an agent (ADR-0076); reason payloads, every reason a flag on an agent's apply (**[JB-9]**, joint Q3; the refusal subset dropped by ADR-0076, BL-0499 closed) | CAP-RECON-AUTO-ACCEPT, CAP-RECON-MCP | backend / Full | RC2b, RC4a, RC4b | 2-2.5 |
| MC1 | MCP acceptance: the instructions' reconciliation lines, an end-to-end agent run on a copy | CAP-RECON-MCP, CAP-AI-LEDGER-WRITES | tooling / Light | AC3, AC4, RC4c | 1 |
| UI0a | DataTable tree rows: flattening, `aria-*`, expansion per table and workspace, virtualised | CAP-ACCT-TREE (UI) | shared frontend / Light | none | 1.5-2 |
| UI0b | Tree keys: → ← `*` ⇧←, type-ahead | CAP-ACCT-KEYBOARD | shared frontend / Light | UI0a | 1.5-2 |
| UI1a | Accounts page: tree columns, period, header line and help (Q22), filters and URL | CAP-ACCT-TREE, CAP-ACCT-FILTERS, CAP-ACCT-DRILL | frontend / Light | UI0b, AC1b, AC1c | 2-2.5 |
| UI1b | The strip and attention line, the Reconciled column (owe words, muted states), the breakdown popover | CAP-ACCT-WHERE-YOU-STAND, CAP-RECON-THROUGH, CAP-ACCT-BREAKDOWN | frontend / Light | UI1a, RC1 | 2 |
| UI1c | The details panel (read), states, MoneyText's neutral tone (**[T23]**), phone notes (**[D25]**); MoneyText's tone from TS12 (**[JB-12]**) | CAP-ACCT-DRAWER, CAP-ACCT-DOC-COUNT | frontend / Light | UI1a, AC1c, TS12 | 1.75-2 |
| UI2a | New and Edit forms (sign rule, refusal text, FR3's link entry with the window's earliest kept date, spellings); the no-match route contract and its prefill from the raising line or file, the "opens later" case, AccountCombobox's text (**[JA-2, JB-19]**); several OFX ids (**[JA-13]**) | CAP-ACCT-CREATE, CAP-ACCT-EDIT | frontend / Light | UI1c, AC3 | 2.5-3 |
| UI2b | Close, Reopen, the balance-check dialog (⌥L), notes and documents actions in the panel | CAP-ACCT-CLOSE, CAP-ACCT-ASSERTIONS, CAP-ACCT-NOTES, CAP-DOC-ACCOUNT | frontend / Light | UI1c, AC4, AC7a, AC7b | 2 |
| UI3a | Rename or move and Merge into dialogs with their previews ("Also allow / Also open") | CAP-ACCT-RENAME, CAP-ACCT-MERGE | frontend / Light | UI1c, AC5a, AC5b | 2 |
| UI3b | Delete with its all-time preview | CAP-ACCT-DELETE | frontend / Light | UI1c, AC6b | 1.5 |
| UI2c | **Saving on the Accounts page**: `useAccountSave` (`useProposal` rows for every account write), outcome texts and toasts (D21), review reasons, Q21's follow-up offer; "Rename it back…" on a refused Undo (**[JA-21]**) | (the outcomes of every row above) | frontend / **Full** (outcome texts) | UI2a, UI2b, UI3a, UI3b, AC8 | 2.75-3.25 |
| UI4a | Reconcile step 1: three tabs, period and closing, PDF carried to the agent tab (D6), currency detection, auto-compare (D16), one statement at a time (D13); the unsaved-import warning (**[JA-15]**), Import's handover (**[JA-4]**) | CAP-RECON-STATEMENT (in), CAP-RECON-TICKOFF | frontend / Light | RC2a, RC3a | 2.5-3 |
| UI4b | The review table: groups, the arithmetic bar (owe words, explains / widens, overshoot), the agreement sentence and strip, the history search, the paper path in the same table (D15); owe words with the ledger as subject (**[JA-1]**) | CAP-RECON-AGREEMENT | frontend / Light | UI4a, RC2b, RC2c, RC3b | 2.5-3 |
| UI4c | Finding actions: Enter's menu with letters, ⌥Y, ⌥P, Move to another account, Wait for the bank, the cross-account warnings (D12, T10), the adjustment write-off, the lines to add on the grid's import mode; Enter compares, choices on ⋯ (**[JA-33]**), the combined undo stack, Steps and Show changes (**[JA-34, JB-15]**) | CAP-RECON-STATEMENT, CAP-RECON-WRITE-OFF | frontend / Light | UI4b, RC3c, A-transactions TS37, A-import I10 (with its per-family operations table) | 3-3.5 |
| UI4d | **Saving on Reconcile**: `useReconcileSave`, the SaveBar's texts, the unticked attach (D14), Discard's truthful words (D7), the session's end, "Reconcile next" (D26), resume, the sidebar dot; Cannot tell (**[JA-10]**), an undone partial save (**[JA-11]**), plan counts (**[JA-17]**), Reconcile next among accounts with bank ids or a check (**[JA-20]**) | CAP-RECON-RESUME, CAP-RECON-AUTO-ACCEPT | frontend / **Full** (outcome) | UI4c, RC4c, A-transactions TS18, AC8 (**[JB-24]**), TS18's label (**[JB-15]**) | 2.5-3 |
| UI4e | The agent's live reconciliation, take-over, "changed since you decided", `account_gone` | CAP-RECON-MCP (window half) | frontend / Light | UI4d | 1.5 |
| UI6 | Import's "Reconcile with this statement…" (Q14, BL-0500) | BL-0500 | frontend / Light | UI4d, A-import I10b | 0.5-1 |
| SC1 | The scale test: balances, status, rename (time and record bytes), `find_gaps` at owner size | EP-25 | tooling / Light | AC5a, RC3b | 1-1.5 |

Sum, from the rows, after the joint review: **about 79.25-95.5 agent days** (AC1a-AC8 27-33; RC1-RC4c 18.25-22.75; MC1 1; UI0a-UI6 32-37.25; SC1 1-1.5). Against 75.5-91.5 before it: the no-match hand-off, several OFX ids, account documents on Transactions' rules, the Ledger-entries summaries, Cannot tell and the undone partial save, the unsaved-import warning, the combined undo stack and the plan-native counts add about 4 days; the token-narrow fallback and its refusal leave (**[JB-2]**) and MoneyText's tone moves to TS12 (**[JB-12]**). Work the joint review puts on the other designs (Reviews, "changes for the neighbour designs") is counted there, including S-U2's slice moving Activity's "Next not reviewed" from ⌥N to ⌥J (**[JA-3]**). The roadmap's pace gate re-projects at A2 and A3.

**Backlog rows closed by each slice** (**[cross-check B9]**; renamed to the split slices):

| Row | Closed by | How |
|---|---|---|
| I1 (+L2-01) | AC6b, UI3b | built |
| I2 (+L1.M2) | AC2a, AC5a | built (whole-entry edits in the files that hold the entries; corpus with `include` globs) |
| I3 (+L1.M1) | AC1a, AC5a, AC7b | built (generated and folder entries marked, never written) |
| I10 (+L1.M3) | AC2a | built |
| I11 (+L1-08) | AC6a | built |
| L3-04 (+L3.M-2) | AC2a, UI2a | built |
| L3-05 (+L3.M-7, L3.M-8) | AC2a, AC4, RC4a | built |
| L3-06 | AC1b | built (Q6 superseded by Q22) |
| L3-08 (+L9-19) | AC1a, AC1b, UI1a | built |
| L3-10 | UI2a | built |
| L3-14 | AC1b | closed here (the count reads the Settings slot; the slot is CAP-SET-ACCOUNTS) |
| L3-16 | — | closed, nothing to build here |
| L3.M-9 | — | closed, nothing to build here (nothing rounds) |
| L3.M-10 | AC1b | built |
| L8-24 | AC4, UI2b | built |
| L8-25 | UI2c | built |
| L8-27 | UI0a, UI1a | built |
| L8.M-6 | UI1a | built |
| L8.M-7 | UI1b | built |
| L9-08 | UI2a | built |
| L9-09 (+L9.M-4, L9.M-8) | UI2a | built for "existing accounts only" and FR3's link; the "New account…" half moved out (Q12) |
| L9.M-5 | UI2a | built |
| BL-0015 | AC3, UI2a | built, with the amendment under Capabilities |

### B.11 Risks and open questions (cheapest option first)
- **RR2 A long dependency chain** (**[T13]**). Every Reconcile path needs Import's I4; the file and agent paths need I2, I3, I4b, I5, I6, I9, I11; saving needs TS2-TS4, TS18, TS32 (and TS28 to attach). The reads and the account writes come first; Reconcile follows Import's I4. Pulling I4 forward, or building it in RC2a for I4 to adopt, is the integrator's call at RC2a's brief.
- RR3 removed (**[JB-2]**: TS9 and TS10 remove the record bound; the size is a scale check only).
- **RR4 False pairs**: only reference pairs are proposed by default (**[T5]**).
- **RR5 Timing days**: day level only; timing days counted (**[D9]**).
- **RR6 Undo of a reconciliation** is refused when a later change touched its lines; it never reopens the session (**[T33]**).
- **RR15 Renames against unsaved work elsewhere** (**[JB-10]**): stated limit; the preview advises; no remap (joint Q4 moot).
- **RR7 "Pending" means `!`**, set on the whole transaction (**[T10]**): a transfer marked "Wait for the bank" also holds back the other account's check; the finding says so before saving. A posting-level flag (a mirror column and the rule read per posting) is the cleaner fix, kept for later.
- **RR8 Promotion lines** for every mutator here; the forms warn early on a real ledger.
- **RR10 Exact sums at owner size**: read from TS32 by index; SC1 measures.
- **RR14 Several currencies and parents**: one reconciliation is one account and one commodity; a parent with its sub-accounts.
- Superseded: RR1 (the package move, **[T12]**), RR9 (Q21, decided), RR11-RR13 (the waiting state, **[D20]**).

---

## Reviews

### Owner discussion (2026-12-11)
The 23 discussion points of the first draft were put to the owner one at a time, each with Cheapest, Cleanest and Recommended marked. The owner's picks, verbatim (as relayed by the orchestrator; the private archive's session record), and where each is applied (marked **[Qn]** in the text):

| Q | Question, in short | Owner's pick (verbatim) | Departs from the recommendation? | Applied in |
|---|---|---|---|---|
| Q1 | How Finzytrack finds the last date the balances matched | "Also search history" (C) | yes (B recommended) | Part A "Where they last agreed"; Finance meaning 16; B.2 `reconcile.find_agreement`; RC2, UI4. Carried caveat: a balance can equal an amount by chance, so the search offers candidates and never picks one silently |
| Q2 | A ledger line the statement does not show | "Also keep as pending" (C) | yes (B recommended) | group 4's "Wait for the bank"; FR4. **Its waiting state is superseded** by the owner's revisit after the reviews ("Save, no waiting", D20) |
| Q3 | Which differences count as findings | "Amount; date if crossing (Recommended)" | no | group 2, group 5, Matched |
| Q4 | Writing off the residual | "Adjustment, pad offered (Recommended)" | no | **superseded** by the owner's revisit after the reviews ("Adjustment only", D19) |
| Q5 | Does an agent's reconciliation save on its own | "Waits for you (Recommended)"; **reversed 2026-12-12 by ADR-0076** ("For AI changes, let's go with B.": it saves; marked reconciled only when it agrees) | no | The AI path step 5; `agent_reconcile` (a flag) |
| Q6 | The balance check part of Save by default | "On by default (Recommended)" | no | the bar; CAP-RECON-AUTO-ACCEPT amendment |
| Q7 | Starting balance when opening | "Opening transaction (Recommended)" | no | New account form; Finance meaning 13; `account.create` amendment |
| Q8 | Income and Expenses in the tree | "One tree (Recommended)" | no | the page; Finance meaning 1-2 |
| Q9 | Where you stand | "Per currency (Recommended)" | no | the strip; Finance meaning 6 |
| Q10 | Tick-off ticks | "On this computer (Recommended)" | no | the tick-off review; B.3 |
| Q11 | An agent opening an account on its own | "Yes, like any change (Recommended)" | no | The AI path |
| Q12 | "New account…" in every picker | "Go to Accounts" | yes (B recommended) | the form's openers; S.11; parity 10.2-10.3; IC8 rejected; B.7; UI2; Capabilities (CAP-ACCT-NEW-FROM-PICKER cut, BL-0494 closed); FR3 |
| Q13 | The key for New account | "⌥N (Recommended)" | no | keyboard map; the Conventions line; conventions §5 amendment |
| Q14 | Import's "Reconcile with this statement…" | "When it has a balance (Recommended)" | no | Reconcile's entry; UI6 (BL-0500) |
| Q15 | v0.3's Account statement dialog | "Use Transactions (Recommended)" | no | parity §5 (dropped by the owner's word, ADR-0072 decision 1); CAP-ACCT-STATEMENT amendment |
| Q16 | Notes and documents on accounts | "Changes with Undo (Recommended)" | no | the details panel; AC7; CAP-DOC-ACCOUNT amendment |
| Q17 | Declaring currencies | "Declare from form (Recommended)" | no | the form's Currencies field; Investments boundary |
| Q18 | Stamping matched lines | "Later, with BL-0487 (Recommended)" | no | Out of scope; `recon.proceed` amendment |
| Q19 | Hide without closing | "No, close it (Recommended)" | no | Out of scope |
| Q20 | A finer account type | "None needed (Recommended)" | no | — (nothing built) |
| Q21 | Renaming an account that rules or Settings name | "Offer to update (Recommended)" | no | B.5's structure row; the rename's follow-up offer (UI3, with Import's I12) |
| Q22 | A computed "earnings not yet closed" line under Equity | "Leave it out" (B) | yes (A recommended) | Finance meaning 15; the page's help; UI1; CAP-ACCT-PERIOD-BAL amendment |
| Q23 | Activity's rows for entries that are not transactions | "Plain-word rows (Recommended)" | no | B.4's last paragraph; AC8 (BL-0475) |

**The follow-on points FR1-FR4** (asked the same way, 2026-12-11):

| R | Question, in short | Owner's pick (verbatim) | Departs from the recommendation? | Applied in |
|---|---|---|---|---|
| FR1 | Where a waiting reconciliation keeps its statement balance | "On this computer (Recommended)" | no | **superseded** (D20: no waiting state to store) |
| FR2 | A newer statement while one waits | "Both kept" | yes ("Newer replaces" recommended) | **superseded** (D20; the technical review's T1 showed its premise false: a line kept pending blocks every later check too) |
| FR3 | The "No account matches" text | "Link to Accounts (Recommended)" | no | the New account form's openers; S.11 and the open date prefilled from the kept lines (**[L4-10]**); parity 10.3; UI2 |
| FR4 | What Keep as pending writes | "Set ! (Recommended)" | no | group 4's "Wait for the bank"; B.4 `recon.proceed` (kept under D20) |

### Legacy review cross-check (2026-12-11)
The orchestrator cross-checked this draft (with Q1-Q23 applied) against the private archive's legacy review (its cross-check note in the session record; the review's layer files L1-L11, the consolidated reports, `24`, `28`, `backend-survival`, and `backlog.md` at b61725b3). Of its findings, those already met are listed there as (a); those not about this vertical as (c). Every (b) item is applied here, marked **[Lx]** with the review's ID:

| Item | Severity | Review IDs | Applied in |
|---|---|---|---|
| B1 | High | L3-05, L3-09 | Finance meaning 8 (the scale rule and its must-not-pass tests); Add balance check; B.4 `balance.*` and `recon.proceed`; the agreement series and the history search use the same scale |
| B2 | High | L3-02, L3-03 | group 2 (priced and cost lines: only the `@@` total or an exact `@` price changes, else refused); B.4 |
| B3 | High (impact) | L3-11 | §2 "The sign rule" (a contradicting sign refused; every L3-11 form; must-not-pass); paper closing; starting balance |
| B4 | Medium | I1, I11 (ADR-0049 preview rules) | Merge into…, Delete…; B.2 `TARGET_NOT_OPEN_OVER_SPAN`; the currency case was FR5, settled by "Apply all" (T17, D8: "Also allow / Also open", falling back to advice) |
| B5 | Medium | L4-10, L9.M-4 | S.11; the form's open date; FR3's link |
| B6 | Medium | I3 | details panel Documents; Rename (and Merge, Delete) counts |
| B7 | Medium (**superseded by T18**: keys kept as found; only the consented cleanup renames) | `28` §4.2, R6 | the form's Investment details and Other details |
| B8 | Medium | L4 §4 | group 4 "Move to another account…"; `decisions.update`; B.4 |
| B9 | Medium (process) | the 23 open L-Accounts rows | B.10 "Backlog rows closed by each slice" |
| B10 | Low | L3-08 | parity 2.10; `accounts.balances` `precision`; UI1 |
| B11 | Low | L3 Q8 | parity 3.4; CAP-ACCT-PERIOD-BAL amendment |
| B12 | Low | L9-09, L9 Q3, BL-0015 | Capabilities amendments (BL-0015, L9-09) |
| B13 | Low | L3-04 | the Name field's refusal text |
| B14 | Low | L6 Q4 | The AI path, Reading (a docs duty in AC3) |
| B15 | Low | L4 Q4, L4.M7 | B.3 `check_offered` (the statement's own check) |
| §4 note 1 | — | (not a review finding) | Finance meaning 7 ("balanced by pad"); `reconcile.status` `by_pad` |
| §4 note 2 | — | (not a review finding) | `reconcile.status` `as_of`; the column's help |

**Superseded review decisions:** L3 Q6 (a synthesized Retained Earnings and Net Income line) by the owner's Q22 ("Leave it out"); L9 Q3 ("New account…" in pickers) by the owner's Q12 ("Go to Accounts").

### Persona reviews (2026-12-11)
The design reviewer read Part A (extracted to a scratch file; D1-D29) and the technical reviewer read Part B (T1-T36, four questions), blind to each other. The orchestrator relayed both; the owner's picks, verbatim (the session record, "After the two reviews"):
1. Revisit Q2/FR2: "Save, no waiting (Recommended)" — "saving with a kept line saves the fixes, marks it !, ends the reconciliation with 'Not marked reconciled: 1 line is still pending. Your next statement will settle it.' No waiting state, no chooser, no two-at-once. Supersedes FR1 and FR2 (no waiting state to store)."
2. Revisit Q4: "Adjustment only (Recommended)" — "Reconcile's write-off offers only the adjustment line; pad stays in Add balance check."
3. Code home: "Inside Import (Recommended)" — "keep ADR-0028: reconcile.* ops in importing/; no statements/ package."
4. Bulk: "Apply all (Recommended)" — "all single-answer items from both reviews; Merge/Delete onto a later-opened target gets 'Also open from <date>' falling back to advice (R5 pattern); Space stays Select per conventions."
5. D13 several statement files: "One at a time" (not the recommended) — "one statement per reconciliation."
6. D14 attach statement: "Offer it, unticked (Recommended)".
7. D29 Reconcile link from Transactions: "Keep Accounts-only (Recommended)".
8. Scope of "Apply all": "every review item not otherwise decided above — Part A D1-D12, D15-D18, D21-D28 (D19 = adjustment only, D20 = save no waiting, D13 = no, D14 = unticked, D29 = no); Part B T2-T36 and Questions (T1 resolved by 'Save, no waiting'; T12 by 'Inside Import'); T17 resolved as 'Also open from <date>' falling back to advice (R5 pattern); D11 Space stays Select (take-fix gets another key); T18 keep found spellings (ADR-0026)."

FR5 (the currency case of Merge and Delete) is settled by item 4: the ticked "Also allow …" in the same change, falling back to advice when unticked.

| Item | Short | Disposition | Where |
|---|---|---|---|
| D1 | Owe words on Liabilities everywhere | applied | §3 arithmetic bar; Finance meaning 8; `reconciledWords.ts` |
| D2 | Statement period editable for a file | applied | §3 step 1; `statement.stage` `period` |
| D3 | Pair and unpair by hand | applied | §3 groups 2-4, 7; ⌥P; `decisions.update` |
| D4 | Every group-4 choice in one or two keys | applied | Enter's menu with letters; `choiceMenu.ts` |
| D5 | "Explains" unsigned; "widens the gap"; overshoot | applied | §3 bar; Finance meaning 10; `arithmetic.py` |
| D6 | PDF carried to the agent tab; paper tab renamed | applied | §3 step 1 |
| D7 | Discard truthful after a partial save | applied | §3 bar; statechart `partial_saves` |
| D8 | FR5 written; dates the same way | applied (falls back to advice, owner item 4) | Merge into…, Delete…; B.2 |
| D9 | Timing days skipped in the sentence; search scale | applied | §3 "Where they last agreed"; Finance meanings 9, 16 |
| D10 | Cleared balance as a figure | applied | details panel; Finance meaning 4 |
| D11 | Space stays Select; ⌥Y takes a fix; renames | applied | keyboard map; group 4 |
| D12 | Transfers and cross-account effects | applied; seam for the joint review with Import | group 3 (transfer halves), group 4 warnings |
| D13 | Several statement files | owner-decided: "One at a time" | §3 step 1; `statement.stage` |
| D14 | Attach the statement | owner-decided: "Offer it, unticked" | §3 bar; `propose_fix.attach_statement`; `recon.proceed` |
| D15 | Paper path in the same table | applied | §3; Finance meaning 11 |
| D16 | Step 1 to 2 by itself; two-key good month | applied | §3 step 1, bar |
| D17 | "Net, without investments" | applied | strip; Finance meaning 6 |
| D18 | "Difference filled automatically" | applied | Reconciled column; Finance meaning 7 |
| D19 | Adjustment-only write-off | owner-decided: "Adjustment only" | §3 "What is left"; Finance meaning 12; B.4 |
| D20 | No waiting state | owner-decided: "Save, no waiting" | §3 "Saving with a line still pending"; B.3 statechart |
| D21 | Deleting a check says its effect | applied | details panel |
| D22 | J3 wording | applied | Jobs |
| D23 | Verbs and toasts named as departures | applied | Conventions line; §3 bar |
| D24 | Small text fixes | applied | §3 (Nothing to save yet, `txn-date` in group 5, Enter vs ⌘E, focus after Discard, latest line's balance, currency detection); the "+1" row moot (D20) |
| D25 | Phone notes | applied | §3 "Narrow screens and touch"; UI1c |
| D26 | Reconcile next | applied | §3 Saving |
| D27 | "Never reconciled" muted | applied | Reconciled column |
| D28 | A key for Add balance check | applied (⌥L) | keyboard map |
| D29 | Link from Transactions | owner-decided: "Keep Accounts-only" | §3 entry |
| T1 | FR2's premise false | superseded by D20 | — |
| T2 | Missing choices and an acknowledgement | applied | `decisions.update`, `statement.stage`, `DECISION_INCOMPLETE` |
| T3 | Intent rows short of the producers | applied | B.4 amendments; one mutator per plan |
| T4 | Settle as ADR-0026 | applied (the shared settle producer) | B.4; RC4b; group 1 |
| T5 | Possible match settling the wrong line | applied | B.3 matching; group 1 |
| T6 | Padding and folder entries | applied | group 6; B.3; B.4 rename row; B.6 |
| T7 | Tolerance exactly as Beancount | applied | Finance meaning 8, 16; `tolerance.py` |
| T8 | `reconcile.status` with no effect, own sessions only | applied | B.2 |
| T9 | Waiting session's targets and Undo | superseded by D20 | — |
| T10 | Transaction-level `!` blocks the other account | applied (stated and warned) | group 4; RR7 |
| T11 | Structure changes vs the account's own session; ids | applied | B.2 references; B.3 statechart; B.5 |
| T12 | The package | owner-decided: "Inside Import" | B.1-B.3 |
| T13 | Paper path needs I4 | applied | B.1; RR2; RC2a deps |
| T14 | Mirror changes and AC1's label | applied | B.2 mirror additions; AC1a |
| T15 | Reuse TS32 and the guard's tuple | applied; the balance-rows operation is a joint-review seam | B.2, B.3, B.9 |
| T16 | Session bounds | applied | B.3 |
| T17 | Later-opened target | owner-decided: "Also open from <date>", falling back to advice | Merge, Delete; B.2, B.4 |
| T18 | Key spellings | owner-decided: kept as found (ADR-0026) | form; B.4 `account.edit` |
| T19 | Slices of about two days; saving apart | applied | B.10 |
| T20 | Tree columns' data | applied | `accounts.list`, `accounts.balances` |
| T21 | Open-date advice reading other slices | applied | `propose_open` (window passes the date) |
| T22 | Rename record bytes | applied (measured in AC5a; RR3) | B.4 |
| T23 | Shared-folder ownership; MoneyText | applied | B.1 Ownership; UI1c |
| T24 | Unregistered cache | applied (dropped for TS32) | B.9 |
| T25 | Statechart | applied | B.3 |
| T26 | Cost statements | applied | B.9 |
| T27 | Closed account | applied | §3 entry; `ACCOUNT_NOT_RECONCILABLE` |
| T28 | Opening pad check | applied (stated) | Finance meaning 7 |
| T29 | Review reasons | applied (`failing_check` dropped; `deletes` a joint-review seam) | B.2 |
| T30 | Spec drift | applied (§2.7 and conventions §4 updates listed; the ADR-0028 amendment moot with FR1 superseded) | B.2 |
| T31 | Conventions departures | applied | Conventions line |
| T32 | Slice bookkeeping | applied | B.10 |
| T33 | Undo loses the session | applied (stated) | §3 Saving; B.3 |
| T34 | Import seams | applied; joint-review seams | B.2 (`overwrite`, one code, `ANCHOR_NOT_OPEN`), B.7 (family parameter) |
| T35 | Small text errors | applied | B.2, B.4 |
| T36 | Cross-start matching underspecified | superseded by D20 (pending lines before the start are group 1, owner only) | B.3 matching 3 |
| Q1 | `BANK_ID_TAKEN` scope | answered (safe default): checked only when the edit sets or changes a bank id | B.2 |
| Q2 | Waiting re-check scope | moot (D20) | B.3 |
| Q3 | The agent's prepared plan | answered (safe default): dropped at take-over, else TTL | B.2 |
| Q4 | `accounts.get` list sizes | answered (safe default): paged | B.2 |

### Joint review (2026-12-11)
The design reviewer read the four Part As and `conventions.md` (seams J1-J37, plus "Keep, with reason"); the technical reviewer read the four Part Bs and the shared layer (seams T1-T29, four questions; these T-numbers are this review's, cited here as **JB-n**, and the UX seams as **JA-n**). The owner's picks, verbatim (`owner-answers.md`, "Joint review (2026-12-11)"):
1. Bank IDs: "Several ids allowed (Recommended)" — "an account may hold several OFX ids; Import offers 'add as another id'; touches ADR-0026 (list value) and CAP-IMP-OFX-DETECT."
2. Green: "Drop Import's green (Recommended)".
3. Digit grouping: "Per currency (Recommended)" — "INR lakh-crore grouping whatever the locale."
4. Bulk seams: "Apply all (Recommended)" — "every other item of joint-partA.md (J1-J37) and joint-partB.md (T1-T29, Questions) applied to Accounts, Transactions, Import, S-U2 and conventions.md; incl. Activity's 'next not reviewed' moves ⌥N→⌥J (built UI: needs a slice)."

Where a seam offered options, "Apply all" took the reviewer's Recommended one; where it offered one, that one. **One judgement call is flagged:** JA-29 (rename the reads to `.list`/`.get`) and JB-25 (list the departures, or align) overlap; this design keeps `reconcile.find_gaps` and `reconcile.status` (the names ADR-0073 decision 1, roadmap A2 and shared-layer §2.7 give) and declares them, with `accounts.balances`, `accounts.usage` and `reconcile.find_agreement`, under a new conventions §4 line, rather than renaming against an ADR's example names.

**The ADR-0026 amendment proposed** (owner's pick 1; to be recorded when this design is committed): "Amendment (2026-12-11): several OFX ids on one account. Owner, on the Accounts design's joint review: 'Several ids allowed (Recommended)'. The bank account key `ofx-bank-id` on an `open` directive holds **a set of OFX account ids**, written as one string of ids separated by single spaces (as `import-key`'s elements are); an existing single value is a set of one. Readers treat an id as present when it is one of the elements; writers append an id, remove one only on the user's request, and never reorder the others. One id may stand on at most one account (Import's detection must be unambiguous). `account_number` stays single-valued. CAP-IMP-OFX-DETECT's 'remember this bank account' adds an id to the set ('Add as another id') instead of refusing when the account already holds a different one."

| Item | Short | Disposition | Applied here in (this design) |
|---|---|---|---|
| JA-1 | "Off by" with the ledger as subject | applied | §3 bar; Finance meaning 8; `reconciledWords.ts` (neighbours: S-U2, Transactions, conventions §3) |
| JA-2 | The no-match hand-off | applied | the New account openers; S.11; the open date; route contract (neighbours: Transactions, Import, conventions §1) |
| JA-3 | ⌥N and ⌥J | applied | Reconcile's ⌥N reads "New transaction" (neighbours: S-U2 slice, conventions §5) |
| JA-4 | Import's Reconcile link | applied | §3 entry (neighbour: Import) |
| JA-5 | Transfer counterpart is a match | applied | group 3, Matched; B.3 |
| JA-6 | ChangeView and Activity for account changes | applied | each operation's summary; AC8 (neighbour: S-U2, conventions) |
| JA-7 | A check named by its day's end | applied | Reconciled column, panel, toasts, Finance meaning 7 (neighbours: Transactions, conventions §1) |
| JA-8 | Transactions' failing-check row | neighbour only | (Transactions) |
| JA-9 | One statement shape | applied | B.2 (neighbours: Import, conventions §4) |
| JA-10 | Cannot tell on Reconcile | applied | §3 "Cannot tell" (neighbour: conventions §6) |
| JA-11 | A partial save undone elsewhere | applied | §3; statechart row |
| JA-12 | Deletes and the review | applied (`deletes` dropped) | §3 Saving; B.2 |
| JA-13 | Bank ids | owner-decided: several ids | the Edit form; B.2; ADR-0026 amendment above (neighbour: Import) |
| JA-14 | "Reconciled" marks in Transactions | neighbour only | (Transactions, conventions) |
| JA-15 | An unsaved import of the account | applied | §3 step 1 |
| JA-16 | One matcher, Import's thresholds | applied | Matched; B.3 (neighbours: Import I5, conventions) |
| JA-17 | Plan counts | applied | the bar, the toast; B.2 counts |
| JA-18 | Same-day end of a statement day | applied | step 1's closing; B.3 agreement |
| JA-19 | A card balance in a sentence | applied | Finance meaning 8 (neighbours: Transactions, conventions §3) |
| JA-20 | Holding accounts | applied | Reconciled column; "Reconcile next" |
| JA-21 | Undoing a rename after later edits | applied | "Rename it back…" (neighbour: S-U2) |
| JA-22 | Credit after take-over | neighbour only | (S-U2, conventions §6) |
| JA-23 | Where a kept statement goes | applied | `propose_attach` naming (neighbour: Transactions) |
| JA-24 | S-U2's key map | neighbour only | (S-U2) |
| JA-25 | Green | owner-decided: drop Import's green | (Import, conventions §2) |
| JA-26 | "Agrees" and "matches" | applied (already "agrees") | (neighbours: Import, Transactions, S-U2, conventions §1) |
| JA-27 | Import's status shows reconciled through | neighbour only | (Import) |
| JA-28 | "Import a statement…" with the account | applied (the link sets Import's new parameter) | row menu (neighbour: Import) |
| JA-29 | Operation names | applied as declared departures (see the flagged call above) | B.2 (neighbour: conventions §4) |
| JA-30 | Link labels | applied | "Show in Investments" (neighbour: S-U2) |
| JA-31 | "Line" and "posting" | neighbour only | (conventions) |
| JA-32 | Digit grouping | owner-decided: per currency | (conventions §3) |
| JA-33 | Enter on a pair compares | applied | §3 groups; keyboard map (neighbour: conventions §5) |
| JA-34 | Steps and Show changes on Reconcile | applied | §3 |
| JA-35 | The agent marker | applied | details panel (neighbour: conventions §1) |
| JA-36 | ⌘↵ | neighbour only | (conventions §5) |
| JA-37 | Accounts' keys in conventions | neighbour only | (conventions §5) |
| JA keep | Delete account asks; structure changes always reviewed; dialog verbs; Reconcile's toast; Import's file-vs-file "off by"; "Matched" vs "Already in your ledger"; ⌥K "Keep it"; signed net-effect pills; Accounts-only reconcile; closed card refused | kept, with the reviewer's reasons | (conventions §1 and §5 gain the dialog-verb and ⌥K sentences) |
| JB-1 | `source_posting_index` | applied | `decisions.update`; findings; RC3b, RC4a must-not-pass |
| JB-2 | The record bound and the fallback | applied | B.4 (fallback and RR3 removed); AC5a, AC8 depend on TS9, TS10 |
| JB-3 | I4's family parameter | applied (Cleanest) | B.3 bounds (neighbour: Import) |
| JB-4 | The append core on the existing rows | applied (Cleanest) | B.4; RC4b (neighbours: Import, intent table) |
| JB-5 | TS32's storage | applied (Cleanest; joint Q2: TS32 owns it) | B.2 mirror additions; AC1b (neighbour: Transactions, BL-0122) |
| JB-6 | Transactions' check rows | applied (Cleanest) | `reconcile.status` mark only (neighbour: Transactions TS34) |
| JB-7 | Account documents' path, preview, name | applied | `propose_attach`; B.4; AC7b (neighbours: Transactions TS26, intent table) |
| JB-8 | Agent attach and first attachment | applied (Cleanest) | B.2; promotion (neighbours: Transactions TS31, shared-layer §2.4) |
| JB-9 | Review reasons | applied (Cleanest; joint Q3: yes) | B.2 (neighbours: shared-layer §2.4, BL-0499, Transactions TS6) |
| JB-10 | The rename map | applied (Cheapest: a stated limit; joint Q4 moot) | Rename preview; B.2; B.5; RR15 (neighbour: Import) |
| JB-11 | Shared record orders | applied (Cheapest: reorder, AC8 after TS5) | AC1a, AC8 (neighbour: shared-layer §7.2) |
| JB-12 | MoneyText's tone | applied | UI1c uses TS12 |
| JB-13 | One source for a closing | neighbour only (Cleanest) | (Transactions TS33, conventions §3) |
| JB-14 | I14's call | applied (Cleanest: Import sends `base`) | B.2 (neighbour: Import) |
| JB-15 | One grid, two families; ⌘Z; SaveBar label | applied (Cleanest) | §3 Steps; UI4c, UI4d (neighbours: Transactions TS37, TS18; Import I10) |
| JB-16 | One fact, one column | applied | AC1a (derived) |
| JB-17 | Identity-key writers | neighbour only | (Transactions) |
| JB-18 | I5's threshold | applied | B.3 (neighbour: Import) |
| JB-19 | The no-match link's owner | applied | route contract; UI2a (neighbours: Transactions, Import) |
| JB-20 | A held plan pushed out | applied | statechart row (neighbour: Import I4) |
| JB-21 | `broken_by` through `changes.list` | applied | `accounts.get`; B.9 |
| JB-22 | Ownership labels | applied | B.1 Ownership (neighbours: shared-layer §7.1, Transactions) |
| JB-23 | Replacing a statement checks the revision | applied | B.2 |
| JB-24 | UI4d depends on AC8 | applied | B.10 |
| JB-25 | Conventions departures | applied | Conventions line; B.2 names (neighbour: conventions §4) |
| JB-26 | The kernel's count | applied (separate from imports) | B.2, B.3 (neighbour: shared-layer §2.8) |
| JB-27 | `ledger_ends` and `last_line` | neighbour only | (Import) |
| JB-28 | Intent rows out of step | neighbour only | (intent table) |
| JB-29 | Code shapes | applied | B.2 |
| Joint Q1 | Several holders of one reconciliation | answered (safe default): one per account and commodity across all callers | B.2, B.3 |
| Joint Q2 | TS32's place | answered: TS32 owns the per-ancestor rows and the cleared sum | B.2 |
| Joint Q3 | One declared refusal subset | answered: yes, in shared-layer §2.4 | B.2 |
| Joint Q4 | The rename map in the trail | moot (JB-10 took the cheapest option) | — |

### Joint review (2026-12-11): changes for the neighbour designs
Every change the joint review puts on another design, `conventions.md` or the shared layer, for the two docs passes (`next`: Transactions, S-U2, conventions, shared layer, intent table, backlog; `lane/import`: Import). Each item: its id, the target section, and the exact change. Owner: "Apply all (Recommended)" unless an owner pick is quoted.

**Transactions (`design/specs/verticals/A-transactions.md`)**
1. **JA-1, JA-8** (Part A "One account", States, Finance meaning "Balance check"): on a Liabilities account the failing-check row reads "Balance check at the end of 2026-11-30 fails: the statement says you owe 1,212.65 EUR, your ledger says you owe 1,152.65 EUR: off by 60.00 EUR, your ledger says you owe less"; Assets keep "off by 60.00 EUR, the ledger has less".
2. **JA-8**: the failing-check row gets a link "Show in Accounts" (`/w/:ws/accounts?focus=<account>`), which focuses the account's row where ⌥B is; no reconciliation action on Transactions (D29 kept).
3. **JA-7** (One account, R2-D28 (a)): the row reads "Balance check at the end of 2026-11-30 (written 2026-12-01)"; its place is unchanged (after 11-30's postings).
4. **JA-14** (R2-D28 (d), the reconciled mark): a check fed by a `pad` reads "agrees: the difference was filled automatically (pad)" and the marks above it say the same in their accessible name; a `!` posting is never marked reconciled; marks are per currency (a posting is reconciled by its own commodity's newest passing check).
5. **JA-19** (Finance meaning "Opening, In, Out, Closing"): on a Liabilities account the footer's Closing adds the words ("Closing −1,212.65 (you owe 1,212.65)"), and its help says that In is payments and Out is purchases on a card.
6. **JA-2, JB-19** (Editing, R2-D10's text; Out of scope's BL-0494 line): the no-match text becomes "No account matches. Open new accounts before categorising. Open "<typed name>" on the Accounts page…", a link to `/w/:ws/accounts?new=<name>&open=<the row's date>`; when the name exists but opens after the row's date: "<name> opens on <date>, after this line. Change its open date on the Accounts page…" (`?edit=<name>&open=<row date>`); after the save, ⌘[ returns focus to the cell with the new account offered first. AccountCombobox's text is changed once (Accounts' UI2a); **close BL-0494** (its dialog half not wanted, owner Q12; its draft half done by J-D2).
7. **JB-5** (B.2.2 `transactions.list` `balance_after`; B.2.8; TS32): TS32 stores per-ancestor rows `(account, commodity, date, order, units, cleared_units)`: the running balance of each ancestor account with its sub-accounts, and a cleared running sum (excluding `!` postings), indexed on `(account, commodity, date)` and `(account, commodity, units)`; Accounts' `accounts.balances`, `reconcile.find_agreement` and the agreement series read them. TS32 comes before Accounts' AC1a in the mirror order.
8. **JB-6** (TS34; Part A One account): `transactions.list` in one-account mode answers the account's `balance` rows itself (every check of the account and its sub-accounts in the page's dates, in Beancount's order, pass or fail from the mirror's `passed`, "off by" in JA-1's words); `reconcile.status` supplies only the reconciled-through mark. TS34's dependency "A2" becomes Accounts' **RC1**.
9. **JB-7** (B.2.2 `documents.read`; TS26): `documents.read` also accepts a directive target `{kind: document, account, date, key_digest}` (an account's `document` directive), with the same confinement, link and `..` refusals and security tests; still window only.
10. **JA-23, JB-7** ("Where an attached file goes"): the naming rule covers account documents: `documents/YYYY/YYYY-MM-DD-<account-last-segment>-statement-<hash8>.<ext>` for a statement attached from Reconcile, and `-<account-last-segment>-<hash8>` for another account document; the stored value is relative to the folder of the file holding the directive.
11. **JB-8** (B.2.4 Promotion; TS31): the check widens from "a `txn.batch` plan with an attach part" to "any plan with a create part" (covering `recon.proceed` with an attached statement and `doc.account-attach`).
12. **JB-13** (TS33; Finance meaning): the one-account footer's Closing reads TS32 at the period's end and Opening at the day before the start, so the tree's balance and the footer have one source; computed balances use the scale rule of conventions §3 (JB-13 below).
13. **JB-15** (B.2.3 the `DraftStore` port and step table; TS37; TS18): TS37's port takes **an operations table per family** (`import`: `import.drafts.update`, `import.add_blank`, `import.drafts.fill_suggestions`; `reconcile`: `reconcile.drafts.update`, `reconcile.add_blank`, `reconcile.drafts.fill_suggestions`), and its step table lists Reconcile as a second mode whose page owns one combined undo stack (decisions plus grid steps; ⌘Z undoes the last of either). TS18's SaveBar takes its label ("Save N transactions ⌘S" by default; Reconcile passes "Save and mark reconciled through <date> ⌘S").
14. **JB-17** (B.2.4, B-J19): "only `import.commit` writes it" becomes "only Import's and Reconcile's producers write it (`import.commit`, `recon.proceed` and the append core of `import.settle-pending`/`import.link-element`); `txn.batch` refuses".
15. **JB-22** (B.2.6 or B.2.9): TS4's transaction builder (shared `ledger/`) and TS37's hooks in `components/app/table` are flagged as shared steps for the integrator.
16. **JA-26** (One account, R2-D28 (b)): "= statement" becomes "agrees with the statement".
17. **JA-12** (Bulk edit/Delete, for the record): no change; Reconcile now direct-saves deletes as Transactions does.

**Import (`design/specs/verticals/A-import.md`, `lane/import`)**
1. **JA-2, JB-19** (Part A item 4, the category cell; board 2b's Account choice "Which account is this statement for?"): both show the no-match link with Transactions' words; in the category cell it opens `/w/:ws/accounts?new=<name>&open=<that line's date>`; in the anchor choice `?new=<name>&open=<the file's earliest line>&ofx=<the file's ACCTID>&currency=<the file's currency>`; the "opens later" case as Transactions item 6; ⌘[ returns to the control with the new account offered first. Built in I10.
2. **JA-4** (Flow 1 step 7; board 2a's "Last import" line; I10b): the line adds one "Reconcile <account> with this statement…" per saved file that stated a closing balance on an Assets or Liabilities account; before the session is deleted it hands over `{path, rule, account, period, closing}`; with no path known (the path rule, T10/D18) the link opens Reconcile with period and closing filled and asks for the file. This is Accounts' UI6 on the receiving side.
3. **JA-9** (B.2 `import.stage_rows`): `statement: {opening?, closing?, as_of?}` is the one statement shape for both stage families, and the declared `sign` covers opening and closing as well as rows: a closing that agrees only with the opposite sign answers `SIGN_CONTRADICTS_BALANCE`.
4. **JA-13** (owner: "Several ids allowed (Recommended)"; job 15; B.2 `accounts.propose_edit` row; I14): "Remember this bank account" offers **"Add as another id"** when the account already holds a different OFX id (no refusal); when another account holds the id it says "<account> already uses this OFX account id." with **"Open in Accounts"** (Edit). Detection matches an id that is any element of an account's `ofx-bank-id` set. CAP-IMP-OFX-DETECT's v04_note gains "several ids per account (ADR-0026 amendment)".
5. **JA-25** (owner: "Drop Import's green (Recommended)"; board 2b's status sentence, Part A item 1, D8): the status sentence of a file whose rows agree with its Balance column is plain text, not green; red and amber unchanged.
6. **JA-26** (status sentences): "matches the statement's balance" / "every row matches the file's Balance column" become "agrees with …"; "matches" stays for pairing lines.
7. **JA-27** (IC13's status sentence; I4b): adds "· reconciled through 2026-02-28" from `reconcile.status` when the account has a passing check.
8. **JA-28** (Part A items 1-2; I10): a link parameter `?account=<name>` on `/w/:ws/import` fills the Account choice of the next file when detection finds none, and never overrides a detected id; Accounts' "Import a statement…" uses it.
9. **JA-16, JB-18** (B.2 Matching; I5): I5 defines the payee-likeness "alike" threshold (a rule key with its default) and a mode parameter (`import` | `reconcile`); in `reconcile` mode a possible duplicate is a match marked "Probably the same line", and a transfer counterpart is a match (JA-5); Import's own outcomes are unchanged.
10. **JA-18** (B.2 "The statement check"): the same-day group function is exported for Reconcile's closing and day-ends (one function, owned by Import).
11. **JB-3** (B.2 "The session"; I4's row and brief): I4 takes a **family parameter** from the start: the folder (`import-sessions`, `reconcile-sessions`), the kernel count key, one statechart table per family (Import's and Reconcile's, as A-accounts B.3), the fold keyed by "edit target" (a `draft_id`, a ledger target with its `key_digest`, or a pair) rather than `draft_id` only, and the queue map's entry evicted when its session has no queued call (recreated per call), replacing "removed at commit, discard or close". `SESSION_TAKE_OVER_REFUSED {why}` gains `window_has_one_for_this_account` for the reconcile family.
12. **JB-4** (B.3 "Not written by this vertical"; I15; BL-0487): one line: "The append core that `import.settle-pending` and `import.link-element` need is built by A-accounts' RC4b (used inside `recon.proceed`); I15 and BL-0487 reuse it." `import.commit` stays inserts only.
13. **JB-10** (B.2 Matching, revalidation): on a ledger version change, a draft whose category account is no longer open (renamed, merged, closed) returns to `needs: category` with "<old> is not an open account any more."; an anchor account no longer open makes the source row say so and blocks Save until another account is chosen.
14. **JB-14** (B.2 last row; I14): I14 reads `accounts.get`'s `open.key_digest` and sends it as `base` in `accounts.propose_edit {account, base, add_bank_ids}`; it adopts `ACCOUNT_META_CONFLICT {key, why: taken_by, account}` with item 4's words; I14 depends on Accounts' **AC3** (not the mutator); CAP-IMP-OFX-DETECT's write half: the operation is AC3's, the UI is I14's.
15. **JB-15** (B.5; I10): I10 implements the `DraftStore` port's `session` side with TS37's per-family operations table.
16. **JB-20** (B.2 "The session" statechart; I4): adds the row "`proposed`, the held plan gone from the plan store (`PLAN_UNKNOWN`, `PLAN_EXPIRED`) → `reviewing`, 'Preview again'".
17. **JB-27** (B.2 "The statement check", `ledger_ends`; I4b): `ledger_ends` reads `accounts.list`'s `last_line` once it exists (one mirror query for one fact).
18. **JB-28** (intent table, owned with Import): `import.commit`'s `meta` drops `original` and `statement-amount` (Import's design writes neither); `import.bank-id-migration` is marked **cut** (CAP-IMP-OFX-MAPPINGS is cut; no slice owns it).

**S-U2 (`design/specs/verticals/S-U2-changes-activity.md`)**
1. **JA-1** (Words; ChangeView's broken-balance sentence; the band; the bell; Finance meaning): drop the signed "off by" everywhere; the sentence reads "Checking at the end of 2026-11-30: the statement says 4,210.00 (your ledger agreed); after this change your ledger has 4,150.00: off by 60.00 EUR, the ledger has less" (Liabilities: "… off by 60.00 EUR, your ledger says you owe less"); the band reads "An agent's change broke a reconciled balance. Claude Desktop, <when>: Liabilities:Card at the end of 2026-11-30, off by 100.35 EUR, your ledger says you owe more." Remove the definition "off by = after − statement": off by is statement minus ledger, said in words (conventions §3).
2. **JA-3** (Activity page actions, detail page buttons, keyboard map): "Next not reviewed" moves from ⌥N to **⌥J**. The UI is built (S0263, S0257), so this needs **its own small slice** (keys, labels, help, e2e), proposed as a backlog row on `next` ("Activity: Next not reviewed ⌥N → ⌥J, conventions §5").
3. **JA-6** (ChangeView; the Activity filter; Words): ChangeView gains a **"Ledger entries"** group (Added, Changed, Removed: balance check, open, close, pad, note, document) in words such as "Balance check at the end of 2026-11-30: 6,992.00 EUR", "Opened Liabilities:Card:HDFC on 2026-12-11 (EUR)"; a rename shows the headline "Renamed A → B (3 accounts, 1,204 lines)" in place of net-effect pills; "No balance changes: only text, dates or tags changed." becomes a sentence that names what changed ("No balance changes: an account was opened."); the Account filter also matches the accounts of directives and both the old and new names of a rename. Built with Accounts' AC8.
4. **JA-21** (Undo's refusal): for a structure change (rename, merge), the refusal "a later change touched …" offers "Rename it back…" / "Merge cannot be undone now; the lines can be moved back with Merge into…", opening Accounts' dialog filled in reverse (a new change).
5. **JA-22** (Who column; "Not reviewed"): a taken-over agent import or reconciliation is recorded "Read by Claude Desktop, saved by You" and is reviewed (the person pressed Save); the band never shows it.
6. **JA-24** (keyboard map): `/` becomes ⌘F and `.` is dropped (Shift+F10 opens the ⋯ menu), as R2-D1.
7. **JA-26** (Words): "the ledger matched it" becomes "your ledger agreed".
8. **JA-30** (the ⋯ menu): "Show transactions" becomes "Show in Transactions".
9. **JB-9** (B.2, the record): the trail record gains `review_reasons` (with payloads) in TS6's record change; Activity's detail page lists them in words.

**conventions.md**
1. **JA-1** §3: "**Off by**: the ledger is the subject, and the difference is statement minus ledger, in words: Assets 'off by 60.00 EUR, the ledger has less' / 'more'; Liabilities 'off by 60.00 EUR, your ledger says you owe less' / 'more'."
2. **JA-19** §3: "In a sentence or a status, a Liabilities balance is the signed figure followed by '(you owe X)' or '(in credit X)'; a table cell stays signed, with the words in its accessible name."
3. **JA-32** §3 (owner: "Per currency (Recommended)"): "Digit grouping is per currency, whatever the computer's locale: INR (and NPR, PKR, BDT, LKR) lakh-crore, others in thousands (`domain/format.ts`)."
4. **JB-13** §3: "A computed balance or total shows the commodity's display precision from the ledger (`dcontext`), or the largest written scale of its inputs when larger; never rounded below a written amount."
5. **JA-2** §1: "**No account matches**: the text 'No account matches. Open new accounts before categorising. Open \"<name>\" on the Accounts page…', a link to New account filled in; ⌘[ returns to the field with the new account offered first; an account that opens later reads '<name> opens on <date>, after this line. Change its open date on the Accounts page…'."
6. **JA-7** §1: "A balance check is always named by the end of the day it confirms ('the check at the end of 2026-11-30'); its written date appears in details only."
7. **JA-5** §1: "'The other half of a transfer' means already in the ledger; on Import it is left out, on Reconcile it is a match."
8. **JA-14** §1: "**Reconciled**: dated on or before the end of the day a passing balance check of the same commodity confirms; a pad-fed check says 'the difference was filled automatically'; a `!` line is never reconciled."
9. **JA-16** §1: "One matcher and one set of thresholds (Import's I5); 'possible duplicate' (Import) is about saving twice, 'probably the same line' (Reconcile) about pairing."
10. **JA-26** §1: "'Agrees' for a balance against a balance; 'matches' and 'matched' for pairing lines."
11. **JA-31** §1: "A **line** is one posting on an account, as a statement shows it; 'posting' appears only in the grid's editing actions (Add posting)."
12. **JA-35** §1: lift S-U2's agent marker: "An agent's work shows the agent icon with its name; '(agent)' where only text fits."
13. **JA-6** §1: "Every change's summary names its act in the toast's past tense ('Opened …', 'Renamed …', 'Reconciled … through …')."
14. **JA keep** §1: "A dialog that does one act names the act ('Open account', 'Close account', 'Merge', 'Delete', 'Set aside'); 'Save' stays for drafts and for Reconcile ('Save and mark reconciled through <date>')."
15. **JA-17** §6 (extends B-J2): "Count words are the plan's: added, changed, deleted, and 'balance check written'; a page's own words ('fixes') stay in its working area, never in a toast."
16. **JA-10** §6: "**Cannot tell** is the same for every staged state: the rows read 'Saving…' and refuse edits, Discard waits for the outcome, the plan is held, the next Save checks first."
17. **JA-22** §6: "A taken-over agent state is 'Read by <agent>, saved by You', reviewed."
18. **JA-9, JB-25** §4: "One statement shape for stage calls: `statement: {opening?, closing?, as_of?}`, signed by the call's declared `sign`." and "**Reads of one aspect** of an area may be `area.<aspect>` (`transactions.totals`, `transactions.scope_marks`, `accounts.balances`, `accounts.usage`, `reconcile.status`); a task-level read keeps the name its ADR gives (`reconcile.find_gaps`, ADR-0073; `reconcile.find_agreement` follows it)." Add the directive reference: "A directive that is not a transaction is referenced `{kind, account, date, key_digest}`" (T30 of the persona review).
19. **JA-3** §5: the ⌥N row reads "New <the page's thing>: New transaction (Transactions, Import, Reconcile's lines), New account (Accounts)"; the ⌥J row reads "Next needing you, on every page (Activity: next not reviewed)"; delete the "Not yet settled" note.
20. **JA-33** §5: "Enter on a paired line compares (the letters of its choices work inside the comparison)."
21. **JA-36** §5: "⌘↵: the primary action of the focused dialog or step (save from the review; Open account; Compare)."
22. **JA-37** §5: rows for ⌥B Reconcile… (Accounts), ⌥L Add balance check… (Accounts), ⌥Y take the proposed fix (Reconcile), ⌥P pair or unpair (Reconcile), ⌥F choose a file (Import, Reconcile), ⌥H Show in Activity (Transactions, Accounts), `*` and type-ahead (Accounts' tree), ⌘E posting editor (Transactions, Reconcile).
23. **JA keep** §5: "⌥K on a line marked for delete reverts the delete; on Reconcile it keeps a ledger line as it is ('Keep it (unexplained)')."
24. **JA-25** §2 (owner: "Drop Import's green"): "There is no green: a passing state is plain text."
25. **J12's registry, JB-9** §6: "Review reasons are one registry, shared-layer §2.4 item 3: (1) breaks a reconciled balance, (2) a new ledger error, (3) rows not on screen, then each page's additions with their payloads."

**Shared layer (`design/specs/shared-layer.md`) and other `next` records**
1. **JB-9, joint Q3** §2.4 item 3: list the whole `review_reasons` set with payloads: `rebase`, `scope_count_changed`, `first_attachment {}`, `attach_by_agent {paths}`, `possible_duplicates {count}`, `statement_off {sources}`, `agent_read {sources}`, `agent_reconcile {read_by_agent}`, `write_off {amount, account}`, `account_structure {kind}`; and **one declared subset that refuses an agent's apply**: `agent_read`, `agent_reconcile`, `attach_by_agent`. BL-0499 implements that subset once (amend its text). *(Dropped 2026-12-12 by ADR-0076: no reason refuses an agent's apply; BL-0499 closed.)*
2. **Joint Q1, JB-26** §2.8: the reconcile family: "one per (account, commodity) across all callers; a non-holder gets `RECONCILE_IN_PROGRESS {held_by}` with no id; the window may take an agent's over; AI: 4 per client, separate from imports"; queue-map entries are evicted when the session has no queued call (JB-3).
3. **JB-11** §7.2: the orders: mirror TS1, BL-0122 (with Accounts' indexes, JB-5), TS32, AC1a, Import's; protocol TS5, AC8, TS28, Import's; trail TS5, TS6, TS9 and TS10, I8, AC8, I12.
4. **JB-22** §7.1: lane A also owns `ledger/producers/balance_*.py` and `features/reconcile/`; `reconcile.*` operations live in `importing/` (owner: "Inside Import").
5. **T30 (persona), JB-6** §2.7: the `reconcile.find_gaps` example's input becomes `{session_id, cursor?}` and its output fields A-accounts B.2's (`check_offered`, `why_not`, `findings`); `reconcile.status` answers the mark only.
6. **JB-5** backlog BL-0122: the lane-A index list gains TS32's `(account, commodity, date)` and `(account, commodity, units)` indexes and Accounts' `key_digest` lookups.
7. **JB-28, JB-7, JB-4, JA-13** intent table: `import.commit` meta drops `original`, `statement-amount`; `import.bank-id-migration` cut; `doc.account-attach` intent "path relative to the folder of the file holding the directive", `files` naming the copy step; `import.settle-pending` producer note names RC4b's append core; `account.edit` intent adds "an `ofx-bank-id` set appended to or reduced by exactly the listed ids".
8. **JA-13** ADR-0026: record the amendment text above. CAP-IMP-OFX-DETECT: v04_note gains "several OFX ids per account; 'Add as another id' (owner, 2026-12-11)".
9. **JA-3** backlog: a new row for S-U2's ⌥N → ⌥J slice (S-U2 item 2).

The list has 78 items: Transactions 17, Import 18, S-U2 9, conventions 25, shared layer and other records 9.

---

## The mock-up (boards to make; not built)
A rendered, self-contained page like Import's (`assets/A-accounts/mockup.html`), invented data only (the example ledger of Finance meaning, plus INR accounts with lakh grouping and a brokerage account with fund units), in the approved look (visual-language tokens, Transactions' grid). **Identical content across the faithful and re-imagined options** (roadmap §3.3, ADR-0071). Each board's notes name the parity items and fixes it covers.

1. **Faithful: the Accounts page as v0.3, in v0.4's look.** Header and subtitle, the period chips with From/To, search, Type and Status selects, "+ New Account", Expand All / Collapse All, the columns Account Name, Type, Status, Currencies, Balance (ⓘ), Actions (five icons), the drawer open on Checking. Same accounts and figures as board 2. Shows what changes when compared with board 2.
2. **Re-imagined: the Accounts page.** The header with New account; the strip (EUR, INR, "Also held"); the attention line; the filter bar with the header line in words; the tree one level open, Checking focused with its ⋯; the Reconciled column with each state (through, fails, in progress, never, two currencies); a closed account with money left; a parent with "(own lines)"; "+3" open on the brokerage row; the root totals' help open (**[Q22]**).
3. **The details panel** (re-imagined), on Checking: balance with the pending part, reconciliation per currency, balance checks (one passing, one broken by an agent's change with Show in Activity), details with bank ids and investment keys, notes, documents (one missing), budget, links. Beside it, the faithful drawer of v0.3 with the same content.
4. **Open and edit** (both options): New account with Parent and Name and the live full name, Currencies "Any currency", the starting balance with "Balance it against", bank details; its validation states (with the sign rule's refusal, **[L3-11]**, and the name refusal text, **[L3-04]**); New account opened from FR3's link, name and open date filled in; Edit with the advice line ("12 lines are dated before the new open date"); the faithful v0.3 Create/Edit dialog with the same fields.
5. **Close and delete** (both options): Close with the three advice lines; Delete with the all-time preview, the no-default choice (Move to… / Delete those transactions too) and its acknowledgement list, Close instead, Cancel focused; v0.3's Close and Delete dialogs (the default-ticked checkbox) for comparison.
6. **Rename or move and Merge into**: the field and parent picker, the review dialog's lists and counts; "That account exists. Merge into it instead?".
7. **Balance check**: the add dialog with the live difference, two currencies, the pad option; the faithful v0.3 Balance Assertions dialog with the same checks.
8. **Reconcile, step 1 (statement in):** the three tabs (file with Import's source row and the closing field "confirm or correct"; read by your agent with Copy request; paper with end date, closing and the optional opening), the currency choice; the agent's live reconciliation on the account row.
9. **Reconcile, the review** (the worked example): the agreement sentence and day strip (agrees to 2026-11-07, first difference on 11-08), the arithmetic bar, the groups (pending, amounts that differ, on the statement only with categories, in your ledger only with Delete / Move / Leave, crosses the end, matched collapsed), the write-off row in its second state (0.37), the SaveBar "Save 4 fixes and mark reconciled through 2026-11-30 ⌘S".
10. **Reconcile, paper** (**[D15]**): the same review table with every line in group 4, "On the statement" (⌥Y), the bar's "On the statement so far", one unmarked suspect, "New transaction" (⌥N, a line the statement has; **[JA-3]**); **[Q1]** "Find when your ledger had…" with two candidate runs and "Start from the end of 2026-10-31".
11. **Reconcile, saving and after:** the direct-save toast, the review dialog with its why-line (deletes, write-off), the account row afterwards; Discard's confirm; the resume state with a decision marked "Changed since you decided"; **[D20]** the gym line marked "Wait for the bank", "Save 3 fixes ⌘S" with "1 line still pending", the toast "Not marked reconciled: 1 line is still pending. Your next statement will settle it.", the row "Reconciled through 2026-10-31 · 1 line waits for the bank", and December's group 1 settling it; the unticked "Keep this statement with Checking" (**[D14]**); Enter's choice menu (**[D4]**); a card account's bar in owe words (**[D1]**).
12. **States and keys:** the empty ledger, empty filters, a failed re-read, balances failing alone, the pending-blocks-the-check state, "the day has not ended"; the two keyboard maps.

The faithful option has no reconciliation screen (v0.3 had none, V 9.22); boards 8-11 are drawn once, with board 7's faithful half showing what v0.3 offered instead.

---

## Discussion points: the decided record, and what is still open

### Decided (owner, 2026-12-11)
Each question as asked, the option the owner picked, and what it means here. The options not picked are no longer live and are not repeated; the full first-draft text is in the private archive's session record.

- **Q1. How does Finzytrack find "the last date the balances matched"?** Picked: **"Also search history"**: the newest passing check (ADR-0028's boundary), plus the statement's day-end balances when it prints a running or opening balance, plus a search of the ledger's history for the days its balance equalled an amount you type. The search offers candidates; you choose one; nothing is picked silently.
- **Q2. A line in your ledger the statement does not show.** Picked: **"Also keep as pending"**; revisited after the reviews: **"Save, no waiting (Recommended)"**. The choices are Delete, Move to the date it cleared (`txn-date` kept), Move to another account (L4 §4), Pair with…, Wait for the bank (mark pending) and Keep it (unexplained) (D11's names). Saving with a line waiting for the bank saves the fixes, sets `!` (FR4) and ends the reconciliation: "Not marked reconciled: 1 line is still pending. Your next statement will settle it." No waiting state.
- **Q3. Which differences count?** Picked: **"Amount; date if crossing (Recommended)"**: the amount always; the date only when the two dates fall on opposite sides of the statement's end; payee never.
- **Q4. Writing off the residual.** Picked: **"Adjustment, pad offered (Recommended)"**; revisited after the reviews (D19): **"Adjustment only (Recommended)"**: Reconcile's write-off is the adjustment line only; `pad` stays in Add balance check.
- **Q5. An agent's reconciliation.** Picked: **"Waits for you (Recommended)"**: the agent prepares it, you save it in the window (`agent_reconcile`); a plain balance check on an account that already agrees it may save. **Reversed** by the owner on 2026-12-12, in session: "For AI changes, let's go with B." (ADR-0076): the agent saves its reconciliation itself, marking the account reconciled only when the statement's balance agrees; you review it afterwards in Activity.
- **Q6. The balance check part of Save.** Picked: **"On by default (Recommended)"** (ADR-0028's auto-accept kept for this flow): "Save 4 fixes and mark reconciled through 2026-11-30"; a balance read from a file is confirmed in its field first.
- **Q7. Starting balance.** Picked: **"Opening transaction (Recommended)"**.
- **Q8. Income and Expenses.** Picked: **"One tree (Recommended)"** (CAP-ACCT-PERIOD-BAL's model, Equity fixed).
- **Q9. Where you stand.** Picked: **"Per currency (Recommended)"**, in units, no conversion.
- **Q10. Tick-off.** Picked: **"On this computer (Recommended)"**; the paper path is now the same review table (D15), its marks kept in the open reconciliation on this computer.
- **Q11. An agent opening an account.** Picked: **"Yes, like any change (Recommended)"** (INV-15 and ADR-0073 as they read).
- **Q12. "New account…" in pickers.** Picked: **"Go to Accounts"**: no picker item; accounts are opened on the Accounts page; CAP-ACCT-NEW-FROM-PICKER is cut and BL-0494 closed (Capabilities).
- **Q13. The key for New account.** Picked: **"⌥N (Recommended)"**; conventions §5's ⌥N becomes "New <the page's item>".
- **Q14. Import's link.** Picked: **"When it has a balance (Recommended)"** (BL-0500, UI6).
- **Q15. v0.3's Account statement dialog.** Picked: **"Use Transactions (Recommended)"**: dropped; Enter opens Transactions' one-account mode.
- **Q16. Notes and documents.** Picked: **"Changes with Undo (Recommended)"**: no confirm on detach.
- **Q17. Currencies.** Picked: **"Declare from form (Recommended)"**: "Declare a new currency…" in the account form only; the rest is Investments'.
- **Q18. Stamping matched lines.** Picked: **"Later, with BL-0487 (Recommended)"**.
- **Q19. Hide without closing.** Picked: **"No, close it (Recommended)"**.
- **Q20. A finer account type.** Picked: **"None needed (Recommended)"**.
- **Q21. Rename and rules.** Picked: **"Offer to update (Recommended)"**: after a rename, "2 import rules and Settings' uncategorised account name Assets:Old. Update them?" as a second change (needs Import's I12 config writes).
- **Q22. A computed earnings line under Equity.** Picked: **"Leave it out"**: no computed line; the page's help says why the root totals do not add to zero (Finance meaning 15).
- **Q23. Activity's rows for account changes.** Picked: **"Plain-word rows (Recommended)"** (BL-0475, AC8).

### Follow-on points FR1-FR4 (decided, owner, 2026-12-11)
- **FR1. Where a waiting reconciliation keeps its statement balance.** Picked: "On this computer (Recommended)". **Superseded** by "Save, no waiting": there is no waiting state to store.
- **FR2. A newer statement while one waits.** Picked: "Both kept". **Superseded** by "Save, no waiting" (the technical review's T1: a line kept pending blocks every later check until it is settled, so "each finished on its own" could not hold). The next statement settles the line in its group 1.
- **FR3. "No account matches."** Picked: **"Link to Accounts (Recommended)"**: the text links to New account on the Accounts page with the name and, from the kept lines, the open date filled in.
- **FR4. What "Wait for the bank" writes.** Picked: **"Set ! (Recommended)"**: the flag `!` in the same save, removed by Undo (kept under "Save, no waiting").
- **FR5. Merge or Delete moves lines into an account that does not allow their currency, or opened later.** Settled by "Apply all" (owner: "Merge/Delete onto a later-opened target gets 'Also open from <date>' falling back to advice (R5 pattern)"): a ticked "Also allow USD on …" and "Also open … from …" in the same change; unticked, the lines are advice (ADR-0067).
- **After the persona reviews:** Q2 and Q4 revisited (above); the code home "Inside Import"; D13 "One at a time"; D14 "Offer it, unticked"; D29 "Keep Accounts-only"; everything else "Apply all" (Reviews, "Persona reviews (2026-12-11)").

### Open points
None. The owner's picks after the persona reviews and the joint review settle every item; the docs passes apply the neighbour change list next.
---

## Neighbour designs (for the joint review)
*The joint review ran on 2026-12-11; every change it puts on these designs is listed in Reviews, "Joint review (2026-12-11): changes for the neighbour designs". The seams below are kept as the record of what was read.*
- **Transactions** (`A-transactions.md`): Enter lands in its one-account mode (account plus sub-accounts, the period; `account_match: subtree`), which owns the register, the running balance and the checks between rows (it has no reconciliation action: owner 2026-12-10, and D29, "Keep Accounts-only"). This design reuses its grid's import mode and `DraftStore` (TS37), SaveBar (TS18), the transaction builder and whole-entry edits (TS2-TS4), the copy-file step (TS27-TS28) and `DocumentPreview`. **Seams named by the reviews:** **[T15]** this design reads TS32's `balance_after` for every day-end (balances, the agreement series, the history search) and adds no cache; which operation answers Transactions' balance-check rows between the register's rows (A-transactions TS34 expects `reconcile.status`; this design lists checks in `accounts.get`) is to settle; **[T29]** Reconcile's `deletes` review reason forces the review for deletions that Transactions direct-saves: align them under a single rule; **[T11]** a rename's `targets` map for kept drafts; the account field's stated limit and FR3's link (Q12); "pending" as a transaction-level `!` (RR7, T10); ⌥N's meaning (Q13); the reconciled mark fed from `reconcile.status`.
- **Import** (`A-import.md`, `lane/import`): Reconcile lives **inside `importing/`** (owner: "Inside Import"; ADR-0028) and shares Import's readers, rules, matcher, `stage_rows` checks, categorizer and session store (a second family). **Seams named by the reviews:** **[T12]** the reconcile family in I4's store and the kernel's family count (BL-0498), with no file moves; **[T34]** `accounts.propose_edit`'s `overwrite` defaults to false so I14's `{account, set_meta}` never overwrites; "another account has this id" is a detail of `ACCOUNT_META_CONFLICT`; I10's `DraftStore` `session` side takes the family as a parameter; `ANCHOR_NOT_OPEN` in `reconcile.statement.stage`; **[T4]** one shared settle producer for `import.commit` (I7) and `recon.proceed`; **[D12]** transfer halves: Reconcile's group 3 inherits Import's transfer-counterpart detection (A-J10), and a date move or "Wait for the bank" on a transfer affects the other account (warned on the finding); also Q14 (the link after Save, BL-0500), Q18 (BL-0487 once for both), L4-10 (Import's commit lists a line dated before its account's open as advice), "possible duplicate" in Import is "matched" in Reconcile only when the payee is alike (T5).
- **S-U2, Changes and Activity:** every write here is one change with Undo once; ⌥H opens Activity filtered to the account's subtree; a balance check broken by an agent shows on the account's panel with Show in Activity. Seams: BL-0475's rows with the protocol and trail format bumps (Q23, AC8, T23); the review reasons `account_structure`, `agent_reconcile`, `deletes`, `write_off` joining §2.4 item 3's list (`failing_check` dropped, T29); no refusal in `changes.apply` (ADR-0076; BL-0499 closed), `agent_reconcile` a flag; ⌥N on Activity remains an open conventions item.
- **Investments** (not designed): **Accounts** keeps every account in the tree with its units, opens, edits, renames, closes and reconciles cash; it shows recognised investment keys in the form (served by the backend's vocabulary, which Investments may extend) and links "Show in Investments" (**[JA-30]**). **Investments** owns prices, value, net worth in one currency, lots, cost basis, gains, booking-method changes on accounts with sales (`inv.booking-method`'s preview), broker and fund reconciliation (ADR-0032), Open Deposit, Setup & Metadata, commodity metadata (Q17), and the consented key-spelling cleanup's investment keys (T18). The strip never converts (Q9).
- **Dashboards (lane B):** nothing beyond links; budgets are read in the details panel from lane B's read when it exists.
---

## Capabilities

**Cited** (from `design/capabilities.toml`): CAP-ACCT-TREE, CAP-ACCT-PERIOD-BAL, CAP-ACCT-FILTERS, CAP-ACCT-CARDS (cut), CAP-ACCT-CREATE, CAP-ACCT-EDIT, CAP-ACCT-RENAME, CAP-ACCT-MERGE, CAP-ACCT-DELETE, CAP-ACCT-CLOSE, CAP-ACCT-ASSERTIONS, CAP-ACCT-STATEMENT, CAP-ACCT-BREAKDOWN, CAP-ACCT-DRAWER, CAP-ACCT-DRILL, CAP-ACCT-DOC-COUNT, CAP-ACCT-CUSTOM-ROOTS, CAP-ACCT-NEW-FROM-PICKER (cut, Q12), CAP-DOC-ACCOUNT, CAP-RECON-STATEMENT, CAP-RECON-THROUGH, CAP-RECON-AUTO-ACCEPT, CAP-RECON-IMPORT-CHECK (its recording half stays BL-0486), CAP-RECON-ASSISTANT (assistant lane), CAP-IMP-OFX-DETECT (write half), CAP-AI-LEDGER-WRITES, CAP-UI-PICKERS, CAP-UI-MONEY-FORMAT, CAP-UI-GLOBAL-SEARCH, CAP-SET-ACCOUNTS (the uncategorised slot, Settings lane), CAP-INV-BOOKING-METHODS and CAP-INV-SETUP-META (Investments).

**Amendments proposed** (the owner's picks are in; applied to `capabilities.toml`, the backlog and `conventions.md` when this design is committed):
- CAP-ACCT-STATEMENT: "met by Transactions' one-account mode (Enter on an account); no separate dialog" (Q15).
- CAP-ACCT-TREE: the Reconciled column and the details panel's balance checks; expansion kept per workspace.
- CAP-ACCT-ASSERTIONS: the list moves to the details panel; several currencies per date; the live difference.
- CAP-DOC-ACCOUNT: attach and detach as changes with Undo; detach's confirm per Q16.
- CAP-RECON-AUTO-ACCEPT: in the reconcile flow, on by default (owner, Q6: "On by default (Recommended)"); Import's half stays off and deferred (BL-0486).
- CAP-DOC-ACCOUNT: v04_note "detach gets a confirm" becomes "attach and detach are changes with Undo; no confirm" (owner, Q16: "Changes with Undo (Recommended)").
- CAP-ACCT-PERIOD-BAL: v04_note drops "Retained Earnings and Net Income synthesized when totals are shown"; adds "no computed earnings line; the help says why the root totals do not add to zero" (owner, Q22: "Leave it out").
- **CAP-ACCT-NEW-FROM-PICKER: `v04 = "cut"`, `status = "cut"`, `release_blocking = "n/a"`, v04_note: "cut by the owner, 2026-12-11, on the Accounts design's Q12 ('"New account…" inside every account picker?'): 'Go to Accounts'. Pickers hold existing accounts only; accounts are opened on the Accounts page (A-accounts.md, Reviews)."** The intent row `account.create` drops it from `caps`.
- **BL-0015** (INV-15's enforcement): its "'New account…' acceptance flow" becomes "pickers offer existing accounts only, and the no-match text links to Accounts with New account filled in (FR3)" (**[L9 Q3]** superseded by Q12; **[L9-09]**).
- **L9-09**: drops its "'New account…' opens a blank form" half, quoting Q12 ("Go to Accounts"); its "existing accounts only" half is UI2's.
- **CAP-ACCT-PERIOD-BAL** (also): "include scheduled" is a custom period ending after today (**[L3 Q8]**, parity 3.4).
- **BL-0494** (opening a new account from the Transactions account field): closed. Its "Open account… in the field" half: not wanted (owner, Q12: "Go to Accounts"); its "draft kept across pages" half: done by J-D2 (A-transactions). Transactions' stated limit "open new accounts before categorising" stays, with FR3's words.
- **CAP-IMP-OFX-DETECT**: v04_note gains "several OFX ids per account ('Add as another id'; ADR-0026 amendment, owner 2026-12-11)"; its write half is Accounts' AC3, its UI Import's I14 (**[JA-13, JB-14]**).
- conventions.md §5: the ⌥N row reads "New <the page's item>: New transaction (Transactions, Import), New account (Accounts)" (owner, Q13: "⌥N (Recommended)", after "⌥N = New everywhere").

**New rows proposed** (area, capability, v04 `new`, milestone L-A, release-blocking yes unless said):
- **CAP-ACCT-WHERE-YOU-STAND** (Accounts): "Per currency, at the as-of date: what you have, what you owe, net; securities by units; one attention line (failing checks, reconciliations in progress, closed accounts with money left, the uncategorised account's lines), each part a filter" (IC1, Q9). writes none.
- **CAP-ACCT-KEYBOARD** (Accounts): "The tree as a WAI-ARIA treegrid: → ← expand and collapse, type-ahead, Enter shows in Transactions, ⌥O details, ⌥B reconcile, ⌥J next needing attention, ⌥H activity, ⌥N new account, ⌘⌫ delete; the Reconcile review's keys" (INV-33; ⌥L add balance check; on Reconcile, Enter's choice menu, ⌥Y take a fix, ⌥P pair). writes none.
- **CAP-ACCT-NOTES** (Accounts): "Beancount `note` entries of an account listed in its details, added and deleted as changes with Undo" (IC9, Q16). writes ledger (new intent rows `account.note-add`, `account.note-delete`).
- **CAP-RECON-TICKOFF** (Reconciliation): "From a PDF or paper statement: its period, closing (and optional opening) balance; the window's ledger lines in the one review table, each marked 'On the statement'; fixes from the same menus; the marks kept until saved or discarded" (IC4, Q10, D15). writes ledger (through `recon.proceed`).
- **CAP-RECON-AGREEMENT** (Reconciliation): "Where the ledger and the statement last agreed: the newest passing check; from a running or opening balance, the last agreeing day-end, with the days shown and timing differences marked; and a search of the ledger's history for the days its balance equalled an amount, offered as candidates the user chooses from, never picked silently" (IC3; owner, Q1: "Also search history"). writes none.
- **CAP-RECON-RESUME** (Reconciliation): "A reconciliation in progress is kept on this computer until saved or discarded; the account row and the sidebar show it; decisions on lines changed since are marked. Saving with lines waiting for the bank saves the fixes, marks them pending and ends the reconciliation without 'reconciled through'; the next statement settles them" (IC6; owner: "Save, no waiting"). writes none (machine-local state).
- **CAP-RECON-WRITE-OFF** (Reconciliation): "The unexplained rest written off in the same save as one adjustment line against an account the user picks; no `pad` in Reconcile (Add balance check keeps it)" (owner: "Adjustment only"). writes ledger.
- **CAP-RECON-MCP** (Reconciliation): "Agents reconcile through operations (`reconcile.statement.stage`, `find_gaps`, `decisions.update`, `propose_fix`, then `changes.apply`); the agent saves the result itself and marks reconciled only when the statement's balance agrees; you review it afterwards in Activity (Q5 as reversed by ADR-0076)" (ADR-0073 AI priority 3). writes ledger.
