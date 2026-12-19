# What Finzytrack 0.2 / 0.3 did for setup and data (inventory for L-Workspaces)

Read only, 2026-12-17. Sources: the 0.2.3 release worktree (`finzytrack-0.2`, VERSION 0.2.3), the 0.3 line in the
legacy worktree (`finzytrack-legacy`, `main` at 0b2f855d), and the live docs (`finzytrack-docs` on `main`, which
describe 0.2.x): `quick-start.md`, `installation.md`, `reference/configuration.md`, `reference/documents.md`.
0.2 and 0.3 agree on everything below unless a line says otherwise. Cited "V n" in the design, [`L-workspaces.md`](L-workspaces.md) (committed with it by S1026).

## V1. Where everything lives (one data root per install)

The desktop app keeps one root per user, never inside a ledger folder:

| OS | Root |
|---|---|
| macOS | `~/Library/Application Support/Finzytrack/` (the Library folder is hidden in Finder: Go → Go to Folder, ⌘⇧G) |
| Linux | `~/.local/share/Finzytrack/` |
| Windows | `%LOCALAPPDATA%\Finzytrack\` |

Finzytrack 0.4 uses another folder (Tauri identifier `com.finzytrack.desktop`), so the two never mix. A source
checkout runs with `backend/` as its root; `--config PATH` can move the config file (rare).

Inside the root (`config.py`; `reference/configuration.md` "File Locations"):

| Path | What |
|---|---|
| `config/config.yaml` | all settings, `ledger_file` included; written by Settings |
| `config/.env` | environment values, mainly email passwords (`${VAR}` in email rules); plain text |
| `config/csv_rules/*.yaml`, `config/xls_rules/*.yaml` | CSV and Excel import rules |
| `config/email_rules/*.yaml` | email accounts and their rules |
| `config/recipes/dashboards/*.json` | dashboards (the shipped ones seeded here, and the user's) |
| `config/dashboard-themes/*.json` | dashboard themes (seeded) |
| `config/ofx_mappings.yaml` | OFX file to account mappings |
| `data/ledgers/` | ledgers made by the app (`one.beancount` for a fresh start; the demo `fake.beancount`, `fake-multi/`) |
| `data/documents/<stem>-<hash>/` | attached documents, by default; the ledger gets `option "documents"` pointing here (a path like `../documents/main-1a2b3c4d`) on the first upload |
| `data/ledger.db` | SQLite copy of the ledger (rebuilt) |
| `data/backups/` | a backup of every file before each write (100 kept per file by default) |
| `data/.write.lock` | the inter-process write lock (portalocker, `LOCK_EX`), held while saving |
| `logs/finzytrack.log` | the log |

Secrets are in plain text: the AI key and Finzytrack AI token in `config.yaml` (`ai.llm.api_key`,
`ai.llm.finzytrack_ai_token`); email passwords in `config/.env`, named by `${NAME}` in the email rule files. No
keychain.

## V2. The setup wizard (`SetupWizardView.vue`, `POST /api/setup/complete`)

Every route redirected to `/setup` until `setup_complete: true`. Four steps:
1. **Welcome + default currency.** A searchable list of 30 ISO codes, or type any code. Written as
   `accounts.default_currency` and substituted into the starter ledger's `operating_currency` and `open` lines.
2. **Ledger.** Three radio cards:
   - *Start fresh*: seeds `data/ledgers/one.beancount`: 64 lines, 34 `open` lines dated 1970-01-01 in the chosen
     currency (cash, checking, savings, credit card, salary, opening balances, and household expense categories),
     plus `option "operating_currency"`.
   - *Use demo data*: seeds the data folder and points `ledger_file` at `data/ledgers/fake.beancount`.
   - *Use an existing Beancount file*: a typed path or Browse (a server-side folder browser,
     `GET /filesystem/browse`). Used **in place, no copy** ("back it up first"). Multi-file ledgers allowed.
   Every mode also copies the fake ledger "for troubleshooting".
3. **AI (optional):** Finzytrack AI token, or bring your own (provider, URL, key, model); skippable.
4. **Done:** next steps; "Go to Dashboard" (demo) or "Go to Accounts" (fresh, existing).

First start also seeds `config/` from the shipped template (rules, dashboards, themes, `config.yaml`,
`.env.example`, `ofx_mappings.yaml`) and records a seed baseline; a later version refreshes unchanged seed files and
the demo with consent (`seed_refresh/`).

## V3. Settings → General (the "Data" part and its neighbours)

`GeneralSettingsTab.vue`, sections in order:
- **Data:** "Config File" (shown, read-only) and "Ledger File" (a typed path + Browse). Saving switches the ledger at
  once, no restart, with a "Ledger switched" toast. This is how 0.2/0.3 kept several ledgers: one `config/` shared by
  all of them, switched by path. A path that does not exist was created silently (CAP-WS-AUTOCREATE, cut in 0.4).
- **Accounts:** default currency (an import fallback), default unknown account (`Expenses:Unknown`).
- **Operating Currencies:** written into the ledger (`option "operating_currency"`), not into `config.yaml`.
- **AI:** Finzytrack AI on/off and token; provider, API URL, key, model; temperature, max tokens, tool rounds,
  timeout; extra request body (JSON).
- **Categorization:** on/off; engine (local classifier or AI).
- **Email Import:** on/off; lookback days; max emails; IMAP timeout; parsing mode.
- **Backup:** on/off; how many to keep.
- **Logging:** level; file size; rotated files kept.
- **Server:** host, port (restart needed).

Other Settings tabs: Dashboards (`DashboardsTab.vue`), Rules (`RulesTab.vue`: CSV, XLS, email rule files),
a documents maintenance section (orphaned documents), About.

## V4. Startup failure

If the ledger's folder was moved, renamed or on a missing drive, a small window says why and names
`config/config.yaml` to fix (`installation.md`); the user edits `ledger_file` or puts the folder back.

## V5. What does not exist in 0.2/0.3

No workspaces, no list of ledgers, no per-ledger settings (one shared `config/`), no copy-in, no export or import of
a set of books, no test copies, no per-ledger secrets. Import sessions and AI conversations are not kept in a form
worth carrying. Backups are per file in `data/backups/`.

## V6. What this means for moving to 0.4 (input to the migration page)

| 0.2/0.3 thing | Where it is | In 0.4 |
|---|---|---|
| The ledger and its included files | `ledger_file` in `config.yaml` (default `data/ledgers/one.beancount`) | Finzytrack copies it in ("Open your ledger…") |
| Documents | `data/documents/<stem>-<hash>/` or the ledger's `option "documents"` | copied with the ledger; an option pointing outside is rewritten |
| Several ledgers | `data/ledgers/` or other paths, one at a time in Settings → Data | one workspace each: "Open your ledger…" once per ledger |
| Dashboards and themes | `config/recipes/dashboards/`, `config/dashboard-themes/` | copy the files by hand into the workspace's settings folder; 0.2/0.3 files open as they are |
| CSV and XLS rules | `config/csv_rules/`, `config/xls_rules/` | copy by hand into `.finzytrack/rules/` |
| Email rules | `config/email_rules/` | copy by hand into `.finzytrack/rules/email/` |
| Email passwords | `config/.env` | typed once per mailbox ("Enter it…") |
| AI provider, model, key | `config.yaml` `ai.llm` | typed once in Settings → AI |
| OFX mappings | `config/ofx_mappings.yaml` | not carried: the first OFX import asks for the account ("Remember this bank account") |
| Operating currencies | in the ledger | come with the ledger |
| Other settings | `config.yaml` | re-entered where 0.4 has them |
| Backups, `ledger.db`, logs, the demo | `data/`, `logs/` | not carried; the old folder stays as it was |
