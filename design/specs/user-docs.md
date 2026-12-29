# User-docs site structure for v0.4: design

- **Status:** picked. Draft 2 of the docs-structure pass (PROCESS.md §7 item 6; BL-1061), after a UX, documentation
  and finance review of draft 1; the owner answered its seven questions on 2026-12-26 (quoted in §2); committed by
  S1036. Where the text and a board differ, the text wins (the boards still draw a "What's new" page, which the owner
  dropped).
- **What it is:** the site's sections, page list, sidebar order, URLs, page templates and where each vertical's pages
  go. The skeleton slice builds the frame (BL-1124); the docs slices then write the pages, each into its own stubs.
- **Where the site lives:** the docs repository (`finzytrack-docs`), its `v0.4` branch until v0.4 is released
  (PROCESS.md §7 item 6). This file is the design; nothing here is a user doc.
- **Read at:** docs repo `main` at 74c24fa (live, documents 0.2.3) and `v0.4` at f789dfc; `next` at a1bf9558;
  `lane/import` at 191577eb; the 0.2 app on `release/0.2.x` at be762a9a (for the docs addresses it opens).
- **Mock-up:** [`verticals/assets/user-docs/mockup.html`](verticals/assets/user-docs/mockup.html) (mock-up 2): home,
  the whole sidebar, a task page, a reference page, a concept page and the keyboard page; yellow notes explain the
  choices; invented content. Its boards are listed in
  [`verticals/assets/user-docs/README.md`](verticals/assets/user-docs/README.md).
