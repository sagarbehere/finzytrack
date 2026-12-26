# v0.3 inventory: AI Assistant, the AI around the app, and Settings

Read from the legacy worktree (read only; HEAD `0b2f855d`), 2026-12-18, for the
"Settings + AI Assistant" vertical design ([`L-assistant.md`](L-assistant.md), beside this file; committed with it by S1026). Paths are relative to that
worktree. "Did not work well" items come from the code itself or from the AI review ("review:13"); each says which.

## 1. The AI Assistant page (`/assistant`, sidebar "AI Assistant")

Front end: `frontend/src/views/AssistantView.vue` (1,575 lines), `frontend/src/api/assistant.ts` (hand-written SSE reader).
Back end: `backend/app/api/routers/assistant.py` (`POST /api/assistant/chat`, SSE), `backend/app/ai/*`.

| # | Capability | Where |
|---|---|---|
| 1.1 | Header "AI Assistant", trust line "AI can make mistakes — review output carefully." and a "Data shared with AI" link to the docs | `AssistantView.vue:4-10` |
| 1.2 | "New chat" button ("Discard this conversation and start a new one"); no asking | `AssistantView.vue:12-22`, `resetChat` |
| 1.3 | Not configured state: "AI not configured", a link to Settings → AI, and a paragraph on supported providers | `AssistantView.vue:24-50` |
| 1.4 | Empty state: "Ready to help. Ask about your finances, build a dashboard, or attach a file to create import rules." | `AssistantView.vue:60-75` |
| 1.5 | Streamed answers (SSE events `token`, `thinking`, `tool_start`, `tool_result`, `validation_warning`, `error`, `done`, `aborted`) | `assistant.py:1-15`, `api/assistant.ts` |
| 1.6 | Reasoning ("thinking") block: open while streaming, closed when done; a link to the docs on reasoning models | `AssistantView.vue:115-150` |
| 1.7 | Tool cards: a running message per tool ("Running query...", "Saving CSV rule...") and a result line ("Query returned 12 rows", "Saved to `x.yaml`"), with an Arguments / Result details panel | `assistant.py:139-156, 455-525`; `AssistantView.vue:150-195` |
| 1.8 | Answers rendered as markdown by a hand-written renderer through `v-html` | `AssistantView.vue:200-204`, `renderMarkdown` |
| 1.9 | Analyst mode (no file attached): tools `get_ledger_context`, `execute_query` (SQLite SELECT over `postings`), `execute_compute` + `get_compute_functions` (budget functions), and the dashboard tools (1.12) | `assistant.py:_build_registry` (no-file branch) |
| 1.10 | Validation warnings after an analyst answer: `no_tool_use`, `unknown_account`, `wrong_currency`, `date_out_of_range`, `amount_mismatch`; cards with "more" and a dismiss ✕ | `ai/validation.py`; `assistant.py:385-398`; `AssistantView.vue:206-262` |
| 1.11 | Setup (rule) mode: attaching a CSV/TSV/TXT, XLS/XLSX/XLSM/XLSB or .eml switches the whole chat to rule-writing with `read_file`, `list_accounts`, `list_rule_files`, `write_csv_rule` / `write_xls_rule` / `write_email_rule`, `match_email_against_rules`, `test_email_extraction` | `assistant.py:183-200`; prompts `assistant_base.md`, `workflow_csv_xls.md`, `workflow_email.md`, `schema_csv.md`, `schema_xls.md`, `schema_email.md` |
| 1.12 | Dashboard building: `get_recipe_schema`, `list_recipes`, `read_recipe`, `preview_recipe`, `write_recipe`, `get_example_widget`, `read_reference`, `get_budget_guide`; the preview shows in a side panel | `assistant.py:200-213`; `ai/tools/*recipe*`; prompt `schema_recipe_dashboard.md` (708 lines), `budget_guide.md` |
| 1.13 | Quick-fill fields under the composer when a file is attached: Save as (rule file name, suggested from the upload's name), Account, Currency, Expected txns ("# in statement", CSV/XLS only) | `AssistantView.vue:500-540`, `suggestRuleFilename` |
| 1.14 | After a rule is saved: the window checks it on the attached file (CSV/XLS: parse and count against "Expected txns"; email: trial extraction) and shows "Rule may be broken / may be incorrect" with the parsed rows (Date, Description, Amount, at most N rows) or the extracted fields (Field, Value, optional), and "Ask assistant to fix" | `AssistantView.vue:262-380, 1150-1220` (`validateSavedRule`) |
| 1.15 | Automatic fix retries: on a critical failure (0 rows) the window asks the assistant to fix it, at most 2 times per streak ("auto-retrying…") | `AssistantView.vue` `MAX_AUTO_FIX_RETRIES = 2` |
| 1.16 | "Fake save" guard: when the model says it saved a rule but no write tool ran: "the rule was NOT saved"; for a dashboard, the file is read back from disk | `AssistantView.vue:~1100-1115` |
| 1.17 | Side panel, resizable by mouse (55% default): file preview (CSV/XLS with row and column numbers, sheet tabs; reopen from the message's file chip) or dashboard preview | `AssistantView.vue:99-140, 440-500`; `components/FilePreviewTable.vue` |
| 1.18 | Composer: "Ask a question or describe a dashboard...", Enter sends, Shift+Enter new line, attach button (accepts `.csv,.xls,.xlsx,.xlsm,.eml,.yaml,.yml`), hint line "Attach CSV, XLS, or .eml for import rules · Enter to send, Shift+Enter for new line" | `AssistantView.vue:545-600` |
| 1.19 | Stop: the request is aborted when the browser disconnects (New chat, closing); the server checks between iterations and breaks the provider stream | `assistant.py:233-245, 300-310` |
| 1.20 | Errors in words: not configured; unsupported file type; context window exceeded (names the last tool); max tokens reached; reasoning used the whole budget; empty answer; tool rounds exhausted ("I used all available tool calls…") | `assistant.py:278-400, 530-545, 560-575` |
| 1.21 | Conversation kept while navigating (KeepAlive); lost on reload or restart; the whole history is re-sent by the window each turn (at most 200 messages, 1 MB each) | `assistant.py:158-168`; `AssistantView.vue` |
| 1.22 | Large attachments: CSV/XLS above a line count are cut in the middle (head and tail rows kept, a warning shown first) | `ai/file_processor.py:23-80` |
| 1.23 | The page the user is on is told to the model (`context.page`) | `system_prompt.py:94` |
| 1.24 | AI diagnostics: `GET /api/ai/diagnostics` (prompt and reference files present) and an append-only `logs/ai_diagnostics.jsonl` of tool validation failures, rotated; `scripts/ai_audit.py` reads it | `ai/diagnostics.py`, `ai/reference.py`, `assistant.py:91-101` |
| 1.25 | Prompt-injection preamble: tool results are data, not instructions | `resources/prompts/tool_output_safety.md` |

**Prompt and tool sizes:** analyst prompt 324 lines, the dashboard schema 708 lines (loaded by a tool), 22 tools in two
fixed sets chosen by "is a file attached".

## 2. AI outside the Assistant page

| # | Capability | Where | v0.4 owner today |
|---|---|---|---|
| 2.1 | Import → AI tab: upload CSV, XLS, PDF (with password, opened locally, never sent), EML or an image; the AI returns transactions (and investment drafts); a CAS file is sent to Investments | `components/import/AIImportPanel.vue`; `POST /api/import/llm-parse` (`importer/llm_parse.py`, 20 MB cap); prompt `llm_parse_transactions.md` | A-import "With AI" tab (its later state, board 2c: "Read with AI", built with the assistant lane) |
| 2.2 | Import → Manual entry: "Describe a transaction" ("e.g. Paid $45 for dinner at Olive Garden on chase", ⌘/Ctrl+Enter) → one or more transactions, investment events included | `components/import/ManualEntryPanel.vue`; `POST /api/ai/parse-nl-transaction` (`ai_services.py:236`); prompt `nl_transaction_parser.md` | CAP-IMP-NL; A-import's With AI tab (an AI app today) |
| 2.3 | Email import: "Parsing mode" Regex · AI per fetch; AI extraction of an alert | `components/import/EmailImportPanel.vue:130-145`; `email_import/llm_extractor.py`; prompt `email_extractor.md` | A-email-import ("Read with: Rules · AI", Read with AI, Suggest a fix; EM11, EM12, EM8a) |
| 2.4 | Categorization engine "AI": a batch of transactions sent with the account list; invalid accounts retried twice | `services/ai_categorizer.py`; prompt `categorize_transactions.md`; config `ai.categorization.engine` | none: A-import chose rules, last time, classifier (Q4 C); see the draft's Q3 |
| 2.5 | Analyze → "Describe a query" → SQL or BQL text (no tools), with "Data shared with AI" and a link to the Assistant | `views/AnalyzeView.vue:40-60, 520-530`; `services/sqlAssistant.ts`; `POST /api/ai/generate-query`; prompts `sql_assistant.md`, `bql_assistant.md` | cut with the Query screen (ADR-0072, S0215); the assistant answers questions instead |
| 2.6 | Links "Data shared with AI" on Assistant, Import (AI and Manual), Analyze, Settings → AI | each view | CAP-AI-DATA-SHARING |

## 3. Provider and key handling

`backend/app/config.py:80-170` (`LLMConfig`), `backend/app/ai/client.py` (813 lines), `backend/app/api/routers/config.py:80-140`.

| # | Setting or behaviour | Where |
|---|---|---|
| 3.1 | "Use Finzytrack AI" switch and its token (`ft_tok_…`, show/hide), proxy URL (development override) | `GeneralSettingsTab.vue:126-165`; `config.py:83-96`; `client.py:141-215` (`resolve_config` fetches the proxy's model, temperature and max tokens) |
| 3.2 | Provider: OpenAI-compatible (LM Studio, Ollama, OpenAI, Groq…) or Anthropic | `GeneralSettingsTab.vue:169-195`; `config.py:99-102` |
| 3.3 | API URL (OpenAI-compatible only; must include the version path; http(s) checked) | `config.py:103-114` |
| 3.4 | API key (show/hide); "Required for cloud providers. Leave empty for local models." | `GeneralSettingsTab.vue:204-230`; `config.py:115` |
| 3.5 | Model (free text, "gpt-4o") | `GeneralSettingsTab.vue:231-238` |
| 3.6 | Temperature (0-2, default 0.1), Max tokens (0 = model default; Anthropic needs > 0, a fallback of 8192 with a warning), Max tool rounds (1-50, default 12), Timeout (10-600 s, default 120) | `GeneralSettingsTab.vue:241-268`; `config.py:136-139`; `client.py:92-104` |
| 3.7 | Advanced: Extra request body (JSON object, e.g. `{ "top_p": 0.9 }`), protected keys filtered (temperature, max tokens) | `GeneralSettingsTab.vue:271-300`; `client.py:47-90` |
| 3.8 | "Configured" means: a model, plus a URL (OpenAI-compatible) or a key (Anthropic) | `config.py:118-133` |
| 3.9 | Reasoning text forwarded from `reasoning_content` (DeepSeek-R1 style); Anthropic system-prompt caching | `client.py:369-385, 434` |
| 3.10 | Link "What data is shared with the AI model?" in the section | `GeneralSettingsTab.vue:124-126` |
| 3.11 | One-shot calls (NL entry, query generation, categorizer, email, file import) share `complete_chat`; fences stripped by hand | `ai_services.py:74-90`; `client.py:221-270` |

## 4. Settings page (`/settings`, `views/SettingsView.vue`)

Tabs **General · Import Rules · Dashboards · About** (`?tab=`, `?type=` for the rule kind, `#ai-settings` scrolls to AI).
Each General section has its own Save and Reset (`components/settings/SettingsSection.vue`); a yellow banner says "Some
changes require an app restart" after a server change. Writes go through `PATCH /api/config` (a comment-keeping merge
into `config/config.yaml`, validated, atomic with a backup).

| # | Section (General tab unless named) | Fields and help | Where |
|---|---|---|---|
| 4.1 | Data | Config file (read only path); Ledger file (path with Browse) | `GeneralSettingsTab.vue:4-35` |
| 4.2 | Accounts | Default currency ("Currency code used when no currency is specified."), Default unknown account (free text, "Expenses:Unknown") | `:36-58` |
| 4.3 | Operating currencies | Chips, add with check, remove; writes `option "operating_currency"` to the ledger; a long help paragraph on currencies vs holdings | `:59-112`; `GET/PUT /api/commodities/operating-currencies` |
| 4.4 | AI | §3 above | `:114-303` |
| 4.5 | Categorization | Enable auto-categorization; Engine: Classifier (scikit-learn) · AI | `:305-349`; `config.py:40-53` |
| 4.6 | Email import | Enable; Default lookback days (7); Max emails (500); IMAP timeout (30 s; 0 = none); Default parsing mode Regex · AI | `:351-413`; `config.py:172-178` |
| 4.7 | Backup | Enable automatic backups; Retention count (100) | `:415-439`; `config.py:56-59` |
| 4.8 | Logging | Level (DEBUG…CRITICAL, live), Max log file size MB (5), Rotated files to keep (3) | `:441-486`; `config.py:62-75` |
| 4.9 | Server (restart required) | Host (127.0.0.1), Port (8000) | `:488-512`; `config.py:28-31` |
| 4.10 | Documents | "Scan for orphaned documents" → a review dialog that removes unreferenced files | `DocumentMaintenanceSection.vue`, `OrphanSweepModal.vue` (inside the General tab, `:514`) |
| 4.11 | Notices | "Show dismissed notices" | `:515-535`; `POST /api/startup/notices/reopen` |
| 4.12 | Import Rules tab | File list per kind (CSV, XLS, email, `ofx_mappings.yaml`), New Rule (template), YAML editor with Unsaved changes, delete, File preview (row and column numbers), layout toggle, "View documentation" | `RulesTab.vue` (723 lines) |
| 4.13 | Dashboards tab | Color theme picker; recipe file list, New Recipe, JSON editor, Preview, layout toggle, delete | `DashboardsTab.vue` (617 lines) |
| 4.14 | About tab | Name and version, GPL v2, Resources (docs, website, source, discussions), Diagnostics with Copy, "Report an issue", Acknowledgements | `AboutTab.vue` |
| 4.15 | Setup wizard's AI step | skip, or provider, URL, key, model | `views/SetupWizardView.vue` step 3 (CAP-SETUP-AI) |

Config keys not shown in the UI: `active_dashboard_theme` (shown in Dashboards), `setup_complete`.

## 5. What did not work well

From the code:
- **The key is stored in plain text in `config/config.yaml`**, and every Settings save copies that file into the backups
  folder (`config.py` route: "Write back atomically (with backup)"; `backup_manager.atomic_write` "Creates a backup of
  the original file"), so old keys stay on disk in backups.
- **A stored key cannot be removed from the UI**: an empty or masked key in the save is ignored (`routers/config.py:100-107`).
- **The model could claim a save it never made**; the window had to detect it after the fact (1.16).
- **Rule checks ran in the window after the save** and the fixes were automatic retries of the whole chat (1.14, 1.15).
- **Attachments went into the user message** (the trusted role), and large files were cut in the middle (1.22).
- **The categorizer chose accounts by name prefix** (`ai_categorizer.py:208`: "Filter accounts to Expenses:* and Income:*").
- **The analyst prompt teaches sign by account kind** ("Income: negative… use -SUM or ABS() to display as positive",
  `schema_postings.md:30-36`) and casts amounts to REAL (floats).
- **The side panel is resized only with the mouse** (`startResize(e: MouseEvent)`), and the composer is the only
  keyboard path; there are no shortcuts on the page.
- **The whole history is re-sent by the window** every turn, so the client controls it (1.21).
- **Two tool sets chosen by "is a file attached"** (1.11): "reconcile this statement", "import it once" and "analyse it"
  are impossible with a file attached.

From review:13 (all verified, none refuted):
- L6-01 Critical: model output rendered as raw HTML (`v-html`, no escaping, no CSP); N2: the "safe" markdown util was injectable.
- N1 High: AI-written dashboards could carry HTML in chart options.
- L6-02 High: the email-rule workflow could send IMAP passwords to the provider.
- L6-03 High: write tools applied at once, with no in-app undo.
- L6-04: adding an AI write touched 6-9 files: the AI was a parallel application.
- L6-05: the attach-forces-rule-mode fork.
- L6-06 High: analyst numbers untrustworthy (2 dp rounding, BTC 0.0; net worth excluding holdings); the validator flagged right totals and missed invented ones.
- L6-07 High: AI email extraction guessed direction and booked a missing amount as 0.
- L6-08 High: the Anthropic path out of date (temperature rejected by newer models; thinking blocks dropped).
- L6-09 High: AI work blocked the event loop, no deadline.
- L6-12 Medium: NL entry summed across currencies; the default currency could be "AAPL".
- L6-10, 11, 13, 14, 15, 16: replica extractor in tests, four fence strippers, rule writes checked only in the window, no history caching or usage capture, per-call clients, SSE protocol issues.

## 6. Counts for the design

- Assistant capabilities: 25 (§1). AI around the app: 6 (§2). Provider settings: 11 (§3). Settings sections: 15 (§4).
- Every item is placed in `L-assistant.md` §A.2's parity table (kept, changed, moved to a neighbour design, or cut
  with the decision that cuts it).
