# L: Settings and AI Assistant, design (draft 6)

- **Status:** **accepted; committed on `next` by S1026 (2026-12-19)** as draft 6, with its mock-up of record, mock-up 2, as [`assets/L-assistant/mockup.html`](assets/L-assistant/mockup.html) (accepted by the owner on 2026-12-19: "… Rest looks good."; boards listed in §A.7). The reviews, the re-read and the owner's answers are recorded in §Q and in Reviews, which quote the owner's picks; the joint read's records on `next` are applied by S1026 (§B.12), those on `lane/import` by S1505 and on `lane/accounts` by S2004. **Where this text differs from a board, the text wins** (PROCESS.md §3, the board check; each difference is marked **[board change]** and listed in §A.7). `review:L-assistant/<file>` and `review:L-workspaces/<file>` cite the two designs' working files (drafts, reviews, owner input, joint reads), kept in the owner's private review archive. The history of the drafts follows. Draft 6 (2026-12-19, session 9): the IMP-0124 technical re-read of drafts 2-5 and the joint read
  (review:L-assistant/tech-reread-draft5, T1-T31) applied, with the orchestrator's four answers there and the owner's answer to its Q1,
  "Ship without it" (review:L-assistant/owner-input, last section): the chat, Read with AI and EM12 do not wait for the per-workspace
  switch (a stated limit, §A.3.1 General, §B.11 item 12); the orchestrator's decisions on four open points (§Q); and
  the Workspaces design's seam lines for this design (review:L-workspaces/joint-read §A18). Where each finding went: review:L-assistant/draft6-applied; draft 5 is kept as
  review:L-assistant/before-draft6; the joint read's Part 2 fixed in place (review:L-assistant/joint-read.before-reread kept). Read
  against next `d1038e3b` (S1025 landed: the ADR-0076 amendment and shared-layer §4.4 item 5), lane/import `310e1e88`
  and lane/accounts `a296ef74` (S2004: A-accounts' part landed). Text that now differs from a board of the accepted
  mock-up is marked **[board change]** and listed in §A.7. Draft 5 (2026-12-19): the owner accepted mock-up 2 with two tweaks (review:L-assistant/owner-input, "Owner's review of
  mock-up 2"): "Always use this category for …" stated (§A.3.1 Categories) and the With AI tab's Account and Currency
  "for this statement" below both inputs, prefilled by plain matching (§A.3.3); draft 4 is kept as
  review:L-assistant/before-draft5; mock-up 2 re-rendered in review:L-assistant/shots-v4 is **the accepted mock-up of record**;
  the joint read with the neighbour designs is review:L-assistant/joint-read. Draft 4 (2026-12-19): the owner's answers to draft 3's eight questions applied (review:L-assistant/owner-input, last
  section, quoted in §Q), with the owner's two additions: Settings → Categories rules with a regular-expression switch
  (§A.3.1) and the rule editor's File view with two-way line gutters (§A.3.3). Every answer's place is in
  review:L-assistant/draft4-applied; draft 3 is kept as review:L-assistant/before-draft4; what the neighbour designs must change is in
  review:L-assistant/joint-read-notes. Mock-up 2 ([`assets/L-assistant/mockup.html`](assets/L-assistant/mockup.html), review:L-assistant/shots-v3; mock-up 1 kept as review:L-assistant/mockup.v1)
  draws draft 4. No question is open but the deferred one (§Q). Draft 3 applied the two persona reviews (Part A D1-D43,
  review:L-assistant/review-partA; Part B T1-T35, review:L-assistant/review-partB) and mock-up 1's UX check (review:L-assistant/draft3-applied); draft 2 the
  owner's answers to draft 1 (review:L-assistant/draft2-applied). Written 2026-12-18 on `next` at `4ea36c11` (read only), lane/import
  at `00fa3cf0` and lane/accounts at `d22df986` (read only), and the legacy worktree (read only); draft 4 also read
  lane/import at `30672be6` (A-import Flow 3, Flow 6, the rule format) and next's committed A-import mock-up (boards 2b,
  2c). Docs only. The v0.3 facts it cites are in [`L-assistant-v03-inventory.md`](L-assistant-v03-inventory.md) beside it ("inv 1.7" = its item
  1.7).
- **Name:** the lane's letter is L (roadmap §1, "Later lanes": "the built-in assistant, a thin client of the operations"
  and "Settings"); the exits are `L-Assistant` and `L-Settings` (roadmap §5's exit list). One design for both, because
  the assistant's setup is a Settings section and Settings is the frame every other section (S-K's AI apps, Workspaces'
  Workspace, Import's rules, B-boards' Dashboards) sits in.
- **The owner's pick (2026-12-18, verbatim):** "I want the full ai assistant, not the thin one. But if feasible, it's okay
  to start off with the thin functionality, so I can start using it via some of the other apps screens, while you
  proceed with building the full one". So the target is the full assistant at v0.3's breadth, built in phases; phase 1
  is the thin part so the owner uses it early. One engine underneath: the assistant is a caller of kind `assistant` on
  the same operations as AI apps and the window (ADR-0073). No companion app.
