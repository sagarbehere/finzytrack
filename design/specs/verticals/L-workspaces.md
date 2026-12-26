# L-Workspaces: workspaces, first run and moving from 0.2/0.3, design (draft 5)

- **Status:** **accepted; committed on `next` by S1026 (2026-12-19)** as draft 5, with its accepted mock-up, mock-up 2, as [`assets/L-workspaces/mockup.html`](assets/L-workspaces/mockup.html) (owner, 2026-12-18: "The Workspaces mock-up 2 looks good."). The reviews, the re-read and the owner's answers are recorded below and in the Reviews sections at the end, which quote the owner's picks; the joint read's amendments on `next` are applied by S1026 (A1-A7, A9-A12, A15, A16, A20), those on `lane/import` by S1505 (A8, A13, A14, A19, and A11's cut row as BL-1514). **Where this text differs from a board, the text wins** (PROCESS.md §3, the board check; each difference is marked **[board change]**). `review:L-workspaces/<file>` cites the design's working files (drafts, reviews, owner input, the joint read), kept in the owner's private review archive. The history of the drafts follows. Draft 5 (2026-12-19): the technical re-read of draft 4 (IMP-0124; review:L-workspaces/tech-reread-draft4, T1-T29) and
  the owner's answers on it (Q-A..Q-C; review:L-workspaces/owner-input, last section) applied; each finding's and answer's fate and
  place: review:L-workspaces/draft5-applied; draft 4 kept as review:L-workspaces/before-draft5. review:L-workspaces/joint-read fixed in place for the
  re-read (its draft-4 form kept as review:L-workspaces/joint-read.before-reread). Code read on `next` at 6be97f47 and `lane/import`
  at 310e1e88, read only. Draft 4 (2026-12-18): both
  reviews of draft 3 and the owner's answers on them applied (review:L-workspaces/draft4-applied; draft 3 kept as
  review:L-workspaces/before-draft4, draft 2 as review:L-workspaces/before-draft3, draft 1 as
  review:L-workspaces/before-draft2). Mock-up 2 ([`assets/L-workspaces/mockup.html`](assets/L-workspaces/mockup.html)) is **accepted** ("looks good"); where a draft
  changes what a board shows, the change is marked **[board change]** and listed in its review:L-workspaces/draftN-applied. Docs only.
- **Owner's answers on the re-read of draft 4 (binding; review:L-workspaces/owner-input, 2026-12-19):** Q-A "As written + Forget
  (Rec.)" (INV-25 as review:L-workspaces/joint-read A6, and Forget also removes the workspace's secrets file, its dialog saying "Its
  saved passwords on this computer are removed."); Q-B "Own files + popular pkgs (Rec.)" (BL-0202 stays here: copy a
  ledger's own plugin files, WS4b; a new row BL-1071 bundles common plugin packages, WS12; INV-03 keeps no new
  exception); Q-C "Restore both (Rec.)" (INV-26's corpus test keeps "after a v0.4 session" and gains a copy killed
  mid-copy). Q-D (headless plugin execution) was not asked: WS0b's security red team rates it, the owner only if High.
  Orchestrator, on the reviewer's two questions: "Nothing was written." only for a job still queued (T1); a queued or
  running create or copy blocks a switch, never dropped by its quiesce.
- **Owner's answers on the reviews of draft 3 (binding; review:L-workspaces/owner-input, 2026-12-18):** D1/T1 headless paths
  "Allow with the token (Recommended)"; D2 starter currency locks "No currency locks (Recommended)"; T18 own plugins
  "State the limit (Recommended)" (superseded 2026-12-19 by Q-B: own plugins are copied); Q2 path check timing "Only on the button (Recommended)"; D6 documents folder "Keep
  the ledger's own (Recommended)"; D19 starter list "Show the list (Recommended)". Orchestrator's conforming calls:
  D4/Q1 refuse copying a ledger already inside a workspace; every other finding applied as the reviews' fixes. Where
  each lands: "Reviews of draft 3" at the end.
- **Owner's review of mock-up 1 and the owner on mock-up 2 (binding; 2026-12-18):** no version numbers in any UI
  label; "Open an existing workspace…"; "Moving from an older version of Finzytrack? Read the guide"; Welcome says
  "Each ledger gets its own workspace."; no file browser of our own; Board 3 "Suggest + confirm unknown
  (Recommended)"; Board 5's refusal reworded; the list opens below the workspace button; Board 7 "Copy settings too
  (Recommended)"; one workspace folder with the settings folder and documents inside it; mock-up 2: "Path field now,
  picker later" (desktop app = the system dialog; browser and headless mode = a path field checked by the server, for
  Workspaces, Import and attachments alike; the server-side picker a backlog row, BL-1070).
- **Owner's answers on draft 1 (binding; 2026-12-17):** Q1 "Copy it in (Recommended)"; Q2 "Doc only"; F1 "Doc only,
  as picked"; Q6 "Cut both (Recommended)"; the proposed cuts and defaults "Accept all (Recommended)".
- **Owner's direction (binding; 2026-12-17):** "We want it to be minimal and functional and pleasant UX. Let's not go
  off and create esoteric or rarely used features.." and "If you can find a way where users can follow a doc and do
  it, don't bother writing code for it". Moving from 0.2/0.3 is a docs page; cut as rare CAP-WS-MULTI-ROOT-COPY,
  CAP-WS-SHARED-CONFIG, CAP-DATA-SEED-REFRESH and the 30-currency picker; `import.rules.propose_copy_from_v03` "Cut
  it, doc only (Recommended)" (2026-12-17); the demo "Keep the demo (Recommended)".