- **Neighbour designs:** every vertical design (each names its docs slice; §6.1), `platform-shell.md` (the Platform
  pages), `conventions.md` (the words: §1's "the AI Assistant", "an AI app", "an AI"; §3's signs; §5's keys).

## 1. The answer in short

- **Job-first.** Sidebar: **Start here** (install, first run, accounts, the routine, moving from an older version,
  update), **Everyday tasks** (how-to pages by job), **Understand** (concepts in plain words), **Page by page** (one
  reference page per page of the app, behaviour only), **Reference** (formats, files, keys, AI-app tools, running on a
  server), **Help** (FAQ, messages, cannot start, glossary), and **For developers** last, collapsed.
- **About 75 short pages**, one question each; today's site has 37 pages, several of 2,000-12,000 words.
- **The 0.2 app's links keep working.** The 0.2 app opens 13 docs addresses. Each of them redirects into a frozen
  copy of today's site at `/0.2/`; v0.4's pages on the same subjects get new addresses (Q3).
- **Keys from one source** (the app's key registry), shown in task steps, in each app page's Key column and on one
  keyboard page, through the `starlight-kbd` plugin, which picks Mac, Windows or Linux from the reader's system (Q4).
- **No "What's new" page** (Q5): what is new in a release is in its GitHub release notes. What a 0.2 or 0.3 user will
  miss (Register, the Query page, the setup wizard and the rest) is on "Moving from an older version", a one-time
  guide that does not go stale.
- **A skeleton slice comes first** (the sidebar, URLs, redirects, the key plugin, the link check), so the vertical docs
  slices, which run in parallel lanes, write into a fixed frame (§12).

## 2. The owner's questions and answers

Each with **Cheapest**, **Cleanest** and **Recommended**; the options not picked stay as the record.

**The owner's answers** (2026-12-26, question dialog, verbatim). Asked: "accept all seven recommendations? (1
job-first sidebar; 2 ~75 short pages; 3 freeze today's site at /0.2/ with the 0.2 app's 13 addresses redirected there;
4 the starlight-kbd plugin with keys generated from the app's registry; 5 a What's new page; 6 developer pages stay
collapsed at the bottom; 7 at most one screenshot per page, taken by the test suite.)" Owner: "As recommended for all,
except I'm thinking of not having any What's New page, because it'll either go stale or require constant maintenance.
The GitHub releases page will anyway have the details". So: Q1 (b), Q2 (b), Q3 (b), Q4 (b), Q6 (a), Q7 (b); Q5 (a):
GitHub release notes only. Applied with it (the orchestrator, 2026-12-26): the "where did Register, the Query page and
the wizard go" part that the What's new page was to carry goes to "Moving from an older version", a one-time guide.

**Q1. The site's shape.**
- (a) Keep today's groups (Guides, Views, Reference) and update pages in place. **Cheapest.**
- (b) Job-first: Start here, Everyday tasks, Understand, Page by page, Reference, Help (§5). **Cleanest. Recommended.
  Picked.**
- (c) Tasks and reference only; each screen's behaviour folded into its tasks.
- Why (b): readers arrive with a job, so tasks lead; the app needs one page per screen for its help link and its keys;
  reference stays behaviour only, as the owner asked. (a) keeps today's problems P1, P2 and P5 (§3).

**Q2. Page size.**
- (a) About 40 longer pages, one per area, with sections. **Cheapest** (fewer pages to keep).
- (b) About 75 short pages, one question each, a task within two screens. **Cleanest. Recommended. Picked.**
- Why (b): search and the app's links land on the answer, not on the top of a long page; each docs slice still writes
  only its own pages.

**Q3. People still on 0.2, and the 13 docs addresses the 0.2 app opens** (the 0.2.x line still gets releases).
The 0.2 app links to `/`, `/quick-start/#configuring-ai`, `/views/import/#ofx`, `/reference/ai-data-sharing/`,
`/reference/dashboard-recipes/`, `/reference/email-import-rules/`, `/reference/file-import-rules/`,
`/reference/ledger-rewrites/`, `/reference/multi-file-ledgers/`, `/reference/querying-data/`,
`/reference/reasoning-models` (string literals in its frontend and backend source), and
`/upgrade-notes/dashboards-step-format/` and `/upgrade-notes/seed-content/` (the startup tasks' `DOCS_PATH` values).
If v0.4's pages replace them, a 0.2 user who presses a help link reads about a different app. A GitHub tag cannot take
a redirect, so some frozen 0.2 copy on this site is needed whatever is picked.
- (a) Freeze today's site at `/0.2/`; v0.4 reuses the shared addresses for its own pages, each with one line "Using
  0.2? This page for 0.2 →". **Cheapest** (no new addresses).
- (b) Freeze today's site at `/0.2/` with a banner and out of search; all 13 addresses redirect into it (the home page
  stays v0.4's, with a "Docs for 0.2" link); v0.4's pages on the same subjects take new addresses (§5). About half a
  day in the skeleton slice. **Cleanest. Recommended. Picked.**
- (c) A versions plugin with a version switcher on every page, plus (b)'s redirects.
- Why (b): every address a 0.2 install opens keeps telling the truth about 0.2, and v0.4 is not released, so giving
  its pages new addresses costs only an edit to its designs' links. (c) adds a dependency for one frozen version.
- **Limit:** two of the addresses carry a section (`#configuring-ai`, `#ofx`). Whether the section survives the
  redirect depends on how the host serves redirects (a server redirect keeps it, a page that refreshes may not); the
  skeleton slice checks it on the host, and at worst the reader lands at the top of the right page.

**Q4. Keys: notation and source.**
- (a) Mac symbols only, with one line "On Windows and Linux, Ctrl for ⌘ and Alt for ⌥"; the keyboard page written by
  hand. **Cheapest.**
- (b) The `starlight-kbd` plugin (0.4.0, MIT, peer dependency `@astrojs/starlight >=0.38.0`; the site is on
  `^0.38.2`): it picks Mac, Windows or Linux from the reader's system, puts a picker beside the theme picker and
  remembers the choice across pages; a generator fills each key from the app's key registry, and the keyboard page and
  each app page's Key column are generated. About 0.5-1 agent day in the skeleton slice. **Cleanest. Recommended.
  Picked.** (Not confirmed from its docs: whether the choice also persists across visits.)
- (c) Our own key component: the same result as (b), with more to build and keep.
- Why (b): the registry already drives the app's own `?` list, so the docs cannot disagree with the app, and a
  Windows or Linux reader never has to translate a key.

**Q5. A "What's new" page.**
- (a) GitHub release notes only. **Cheapest. Picked** (the owner: it "will either go stale or require constant
  maintenance. The GitHub releases page will anyway have the details").
- (b) "What's new" under Start here, one section per release (0.4's says what is new, what changed and what is gone,
  with where each thing went); the release notes link to it. **Cleanest. Recommended.** Not picked.
- What (b) was for, and where it went: 0.2 and 0.3 users will look for the Query page, Register and the setup wizard;
  "Moving from an older version" answers them once (§5.1), and search finds it there (§10).

**Q6. Developer pages.**
- (a) Keep "For developers" last in the sidebar, collapsed. **Cheapest. Recommended. Picked.**
- (b) Move them to the source repository (README, CONTRIBUTING), with redirects. **Cleanest** (the site is for users).
- Why (a): it costs nothing, some users build from source, and the FAQ links to the backends page.

**Q7. Screenshots.**
- (a) None besides the home page. **Cheapest.**
- (b) At most one per task and app page, where the screen is new, taken by the app's test suite on the demo workspace.
  **Recommended. Picked.**
- (c) One per step. **Cleanest** for a first-time reader, but many pictures to keep current.
- Why (b): one picture tells a reader they are on the right screen; the steps carry the rest, and the suite keeps the
  pictures current.

## 3. What does not work well in today's docs (main)

Checked against `main` at 74c24fa.

| # | Problem | Example |
|---|---|---|
| P1 | **Organised by screen, not by job.** Reconciling, a starting balance or Undo have no page. | `views/` has one page per screen; "reconcil" appears twice on the whole site, both about budget figures adding up (`views/dashboards.md`, `reference/dashboard-recipes.md`). |
| P2 | **Screen pages list controls in screen order.** | `views/accounts.md`: "Filter Panel", "Action Icons", "Edit (pencil icon)", "Delete (trash icon)"; `views/transactions.md` opens with six filter tables. |
| P3 | **Very long pages.** | `reference/dashboard-recipes.md` 12,007 words; `email-import-rules.md` 4,991; `querying-data.md` 4,588; `quick-start.md` 1,741 (setup, four import methods, AI and queries). |
| P4 | **The home page is a feature brochure**; "Get started" comes after about 800 words. | `index.md` |
| P5 | **"Reference" mixes guides, concepts and behaviour.** | `reference/account-hierarchy.mdx` ("Principles and patterns for designing…"); `reference/index.md` calls Views "the conceptual overview". |
| P6 | **How-tos in the FAQ.** | `faq.md`: an international transfer in two currencies; a GST invoice with TDS. |
| P7 | **No keyboard documentation.** | Keys only in passing (`views/import.md:149`, `views/query.md:25`); no key list. |
| P8 | **Hover-only instructions.** | `views/accounts.md:64`, `views/dashboards.md:17`, `reference/auto-categorization.md:41`, `reference/dashboard-recipes.md:237`. |
| P9 | **Words v0.4 retires.** | "Register Transactions" (`views/import.md:176`, `reference/documents.md:70`); "Settings > AI" (`quick-start.md:28`, `reference/auto-categorization.md:10`, `reference/choosing-an-ai-model.md:71`) and "Settings → AI" (`configuration.md:170,180`, `reasoning-models.md:47,51`); v0.4 says Save and "Settings → AI Assistant". |
| P10 | **Float sums.** Amounts cast to `REAL` (`… AS REAL`, as in `SUM(CAST(amount AS REAL))`) on 59 lines of `main` and 60 of `v0.4`; a REAL sum is approximate (BL-1019). | `querying-data.md` (39 lines), `dashboard-recipes.md` (19), `quick-start.md` (1) |
| P11 | **Developer pages share the user sidebar.** | `development/building.md` 2,669 words; `other-backends.md` 1,950. |
| P12 | **Installation mixes three audiences.** | `installation.md`: per-OS install, command-line options, building from source, self-hosting with systemd. |
| P13 | **Pages that will be wrong for v0.4.** | `views/query.md` (the Query page is cut); `faq.md` "…stored in a single plain-text file?" (v0.4: a workspace folder, several files allowed); `ledger-rewrites.md` (0.2/0.3 re-rendered whole files; v0.4 changes only the intended text); `upgrade-notes/` (in-place upgrades; v0.4 copies your ledger in). |

What works and stays: the privacy and plain-text promises, the per-OS install and uninstall notes, the plain-language
explanations in the investments guide on `v0.4`, and the two v0.4 storage pages (§10).

## 4. Who reads it

| Reader | Arrives wanting | Reads first |
|---|---|---|
| **New user** | install it, get my numbers in, see where my money goes | Welcome → Install → First run → Accounts and categories → Set up your accounts → The everyday routine |
| **Daily user** | do one job now, or look up what a control does | search or Everyday tasks; Page by page from the app's "About this page ↗" |
| **AI user** (the AI Assistant, or an AI app such as Claude Desktop) | set up the AI Assistant; connect an AI app; know what each may change | Welcome's third door → AI in Finzytrack → its tasks |
| **Moving from an older version** | bring my ledger, rules and dashboards; know what moved or went | Welcome's second door → Moving from an older version |
| (Power user, a kind of daily user) | write a dashboard file, SQL or a rule | Reference |

## 5. The page tree and sidebar order

Type: **T** task, **C** concept, **R** reference, **H** home. Readers: N new, D daily, AI, M moving, P power. Titles
here are the titles everywhere (sidebar, page, links). "From" is the page on `main` or `v0.4` it starts from. "Slice"
is the docs slice that writes it (§6.1; rows in §12).

### 5.1 Start here (open; Previous/Next links follow this order)

| Page · URL | Type | Readers | Purpose | From | Slice |
|---|---|---|---|---|---|
| Welcome · `/` | H | N M AI | Three lines on what Finzytrack is; three doors: New to Finzytrack, Moving from an older version, AI in Finzytrack; a "Docs for 0.2" link | `index.md` (a fifth of it) | skeleton (BL-1124) |
| Install · `/start/install/` | T | N | Download, first launch and uninstall per OS (tabs), and what stays on your computer after you uninstall | `installation.md` (OS parts) | Platform (BL-1129) |
| First run · `/start/first-run/` | T | N | Open your ledger, start a new one, or try the demo; then "Give your accounts their starting balances" links to Set up your accounts | `quick-start.md` | WS11 |
| Accounts and categories · `/start/accounts-and-categories/` | C | N | The five kinds of account, a tree that stays useful, and "Why some balances are negative" | `account-hierarchy.mdx` | Accounts (BL-1127) |
| The everyday routine · `/start/everyday-routine/` | T | N D | Import often; about monthly, check each account's balance; Reconcile only when a check does not agree | new | EM16 + Accounts (BL-1127) |
| Moving from an older version · `/start/moving-from-an-older-version/` | T | M | L-Workspaces A.6's ten steps and the old-settings table; then **where things went**, once: Register (Import's review and Save), the Query page (SQL in dashboards, and the AI Assistant), the setup wizard (First run), the upgrade notes (dashboards upgrade themselves on the next save), and the other cut features a 0.2 or 0.3 user will miss | new | WS11 |
| Update Finzytrack · `/start/update/` | T | D | Install a newer version; a workspace saved by a newer version; what is new is in the release notes on GitHub (a link) | new | Platform (BL-1129) |

"Why some balances are negative" (in Accounts and categories) says: amounts are shown as your ledger stores them. In
a Beancount ledger, money you owe, such as a credit card's balance, is **often** a negative amount, so a statement
that says you owe 1,212.65 often matches −1,212.65 in your ledger. Finzytrack never guesses a sign from the kind of
account; it shows the figure as it is, and where a sign matters it says so in words ("to agree, your ledger needs
−60.00 EUR").

### 5.2 Everyday tasks (open; sub-groups closed; one-page groups flattened)

| Group | Page | Readers | Purpose | From | Slice |
|---|---|---|---|---|---|
| Import | Import a statement file | D | CSV, Excel, OFX: drop, check, Save ⌘S; transfers between your own accounts | `views/import.md` | Import (BL-1126) |
| | Import from email | D | Set up a mailbox, fetch, check, Save | `views/import.md#email` | EM16 |
| | Read a PDF, photo or text with AI | D | Import's With AI tab: Read with AI, check, Save | `views/import.md#ai` | AS16 |
| | Make or fix an import rule | D P | No rule fits → Make a rule, by hand or with AI; Suggest a fix | `quick-start.md` | Import (BL-1126) + AS16 |
| | Finish an import later | D | The import waits until you save or discard it | new | Import (BL-1126) |
| Transactions | Add a transaction | N D | New transaction ⌥N, payee, category, Save ⌘S; or ask the AI Assistant | `views/import.md` (manual entry) | Transactions (BL-1125) |
| | Find transactions | D | Search ⌘F, filters, date presets, Show Transactions links | `views/transactions.md` | Transactions (BL-1125) |
| | Edit, split or delete transactions | D | The grid, the posting editor ⌘E, Delete ⌘⌫ and Keep ⌥K | `views/transactions.md` | Transactions (BL-1125) |
| | Categorise faster | D | Suggest categories ⌥C, fill down ⌘D, rules in Settings → Categories | `auto-categorization.md` | Transactions (BL-1125) + AS16 |
| | Record a payment in another currency | D | A worked example: a card payment in USD from a EUR account | `faq.md` | Transactions (BL-1125) |
| | Record an invoice with tax withheld | D | A worked split: an invoice with GST and TDS | `faq.md` | Transactions (BL-1125) |
| | Attach receipts and documents | D | To a transaction (drop on its row) or to an account; preview; find unused files | `documents.md` | Transactions (BL-1125) + Accounts (BL-1127) |
| Accounts | Set up your accounts | N | New account; starting balances with Pad (this page owns them); Held at | `quick-start.md` Path A | Accounts (BL-1127) |
| | Check an account's balance | D | Add balance check… ⌥L from a statement's closing figure: the monthly job | new | Accounts (BL-1127) |
| | Reconcile an account | D | Statement in, three lists, choose, Reconcile | new | Accounts (BL-1127) |
| | Close, merge or rename an account | D | What each does, with Undo | `views/accounts.md` | Accounts (BL-1127) |
| Investments | Bring in your holdings | N | First setup from a broker's positions statement | `guides/investments.md` (`v0.4`) | Investments (BL-1128) |
| | Record a buy, sale or dividend | D | Record… ⌥N: "What happened?", one act per screen | `views/investments.md` (`v0.4`) | Investments (BL-1128) |
| | Fixed deposits: open, mature, renew | D | "I opened a deposit", "A deposit matured", "I renewed a deposit" | `views/investments.md#open-deposit` (`v0.4`) | Investments (BL-1128) |
| | Update prices | D | Update prices ⌥P; a price by hand | `views/investments.md#prices` (`v0.4`) | Investments (BL-1128) |
| | Reconcile holdings | D | Compare a broker statement with your holdings | new | Investments (BL-1128) |
| | Indian mutual funds: import a CAS | D | Bring in or add history from a CAMS or KFintech CAS | `guides/import-cas.md` (`v0.4`) | Investments (BL-1128) |
| (flat) | Set up a budget | D | The Budgets page, then the dashboard for your style | `views/budgets.md` | BU7 (BL-1103) |
| Dashboards | Explore a dashboard | D | Periods ⌥[ ⌥], currency, select a chart value, Show Transactions | `views/dashboards.md` | BC22 |
| | Change or make a dashboard | D P | Make a copy…, Edit card…, the editor, ask the AI Assistant; bring an old dashboard up to date | `views/dashboards.md` | BC22 |
| (flat) | See what changed, and undo it | D | Activity ⌘7, a change's page, Undo ⌥Z, Looks right ⌥R | new | BL-1061 |
| (flat) | Work with several ledgers | D | Add, switch ⌘O, rename, forget; make a test copy | new | WS11 |
| (flat) | Edit your ledger in another program | D P | Edit with a text editor or Fava while Finzytrack runs; what Activity and Undo do then | new | Platform (BL-1129) |
| AI | Set up the AI Assistant | N D | Settings → AI Assistant: provider, model, key; Allow AI in this workspace | `quick-start.md#configuring-ai` | AS16 |
| | Ask the AI Assistant | D | ⌘J beside any page; Ask AI Assistant… from a screen; "Looks right?" before it saves | `views/ai-assistant.md` | AS16 |
| | Connect an AI app | AI | Settings → AI apps: Connect, the level, the key shown once, the settings for an app on this computer, Claude Code or an app on a server | new | BL-1061 |
| | Undo an AI app's recent changes | AI | Undo recent changes…, the hourly limit, Revoke… | new | BL-1061 |

### 5.3 Understand (closed)

| Page | Readers | Purpose | From | Slice |
|---|---|---|---|---|
| How Finzytrack keeps your books | N | Your ledger is plain text in a workspace folder; nothing is written until you Save; every change Finzytrack saves is listed in Activity, and you can undo it. **Edits made outside Finzytrack:** it reads them; Activity marks them "Outside change, no Undo"; an undo of an older change is refused once its file changed outside since | `index.md`, `faq.md` | Platform (BL-1129) |
| Balance checks, Pad and reconciling | N D | What a check confirms, what Pad fills, the write-off at the end of a reconcile, "reconciled through" | new | Accounts (BL-1127) |
| Transfers between your own accounts | D | One transaction, two statements: why one half is left out on Import | new | Import (BL-1126) |
| Currencies and holdings | D | Money and securities; nothing is converted unless you ask | `commodities-and-currencies.md` | BC22 |
| Investments in plain words | D | Cost, value, gain, lots, income, returns, one worked example each | `guides/investments.md` (`v0.4`) | Investments (BL-1128) |
| Budgets in plain words | D | Four styles (Overview, Envelopes, Zero-based, History), targets, "Don't judge it" | `views/budgets.md` | BU7 (BL-1103) |
| AI in Finzytrack | N AI | The AI Assistant first (Read with AI; Ask AI Assistant…; "Looks right?"), then AI apps (Read only or Read and change); what is shared; every change in Activity | new | AS16 + BL-1061 |
| Privacy and working offline | N | What leaves your computer, and when (AI, email import, prices, the update check) | `index.md`, `ai-data-sharing.md` | Platform (BL-1129) |

### 5.4 Page by page (closed): one per page of the app, in the app's order

Each: what the page shows (a table), what you can do (a table whose Key column is generated from the registry; keys
are listed once, there), states in one line each, limits. The app's `?` list opens the page's entry here ("About this
page ↗", §8).

| Page | Covers | From | Slice |
|---|---|---|---|
| Across every page | Top bar, search for a page ⌘K, the workspace button ⌘O, notices and the bell, the Save bar and the review, toasts with Undo, date presets, dropdowns that filter as you type | new | BL-1061 |
| Dashboards | Tabs, header parameters, cards, ⓘ, the read-out, ⋯ menus, the editor, the shipped dashboards in one table | `views/dashboards.md` | BC22 |
| Import | With rules / With AI, source rows, the review table, chips, totals, the Email part | `views/import.md` | Import (BL-1126) + EM16 + AS16 |
| Transactions | The grid, columns, filters, the posting editor, the details panel | `views/transactions.md` | Transactions (BL-1125) |
| Accounts | The tree, columns, marks (✕ ◐ ✓ ○), forms, the details panel (its documents), Reconcile | `views/accounts.md` | Accounts (BL-1127) |
| Budgets | The Budgets page and its history rows | `views/budgets.md` | BU7 (BL-1103) |
| Investments | Header, Holdings, Prices, Record…, Reconcile holdings, Bring in holdings, a holding's details | `views/investments.md` (`v0.4`) | Investments (BL-1128) |
| Activity | The list, outside-change rows, a change's page, Undo, Looks right, Show Activity | new | BL-1061 |
| AI Assistant | The panel and the page, the chat, attachments, previews, "Looks right?", usage | `views/ai-assistant.md` | AS16 |
| Settings | Every section (Workspace, General, Categories, Currencies, AI Assistant, AI apps, Import rules, Dashboards, Documents, Backups and logs, About), each with its scope | `configuration.md` (part) | AS16 + each section's owner |

### 5.5 Reference (closed)

New addresses where the 0.2 app opens the old one (Q3 (b)).

| Page · URL | Readers | Purpose | From | Slice |
|---|---|---|---|---|
| Keyboard shortcuts · `/reference/keyboard-shortcuts/` | D | Every key (generated) | new | skeleton (BL-1124), then automatic |
| Dashboard file format · `/reference/dashboard-file-format/` | P | The format of Finzytrack 0.4, then "Files from Finzytrack 0.2 and 0.3" (what changes when one is brought up to date) | `dashboard-recipes.md` | BC22 |
| Dashboard catalog · `/reference/dashboard-catalog/` | P | Every step, function, measure, chart and format; each checker message's anchor (generated) | `dashboard-recipes.md#catalog` | BC2 → BC22 |
| SQL in dashboards · `/reference/sql-in-dashboards/` | P | Tables and views, `dsum` and the exact columns; examples that run in CI | `querying-data.md` | BC22 (fixes BL-1019) |
| Dashboard themes · `/reference/dashboard-themes/` | P | The theme file | `dashboard-themes.md` | BC22 |
| CSV and Excel import rules · `/reference/csv-and-excel-rules/` | P | The rule file, `match`, columns | `file-import-rules.md` | Import (BL-1126) |
| Email import rules · `/reference/email-rules/` | P | The rule file of Finzytrack 0.4; where rules and passwords are kept | `email-import-rules.md` | EM16 |
| Category rules · `/reference/category-rules/` | D P | Contains or a regular expression; first match wins | new | AS16 |
| Budget entries · `/reference/budget-entries/` | P | The budget entries Finzytrack writes; the `"none"` end and how Fava reads it | `budgeting.md` | BU7 (BL-1103) |
| Investments reference · `/reference/investments/` | P | Instruments, cost, lots, prices, deposits, what each dashboard needs | `investments.md` (`v0.4`) | Investments (BL-1128) |
| Ledger metadata · `/reference/metadata/` | P | Every key Finzytrack reads or writes | `metadata.md` (`v0.4`) | Accounts (BL-1127) + Investments (BL-1128) |
| Commodities and currencies · `/reference/commodities-and-currencies/` | P | Operating currencies, money and securities, conversion rules and their limits | same | BC22 |
| Multi-file ledgers and plugins · `/reference/multi-file-ledgers-and-plugins/` | P | `include`, where new entries go, the plugin packages Finzytrack includes | `multi-file-ledgers.md` | WS11 (WS12's list) |
| What Finzytrack changes in your files · `/reference/what-finzytrack-changes-in-your-files/` | P | Only the intended text changes; what a save checks first | `ledger-rewrites.md` (rewritten) | Platform (BL-1129) |
| Where to keep your ledger · `/reference/where-to-keep-your-ledger/` | D | Drives without a safe replace; best-effort saves | `v0.4` as is | done |
| Finzytrack on Windows · `/reference/finzytrack-on-windows/` | D | Windows specifics | `v0.4` as is | done |
| Files, folders, backups and logs · `/reference/files-and-folders/` | D P | The workspace folder, the app's own folders per OS, backups, logs | `backups-and-logs.md`, `installation.md#user-data` | Platform (BL-1129) |
| Settings files and command line · `/reference/command-line/` | P | The settings files and every option; `finzytrack agents …` (the command's word for AI apps: it manages the same keys as Settings → AI apps) | `configuration.md` | Platform (BL-1129) + BL-1061 |
| Run on a server · `/reference/run-on-a-server/` | P | `--headless` for AI apps on the server (HL1), a browser or phone on your network (HL2), securing access | `installation.md#advanced…` | Platform (BL-1129) |
| What is shared with AI services · `/reference/what-is-shared-with-ai/` | N AI | Per place in the app: what is sent, to whom | `ai-data-sharing.md` (rewritten) | AS16 |
| AI app tools and levels · `/reference/ai-app-tools/` | AI P | Every tool an AI app sees, at Read only and at Read and change (generated) | new | BL-1061 |
| Choosing an AI model · `/reference/choosing-an-ai-model/` | D | Providers, local models, tested models; reasoning models | `choosing-an-ai-model.md` + `reasoning-models.md` | AS16 |

### 5.6 Help, then For developers (both closed)

| Page | Purpose | From |
|---|---|---|
| FAQ | Short answers only; its how-tos moved to tasks | `faq.md` |
| Messages and what to do | Each message the app shows that needs you, in its exact words (so search finds it), with what to do | new; rows added by each vertical's slice |
| When Finzytrack cannot start or open a ledger | Each start-up screen, its cause and the way out (restore a backup) | `installation.md#if-finzytrack-cant-start` |
| Glossary | Screen words and Beancount's words side by side: line ↔ posting, currency or security ↔ commodity, balance check ↔ `balance`, Pad ↔ `pad`, category ↔ an Expenses or Income account; plus workspace, AI app, lot | new |
| Get help | Discussions, report a bug, Copy diagnostics | new |
| For developers: Building · Other backends | As today | `development/*` |

**Retired from the live site** (kept in the `/0.2/` copy): `views/*` (as pages), `views/query`, `views/index`,
`reference/index`, `upgrade-notes/*`, `quick-start`.

## 6. Where each vertical and capability group goes

### 6.1 Verticals

| Vertical | Its pages | Docs slice |
|---|---|---|
| Transactions | Add a transaction; Find; Edit, split or delete; Categorise faster (with AS16); the two worked examples; Attach receipts and documents; Page by page: Transactions | **BL-1125** (filed by S1036) |
| Import (files) | Import a statement file; Make or fix an import rule; Finish an import later; Transfers (concept); Page by page: Import; CSV and Excel import rules | **BL-1126** (filed by S1036) |
| Email import (`lane/import`) | Import from email; The everyday routine (part); Email import rules; the Import page's Email part | EM16 |
| Accounts and Reconcile | Accounts and categories; Set up your accounts; Check an account's balance; Reconcile an account; Close, merge or rename; account documents; Balance checks, Pad and reconciling; Page by page: Accounts; Ledger metadata (part); what an AI receives about an account (A-accounts L6 Q4, in What is shared with AI services) | **BL-1127** (filed by S1036; AC3 holds only the "what an AI receives" duty) |
| Dashboards core and boards | Explore a dashboard; Change or make a dashboard; Currencies and holdings; Page by page: Dashboards; the dashboard file format, catalog, SQL, themes, commodities | BC22 (+ BC2's generated page) |
| Dashboards part 2 and Budgets | Set up a budget; Budgets in plain words; Page by page: Budgets, Dashboards (the six other seeds); Budget entries | BU7 (BL-1103) |
| Investments | Bring in; Record a buy, sale or dividend; Fixed deposits; Update prices; Reconcile holdings; CAS; Investments in plain words; Page by page: Investments; Investments reference; metadata (part) | **BL-1128** (filed by S1036) |
| Changes, Activity, Undo (S-U2) | See what changed, and undo it; Page by page: Activity and Across every page; Keyboard shortcuts | BL-1061 |
| AI app keys (S-K) | Connect an AI app; Undo an AI app's recent changes; AI in Finzytrack (part); AI app tools and levels; Settings files and command line | BL-1061 |
| Settings and AI Assistant | Set up the AI Assistant; Ask the AI Assistant; Read with AI; Categorise faster (rules); AI in Finzytrack; Page by page: AI Assistant, Settings; Category rules; What is shared with AI services; Choosing an AI model | AS16 |
| Workspaces | First run; Moving from an older version (with where things went); Work with several ledgers; Multi-file ledgers and plugins | WS11 |
| Platform and shell (`platform-shell.md`) | Install, Update, How Finzytrack keeps your books, Edit your ledger in another program, Privacy, What Finzytrack changes in your files, Files and folders, command line, Run on a server, When Finzytrack cannot start; backlog notes BL-0157, BL-0336, BL-0339 (BL-0186 is done on `v0.4`) | **BL-1129** (filed by S1036) |

### 6.2 Capability groups (from `design/capabilities.md`)

| Group | Pages |
|---|---|
| Setup and workspaces (CAP-SETUP, -WS, -LEGACY, -SHELL) | First run; Moving from an older version; Work with several ledgers; Across every page |
| Accounts (CAP-ACCT) | Accounts and categories; Set up your accounts; Check an account's balance; Close, merge or rename; Page by page: Accounts |
| Transactions (CAP-TXN) | Add; Find; Edit, split or delete; the worked examples; Page by page: Transactions |
| Import (CAP-IMP) | The five Import tasks; both rule references |
| Reconciliation (CAP-RECON) | Check an account's balance; Reconcile an account; Balance checks, Pad and reconciling; Reconcile holdings |
| Runtime, authoring, format and catalogs (CAP-DASH, -FN, -TX, -CHART, -VIZ, -GEN, -FMT, -ENGINE) | Dashboard file format; Dashboard catalog; Change or make a dashboard |
| Shipped dashboards (CAP-DASH-SEED) | Explore a dashboard; Page by page: Dashboards |
| Analyze (CAP-QUERY-SURFACE; the Query page's rows are cut) | SQL in dashboards; Moving from an older version (where the Query page went) |
| Budgets (CAP-BUD) | Set up a budget; Budgets in plain words; Budget entries |
| Recording activity, holdings, prices, CAS (CAP-INV, -PRICE) | The six Investments tasks; Investments in plain words; Investments reference |
| Documents (CAP-DOC) | Attach receipts and documents; Settings' Documents section |
| AI assistant (CAP-AI, -MCP, -ACT) | The AI tasks; AI in Finzytrack; Page by page: AI Assistant, Activity; What is shared; AI app tools |
| Settings (CAP-SET) | Page by page: Settings; Settings files and command line |
| Notifications (CAP-NOTIFY) | Across every page; Messages and what to do; When Finzytrack cannot start |
| Desktop app (CAP-DESK) | Install; Update; Run on a server; command line |
| Data and lifecycle (CAP-DATA) | How Finzytrack keeps your books; Edit your ledger in another program; What Finzytrack changes in your files; Files and folders; Where to keep your ledger |
| Shell and cross-cutting UI (CAP-UI, -APP) | Across every page; Keyboard shortcuts; Privacy and working offline |
| Deferred and cut rows | Moving from an older version lists the cut ones a 0.2 or 0.3 user will miss; deferred rows get no page |

## 7. Page templates

For all three: sentence case; short plain sentences for non-native readers; the usual case first; keys after the
control's name ("Save ⌘S"); counts in transactions; Beancount's own words where the app uses them (Pad, balance
check), explained once; "the AI Assistant" for the built-in one and "an AI app" for outside ones; nothing that needs
hover; limits stated plainly, without a workaround that only seems to work. Less usual cases are plain headings, never
folded sections, so search and the reader see them.

### 7.1 Task page

```
title: <Verb> <thing>      description: <one line, shown in search results>
<One sentence: what you get at the end.>
**Before you start:** <at most two bullets>
## Steps            1-8 numbered steps, one action each; then one line: what you see when it worked
## If <less usual case>      (one plain heading each)
## Limits           (only if there are any)
**See also:** <concept> · <page by page>
```

Example:

> **Reconcile an account.** Check that your ledger agrees with a bank statement, and fix what does not.
> **Before you start:** the statement as a file (CSV, Excel, OFX), a PDF or picture the AI Assistant can read for you
> (the From AI tab), or its closing balance on paper.
> 1. On **Accounts**, select the account and press **Reconcile… ⌥B**.
> 2. Drop the statement file (or **Choose a file ⌥F**), check the dates and the closing balance, press **Compare ⌘↵**.
> 3. Read the balance line: "to agree, your ledger needs +22.00 EUR".
> 4. Give each line on the statement that is missing from your ledger a category; it is added when you reconcile.
> 5. For each line in your ledger that is not on the statement, keep it (**Keep ⌥K**) or delete it (**⌘⌫**).
> 6. When the bottom bar says "agrees", press **Reconcile ⌘S**.
>
> The account shows ✓ Reconciled through 2026-11-30.
>
> **If a small amount is left that you cannot explain:** in More tools, write it off against an account you choose.

### 7.2 Reference page (behaviour only)

```
title: <the page's or format's name>
<One sentence: what this page or file is.>
## What it shows     table: element · what it shows
## What you can do   table: control · Key (generated) · what it does
## States            empty · loading · cannot read: one line each
## Limits
```

Steps and advice belong on task pages; what changed between versions belongs in the release notes, and for 0.2 and
0.3 users on "Moving from an older version". Example (Activity):

> | Column | Shows |
> |---|---|
> | Status | Problems first (a broken balance in red, Not saved, Undone); nothing for a normal save |
> | When | The time of the save, e.g. 2026-12-02 14:32 |
> | Who | You, AI Assistant, or an AI app's name with the AI-app icon |
> | What | Finzytrack's summary of the change; an AI's reason under it |
> | Net effect | The balances it changed, e.g. "Checking −42.00 EUR", then "+3 more" |
> | Reviewed | "Not reviewed" on an AI's change until someone marks it |
>
> | Control | Key | Does |
> |---|---|---|
> | Undo | ⌥Z | Undoes the focused change; the undo is a change of its own in the list |
> | Looks right | ⌥R | Marks the selected changes reviewed |
> | Next not reviewed | ⌥J | Moves to the next change not yet reviewed |

### 7.3 Concept page

```
title: <the idea in plain words>
<Two or three sentences: the idea in everyday words.>
## An example               one worked example, small invented numbers
## How Finzytrack shows it  the words and marks on screen
## In your ledger file      (where it helps) the line Finzytrack writes
## Good to know             two to four bullets, limits included
**Do it:** <task pages>
```

Example:

> A **balance check** says "at the end of this day, this account held this much". Finzytrack adds up your
> transactions and compares; when they agree, everything up to that day is **reconciled**.
>
> *Example:* your statement says 4,210.50 EUR at the end of 30 November; your ledger adds up to 4,188.50. A refund of
> 22.00 that came in is missing. Add it, and the check agrees: ✓ Reconciled through 2026-11-30.
>
> **Pad** fills a difference from an account you choose, such as Equity:Opening-Balances, so that the next check
> agrees. Use it for a new account's starting balance, or on a check you write yourself. **A write-off** is for the
> small rest left at the end of a reconcile: one adjustment transaction against an account you choose, such as
> Expenses:Bank-Fees. Reconcile never pads.
>
> *In your ledger file:* `2026-12-01 balance Assets:Bank:Checking 4210.50 EUR`. Beancount checks a balance at the
> start of the day written, so the check for the end of 30 November is dated 1 December.

## 8. Links between the app and the docs

- **The app opens a fixed list of docs addresses.** v0.4's (to be built): What is shared with AI services, Where to
  keep your ledger ("Show me how"), the dashboard catalog's message anchors, Moving from an older version, About's
  docs link, and one **"About this page ↗"** row at the end of each page's `?` key list, opening its Page by page
  entry. They live in one module in the app with a test that lists them; the list is exported for the docs build,
  whose link check fails on any address that does not resolve. The desktop window opens them through the shell's
  outside-link list (`platform-shell.md` SH5; ADR-0040 amendment of 2026-12-26).
- **The 0.2 app's 13 addresses** redirect into `/0.2/` (Q3).
- **Every moved page** gets a redirect; a page's address never changes once released.

## 9. The AI Assistant and AI apps, and the keyboard

| Question | Page |
|---|---|
| What can AI do here, and what stays in my hands? | AI in Finzytrack: the AI Assistant first, then AI apps |
| Set it up | Set up the AI Assistant; Choosing an AI model |
| Use it | Ask the AI Assistant; Read a PDF, photo or text with AI; Make or fix an import rule; Change or make a dashboard; Add a transaction ("or ask the AI Assistant") |
| Connect an AI app | Connect an AI app (the key shown once; settings for an app on this computer, Claude Code, an app on a server; the warning about shared project files and shell history) |
| Limit or undo an AI app | Undo an AI app's recent changes |
| What is sent where | What is shared with AI services |
| What tools an AI app sees | AI app tools and levels (generated) |
| Command line | Settings files and command line (`finzytrack agents allow, list, create, rename, set, revoke, remove`) |

Docs name real products (Claude Desktop, Claude Code) only where setup needs their exact steps, as Settings → AI apps
does; examples elsewhere use an invented app name.

**Keys:** one source (the key registry, which the app's `?` list reads); shown in task steps, in each app page's Key
column, and on the keyboard page (Everywhere; On most pages; In tables; then one section per page; "Good to know":
⌥ letter keys work by their place on the keyboard and never fire while you type, and every dropdown filters as you
type). Notation per Q4.

## 10. Search, navigation, and what stays

- **Search:** Starlight's built-in Pagefind. Each page's `description` is one line in the reader's words. Old words
  lead to new pages: "Register", "Query", "wizard", "agent" each appear once, on Moving from an older version or the
  Glossary. Messages and what to do holds each message's exact words.
- **Sidebar:** §5's order; Start here and Everyday tasks open; Start here has Previous/Next links in reading order.
- **On each page:** "On this page" on the right; "See also" or "Do it" at the end; no hub tables.
- **Releases:** what is new in each release is in its GitHub release notes (Q5); the docs link to them from Update
  Finzytrack and keep no release history of their own.

| Kept as is | Kept, updated by its slice | Rewritten | Retired (in `/0.2/` only) |
|---|---|---|---|
| `where-to-keep-your-ledger`, `finzytrack-on-windows`, `development/*`, the Starlight setup and analytics | `account-hierarchy` (→ Accounts and categories), `commodities-and-currencies`, `multi-file-ledgers`, `backups-and-logs`, `documents`, `dashboard-themes`, both rule references, `choosing-an-ai-model` (+ `reasoning-models`), installation's per-OS parts with Uninstall, FAQ's general answers, the explanations in `guides/investments` and `guides/import-cas` | `index`, `quick-start` (→ First run, routine), `views/*` (→ Page by page + tasks), `dashboard-recipes` (→ file format + catalog), `querying-data` (→ SQL in dashboards), `ledger-rewrites`, `ai-data-sharing`, `configuration`, `budgeting`, `investments`, `metadata` | `views/query`, `views/index`, `reference/index`, `upgrade-notes/*`, `quick-start` |

## 11. Not in this design

The words of each page (the docs slices write them from the accepted designs and the built screens); the docs CI
itself (tested snippets, link check, generated files), which the skeleton slice and BC22 build.

## 12. The slices and the records (S1036)

1. **The skeleton slice, before any vertical's docs slice: BL-1124** (BL-1061 stays the first content slice: Activity,
   Undo, AI apps), about 2-2.5 agent days, docs + tooling, Light:
   - docs repo `v0.4`: the sidebar in `astro.config.mjs`; the URL tree with a stub per page (title, description, the
     template's headings); the `/0.2/` frozen copy with its banner, out of search; redirects for the 13 0.2
     addresses (checking whether sections survive on the host) and for moved pages; retiring `views/index` and
     `reference/index`; `starlight-kbd` with Mac, Windows and Linux types; the link check;
   - `next`: the generator writing the keys file from the key registry (`frontend/src/components/app/keyActions.ts`) (held by `check_generated.py`, like BC2's
     catalog page); the app's docs-address module, its test and the exported list; the `?` list's "About this page ↗"
     row.
   Then the vertical slices write into the stubs, in parallel lanes, without touching the sidebar.
2. **The five verticals that had no docs slice row** (PROCESS.md §7 item 6 wants one per vertical), about 1-1.5 agent
   days each: Transactions BL-1125, Import (files) BL-1126, Accounts and Reconcile BL-1127, Investments BL-1128,
   Platform and shell BL-1129.
3. **The `v0.4` branch is mostly v0.3's unreleased docs** (Investments, CAS, tree tables, recipe format 2, float sums);
   only `where-to-keep-your-ledger` and `finzytrack-on-windows` are v0.4's. Each vertical's docs slice re-checks its
   pages before publishing.
4. **142 capability rows have an empty `doc` field** (137 `—`, 5 empty, at `a1bf9558`); the rest point at today's
   paths. Each docs slice sets its rows' `doc` to the new page.
5. **Design links to update** (Q3 (b)): `L-assistant.md` and its mock-up cite
   `https://docs.finzytrack.com/reference/ai-data-sharing/`, and `B-dashboards-boards.md` a
   `reference/dashboard-recipes/` address; both move to the new addresses in §5.5 when their docs slices write those
   pages (AS16, BC22).
6. **S-U2's empty state** (`S-U2-changes-activity.md`, Activity's "Empty (no change at all)") read "Changes you or an
   agent save appear here…"; the words rule (conventions §1) says text covering both says "an AI". Fixed by S1036, in
   the design and on the built Activity page.