- **Capabilities built here:** CAP-AI-CHAT, CAP-AI-MARKDOWN, CAP-AI-MODES (as capability profiles), CAP-AI-ANALYST,
  CAP-AI-RULES (the chat's part; Import's operations do the writing), CAP-AI-DASHBOARDS (the chat's part), CAP-AI-VALIDATION
  (as provenance, ADR-0047), CAP-AI-FILE-PREVIEW, CAP-AI-PROVIDERS (with A-email-import's EM11, one slice), CAP-AI-DIAGNOSTICS,
  CAP-AI-DATA-SHARING, CAP-AI-PROPOSALS and CAP-AI-LEDGER-WRITES (the assistant as a caller), CAP-AI-ATTACH-INTENT,
  CAP-RECON-ASSISTANT, CAP-SETUP-AI (moved to Settings), CAP-WS-ALLOW-AI (kept), CAP-SET-TABS, CAP-SET-ACCOUNTS,
  CAP-SET-OPCURRENCY, CAP-SET-AI, CAP-SET-CATEGORIZATION, CAP-SET-BACKUP, CAP-SET-LOGGING, CAP-SET-NOTICES,
  CAP-SET-ACTIVITY-CLEAR, CAP-SET-ABOUT, CAP-SET-YAML; the window half of CAP-IMP-AI-PARSE and CAP-IMP-NL (Import's With AI
  tab, its later state). New rows proposed: CAP-AI-PANEL (the chat beside any page), CAP-AI-HANDOFF ("Ask AI Assistant…"
  from a screen), CAP-AI-USAGE (tokens shown per chat), CAP-SET-CATEGORY-RULES (Settings → Categories, ADR-0027's tier
  1), CAP-RECON-AI-READ (Reconcile's Read with AI fills the screen). A-import's rows gain the best-guess template and the
  File view (CAP-IMP-RULE-EDITOR; review:L-assistant/joint-read).
- **ADRs and invariants relied on:** ADR-0033 (one assistant over shared capabilities; untrusted content marked; chats
  in memory; capability profiles; local models), its amendments by ADR-0073 (operations are the contract; MCP first; the
  assistant a thin client) and ADR-0076 (AI changes apply directly; review afterwards in Activity), ADR-0034 (Pydantic AI,
  AI SDK v7 with `@ai-sdk/vue`, markdown-it + DOMPurify, our own components; bring-your-own providers and local models;
  Finzytrack AI deferred), ADR-0021 (one app-level provider; "Allow AI in this workspace", default on; the AI key in
  `app/secrets/app.env`, never reachable from rules) and its amendment of 2026-12-17 on lane/import, ADR-0040 (data is
  never markup; secrets never reach the model), ADR-0039 (default-deny logging; AI diagnostics opt-in and time-limited),
  ADR-0043 (reconcile-from-assistant and attach-intent block the release; Finzytrack AI mode deferred), ADR-0047 (the
  warning cards dropped, each number shows where it came from; backups always on), ADR-0052 (the default currency lives
  in the ledger), ADR-0072 (parity first), ADR-0075 (one key registry), ADR-0077 (finance lives in its domain; AI tools
  only compose and present), ADR-0017 (machine-local state; AI chat history in memory). INV-09, INV-10, INV-11 (the AI
  chat store hangs off `UserContainer`), INV-13, INV-15, INV-16, INV-18, INV-23, INV-24, INV-33.
- **Conventions:** written against `specs/conventions.md`. Departures, named for the owner's commit (D2, D8, D29, T32):
  (1) new shell keys ⌘J (the AI Assistant beside the page) and ⌘. (stop an answer); (2) ⌘⇧O (New chat) and ⌘U (Attach)
  in the `panel` scope, which fire from the text field, since §5's ⌥ letters never fire while typing (⌥F keeps "Choose a
  file" there when the focus is off the field); (3) ⌥J's "next needing you" in the panel is a waiting question, then a
  change saved with a warning; (4) Settings asks before leaving with unsaved settings (§6's "leaving never asks" is about
  drafts; settings are not kept as a draft); (5) a new §6 line for the assistant: it asks "Looks right?" before every save, in Finzytrack's words, and
  Finzytrack refuses a save or a "Save anyway" the user did not press (owner, 2026-12-19; an ADR-0076 amendment; AI apps
  get it as guidance); (6) ⌥↑ ⌥↓ move the focused rule up or down in Settings → Categories: the chords the column menu
  already uses (`columns.move_up`, `columns.move_down`, scope `columns`, `keyActions.ts:118`; T19), given a second scope,
  `rules`, for the rules list, so not new keys; what is new is conventions §5's row naming both (⇧↑ ⇧↓ already mean
  "extend the selection"; joins BL-0528's hand check for Alt+↑ ↓ off macOS).
- **Neighbour designs** (for the joint read; "the AI Assistant's joint read is against every design's operations and
  AI path", PROCESS.md §3): **A-email-import** (lane/import: EM11 builds the provider, the `Llm` port and Settings → AI
  provider; EM12 Read with AI; EM8a Suggest a fix; T9, T10), **A-import** (the With AI tab's later state, board 2c; the
  rule editor, its typing pause, its best-guess template and File view; `import.rules.*`; the categorizer's tier 1 reads
  Settings → Categories), **A-accounts** (Reconcile's From AI tab: Read with AI fills the screen; `reconcile.*`),
  **I-investments** (the From AI tabs of Reconcile holdings and Bring in holdings, the same change), **B-core and B-boards** ("Ask AI
  Assistant…", `dashboards.*`, Settings → Dashboards), **A-transactions** (Suggest categories; drafts), **S-K** (Settings
  → AI apps; "the AI Assistant has no key or limit", its §6 and §13 item 10), **S-U2** (Activity's Who "AI Assistant";
  Undo), **L-Workspaces** ([`L-workspaces.md`](L-workspaces.md), draft 5: Settings → Workspace as the first section, its passwords, "the AI step
  moves to Settings → AI", "chats across a switch" left to this design), shared-layer §2 and §4.

---

## Part A: what the user can do, and how

### A.0 The phases in one table

The phase names say what is in them, not the order they are built in: the slices are built **by readiness**
(§B.10), each as soon as what it needs exists.

| Phase | After it, the owner can | Rough size |
|---|---|---|
| **Phase 1: AI on Import and Reconcile + the chat** | three parts, built by readiness. **AI on Import and Reconcile:** on Import's With AI tab, Read with AI (a PDF, a picture, pasted text, a sentence such as "Paid 45 for dinner on the Visa card") into the import, checked and saved by you; "No rule can read this file" → Make a rule with AI; Suggest a fix in the rule editor; on Reconcile's From AI tab, Read with AI fills the normal Reconcile screen, which you check and Reconcile (owner's Q3: B). **The chat:** set up the AI provider in Settings; open the AI Assistant beside any page (⌘J) or as its page (⌘8); ask questions and get answers from Finzytrack's own figures; ask for changes the operations offer: it asks "Looks right?", saves on your Save and lists them in Activity with Undo. **After the chat:** attach a file in the chat. These ship before the per-workspace switch "Allow AI in this workspace" (owner, 2026-12-19: "Ship without it"; §A.3.1 General) | 29.5-40.5 agent days in all (the provider 5-7; the shared AI limits 1.5-2.5; AI on Import and Reconcile 8.5-12; the chat 11.5-15; after the chat 3-4) |
| **Phase 2: the full assistant** | everything v0.3's assistant did, with its findings fixed: figures that show where they came from; tool details; file and dashboard previews beside the chat; dashboards and rules built in the chat and tried before they are saved; attach a statement and say what to do with it (reconcile, import once, analyse, make a rule); local models with small prompts; usage per chat; AI diagnostics; AI for the categories left empty; "Ask AI Assistant…" from a dashboard (the hand-off) | 20-27 agent days |
| **Settings** (interleaved) | one Settings page with sections, search and an unsaved guard; general settings, **Categories (your rules for categories: contains or a regular expression, on the payee, the narration or either, with a preview over your past transactions; owner's Q4: C)**, currencies, backups and logs, Clear activity (30 days · 90 days · 1 year · Everything reviewed), About | 17.5-24.5 agent days |

**All: 67-92 agent days** for this design (draft 6: +3-8 from the technical re-read: six slices split into one kind
each, T30, and the re-read's named items, §B.10's sums; draft 5: 64-84; draft 4: 63.5-83.5, +0.5 the prefill by plain
matching; draft 3: 59-77; +3.5-5 the categories rules, +1-1.5 Reconcile's Read with AI). **A-import's share of the owner's
answers**, counted in lane/import (review:L-assistant/joint-read): the best-guess template +1.5-2 d, the File view +0.5-1 d, the
typing pause inside I13b; with them, 69-95.

The email import's AI (Read with AI, Read these with AI, Suggest a fix) is A-email-import's (EM12, EM8a) and counted
there; it runs on the provider this design shares with EM11 (§B.2).

### A.1 Jobs

Each job with its phase and rows; **P** = v0.3 parity, **I** = improved (a v0.3 job, done better), **N** = new.

| # | Job | Phase | Kind | Rows |
|---|---|---|---|---|
| J1 | Set up the AI: choose a provider (a cloud service or a model on this computer), its model and key; test it; remove the key | 1 | I (key removable, never in a settings file or a backup, inv 5) | CAP-SET-AI, CAP-AI-PROVIDERS, CAP-SETUP-AI |
| J2 | Keep AI away from one workspace (the AI Assistant and AI apps alike) | 1 | N (ADR-0021) | CAP-WS-ALLOW-AI |
| J3 | Ask a question about my money and get an answer built from Finzytrack's own figures | 1 | P | CAP-AI-ANALYST, CAP-AI-CHAT |
| J4 | Ask for a change ("add yesterday's 45.00 dinner on the Visa card", "undo the last import"); it is saved and listed in Activity with Undo | 1 | I (v0.3 could only write rules and dashboards, with no undo) | CAP-AI-PROPOSALS, CAP-AI-LEDGER-WRITES |
| J5 | Keep the chat beside the page I am working on, and stop an answer | 1 | N (panel) / P (stop) | CAP-AI-PANEL, CAP-AI-CHAT |
| J6 | Read a statement, a picture or a sentence with AI into an import, check it, save it myself | 1 | P (v0.3's AI tab and Describe a transaction) | CAP-IMP-AI-PARSE, CAP-IMP-NL |
| J7 | Have a rule made from a file no rule reads, or a failing rule fixed, and see it tried on the file before I save it | 1 | I (v0.3 saved first and checked after, inv 1.14) | CAP-AI-RULES |
| J8 | Reconcile from a PDF or a picture: the AI reads the statement into the normal Reconcile screen; I check and press Reconcile (owner's Q3: B) | 1 | I (v0.3 reconciled in the chat only) | CAP-RECON-AI-READ, CAP-RECON-ASSISTANT |
| J8b | From a screen, hand a job to the AI Assistant with the context ("Ask AI Assistant…" on a dashboard) | 2 | N | CAP-AI-HANDOFF |
| J9 | Attach a statement in the chat and say (or be asked once) what to do: reconcile, import once, analyse, make a rule | 2 | I (v0.3 forced rule mode, inv 1.11) | CAP-AI-ATTACH-INTENT, CAP-RECON-ASSISTANT |
| J10 | See where every figure in an answer came from | 2 | I (replaces the warning cards, ADR-0047) | CAP-AI-VALIDATION |
| J11 | Build or change a dashboard in the chat, see it beside the chat, save it | 2 | P | CAP-AI-DASHBOARDS |
| J12 | See an attached spreadsheet beside the chat with row and column numbers | 2 | P | CAP-AI-FILE-PREVIEW |
| J13 | See what each step did (the tool, what it was asked, what it found) | 2 | P | CAP-AI-CHAT |
| J14 | Use a model on this computer (LM Studio, Ollama) with answers that still work | 2 | I (profiles, ADR-0033) | CAP-AI-MODES, CAP-AI-PROVIDERS |
| J15 | See how many tokens a chat used | 2 | N (fixes review:13 L6-14, no usage capture) | CAP-AI-USAGE |
| J16 | Get help when the AI misbehaves (diagnostics I can copy into a report) | 2 | P | CAP-AI-DIAGNOSTICS |
| J17 | Know what is sent to the AI service, on every AI surface | 1 | P | CAP-AI-DATA-SHARING |
| J18 | Find and change any setting in one place, with search, and see whether it is for this workspace or this computer | Settings | I (accepted improvements, CAP-SET-TABS) | CAP-SET-TABS, CAP-SET-YAML |
| J19 | See the currency my ledger uses, override it for Finzytrack, pick the uncategorised account from existing ones | Settings | I (ADR-0052) | CAP-SET-ACCOUNTS |
| J20 | Change which currencies count as money (operating currencies) | Settings | P | CAP-SET-OPCURRENCY |
| J21 | Ask the AI Assistant for the categories Suggest categories left empty (owner's Q3: B, an action; no switch) | 2 | P | CAP-SET-CATEGORIZATION |
| J21b | See, add, change, order and delete my own rules for categories ("payee contains Corner Bistro → Expenses:Food:Dining", or a regular expression), each checked against my past transactions before I save it (owner's Q4: C) | Settings | N (v0.3 had none; ADR-0027's tier 1 had no home) | CAP-SET-CATEGORY-RULES |
| J22 | Keep backups (always on) and choose how many; open the backups folder; set the log level | Settings | I (ADR-0047) | CAP-SET-BACKUP, CAP-SET-LOGGING |
| J23 | Clear Activity older than 30 days, 90 days or 1 year, or everything reviewed, told first how many changes and their Undo go (owner's Q7: B) | Settings | N (owner, 2026-12-03) | CAP-SET-ACTIVITY-CLEAR |
| J24 | Bring back dismissed notices; read the version, links and diagnostics; report an issue | Settings | P | CAP-SET-NOTICES, CAP-SET-ABOUT |

### A.2 Functionality per phase, and the parity map

Every inventory item is placed. "Moved" = another design owns it.

**Phase 1, the chat** (and the provider every AI part needs)
- Settings → AI Assistant: provider with presets (Anthropic, OpenAI, LM Studio, Ollama, Other OpenAI-compatible; D16),
  server address (filled by a preset), key (Add, Replace, Remove; saved at once, D12), model (a list read from the
  service, typing allowed, D16), Test connection, Advanced (temperature, longest answer, steps per request, wait for an answer,
  extra request settings). *P* inv 3.2-3.7, 3.10; *I*: key removable, kept only in the secrets file (ADR-0021), Test
  connection (new), "can use tools" told up front, temperature hidden where the model refuses it (review:13 L6-08).
- "Allow AI in this workspace" (ADR-0021; applies to AI apps too, shared-layer §4.2), in Settings → General, the
  workspace's section (D5); it lands with ST2b, after A-import's I12, and the AI parts above and below do not wait for
  it (owner, 2026-12-19: "Ship without it"; the stated limit is in §A.3.1 General). *N*.
- The chat: streamed answers; the reasoning block (open while it streams, closed after, inv 1.6; D34); one line per step
  ("Read the balances of 3 accounts") (inv 1.7, the result line; the details panel is phase 2); answers in safe markdown
  (INV-09; *I* inv 1.8, review:13 L6-01); New chat (inv 1.2); Stop (inv 1.19, now a button and ⌘.); errors in words
  (inv 1.20, kept and widened, §A.3.4); trust line and "What is shared" (inv 1.1). *P/I*.
- Tools: every operation offered to AI apps, through the same registry (ADR-0073), with the same descriptions and
  `guide.get` recipes (shared-layer §4.6). So the analyst's figures come from `accounts.balances`, `transactions.totals`,
  `transactions.list`, `query.sql` (inv 1.9, *I*: full precision, the domain's own functions, ADR-0077), and the writes are
  the operations' own (`transactions.add`, the import and reconcile families, `changes.propose_undo`, `changes.apply`).
- Before every save, Finzytrack's own "Looks right?" question with the plan's summary and net effect, Save · Don't
  save (owner, 2026-12-19); your Save press is the save (Finzytrack applies the plan then, T31); after it, a card with
  what was saved, Show Activity and Undo. *N* (v0.3 had no undo, inv 5).
- A question from the assistant shown with its choices as buttons (a warning to acknowledge; one clarifying question). *I*.
- The panel beside any page, opened from a top-bar button "AI Assistant ⌘J" (D1) or ⌘J, and the AI Assistant page,
  one chat (owner's Q1: B); a full-screen sheet on a narrow window (D23). *N* (v0.3: a page only).
- The page you are on, its period and filters are sent with your message as context, shown as one chip you can remove
  ("On: Transactions, November 2026"). *I* (inv 1.23 sent the page name only, silently).
- Chats stay while you move between pages and across a reload (the server holds them); a restart starts empty
  (ADR-0033, "not persisted across restarts"; v0.3 lost them on reload, inv 1.21). *I*.

**Phase 1, AI on Import, and what comes after the chat** (each lands when its screen exists)
- Import, With AI tab: drop or paste, **Read with AI** (a PDF with its password opened on this computer, a picture, a
  CSV or spreadsheet, pasted text, a sentence); you confirm the account and currency "for this statement" below both
  inputs, prefilled by plain matching when the file or text names them (D4; owner, mock-up 2); lines arrive
  in the import, the file's row saying "Read by the AI Assistant"; you check and Save (D25).
  *P* inv 2.1, 2.2; *I*: one tab, the same checks as a rule's lines (A-import).
- Import, "No rule can read this file" → **Try with AI →** (A-import) opens the With AI tab with the file, which offers
  **Read with AI** (this file, once) and **Make a rule with AI** (every file like it). You confirm the rule's account and
  currency first (D4); the rule is tried on the file, opened in the rule editor unsaved with the rows it reads and those it
  cannot, each with its reason; you save it. Rule editor (CSV, XLS): **Suggest a fix with the AI
  Assistant**, applied to the text unsaved (as A-email-import's D2 for email rules). *I* inv 1.11-1.16. Beside it, the
  manual way, A-import's: **Make a rule…** opens the editor with Finzytrack's own best guess filled in, and its **File**
  view shows the file with two-way line and column numbers (owner's Q6: B and the File view; A-import's to build).
- **Reconcile, From AI tab: Read with AI** (owner's Q3: B): the AI only reads the statement (a PDF or a picture); its
  lines, dates and closing balance fill the normal Reconcile screen; Finzytrack's own compare shows matches and gaps;
  you check and press Reconcile. The window saves, so ADR-0076 is untouched. The same on Reconcile holdings' and Bring in
  holdings' From AI tabs (I-investments). The chat and AI apps can still do the whole job when asked there. *I*.
- **Ask AI Assistant** where a screen hands a job over (B-core's "ask AI Assistant to rewrite it", phase 2): opens the
  chat with the request and the context. The assistant finishes the job, asking "Looks right?" before it saves; its
  changes show in Activity (ADR-0076). *N*.
- Attach a file in the chat (⌥F, or drop on the panel): a statement, a spreadsheet, an email file, a picture. The
  assistant reads it through a tool, never as part of your message (ADR-0033; *I* inv 5, review:13 L6-03); large files
  are read in pages, never cut in the middle (*I* inv 1.22). *P/I*.

**Phase 2, the full assistant**
- Where each figure came from (ADR-0047): a figure in an answer that a tool gave carries a small "from Accounts
  balances" chip; opening it shows the tool's answer. *I* (inv 1.10 dropped by ADR-0047).
- Step details: each step's line opens to show what it asked and what it found (inv 1.7's details). *P*.
- The side area beside the chat (on the page, or the panel widened): an attached spreadsheet with row and column numbers
  and sheet tabs (inv 1.17, CAP-AI-FILE-PREVIEW), a PDF's pages, a dashboard preview. Resizable by keyboard. *P/I*.
- Dashboards in the chat: it reads the format, writes a recipe, checks it and runs it (B-core's `dashboards.validate`,
  `dashboards.run`), always shows the preview beside the chat first, and saves it only when you say "Save it" (D30). *P* inv 1.12.
- Rules in the chat: from an attached file, a rule written and tried on the file before it is saved, with the lines it
  reads in a card (inv 1.14's table); at most 2 retries when the try fails, each shown (inv 1.15); quick facts asked as
  one question with fields (account from existing ones; currency from the ledger's currencies; optionally how many
  transactions the statement holds, D39) in place of v0.3's fixed
  quick-fill row (inv 1.13). *I*: tried before saving, so no "fake save" (inv 1.16).
- Attach intent (ADR-0033, ADR-0043 release-blocking): with a statement attached and no clear request, one question:
  Reconcile it · Import it once · Analyse it · Make a rule for it, each with one line saying what it does (D7, §A.3.4 F8).
  Comparisons with the ledger are Reconcile's compare operation, never the model's (D22, ADR-0077). *I* inv 1.11.
- Capability profiles (ADR-0033): a small default set of tools plus `guide.get` to load more, so a model on this
  computer gets a small prompt; reads work with a JSON-mode fallback, changes need a model that uses tools. *I* inv 1.11.
- Usage: the chat's ⋯ menu says "This chat used 48,200 tokens (3,100 in answers)" (D43). *N*; no cap (owner's Q5: A).
- AI diagnostics: off by default, on for a set time from Settings → Logs, Copy diagnostics (ADR-0039). *P* inv 1.24.
- The selection as context ("On: Transactions, 3 selected"), so "recategorise these" acts on what you selected. *N*.
- "Ask the AI Assistant for the 3 left", a button on Suggest categories' result when lines are still empty (owner's Q3:
  B; D6: an action, not a standing setting): existing accounts only, sent only when you press it. *P* inv 2.4.

**Settings**: §A.3.1, with **Categories** new (owner's Q4: C: ADR-0027's "the user's explicit rules" get their home;
v0.3 had no such list). **Cut or moved:** inv 2.5 (Analyze's query generation: cut with the Query screen, ADR-0072,
S0215); inv 3.1 (Finzytrack AI: deferred, ADR-0034, ADR-0043); inv 4.1 (Data: moved to Settings → Workspace,
L-Workspaces); inv 4.6 (Email import's settings: owner A-email-import (our D21; its row F-E16), proposed for its joint read: lookback per
rule, "Max emails" replaced by Fetch the rest, the IMAP timeout by its fixed connect timeout and Stop (F-E24), "Enable"
and "Default parsing mode" by each rule's own Read with); inv 4.9 (Server: headless and the command line only, CAP-SET-SERVER); inv 4.10 (Documents: CAP-DOC-ORPHANS, lane
A, shown as Settings → Documents); inv 4.12 (Import Rules: A-import's rule editor); inv 4.13 (Dashboards and the colour
theme: B-boards' Settings → Dashboards); inv 4.15 (the wizard's AI step: Settings → AI Assistant, L-Workspaces); inv 1.10
(warning cards: dropped, ADR-0047); inv 1.13 (the fixed quick-fill row: a question with fields, phase 2).

### A.3 Screens and flows

#### A.3.1 Settings (⌘,)

One page. A list of sections on the left, the open section on the right. **Each section has one scope** (D5), said once
under its title: "This workspace" (the workspace's settings folder, travels with it), "This computer" (the app's own
settings; in a headless install the line says "The computer Finzytrack runs on", D41, conventions §1 as L-Workspaces
amends it, Workspaces joint read A18/T23), "Your ledger" (written into your ledger file). **One named departure from
D5** (Workspaces joint read A18, its re-read T11): the **Workspace** section (L-Workspaces Screen 8) has two scopes,
this workspace and this computer; it has no section Save, every row acts at once, and each this-computer part says so.

```
Settings                                        [Search settings ⌘F]
  Workspace          this workspace and this computer   (L-Workspaces; the named departure above)
  General            this workspace
  Categories         this workspace         (your rules for categories; owner's Q4: C)
  Currencies         your ledger
  AI Assistant       this computer
  AI apps            this computer          (S-K)
  Import rules       this workspace         (A-import)
  Dashboards         this workspace         (B-boards)
  Documents          this workspace         (lane A, CAP-DOC-ORPHANS)
  Backups and logs   this computer
  About
```

- **Search** (⌘F) filters the list to sections with a matching field label or help text, and opens the first; Enter on
  a result opens that field.
- **Save, per section** (owner's Q4: A): a workspace or ledger section's Save is a change in Activity with Undo; a
  this-computer section's Save writes at once with a toast "Saved." and Undo in it (⌥T reaches the toast, then Undo;
  conventions §6: a saved change is undone from its toast or in Activity, where ⌥Z is "undo a saved change"; T19;
  **[board change]**: boards 3, 6 and 8 print the toast's Undo as "⌥Z"). "Revert" (D32: was "Reset")
  puts back the section's unsaved edits. Each section has one scope, so one Save has one meaning (D5).
- **Moving between sections keeps their unsaved edits** (D8): a section with unsaved edits has a dot in the list;
  nothing asks while you move inside Settings. Leaving Settings with unsaved edits asks once, naming each section:
  "Leave without saving? General has 2 unsaved settings, Currencies 1." (Leave · Stay, focus on Stay). Named departure
  (4) from conventions §6, whose "leaving never asks" is about drafts kept on disk; settings edits are not kept. Built on
  the edit-buffer machine (ARCHITECTURE §7, T23).
- **A setting hand-edited in the file:** read again when the section opens; a bad value shows on its field with the full
  file and line and the reason, and the default in use: "Line 12 of Household's settings file (.finzytrack/settings.yaml):
  'retention' must be a whole number. Using 100 until it is fixed. [Open the settings folder]" (CAP-SET-YAML, D36).
  **One exception, "Allow AI in this workspace"** (T1: it fails closed): a bad or unreadable value reads as **off**, not
  as its default (on), and says so on its field: "Line 4 of Household's settings file: 'allow_ai' must be on or off. AI
  is off here until it is fixed."
- **A settings file from a newer Finzytrack** (T25): its section reads "These settings were saved by a newer version of
  Finzytrack. Update Finzytrack to change them." (conventions §1's one wording, Workspaces A18/T23) and is read only; nothing is written over it. "Allow AI in this workspace" in such a file reads as
  **off** (T1), with the same line.
- Deep links: `/settings/<section>` (`#ai-settings` from v0.3 maps to `/settings/ai-assistant`).
- **With no workspace open** (Welcome; Workspaces A18, its re-read T28): ⌘, opens Settings with its this-computer
  sections only (AI Assistant, AI apps, Backups and logs, About); the workspace's sections appear once one is open.
- **On a narrow window** (D23, EP-31): the list is the page; choosing a section opens it with Back.

**Workspace** is L-Workspaces' screen 8; **AI apps** is S-K §9 as built (K3a), moved into this frame unchanged;
**Import rules**, **Dashboards** and **Documents** are their designs' screens; this design draws only the frame.

**General** (this workspace):
```
Uncategorised account [None ▾]   None: Suggest categories fills only empty lines.
Default currency      EUR, your ledger's first      [Override…]          (moved here from Currencies, T12)
Allow AI in this workspace   [on]   Off: the AI Assistant and AI apps can't read or change this workspace.
Notices               [Show dismissed notices]
Clear activity        [Older than 90 days ▾]  [Clear…]   (30 days · 90 days · 1 year · Everything reviewed)
```
- **Uncategorised account** (D18; INV-15): a new workspace starts with **None**; a picked account must exist (the
  account combobox). None means Suggest categories fills only empty lines; an account means it also fills lines booked to
  that account (A-import J-D5; A-transactions Δ17: with no such account set, ⌥C fills empty slots only and says once
  "Name your uncategorised account in Settings to also fill its postings."; with neither, the button is disabled with
  that reason; T21).
- **No "Suggest categories" switch** (owner's board-1 comment; draft 2 had one): Suggest categories is a button (⌥C) on
  Import and Transactions and nothing fills categories by itself (A-import Flow 1 step 5, IC6; A-transactions Δ17), so a
  switch would only disable the button. v0.3's "Engine: Classifier or AI" goes too: the tiers are fixed (A-import Q4 C)
  and the AI is a button on the result (owner's Q3: B; D6, §A.3.3). "Your rules" for categories are seen and edited in
  **Categories** (below; owner's Q4: C).
- **Default currency** (ADR-0052; T12): the workspace's Finzytrack-only override lives here, in this workspace's
  section, since it is not written into the ledger: "EUR, your ledger's first" · **Override…** (an operating currency),
  then "USD, set here (your ledger's first is EUR) · Use the ledger's". Currencies shows it and links here.
  **[board change]**: board 1 has no such row and board 4 draws Override… in Currencies.
- **Allow AI in this workspace** moved here from AI Assistant (D5: one scope per section); it saves through Activity and
  takes effect at once, even before the save finishes, when switched **off** (T7: fails closed); a bad, unreadable or
  newer value reads as off (T1, above). An AI caller can never turn it on (window only, §B.5). The AI Assistant section
  says "AI is on in Household · Change…" (a link here). **Stated limit until it lands** (owner, 2026-12-19, on the
  re-read's Q1: "Ship without it"): the switch comes with ST2b, which waits for A-import's I12, while the chat, Read
  with AI (Import and Reconcile) and the email import's Read with AI (EM12) ship before it. **Until Allow AI in this
  workspace lands, the only way to keep AI off a workspace is to leave the provider unset**, which keeps it off every
  workspace on this computer. Until then the row is not shown, and the AI Assistant section's line reads "AI is on in
  every workspace while a provider is set." (**[board change]**: boards 1 and 3 draw the switch and "AI is on in
  Household · Change…".) Once ST2b lands, every AI path reads the switch, failing closed (T1).
- **Clear activity** (D13 moved it here: it clears this workspace's Activity, not this computer's; CAP-SET-ACTIVITY-CLEAR;
  owner's Q7: "B"): a choice **Older than 30 days · Older than 90 days · Older than 1 year · Everything reviewed**
  (90 days preselected), then Clear…, which counts first: "Removes 412 changes from Household's Activity, with their
  Undo. Keeps 5: 3 from this session, 2 AI changes not reviewed yet. This can't be undone." **Clear 412 changes**
  (destructive, focus on Cancel; INV-16). It **never removes this session's changes** (made since Household was opened
  this time: their Undo may still be wanted), **an AI change not reviewed yet** (of the AI Assistant or an AI app;
  ADR-0076's review comes first), or a change whose outcome is not known (T11). "Everything reviewed" is the "clear all":
  every other change. Nothing to clear: "Nothing older than 90 days to clear." with Clear disabled.

**Categories** (this workspace; owner's Q4: "B, but … make it regex based, so power users have more power in specifying
the rules, rather than simple payee->account" → "C"; ADR-0027 tier 1, "the user's explicit rules"):
```
Categories                                                       This workspace
Suggest categories tries your rules first, top to bottom, then "last time", then the classifier.
   #  When                                         Use                         Past matches
   1  Payee contains "corner bistro"               Expenses:Food:Dining        14
   2  Narration contains "parking"                 Expenses:Transport:Parking   9
   3  Payee or narration matches  ^(UBER|LYFT)\b   Expenses:Transport:Taxi      22
[Add rule… ⌥N]                                     ⌥↑ ⌥↓ move the focused rule
```
- **A rule:** **Match** Payee · Narration · Payee or narration (default Payee); **Contains** a text (the default; any
  case, spaces trimmed) or, with the switch **Regular expression** on, a pattern (any case unless the pattern says
  otherwise, searched anywhere in the text; `^` and `$` anchor it); **Use** an existing account (the account combobox;
  INV-15: never a new one), **never the uncategorised account** named in General (T11: Save refuses it, "This is your
  uncategorised account: a rule can't send lines there."). Rules are tried **top to bottom; the first that matches gives
  the category**, and the suggestion says which: "your rule 1" (A-import's source words, "· your rule").
- **Past matches** (the list's column; T9): how many past transactions each rule gives its category to **today, in the
  list's order**: a transaction counts for the first rule that matches it, as Suggest categories would try them, so a
  rule shadowed by an earlier one shows fewer. Counted on the backend by `categories.rules.list` (§B.4), kept until the
  ledger changes.
- **Rule editor** (a dialog from Add rule… or Enter on a rule; Delete… beside Save): Match, the text or pattern, Use,
  and under them **the match preview over your past transactions**, the same engine and the same text Suggest categories
  will use, run on the backend (never the browser's own regular expressions, whose dialect differs): "Matches 14 past
  transactions · 12 are on Expenses:Food:Dining · 2 on other accounts · 1 is taken first by rule 1", then the matches,
  newest first (date, payee, narration, the account they are on now, the matched part marked), 50 at a time. **"The
  account they are on now"** (T10) is the account of the posting Suggest categories would fill: a transaction with
  exactly one posting outside the statement kinds (`RECONCILED_KINDS`, as §A.3.3's matching) has that account; one with
  two or more such postings is a split and is counted on its own, never under a guessed posting: "Matches 17 past
  transactions · 12 are on Expenses:Food:Dining · 2 on other accounts · 3 split". It
  updates as you type with the same typing pause as the import rule editor (A-import Flow 6, below in §A.3.3). Save
  (⌘S) is a change in Activity with Undo; **saving changes no past transaction**: the rule acts on the next Suggest
  categories (on Import and Transactions). Plain words, no green (D26).
- **A safe engine:** patterns run on a linear-time engine (RE2: no back-references, no look-around), so no pattern can
  hang Finzytrack; a pattern using what RE2 lacks is refused on its field: "Not supported here: back-references (\1).
  Finzytrack's patterns run in a time that never explodes." A pattern that does not parse: "Not a valid pattern: missing
  ) at the end." The switch's help: "Regular expressions, for advanced use. Contains is enough for most payees."
- **Also from a line** (owner's mock-up 2 question: "Does it just pick the payee and create a rule using contains?"):
  on Import's and Transactions' review table, a line's ⋯ has **"Always use this category for Corner Bistro…"**. It
  opens the same rule editor over the page you are on (the import stays as it was), **prefilled and not saved**: Match
  Payee, **Contains** the line's payee as written ("CORNER BISTRO"; a line with no payee: Match Narration, its
  narration), **Use** the line's category when it has one (else empty, "Choose the account"; also empty when the line is
  on the uncategorised account, T11). The match preview shows
  at once what that rule would catch in your past transactions, so you **narrow it** (shorter or longer text), **widen
  it** (Payee or narration), or switch on Regular expression before Save ⌘S. Escape discards it; nothing is saved
  until Save.
- **Where a new rule goes:** at the end of the list (Add rule… and "Always use…" alike), so no existing rule changes
  meaning by a save. When an earlier rule already takes some of its matches, the preview says so, "3 are taken first
  by rule 1 (Payee contains "bistro")", with **Move above rule 1**, which puts the new rule just above it on Save; the
  list's ⌥↑ ⌥↓ do the same later. When an earlier rule takes all of them (an exception to a wider rule: UBER *EATS is
  food, though rule 3 sends every UBER to Taxi): "All 4 are taken first by rule 3, so this rule would never act." with
  **Move above rule 3** and **Edit rule 3**; Save stays allowed (board 6).
- **Order, stated** (owner's question "are the rules applied in sequence, stopping on first match?"): yes. Suggest
  categories tries the rules top to bottom and **stops at the first that matches**; that rule gives the category and
  the line says "· your rule N". Only lines no rule matches go on to "last time", then the classifier.
- **No section Save:** each rule saves from its editor; a move (⌥↑ ⌥↓) or a Delete saves at once, each a change in
  Activity with Undo in the toast (⌥T reaches it; T19), so the section never holds unsaved edits.
- **Empty:** one line, "No rules yet. Suggest categories uses "last time" and the classifier." with Add rule…;
  ⌥↑ ⌥↓ (departure 6) and Delete… on the focused rule; ⌘⌫ on a focused rule is Delete… (asks first).
- **Hand edits** of the file (`.finzytrack/categories.yaml`) follow the settings' rule: a bad rule is shown with its
  line and reason and is skipped by Suggest categories until fixed (CAP-SET-YAML).

**Currencies** (your ledger; D19, D3):
```
Default currency   EUR, the first of these          (override: General)
Money currencies   [EUR ✕] [INR ✕] [USD ✕]   [Add currency…]
Codes not listed here count as money only when they are currency codes such as GBP; VOO or BTC count as securities.
```
- **This is where a ledger's main currency is changed** (Workspaces A18, its re-read T10): it is the first operating
  currency, so reordering or adding the chips below changes it; L-Workspaces' Screen 3 and quick start point here, the
  hand edit of the ledger only until this section lands (ST4b).
- Default currency (ADR-0052): the first operating currency, shown here read only; the Finzytrack-only override is this
  workspace's, so it lives in General (T12: one scope per section, D5), and this line then reads "USD, set in General
  (your ledger's first is EUR)" with a link there. **[board change]**: board 4 draws Override… here.
- Chips of the ledger's `operating_currency` options; Add currency… (a code the ledger declares or an ISO 4217 code);
  ⌘⌫ on a chip removes it. The help line follows conventions §1 "Holds or allows a security" (an ISO code is never a
  security). Empty list: "No currency listed: currency codes such as EUR count as money, anything else as a security."
- Save writes `option "operating_currency"` into the root file through a plan (Activity, Undo; ledger write, promoted by
  the owner's line before real ledgers, T12).

**AI Assistant** (this computer; D16 order and presets; owner's board-2 and board-3 comments):
```
AI Assistant                                         This computer
Provider          [Anthropic ▾]      Anthropic · OpenAI · LM Studio · Ollama · Other OpenAI-compatible
Server address    https://api.anthropic.com         (filled by the provider; editable for Other)
Key               Saved                     [Replace…] [Remove…]
Model             [claude-sonnet-4-6 ▾]     (listed by the service; you can type one)
                  [Test connection]   Connected in 1.2 s. The model can use tools.
▸ Advanced
AI is on in Household · Change…
What is shared with the AI service ↗
```
- **Provider presets** (D16): Anthropic, OpenAI, LM Studio (http://127.0.0.1:1234/v1), Ollama (http://127.0.0.1:11434/v1)
  fill the server address; Other OpenAI-compatible asks for it. Order: Provider, Server address, Key, Model. **Model** is
  a list read from the service once the key works (`ai.provider.models`), and typing a name is allowed.
- **Key** (D12): Add key… / Replace… opens a field with **Save key**, which saves at once (outside the section's Save);
  Remove… asks first (focus on Cancel): "Remove the key? The AI stops working until you add one. This can't be undone."
  Neither has Undo. Never shown once saved. Optional for a server on this computer.
- **Where it may send** (IM3; owner's Q1: "A"): a key, request headers and your data only over https, or over plain
  http only to this computer (a loopback address); a server elsewhere on your network needs https. The refusal sits
  under Server address when you save: "Finzytrack sends to an http address only on this computer. Use https."
- **Never told to AI callers** (owner's Q2: "A"): the provider, server address and model are shown only here; they are
  read only by `ai.provider.get` and `settings.app.get`, both window only (T17), so neither AI apps nor the AI Assistant
  itself can read them.
- **The key and headers belong to their address** (T14; the orchestrator's answer: both): changing Server address (or
  the provider, which changes it) to another host asks on Save: "Remove the key and request headers, or keep them for
  api.example.net?" with **Remove** (focus) · Keep for api.example.net · Cancel. Until you answer nothing is sent; the
  key and headers are saved with their address's origin and never sent to any other.
- **Test connection:** "Connected in 1.2 s. The model can use tools." / "Connected. This model cannot use tools: it can
  answer questions, not make changes." / the service's words. Plain text, no green (D26).
- **Advanced** (closed; D32, T24; ranges in §B.5's table): Temperature (0-2, default 0.1; hidden when the model refuses
  one), Longest answer (tokens; Anthropic 8192; empty for OpenAI-compatible means the server's own limit), Steps per
  request (1-50, 12), Wait for an answer (10-600 s, 120), **Request headers** (owner's board-2 comment: for a server
  behind Cloudflare Access or a proxy, such as `CF-Access-Client-Id` and `CF-Access-Client-Secret`: rows of name and
  value; values are kept like the key, in the secrets file, shown as "Saved" with Replace… and Remove…, sent only over
  https), and Extra request settings (a JSON object merged into the request body; refused there: temperature, the longest
  answer, tools, streaming, parallel tool calls, and anything named like a header, which goes in Request headers).
- **"What is shared with the AI service ↗"** opens the docs page in the browser:
  `https://docs.finzytrack.com/reference/ai-data-sharing/` (v0.3's link, `GeneralSettingsTab.vue:124`; the v0.4 docs
  slice AS16 keeps the path or updates the link).
- **Not set up:** Provider empty and one line "Choose where the AI runs: a service such as Anthropic or OpenAI, or a model
  on this computer." Everywhere else, AI controls are disabled with "The AI Assistant is not set up. [Settings…]" (the
  mock-up's U5 wording, one Settings… link).

**Backups and logs** (this computer): "Backups are always made. Keep the last [100]." (10-10,000; lowering it deletes the
oldest backups beyond the number at the next backup, said under the field: "Lowering this deletes older backups.") ·
Show backups folder (desktop; the path with Copy in a browser) · Log level **Errors · Warnings · Info · Debug** (Info by
default; Debug adds timings and codes, never amounts, names or texts, ADR-0039) · Largest log file [5] MB (1-100) · Old
log files kept [3] (0-20) · AI diagnostics: [Turn on for 1 hour] → "On until 15:40 · Turn off" (phase 2).

**About:** Finzytrack 0.4.0, GPL-2.0-or-later (the repository's licence; the mock-up's U13); Documentation, Website,
Source, Discussions; Diagnostics with Copy; Report an issue (opens the tracker with the diagnostics filled in);
Acknowledgements (inv 4.14).

**States:** loading (skeletons after 300 ms), a section that cannot be read (the reason, "Open the settings folder"),
saving, Not saved (the reason; the fields keep your values), a newer settings file (above).

**Keys** (conventions §5's global keys apply):

| Key | Does |
|---|---|
| ⌘, | Settings (shell, exists) |
| ↑ ↓ · Home End | Move in the section list (one Tab stop); the section opens when focused, its unsaved edits kept |
| Tab | From the list into the section's fields, in reading order |
| ⌘F | Search settings |
| ⌘S | Save the open section (keeps a field's edit first); in the categories rule editor, save the rule |
| ⌥N · Enter · ⌥↑ ⌥↓ · ⌘⌫ | Categories: Add rule… · open the focused rule · move it up or down · Delete… (asks first) |
| Space | Turn a switch on or off |
| ⌘↵ · Esc | A dialog's main button · close it; focus returns to its opener |

#### A.3.2 The AI Assistant: the panel and the page

**One chat, two places** (owner's Q1: B): the **panel**, docked on the right of any page, and the **page**, AI Assistant
(⌘8), the same chat full width with the side area (phase 2). Opening the page closes the panel.
**Opening the panel without a key** (D1): a top-bar button **"AI Assistant ⌘J"** beside Notifications; ⌘J does the same.

```
AI Assistant                                [New chat ⌘⇧O] [⋯] [✕]
AI can make mistakes — review output carefully. What is shared ↗
─────────────────────────────────────────────────────────────
You  How much went to groceries in November?
     On: Transactions, November 2026

  › Read the totals of Expenses:Food:Groceries for November 2026
  Expenses:Food:Groceries: 412.30 EUR in November 2026, from 54
  transactions.

You  Add yesterday's 45.00 dinner at Corner Bistro on the Visa card.

  › Proposed 1 transaction
  ┌ Looks right?                                              ┐
  │ Adds 1 transaction  2026-12-17 · Corner Bistro · Dinner   │
  │       Expenses:Food:Dining          45.00 EUR             │
  │       Liabilities:Visa             −45.00 EUR             │
  │ [Save ⌘↵]  [Don't save]                                   │
  └───────────────────────────────────────────────────────────┘
  › Saved
  ┌ Saved 1 transaction                          Not reviewed ┐
  │ Adds  2026-12-17 · Corner Bistro · Dinner                 │
  │ [Show Activity]  [Undo]                                   │
  └───────────────────────────────────────────────────────────┘
─────────────────────────────────────────────────────────────
On: Transactions, November 2026 ✕
[ Ask a question, or tell it what to do…              ] [Attach ⌘U]
Enter sends · Shift+Enter new line                     [Send]
```

- **Header:** "AI Assistant"; **New chat** (⌘⇧O): drops the chat, with "New chat started. Undo" in the toast while the
  server still holds the old one (D42); a chat with unfinished staged work asks first ("This chat has an unfinished
  import. Discard it with the chat?"), and that work is discarded only when the old chat is finally let go, when the
  toast's Undo is gone, so Undo brings back the chat with its work (T29); ⋯ (Usage, phase 2; Copy chat as text, tool answers left out, T24; Open as page /
  Open beside the page); ✕ closes the panel (the chat stays). The trust line and "What is shared ↗" (the docs page)
  under the title (inv 1.1, kept).
- **Messages:** yours as text; the assistant's as safe markdown. Each step is one grey line starting with ›, in the
  operation's own words, never a tool's name. The reasoning block, when the model gives one, is **open while it streams
  and closed when the answer is done** (D34; inv 1.6). A finished answer says no figure in words of direction
  ("You spent", D15): it names the account and the figure as the operation gave it.
- **"Looks right?" before every save** (owner, 2026-12-19: "This is what I'm intending to do. Looks right?" and the
  user says okay and then still has the possibility to review and undo afterwards"): before the AI Assistant saves any
  change, Finzytrack shows the plan as a question card, **written by Finzytrack, never by the model** (T2): the title
  "Looks right?", the plan's summary and net effect as conventions §6's labelled lines (at most 5, then "Show what
  changes"), its warnings in Finzytrack's words, and two buttons, **Save ⌘↵** (it reads **Save anyway** when the plan has a
  warning) and **Don't save**. Once per plan, not per transaction: "Adds 40 transactions" is one question. **The press
  is the save**: Finzytrack applies the plan on your Save and tells the assistant the outcome (§B.3 item 7; T31).
  Several undos asked together are one plan each, so one question each, newest first (once per plan, as S1025 left to
  this design). Don't save tells the assistant, which may propose again. The question stays answerable after a reload;
  a newer message closes it as "not answered", nothing saved. **A question whose plan expired** (T4: 15 minutes, the
  assistant's plans past its quota, or AI turned off in this workspace, each dropping the plan) cannot be saved: its
  buttons go and it reads "Not saved. The proposal expired; ask again." 
- **Change cards** (one per save, from the trail, never from the model): the title in the plan's counts ("Saved 1
  transaction"), "Not reviewed" (ADR-0076: every AI change is reviewed in Activity; having pressed Save does not change
  that), **Show Activity** (D35), **Undo** (the window's undo, a person's, S0310). The lines are on the question card
  above it, not repeated. Not saved: "Not saved." with the reason. Unknown yet: "Saving… Finzytrack will tell
  you when it knows." then the outcome (polled from `changes.get`, also after a reload). The assistant's prose does not
  repeat the save (D33).
- **The assistant's questions:** choices as buttons under the question; the composer stays open. Three kinds:
  - **Looks right?** before a save (above). **A warning** is part of it, in conventions §3's gap words (D14): "This
    would change a reconciled balance: Liabilities:Visa, the check at the end of 2026-11-30 would need +45.00 EUR to
    agree." with **Save anyway** · **Don't save**. Only a press (never typed text) lets the assistant save or
    acknowledge, bound to that plan and its preview (D29's rule, written into conventions §6).
  - **A clarifying question** (the model's words, phase 2 J9), its answers sent as your next message.
  - **A password** (T3): a PDF's password field drawn in the chat ("This PDF has a password. It is opened on this
    computer and never sent to the AI."); it never becomes a message.
- **Composer:** "Ask a question, or tell it what to do…" (owner's board-6 comment: covers questions, changes, dashboards
  and rules in one line); Enter sends, Shift+Enter a new line; **Attach ⌘U** (a file chip appears above the field); the
  context chip ("On: Transactions, November 2026", ✕ removes it for this message; no chip on the AI Assistant page).
  While an answer streams, Send reads **Stop ⌘.**
- **Empty chat:** "Ask a question, or tell it what to do." and four examples as buttons that fill the field, one per
  kind: "What did I spend on food last month?", "Add a transaction…", "Why doesn't my Checking balance match?", "Make
  an import rule for this file…" (a dashboard example joins in phase 2).
- **The panel:** 400 px wide by default, resizable by its edge (a focusable separator: ← → by 40 px, Home End), never
  over a dialog; **toasts move to its left while it is docked** (D9). On a narrow window it is a full-screen sheet with
  Close, the resize edge hidden (D23). It stays open across pages; its chat belongs to the open workspace, and a
  workspace's chat is dropped when the workspace closes (T13).
- **Copy:** each message has a visible ⋯ with Copy (D23), as well as ⌘C on a focused message.

**Keys** (scope `panel`, while focus is in the panel or on the AI Assistant page; shell keys always):

| Key | Does |
|---|---|
| ⌘J | Open the panel with the focus in its field; in the panel, close it and give focus back to the page (shell; new) |
| ⌘8 | The AI Assistant page (exists) |
| Enter · Shift+Enter | Send · new line |
| ⌘. | Stop the answer (also the Stop button; new) |
| ⌘⇧O | New chat (fires from the field, D2; new) |
| ⌘U | Attach a file (fires from the field, D2; new); ⌥F does the same when the focus is off the field (§5's "Choose a file", a single rule: in a browser it focuses the path field; Workspaces A18/T23, its A9) |
| ⌥J | The next thing needing you in the chat: a waiting question, then a change saved with a warning (departure 3) |
| ⌘↵ | Save (Save anyway when it has a warning), on the focused "Looks right?" question, whichever of its buttons has focus: one meaning, conventions §5's primary action (T16); Don't save is its button |
| Shift+Tab from the field | Back through Attach and the chips, then into the messages (one Tab stop); ↑ ↓ move between messages and cards; Enter on a step line opens its details (phase 2); Tab moves into a card's buttons |
| ⌘C on a message | Copy it as text |
| Esc | Give focus back to the page (the panel stays open); in a menu or chip, close it |

**Focus order** (D2, corrected): the header buttons, the messages, the file and context chips, the field, Attach, Send;
Shift+Tab from the field therefore meets the chips first, then the messages. A screen reader hears each finished answer
once (a polite live region). Off macOS, ⌘J is Ctrl+J, which is Downloads in Chrome, Edge and Firefox; whether the page
can take it in a browser and in WebView2 joins BL-0528's hand check with ⌘⇧O and ⌘U (D37, T-Q3).

#### A.3.3 In-screen actions

Two patterns, by who finishes the work:

| Pattern | Words on the button | Who reads | Who saves | Activity's Who | Used for |
|---|---|---|---|---|---|
| **Read with AI** (the window asks the AI for one reading, a fixed answer shape, no tools) | "Read with AI", "Make a rule with AI", "Suggest a fix with the AI Assistant", "Ask the AI Assistant for the 3 left" | the AI Assistant, for the window | **you**, after checking it on the page | You (the file's row says "Read by the AI Assistant") | turning a file or text into lines, a rule or suggestions on the screen you are on |
| **Ask AI Assistant** (a hand-off to the chat) | "Ask AI Assistant…" | the AI Assistant | **the AI Assistant**, after your "Looks right?" Save (ADR-0076 as amended) | AI Assistant, Not reviewed | jobs of several steps you hand over (a dashboard's rewrite, phase 2) |

| Screen | Action | Pattern | Phase | Built by |
|---|---|---|---|---|
| Import, With AI tab (A-import board 2c, its "later" state) | Read with AI (a file or typed text) · Make a rule with AI (a file) | Read with AI | 1 | AS6, AS7 here; A-import's tab |
| Import, a file no rule reads | Try with AI → (A-import: to the With AI tab with the file) | — | 1 | A-import I10 |
| Import rule editor (CSV, XLS) | Suggest a fix with the AI Assistant | Read with AI | 1 | AS7b (after A-import I13b) |
| Import, Email tab | Read with AI · Read these with AI · Suggest a fix | Read with AI | email 1, 3 | A-email-import EM12, EM8a |
| Reconcile, From AI tab | **Read with AI**: fills the normal Reconcile screen; you check and press Reconcile (owner's Q3: B; replaces A-accounts' "Ask AI Assistant" there) | Read with AI | 1 | AS6c, AS6d here; A-accounts UI4a/UI4e's tab |
| Reconcile holdings, Bring in holdings, From AI tab | Read with AI, the same way (owner's Q3: B) | Read with AI | 1 / 2 | I-investments + AS6c |
| Settings → Import rules, Import ("Make a rule…") | Finzytrack's own best guess in the editor; the File view (owner's Q6: B) | — (no AI) | 1 | A-import I13c, I13e |
| Dashboards (an old file; the editor) | Ask AI Assistant to rewrite it · Ask AI Assistant… | Ask AI Assistant | 2 | B-core, B-boards + AS11 |
| Transactions, Import (after Suggest categories ⌥C) | "Ask the AI Assistant for the 3 left" (owner's Q3: B; D6) | Read with AI | 2 | AS15 |

**The With AI tab** (redrawn from A-import's approved board 2c, its "later" state; owner's board-11 comments and
mock-up 2 review):
```
Import          With rules · Email · With AI
A file                                     Or type or paste text
┌ Drop a file here ────────────────────┐   ┌──────────────────────────────────────┐
│ PDF, PNG, JPG, CSV, XLS, TXT         │   │ Paid 45 for dinner at Luigi's on the │
│ or [Choose a file… ⌥F]               │   │ Visa card yesterday, EUR             │
└──────────────────────────────────────┘   └──────────────────────────────────────┘
For this statement   Account [Liabilities:Visa ▾]          Currency [EUR ▾]
                     named in the text: "Visa" · check it   named in the text: "EUR"
[Read with AI ⌘↵]  [Make a rule with AI]  [Make a rule…]   The AI Assistant sends this file or text to its AI service to read it.
```
- **Two inputs, side by side, the same size** (the owner's questions on mock-up 1 and 2): a drop area with Choose a
  file… for a file, and a text box for typed or pasted text, each half the width and of one height, each with its
  one-line caption above ("A file", "Or type or paste text"). Read with AI reads whichever has something; with both
  filled, it asks which. Make a rule with AI and Make a rule… are offered only for a CSV or spreadsheet file.
- **Account and Currency sit below both inputs, "For this statement"** (owner, mock-up 2: "would the Account and
  Currency dropdowns be automatically filled with that? Or are those only for the drop a file action? (If yes, that
  should be more obvious)"): one pair for whichever input is read, never the AI's choice (D4).
- **Prefilled by plain matching, not by the AI** (nothing is sent to read them), each with its reason under the field:
  - **a dropped file:** A-import's own detection (IC1: the rule whose file-name pattern or header line fits gives its
    account and currency, "from the rule Kaveri Bank"; an OFX file's account id on an `open`), else the matching below
    on the file's name;
  - **typed or pasted text** (and a file's name): an **account** when the text names **exactly one** open Assets or
    Liabilities account (the statement kinds Reconcile's marker uses, `app.domain.accounts.RECONCILED_KINDS`, S0337: a custom-named root of those kinds included, never a name compared), by its full
    name or by its last part as a whole word in any case ("Visa" → Liabilities:Visa); a **currency** when the text names
    exactly one of the ledger's currencies as a whole word ("EUR"), else the account's own currency when its `open`
    allows exactly one. Two candidates fill nothing and say so under the field: "The text names Visa and Checking:
    choose one." Expense and income accounts in the text are the lines' other side, never "for this statement";
  - the fields follow the input last changed; a value you chose by hand is never overwritten by a later match.
- **Always confirmed before reading** (D4 kept): a prefilled field says "named in the text: "Visa" · check it" or
  "from the rule Kaveri Bank"; Read with AI is disabled with "Choose the account for this statement" until both fields
  hold a value; pressing Read with AI with the pair on screen is the confirmation, and the file row then says
  "confirmed by you" under each (as board 2b's row does for a rule's file).
- **What it makes** is a file row and lines exactly as a rule-read file's: the source row of A-import board 2b ("Read by
  the AI Assistant · 15:10", Remove…), then the shared review table of the approved design (the Transactions grid's
  import mode: checkbox, Status, #, Date, Payee, Account, Amount, Currency; two rows per transaction, the anchor
  posting and its other side; the chips All · Needs review · Needs a category · Already in your ledger · Left out;
  Suggest categories ⌥C; "Put the remaining N in…"; the per-account footer), and the Save bar "Save 5 transactions ⌘S"
  with its "Still open" list (D25; conventions §1 "Save"). No per-line AI mark (D38): the file row says who read it.
- **Save opens the review once** (joint read J-M4): lines the AI Assistant read carry `read_by: ai_assistant`, so the
  import's plan has the review reason `agent_read` (A-import "Save's facts", A-email-import Q15: "Same flag
  (Recommended)"), and in the window that reason opens the review before saving (ADR-0076 decision 1: the flags still
  open the review when the window saves). The review names it: "5 transactions read by the AI Assistant from
  visa-2026-11.pdf. Check them against the statement." Save there saves; the change is You's.
- **A CAS goes to Investments** (I-investments [JR2-J3]; joint read J-M8): a PDF dropped here is first checked with
  `investments.recognise_statement`, as on the With rules tab; a CAS reads "This is a CAS: Investments reads it." with
  Open in Investments, and Read with AI is not offered for it; a protected PDF shows A-import's line "If this is a CAS,
  open it in Investments: it asks for the password there." beside its password field. A-import I10's must-not-pass row
  covers this tab too.
- A PDF with a password shows the password field on its row before reading (T3); the password is opened on this
  computer and never sent.
- A reading that fails leaves the page as it was: "The AI service did not answer: rate limit reached. Nothing was
  changed. Try again". With no provider, or AI off: the buttons disabled with one line and Settings… (U5, U6).
- **What the AI is sent** (T15): text as text (typed text, a CSV, a spreadsheet's rows, a PDF's own text); a picture
  as an image; a PDF with no text (a scan) as pictures of its pages. A picture or a scanned PDF needs a model that reads
  pictures (Test connection says so: "The model can use tools and read pictures."); with one that cannot, Read with AI
  says before sending anything: "This model can't read pictures. Choose one that can in Settings → AI Assistant, or
  type the lines in the text box."
- **One reading at a time** (T6): while a reading runs, its row says "Reading…" with Cancel and Read with AI is
  disabled; Cancel stops it (nothing is added); leaving the page does not stop it; switching the workspace or quitting
  does.

**Make a rule with AI** (F6, D4, T19; owner's board-12 comments):
1. You confirm the rule's **Account** (existing accounts only) and **Currency** first (D4), then Make a rule with AI.
2. The rule comes back tried on the file (`import.rules.try`): "Reads 36 of 37 rows" with the row it cannot read and
   why ("Row 38: 'Closing balance' is not a date"). Plain text, no green (D26).
3. **Until the rule editor exists** (A-import I13b; T19), the result opens in a try-only view: the rule text read only,
   the rows it reads and does not, **Save rule** (needs I13a) or **Discard**. Once I13b exists it opens in the rule
   editor, unsaved, its lines marked as suggested; **Back** returns to where you came from (D20: one editor, opened from
   Settings → Import rules or from Import).
4. The editor's preview is A-import's (Flow 6): live (owner's Q5: "A is fine"), with the typing pause below.
5. The manual way beside it (owner's Q6: "B"): **Make a rule…** next to Make a rule with AI, and A-import's own "make a
   rule…" (Flow 3) and "New rule" (Settings → Import rules), all open the editor with Finzytrack's best guess (below).

**The rule editor's typing pause** (owner's Q5 question "how is a pause in typing handled?"; a refinement of A-import
Flow 6, which tries the rule 300 ms after the last key and lets a newer try cancel an older one):
- While the text does not parse as a rule, the **last good preview stays, dimmed**, never emptied and never flashing.
- Only after **about 1.5 s without typing**, or when the focus leaves the editor, one quiet line appears beside it:
  "Not a complete rule yet: line 6, 'columns' needs a date column." (the parser's line and reason).
- The moment the text parses, the preview refreshes at once and the line goes.
- **Save (⌘S) still refuses a rule that does not parse**, naming the line and the reason (A-import Flow 6).

**Finzytrack's best guess** (owner's Q6: "B"; A-import's editor, slice I13c): Make a rule… opens the commented template
filled from the file: the separator (and the encoding, when the file is not UTF-8); the title row (so `skip_lines_start` counts the lines up to and
including it); `column_count` and the column titles as comments; a date column and its format **only when every data
row reads one way**; the account and currency from the source row when you chose them. **Each guessed line carries the
comment `# guessed: check`**, and the editor counts them ("5 guesses to check"). The saved rule states its layout, so
nothing is guessed when it reads (owner's "stated facts over guessing": the guess only fills the form). Anything not
guessed stays the template's commented example.

**The File view** (owner's Q6 idea, verbatim in review:L-assistant/owner-input; A-import's editor, slice I13e; parity with v0.3's
rule screen): beside the result preview, tabs **Result · File** (a tab list: ← → when a tab is focused, conventions §5). File
shows the sample as Finzytrack reads it, a grid, with:
- **row numbers on both sides:** left from the top, 1..n; right from the bottom, n..1 (the last line is 1);
- **column numbers on top, ascending, and at the bottom, descending** (the last column is 1);
- **the numbering exactly the rule format's:** rows count the file's **physical lines** (A-import: `skip_lines_start`
  and `skip_lines_end` count physical lines, owner 2026-12-11), columns from 1 (v0.3's 1-based `columns:`); so the
  header ends at the line whose **left** number is `skip_lines_start`, and the footer starts at the line whose **right**
  number is `skip_lines_end`. A test pins both against the reader (off by one is the bug to catch);
- **highlights** from the current rule: the skipped header and footer lines dimmed, the date, amount (or debit and
  credit) and payee columns tinted, with the column's role in the top gutter ("date");
- **for CSV, a "Raw lines" switch** showing each physical line as text with the same two gutters (a quoted cell that
  spans lines shows why grid rows and line numbers can differ: the grid row then names both lines, "lines 14-15");
- **for XLS and XLSX, sheet tabs** under the grid; rows are the sheet's rows;
- **keyboard first:** Tab into the grid, ↑ ↓ ← → move a cell, PageUp PageDown, Home End; the focused cell says
  "Line 3 from the top · line 38 from the bottom · column 4 of 6 (3 from the right)" in a line under the grid (also the
  cell's accessible name), so you read the number off and type it into the rule (no new letter key: conventions §5's ⌥
  letters are taken).

#### A.3.3b Reconcile, From AI: Read with AI fills the screen

Owner's Q3: "B". A-accounts' From AI tab, with Ask AI Assistant replaced (the other AI app's request to copy stays):
```
Reconcile Assets:Bank:Checking
File · From AI · Manual
┌ Drop the PDF or picture here ─────────┐
│ or [Choose a file… ⌥F]                │   checking-2026-11.pdf · 2 pages · 180 KB
└───────────────────────────────────────┘
[Read with AI ⌘↵]   The AI Assistant sends this file to its AI service to read it.
Or use another AI app connected to Finzytrack: attach the statement there, then paste: "Reconcile my statement with
Assets:Bank:Checking in Finzytrack."  [Copy]
```
1. **Read with AI** is a job (the row says "Reading…" with Cancel; T9): the AI reads the statement's lines, its dates
   and its closing balance, one structured answer and no tools (the `Llm` port's `read`, the reading core of Import's
   Read with AI, AS6a). The account and its currency are the screen's, never the AI's choice (D4). On the first press
   no reconciliation exists yet: the press starts it for this account and currency, as dropping a file on the File tab
   does (T5); one reading at a time, Cancel stops it, leaving the page does not (T6).
2. The tab then shows what the File tab shows for a file: "From [2026-11-01] To [2026-11-30] Closing balance (EUR)
   [6,992.00]", each editable, under them **"Read by the AI Assistant from checking-2026-11.pdf. Check them against the
   statement."** (A-accounts' UX-D23 words, revived for the built-in assistant), and **Compare ⌘↵** (UX-D26).
3. Compare opens **the normal main screen**: the source line "checking-2026-11.pdf · read by the AI Assistant ·
   2026-11-01 to 2026-11-30 · closing 6,992.00 EUR · Change", the balance line, the parts with your choices, the bottom
   bar's **Reconcile ⌘S**. Matching is Reconcile's compare (D22); the AI matched nothing.
4. You press Reconcile; the window saves (Who: You; the source says "read by the AI Assistant"). ADR-0076 is untouched,
   since no AI caller saves.
- Failure: "The AI service did not answer: rate limit reached. Nothing was changed. Try again"; a statement the AI could
  not read as lines: "The AI Assistant read no transactions in checking-2026-11.pdf. Use the File or Manual tab."
- The chat (and AI apps such as Hermes) can still reconcile from start to end when you ask there: the chat asks
  "Looks right?" with the fixes' summary before saving (F4).

#### A.3.4 Flows

**F1, set up the AI (phase 1).** ⌘, → AI Assistant. Provider: Anthropic (the address fills). Add key…: paste, Save key
(saved at once). Model: pick from the list. Test connection: "Connected in 1.2 s. The model can use tools."

**F2, ask a question (phase 1, the chat).** On Transactions, the top bar's AI Assistant (or ⌘J). The field has the focus
and the chip "On: Transactions, November 2026". "How much went to groceries in November?", Enter. The answer:
"Expenses:Food:Groceries: 412.30 EUR in November 2026, from 54 transactions" (`transactions.totals`; §A.4).

**F3, ask for a change (phase 1, the chat).** "Add yesterday's 45.00 dinner at Corner Bistro on the Visa card." The
assistant reads the accounts (`accounts.list`), picks the existing Expenses:Food:Dining (INV-15 prefers an existing
account; D40) and proposes it (`transactions.add`). Finzytrack asks "Looks right?" with the transaction's lines; on Save
⌘↵ Finzytrack applies it (`changes.apply`, as the chat's caller; T31) and tells the assistant, and the card shows it with Show Activity and Undo. Only when no account fits does it suggest one, marked new, beside the closest ("There is no account for eating
out. Open Expenses:Food:Restaurants (new, beside Expenses:Food:Groceries)?") and open it only on your Yes. A warning is
part of the same question, in Finzytrack's words (Save anyway).

**F4, reconcile from a PDF (phase 1, AI on Import and Reconcile; owner's Q3: B).** Accounts → Checking → Reconcile…
⌥B → From AI → drop `checking-2026-11.pdf` → Read with AI ⌘↵ ("Reading…", Cancel) → the dates and closing balance
filled, "Read by the AI Assistant from checking-2026-11.pdf. Check them against the statement." → Compare ⌘↵ → the
normal main screen: "Statement 6,992.00 EUR · Your ledger 6,835.00 EUR · to agree, your ledger needs +157.00 EUR",
the parts with their choices (2 transactions on the statement, not in your ledger, each with a category to choose) →
Reconcile ⌘S. §A.3.3b.
**The same in the chat** (phase 1, the chat), when you ask there ("Reconcile my statement with Assets:Bank:Checking",
the PDF attached, phase 1's after-the-chat part): the assistant reads it, hands the lines to `reconcile.statement.stage`,
proposes the fixes, asks "Looks right?" with their summary, and on Save saves them and marks the account reconciled only
when the statement agrees (ADR-0076 decision 5). When it does not agree the card says the gap from the operation, in
conventions §3's words ("6,992.00 EUR on the statement, 6,980.00 in your ledger: to agree, your ledger needs +12.00
EUR"), and counts transactions ("31 transactions; 2 are not in your ledger") (D27).
**A hand-off while the chat is busy** (D10, T22; phase 2, AS5: a dashboard's "Ask AI Assistant…"): the request waits in
the composer, not sent, with "Send it after the current answer, or Stop ⌘. and send it now"; a waiting question is
closed as "not answered". Focus lands in the panel's field. A hand-off is added to the open chat, never a new one.

**F5, Read with AI on Import (phase 1, AI on Import).** Import → With AI → drop `statement.pdf` (its password, if any, on
the row) → confirm Account and Currency → Read with AI. A job: the row says "Reading…" with Cancel; leaving the page
does not stop it (T9). The lines arrive in the shared table; you check them and Save 5 transactions ⌘S. Typing "Paid
45 for dinner on the Visa card yesterday" in the text box does the same for one transaction (inv 2.2).

**F6, Make a rule with AI (phase 1, AI on Import).** §A.3.3 above.

**F6b, make a rule yourself (A-import's editor; owner's Q6: B).** Import → `kaveri-dec.csv` (40 lines) "No rule fits this file" →
Make a rule… → the editor opens with the best guess ("5 guesses to check": separator `;`, `skip_lines_start: 1`,
`column_count: 6`, date column 1, date format `%d.%m.%Y`) and the sample beside it. File tab: the last data line's right number is
3, and the two lines under it are "Closing balance" (right number 2) and "Exported 2026-12-01" (1): you type
`skip_lines_end: 2`; the dimmed preview
waits while the rule is half typed ("Not a complete rule yet: line 9 …" after a pause), then "Reads 37 of 37 rows".
Save rule ⌘S.

**F9, a rule for categories (Settings; owner's Q4: C).** On Import, Corner Bistro's line → ⋯ → "Always use this
category for Corner Bistro…" → the editor, prefilled: Payee contains "Corner Bistro", Use Expenses:Food:Dining; the
preview "Matches 14 past transactions · 12 are on Expenses:Food:Dining · 2 on other accounts"; Save ⌘S (Activity, Undo).
A power user's: Settings → Categories → Add rule… ⌥N → Match "Payee or narration", Regular expression on,
`^(UBER|LYFT)\b` → Use Expenses:Transport:Taxi → the preview → Save. The next Suggest categories (⌥C) fills those
lines, each saying "· your rule 3".

**F7, a dashboard (phase 2).** "Make me a dashboard of monthly dining this year". The preview always appears beside the
chat first (D30); saving it is a plan like any other, so Finzytrack asks "Looks right?" and only your Save saves it
(B-core's operation; Activity).

**F8, attach a statement (phase 2).** Attach `kaveri-nov.csv`, no words. One question, each answer with one line (D7):
- **Reconcile it**: compares it with the account through Reconcile's own compare and saves what is missing, as F4.
- **Import it once**: reads its lines, leaves out what is already in your ledger, and asks "Looks right?" with "Adds
  31 transactions · 2 left out, already in your ledger"; Save saves them, with Undo. No rule is saved.
- **Analyse it**: reads only; nothing is saved.
- **Make a rule for it**: a rule tried on the file, then "Looks right?" with the rows it reads and does not; Save saves it.

**Failure states, every surface:** not set up; AI off in this workspace; the service refused the key; rate limit (the
service's words); no answer within the wait; the model cannot use tools; the chat too long for the model ("This chat is
too long for the model. Start a new chat; your changes are kept in Activity."); the model spent its answer on reasoning
(inv 1.20); **the steps ran out** (D11): "I ran out of steps. Changed 40 of the 52 transactions you asked about; ask
again for the other 12." (the counts from the operations' answers; the instructions prefer one task-level operation
over many single changes); **a file type it cannot read** (D31): "The AI Assistant can't read .docx files. It reads PDF,
PNG, JPG, WEBP, CSV, XLS, XLSX, OFX, QFX, EML and TXT."; a tool refused (its message and next step); the workspace
switched (the answer stops); the app quit during a save (the card reads the outcome when the app is back); removing the
key, changing the provider or turning AI off during an answer: the call running finishes or stops with "The AI
Assistant is not set up." and the next answer uses the new settings (T26).

### A.4 Finance meaning

The assistant computes no figure (ADR-0077): every number it states comes from an operation's answer, repeated with its
sign and currency as given. It never reads a direction from an account's kind or a sign ("you spent", "refunds",
"you owe"), never names an account it did not read from the ledger, never sums across currencies, and never matches
statement rows against the ledger itself (Reconcile's compare does, D22). **Reconcile's Read with AI** gives only the
statement's lines, dates and closing as the statement prints them, with their sign declared (A-accounts' `source: {rows,
sign, statement}`); the balance line, the gap and every match are Reconcile's. **A categories rule** moves no money and
changes no past transaction; its preview counts transactions, never sums amounts, and a split transaction is counted
as split, never under one of its postings (T10).

*Worked example.* "How much went to groceries in November?" The assistant calls `transactions.totals` with
`Expenses:Food:Groceries` (from `accounts.list`) and 2026-11-01 to 2026-11-30. The answer is `412.30 EUR` from 54
transactions; it says "Expenses:Food:Groceries: 412.30 EUR in November 2026, from 54 transactions". No split into
purchases and refunds is given: the operation does not return one, and splitting by sign would read direction (D15).
**Oracle:** the Transactions page filtered to that account and month shows the same total in its footer (`transactions.totals`,
TotalsFooter) and count, and bean-query `SELECT sum(position) WHERE account = 'Expenses:Food:Groceries' AND month = 11`
on the demo ledger agrees.

### A.5 Out of scope

Finzytrack AI mode (ADR-0034, ADR-0043); a provider per workspace (ADR-0021); chats kept across a restart (ADR-0033);
several chats side by side or a chat list; a key and hourly limit for the AI Assistant (S-K §6, stated in its §13 item
10); the OS keychain (CAP-SEC-KEYCHAIN); an AI app reading emails with your key (A-email-import T10); key remapping
(ADR-0075); Analyze's query generation (cut); the Workspace, AI apps, Import rules, Dashboards and Documents sections'
contents (their designs); v0.3's app-wide email settings (A-email-import's F-E16; our D21).

### A.6 Improvement candidates beyond v0.3 (each with its cost; all in the slices)

| # | Change | Why | Cost |
|---|---|---|---|
| IM1 | The panel beside any page, with its top-bar button (owner's Q1: B; D1) | the owner's "via some of the other apps screens" | in AS3a/AS3b |
| IM2 | "Looks right?" before every save, written by Finzytrack; an apply without your press is refused (owner, 2026-12-19; T2, D29) | a hard rule for the built-in assistant; outside AI apps get it as guidance | in AS1c |
| IM3 | Data and keys only over https, plain http only to this computer; no redirects (owner's Q1: A) | a leak v0.3 allowed (inv 3.3) | in AI0a2 |
| IM4 | The assistant gets its own plan quota class, inside today's 64 MB budget (T34) | an AI app's plans could push out the assistant's | in AS1c |
| IM5 | Context chip with the selection | "recategorise these" | +1 d in phase 2 |
| IM6 | Provider presets and a model list (D16) | a non-expert can finish setup | +0.5 d in AI0a2 |
| IM7 | Request headers kept like the key (owner's board-2 comment) | a server behind Cloudflare Access | +0.5 d in AI0a2 |
| IM8 | Settings → Categories: your rules, contains or a regular expression on a safe engine, the field to match, a preview over past transactions (owner's Q4: C) | ADR-0027's tier 1 had no home; power users | +4.5-6.5 d (CR1-CR3b; draft 5: +3.5-5) |
| IM9 | Reconcile's Read with AI fills the normal screen (owner's Q3: B) | the AI reads, Finzytrack compares, you accept where you are | +1.5-2 d (AS6c, AS6d; draft 5: +1-1.5) |
| IM10 | "Make a rule…" with Finzytrack's best guess (owner's Q6: B) | most banks' files need no AI | +1.5-2 d in A-import (I13c) |
| IM11 | The rule editor's File view with two-way gutters (owner's Q6 idea) | skip counts read off, not counted; v0.3 parity | +0.5-1 d in A-import (I13e) |
| IM12 | The typing pause: the last good preview dimmed, a quiet line after 1.5 s (owner's Q5) | no flashing preview while typing | inside A-import's I13b |

### A.7 The boards of mock-up 2

Mock-up 2 ([`assets/L-assistant/mockup.html`](assets/L-assistant/mockup.html), rendered in review:L-assistant/shots-v4 for draft 5, the accepted mock-up of record; review:L-assistant/shots-v3 drew draft 4) draws draft 5 in **one look, re-imagined** (owner's Q8:
"A"), the app's tokens; mock-up 1 is kept as review:L-assistant/mockup.v1. Every board of mock-up 1 is redrawn per draft 3's
list (the reviews' D and T marks, the owner's nine comments) and draft 4; boards 6, 7 and 15 are new.

| Board | Shows |
|---|---|
| 1 Settings, General | no Suggest categories switch, no AI checkbox; Uncategorised account None with its line; Allow AI here; Clear activity's choice; Categories in the list; dots on sections with unsaved edits; search; the narrow form |
| 2 AI Assistant, not set up | Provider · Server address · Key · Model; presets; the http refusal (Q1 A) |
| 3 AI Assistant, set up | one line "AI is on in Household · Change…"; Save key at once; the model list; plain "Connected"; Advanced with ranges and Request headers; "What is shared ↗" |
| 4 Currencies, Backups and logs, About | Default currency and the help line; log words; the retention line; Clear activity's count (Q7 B) |
| 5 Unsaved guard, bad value | the guard naming each section, on leaving Settings only; the full file name and Open the settings folder |
| 6 Categories: the rules list (new) | the rules in order, Match · Contains or Regular expression · Use · past matches; Add rule…; ⌥↑ ⌥↓; the empty list; "Always use this category for…" from a line and **the editor it opens, prefilled and unsaved, with "taken first by rule 1" and Move above rule 1** (draft 5) |
| 7 Categories: a rule edited (new) | the regex switch on; the match field; the match preview over past transactions; an invalid or unsupported pattern; a contains rule |
| 8 Empty panel | top-bar "AI Assistant ⌘J"; New chat ⌘⇧O; Attach ⌘U; the generic placeholder and four examples; toasts left of the panel; the page; the narrow sheet |
| 9 A question answered | neutral words, no split; reasoning open while streaming |
| 10 Looks right? and a change saved | Finzytrack's question card (Save ⌘↵ · Don't save), then the saved card (Show Activity, Undo); Save anyway with a warning in conventions' words; a new account asked first |
| 11 Failure states | steps ran out with counts; an unsupported file type; Don't save; a question closed as not answered |
| 12 Reconcile: Read with AI fills the screen | the main screen filled from a PDF, the bottom bar's Reconcile ⌘S; the From AI tab; reading; the dates and closing to check |
| 13 Import, With AI | redrawn from A-import's approved boards 2b and 2c: three tabs, drop area and text box side by side **of one size**, Account and Currency **"For this statement" below both, prefilled from the text with their reasons** (draft 5), the two-candidates state, the source row, the shared table (two rows per transaction, chips, footer), "Save 5 transactions ⌘S" with Still open; the password on the row |
| 14 Make a rule with AI | Account and Currency first; "Reads 36 of 37 rows" plain; the editor unsaved; the try-only view; Suggest a fix; "Make a rule…" beside it |
| 15 The rule editor: best guess and File view (new) | guesses marked; the File tab with two-way row and column gutters, highlights, the focused cell's line; raw lines; sheet tabs; the typing pause (dimmed preview, the quiet line) |
| 16 Phase 2 page | rows without the title row; amounts in the app's format with the currency |
| 17 Attach intent | each choice with its line; "Looks right?" ending Import it once; the facts question |
| 18 Keys list | ⌘J, ⌘., ⌘⇧O, ⌘U, ⌘↵ on a question, ⌥J; Categories' and the File view's keys |

**Board changes** (draft 6; the boards are not redrawn: where the text differs, the text wins):
- Boards 3, 6 and 8: a toast prints its Undo as "⌥Z"; the toast is reached with ⌥T, then Undo (⌥Z is
  Activity's "undo a saved change"; T19; §A.3.1 "Save, per section").
- Board 1: General gains the row "Default currency … Override…"; board 4: Currencies loses Override…, showing the
  default read only with "(override: General)" (T12; §A.3.1 General and Currencies).
- Boards 1 and 3: "Allow AI in this workspace" and "AI is on in Household · Change…" are drawn, but until ST2b lands
  the switch is not shown and the line reads "AI is on in every workspace while a provider is set." (owner: "Ship
  without it"; §A.3.1 General).

Drawn nowhere yet, text only (additions, not changes): the address-change question (T14), the expired question (T4),
"This model can't read pictures" (T15), "3 split" in the match preview (T10), the uncategorised-account refusal (T11).

---

## Part B: how it is built

### B.1 What exists, and what this design adds

**Exists on `next`:** the operations registry and `Dispatcher.call` with `Caller(kind: window | agent | assistant,
client, conversation, key)` (`app/platform/callers.py` since S1035; the kind `assistant` is declared and never used); `Caller.same`
(kind, key, conversation) and the proposer rule; the plan store's two quota classes (window; AI callers, "an agent and
the assistant together", `platform/plans.py:338`); `changes.apply` with the AI callers' wait (`agent_wait`, 25 s);
the trail, Activity with "Who: AI Assistant" reserved (S-U2), Undo (`useUndo`, `UndoHost`); the MCP server's
instructions, untrusted wrapping (`app.mcp.encoding`), tool guidance (`app.mcp.jobs`, `guide.get`, the catalogue check);
the AI-caller limits inside the MCP server (`app/mcp/server.py:48-60`: `AGENT_CALLS` 4, `Op.agents_at_once`, the encoding
lock, the freshness check; T4); 23 operations (21 for AI); the Settings page as a placeholder holding S-K's two sections;
the shell's empty AI Assistant page on ⌘8; the key registry.

**Designed elsewhere, built before or with this:** the secret store and resolver (A-email-import EM0); the `Llm` port and
provider (EM11, one slice with AI0); the read-by-path port (`app.platform.file_read`); Import's readers, session, With AI
tab (I10), `import.rules.try` (I11), config writes in the trail (**I12**, shared with lane B; T5), rule writes (I13a) and
the editor (I13b); `reconcile.*` and its compare (lane/accounts; D22); B-core's `dashboards.*`; SafeMarkdown (AS2); the CSP
(Platform: SH1b-1 for the desktop, HL2 for headless; `specs/platform-shell.md` §2.3, S1036).

**This design adds:** the settings schema, `settings.get` and a settings mutator on I12's path; the AI provider (with
EM11); the AI-caller limits moved into `ops` (AS0); the assistant engine, its chat route and conversation store;
`assistant.files.read` and `assistant.attachments.unlock`; the chat UI, the panel and the hand-off; the in-screen reading
operations for Import's With AI tab, tabular rules and Reconcile's From AI tab (`reconcile.statement.fill_from_ai`), with
their stops (`import.ai_reads.stop`, `reconcile.ai_reads.stop`; T6); `settings.app.get` (T17);
`changes.clear_before`; the categories rules (`categories.rules.*`, their file, the RE2 engine); the Settings frame and
its own sections. **A-import adds, by the owner's answers** (review:L-assistant/joint-read): the typing pause in I13b, the best
guess (`import.rules.draft_from_file`, I13c) and the File view (I13e).

### B.2 Where it lives

```
backend/src/app/
  ai/
    provider/               provider settings, presets, ModelCaps (tools, images), test, models list   (with EM11)
    assistant/
      tools.py              tools from the registry; the acknowledgement check (T15)
      instructions.py       the built-in's variant over the shared core (T16)
      conversations.py      the store: ids, owner, bounds, the adapter's opaque history (T14)
      run.py                one turn: context, tools one at a time, limits, usage, Stop, the turn's end (T1)
      turn.py               the turn's transition table (T23)
      files.py              assistant.files.read, attachments.unlock
      operations.py         assistant.* operations
  ops/limits.py             the AI-caller limits, moved from app/mcp/server.py (AS0, T4)
  ops/untrusted.py          Wrapping and error_fields, moved from app.mcp.encoding (T30)
  settings/                 schema, settings.get, the settings mutator on I12 (T5)
  categories/rules/         the rules file's model, the RE2 matcher, try (the match preview), the config mutator on I12
  platform/adapters/llm.py  the Llm port's adapter: the only module importing pydantic_ai; it owns the history's
                            bytes and the v7 stream writer (T14)
  api/chat.py               POST /api/w/{ws}/chat (window only)
frontend/src/
  features/assistant/       ChatView.vue (panel and page), Message, StepLine, ChangeCard, Question, Composer,
                            useChat (@ai-sdk/vue), turnMachine.ts (XState over turn.py's table, T23), useAskAssistant
  app/settings/             SettingsFrame (on the edit-buffer machine), sections; S-K's moved in; categories/
                            (RulesList, RuleEditor, MatchPreview)
```

**The `Llm` port** (ARCHITECTURE §2.3): `read(model, instructions, content, schema) -> T` (one structured answer, no tools:
every Read with AI; **`content`** is a list of parts, each `Text(str)` or `Image(bytes, media_type)` for PNG, JPEG or
WEBP; a PDF becomes its text (pypdf) or, with no text, its pages as images (pypdfium2, decided in AS6a, T15); an `Image`
part to a model whose ModelCaps lack `images` is refused before any call, `AI_CANNOT_READ_IMAGES`) and `converse(model, instructions, history: bytes, tools, limits, emit) -> TurnResult(history: bytes,
usage, finished_calls)`. The history is **opaque bytes the adapter writes and reads** (Pydantic AI's message format never
leaves `platform.adapters`); the adapter writes the AI SDK v7 stream parts through `emit`, from its own events, so the
client never sends history (T14). Whether 2.55.0's `VercelAIAdapter` takes server-held history or only rebuilds it from
client messages (T-Q1), and whether parallel tool calls are on by default for Anthropic and OpenAI models (T-Q2), are
**checked in the pinned source in AS1b's brief**; the design asks for tools one at a time either way (T4). The key is
read from `app.env` on a worker thread before the run, never on the event loop (T35).

### B.3 The engine: one registry, the caller `assistant`

1. **Tools from the registry.** For every operation whose audience includes the assistant, one tool: its MCP name, its
   rendered description (`use_for`, `not_for`), its input schema without `workspace`. Calling it runs
   `Dispatcher.call(name, ws, input, caller=Caller(kind="assistant", client=None, conversation=<chat id>, key=None))`;
   the answer's untrusted texts are wrapped by `app.ops.untrusted` (moved from `app.mcp.encoding`; only `Wrapping` and
   `error_fields` move, T30). **The registry refuses an assistant caller without a conversation** (T-Q6: else every chat
   would be one caller under `Caller.same`), as it refuses an agent without a key.
2. **Window-only fields and kind branches** (T31): the dispatcher takes a marked field out of every answer and refusal
   for every caller but the window, so for the assistant too (S1531, shared-layer §2.1); AS1a adds nothing for it. What
   is more than a field each operation still decides by the caller's kind (`changes/operations.py`,
   `platform/sessions.py`, `plans.py`, `applies.py`). A caller's kind is read only in
   `app.platform.callers` (S1048, BL-1138; `tests/architecture/test_caller_kind_reads.py`): **`is_ai_caller`** (every
   kind but the window's, so the assistant already) and **`is_ai_app`** (an outside AI app over MCP: its key, the "Allow
   AI apps" switch, the key's changes per hour and level, which the assistant is outside of). AS1a reviews each
   `is_ai_app` use and keeps it an outside-app rule unless the branch is about AI callers, then moves it to
   `is_ai_caller`, with a test per branch for the assistant.
3. **The audience:** `Op.assistant: bool | None = None` (None: as `agents`). Set apart: `assistant.files.read`
   (assistant only); `changes.mark_reviewed`, `secrets.*`, `settings.app.get`, `settings.app.set`, `ai.provider.*`, the
   window's AI reads (`fill_from_ai`, `suggest_*`, `reconcile.statement.fill_from_ai`) and their stops,
   `assistant.attachments.unlock`, `changes.clear_before` (window only; the provider's fields are only in
   `ai.provider.get` and `settings.app.get`, owner's Q2: A, T17); **`changes.set_aside_damaged`: `assistant=False`**
   (T3: a stage, but not on the assistant's own staged state, and destructive for MCP; the window's Activity and AI apps
   keep it; the assistant says where to do it). A registry test pins the table.
4. **The AI-caller limits in one place** (AS0, T4): the in-flight count across AI apps and the assistant, the per-op
   limit (`agents_at_once`, the "sql" group), the encoding lock and the freshness check move from the MCP server into
   `app/ops/limits.py`, used by MCP and the assistant alike. The assistant runs **one tool call at a time**
   (`parallel_tool_calls` off where the model supports it; calls run in order otherwise); a `BUSY` answer is retried
   after a short wait without spending a step, **for at most the turn's wait for an answer** (then the call fails with
   `BUSY`'s message; T13). **The threads** (T13): today every AI call runs on anyio's shared worker pool, whose default
   token pool has 40 tokens, bounded only by `AGENT_CALLS` (4), so AI calls can take 4 of the window's 40. AS0 names a pool of its own:
   `app/ops/limits.py` holds `AI_THREADS`, an anyio capacity object of `AGENT_CALLS` tokens, and every AI caller's tool call runs
   on a worker thread that holds an `AI_THREADS` token, so AI calls (a `changes.apply` holding its thread up to 25 s,
   `agent_wait`, included) never take the default pool's tokens; a test holds 4 AI calls and runs 40 window calls.
5. **Instructions** (T16): one shared core (propose then apply; apply when asked; figures from tools; untrusted text;
   `guide_get`) and one variant per client: MCP's (the `workspace` field, keys, "Allow AI apps", the change limit, the
   link) and the assistant's (no workspace field; Finzytrack's AI Assistant; the context block is the user's screen, its
   texts wrapped as untrusted, T27; amounts as the tools give them, never by kind; no account not read from the ledger;
   prefer one task-level operation over many single ones, D11; one clarifying question for a file; `assistant_ask` for
   choices; preview a dashboard before saving, D30). The tool-guidance check runs over both variants.
6. **`assistant_ask`** (a tool, not an operation): `{question, choices[1-4]}` for a clarifying question; the turn ends
   and the window shows it (`data-question`). **`assistant_confirm {plan_id}`** (a tool): the model only names its plan;
   **Finzytrack writes the "Looks right?" question** from the plan's summary, net effect, `new_errors` and
   `breaks_reconciled` in the registry's words, with the fixed choices Save (Save anyway with a warning) · Don't save
   (T2; owner, 2026-12-19). The turn ends while it waits.
7. **Writes** (ADR-0076 as amended for the built-in assistant, committed on next by S1025; INV-13): the assistant
   proposes and asks; **Finzytrack applies the plan on your Save press** (T31; the orchestrator's answer): the chat
   route receives the structured Save answer (the button's data part, never typed text), checks it is bound to that
   `plan_id` and `preview_hash`, and calls `changes.apply` with the chat's own caller (`kind="assistant"`, its
   conversation), so the proposer rule holds; the turn then resumes with the outcome as the `assistant_confirm` tool's
   result, and the card follows. Save always means saved (or "Not saved." with the reason). **IM2:** the model's own
   `changes.apply` tool call is refused (`NOT_CONFIRMED`, next step "call assistant_confirm"; with acknowledgements not
   pressed, `ACK_NOT_GIVEN`); a plan whose preview changed needs a new question. The check runs in the assistant's tool
   wrapper (`tools.py`), reading the conversation store, so the dispatcher does not depend on `ai/` (T15). **Stage calls
   on its own staged state (its import, reconcile and draft sessions) need none; `changes.set_aside_damaged`, though a
   stage, is not one of them** (T3; ADR-0076 amendment as committed): it is `assistant=False` (item 3), and AS1a's
   registry test pins that every `kind="stage"` operation the assistant may call belongs to the import, reconcile or
   drafts families of its own staged state. **Outside AI apps** get the same as guidance only (MCP
   instructions item 5 and the guide recipes: propose, show the summary and net effect, ask "Looks right?", apply only
   on agreement, once per plan): Finzytrack cannot see their chat, so it cannot enforce it; built by S1025 on `next`
   (BL-1068).
8. **How a turn ends** (T1): however it ends (answer, Stop, error, a workspace switch), the history gets what finished
   and, for each call still running, a result written from the trail (a `changes.apply`: its `change_id` and status;
   anything else: "stopped before it finished"); a closed connection does not end the turn (only Stop does), and the
   window resumes it with `assistant.chats.get`. Test: Stop during `changes.apply`, then "continue": exactly one change.
9. **Change cards** come from the trail: after a `changes.apply` the run emits `data-change` (change id, status, the
   plan's counts and summary lines, warnings, link); the words for each status are AS1c's (T18); `chats.get` rebuilds
   the cards from their change ids through `changes.get` (T14).
10. **Limits:** steps per request (1-50, 12), the wait per provider call (10-600 s), the longest answer; each tool
    answer is cut for the model at 64 KiB with the paged way to read more named in it (T28), so the history grows by
    bounded steps.
11. **The turn's states** (T23): idle → streaming → (asking a question | **confirming a plan** ("Looks right?",
    waiting for Save or Don't save) | settling a queued or pending change) → idle; stopping; failed. Save resumes the
    turn with the apply; Don't save resumes it with "not saved"; a newer message closes a waiting question as not
    answered. **Expired** (T4): a waiting plan can go before the press: its 15 minutes pass (`PlanPolicy.ttl_seconds`),
    the assistant's quota lets it go (IM4: its own class), or AI is turned off here (the switch drops AI plans); then
    the question goes to *expired*, its card reads "Not saved. The proposal expired; ask again.", a press answers
    `PLAN_EXPIRED` with the same words, and the turn resumes with "expired". AS1c has one test per cause. A backend transition table (`turn.py`) and an XState machine over it in the window; ARCHITECTURE §7's old "AI
    proposal" machine is replaced by it (§B.12).
12. **Capability profiles** (phase 2): a default set plus `assistant_load_tools {job}`; local models always start small;
    the tool-count threshold (default 60) is a setting in §B.5's table (T24).
13. **Provenance** (phase 2, ADR-0047): each tool answer gets a short id; the model cites a figure as `[[t3]]`; **the
    window draws the chip only when the cited figure appears as text in that tool's answer** (amounts are exact decimal
    texts; T20); otherwise no chip.

### B.4 Operations and routes

All names follow conventions §4 (T32: stage verbs `set`, `clear`, `stop`, `unlock` are added to §4's list at the commit;
scopes are `ledger | config | app`, the workspace given by the route); every refusal has a `next_step`; every AI-visible
new operation names its `use_for` jobs (`settings.get`: "read a setting"; `settings.propose_change`: "change a workspace
setting"; `ledger.propose_options`: "change which currencies count as money"; `assistant.files.read`: "read a file
attached to the chat"; `categories.rules.list`: "read the rules for categories"; `categories.rules.try`: "check a rule
for categories against past transactions"; `categories.rules.propose_save`: "add or change a rule for categories").

| Name | Kind, scope, audience | Input → output | Errors |
|---|---|---|---|
| `POST /api/w/{ws}/chat` (a route) | stream; window | `{conversation_id?, message, attachments, context, answer?: {question_id, choice}}` → v7 stream with `data-change`, `data-question`, `data-citation` (2), `data-usage` | `AI_NOT_SET_UP`, `AI_OFF_IN_WORKSPACE`, `AI_FAILED {why}`, `CHAT_TOO_LONG`, `CHAT_BUSY` |
| `assistant.chats.get` | query, ledger, window | `{conversation_id?}` → the chat as UI messages, cards rebuilt by `changes.get` | `CHAT_UNKNOWN` |
| `assistant.chats.stop` · `.discard` | stage, ledger, window | `{request_id, conversation_id}` | — |
| `assistant.attachments.add` | stage, ledger, window | `{request_id, conversation_id, path}` → `{attachment_id, name, kind, sha256, pages?, sheets?}`; the **original path and its sha256** are kept, no copy (T21); at use, the file must still have that hash, else "The file changed since you attached it. Attach it again." | `FILE_UNREADABLE {why}` (unsupported types listed, D31) |
| `assistant.attachments.unlock` | stage, ledger, window; out of the stage answer book | `{request_id, attachment_id, password: Secret}`; the password kept in memory for that attachment only (T3) | `PDF_PASSWORD_WRONG` |
| `assistant.files.read` | query (POST), assistant only; scope not `ledger` (it reads no ledger file, so no freshness check; T17): `config` or `app` by the kernel's meaning, fixed in AS4a's brief | `{attachment_id, page?, sheet?, rows?: {from, count}}` → text, rows (Import's decoder) or page images; untrusted; at most 64 KiB per answer, with the next page named | `FILE_UNREADABLE`, `PDF_PASSWORD_NEEDED`, `FILE_CHANGED` |
| `ai.provider.get` | query, app, window | → `{preset, base_url, model, has_key, header_names, caps, advanced}`; no secret | — |
| `ai.provider.set` | stage, app, window | `{request_id, preset, base_url?, model, advanced?}` | `PROVIDER_URL_INSECURE`, `VALIDATION_FAILED` |
| `ai.provider.key.set` · `.clear` · `ai.provider.header.set` · `.clear` | stage, app, window; out of the answer book | `{request_id, key \| {name, value}: Secret}` | `HEADER_NAME_INVALID` |
| `ai.provider.test` · `ai.provider.models` | **POST**, app, window (T10) | → `{ok, seconds, tools, why?}` · `{models: [name]}` | `AI_NOT_SET_UP`, `AI_FAILED` |
| `import.sources.detect` (A-import's IC1 detection, text added) | query (POST), ledger, window | `{file: {path}} \| {text}` (the joint read's shape, T24) → `{account?, currency?, why: {account, currency}, candidates?}`; plain matching only (§A.3.3), never the AI; the text bounded at 64 KiB | `FILE_UNREADABLE` |
| `import.drafts.fill_from_ai` (A-email-import's, sources added; the joint read's shape, T24) | stage, ledger, window; **a job**, answered at once (T9) | `{request_id, session_id?, expected_revision?, source: {email: {source_id, rows}} \| {file: {path, password?}} \| {text}, account?, currency?}` → `{job, session_id}`; `account` and `currency` required for `file` and `text`; **without `session_id` it starts the import session** for that account and currency, as `import.stage` does, and `expected_revision` goes with `session_id` only (T5; the orchestrator's answer: one way in); `password` is a `Secret` field, left out of the answer book's digest (T26); **one AI read per session**: a second while one runs is `AI_READ_RUNNING`; it runs on the import session's job runner; progress via `import.sessions.get`; stopped by `import.ai_reads.stop`, a workspace switch or a quit, never by leaving the page (T6) | `AI_NOT_SET_UP`, `AI_OFF_IN_WORKSPACE`, `AI_FAILED`, `AI_CANNOT_READ_IMAGES`, `AI_READ_RUNNING`, `FILE_UNREADABLE`, `PDF_PASSWORD_*`, `SESSION_UNKNOWN`, `SESSION_STALE` |
| `import.ai_reads.stop` (T6) | stage with no session revision, outside the session's queue, window: it sets the stop flag in the job registry, as `import.email.sources.stop` does for a fetch; the job stops before it stages anything | `{session_id, source_id}` → `{stopping}` | `SESSION_UNKNOWN` |
| `import.rules.suggest_from_file` | **a job** on the import session's job runner, window (T10) | `{request_id, path, kind: csv \| xls, account, currency, rule?}` → `{job}`; its result `{rule_after, diff?, reads: {rows, of, not_read: [{row, why}]}}`, tried with `rules.try`; never saved | as above, `RULE_INVALID` |
| `settings.get` | query, config (the workspace's settings; T17: one scope per op); window, agents, assistant | → values with their source and any file problem `{file, line, why}` | — |
| `settings.app.get` | query, app, **window only** (T17; the AI provider's fields are app settings, owner's Q2: A) | → this computer's values with their source, file problems, and `fingerprint` (T28) | — |
| `settings.propose_change` | propose, config; agents and assistant except window-only fields | a plan over `.finzytrack/settings.yaml` on I12's config path (T5) | `SETTING_WINDOW_ONLY`, `SETTINGS_NEWER` |
| `settings.app.set` | stage, app, window | `{request_id, expected_fingerprint, values}` → `{previous, fingerprint}` for the toast's Undo; the fingerprint is the one `settings.app.get` gave when the section opened (T28), so a second window's or a hand edit since then is not overwritten | `SETTINGS_NEWER`, `SETTINGS_CHANGED` ("Changed elsewhere since you opened this section. Revert to see it.") |
| `ledger.propose_options` | propose, ledger | `{operating_currencies}` → a plan with intent row `options.set_operating_currencies` | `COMMODITY_UNKNOWN` |
| `changes.clear_before` | stage, ledger, window (T11) | `{request_id, older_than: 30 \| 90 \| 365 \| everything_reviewed, dry_run?}` → `{removed, kept: {this_session, ai_not_reviewed, unknown}}` (owner's Q7: B); over the trail's own trim; the dialog's count from the dry run | `TRAIL_UNAVAILABLE` |
| `categories.rules.list` | query, **ledger** (it reads past transactions; T17); window, agents, assistant | → `{rules: [{id, match: payee \| narration \| either, mode: contains \| regex, pattern, account, problem?, past_matches}], file_problems}`; **`past_matches`** (T9): per rule, the past transactions it gives its category to in the list's order, from **one RE2 Set pass** over each transaction's texts (Contains compiled as an escaped, case-blind pattern), the first matching rule taking the transaction; cached by ledger version in a bounded holder (INV-10); oracle test: bean-query's regular-expression count per rule on the demo ledger, minus earlier rules' | — |
| `categories.rules.try` | query (POST), **ledger** (T17); window, agents, assistant | `{rule, before?: rule_id}` → `{matches: count, on_account: count, elsewhere: count, split: count, taken_first: [{rule_id, count}], rows: page of {date, payee, narration, account \| split, span}}`; "on the account" is the posting Suggest categories would fill, a transaction with two or more such postings counted as `split` (T10; the orchestrator's answer: separately), with its oracle test; newest first, 50 a page; one RE2 run per text; a time limit per call | `PATTERN_INVALID {at, why}`, `PATTERN_UNSUPPORTED {feature}`, `ACCOUNT_UNKNOWN` |
| `categories.rules.propose_save` · `.propose_delete` · `.propose_move` | propose, config (I12's path) | `{rule (new or by id), before?: rule_id}` (a new rule at the end unless `before`) · an id · `{id, to}` → a plan | `PATTERN_*`, `ACCOUNT_UNKNOWN`, **`ACCOUNT_IS_UNCATEGORISED`** (T11), `RULE_CHANGED` |
| `reconcile.statement.fill_from_ai` (A-accounts' row as amended by S2005, lane/accounts `151ed5fa`; T5) | stage, ledger, window; **a job** (AS6c) | `{request_id, session_id?, account?, commodity?, source: {file: path, password?}}` → `{job, session_id}`; window only; the AI Assistant reads the rows, their sign, the dates and the closing (one structured answer, no tools, `Llm.read`), staged through `reconcile.statement.stage {source: {rows, sign, date_order, statement}}` with the session's account and currency (the AI's answer writes every date as YYYY-MM-DD, so `date_order` is year-month-day, as `import.stage_rows` takes it); the statement's `source: ai, read_by: ai_assistant`. **Added by this design** (T5, T6; joint read Part 2.3 item 10; committed on lane/accounts by S2005): `session_id?` with `account` and `commodity` when absent, starting the reconciliation as `reconcile.statement.stage` does, answering `{job, session_id}`; a first read that fails (`AI_FAILED`, `NO_LINES_READ`) or is stopped discards the reconciliation that call started, while one that existed before the call stays as it was (S2005 Q-1, the orchestrator's decision of 2026-12-19); `password` a `Secret` left out of the answer book's digest (T26); one AI read per session (`AI_READ_RUNNING`), on the reconcile session's job runner, progress via `reconcile.sessions.get`, stopped by `reconcile.ai_reads.stop` | `AI_NOT_SET_UP`, `AI_OFF_IN_WORKSPACE`, `AI_FAILED`, `FILE_UNREADABLE`, `PDF_PASSWORD_*`, `NO_LINES_READ`, `SESSION_UNKNOWN`; added: `AI_CANNOT_READ_IMAGES`, `AI_READ_RUNNING`, `RECONCILE_IN_PROGRESS`, `RECONCILE_SESSIONS_FULL` (with `ACCOUNT_UNKNOWN` and `ACCOUNT_NOT_RECONCILABLE` when the call starts the reconciliation, as `reconcile.statement.stage` gives them) |
| `reconcile.ai_reads.stop` (T6) | stage with no session revision, window; as `import.ai_reads.stop` | `{session_id}` → `{stopping}` | `SESSION_UNKNOWN` |

**Conversations** (`conversations.py`; INV-10, INV-11): a `UserContainer` entry keyed by (workspace key, conversation
id), the adapter's history bytes plus the cards' change ids and the open question; at most 8 chats, 8 MiB each; idle 24
h. **A workspace's chats are dropped when it closes** (T13; INV-31: no ledger text kept after close); a chat dropped by
any cause (New chat, idle time, close, restart) discards its staged state (imports, drafts, reconciliations), and at a
workspace's open the assistant-owned staged state that no live chat owns is discarded (T6). Staged state is counted per
chat, not per assistant (`staged.py`'s `count_key` gains the conversation). **A switch** (Workspaces A18, its re-read
T13): a workspace switch stops a running turn; a switch refused because a Workspaces copy or create is queued or runs
(`SWITCH_WAITS_FOR_JOB`) leaves a running turn running. **An AI read holds no engine job** (confirmed for L-Workspaces
B.4): the chat's provider calls and the reading jobs of `import.drafts.fill_from_ai`, `import.rules.suggest_from_file`
and `reconcile.statement.fill_from_ai` run on the session's job runner and a worker thread (`AI_THREADS` for the
chat's tools), call only the AI provider, and end in a stage call on the session store, none of which enters the engine
job queue (ADR-0064); what is later saved (Save's plan, the chat's `changes.apply`) is a save like any other and waits
behind a copy. AS6a's and AS1b's tests pin it (no engine job enqueued during a read).

### B.5 The settings store

- **One schema** (`app/settings/schema.py`) with every setting's scope, type, range, default, label and help, which
  drives validation, the fields and a generated reference (`design/generated/settings.md`). **A `format` key** in each
  settings file; a reader that meets a newer format answers `SETTINGS_NEWER` and the section is read only (T25).
- **The table of controls** (T24, D32):

| Setting | Scope | Range, default | Behaviour |
|---|---|---|---|
| Uncategorised account | workspace | an existing account or None; None | §A.3.1 |
| Allow AI in this workspace | workspace | on, off; on | held in memory on the `WorkspaceContainer` (read at open, set by the apply's outcome, re-read when the file's fingerprint changes); **off takes effect in memory at once**, even if the save fails (fails closed); off stops a running turn, drops AI plans and refuses AI calls once they are let in; **a bad, unreadable or newer value reads as off** (T1: never the default "on"), shown on its field, with ST2b's test per case; one owner (ST2b); every AI path reads it once ST2b lands (EM12 too, T7); **until then no switch exists** (owner: "Ship without it"; §B.11 item 12) |
| Default currency override | workspace (General, T12) | an operating currency or none | ADR-0052 |
| Backups kept | app | 10-10,000; 100 | lowering deletes the oldest beyond it at the next backup |
| Log level | app | Errors, Warnings, Info, Debug; Info | Debug adds timings, codes and counts; never money, names or texts (ADR-0039, INV-23) |
| Largest log file, files kept | app | 1-100 MB, 5; 0-20, 3 | rotation |
| AI diagnostics | app | off, 1 hour | turns itself off (T27: "1 day" dropped, no control offered it) |
| Provider, address, model | app | presets; §A.3.1 | |
| Temperature | app | 0-2; 0.1 | hidden when the model refuses it |
| Longest answer | app | 256-200,000 tokens; 8192 (Anthropic), empty (OpenAI-compatible: the server's) | |
| Steps per request | app | 1-50; 12 | |
| Wait for an answer | app | 10-600 s; 120 | per provider call |
| Request headers | app (secrets file) | names per RFC 9110; values secret | sent on every request, https only |
| Extra request settings | app | a JSON object; refuses temperature, max tokens, tools, tool_choice, stream, parallel_tool_calls and header-like keys | merged into the body |
| Categories rules | workspace (`.finzytrack/categories.yaml`, its own `format` key; copied by a test copy, L-Workspaces B.2's named list, ADR-0017 as amended; Workspaces A18/T9) | at most 500 rules; a pattern at most 500 characters; RE2 syntax | ordered; first match wins; read by A-import's categorizer as tier 1 |
| Clear activity | workspace (an action) | 30 days, 90 days, 1 year, everything reviewed; 90 | keeps this session's, AI changes not reviewed, unknown outcomes |
| Tool-count threshold | app | 10-500; 60 | §B.3 item 12; **file only** (no control; a hand edit of the app's `settings.yaml`, T27) |
| Chats kept, chat size, idle time | app | 1-50, 8; 1-64 MiB, 8; 1-168 h, 24 | INV-10; **file only** (T27) |

- **`settings.propose_change`** builds on **A-import I12's config writes in propose and apply** (trail `target: config`,
  Undo of a config change; T5): this design adds only the settings mutator; I12 owns the path, the merge, the backup and
  the trail. **No special refusal of an AI's undo** (re-read T25; the orchestrator's decision, 2026-12-19: draft 2's T8
  refusal dropped): the owner's "Any change" (ADR-0076 note of 2026-12-13: an AI may undo any change) holds without
  exception. An AI cannot turn AI back on by undoing your "off": while AI is off in a workspace every AI call there is
  refused (`AI_OFF_IN_WORKSPACE`), so that undo can never be called; an AI caller still cannot set a window-only field
  by a proposal (`SETTING_WINDOW_ONLY`).
- **`settings.app.set`**: atomic replace under the app lock (`app_files`), answering the previous values; it takes the
  fingerprint the section was opened with and refuses `SETTINGS_CHANGED` when the file changed since (T28). The app
  files' rule (ARCHITECTURE §2.5: read, change and replace under the app lock) covers one call; a section's values were
  read earlier, when it opened, so this is the named departure: the read that the edit rests on is the section's open,
  and the fingerprint carries it to the write, so another window's save or a hand edit is never silently overwritten.
- **Operating currencies** through `ledger.propose_options` and a new intent row (Full), **promoted for real ledgers by
  the owner's line** (ADR-0014; T12) before it saves on one.
- **Hand edits:** fingerprints checked on each read; a bad value reported with its file and line, the default used;
  except "Allow AI in this workspace", which then reads as off (T1).

### B.6 Write paths and the bytes they protect

| Write | Where | Protects | Review row |
|---|---|---|---|
| The AI key and request header values | `app/secrets/app.env` (EM0's store) | never in a settings file, backup, log, trail, answer, the answer book or the repo; owner-only file; atomic replace | Full (security) |
| App settings | `settings.yaml` (app folder) | the other settings; never half written; no secret-shaped value | Light |
| Workspace settings | `.finzytrack/settings.yaml` via I12 | as I12's | Full (hardening of I12's path) |
| Operating currencies | the root ledger file | every other ledger byte | Full (ledger write) |
| Backups kept (lowering deletes backups) | the backups folder | backups beyond the number only; never a pinned one (ADR-0047) | Full (hardening; T18) |
| Clear activity | `local/<key>/activity/` | this session's changes, AI changes not reviewed, unknown outcomes (owner's Q7: B) | Full (removes user records) |
| Categories rules | `.finzytrack/categories.yaml` via I12 | the other rules; never half written; no rule naming an account that does not exist or the uncategorised account | **Full** (T18: as CR1's row; a new config write, patterns from the user and AI callers) |
| Reconcile's Read with AI | the reconciliation session | as `reconcile.statement.stage` | Full (amounts from outside) |
| The assistant's changes | through `changes.apply` | everything `changes.apply` protects; IM2 | Full (security) |
| Read with AI's drafts | the import session | as Import's stage calls | Full (amounts from outside) |

### B.7 Key storage, privacy and data egress

- The key and the request header values live only in `app/secrets/app.env`; Settings shows "Saved". Remove clears.
- Sent only over https, or plain http to a loopback address (owner's Q1: A); the provider's client follows no redirect.
- Logs: default-deny (ADR-0039): no message, answer, tool input or result; events carry names, codes, steps, timings,
  token counts. AI diagnostics add refusals and the model's name, never content.
- What is sent, on each surface and in the docs (`https://docs.finzytrack.com/reference/ai-data-sharing/`): the chat sends
  your messages, the context chip's words and what its tools read; Read with AI sends that file or text; Make a rule
  with AI sends the file's rows and the rule text; Test connection one fixed sentence; the models list nothing of yours.
- Tests: a fake model and the demo ledger only; no key in the repository; no real provider in CI; the hand smoke test
  against a real provider on a copy, by the owner.

### B.8 Neighbours, per mechanism

- **The provider and `Llm` port:** EM11 and AI0 are one slice (AI0a1, AI0a2); EM12 and EM8a call `read`. Silent: no AI
  call while "Allow AI in this workspace" is off, once ST2b has built it (until then no switch; owner: "Ship without
  it").
- **The operations:** every vertical's operations become assistant tools by their `use_for`. Shared with AI apps: the
  proposer rule, the plan store (IM4: its own class within today's 64 MB, T34), the limits in `app/ops/limits.py` (T4),
  `agent_wait`, freshness. **The thread pool** (T13): every AI caller's tool call (AI apps' and the assistant's) runs
  on anyio's worker threads under AS0's own token pool `AI_THREADS` (4 tokens), so it never takes the default pool's 40
  that the window's calls use; an assistant `changes.apply` holds one of the 4 up to 25 s.
- **Activity:** "AI Assistant" in Who; Undo is `useUndo`'s; marking reviewed stays Activity's (the saved card has no
  such button; T20).
- **Staged state:** per chat (§B.4); the window may discard it; New chat asks when it would discard some.
- **Hand-offs** (T22): a single rule: while a turn runs or a question waits, a hand-off waits in the composer, not sent;
  New chat while a save is pending waits for the outcome; a second tab on one chat reads it with `chats.get` and gets
  `CHAT_BUSY` if it sends during a turn. Each case has its test.
- **Keys:** ⌘J, ⌘. (shell); ⌘⇧O, ⌘U, ⌥J, ⌘↵ on a question (panel; Save only, T16); ⌥↑ ⌥↓ (Settings → Categories, scope `rules`: the column menu's built chords, T19); the registry's clash test runs over them.
- **Settings:** S-K's AI apps (K3a), L-Workspaces' Workspace, B-boards' Dashboards, A-import's Import rules (one editor,
  Back to where you came from, D20), CAP-DOC-ORPHANS's Documents.
- **A-accounts:** Reconcile's compare is the only comparison of statement rows with the ledger (D22); its From AI tab's
  Ask AI Assistant becomes Read with AI over `reconcile.statement.fill_from_ai` (owner's Q3: B); its UX-D23 line ("Read by
  … Check them against the statement.") comes back for this one source. I-investments' From AI tabs the same.
- **A-import's categorizer** (I9a) reads ADR-0027's tier 1 **through a port** (`CategoryRules`) that answers an empty
  list until CR1 lands; CR3a connects it to `.finzytrack/categories.yaml` (T7), so I9a and Import's critical path never
  wait on I12; tier 1 comes before "last time" and the classifier, its source words "· your rule N"; Import's and
  Transactions' row ⋯ gain "Always use this category for …" (CR3b).

### B.9 Dependencies added

`pydantic-ai-slim[openai,anthropic]` 2.55.0 (pinned); `ai` and `@ai-sdk/vue` (pinned by their first slice, 14-day rule);
`markdown-it` and `dompurify` (if Platform has not added them); `google-re2` (pinned; wheels for macOS, Windows and Linux,
checked in CR1's brief; the categories rules' engine, IM8); `pypdf` for a PDF's text and password; `pypdfium2` to
render a text-less (scanned) PDF's pages as pictures, **decided in AS6a's brief** (T15: Read with AI on Import and
Reconcile meets the scanned PDF first; AS4a reuses it); if AS6a's brief refuses it, the stated limit "This PDF has no
text. Use pictures of its pages." holds on every surface.

### B.10 Slice plan

Slices of hours to two days, one kind each, never Full with Light (PROCESS.md §3, IMP-0072, IMP-0120; T17); weights by
§3's table (T18).

| # | Slice | Contents | Kind / weight | Needs | Size |
|---|---|---|---|---|---|
| **Phase 1, the provider** (lane/import, with EM11) | | | | | |
| 1 | AI0a1 | the `Llm` port and adapter (`read` with its content parts `Text` and `Image`, `converse`, opaque history, the v7 stream writer), ModelCaps with `tools` and **`images`** (T15), the key read off the event loop | backend / Full | EM0 | 2-3 d |
| 2 | AI0a2 | provider settings, presets, `ai.provider.*` (POST for test and models), the key and request headers in `app.env`, IM3; **the key and headers tied to their address's origin**, the address-change question's operation and its test (T14) | backend / Full (secret, network) | AI0a1 | 2-2.5 d |
| 3 | AI0b | Settings → AI Assistant on the placeholder page; the address-change question (T14) | frontend / Light | AI0a2 | 1-1.5 d |
| 4 | AS0 | the AI-caller limits moved into `app/ops/limits.py` (on `next`; MCP uses them); **the `AI_THREADS` token pool** with its 4-and-40 test (T13) | backend / Full (security) | — | 1.5-2.5 d |
| **Phase 1, AI on Import and Reconcile** (lane/import, right after its screens; AS6c/AS6d after A-accounts' RC3a and UI4b) | | | | | |
| 5 | AS6a | `fill_from_ai` file and text sources as a job (the joint read's shape, T24), **the session started when none is given** (T5), `import.ai_reads.stop`, one AI read per session (T6), the password as a `Secret` out of the answer book's digest (T26), the account and currency given; **the content parts and the scanned-PDF decision** (pypdfium2, T15) | backend / Full | AI0a1; I6 | 2.5-3.5 d |
| 6 | AS6b0 | `import.sources.detect`'s text matching in A-import's detection module (`{file: {path}} \| {text}`), its tests with two candidates and a hand-chosen value; it uses `RECONCILED_KINDS`, so lane/accounts → next → lane/import merges first (T23) | backend / Light | I10; the merges (T23) | 0.5-1 d |
| 7 | AS6b | the With AI tab's controls (board 2c later): the CAS check on a dropped PDF (I-investments [JR2-J3], its must-not-pass row); the two inputs the same size, Account and Currency "for this statement" to confirm, prefilled by `import.sources.detect` with their reasons; Reading… with Cancel; "This model can't read pictures" | frontend / Light | AS6a, AS6b0; I10 | 1-1.5 d |
| 8 | AS7a | `import.rules.suggest_from_file` as a job, tried with `rules.try`, the rows not read | backend / Full | AI0a1; I11 | 1.5-2 d |
| 9 | AS7b | Make a rule with AI on the With AI tab; the try-only view (T19); Suggest a fix in the editor once I13b exists | frontend / Light | AS7a; I10 (Save rule: I13a; Suggest a fix: I13b) | 1.5-2 d |
| 10 | AS6c | `reconcile.statement.fill_from_ai` as a job over AS6a's reading core: rows, sign, `date_order`, dates and closing, staged by `reconcile.statement.stage` (owner's Q3: B); **the reconciliation started when none is given**, `reconcile.ai_reads.stop`, one AI read per session, progress through `reconcile.sessions.get` (T5, T6) | backend / Full (amounts from outside) | AS6a; **A-accounts RC3a** (its AI source through `stage_rows`; T8) | 1-1.5 d |
| 11 | AS6d | Reconcile's From AI tab: Read with AI, Reading… with Cancel, "Read by the AI Assistant from …", Compare; I-investments' tabs reuse it | frontend / Light | AS6c; **A-accounts UI4a and UI4b** (the tab and the main screen it opens; T8) | 0.5 d |
| (A-import) | I13c | **lane/import, counted in A-import:** `import.rules.draft_from_file` and "Make a rule…": the best-guess template, each guess marked (owner's Q6: B) | backend + its editor marks / Light | I11, I13b | 1.5-2 d |
| (A-import) | I13e | **lane/import, counted in A-import:** the editor's File view: two-way row and column gutters in the rule format's numbering, highlights, raw lines, sheet tabs, the focused cell's line; the numbering test against the reader | frontend / Light | I13b | 0.5-1 d |
| **Phase 1, the chat** (whichever lane is free; Q2 deferred) | | | | | |
| 12 | AS1a | audience field (`changes.set_aside_damaged` `assistant=False`, T3), tools from the registry, `app.ops.untrusted`, kind branches (T31), no caller without a conversation, instructions core and variants, `use_for` of the new ops; **an exception of `Dispatcher.call` that is no `DomainError` is caught and answered `INTERNAL`, as `app.mcp.server` does: its words are not cleaned of window-only fields and never reach the model** (S1531, shared-layer §2.1); **the registry test that every stage the assistant may call is of its own staged state's families** (T3) | backend / Full | AI0a1, AS0 | 1.5-2 d |
| 13 | AS1b | conversations (opaque history, bounds, drop at close, staged-state discard on final let-go, T29), the chat route and stream, tools one at a time, limits, BUSY retries bounded by the turn's wait (T13), per-answer cut, usage, Stop and the turn's end (T1), `turn.py` | backend / Full | AS1a | 2-2.5 d |
| 14 | AS2 | SafeMarkdown (if not built), the v7 stream contract test, the CSP check | frontend / Full (INV-09) | — | 1.5-2 d |
| 15 | AS3a | the chat UI: panel and page, messages, step lines, composer, context chip, Stop, New chat with its Undo (the work kept until the final let-go, T29), states | frontend / Light | AS1b, AS2 | 2-2.5 d |
| 16 | AS3b | the top-bar button, keys and focus, toasts beside the panel, the narrow sheet, the live region, the hand-off queue (T22), `turnMachine.ts` | frontend / Light | AS3a | 2-2.5 d |
| 17 | AS1c | writes, backend: `assistant_ask`, `assistant_confirm` with Finzytrack's "Looks right?" for every plan (owner, 2026-12-19; T2), **Finzytrack's apply on the Save press** and the model's `changes.apply` refused (T31, IM2 in the tool wrapper, T15), IM4's class in the 64 MB budget (T34), **the expired state and `PLAN_EXPIRED`, one test per cause** (T4), the cards' data part and status words (T18) | backend / Full | AS1b | 1.5-2 d |
| 18 | AS3c | writes, window (split from AS1c, T30): the question card (Save ⌘↵ only, T16), the saved card with Show Activity and Undo, the expired card | frontend / Light | AS1c, AS3a | 1-1.5 d |
| **Phase 1, after the chat** | | | | | |
| 19 | AS4a | attachments by path and sha256 (T21), `files.read` (its scope, T17), `attachments.unlock` (T3), the per-answer cut; pypdfium2 as AS6a decided | backend / Full | AS1b | 2-2.5 d |
| 20 | AS4b | Attach, file chips, the password field, unsupported types (D31) | frontend / Light | AS4a, AS3a | 1-1.5 d |
| **Phase 2** | | | | | |
| 21 | AS5 | `useAskAssistant` and its first user (B-core's "Ask AI Assistant to rewrite it"); the busy-chat rule (D10); moved to phase 2: Reconcile no longer hands off (owner's Q3: B) | frontend / Light | AS3b | 1-1.5 d |
| 22 | AS8a | capability profiles, `assistant_load_tools`, the threshold | backend / Light | AS1a | 1.5-2 d |
| 23 | AS8b | ModelCaps per server, JSON-mode reads for models without tools | backend / Light | AS8a | 1.5-2 d |
| 24 | AS9a | provenance: answer ids, citations, the text-match rule (T20) | backend / Full (a wrong source is class (b)) | AS1b | 1.5-2 d |
| 25 | AS9b | the chips | frontend / Light | AS9a | 1-1.5 d |
| 26 | AS10a | step details; the side area, resizable by keys | frontend / Light | AS3b | 1.5-2 d |
| 27 | AS10b | the file preview (rows and columns, sheets, PDF pages) | frontend / Light | AS10a, AS4a | 1.5-2 d |
| 28 | AS11 | dashboards in the chat: the preview first, Save on request | UI + guide / Light | AS10a; B-core BC6c | 2-2.5 d |
| 29 | AS12 | rules in the chat: tried before saving, the rows card, bounded retries, the facts question | guide + UI / Light | AS4a; I13a | 2-2.5 d |
| 30 | AS13 | attach intent (D7's meanings), reconcile from the chat over Reconcile's compare (D22) | guide + UI / Light | AS4a; `reconcile.*` | 2-2.5 d |
| 31 | AS14 | usage per chat, AI diagnostics | backend + UI / Light | AS1b | 1.5-2 d |
| 32 | AS15a | "Ask the AI Assistant for the N left", backend (owner's Q3: B; D6): the reading and its existing-accounts check (split, T30) | backend / Full (sends payees and narrations, T18) | AI0a1; I9a | 1.5-2 d |
| 33 | AS15b | its button on Import's and Transactions' Suggest categories result | frontend / Light | AS15a | 0.5-1 d |
| 34 | AS16 | user docs and the exit's smoke test | docs | all | 1-1.5 d |
| **Settings** | | | | | |
| 35 | ST1 | the frame: sections, scopes, search, dots and the leave guard (edit-buffer machine), deep links, the narrow form; S-K's section moved in | frontend / Light | — | 2-2.5 d |
| 36 | ST2a | the schema and its table (file-only rows, T27), `settings.get` (config) and `settings.app.get` (app, window only; T17), `settings.app.set` with its fingerprint (T28), the format key, the generated reference | backend / Light | — | 1.5-2.5 d |
| 37 | ST2b | the settings mutator on I12's path, Allow AI in memory (T7), **failing closed on a bad, unreadable or newer value, a test per case** (T1), a test that an AI's undo of a change touching "Allow AI" is refused only by `AI_OFF_IN_WORKSPACE` while AI is off (T25: no special refusal) | backend / Full (hardening) | ST2a; **A-import I12** | 2-2.5 d |
| 38 | ST3 | General: uncategorised account, the default currency override (T12), Allow AI, notices | frontend / Light | ST1, ST2b | 1-1.5 d |
| 39 | ST4a | the intent row and `ledger.propose_options`; the promotion line (T12) | engine + backend / Full | ST2a | 1.5-2 d |
| 40 | ST4b | Currencies: the default currency (read only, linking to General), the chips, the help line | frontend / Light | ST4a, ST1 | 1 d |
| 41 | ST5a | Backups and logs, backend: retention deletes (split, T30) | backend / Full (T18) | ST2a | 1-1.5 d |
| 42 | ST5b | Backups and logs' fields | frontend / Light | ST5a, ST1 | 0.5-1 d |
| 43 | ST6a | `changes.clear_before` with the four choices and its keep rules (this session's, AI changes not reviewed, unknown; owner's Q7: B; T11) (split, T30) | backend / Full | — | 1-1.5 d |
| 44 | ST6b | General's Clear activity and its dialog (the dry run's count) | frontend / Light | ST6a, ST1 | 0.5-1 d |
| 45 | ST7 | About | frontend / Light | ST1 | 1 d |
| 46 | CR1 | `categories.rules.*`, `.finzytrack/categories.yaml` with its format key, the RE2 matcher, `list` with **`past_matches`** (one RE2 Set pass, first match wins, cached by ledger version in a bounded holder, its bean-query oracle; T9), `try` with its page, its time limit and **split counted apart** (T10, oracle test), `ACCOUNT_IS_UNCATEGORISED` (T11), both reads `ledger` scope (T17), the config mutator on I12 (owner's Q4: C) | backend / Full (a new config write; patterns from the user and AI callers) | ST2a; **A-import I12** | 2.5-3.5 d |
| 47 | CR2 | Settings → Categories: the list with Past matches, ⌥↑ ⌥↓ (scope `rules`, T19), the rule editor with the regex switch and the match field, the match preview with the typing pause | frontend / Light | CR1, ST1 | 1-1.5 d |
| 48 | CR3a | the categorizer's tier 1 connected: I9a's `CategoryRules` port, which answers an empty list until now, reads CR1's rules; "· your rule N" (T7; split, T30) | backend / Light | CR1; I9a | 0.5 d |
| 49 | CR3b | "Always use this category for …" on Import's and Transactions' rows, opening CR2's editor prefilled (Use empty on the uncategorised account, T11) | frontend / Light | CR2, CR3a | 0.5-1 d |

**Sums:** phase 1 29.5-40.5 d (the provider 5-7, AS0 1.5-2.5, AI on Import and Reconcile 8.5-12, the chat 11.5-15, after
the chat 3-4); phase 2 20-27 d (AS5 moved in; AS15 split); Settings 17.5-24.5 d (CR1-CR3 added). **All: 67-92 agent
days** (draft 6: +3-8: AI0a1 +0-0.5 and AI0a2 +0.5 (T14, T15), AS0 +0-0.5 (T13), AS6a +0.5-1 (T5, T6, T15, T26), AS6c +0.5
(T5, T6), CR1 +0.5-1 (T9, T10, T11), ST2a +0-0.5 (T17, T28), and the six splits of T30, each +0-0.5 or +0.5 for its
second brief and review: AS1c/AS3c +0.5-1 (T4 inside), AS6b0/AS6b +0-0.5, AS15a/b +0-0.5, ST5a/b +0-0.5, ST6a/b
+0-0.5, CR3a/b +0.5; draft 5: 64-84, +0.5 for the prefill by plain matching in AS6b; draft 4: 63.5-83.5; draft 3: 59-77;
+3.5-5 the categories rules, owner's Q4: C; +1-1.5 Reconcile's Read with AI, owner's Q3: B; AS5 moved, not added).
**Counted in A-import, not here** (lane/import; the joint read moves them into its slice table): the best guess I13c
+1.5-2 d, the File view I13e +0.5-1 d, the typing pause inside I13b; with them, **69-95 agent days**. Also not counted:
A-import's I12 (3-5 d), which ST2b, CR1 and EM6 need.
**Which lane builds what** (for the joint read): AI0a1, AI0a2, AI0b, AS6a, AS6b0, AS6b, AS7a, AS7b on lane/import; I13c,
I13e A-import's own; AS6c, AS6d after A-accounts' RC3a, UI4a and UI4b (lane/accounts, or whichever lane holds Reconcile
then); CR1 after I12, CR3a after CR1 and I9a (lane/import's categorizer); the rest on whichever lane is free.

**Order, by readiness** (owner, 2026-12-18): AI0a1 → AI0a2 → AI0b early on lane/import, right after EM0; AS6 and AS7 on
lane/import right after I6/I10 and I11/I10 (the gate below; AS6b0 after the merges T23 names); the chat AS0 → AS1a →
AS1b → AS2 → AS3a → AS3b → AS1c → AS3c on whichever lane is free (Q2 deferred); AS4a, AS4b after the chat; AS6c, AS6d
once Reconcile's RC3a, UI4a and UI4b exist; phase 2 with AS13 first (release-blocking, ADR-0043); ST1 and ST2a any
time, ST2b and CR1 after I12 lands (T5); CR3a after CR1 and I9a. **The AI parts do not wait for ST2b** (owner,
2026-12-19, on the re-read's Q1: "Ship without it"): AS1b, AS6a, AS6c and A-email-import's EM12 ship before "Allow AI
in this workspace" exists (§B.11 item 12); when ST2b lands, each reads its flag, failing closed (T1).

**What gates AI on Import** (lane/import at `00fa3cf0`; unchanged from draft 2, T19 added): Read with AI needs I10
(after I4b part 2, I5-I9 on lane/import, about 18-23 d, and TS11, TS12, TS14, TS15, TS17, TS18, TS37 on `next`, about
10.5-14 d). Make a rule with AI's backend needs only I11; its button needs I10; **saving the rule needs I13a, which
needs I12** (T19), so until then the try-only view can only show the rule and Discard; Suggest a fix needs I13b.

**A smaller first chat** (cut 1, a reading chat): AI0a1, AI0a2, AI0b, AS0, AS1a, AS1b, AS2, AS3a, AS3b with the
registry limited to query operations: **15.5-21 agent days**; **cut 2**, changes in the chat (AS1c, AS3c): +2.5-3.5 d.
Draft 5 counted cut 1 at 15-19.5; draft 2 at 11-14.5 (the difference then was AS0 and the split UI slices).

### B.11 Risks (cheapest mitigation first)

1. **Many tools:** the shared tool guidance; profiles (AS8a); the hand smoke test per exit.
2. **Injected instructions:** untrusted wrapping (the context chip's texts included, T27), ADR-0076's after-the-fact
   review, IM2 with Finzytrack's own question (T2), INV-15. Stated limit: a change the user asked for can still be
   steered in its details; Activity shows it.
3. **Cost:** steps per request, usage shown; no daily cap (owner's Q5: A).
4. **Local models:** ModelCaps, JSON-mode reads, profiles, Test connection's "cannot use tools".
5. **Files in a browser:** by path until `files.upload` (waits); a moved or changed file is refused by its hash (T21).
6. **Provider and protocol churn:** exact pins, upgraded together; the contract test.
7. **Chats lost at restart** (ADR-0033) and at a workspace's close (T13). Stated; changes are in Activity.
8. **Shared limits:** an AI app's calls and the assistant's share `app/ops/limits.py`'s slots; a busy app makes the
   assistant wait (BUSY retried without spending a step).
9. **A pattern that hangs or surprises:** RE2 runs in linear time and refuses what it lacks (back-references,
   look-around) with the feature named; the preview runs the same engine on the backend, so what you see is what
   Suggest categories does. Stated limit: a power user's look-around pattern is refused, not emulated.
10. **A statement misread by the AI on Reconcile:** the dates and closing are shown to check before Compare, and
    Reconcile's balance line shows any gap; nothing saves without your press.
11. **The File view's numbers off by one:** the numbering test against the reader (I13e) on files with a quoted line
    break, a trailing empty line and a BOM.
12. **No per-workspace AI switch at first** (owner, 2026-12-19, on the re-read's Q1: "Ship without it"; the
    orchestrator stated the cost: "A privacy gap for weeks"). **Stated limit: until Allow AI in this workspace lands,
    the only way to keep AI off a workspace is to leave the provider unset** (which keeps AI off every workspace on this
    computer). The chat, Read with AI (AS6a, AS6c) and EM12 ship before ST2b; once ST2b lands, every AI path reads the
    switch, and a bad, unreadable or newer value reads as off (T1).

### B.12 Records this design changes (applied with its commit)

- `capabilities.toml`: CAP-AI-MODES (profiles), CAP-AI-VALIDATION (provenance), CAP-SETUP-AI, CAP-WS-ALLOW-AI (kept; AI
  apps too), CAP-SET-DATA, CAP-SET-SERVER, CAP-SET-EMAIL (A-email-import's F-E16; our D21), CAP-SET-CATEGORIZATION (no switch, no
  engine; the AI button), new CAP-AI-PANEL, CAP-AI-HANDOFF, CAP-AI-USAGE.
- `shared-layer.md` §2.1 (`Op.assistant`; no assistant caller without a conversation), §2.3, §2.4 (the third quota class
  within 64 MB), §2.8 (staged state counted per chat), §4.2 (the limits and `AI_THREADS` in `app/ops/limits.py`, T13;
  the switch's limit until ST2b), §4.4 (`app.ops.untrusted`); with AS6a's own commit, §2.8: a `Secret` input field is
  left out of the answer book's digest (T26).
- `conventions.md` §1 (the two patterns' words; "The AI Assistant is not set up. Settings…" replacing A-email-import
  D20's sentence), §4 (the stage verbs), §5 (⌘J, ⌘., ⌘⇧O, ⌘U in the panel, ⌥J's panel meaning), §6 (the assistant's
  acknowledgement rule, D29; Settings' leave guard, departure 4).
- `ARCHITECTURE.md` §2.3 (the port's two calls, opaque history), §2.5 (chats dropped at close; attachments by path),
  §4.2 (AI proposals: the pre-ADR-0076 confirm), §4.3 (the stream parts `data-change`, `data-question`, `data-citation`,
  `data-usage` replacing `data-proposal`, `data-plan-status`), §7 (the turn machine replacing "AI proposal"), §9.5 (T33).
- A-email-import (lane/import): EM11 = AI0a1 and AI0a2; `fill_from_ai` gains file and text sources; "Settings → AI
  provider" is "Settings → AI Assistant"; the email settings' disposition (its row F-E16; our D21) at the joint read; v0.3's settings
  come across by hand: the migration page (L-Workspaces WS11) owns the table of old settings and where each is now; this
  design supplies its rows, one per inventory item it places in Settings (Workspaces A18, its re-read T12).
- A-import (lane/import): the With AI tab's "later" state as §A.3.3 (Make a rule with AI beside Read with AI; Account
  and Currency confirmed); I12 named as the base of ST2b and CR1; I9a's tier 1 behind a port until CR1 (T7).
- A-accounts and I-investments: the From AI tabs' Ask AI Assistant becomes Read with AI filling the screen (owner's Q3:
  B; review:L-assistant/joint-read); CAP-RECON-ASSISTANT's wording follows.
- **ADR-0027 amendment** (owner's Q4: C): tier 1, "the user's explicit rules", lives in Settings → Categories
  (`.finzytrack/categories.yaml`): ordered, first match wins, contains or an RE2 regular expression, on the payee, the
  narration or either, existing accounts only; checked against past transactions before saving; a saved rule changes no
  past transaction.
- A-import: Flow 6's typing pause; "Make a rule…" with the best guess (I13c); the File view (I13e); IC6's "your
  explicit rules" pointing at Settings → Categories; the row ⋯ "Always use this category for …" (review:L-assistant/joint-read).
- **ADR-0076 amendment** (owner, 2026-12-19, quoted in review:L-assistant/owner-input; **committed on next by S1025**, `53b4f788` and
  `6be97f47`, landed `d1038e3b`, its stage sentence as the re-read's T3 narrowed it: "Stage calls on its own staged state (its import,
  reconcile and draft sessions) need none; `changes.set_aside_damaged`, though a stage, is not one of them."): the built-in AI Assistant asks "Looks right?"
  before every save, with Finzytrack's own question, and saves only on the user's press; the review afterwards in
  Activity (Not reviewed, Undo) is unchanged. Outside AI apps are guided to do the same (MCP instructions, guide
  recipes), not enforced; shared-layer §4.4's instructions gain the line (the orchestrator's slice on `next`). It also
  records that Reconcile's From AI tab is the window's save, not an AI caller's (owner's Q3: B), so decision 5's
  "the AI finishes it" applies to the chat and AI apps only.
- BL-0528: Ctrl+J, Ctrl+Shift+O, Ctrl+U and Alt+↑ ↓ in browsers and WebView2 (D37, T-Q3; departure 6).
- **The joint read** (review:L-assistant/joint-read, 2026-12-19, fixed in place after the re-read): the exact amendments per branch:
  on `next` ADR-0076 and shared-layer §4.4 item 5 (committed by S1025), shared-layer §2.1, §2.3, §2.4, §2.8, §4.2,
  §4.4, conventions §1, §4, §5, §6, I-investments §5, §5b and B.2, A-transactions, capabilities.toml, BL-0528, BL-1069
  (BL-1068 filed by S1025); on `lane/import` A-import, A-email-import, ADR-0027 and ADR-0021 amendments, BL-1513; on
  `lane/accounts` A-accounts (items 1-9 landed by S2004, item 10 new: `session_id?` and the stop, T5, T6), BL-2003
  (filed by S2004).
- `capabilities.toml` also: new CAP-SET-CATEGORY-RULES and CAP-RECON-AI-READ; CAP-IMP-RULE-EDITOR gains the best guess
  and the File view (A-import's rows).

---

## Q. Questions for the owner

**Decided on draft 1** (owner, 2026-12-18, in session, verbatim: "B, B, A, A; defer question 2."; review:L-assistant/owner-input): Q1 B (the panel
and the page, one chat); Q3 B (ask the AI Assistant for the rest, on request: now a button, D6); Q4 A (workspace settings
in Activity; this computer's at once with Undo in the toast); Q5 A (per-request limits and tokens per chat, no cap); the
order by readiness ("Yes."); **"Looks right?" before every save** by the AI Assistant, Finzytrack-written, enforced;
outside AI apps as guidance (owner, 2026-12-19: "This is what I'm intending to do. Looks right?" and the user says okay
and then still has the possibility to review and undo afterwards"; §A.3.2, §B.3 items 6-7).

**Decided on draft 3** (owner, 2026-12-19, in session, verbatim in review:L-assistant/owner-input's last section; applied as listed in
review:L-assistant/draft4-applied):
- **Q1, plain http to another computer:** "A": refuse; plain http only to this computer (§A.3.1, IM3, §B.7).
- **Q2, the provider and model to AI apps:** "A": no; shown only in Settings (§A.3.1; `settings.get`, §B.4).
- **Q3, Reconcile from a statement with the AI:** "B": Read with AI fills the normal Reconcile screen; you review and
  press Reconcile; the window saves, so ADR-0076 is untouched; A-accounts' and Investments' From AI tabs amended
  (§A.3.3b, F4, AS6c, AS6d).
- **Q4, where your rules for categories live:** "B, but if we are doing it anyway, I'm thinking might as well make it
  regex based, so power users have more power in specifying the rules, rather than simple payee->account." then "C":
  Settings → Categories, contains by default with a regular-expression switch per rule, the field per rule (payee,
  narration, either), a match preview over past transactions before saving, a safe engine; ADR-0027 amended (§A.3.1
  Categories, F9, CR1-CR3).
- **Q5, the rule editor's preview:** "A is fine" (live, as A-import Flow 6), with the typing pause: the last good preview
  dimmed, a quiet "Not a complete rule yet: line N" after about 1.5 s or on leaving, Save refusing a rule that does not
  parse (§A.3.3; A-import's Flow 6 at the joint read).
- **Q6, a manual rule with Finzytrack's best guess:** "B is fine. What would really help is if the file is just shown on
  the screen … with incrementing line numbers in a vertical gutter on the left and decrementing line numbers in a
  vertical gutter on the right … And similarly incrementing-to-the-right column numbers on top (and maybe decrementing
  to the right column numbers at the bottom)." Applied as "Make a rule…" with the best guess and the File view, the
  gutters numbered exactly as the rule format counts (§A.3.3; A-import's I13c and I13e).
- **Q7, how old to clear Activity:** "B": 30 days · 90 days · 1 year · Everything reviewed; the count first; never this
  session's changes or AI changes not reviewed (§A.3.1 General, `changes.clear_before`, ST6).
- **Q8, faithful and re-imagined boards:** "A": one re-imagined look (§A.7; mock-up 2).
- **"Looks right?" before every save** by the built-in assistant: enforced, Finzytrack-written (owner, 2026-12-19;
  unchanged from draft 3).

**Settled without asking** (draft 3): the mock-up's forced choices (one Save per section: D5; Save, not Register: D25
and conventions §1; neutral answer words: D15; comparisons by Reconcile's compare: D22; Try with AI → leads to the tab
offering Read with AI and Make a rule with AI; a rule reading only some rows lists the rows not read with their reasons;
the AI for the rest: a button, D6); the Suggest categories switch removed; Request headers under Advanced, kept like the
key; the docs link; a generic composer line; no assistant caller without a conversation (T-Q6); Pydantic AI's history
and parallel calls (AS1b's brief, T-Q1, T-Q2); Ctrl+J (BL-0528, T-Q3).

**Settled without asking** (draft 4): the categories rules are tried top to bottom and the first match gives the category
(the simplest order, the one Suggest categories can explain in one line, "· your rule 3"); a saved rule changes no past
transaction (recategorising past ones stays Transactions' bulk edit); RE2 as the safe engine (linear time, refusing what
it lacks, over a backtracking engine with a time limit); the File view's numbering is the rule format's (owner's default
"unless the owner objects"); ⌥↑ ⌥↓ to move a rule (⇧↑ ⇧↓ already extend a selection).

**Decided on mock-up 2** (owner, 2026-12-19, in session, verbatim in review:L-assistant/owner-input, "Owner's review of mock-up 2":
"… Rest looks good."): mock-up 2 accepted, the accepted mock-up of record (review:L-assistant/shots-v4), with two tweaks applied
in draft 5: "Always use this category for …" opens the editor prefilled (Payee contains the payee, Use the line's
account), unsaved, with the past-matches preview; rules top to bottom, first match wins (§A.3.1 Categories). Account
and Currency "For this statement" below both inputs, prefilled by plain matching from a file (its rule) or from text
naming an existing account or a ledger currency, always confirmed; the drop area and the text box of one size, side by
side (§A.3.3; `import.sources.detect`; AS6b).

**Settled without asking** (draft 5): a new rule goes to the end of the list, with "taken first by rule N" and Move
above rule N in its preview (no existing rule changes meaning by a save); the text's account candidates are the
statement kinds Reconcile's marker already uses (S0337), so a named expense account is never "for this statement";
two candidates fill nothing.

**Decided on the technical re-read of draft 5** (IMP-0124, review:L-assistant/tech-reread-draft5; applied in draft 6, review:L-assistant/draft6-applied):
- **Q1, what holds until the per-workspace AI switch exists** (owner, 2026-12-19, session 9, verbatim): "Ship without
  it" (option A, the cheapest; not the recommended C). The chat, Read with AI and EM12 ship before ST2b; stated limit:
  until Allow AI in this workspace lands, the only way to keep AI off a workspace is to leave the provider unset
  (§A.3.1 General, §B.11 item 12); T1's fail-closed rule holds once ST2b lands.
- **The orchestrator's answers to the reviewer's four questions** (binding): `fill_from_ai` starts the session itself
  when none is given, as `stage` does (T5); a split transaction is counted separately, never under a guessed posting
  (T10); after Save, Finzytrack applies the plan on the press and the model's own `changes.apply` stays refused (T31);
  both the key and the request headers are tied to the address (T14).

**Settled without asking** (draft 6): `changes.set_aside_damaged` is `assistant=False` (T3's first fix: the person sets
aside from Activity; a question card for a stage would be new machinery for a rare act); settings split by scope into
`settings.get` (config) and `settings.app.get` (app, window only), so no window-only fields remain in `settings.get`
(T17); AI threads get their own token pool rather than a stated share of the window's (T13); the default currency override
moves to General (T12); "1 day" of AI diagnostics dropped rather than a control added (T27).

**The orchestrator's decisions on draft 6's open points** (2026-12-19): (1) the `session_id?` and stop amendment to
A-accounts (joint read Part 2.3 item 10) is committed on lane/accounts with the design commits; (2) T3:
`changes.set_aside_damaged` is `assistant=False`, as applied; (3) T25: T8's refusal of an AI's undo is dropped, so the
owner's "Any change" holds without exception (it never fires while AI is off; §B.5); (4) S1025's landed wording for
item 5, "before any change", is fine.

**Open, deferred by the owner:** Q2 of draft 1, when the chat starts (its own checkout or an existing lane), until the
design pass ends.

---

## Reviews

**The owner's answers on draft 1** (2026-12-18): "B, B, A, A; defer question 2."; the order by readiness: "Yes."

**UX and finance review of Part A** (2026-12-19, draft 2 and mock-up 1; review:L-assistant/review-partA): 43 proposals (7 High, 15
Medium, 21 Low). **Technical review of Part B** (2026-12-19, draft 2; review:L-assistant/review-partB): 35 findings (5 High, 20 Medium,
10 Low) and 6 questions. **Mock-up 1 UX check** (review:L-assistant/ux-check-mockup1): 16 fixes in the mock-up, 8 points for the
draft. **The owner's review of mock-up 1** (2026-12-19, nine comments, review:L-assistant/owner-input; answered in
review:L-assistant/owner-comments-answers). **The owner on asking before saving** (2026-12-19): applied as above. Every disposition: review:L-assistant/draft3-applied. **The owner's answers to draft 3's eight questions** (2026-12-19): applied in draft 4, review:L-assistant/draft4-applied; mock-up 2 and its UX check, review:L-assistant/ux-check-mockup2. **The owner's review of mock-up 2** (2026-12-19): accepted with two tweaks, applied in draft 5. **Joint read**
(2026-12-19, draft 5): review:L-assistant/joint-read, every contradiction and gap with its resolution and the exact amendments per
branch (review:L-assistant/joint-read-notes was its input). **Technical re-read** (IMP-0124, 2026-12-19, session 9, drafts 2-5 and the
joint read's Part 2; review:L-assistant/tech-reread-draft5): 31 findings (1 High, 15 Medium, 15 Low) and one owner question, applied
in draft 6 and in review:L-assistant/joint-read (review:L-assistant/draft6-applied).

**The owner's picks, verbatim** (review:L-assistant/owner-input; where each landed: §Q and the draft's applied lists):

| When | Question | The owner's words | Where it lands |
|---|---|---|---|
| draft 1 (2026-12-18) | Q1 chat placement; Q2 when the chat starts; Q3 AI for categories; Q4 settings and Activity; Q5 spend guard | "B, B, A, A; defer question 2." | Q1 B, Q3 B, Q4 A, Q5 A (§A.3.2, §A.3.1, §B.5); Q2 deferred, still open (§Q) |
| draft 1 (2026-12-18) | the order by readiness | "Yes." | §B.10 |
| 2026-12-19 | AI apps ask before saving | "I think even for outside AI assistants, it might be nice if it says, "This is what I'm intending to do. Looks right?" and the user says okay and then still has the possibility to review and undo afterwards. IS that an easy fix? If yes, we should do it. IF not, skip." | §A.3.2, §B.3 items 6-7; ADR-0076 amendment (S1025); BL-1068 |
| draft 3 Q1 | plain http without a key to another computer | "A" | §A.3.1, §B.7 |
| draft 3 Q2 | the provider and model to AI apps | "A" | §A.3.1, §B.4 |
| draft 3 Q3 | Reconcile from a statement with the AI | "B" | §A.3.3b; CAP-RECON-AI-READ; BL-1069 |
| draft 3 Q4 | where your rules for categories live | "B, but if we are doing it anyway, I'm thinking might as well make it regex based, so power users have more power in specifying the rules, rather than simple payee->account." then "C" | §A.3.1 Categories; CAP-SET-CATEGORY-RULES; ADR-0027 amendment (lane/import) |
| draft 3 Q5 | the rule editor's preview | "A is fine" | §A.3.3; A-import Flow 6 (lane/import) |
| draft 3 Q6 | a manual rule with the best guess | "B is fine. What would really help is if the file is just shown on the screen (the CSV or excel) with incrementing line numbers in a vertical gutter on the left and decrementing line numbers in a vertical gutter on the right …" | §A.3.3; A-import I13c, I13e (lane/import) |
| draft 3 Q7 | how old to clear Activity | "B" | §A.3.1 General, ST6 |
| draft 3 Q8 | faithful and re-imagined boards | "A" | §A.7 (one re-imagined look) |
| mock-up 2 (2026-12-19) | the mock-up | "… Let's make sure the size of the drop file widget and manual typing/pasting widget match each other. Rest looks good." | accepted with two tweaks (draft 5); [`assets/L-assistant/mockup.html`](assets/L-assistant/mockup.html) |
| re-read Q1 (2026-12-19) | what holds until the per-workspace AI switch exists | "Ship without it" | §A.3.1 General, §B.11 item 12 (a stated limit) |

**Joint read with every design's operations and AI path** (review:L-assistant/joint-read; 4 High, 10 Medium, 12 Low):
no owner question (its Part 4); its picks rest on the owner's answers above. Applied on `next` by S1025 (ADR-0076's
amendment, shared-layer §4.4 item 5) and S1026 (shared-layer §2.1, §2.3, §2.4, §2.8, §4.2, §4.4; conventions §1, §4,
§5, §6, the entries the joint read adds to `conventions.md`; I-investments; A-transactions; capabilities; BL-0528;
BL-1069), on `lane/import` by S1505 (A-import, A-email-import, ADR-0027 and ADR-0021 amendments; its F-E16 item and
BL-1513 left to the orchestrator, S1505's journal), on `lane/accounts` by S2004 (A-accounts, BL-2003).