- **Capabilities:** the 26 rows with milestone `L-Workspaces` (each one's fate in B.9) and CAP-LEGACY-ADOPT.
- **ADRs and invariants relied on:** ADR-0017 (the folder is the workspace; amended 2026-12-03; amended again by this
  design, B.9), ADR-0019, ADR-0020 and ADR-0062 (legacy copy only; one instance; both amended by Q2, B.9), ADR-0021
  (secrets per workspace; amended 2026-12-17 on `lane/import`), ADR-0022 (the demo; amended, B.9), ADR-0040 (security;
  its "Headless LAN mode" line amended, B.9; its trust prompt is not in v0.4.0, amendment of 2026-10-29), ADR-0063,
  ADR-0014, ADR-0052 (the currency is a ledger fact), ADR-0072, ADR-0073, ADR-0075 (keys); INV-03 (unchanged, no new
  exception: Q-B), INV-17, INV-25 (amended), INV-26 (narrowed), INV-27, INV-28, INV-29, INV-30, INV-31, INV-32,
  INV-33.
- **Conventions:** written against `specs/conventions.md`. Named departures: §4, the lifecycle operations' verbs
  (`rename`, `forget`, `open_folder`, `create`, `copy_in`, `make_test_copy`, `open_demo`: they act on the app's list
  and make folders, not staged state; B.2); §5, ⌥N inside the workspace list means Add a workspace… in the list's own
  scope (ADR-0075), and the ⌥F and Shift+F10 rows gain this design's places (review:L-workspaces/joint-read lists the rows). §1: no
  tool is named on a screen (D20). The currency suggestions follow MR2-12 (they filter by "contains"). **One wording
  per idea, shared with the AI Assistant design** (T23; review:L-workspaces/joint-read A9 adds each to §1): the computer the app runs
  on, a file saved by a newer Finzytrack, "Settings → AI Assistant", and ⌥F in a browser.
- **Neighbour designs:** A-email-import (on `lane/import`: the secret store EM0, "Enter it…"; the Passwords rows are
  this design's, its joint read L3), A-import (rules folder; IC9 cut; Choose files in a browser), A-transactions
  (Attach file…'s path field, R2-D29), shared-layer §4.3 (the path port), B-dashboards-core (BC19 cut), A-accounts
  (where Start new lands), the Settings and AI Assistant design ([`L-assistant.md`](L-assistant.md):
  Settings' frame and its sections, Settings → Currencies, `.finzytrack/categories.yaml`, the chat across a switch;
  T9-T13, T28), the switch screens (built, S0195-S0202). Seams: review:L-workspaces/joint-read.
- **v0.3 evidence:** [`L-workspaces-v03-inventory.md`](L-workspaces-v03-inventory.md) beside this file (cited "V n").

---

## Part A: what the user can do, and how

### A.1 The idea in one sentence
A workspace is one set of books in one folder: your ledger files, their documents, and a hidden `.finzytrack/`
folder with that ledger's rules, dashboards, and themes. Finzytrack keeps a short list of them and has one open at a
time. Each ledger gets its own workspace.

**What is where** (ADR-0017):
```
~/Documents/Finzytrack/Household/     the workspace folder
  main.beancount, other ledger files  at the top
  documents/                          inside it (unless the ledger's option "documents" names another folder)
  .finzytrack/                        hidden, inside it: rules/, categories.yaml, dashboards/, dashboard-themes/, settings.yaml, workspace.json
```
(`categories.yaml` is the AI Assistant design's Settings → Categories; T9.)
Passwords are the one thing kept elsewhere: in the app's own folder on the computer Finzytrack runs on
(`app/secrets/<key>.env`, A-email-import B.2), so copying or syncing the workspace folder never copies them.

**What a new workspace's settings folder starts with** (D23): only `workspace.json`. The dashboards, themes and
example import rules that come with Finzytrack are read from the app's own content packs, not copied in (CAP-DATA-SEED,
ADR-0019): they show in Dashboards and in Import's rule list as shipped items, and a copy lands in `.finzytrack/` only
when you save a change to one.

### A.2 Jobs
1. **First run:** open my existing ledger, start a new one, or look around in a demo (CAP-SETUP-WIZARD,
   CAP-SETUP-EXISTING, CAP-SETUP-FRESH, CAP-SETUP-CURRENCY, CAP-WS-DEMO).
2. **Switch** between my workspaces from the workspace button (⌘O) (CAP-WS-SWITCH, built).
3. **Add** a workspace later: another ledger, a new one, the demo, or an existing workspace from elsewhere
   (another computer, a backup, after Forget) (CAP-WS-CREATE, CAP-WS-REGISTRY).
4. **Rename** a workspace and **forget** one I no longer use; forgetting never touches its files (CAP-WS-REGISTRY,
   INV-25).
5. **See** where a workspace lives: its folder, its settings folder, its documents; open them in Finder or Explorer
   in the desktop app, or copy their paths in a browser (CAP-WS-SETTINGS, CAP-DOC-LOCATION).
6. **Enter the passwords** this workspace needs on this computer, and remove unused ones (CAP-WS-SECRETS).
7. **Make a test copy** to try something without touching my real books (CAP-WS-TEST-COPY).
8. **Get back on track** when a workspace's folder is missing: Retry, Stay, Forget (CAP-WS-UNAVAILABLE, mostly
   built).
9. **Move from an older Finzytrack** (0.2 or 0.3) by following one docs page (CAP-LEGACY-ADOPT, now a doc).

### A.3 What changes from 0.2/0.3, in plain words
- 0.2/0.3 had one settings folder for every ledger and switched ledgers by typing a path (V3). Now each ledger is
  its own workspace with its own rules and dashboards, and you switch by name.
- 0.2/0.3 used an existing ledger in place (V2). Now Finzytrack copies it into a new folder and works on the copy;
  your original file is only read (ADR-0072; owner on Q1: "Copy it in (Recommended)").
- The wizard's four steps (V2) become one screen. The AI step moves to Settings → AI Assistant (T23). The 30-currency list becomes
  a field where you type the code, with known ISO codes suggested (owner's Board 3 pick).
- A new ledger's accounts accept any currency; only the main currency is set (D2, owner: "No currency locks"). 0.2
  locked all 34 accounts to the one currency, so a bill in another currency was an error.
- A missing ledger is never created (V3's silent create is gone, INV-29).

### A.4 Screens and flows
Every screen is short: a title, one line at most, the choices. A choice that cannot work yet is a disabled button
with its reason on focus or click, never a "nothing yet" sentence. Nothing appears by hover only. **No version
number in any label** (owner, 2026-12-18). **No tool is named on a screen** (conventions §1; D20): "a ledger file",
not "a Beancount ledger". A choice ends in "…" when it opens a dialog that asks for more (as Rename… and Forget…); Try
the demo does not. **Every refusal says what to do next** and, when nothing was written, says so: "Not copied.
Nothing was written." (D7; the outcome is exact, PROCESS.md class (a)). It is said only when it is known: for a
refusal before the job starts and for a job cancelled while still queued; a job that started and was stopped says
what the built text says (T1).

**Choosing a file or folder** (owner, 2026-12-18: "Path field now, picker later"):
- **Desktop app:** Choose… (⌥F) opens the system's own file or folder dialog. Open your ledger… and Open an existing
  workspace… open it at once, before their dialog (D11, below). **In a browser ⌥F focuses the path field** (a single rule
  for ⌥F everywhere, T23; conventions §5 as amended).
- **In a browser** (the dev launcher, or headless mode on a server with the browser on another computer): the field
  is a typed or pasted path, with the help line "The full path of the file on the computer Finzytrack runs on." (for
  a folder: "…of the folder…"), as Transactions' Attach file… (A-transactions R2-D29) and Import's Choose files…
  (joint read). `~` means the home folder of the account Finzytrack runs as. There is no Choose…: a browser cannot
  give a path, and there is no file browser of our own (below).
- **The server checks a path only when you press the dialog's button** (owner on Review Q2: "Only on the button
  (Recommended)"; no check as you leave the field, which on a server would let a caller probe which files exist).
  A refusal names the field and the place: "This folder does not exist on the computer Finzytrack runs on." (in the
  desktop app, "…does not exist."), with focus in that field.
- **In headless mode** a path is accepted only from a browser that holds the server's access token (owner, D1/T1:
  "Allow with the token (Recommended)"; ADR-0040 as amended, B.9). Without it no request reaches Finzytrack at all.
- **Why no file browser of our own** (owner's Board 2 question): 0.2/0.3 drew one because it ran in a browser; the
  desktop app's dialog gives the real path and already handles iCloud and OneDrive folders, network drives,
  permissions and the OS's shortcuts; our own would need a route that lists any folder on the disk (a new security
  surface). A server-side picker for headless mode is a backlog row, BL-1070 (owner: "picker later").
- **Show in Finder / Open in a browser** (D1, T11): where the desktop app shows Show in Finder (Explorer, Files), Open
  settings folder or Open, a browser shows the full path as selectable text with **Copy path**. **[board change: the
  browser states of boards 6 and 8, not drawn]** A browser copies only over HTTPS or from `localhost` (a secure
  context); on a plain-HTTP address the path stays selectable and Copy path is disabled with "Copying needs a secure
  connection. Select the path and copy it." (T29).

#### Screen 1. First run (Welcome)
Shown when no workspace is open and none is waiting to open (`NO_WORKSPACE`), and after the last workspace in the
list was forgotten.

```
Welcome to Finzytrack
Each ledger gets its own workspace.

[ Open your ledger…        ]   Work on a copy of a ledger file you have.
[ Start a new ledger…      ]   Begin with common accounts in your currency.
[ Try the demo             ]   Look around with made-up data.

Open an existing workspace…      Moving from an older version of Finzytrack? Read the guide ↗
```
- The three choices are one list: ↑ ↓ move, Enter picks, focus starts on the first. Tab reaches the two links.
- "Work on a copy of a ledger file you have." (D20: the screen names no tool) **[board change: board 1's line read
  "…a Beancount ledger you have."]**
- "Read the guide" opens the migration page (A.6) in the browser.
- **Focus returns** to the choice you came from after a dialog is cancelled, a system dialog is cancelled, or a
  refusal sends you back (D10).
- **Settings with no workspace open** (T28): ⌘, opens Settings with its this-computer sections only (AI Assistant, AI
  apps, Backups and logs, About), so the AI setup that left the wizard is reachable before the first workspace; the
  workspace's sections appear once one is open (the AI Assistant design's line, review:L-workspaces/joint-read A18).

#### Screen 2. Open your ledger… (a dialog)
```
Open your ledger
Ledger file   [ ~/Finances/main.beancount           ] [Choose… ⌥F]
Name          [ for example Household               ]
Keep it in    [ ~/Documents/Finzytrack/Finances     ] [Choose…]
Copies main.beancount, the files it includes and its documents. The original is only read.
                                                      [Cancel] [Copy and open ⌘↵]
```
- **Desktop fast path** (D11): choosing Open your ledger… opens the system's file dialog at once; once a file is
  chosen, this dialog appears with it filled and focus on Name. Cancelling the system dialog returns to Welcome (or Add
  a workspace) with focus on Open your ledger…. In a browser the dialog opens first, focus on Ledger file.
- Name starts empty (placeholder "for example Household"; a folder name such as "ledgers" makes a poor name). Copy
  and open stays disabled until Ledger file and Name are filled; its reason on focus or click names the first empty
  field: "Choose a ledger file first." (in a browser, "Type the ledger file's path first.") or "Type a name first."
  (D21, T25).
- **Keep it in** defaults to `<default parent>/<Name>` and follows the name until you change it. The default parent
  is the OS's Documents folder plus `Finzytrack`, else `~/Finzytrack`, on the computer Finzytrack runs on (B.2,
  `new_workspace_parent`). The folder's name is the Name with each of `/ \ : * ? " < > |` changed to `-` and trailing
  dots and spaces dropped; a Windows device name (CON, NUL, COM1, …) gets " books" added (D8, T24). A Name that leaves
  no folder name ("." or "..", or only dots and spaces) is refused: "Use a name with a letter or digit." (re-read
  T24). **When the
  default folder is already taken** (you did not change Keep it in), Finzytrack uses the next free one, `Finances 2`,
  `Finances 3`, …, and the toast says where (D8; checked when you press the button, owner on Review Q2).
- **While it works:** the button becomes "Copying…" with a progress line from the job ("Checking the copy…"). The
  dialog stays open until the copy ends: Finzytrack does not switch workspaces while a copy runs (T7, B.4).
  **Cancel** (T4; re-read T1): "Cancel stops it; if it was nearly done, it finishes." Its outcomes: the job had not
  started (still queued), "Not copied. Nothing was written."; it had started, "Not copied. The folder <folder> may hold
  an unfinished copy. Check it before you delete anything." (the built `copy_text.cancelled_text`: a Cancel ends the
  job's engine, so nothing listed the folder, and files are written before the commit point); the copy was already
  complete (read from the folder after the stop), it ends as Done. **[board change: board 2's "While it copies" note
  read "Cancel stops it and leaves nothing behind"]**
- **Done:** the window opens the new workspace through the usual opening screens and lands on Dashboards, the switch's
  usual first page (D12); toast "Copied Finances." When the copy moved a documents folder or files from outside the
  ledger's folder (D6, below), the toast says it in one more line: "Its documents are now in documents/ inside the
  workspace." (or "…files from outside its folder are now in outside/.").
- **Copied, but did not open** (T5): "Copied to <folder>. It did not open: <why>. Open it with Open an existing
  workspace…". If Finzytrack cannot tell how the copy ended (it stopped): "Finzytrack cannot tell whether the copy
  finished. Look in <folder>, then use Open an existing workspace… if it is there." If the dialog was closed meanwhile
  (a reload), the window asks the server for its running jobs (`workspaces.jobs`, B.2; re-read T5) and shows the
  copy's progress as a toast; its end is a toast "Copied Finances." with **Open**, never an automatic switch (T6).
  After Finzytrack itself restarted, the job is gone with it; the folder holds what the copy left, and the toast is
  not shown (stated, B.8).
- **The documents folder** (D6, owner: "Keep the ledger's own (Recommended)"; re-read T19): a folder inside the
  ledger's own folder is copied to the same place; its line is kept as written when it is relative, and an absolute
  path to it is made relative in place (the folder is not moved). A folder outside the ledger's folder is copied to
  `documents/` inside the workspace, and the line is changed to match (the built copy's layout,
  `core/copy_layout.py` `_new_documents`; ADR-0017 amended, B.9).
- **Refused:** one line under the fields, focus on the field to fix (D7: each names its cause and the next step):
  - "Not copied. Your ledger changed while Finzytrack was copying it. If the old Finzytrack app is open, quit it,
    then try again." (`source_changed`; the only in-app pointer to the old app under Q2 "Doc only"). The built
    `copy_text.CHANGED` reads "Your ledger changed while Finzytrack was copying it. Try again."; WS4 changes it
    (re-read T18).
  - "This folder is not empty. Choose an empty folder or a new name." (the built `create_text.NOT_EMPTY`, re-read
    T18).
  - "Not copied. The copy did not load the same as your ledger (first at <file>, line <n>)." (the built
    `copy_text._differs`, which names where; re-read T18).
  - **A ledger with plugins of its own** (owner, Q-B: "Own files + popular pkgs (Rec.)"): copied like its other
    files. Finzytrack copies the plugin's own Python files (beside the ledger, in its folder) into the new folder at
    the same place, so the copy loads the same (WS4b, BL-0202). A ledger that uses a plugin package
    Finzytrack does not include (neither Beancount's own, nor one of the bundled packages, BL-1071, nor the
    ledger's own files) is refused naming it: "Not copied. Your ledger uses the plugin <plugin>, which Finzytrack does
    not include." (WS4b changes the built `plugin_modules` text to this). Beancount itself does not load such a ledger
    without that package, so INV-03 holds ("Where Beancount itself refuses something, say so").
  - **A link to elsewhere** (re-read T22): "This file is a link to a file in another folder. Choose the file itself."
    (§4.3's `link_out`).
  - **A ledger already inside a workspace** (D4, Q1): "This ledger is in the workspace Household. Open it from your
    list, or make a test copy of it." For one inside a workspace folder that is not in the list: "This ledger is in
    a workspace folder. Use Open an existing workspace… instead." with that button, the folder filled in.
  - **macOS privacy** (T20): when macOS has not let Finzytrack read Documents, Desktop or Downloads: "macOS did not
    let Finzytrack read this folder. Allow it in System Settings → Privacy & Security → Files and Folders, then try
    again."
  - The fields keep what you typed.

#### Screen 3. Start a new ledger… (a dialog)
```
Start a new ledger
Name       [ for example Household         ]
Currency   [ EU|  ]   the code your accounts use, for example USD, EUR, INR
           ┌ EUR ┐     known codes containing what you typed
Keep it in [ ~/Documents/Finzytrack/Household ] [Choose…]
Creates main.beancount with 34 common accounts in EUR ▸
                                                      [Cancel] [Create ⌘↵]
```
- Name as Screen 2 (placeholder, the folder rule, the free folder at the button); focus starts on Name (D10). Create
  stays disabled until Name and Currency are filled; its reason names the first empty field ("Type a name first." /
  "Type a currency first."; T25).
- **Currency** is required and turned to capitals as you type (D9; "eur" shows "EUR"). As you type, the field
  suggests known ISO 4217 codes that contain what you typed, those starting with it first, at most six (conventions
  MR2-12, D9; **[board change: board 3's note read "known codes starting with what you typed"]**). ↑ ↓ move into the
  list; Enter takes the highlighted code; Tab takes it only if you moved to it with ↑ ↓, otherwise Tab leaves the
  field with what you typed (D9); Esc closes the list. Typing any other code is allowed (owner's Board 3 pick).
- The known codes: ISO 4217 List One (the kernel's `ISO_4217_CODES`) less the four codes withdrawn since 2021 (CUC,
  HRK, SLL, ZWL: still accepted, never suggested) and less the codes ISO gives no minor unit at all (metals and
  accounting units: XAU, XDR, XTS, …); zero-decimal currencies (JPY, KRW, ISK, CLP) stay (D9, T22).
- It is checked as you leave the field against the ledger's own rule for a currency ("Use capital letters, digits and
  ' . _ -, starting with a letter."). This is a check of what you typed, not of any file.
- **An unknown code asks once**, when you press Create: "USP is not a known currency code. Use it anyway?" with
  [Change it ↵] (focused; Enter or Esc returns to the field) and [Use USP].
- **"34 common accounts in EUR ▸"** (D19, owner: "Show the list (Recommended)"): ▸ (Enter or Space on it, or a click)
  opens the list of the 34 account names in place, ▾ closes it. **[board change: board 3's line read "Creates
  main.beancount with common accounts in EUR."]**
- **The accounts take any currency** (D2, owner: "No currency locks (Recommended)"): they are opened with no
  currency list, and the currency you chose becomes the ledger's main currency (`option "operating_currency"`).
- **Fixing it later** (re-read T10): Settings → Currencies (the AI Assistant design's section, "Money currencies":
  its first code is the main currency) writes the ledger's `option "operating_currency"` line through a plan, with
  Undo. Until that section is built, change the code on that one line of `main.beancount` by hand, then ⌘R (D2: one
  line, since no account names a currency). Just after creating, Forget and starting again is as quick. The quick
  start shows the section and the hand edit.
- **Refused** (D7): "This folder is not empty. Choose an empty folder or a new name." (the built text, T18);
  "Finzytrack cannot write in this folder. Choose another place."; "Type a name first."; a refusal before the job
  starts adds "Not created. Nothing was written."; a job that stopped says the built `create_text` words (what it left
  in the folder). While it works and Cancel: as Screen 2 ("Creating…"; T4; re-read T1: "Nothing was written." only
  for a job still queued).
- **Done:** the switch opens it on **Accounts**, so you see the starter accounts first (as 0.2's "Go to Accounts",
  V2); toast "Created Household." (D12). What to do next (give each account its starting balance) is in the quick
  start, not a screen of its own (D12; the Accounts page's own hint is A-accounts', review:L-workspaces/joint-read).

#### Screen 4. Try the demo
No dialog. The demo opens (made first if needed, takes a few seconds); its name is "Example household" and the
workspace button shows the "Demo" badge beside it. After an app update, the next open of the demo, from Try the demo,
the list or at start, replaces it with the new version and says once: **"The demo was updated. Any changes you made
to it were replaced."** (D13; Q5: no previous copy; ADR-0022 amended, B.9). **[board change: board 4's notice line,
wording only]**
- When the demo is already open, Try the demo (in Add a workspace) does nothing but close the dialog (T14).
- After the demo was forgotten, Try the demo adds it back to the list and opens it: its folder is still at the app's
  demo path (Forget never removes a folder), so Finzytrack opens that folder, replacing it first when it is of an
  older build (D18; re-read T7). Only when no demo folder is there is it made anew.
- Pressing Try the demo again while the demo is being made changes nothing: the one demo job runs on (re-read T7).
- **Cannot be made** (D7): "The demo could not be made: <why>. Your workspaces are not affected." with Back.

#### Screen 5. Open an existing workspace… (a dialog)
For a workspace folder that is not in your list: from another computer, a backup, a synced folder, or after Forget.
```
Open an existing workspace
Workspace folder [ ~/Dropbox/Household ] [Choose… ⌥F]   (the system's folder dialog)
                                                      [Cancel] [Open ⌘↵]
```
- Desktop fast path (D11): the system's folder dialog opens at once; Open then runs without a second step.
- A folder already in the list opens that workspace (T23).
- Refused, in plain words: "This folder is not a Finzytrack workspace. To use a ledger, use Open your ledger…
  instead." / "This is a copy of Household, which is already in your list. Open Household from the list instead."
  (owner's wording). Forget is on each row's ⋯ in the list (Screen 6) and on the screen of a workspace that cannot
  open (Screen 9).

#### Screen 6. The workspace button and its list (⌘O) (built; small additions)
The button at the top of the sidebar shows the open workspace's name, with a "Demo" or "Test copy" badge when it is
one. Its list (built in S0196) opens as a popover anchored just below the button, aligned to its left edge
(`WorkspaceMenu.vue`). Its width is 26 rem or the window's width less 2 rem, whichever is smaller (D17, EP-31). It
shows each workspace with its folder and, only when it cannot open, "Unavailable" (D22: "Available" is dropped);
the demo's row shows "Made-up data" in place of its path (D22). **[board change: board 6's rows drop "Available" and
the demo's path]** Enter opens one; typing a name's first letters moves to it (type-ahead, D22).
Additions:
- **Each row's ⋯** (Shift+F10, or click the row's ⋯): the items per kind (D18):

  | Row | Items |
  |---|---|
  | a workspace | Rename…, Show in Finder (Explorer, Files), Forget… |
  | the open one | Rename…, Show in Finder (no Forget, owner 2026-12-03) |
  | a test copy | as a workspace |
  | the demo | Show in Finder, Forget… (its name is the app's; no Rename) |
  | unavailable | Rename…, Show in Finder disabled ("Its folder is missing."), Forget… |

  In a browser, Show in Finder is Copy path (A.4). The menu opens to the right of the list beside its row; where the
  window has no room, below its row (D17).
- **Below the rows:** "Add a workspace… ⌥N" (Screen 1's choices in a dialog) and "Make a test copy of Household…",
  which is not offered when the open workspace is the demo or a test copy (make it from the real workspace; D18).
- The "Pinned" and "Recent" tags go; rows are ordered by last opened.
- The list's heading line shows its keys on the right: "↵ open · ⇧F10 more".

**Rename…:** a small dialog, "Name [Household]", the line "The name is kept on this computer." (re-read T11) and
Rename ⌘↵ (disabled while Name is empty); toast "Renamed to Household.". Another computer shows the folder's name.

**Forget…:** "Forget Old books? It leaves your list. Its folder and files stay as they are. Its saved passwords on
this computer are removed." [Cancel] [Forget], Forget drawn as an outline button, not red: nothing in the folder is
deleted (D20, conventions §2). The last sentence (owner, Q-A: "As written + Forget (Rec.)"; re-read T15) is shown
only when the workspace has saved passwords; Forget removes its secrets file `app/secrets/<key>.env` (INV-25 as
amended), since opening the folder again later gives it a new key and those passwords could no longer be seen or
removed. Toast "Forgot Old books.". Its tables' column settings in this browser are cleared too (not said in the
dialog, D21; in a browser on another computer, only that browser's, T29).

**When the list was saved by a newer Finzytrack** (D7, INV-17): Rename… and Forget… are disabled with "This list was
saved by a newer version of Finzytrack. Update Finzytrack to change it." (one wording with the AI Assistant design's
newer settings file, T23; conventions §1 as amended).

#### Screen 7. Make a test copy of Household… (a dialog)
```
Make a test copy
Name       [ Household (test copy)                ]
Keep it in [ ~/Documents/Finzytrack/Household (test copy) ] [Choose…]
Copies the ledger, documents, rules, categories, dashboards, and themes, but not passwords.
Changes in the test copy never reach Household.
                                                      [Cancel] [Make test copy ⌘↵]
```
- Name defaults to "Household (test copy)"; when that folder is taken, "Household (test copy 2)" (D8).
- Copies the ledger, its documents and these parts of the settings folder: `rules/`, `categories.yaml`,
  `dashboards/`, `dashboard-themes/`, `settings.yaml` (T12; re-read T9 added `categories.yaml`, the AI Assistant
  design's; **every design that adds a file to `.finzytrack/` adds it to this list**, ADR-0017 as amended; anything
  else there, such as `.DS_Store`, is skipped and the toast says "Skipped 2 other files in the settings folder.").
  **[board change: board 7's line gains "categories"]** `workspace.json` is written new. Passwords are not in the folder,
  so they are not copied: a rule that needs one says "Password needed on this computer. Enter it…" in the test copy,
  and Settings → Workspace lists it as Needed.
- The test copy is of the workspace open when you opened this dialog; if another one is open by the time you press
  the button, it is refused: "Household is no longer open. Open it, then try again." (T3).
- Keep it in may not be inside Household's own folder: "Choose a place outside Household's folder." (Review Q5,
  ADR-0017: one workspace per folder.)
- While it works, Cancel, outcomes: as Screen 2 (T4, T5). Then it opens, badge "Test copy". Forget it when done;
  deleting its folder is yours to do.

#### Screen 8. Settings → Workspace (the first section of Settings)
```
Workspace
Name                          Household                              [Rename…]
Workspace folder              ~/Documents/Finzytrack/Household       [Show in Finder]
Settings folder (inside it)   rules, categories, dashboards, themes  [Open settings folder]
Documents (inside it)         documents                              [Open]
Test copy of                  Household                              (only on a test copy)

Passwords on this computer
mail.kaveri.example · alex    Needed by 2 rules        [Enter…]
mail.tidewater.example · alex Saved · used by 1 rule   [Change…] [Remove]
imap.oldbank.example · alex   Saved · no rule uses it  [Remove]
```
- One folder holds everything: the rows say "(inside it)". When the ledger's `option "documents"` names a folder
  outside, the Documents row shows its path and drops "(inside it)".
- "Open settings folder" opens the hidden `.finzytrack/` folder itself, so you can copy rule and dashboard files in
  without showing hidden files (the migration page relies on it).
- In a browser (D1, T11): each folder row shows its full path with **Copy path** in place of the three Open buttons.
  **[board change: board 8's browser state, not drawn]**
- Documents is shown with Open, not changed here (Q4): it follows the ledger's `option "documents"`. A documents
  folder outside the workspace folder is shown in Finder (selected), never opened (T19).
- Passwords: one row per mailbox sign-in (ADR-0021 amendment of 2026-12-17). Needed rows first. Enter… and Change…
  open what Import's "Enter it…" opens: a rule's settings dialog (A-email-import Flow 6, EM10) at its Password field,
  whose button is **Save rule ⌘↵**; it stores the password under the mailbox sign-in first, then saves the rule
  (A-email-import has no "Save password" button; corrected at the commit, S1026). The password is kept per sign-in,
  so it serves every rule on that sign-in; which rule's dialog opens when several use it is WS9's to settle with
  EM10. **[board change: board 8's "Password for …" dialog with Save ⌘↵]** Remove asks
  "Remove the password for alex at mail.tidewater.example? Fetching email from this mailbox will ask for it again."
  (D21, the board's words). The section is left out when no rule needs a password and none is saved.
- This section is ADR-0021's Connect card: on another computer, after a copy or in a test copy, the Needed rows are
  what to enter. No separate notice: Import's Email tab already says "Password needed on this computer. Enter it…"
  where you fetch.
- "Passwords on this computer": in headless mode the passwords are kept on the server, and the heading reads
  "Passwords on the computer Finzytrack runs on" (T26; re-read T23: the one phrase for the host, conventions §1 as
  amended, replacing "the Finzytrack computer").
- **Its scopes** (re-read T11; a named departure from the AI Assistant design's "each section has one scope", D5):
  this section mixes the workspace's own facts (its folders) with two this-computer facts (its name, kept in this
  computer's list; its passwords). It has no section Save: every row acts at once through its own dialog (Rename…,
  Enter…, Change…, Remove), and each this-computer part says so ("Passwords on this computer"; Rename's dialog "The
  name is kept on this computer."). Settings' list labels the section "this workspace and this computer". Why not
  split it: the person looks for a workspace's passwords with the workspace (ADR-0021's Connect card), and none of
  its rows waits for a Save.

#### Screen 9. A workspace that cannot open (built; one addition)
The built screens (S0195) say why, with Retry, Stay in <previous> or Back, and Open another workspace. **Added:**
Forget (for a workspace whose folder is missing; the same confirmation as Screen 6). Locate stays deferred
(ADR-0072): for a folder you moved, Forget it, then "Open an existing workspace…" at its new place. **Changed:** the
built next step for `folder_missing` becomes "If you moved it, forget it here and open the folder at its new place."
and for `not_a_folder` and `not_a_workspace` (built: "Choose the folder of your workspace.", which no screen offers)
"Forget it here, then open the right folder with Open an existing workspace…" (`boot/text.py`
`unavailable_next_step`, in WS6; re-read T21).

### A.5 Keyboard map and focus (INV-33)
| Keys | Where | What |
|---|---|---|
| ↑ ↓ · Enter | Welcome; Add a workspace | move between the three choices · pick |
| ↑ ↓ · Enter · Tab (after ↑ ↓) · Esc | Currency's suggestions | move · take one · take the one moved to · close the list |
| Enter · Space | "34 common accounts ▸" | open or close the list of accounts |
| ⌘O | everywhere (built) | the workspace list |
| ↑ ↓ Home End · Enter · letters · Esc | the list (built; letters new) | move · open · go to a name · close |
| Shift+F10 | a row of the list | the row's ⋯ |
| ⌥N | inside the list (its own scope, ADR-0075) | Add a workspace… |
| ⌥F | Open your ledger, Open an existing workspace | Choose… (desktop app); focus the path field (browser; T23) |
| ⌘↵ · Esc | every dialog | the dialog's act · cancel |
| Tab | everywhere | every button above, in reading order |

**Where focus goes** (D10):
| After | Focus |
|---|---|
| a dialog opens | Open your ledger: Name (desktop, file chosen) or Ledger file (browser); Start a new ledger: Name; Open an existing workspace: Open (desktop, folder chosen) or Workspace folder (browser); Make a test copy: Name; Rename: Name, selected |
| a system dialog is cancelled | the choice that opened it (Welcome, Add a workspace) |
| a refusal | the field it names; with no field, the dialog's first field |
| `source_changed` | the dialog's button (try again needs no edit) |
| Rename or Forget from a row | back on the list: the renamed row; after Forget the next row, or the previous when it was the last |
| Rename from Settings | the Rename… button |
| Cancel in Add a workspace → Open your ledger | the Open your ledger… choice in Add a workspace |
| Welcome after a refusal sent you back | the choice you used |

### A.6 The migration page: "Moving from an older version of Finzytrack" (docs, `v0.4` branch)
Each step is one short paragraph; paths per OS in a small table. Its first line says "These steps are for Finzytrack
0.2 and 0.3." One line under it: "Finzytrack on a server (headless)? Copy the old files to the server first (scp or
your host's file manager), then type their paths where these steps say Choose." (D1).

**What comes across, and how**
| What | How |
|---|---|
| Your ledger, its included files, its documents | Finzytrack copies them (step 3) |
| Dashboards and themes you made or changed | you copy the files (step 4) |
| CSV, Excel and email import rules | you copy the files (step 5) |
| Email passwords and user names, AI key | you type them once (steps 6, 7) |
| Other settings | you set them again (step 8) |
| Backups, logs, the demo, OFX account mappings | stay behind |
| A plugin of your own (Python files beside the ledger) | Finzytrack copies them with the ledger (step 3; Q-B) |
| A plugin package you installed (for example one of Fava's) | works if Finzytrack includes it (the docs list which); otherwise the copy names it and stops (Q-B) |

Your old Finzytrack keeps working, and nothing in its folder changes.

1. **Quit the old Finzytrack first.** Keep it closed until the copy in step 3 is done. If it saves while Finzytrack
   copies, the copy stops and says "Your ledger changed while Finzytrack was copying it."; quit the old app and try
   again.
2. **Find your old data folder.** macOS `~/Library/Application Support/Finzytrack/`, Linux
   `~/.local/share/Finzytrack/`, Windows `%LOCALAPPDATA%\Finzytrack\`. Your ledger is the file named on the
   `ledger_file:` line of `config/config.yaml`; if you never changed it, that is `data/ledgers/one.beancount`.
3. **Copy your ledger in.** Open the new Finzytrack and choose **Open your ledger…**. In the file dialog, reach the
   old folder: on macOS press ⌘⇧G and paste `~/Library/Application Support/Finzytrack/data/ledgers/`; on Windows paste
   `%LOCALAPPDATA%\Finzytrack\` into the dialog's address bar (D15). Choose the ledger file (with several files, the
   main one). Choose a name and where to keep it: **any folder outside the old Finzytrack data folder of step 2; the
   suggested Documents/Finzytrack is fine** (D3; owner F1). Press **Copy and open**. Had several ledgers? Repeat for
   each: workspace button → **Add a workspace…** → Open your ledger…. A plugin's own Python files come along; a plugin
   package Finzytrack does not include stops the copy, and the message names it.
4. **Bring your dashboards.** Settings → Workspace → **Open settings folder**. Make a folder named `dashboards` there
   if there is none. Copy the `.json` files from the old `config/recipes/dashboards/` into it. Themes: old
   `config/dashboard-themes/` → `dashboard-themes`. Press ⌘R on Dashboards.
5. **Bring your import rules.** In the same settings folder, make a folder `rules`: copy the old `config/csv_rules/`
   and `config/xls_rules/` files into it (rename one if two share a name). Email rules: old `config/email_rules/` →
   `rules/email/`; both `.yaml` and `.yml` are read (D5). In each email rule: where `username:` reads `${…}`, replace
   it with the user name itself (the value of that name in the old `config/.env`); where `password:` holds the
   password itself, replace it with `${IMAP_PASSWORD}` (Finzytrack refuses a rule with a password written in it). Copy
   only the rules you use. **Using several ledgers? Repeat steps 4-5 for each workspace** (0.2/0.3 shared one
   `config/` for all; D16).
6. **Enter email passwords.** Import → Email shows "Password needed on this computer. Enter it…" on each account that
   needs one; type it once per mailbox (old values: `config/.env`).
7. **Set up AI again.** Settings → AI Assistant: provider, model and key (old values under `ai:` in
   `config/config.yaml`; T23).
8. **Other settings.** Set again the ones you had changed. Your currencies come with the ledger. OFX: the first OFX
   import asks which account a file belongs to; tick "Remember this bank account". A table on this page lists each
   old setting and where it is now (re-read T12: this page, WS11, owns the table; the Settings and AI Assistant
   design supplies its rows).
9. **Check.** In both apps, on one date, compare a few account balances and the number of transactions (D14).
10. **Switch over.** From now on use the new Finzytrack for these books. The two copies do not stay in step. Keep the
    old folder as a backup, or delete it later. If you used git or Fava on the old ledger, point them at the new
    folder.

**The quick start's first run** (WS11; D12, T20): after Start a new ledger, give each account its starting balance:
Accounts → the account → **Add balance check… ⌥L**, its date the day you start, and **Pad any difference from**
Equity:Opening-Balances. Fixing a currency typed wrong: Settings → Currencies, or the one line by hand (Screen 3;
re-read T10). On macOS, the first time Finzytrack uses Documents it may ask for access: Allow.

### A.7 The AI path
`workspaces.current` (built) tells an AI app which workspace is open; a call naming another workspace is refused
(INV-28). Everything else in this design is window only (Q3, accepted).

### A.8 Finance meaning
No new number. The starter ledger's 34 accounts are opened on 1970-01-01 with **no currency list** (any currency
may be booked to them); the chosen currency is the ledger's `option "operating_currency"` (D2, owner). The copy's only
claim is "loads the same": the same entries, errors and balances as the original. The migration page's step 9 asks
the person to compare balances and the transaction count on one date.

### A.9 Out of scope
Opening a ledger in place (CAP-WS-ADOPT deferred), Locate, external ledgers, export and import archives; a file
browser of our own and, for now, a server-side picker (BL-1070); currency names in the suggestions; changing a
ledger's currency (the AI Assistant design's Settings → Currencies, re-read T10); a portability badge; several
windows; the command palette; "Allow AI in this workspace" (the AI Assistant design's Settings → General, T23);
import sessions and chats across a switch; pinning; a new workspace "from the settings of" another; "restore the
backup of run X"; the AI step in first run; copying a dashboard to another workspace and B-core's copy from 0.2/0.3
(Q6); `import.rules.propose_copy_from_v03` (cut, owner 2026-12-17); the old app's lock (Q2); a trust prompt for a
ledger that runs code (ADR-0040, not in v0.4.0; D7's trust line not taken); every cut in B.9.

---

## Part B: how it is built

### B.1 What exists and what is new

| Piece | State | Where |
|---|---|---|
| Registry `workspaces.json` (format 1: key, folder, lineage, last opened, `pinned`, `name`), its holder, safe replace, `forget` | built (S0182, S0185) | `workspaces/format/registry.py`, `workspaces/registry.py` |
| Boot: recover-all, then open the target (`--workspace`, else last opened, else `NO_WORKSPACE`) | built (S0173-S0184) | `boot/` |
| Switch by key: assess, quiesce, close, recover-all, open, Stay/Cancel/Retry/Back | built (S0188) | `workspaces/switch.py`, `boot/switching.py`, `api/switch.py` |
| Switch screens, unavailable and blocked screens, ⌘O list, leave guard, workspace card | built (S0195, S0196, S0202, S0221) | `frontend/src/app/switch/`, `app/shell/WorkspaceMenu.vue` |
| Welcome card (`NO_WORKSPACE`): text only | built, to replace | `app/boot/BootScreen.vue` |
| `create` job (new folder, `.finzytrack/` last, load check) | built (S0080), no caller | `platform/engine_jobs/create.py`, engine `ledger/create.py` |
| `copy` job (ledger set + documents, layout and rewrites, legacy locks, loads-the-same in a fresh process, new lineage; `plugin_modules`: a ledger's own plugin files are not copied, BL-0202) | built (S0081, S0138), caller only the dev script | `platform/engine_jobs/copy.py`, `copy_text.py`, engine `ledger/copy.py`, `ledger/core/copy_layout.py` |
| Job outcome read from disk (`create_outcome`, `copy_outcome`, through the job's `_from_disk`) | built (S0080, S0081) | `platform/engine_jobs/create.py`, `copy.py`; engine ops `create_outcome`, `copy_outcome` |
| Job cancel (`cancelled_text`, `too_late`): a cancel of a started job ends its engine and returns no result (`create.py`'s `run`: `WorkResult(None)`); no cleanup listing runs | built for the jobs; no route for these dialogs | `platform/engine_jobs/` (`scheduler.py` `CancelAnswer`) |
| Engine bundle: Beancount 3.2.3 and beanquery 0.2.0 only; built-in `beancount.plugins.*` work, no other plugin package | built | `engine/uv.lock` (BL-1071) |
| Copy-in with v0.3 lock naming | dev script (S0216); stays a dev tool | `backend/scripts/copy_in.py` |
| Pin, rename, forget routes | parked patch (S0214, base ffddb7fc) | review:s0214-parked (the parked patch, in the owner's private review archive) |
| Kernel answer book for `stage` repeats | built for workspace scope only (S0307; `ops/dispatcher.py` line 233); memory only (its docstring's stated limit) | `app.workspaces.answers` |
| Read-by-path port | built (S1500, `lane/import` only until its merge into `next`, T16): `app.platform.file_read.read_by_path` | shared-layer §4.3 (`lane/import`'s text) |
| Test-copy mark `CopyMark` and the promotion guard's use of it | type and guard built; no job writes the mark (BL-0267) | `workspaces/writes.py` |
| Demo generator (skeleton, household layer; ledger text only) | partial (S0027); not in the build (BL-0063) | `app/content/demo/`, `backend/scripts/gen_demo.py` |
| Per-workspace UI memory keys `ft/v1/ws/<key>/…` | built (S0225); purge on forget missing | `frontend/src/platform/storage.ts` |
| Backups before every write | built (S0074) | write path |
| Newer workspace refused (`NEWER_WORKSPACE`) | built | `workspaces/format/assess.py` |
| Secret store and resolver | designed, EM0 on `lane/import` | A-email-import B.2 |
| Native file and folder dialogs, reveal, open a folder | **missing** | `shell/src-tauri/` |
| Headless mode, its token delivery | **missing** (BL-0359) | — |

### B.2 Operations (ADR-0073 order: operations with tests, then MCP, then UI)
Scope `app`, except the two workspace-scoped queries `workspaces.get` and `secrets.list` (re-read T27); all window only
(`agents=False`; Q3), so no MCP tool. **Kind:** the lifecycle operations are `stage`, a
named departure from shared-layer §2.1's "machine-local working state only" (Review Q3): they change the app's own
list and make new folders, never a ledger byte of an existing workspace, and no other kind fits (`propose`/`apply` are
plans over a workspace). Their review weight comes from B.3, not from the kind. **Replay** (T2): every one carries
`request_id`; the kernel's answer book gains app scope (keyed by caller and `request_id`, workspace none), so a
repeat answers the first result: a repeated `forget` answers the list, not "unknown key"; a repeated `create`,
`copy_in`, `make_test_copy` answers the first job's id, never a second job. One architecture test covers app-scope
stages. **Stated limit** (re-read T6): the book is memory only (`answers.py`'s docstring, which WS1 amends to name app
scope), so a repeat after Finzytrack restarted runs again; a repeated `create` or `copy_in` with `folder_is_default`
would then take the next free folder ("Finances 2"), leaving the first attempt's folder as the earlier job left it.
It needs a window that sent a request, lost its answer and survived a restart of the server (headless mode), which
is rare; the toast names the folder used. **Paths** (T8, B.2a below). Long jobs answer at once with the job and are
polled through `workspaces.jobs` (re-read T5).

| Operation | Kind | Input | Answer | Refusals (new codes marked *) |
|---|---|---|---|---|
| `workspaces.list` | query | — | rows: key, name, folder, status, `kind` (`demo`, `test_copy`, null), `test_copy_of`; `new_workspace_parent` (T10); `registry_newer: bool` (D7) | as `GET /api/workspaces` (which it replaces) |
| `workspaces.rename` | stage | `{request_id, key, name}` (T24: no `null`) | the row | `VALIDATION_FAILED {name}` (also a name that leaves no folder name, ".", "..": re-read T24), unknown key, `WORKSPACE_LIST_NOT_CHANGED* {newer \| …}` |
| `workspaces.forget` | stage | `{request_id, key}` | the list; `passwords_removed: bool` | `WORKSPACE_LIST_NOT_CHANGED* {open \| open_under_way \| newer \| …}` (S0214's code). Removes the key's secrets file after the row (INV-25 as amended, Q-A, re-read T15; WS9) |
| `workspaces.open_folder` | stage | `{request_id, folder}` | the switch's state | `FOLDER_UNUSABLE*`, `NOT_A_WORKSPACE*`, `WORKSPACE_IS_A_COPY* {of}`, `SWITCH_WAITS_FOR_JOB* {job}` (T7), the switch's |
| `workspaces.create` | stage | `{request_id, folder, folder_is_default, name, currency, use_unknown_currency}` | `{job}` | `VALIDATION_FAILED {name \| currency}`, `CURRENCY_NOT_KNOWN* {currency}`, `FOLDER_UNUSABLE*`, `JOB_RUNNING* {job}` (another create, copy or demo job of these operations is queued or running: one at a time; `copy_in` and `make_test_copy` the same), the create job's `NotCreated` reasons |
| `workspaces.known_currencies` | query | — | the known codes, sorted | — |
| `workspaces.copy_in` | stage | `{request_id, source, folder, folder_is_default, name}` | `{job}` | `FILE_UNREADABLE {why}` (§4.3), `FOLDER_UNUSABLE*`, `SOURCE_IN_WORKSPACE* {key?, folder}` (D4), the copy job's `NotCopied` reasons (`source_changed`, `not_empty`, `load_differs`, `plugin_modules` (since WS4b: a plugin package not included), …; never `legacy_saving`) |
| `workspaces.make_test_copy` | stage | `{request_id, source: key, folder, folder_is_default, name}` (T3) | `{job}` | `WORKSPACE_NOT_OPEN {key}` (T3: the source must be the open one), `FOLDER_UNUSABLE* {inside_workspace}` (Q5), as `copy_in`; `SETTINGS_NOT_COPIED* {file, why}` |
| `workspaces.open_demo` | stage | `{request_id}` | `{job}` when the demo must be made or replaced, else `{folder}` (it is ready); the window then opens it with `open_folder`, as after a create (re-read T7: the server never switches on its own) | `DEMO_UNAVAILABLE* {why}`, `DEMO_NOT_REPLACED* {why: save_unfinished \| …}` (T13); a second call while the demo's job runs answers that job (one demo job at a time, re-read T7) |
| `workspaces.cancel_job` | stage | `{request_id, job}` | `stopped_clean` (only for a job still queued: nothing ran) `\| stopped_left` (a started job stopped: the folder may hold part of it) `\| done` (the outcome read from disk after the stop says created or copied) `\| too_late` (past the commit point; the job completes) (T4; re-read T1) | unknown job |
| `workspaces.jobs` | query (app) | — | the running and queued create, copy and demo jobs of these operations: `{job, kind, folder, state: queued \| running \| ended, progress?, outcome?}`, at most 8, ended ones kept until read or for 10 minutes (bounded, INV-10) (re-read T5) | — |
| `workspaces.get` | query (workspace) | — | folder, settings folder, documents folder (from the ledger's option; `inside: bool`), kind, test copy of | — (T25: was `workspaces.settings`) |
| `secrets.list` | query (workspace) | — | per sign-in: state (saved, needed), rules using it; never a value | — |

`secrets.set` and `secrets.clear` are EM0's, unchanged. The switch's own routes stay as built (**until BL-1133**, Θ2
P1's part 2, makes them operations: OQ-1 B, S1038; this design's slices then build on the operations), with one change: its
open (`POST /api/workspaces/{key}/open`, and the boot's open of the last opened) runs the demo's build check and
replacement before opening a `kind: demo` row (T14; WS7; re-read T7).

**B.2a Paths: the server's check** (T8, T21; owner on Review Q2, "Only on the button"; one slice, WS0b). Every path arrives as
text, from the desktop dialog or the typed field, and is checked by the sidecar when the operation runs; no route
checks a path on its own. Common rules: a leading `~` is the home folder of the account the sidecar runs as; the path
must then be absolute; on Windows a drive-letter path only (a `\\` share, `\\?\`, `\\.\`, a device name or an
alternate stream refuses `not_local`, as §4.3's port does: looking at a share sends the user's credentials to its
host); links are resolved for the checks below.
- **A ledger file** (`copy_in.source`): through §4.3's read-by-path port's path rules (`not_local`, `not_absolute`,
  `missing`, `not_a_file`, `link_out`, `unreadable`), extension list `.beancount`, `.bean` (a root under another name
  is refused `extension`, worded "Finzytrack opens ledger files ending in .beancount or .bean."; a stated limit). The
  port only checks; the copy job reads the file. A source under any listed workspace's folder, or under a folder that
  holds a `.finzytrack/workspace.json`, refuses `SOURCE_IN_WORKSPACE` (D4). **WS0b's edits to the port** (re-read
  T22; `lane/import` `file_read.py`): the port refuses a leading `~` as `not_absolute` and expands nothing, so WS0b
  expands `~` before calling it (one helper for every path field); the port hashes the whole file in its one pass,
  which a check-only caller does not need, so WS0b adds a check-only entry (the same refusals, no hash pass); a
  `link_out` root gets Screen 2's wording; the docstring's last line ("The path input is offered on the desktop and on
  loopback only") follows ADR-0040 as amended.
- **A target folder** (`create`, `copy_in`, `make_test_copy`): `FOLDER_UNUSABLE {why}` with `not_local`,
  `not_absolute`, `no_parent` (its parent must exist; the default parent `Finzytrack` under Documents is the one
  folder made for you, B.3), `not_a_folder`, `not_empty`, `inside_workspace` (inside any listed workspace's folder,
  Q5), `inside_source` (copy in: inside the source's folder), `inside_app_data` (inside `<app_local_data>`, where the
  demo, the registry and the secrets live; worded "Choose a place outside Finzytrack's own folder."; re-read T24). When `folder_is_default` and the folder exists, the server
  takes the next free name (`<name> 2`, …) and the job's answer names the folder used (D8).
- **A workspace folder** (`open_folder`): exists, is a folder, holds `.finzytrack/workspace.json`, else
  `NOT_A_WORKSPACE`.
- **The token in headless mode** (owner D1/T1; ADR-0040 as amended): the path-taking operations are admitted in
  headless mode, never disabled; as every request there, only with the headless access token (its delivery is
  BL-0359's, whose item 2 takes the token model to the owner before coding; re-read T14: not decided here). The
  trigger is headless mode itself, never the bind address or the `Host` header (BL-0359 item 3).
  Until BL-0359's token delivery is built, headless mode does not start, so WS0b's headless tests land with BL-0359's
  slice; WS0b builds the rule and its loopback tests.
- **Stated limit** (security red team to confirm): a token holder can learn whether a path exists from the refusals;
  the token holder is the one user of the server (BL-0359, "Single user"), who can reach those files anyway.
- **Plugins run on the server** (re-read T8; Q-D): `copy_in` loads the chosen ledger with its plugins (engine-jobs
  §8.2 2(b)), and `open_folder` opens a workspace whose ledger may name plugins, so a request with the token can make
  the server run the plugin code a `.beancount` file on it names. **WS0b's security red team rates it.** Stated
  limit until then (ADR-0040 as amended, review:L-workspaces/joint-read A1): the token holder is the server's one user, who already
  runs code there; ADR-0040's trust prompt is not in v0.4.0. If the red team rates it High, the owner is asked
  (Q-D): a stated limit (Cheapest) or refusing plugins other than Beancount's own in headless `copy_in` and
  `open_folder` until the trust prompt exists (Cleanest).

**Open a folder not in the list** (`open_folder`): the boot already opens an unregistered folder (`--workspace`): it
mints a key (`registry.key_for`), runs the open job, and records the row only after READY (INV-29). The switch gains
the same target kind, "a folder", through the same assessment and open; a failed open leaves the list
byte-identical. A folder already listed opens that row (T23). A folder whose manifest's lineage matches a listed row
at another folder is refused `WORKSPACE_IS_A_COPY` (ADR-0017 as narrowed by S0214 Q3); the open job checks it again.

**The job, then the open** (T6): `create`, `copy_in`, `make_test_copy` and `open_demo` (when it makes or replaces
the demo) answer `{job}`; the window polls it through `workspaces.jobs` (re-read T5) and, when it ends "created" or
"copied", calls `open_folder` itself, through the leave guard (S0202). After a reload the window reads
`workspaces.jobs` at start, shows a running job's progress as a toast, and a job's end as a toast with Open; the
server never switches on its own. The outcomes the window tells (T5): copied and opened; copied, open refused (the
switch's reason, with "Open it with Open an existing workspace…"); the job's outcome not known (the job's `_from_disk`
read through `create_outcome` / `copy_outcome` could not tell, re-read T20): the "cannot tell" text of Screen 2.

**A single rule for a running job** (T7; the orchestrator's answer to the re-read's question 2): while a `create` or
`copy` job of these operations is queued or running, the server refuses a switch (`SWITCH_WAITS_FOR_JOB {job}`,
worded "A copy is running. Wait for it to finish, or cancel it."); the switch's quiesce never drops or cancels it. The
dialog stays open with its progress. A second job of these operations is refused `JOB_RUNNING` (one at a time). Why
the server's rule and not only a modal dialog: a reload, a second browser tab in headless mode or the boot's own open
would otherwise reach the switch while the engine's one queue is held; the switch's quiesce neither waits for nor
cancels app-scoped jobs today (B.4). **While it runs** (re-read T17): what the open workspace's pages already show
stays readable, and reads the mirror answers alone still answer; everything that needs the engine waits behind the
job in its one queue: a save (a save by an AI app answers `queued`), a preview, the focus check, a BQL query the
mirror cannot answer. A stated limit for a copy of a large ledger.

**Cancel** (T4; re-read T1, the orchestrator's answer to its question 1): `cancel_job` uses the job's built cancel.
A job **still queued** is dropped before it runs: `stopped_clean` ("Not copied. Nothing was written."), the only
answer that says so. A job **that started** has its engine ended (the built cancel; `create.py`'s `run` returns no
result after its own cancel, and no cleanup lists the folder), and files may already be in the target, since they are
written before the commit point (engine-jobs §8.2 step 3); the operation then reads the outcome from disk with the
job's outcome op (`create_outcome` / `copy_outcome`, in a fresh engine): "created" or "copied" answers `done` (the
window opens it as after a normal end); anything else answers `stopped_left` with the built `cancelled_text` ("Not
copied. The folder <folder> may hold an unfinished copy. Check it before you delete anything."). Past the commit
point: `too_late`, and the job completes. Tests in WS3 and WS4 for each answer, including a cancel after the first
file is written that must not answer `stopped_clean` (must-not-pass).

**Copy in** (`copy_in`): the existing copy job with the manifest from `copy_manifest_files` and no legacy lock to try (its
lock list empty; Q2 "Doc only"). The job's built source check (`source_changed`) refuses a copy the old app wrote
into. **The documents folder** (D6, owner; re-read T19): the built layout (`core/copy_layout.py` `_new_documents`)
keeps a documents root under the ledger's folder at its path (a relative line unchanged; an absolute line naming a
folder inside made relative in place, nothing moved) and moves one outside to `documents` (rewriting the root's
`option "documents"` line); files and includes outside go under `outside/`. The job's answer lists each moved root and whether `outside/`
was used (`moved: [{from, to}]`; if the job's result does not carry it today, WS4 adds it to the answer read from the
plan's layout: no write changes), so the toast can name it. **Own plugins** (owner, Q-B: "Own files + popular pkgs
(Rec.)"; BL-0202, WS4b): the source's load already records every module it imported (`Fingerprint.modules`, with the
folders searched and the file found; S0099, BL-0124). The copy brings the ledger's own: each imported module whose
file lies under the ledger's folder (the folder `option "insert_pythonpath"` puts on the search path), never the
standard library's, the engine's site-packages' or Beancount's, and a package's whole folder when the module is a
package (BL-0202's open decision, "which files a plugin package brings", taken here: the package folder's `.py`
files, nothing else). They are copied like other ledger-set files, at the same relative place, are part of the
fingerprint checked again before the gate, and the copy then loads the same in a fresh process. A plugin found
nowhere of those (a package Finzytrack does not bundle, or a module the old setup found on its own `PYTHONPATH`)
still refuses `plugin_modules`, with the new text of Screen 2, naming it. WS4b's tests: a single-file plugin beside
the ledger, a package plugin, a plugin that imports a sibling module, a bundled package (once WS12 lands), an
unbundled package refused, and a plugin file changed during the copy (`source_changed`). **Placement:** the copy job's refusals stay (not inside a documents root,
not around a path the ledger names); `inside_legacy` is computed from the empty lock list, so a target inside the old
app's folder is not refused (F1, owner "Doc only, as picked"; the guide says where not to put it).

**Create:** the starter text is 0.2's `one.beancount` (V2: 34 `open` lines on 1970-01-01) **with no currency on any
`open` line** (D2, owner) and `option "operating_currency" "<code>"`, plus `option "documents" "documents"`
(ADR-0017), written by the create job, whose load check refuses our own text if it has any error. The currency is
checked with the engine's commodity grammar, then against `KNOWN_CURRENCIES` (one new name in
`app.domain.minor_units`: `ISO_4217_CODES` less CUC, HRK, SLL, ZWL and less the codes with no minor unit at all; T22,
D9). Unknown and not confirmed refuses `CURRENCY_NOT_KNOWN` before the job. The window asks
`workspaces.known_currencies` once per dialog and filters by "contains", starting matches first.

**Demo** (T13, T14): the build runs `gen_demo.py --size demo` with `SOURCE_DATE_EPOCH` and ships it as the demo pack
(BL-0063's packaging part). The pack is ledger text only today; a documents fragment with binary files needs the
create job's protocol to carry bytes (Review Q4: a note on BL-0063, not built here). `open_demo` (re-read T7): when
`<app_local_data>/demo/` passes INV-25's checks (manifest `kind: demo`, its real path the demo path, no link) and is
of this build, it answers `{folder}`; when it passes them and is of an older build, it replaces it (below) and answers
`{job}`; when nothing is there, it creates it from the pack with the create job and `kind: demo` and answers `{job}`;
anything else there (a folder that fails the checks) refuses `DEMO_UNAVAILABLE {why: not_ours}`, touching nothing.
The window then opens it with `open_folder`, which records the row: so after Forget, Try the demo finds the kept
folder and opens it (no `not_empty`). One demo job at a time: a repeat with a new `request_id` while it runs answers
that job. **The build check runs on every open of a `kind: demo` row** (Try the demo, the list, the boot's last
opened; T14), not only in `open_demo`: the switch's and the boot's open gain this step (B.2's one route change).
**Replacement** (INV-25 as amended): allowed only when the manifest says `kind: demo` and the folder's real path is
exactly the app's demo path with no link; refused while any unfinished save journal (`local/<key>/`) names a demo
file (`DEMO_NOT_REPLACED {save_unfinished}`: recovery runs first, then a retry); the old folder is renamed aside to
`<app_local_data>/demo.old-<build>/` (a fixed name pattern, same parent, same checks), the new one created, then the
aside folder removed; the start-up sweep removes a left-over `demo.old-*` only under the same checks. Nothing else is
ever removed (but Forget's secrets file, INV-25 as amended: an app file, never in a workspace folder). Data-safety
red team cases in WS7: a link at the demo path, a real workspace's folder at the demo path, a `kind: demo` manifest
elsewhere, an aside folder that is a link, a crash between each step, Try the demo after Forget (re-read T7).

**Test copy, its settings folder** (owner's Board 7 pick; T12): the copy job writes `.finzytrack/` from the plan's
`manifest` (text files, renamed in last). The sidecar adds the source's `rules/`, `categories.yaml`, `dashboards/`,
`dashboard-themes/` and `settings.yaml` (a named list, one constant; re-read T9 added `categories.yaml`; every design
that adds a `.finzytrack/` file adds it here, ADR-0017 as amended), each regular file read through the no-link folder reader as
strict UTF-8, its bytes kept (no newline translation; a BOM kept), the whole at most 16 MiB; anything else in
`.finzytrack/` is skipped and counted for the toast. A link, a file that is not valid UTF-8, one that cannot be read
or a total past the limit refuses `SETTINGS_NOT_COPIED` naming the file, before the job. **No engine, protocol or
model change.** Passwords live in `app/secrets/<key>.env`, outside the folder. **The source is pinned at submit**
(T3): `source` is the key; the sidecar refuses `WORKSPACE_NOT_OPEN` unless it is the open workspace, and reads the
source root, its settings and the job's source from that open workspace's container in one step, so a switch after
the call cannot change which books are copied. Stated limit: the settings files are read before the job, not under
its fingerprint. CRLF and BOM tests in WS8.

**Test copy:** the mark `CopyMark` is kept in the workspace's **registry row** (an absolute path, machine-local,
INV-27). Registry format 1 gains optional `kind` and `copy_mark` (T27; no 0.4 has shipped, so no older reader
exists; `kind` has one home, the registry row, and the demo's manifest `kind: demo` is the check of INV-25, read
alongside). A test copy forgotten and opened again from its folder loses its mark and is then treated as a real
workspace by the promotion guard: fail-safe, stated (T23).

**Settings and secrets:** `workspaces.get` reads the documents folder from the mirror's options. `secrets.list`
reads the workspace's secrets file and the rule files' sign-ins through EM0's resolver; values never leave it.
**Forget's secrets file** (owner, Q-A; re-read T15; WS9): after the row is gone, `forget` removes
`app/secrets/<key>.env` through EM0's store (a new `remove_workspace(key)`: the one file of that key, by exact name,
in the app's secrets folder, no link followed); a failure to remove it never fails the Forget: it is logged and the
toast says "Forgot Old books. Its saved passwords could not be removed: <file>." (no start-up sweep: no new removal
path). A repeat of `forget` answers the list (T2). Test: the
file gone, every other key's file byte-identical, a link at that name not followed.

**Shell** (WS0; T19): `tauri-plugin-dialog` (open a file, open a folder) and `tauri-plugin-opener`, limited by the
shell's capabilities to **reveal** a path (select it in Finder or Explorer) and to **open a folder** only for the
workspace folder and its `.finzytrack/`, after the shell checks it is a real folder, not a link and not a bundle (a
macOS package such as `X.app`, which opening would launch). Every other path (a documents folder outside the
workspace, which the ledger names) is revealed, never opened. Never a file or a URL. In a browser the dialogs are path
fields and every Open is Copy path (A.4). No folder-listing route exists or is added.
**Beside it (S1036; `specs/platform-shell.md` SH5; ADR-0040 amendment of 2026-12-26):** the shell's second, separate
opener permission opens only a fixed list of Finzytrack's own addresses (the docs site, the website, the project's
repository pages); WS0's permission stays as above, and neither opens an address an AI answer or a ledger names.

### B.3 Write paths and the bytes they protect
| Write | Bytes it protects | Review row |
|---|---|---|
| rename, forget, record an open | `workspaces.json`: every other row and field unchanged; "renamed", "forgot" only when the new file is in place. Forget leaves the folder byte-identical and keeps its journals (INV-25, ADR-0063) | Light (the holder's safe replace is built and was Full-reviewed in S0182; T17: WS1 is never batched) |
| registry fields `kind`, `copy_mark` (T27) | the row written with the open's record; a field never lost on rename or forget | with WS8 (Full) |
| the server's path checks, the headless token check | no path outside what the user typed is read; nothing is read in headless mode without the token | Full, security surface (WS0b): verifier + security red team |
| the default parent `Finzytrack` under Documents (re-read T26) | one new empty folder, made only when it is absent and its parent (Documents, else the home folder) exists; never over a file or a link; on macOS the first use of Documents may raise the system's access prompt (the quick start says Allow) | with WS3 (Full); test: absent → made; a file or link at the name → `FOLDER_UNUSABLE {not_a_folder}`, nothing written |
| create | a new folder only; never an existing file (`not_empty`); the outcome "created" exact; cancel's four answers exact ("Nothing was written." only for a queued job, re-read T1) | Full, verifier; red team on an (a) finding |
| copy in, test copy | the source is only read (INV-26 as narrowed); the copy loads the same; cancel's four answers exact | Full (hardening) |
| own plugin files (WS4b, Q-B) | the source's plugin files only read; copied into the new folder only, at their relative place; no file outside the ledger's folder copied as a plugin; the copy loads the same | Full (engine copy job; red team on what counts as "the ledger's own") |
| Forget's secrets file (WS9, Q-A) | removes exactly `app/secrets/<key>.env` of the forgotten key; every other file byte-identical; no link followed | with WS9: Full for this item (a removal path, INV-25), the rest of WS9 Light |
| test copy's settings read (T27) | the source's `.finzytrack/` only read, no link followed | with WS8 (Full) |
| demo pack's create (T27) | a new folder at the demo path only | with WS7 (Full) |
| test-copy mark | the promotion guard: an unpromoted mutator writes only inside the recorded copy folder | Full; mutants |
| demo replacement | removes one folder, only the app's demo folder or its aside folder (INV-25 as amended) | Full + data-safety red team; mutants on the guard |
| UI memory purge | this browser's `ft/v1/ws/<key>/` keys of the forgotten key only (T29) | Light |

### B.4 Neighbours, per mechanism (IMP-0100)
- **Open a folder (the switch's new target kind).** Ways in: Welcome, Add a workspace, the window after create,
  copy, test copy and demo. Shares the switch's quiesce, recover-all and open (S0188), the boot's mint-and-record path
  (S0184), the record's one-open rule (INV-31), the leave guard (S0202). After an internal error: the switch's broken
  state. Racing: two adds at once are two switches; the second is refused as a switch under way is. Silent: the folder
  (INV-30).
- **Create, copy and demo jobs.** App-scoped; they hold the engine queue's one job. **While one is queued or runs, a switch is
  refused** (T7, B.2) and the dialog stays open; the open workspace's saves wait. Share `copy_text`/`create_text`
  words with the dialogs. The window, not the server, opens the result (T6).
- **The answer book, app scope** (T2): shared with every app-scope stage of later designs; `secrets.set` and
  `secrets.clear` stay exempt (A-email-import's named departure).
- **Forget.** Shares the registry lock with the boot's and the switch's record; refused while an open is under way
  (S0214 D4). The mirror cache folder of the key is BL-0214's best effort. Journals stay (ADR-0063).
- **The path check** (WS0b) is shared with Import's Choose files and Transactions' Attach file… in a browser
  (shared-layer §4.3 as amended).
- **Secrets list.** EM0's store and redaction; the Email tab's "Enter it…" opens the same field. Forget removes the
  key's file (Q-A).
- **The AI Assistant across a switch, Forget and a running job** (re-read T13; the AI Assistant design, §B
  "Conversations"): a switch stops a running turn; a workspace's chats are dropped when it closes, and its
  assistant-owned staged state no live chat owns is discarded at the next open (that design's T6, T13). A switch
  refused under `SWITCH_WAITS_FOR_JOB` leaves the turn running. A turn's read (the chat, `fill_from_ai`) calls the AI
  provider and holds no engine job of its own; what it saves or previews waits behind a copy as any save does (the
  rule above). WS2's brief confirms both against that design's AS1a and AS6a as built, and its tests cover a switch
  refused while a turn runs.

### B.5 The mechanism questions (IMP-0065)
| Mechanism | Which real setup needs it; can a policy forbid the rest? | Two or more fix rounds before? |
|---|---|---|
| Open a folder not in the list | every forget, moved folder, second computer, backup; a Finder copy of a listed workspace is forbidden by policy (refused) | the switch family: S0188 (3), S0184 (2). WS2 is never batched; a second fix round brings the owner an options note |
| Paths from a browser (WS0b) | headless on a VPS (BL-0359, owner 2026-12-01); policy: single user, token required, checked only on the button, no listing route, Windows shares refused | new; security surface |
| Demo replacement | every app update for people who tried the demo; policy: no kept copy (Q5), refused while a save is unfinished | the mechanism is new, but it runs inside the switch's open (S0188, 3 rounds) and the boot's (S0184, 2) (re-read T7): WS7 is never batched; a second fix round brings the owner an options note |
| Own plugin files (WS4b) | every ledger with a plugin of its own (owner, Q-B: "We do need to support the usual plugins"); policy: only files under the ledger's folder count as its own | the copy job: S0081 (several rounds), S0138; never batched |
| Test-copy mark | the owner and agents trying unpromoted mutators; policy: settings copied from a named list, never passwords | S0117 (4 rounds): never batched |
| Registry writes (forget, rename) | every user; policy: no forget of the open workspace | S0184 (2): WS1 never batched (T17) |

### B.6 Dependencies
`tauri-plugin-dialog` and `tauri-plugin-opener`, exact versions matching `tauri =2.12.3`, pinned in WS0 (IMP-0087).
**BL-0359's token delivery** (headless mode): WS0b's headless half lands with it (T1). **The `lane/import` → `next`
merge** (re-read T16): S1500's read-by-path port (`app.platform.file_read`), S1502's shared-layer §2.1 "Named
departures" and §4.3 text, and EM0 exist only on `lane/import`. It is **a named step of this plan, M-IMP, before
WS0b** (the weekly lane merge, IMP-0135, scheduled by the orchestrator; not counted in this design's days). If it has
not landed when WS0b is due, WS0b waits; the first-run path (WS0-WS5b) starts with WS0, WS1 and WS3's backend, which
do not need it. **engine-jobs.md** gains the running-job rule (T7; review:L-workspaces/joint-read M10). EM0 for WS9's Passwords rows
and Forget's secrets file. **WS12 (BL-1071):** each bundled plugin package passes the engine's `[engine]`
licence list (GPL-2.0-compatible, `licences.allow.toml`), is pinned exactly in `engine/uv.lock` (IMP-0087) and enters
the engine's site-packages. Nothing else.

### B.7 Slice plan
Weights by PROCESS.md §3, strictly (IMP-0120). Light product slices in one verification batch where marked; Full
slices alone; WS1 and WS2 alone (T15, T17). **M-IMP** (the `lane/import` → `next` merge, re-read T16) is a named step
before WS0b, not a slice of this design (B.6).

| # | Slice | Rows | Kind / weight | After | Estimate |
|---|---|---|---|---|---|
| WS0 | Shell: file and folder dialogs, reveal, open a folder (the workspace folder and `.finzytrack/` only; no link, no bundle; T19) | CAP-WS-SETTINGS (part) | shell / Full (security surface) | SH1b-1 (BL-1111: its dialogs live in the window; S1036) | 1.25-1.75 d |
| WS0b | The server's path checks (B.2a: per field, `~` expanded before the port, Windows `not_local`, `FOLDER_UNUSABLE` with `inside_app_data`, `SOURCE_IN_WORKSPACE`, the free default folder) and the headless token rule; the port's check-only entry, `link_out` wording and docstring (re-read T22); shared-layer §4.3's amendment; headless tests with BL-0359; **the security red team's scope adds plugin execution through headless `copy_in` and `open_folder` (re-read T8, Q-D: the owner only if rated High)** | CAP-DESK-HEADLESS (part), CAP-WS-CREATE (part) | backend / Full + security red team (T9) | M-IMP (S1500's port on `next`; review:L-workspaces/joint-read H2) | 1.75-2.25 d |
| WS1 | `workspaces.list` (with `new_workspace_parent`, `registry_newer`), `rename`, `forget` from S0214's parked patch, re-read against `registry.py` and `switch.py` at HEAD (T28); pin dropped; the app-scope answer book and its architecture test (T2), its docstring naming app scope and the restart limit (re-read T6); name validation (T24, "." and ".."); UI memory purge on forget; INV-25's forget test | CAP-WS-REGISTRY, CAP-WS-UI-MEMORY, BL-0342, BL-0025 (forget part) | backend+frontend / Light, alone (T15, T17) | — | 2.25-2.75 d |
| WS2 | `workspaces.open_folder`: the switch opens a folder not in the list, records after READY; a listed folder opens its row; the copy refusal; a switch refused while a job is queued or runs (T7); the AI Assistant neighbour line confirmed, a switch refused while a turn runs (re-read T13) | CAP-WS-SWITCH, CAP-WS-REGISTRY | backend / Light, alone | WS1, WS0b | 1.75-2.25 d |
| WS3 | `workspaces.create`: starter text with no currency lists (D2), currency check, create job, `cancel_job` with its four answers and the outcome read from disk after a started job's cancel (T4; re-read T1), `workspaces.jobs` (re-read T5), `JOB_RUNNING`, the default parent folder (re-read T26), `workspaces.known_currencies` | CAP-SETUP-FRESH, CAP-SETUP-CURRENCY, CAP-WS-CREATE, CAP-DOC-LOCATION | backend / Full | WS2 | 2.75-3.25 d |
| WS4 | `workspaces.copy_in`: copy job (no lock list), `SOURCE_IN_WORKSPACE` (D4), the moved documents in the answer (D6, re-read T19), cancel (T4; re-read T1), `copy_text.CHANGED`'s new words (re-read T18); INV-26's narrowed tests, including the v0.2.2 install corpus test that ADR-0043's gate item 4 needs (review:L-workspaces/joint-read H3), **restored "after a v0.4 session (open, save, close)" and one copy killed mid-copy (owner, Q-C: "Restore both (Rec.)")** | CAP-SETUP-EXISTING, CAP-LEGACY-ADOPT, CAP-DOC-LOCATION | backend / Full | WS2 | 2.75-3.25 d |
| WS4b | **Own plugin files (BL-0202; owner, Q-B):** the copy brings the ledger's own plugin modules (B.2 "Own plugins": files under the ledger's folder from `Fingerprint.modules`, a package's folder), in the fingerprint's re-check; `plugin_modules`' new text for a plugin not included; its tests | CAP-SETUP-EXISTING, CAP-DATA-PLUGINS, BL-0202 | engine+backend / Full (copy job; red team on "the ledger's own") | WS4 | 1.5-3 d |
| WS5a | Welcome, Add a workspace, Open an existing workspace: the desktop fast path (D11), browser path fields and ⌥F there (D1, T23), focus map (D10) | CAP-SETUP-WIZARD | frontend / Light (batch L1) | WS0, WS2 | 1.5-1.75 d |
| WS5b | Open your ledger, Start a new ledger: progress, Cancel, outcomes (T4-T6; re-read T1), the reload toast from `workspaces.jobs` (re-read T5), refusals with next steps (D4, D7, T20; the built texts, re-read T18; `link_out`, re-read T22), the first empty field's reason (re-read T25), currency suggestions and the ask-once (D9), the 34-account list (D19), the free folder (D8) | CAP-SETUP-EXISTING, CAP-SETUP-FRESH, CAP-SETUP-CURRENCY | frontend / Light (batch L1) | WS3, WS4, WS5a | 1.75-2 d |
| WS6 | The list: row ⋯ per kind (D18), menu flip (D17), rows without "Available", demo "Made-up data", type-ahead (D22), Add a workspace… ⌥N in the list's scope (T16), Make a test copy…, badges, Copy path and its secure-context state (re-read T29); Forget on the unavailable screen and Forget's passwords sentence (Q-A); the unavailable next steps (re-read T21); the newer-list state and its one wording (D7, T23) | CAP-WS-SWITCH, CAP-WS-REGISTRY, CAP-WS-UNAVAILABLE | frontend / Light (batch L1) | WS1, WS5a | 1.5-2 d |
| WS7 | Demo pack in the build; `open_demo` answering `{job}` or `{folder}`, re-registering a forgotten demo's folder, one demo job (re-read T7); the build check on every demo open, in the switch's and the boot's open (T14); replacement with INV-25's amended guard, the aside folder, the sweep, the save-journal refusal (T13); Try the demo; the notice | CAP-WS-DEMO, CAP-SETUP-DEMO-MODE, CAP-DATA-DEMO-GEN (packaging), BL-0063 (part), BL-0025 | backend+build / Full + data-safety red team; never batched, the switch family (re-read T7) | WS3 | 3.25-3.75 d |
| WS8 | `make_test_copy` with `source` (T3), the named settings list with `categories.yaml` (T12; re-read T9), Q5's refusal; the mark and `kind` in the registry row; the guard reads it (BL-0267, BL-0269, BL-0270); the dialog | CAP-WS-TEST-COPY | backend+frontend / Full | WS4 | 2.75-3.25 d |
| WS9 | Settings → Workspace: name, folder, settings folder, documents; `workspaces.get`; `secrets.list` and the Passwords rows (D21 wording; the headless heading, re-read T23); the section's scopes departure (re-read T11); Copy path in a browser; **Forget removes the key's secrets file (Q-A, re-read T15)** | CAP-WS-SETTINGS, CAP-WS-SECRETS (list) | backend+frontend / Light, with the secrets-file removal reviewed Full (INV-25's removal path): alone, out of batch L1 | WS0, WS1, EM0 and EM10 (M-IMP; Enter… and Change… open EM10's rule settings at Password, Screen 8) | 1.75-2.25 d |
| WS10 | Portability and plugins: INV-27's layout and tar round-trip tests (BL-0027); CAP-DATA-PLUGINS' test over built-in plugins, a copied own plugin (WS4b) and a bundled package (WS12) loading the same in the copy | CAP-WS-PORTABLE, CAP-DATA-PLUGINS | tests / Light (batch L1) | WS4b | 0.5-1 d |
| WS11 | Docs on `v0.4`: the migration page (A.6) with the old-settings table it owns (re-read T12; rows from the Settings design) and, since S1036 (the owner's "not having any What's New page", 2026-12-26; `specs/user-docs.md` §5.1), its "where things went" part for 0.2 and 0.3 users: Register (Import's review and Save), the Query page (SQL in dashboards, and the AI Assistant), the setup wizard (First run), the upgrade notes (dashboards upgrade themselves on the next save), and the other cut features they will miss (a few lines in the estimate), the plugins lines (Q-B: which packages are included), the quick start's first run (starting balances, the currency fix through Settings → Currencies or by hand (re-read T10), the macOS prompt), the headless line | CAP-LEGACY-ADOPT, CAP-SETUP-WIZARD, CAP-SETUP-CURRENCY | docs / Light | WS5b, WS12 | 1.5-1.75 d |
| WS12 | **Common plugin packages (BL-1071; owner, Q-B):** first a test that a ledger naming an installed plugin package (Fava's `fava.plugins.link_documents`, `beancount_reds_plugins`) does not load in v0.4's engine today (confirms the gap); then an evidence-picked set (the packages public ledgers and the Beancount community name most, each with a parity case), licence-checked against the engine's `[engine]` list, exact-pinned, in the engine's site-packages; the docs list | CAP-DATA-PLUGINS, BL-1071 | engine (dependencies) / Full (code that runs in every load of such a ledger) | — | 1.75-2.75 d |

**Total: about 30.25-39 agent days** (draft 4: 24-30.25), 16 slices: 8 Full (WS0, WS0b, WS3, WS4, WS4b, WS7, WS8,
WS12), WS1, WS2 and WS9 alone (WS9 with one Full item), batch L1 of four Light slices (WS5a, WS5b, WS6, WS10), 1
docs. The first-run path (WS0, WS0b, WS1-WS5b, without WS4b) is about 15.75-19.25 days (draft 4: 14-17.5), after
M-IMP. **Draft 5 adds about 6.25-8.75 d:** the owner's Q-B (WS4b, 1.5-3 d; WS12, 1.75-2.75 d); Q-C's restored corpus
test and killed run (+0.25, WS4); Q-A's secrets file (+0.25, WS9); the honest cancel and the outcome read (re-read
T1: +0.25 each in WS3 and WS4); `workspaces.jobs` and `JOB_RUNNING` (T5: +0.5, WS3); the default parent's row and
test (T26, in WS3's +0.75 with T1 and T5); the demo after Forget, one demo job and the switch-family weight (T7:
+0.5, WS7); the port's edits and `inside_app_data` (T22, T24: +0.25, WS0b); the screens' re-read fixes (T18, T21,
T22, T25, T29: +0.25 each in WS5b and WS6); the old-settings table and the plugins lines (T12, Q-B: +0.25, WS11).
Outside this lane: Import's and Transactions' browser path fields reuse WS0b's check (their own slices,
review:L-workspaces/joint-read); BC19 cut (lane B, -1-1.5 d); M-IMP (the orchestrator's merge).

### B.8 Risks and stated limits
- A workspace's name is per computer (registry). Another computer shows the folder's name.
- A test copy carries the named settings files as they were read just before the copy; passwords are entered again
  in it. A test copy forgotten and opened again loses its mark (fail-safe).
- The currency suggestions show codes only; a few ISO fund codes (USN, BOV, CHE, …) may be suggested. A wrong
  currency is one line to change.
- A moved folder: Forget, then Open an existing workspace… (Locate deferred).
- A Finder copy of a listed workspace is refused, not offered "same or copy" (S0214 Q3; ADR-0017 amended, B.9).
- `Documents/Finzytrack/` may be synced by iCloud or OneDrive; the open's drive notices (S0212) cover a cloud-only
  file. On macOS the first use of Documents may ask for access (T20).
- **Headless mode:** paths are typed and checked on the server, only with the access token; refusals tell whether a
  path exists (single user, B.2a). A server-side picker is a backlog row, BL-1070 (owner: "picker later"). Show in Finder
  becomes Copy path. Windows network-share paths (`\\server\…`) are refused; a mapped drive letter works.
- A ledger file not ending in `.beancount` or `.bean` cannot be chosen.
- **Plugins** (owner, Q-B): a ledger's own plugin files under its folder are copied (WS4b); Beancount's built-in
  plugins and the bundled packages (WS12) load; a ledger that names any other plugin package is refused by the copy,
  naming it, and a workspace folder opened with such a ledger shows the open's load error naming it. Beancount itself
  needs that package installed, so INV-03 holds with no new exception; the docs list the included packages.
- **Plugins run on the server in headless mode** for whoever holds the token (re-read T8): WS0b's red team rates it;
  stated until then (B.2a).
- While a copy or create is queued or runs, no switch and no second such job; the open workspace's saves, previews,
  focus check and engine queries wait behind it (T7; re-read T17).
- A cancelled copy or create that had started may leave files in its folder; the message says to check it (re-read
  T1). A reload shows a running job as a toast; after Finzytrack itself restarted, the job is gone and the folder holds
  what it left (re-read T5).
- After a restart of the server, a window's repeat of a lost `create` or `copy_in` with the default folder runs again
  in the next free folder (re-read T6; the answer book is memory only).
- On a plain-HTTP address in a browser, Copy path is disabled; the path stays selectable (re-read T29).
- The old app is not locked out during a copy (Q2 "Doc only"); a target inside the old app's data folder is not
  refused (F1; the guide says where not to put it).
- The demo pack is ledger text only (Review Q4).

### B.9 Every row's fate
"Owner" quotes review:L-workspaces/owner-input. The exact amendment texts, capability edits and backlog wording are in
review:L-workspaces/joint-read, "Amendments the commit makes".

| Row | Fate | Why |
|---|---|---|
| CAP-SETUP-WIZARD | change: one Welcome screen; AI step moved to Settings → AI Assistant | owner: "first run one screen"; the AI step's cut accepted 2026-12-17 |
| CAP-SETUP-CURRENCY | change: type the code, known codes suggested, an unknown code confirmed once; the accounts take any currency (D2); the 30-currency picker cut | owner: Board 3 pick; D2 "No currency locks (Recommended)" |
| CAP-SETUP-FRESH | keep (WS3), the 34 accounts shown on request (D19) | owner: D19 "Show the list (Recommended)" |
| CAP-SETUP-EXISTING | keep, by copy (WS4); a ledger already in a workspace refused (D4); own plugin files copied (WS4b), common plugin packages bundled (WS12) | ADR-0072; owner Q1; Q-B "Own files + popular pkgs (Rec.)" |
| CAP-SETUP-DEMO-MODE | served by CAP-WS-DEMO | — |
| CAP-WS-LEDGER-SWITCH | built (the switcher) | — |
| CAP-WS-MULTI-ROOT-COPY | **cut**: repeat Open your ledger… per ledger (doc) | the orchestrator's "Cut as rare", accepted without objection (owner, 2026-12-17) |
| CAP-WS-SHARED-CONFIG | **cut**: per workspace; files copied by hand | the orchestrator's "Cut as rare", accepted without objection (owner, 2026-12-17) |
| CAP-WS-SWITCH | built; badges, order, type-ahead (WS6) | — |
| CAP-WS-CREATE | keep Blank (WS3); "from settings of <workspace>" **cut** | owner: "Accept all (Recommended)" |
| CAP-WS-PORTABLE | keep: tests only (WS10) | INV-27 |
| CAP-WS-TEST-COPY | keep (WS8), with the named settings files, passwords excepted | owner: Board 7 pick |
| CAP-WS-SECRETS | keep: the list here (WS9), the store EM0 | ADR-0021 |
| CAP-WS-DEMO | keep (WS7), no kept previous copy | owner: "Keep the demo"; Q5 |
| CAP-WS-REGISTRY | keep rename, forget (which also removes the workspace's saved passwords on this computer, Q-A), reveal; **pin cut** | owner: "Accept all (Recommended)"; Q-A |
| CAP-WS-UNAVAILABLE | built; Forget added (WS6) | — |
| CAP-WS-UI-MEMORY | built; purge on forget (WS1) | — |
| CAP-WS-SETTINGS | keep name, folder, documents (shown with Open), settings folder, passwords (WS9); Copy path in a browser | owner; D1 |
| CAP-LEGACY-ADOPT | **change: a docs page** (WS11) plus copy in (WS4) with no lock try; detection, the plan, the lock, copying settings, rules, dashboards and secrets cut | owner: "moving from v0.2.x/v0.3 is a docs page" |
| CAP-DOC-LOCATION | keep: new workspaces `documents/`; copy keeps an inside documents folder, moves an outside one (D6) | owner D6 "Keep the ledger's own (Recommended)" |
| CAP-DATA-SEED | change: nothing seeded into a workspace; shipped dashboards, themes and example rules read from the app's packs (D23) | ADR-0019 content packs |
| CAP-DATA-SEED-REFRESH | **cut**; the demo is replaced on update (WS7) | the orchestrator's "Cut as rare", accepted without objection (owner, 2026-12-17) |
| CAP-DATA-DEMO-GEN | keep: packaging here (WS7) | ADR-0022 |
| CAP-DATA-NEWER-REFUSE | built; "restore backup of run X" **cut** for 0.4 | owner: "Accept all (Recommended)" |
| CAP-DATA-BACKUPS | built (S0074) | owner: "Keep: backups before every write" |
| CAP-DATA-PLUGINS | built (engine); own plugin files copied (WS4b, BL-0202); common packages bundled (WS12, BL-1071); one test (WS10) | owner Q-B |
| CAP-DESK-HEADLESS (not this milestone's row) | WS0b builds the token check for paths; the rest stays BL-0359's | owner D1/T1 |
| Outside: `import.rules.propose_copy_from_v03` (Import IC9, email EI17, EM6's part) | **cut** | owner: "Cut it, doc only (Recommended)" (2026-12-17) |
| Outside: BC19 `dashboards.propose_copy_from` | **cut** | owner Q6 |
| Outside: CAP-WS-COPY-ITEM (BL-0632) | **cut** | owner Q6 |

**Amendments these answers need** (texts in review:L-workspaces/joint-read): ADR-0040 ("Headless LAN mode" → headless mode, token,
picker deferred; plugin execution's stated limit); ADR-0017 (documents kept when inside; a Finder copy refused;
`dashboard-themes/`; the test copy's named list and its rule); ADR-0022 (no previous copy; the notice; INV-25's
amendment with the owner's Q-A); ADR-0021 on `lane/import` (Forget removes the secrets file, Q-A); ADR-0020 and
ADR-0062 (no lock try; Q2); ADR-0007, BL-0359 and ARCHITECTURE.md (the LAN guard's path rule replaced); INV-25 (the
aside folder, the save-journal refusal, the sweep, Forget's secrets file: owner Q-A); INV-26 (narrowed, Q2 and F1;
its corpus test restored, Q-C); INV-03 unchanged (Q-B); IMPROVEMENTS.md entries for the two invariant changes;
shared-layer §2.1 (the departure), §2.8 and §4.3 (path fields in a browser and headless mode), on `lane/import`;
A-import, A-email-import, A-transactions (seams); conventions §1, §4, §5; engine-jobs; capabilities; backlog rows:
the server-side picker (BL-1070), BL-1071, `propose_copy_from_v03` cut (BL-1514, on `lane/import`); BL-0202 kept in L-Workspaces with the owner's
Q-B; the AI Assistant design's seam lines (T10-T13, T23, T28).

---

## Reviews of draft 3 (2026-12-18)
Part A: UX and finance review (review:L-workspaces/review-partA, D1-D23). Part B: technical review (review:L-workspaces/review-partB, T1-T29 and
Q1-Q5). The owner's answers (review:L-workspaces/owner-input, "Owner answers on the Part A / Part B reviews of draft 3"), verbatim:

| Finding | Owner's answer | Where it lands |
|---|---|---|
| D1/T1 headless paths | "Allow with the token (Recommended)" | A.4, B.2a, B.6, WS0b, B.8, B.9 (ADR-0040) |
| D2 starter currency locks | "No currency locks (Recommended)" | A.3, Screen 3, A.8, B.2 Create, B.9 |
| T18 own plugins | "State the limit (Recommended)"; **superseded by Q-B (2026-12-19): own files copied, popular packages bundled** | Screen 2, A.6, B.2 Copy in, WS4b, WS12, B.8, B.9 |
| Q2 path check timing | "Only on the button (Recommended)" | A.4, B.2a, Screen 2 (D8's free folder at the button) |
| D6 documents folder | "Keep the ledger's own (Recommended)" | Screen 2, B.2 Copy in, B.9 (ADR-0017) |
| D19 starter list | "Show the list (Recommended)" | Screen 3 |
| D4/Q1 (orchestrator's call) | refuse copying a ledger already inside a workspace | Screen 2, B.2, B.2a, WS4 |
| T7 (orchestrator: pick in draft 4) | the server refuses a switch while a job runs; the dialog stays open | B.2, B.4, WS2 |

Every finding's fate: review:L-workspaces/draft4-applied.

## Owner's answers on draft 1 (2026-12-17)
| Q | Question | Answer | Where it lands |
|---|---|---|---|
| Q1 | An existing ledger: copy it in, or open it where it is? | "Copy it in (Recommended)" | A.3, Screen 2, WS4 |
| Q2 | The old app's lock during a copy (INV-26) | "Doc only" | Screen 2, A.6 step 1, B.2, B.8, B.9 |
| F1 | A target inside the old app's folder | "Doc only, as picked" | A.6 step 3, B.2, B.8, INV-26 |
| Q3 | AI apps and workspaces | default accepted: window only | A.7 |
| Q4 | The documents folder in Settings → Workspace | default accepted: shown with Open | Screen 8 |
| Q5 | The demo after an update | default accepted: replaced, no previous copy | Screen 4, WS7, ADR-0022 |
| Q6 | BC19 and CAP-WS-COPY-ITEM | "Cut both (Recommended)" | A.9, B.9 |
| — | Proposed cuts: pin, new-from-settings, restore backup of run X, AI step in first run | "Accept all (Recommended)" | Screen 6, A.9, B.9 |

## Owner's review of mock-up 1 and the owner on mock-up 2 (2026-12-18)
| Board | Point | Applied | Where |
|---|---|---|---|
| 1, 5 | No version numbers in UI labels | "Open an existing workspace…"; the guide's link; the docs page's title | A.4, Screens 1, 5, 9, A.6 |
| 1 | Do Open your ledger / Start a new ledger make workspaces? | "Each ledger gets its own workspace." | Screen 1 |
| 1 | The "…" | kept on choices that open a dialog asking for more | A.4 |
| 2 | A file browser of our own? | no; the system's dialog; a typed path in a browser | A.4 |
| 3 | Any string? USP? Fix later? | "Suggest + confirm unknown"; fix = one line (with D2) | Screen 3 |
| 5 | "…or forget it first." | reworded; where Forget is | Screen 5 |
| 6 | Where does the list open? | below the workspace button (as built) | Screen 6 |
| 7 | Rules and dashboards not copied | "Copy settings too" | Screen 7, B.2 |
| 8 | Where are the files? | one workspace folder; the Settings rows | A.1, Screen 8 |
| mock-up 2 | Headless file picking | "Path field now, picker later" | A.4, B.2a, B.9 (BL-1070) |

## Technical re-read of draft 4 (2026-12-19)
review:L-workspaces/tech-reread-draft4 (IMP-0124: T1-T29, Q-A..Q-D). The owner's answers (review:L-workspaces/owner-input, last section), verbatim:

| Q | Owner's answer | Where it lands |
|---|---|---|
| Q-A INV-25 (T2, T15) | "As written + Forget (Rec.)" | Screen 6 Forget…, B.2 (forget, Settings and secrets), B.3, WS9, B.9; review:L-workspaces/joint-read A6, A3, A19 |
| Q-B INV-03 own plugins (T3) | "Own files + popular pkgs (Rec.)" | Screen 2, A.6, B.2 Copy in, B.5, B.6, WS4b, WS12, WS10, B.8, B.9; review:L-workspaces/joint-read A11 |
| Q-C INV-26 test (T4) | "Restore both (Rec.)" | WS4; review:L-workspaces/joint-read A7 |
| Q-D headless plugins (T8) | not asked: WS0b's security red team, the owner only if High | B.2a, WS0b, B.8; review:L-workspaces/joint-read A1 |
| Reviewer's question 1 (orchestrator) | "Nothing was written." only for a job still queued | A.4, Screens 2-3, B.2 Cancel |
| Reviewer's question 2 (orchestrator) | a queued or running create/copy blocks a switch, never dropped | B.2 "A single rule for a running job" |

Every finding's fate: review:L-workspaces/draft5-applied.

## Changed at the commit (S1026, 2026-12-19)
- **Screen 8's password dialog** (S1505's finding on `lane/import`; the orchestrator's decision): A-email-import has no
  "Save password" button. Enter… and Change… open a rule's settings dialog at Password, whose button is "Save rule ⌘↵"
  (Screen 8; WS9 now depends on EM10). Board 8's drawn dialog differs; the text wins.
- **Backlog numbers:** the server-side picker is BL-1070; BL-NEW-PLUGINS is BL-1071; the `propose_copy_from_v03` cut
  is BL-1514 on `lane/import` (S1505).
- **The joint read** (review:L-workspaces/joint-read; 4 High, 10 Medium, 9 Low): no question needed the owner; each seam
  is settled by an owner answer quoted above or by an ADR. Its amendments on `next` are applied by S1026 (ADR-0040,
  ADR-0017, ADR-0022, ADR-0020, ADR-0062, INV-25 with the owner's "As written + Forget (Rec.)", INV-26 with "Doc only",
  "Doc only, as picked" and "Restore both (Rec.)", conventions, BL-0359, ADR-0007, ARCHITECTURE.md, the backlog,
  capabilities, A-transactions, engine-jobs, IMPROVEMENTS.md); those on `lane/import` by S1505. The conventions
  entries it adds are its A9 (conventions §1, §4, §5).
