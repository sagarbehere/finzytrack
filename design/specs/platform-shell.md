# Platform and shell: design

- **Status:** picked. Draft 2 of the Platform and shell note, after a technical review (T1-T19) and a UX review of the
  boards (D1-D29); the owner answered its seven questions on 2026-12-26 (quoted in §0); committed by S1036. Where the
  text and a board differ, the text wins.
- **Mock-up:** [`verticals/assets/platform-shell/mockup.html`](verticals/assets/platform-shell/mockup.html) (mock-up 2;
  invented data; yellow notes explain each choice); its boards are listed in
  [`verticals/assets/platform-shell/README.md`](verticals/assets/platform-shell/README.md).
- **What this is:** the roadmap's "Platform work, scheduled when a lane or a user needs it" (roadmap §1) as slices, an
  order tied to the lanes, the screens that still needed a design, and the answers. A short design, not a full
  vertical: it has no Part A / Part B split.
- **Read at:** `next` at `a1bf9558`; Tauri in its 2.12.3 source and `tauri-utils` 2.10.1 (the versions
  `shell/src-tauri/Cargo.lock` pins).
- **Capabilities:** CAP-DESK-STARTUP, CAP-DESK-HEADLESS, CAP-DESK-ZOOM, CAP-DESK-CLI, CAP-DESK-CACHE-RESET (cut),
  CAP-DESK-INSTALLERS, CAP-DESK-LICENSE-NOTICES, CAP-NOTIFY-STARTUP (cut), CAP-NOTIFY-ERRORS, CAP-APP-OFFLINE.
- **ADRs relied on:** ADR-0007 (Tauri shell, sidecar), ADR-0040 and its amendments (the shell token, the caller gate,
  headless; amended 2026-12-26 by this design), ADR-0019 (amended 2026-12-26: the startup gate cut), ADR-0054 (two
  processes), ADR-0056 (packaging), ADR-0062 and ADR-0063 (one instance, recover first), ADR-0072 (parity).
- **Neighbour designs:** L-Workspaces (WS0's dialogs and opener live in this window; Forget on the problem card;
  the Welcome), L-Assistant (SafeMarkdown is its AS2; Settings → Backups and logs; Settings → About's links), S-K (K4's
  command line; AI apps on a server), the user-docs structure ([`user-docs.md`](user-docs.md): the Platform docs slice).

---

## 0. The owner's questions and answers

Each question marked **Cheapest**, **Cleanest** and **Recommended**. The options not picked stay here as the record of
what was rejected and why.

**The owner's answers** (2026-12-26, question dialog, verbatim labels):
- Q1 window origin (reopening 2026-11-30's option 1 with F1-F3): "D: Tauri's protocol (Rec.)" (after the half-day
  spike; A if the spike fails).
- Q2 headless order: "A: AI apps first (Rec.)".
- Q3 browser sign-in: "A: Session cookie (Rec.)".
- Q4 startup migration gate: "A: Cut it (Rec.)".
- Q5 window failures: "A: Reload menu (Rec.)". Q6 outside links: "A: Our own list (Rec.)". Q7 offline: "A: One test
  (Rec.)".

### Q1. Where the desktop window loads the app from (this reopened a premise of the 2026-11-30 decision)

On 2026-11-30 the owner chose "option 1": the window loads the app from the sidecar (`http://127.0.0.1:<port>/`),
whose bundle files are served without the token (`design/inbox/answered/20261130-window-origin-and-the-caller-gate.md`;
ADR-0040 amendment of 2026-11-30). That question did not know three facts found in Tauri's source (§1.2): with option 1
the window gets **no CSP from `tauri.conf.json`** (F1), **loses every setting the page keeps at each launch** while the
port is picked fresh (F2), and **needs a "remote" capability** for every Tauri feature (F3). Option 2 of that question
removes all three. A premise of the earlier decision had changed, so the owner chose again with the facts.

- **A. Keep option 1, with a stable port per installation.** The shell keeps a port in its app folder and reuses it
  at each start and each restart; F2 is fixed, F1 by the sidecar's CSP header (needed by headless anyway), F3 by a
  remote capability. Neighbours: the port must never be 8001 (the owner's running v0.3; the dev plugin already refuses
  it); a saved port that is taken needs its own start outcome (pick another, and tell the user once that the window's
  settings were reset); links Finzytrack hands to AI apps (`--ui-origin`) change when the port changes. About 0.5 d
  more than C, inside the supervisor's first slice. **The fallback if the spike fails.**
- B. Keep option 1 and move the page's settings into the sidecar's app files. Settings survive any origin; F1 and F3
  remain as in A; the theme must reach the page before its first paint; a restart on a new port still reloads the
  page. About 1.5-2 d more than A.
- C. Keep option 1 as it is (port 0). **Cheapest.** Theme, widths and table columns reset at every launch, and the
  lost-edits notice never shows after a quit or a crash.
- **D. Revisit: option 2, the page from Tauri's own protocol. Picked** (after the spike). The window loads the app from
  the shell's bundle (`tauri://localhost` on macOS and Linux, `http://tauri.localhost` on Windows: Tauri's
  `src/protocol/mod.rs`, `origin`), so it gets `tauri.conf.json`'s CSP (F1 gone), a stable origin whatever the port
  (F2 gone; a restarted sidecar on a new port does not reload the page, so the page itself survives a restart), and
  Tauri's local capability (F3 gone); the shell page and the app share one origin, so the shell pages can follow the
  user's theme. Costs, checked: the sidecar answers the CORS preflight for exactly that one origin per platform without
  the token (today `backend/src/app/api/callers.py`: "There is no CORS: a preflight carries no token and is refused"),
  a new token-less answer and so a security surface; the API client takes its base address from the shell instead of
  `window.location.origin` (`frontend/src/main.ts`, the `options` line); the acceptance harness gains a cross-origin run
  to test that path; the links handed to AI apps (`--ui-origin` accepts only `http`/`https` on loopback, `main.py`
  `_ui_origin`) have no window address to name on the desktop, so they become null there or need a new form (decided in
  SH1b-1); headless in a browser still needs the sidecar to serve the bundle with its CSP header (BL-0324). Not proven
  yet: that WebKit, WebView2 and WebKitGTK let a page on the app's scheme call `http://127.0.0.1` with a preflight and
  keep its storage across launches; the half-day spike (SPK) settles it before any build. **Cleanest:** one origin
  owned by the app, the CSP from one place, nothing about the window depends on the port.
- **Recommended: D, after the half-day spike; A if the spike fails.** D removes three problems at their cause and lets
  the page survive a restart, for the same total work as A (§2.7); its one new surface, a preflight answer for one
  exact origin, is smaller than option 1's token-less file serving, which D needs only for headless.

### Q2. Headless: which half first, and what the first half leaves out

- **A. AI apps first (HL1), the browser later in Platform (HL2). Picked.** HL1 serves no page and opens no network
  port: Hermes runs a local command as an MCP server (its docs: stdio servers under `mcp_servers` in its config file,
  with a filtered environment), so the existing bridge with `--key-file` works and no token question arises. What the
  owner accepts until HL2: AI app keys are made and changed with the command line only while Finzytrack is stopped
  (S-K §8); there is **no screen on the server to review or undo the AI's changes**: only an AI app can list them and
  propose an undo (`changes.list` and `changes.propose_undo` are open to AI apps), or you read the workspace folder
  (under git if you keep one); and the service must finish a running save when systemd stops it (HL1 makes the stop wait
  for it, with a test). **Cheapest** route to the owner's own setup.
- B. Both together (HL1 + HL2, one design, one security red team). **Cleanest:** headless reviewed once, with the
  review screen from day one; Hermes waits until after L-Workspaces' path checks (WS0b) and the browser sign-in.
- C. The browser half after v0.4. Against the owner's 2026-12-01 requirement ("self-hostable … just as v0.3 can do
  today").
- **Recommended: A.** It delivers the setup the owner asked for "right after U2-11" (2026-12-12) without waiting for
  the browser work; its gaps are stated and close with HL2 inside v0.4.

### Q3. How a browser keeps its sign-in to a headless Finzytrack (BL-0359 item 2)

The access token is long-lived, reachable from the internet behind the proxy, and opens everything. Browser storage
(`localStorage`) belongs to the whole origin, so under a reverse proxy that serves Finzytrack under a path
(`https://host/finzytrack/`) every other page on that host can read it. BL-0359's own sketch presumed a `Secure`
cookie.

- **A. Exchange the token once for a short-lived session in an `HttpOnly; Secure; SameSite=Strict` cookie,** plus a
  fixed custom header the page sends on every API call (a cross-site page cannot add it without a preflight, which is
  refused). The access token is typed on the sign-in page and never stored; no script can read the session; sign-out
  ends it on the server. Needs HTTPS beyond `localhost` (a `Secure` cookie is not kept over plain HTTP); plain HTTP
  works only through an SSH tunnel to `localhost`. A second gate rule beside the desktop's header. **Cleanest and
  Recommended. Picked.**
- B. The page stores the access token and sends the desktop's `X-FT-Token` header. **Cheapest** (one gate rule), but
  the long-lived key sits at rest in the browser profile, readable by every page on the origin. (Draft 1's argument
  that "page scripts can already read it on the desktop" was wrong: the desktop token is made fresh at each launch,
  reachable only on loopback, and never stored.)
- C. Exchange the token for a short-lived session token the page keeps in its storage and sends as the header. One
  gate rule; the stored secret expires; still readable by any script on the origin.
- **Recommended: A.** The one secret that opens a server from the internet should never be readable by a script; the
  cost is one cookie rule and HTTPS, which the self-hosting page requires anyway.

### Q4. CAP-NOTIFY-STARTUP's migration gate (§4)

- **A. Cut it; build the migration framework and gate with the first format change in a v0.4.x.** **Cheapest and
  Cleanest** (no mechanism without a consumer). **Picked.**
- B. Build the one migration framework (L10-10) and the gate now, with no task to run (about 2-3 d).
- C. Keep the row `planned` and decide later (a release-blocking row with nothing to build).
- **Recommended: A.** Nothing in v0.4.0 needs a consented migration (§4 lists every versioned file), and a framework
  designed before its first real migration is designed blind.

### Q5. The window's own failures (BL-0096)

- **A. The cheap form:** "Reload window" in the menu on all three systems, always working, and the shell page "This
  window could not load its page." **Cheapest of the options that help** (0.5-1 d). No "was reloaded" notice: the user
  reloaded it. **Picked.**
- B. BL-0096 in full: find a crashed or frozen page by itself (a spike per OS, a heartbeat), reload it, then say so
  once, as information. **Cleanest** (1.5-2 d more).
- C. Defer all of it (v0.3 had nothing). **Cheapest.**
- **Recommended: A.** A frozen page is rare; a reload the user can always reach covers it at a third of B's cost.

### Q6. Which outside addresses the desktop window may open

- **A. A fixed list of Finzytrack's own addresses:** the docs site, the website, the project's repository pages
  (Source, Discussions, Report a problem with the diagnostics filled in). **Cleanest and Recommended. Picked.**
- B. The docs site only; other addresses shown with Copy. **Cheapest.**
- C. Any `https` address after a question. Flexible, but a question users learn to click through.
- **Recommended: A.** Settings → About's designed links need more than the docs, and a fixed list keeps the shell from
  opening anything an AI answer or a ledger puts in front of it. L-Workspaces' WS0 says its opener opens "never a file
  or a URL"; A is a second, separate permission for this list only (§9).

### Q7. CAP-APP-OFFLINE (it was pending this design pass, ADR-0072 decision 1)

- **A. Keep it as one acceptance flow** with the network blocked (every screen opens; prices and AI say they need the
  network). No new UI, 0.25-0.5 d. **Recommended. Picked.**
- B. Defer it (new, no finding). **Cheapest.** *Cleanest:* A and B are equal in design; A adds a test, not a mechanism.
- **Recommended: A.** Fonts and assets are bundled already; the flow keeps that true cheaply.

---

## 1. What the platform must deliver, and what users see

v0.3's platform (its `desktop/launcher.py`): a pywebview window on a **fixed port**, a wait of up to 180 s for the
backend **with no window**, Ctrl/Cmd +/−/0 zoom kept in the page's storage, a webview cache wipe after an upgrade,
closing the window quits the app (the launcher then stops the backend), `--headless`, and the CLI options `--config`,
`--host`, `--port`, `--ledger-file`, `--log-level`, `--debug`. No update check, no supervisor, no authentication on
headless.

For v0.4 parity (ADR-0072), users see: a desktop app that opens at once, says what it is doing, survives a crash or a
hang with a way on, and quits without cutting a save unless the user chooses Quit anyway; the boot states, notice
band, bell and toasts they already know (built); headless mode for an AI app on a server and for a browser, behind a
token; safe AI text; logs and Copy diagnostics that never carry amounts, names or paths; installers and a server-only
package with the licence notices; no auto-update (CAP-DESK-AUTOUPDATE and CAP-SET-UPDATE-CHANNEL are deferred, owner
2026-12-03: "Okay to both.").

### 1.1 Where the shell stands today (checked at `a1bf9558`)

- `shell/src-tauri/src/main.rs`: "An empty window over the frontend bundle, `--smoke-test` …, and one shell per user
  account; the sidecar and updater arrive with their slices." No supervisor. `instance.rs`: the single-instance
  plugin, whose forward drops the arguments. `capabilities/default.json`: `"permissions": []`. `Cargo.toml`: `tauri`
  and `tauri-plugin-single-instance` only.
- `backend/src/app/main.py`: `--app-local-data`, `--app-cache`, `--port` (default 0), `--workspace`, `--session-id`,
  `--shell-token-env` (required to serve), `--ui-origin`, `--engine-venv` (development and tests) and test-only
  `--frozen-clock`; no `--host`, no `--headless`; binds loopback only; serves no files. **Six start refusals** exit 2
  with one line: `msg:start.app_folder`, `.app_folder_shared`, `.app_folder_not_private`, `.app_folder_unchecked`,
  `.instance_lock`, `.already_running` (`platform/adapters/app_folder.py`, `instance_lock.py`).
- The owner runs v0.4 through `scripts/dev_launch.py`: the sidecar plus Vite's **dev server**, each on a port the
  system picks per launch; the dev server sends no CSP.
- No screen renders markdown or HTML from data on `next` or the four lane branches (git grep for `v-html`,
  `markdown-it`, `dompurify`).

### 1.2 Three facts that changed the plan (confirmed by the technical review)

- **F1. With option 1 the desktop window gets no CSP from `tauri.conf.json`.** Tauri sets the configured CSP header
  only on its own asset protocol (`src/protocol/tauri.rs`, where the asset's `csp_header` becomes the
  `Content-Security-Policy` header) and injects it only into `data:` URLs (`src/manager/webview.rs`, the
  `webview-data-url` branch); `frontend/index.html` has no CSP `<meta>`. Under option 1 the sidecar's header (BL-0324)
  would be the desktop's only CSP.
- **F2. A port picked fresh at each launch loses the page's settings.** The page keeps the theme, sidebar width, table
  columns and the lost-edits flag in browser storage (`frontend/src/platform/storage.ts`, used by `app/shell/theme.ts`,
  `sidebarWidth.ts`, `tableSettings.ts`, `unsavedFlag.ts` and `components/app/table/tablePort.ts`); storage belongs to an origin, which includes the port.
- **F3. Under option 1 every Tauri feature in the window needs a "remote" capability** (`tauri-utils`
  `acl/capability.rs` `CapabilityRemote`). It does not need a stable port: a URLPattern such as `http://127.0.0.1:*`
  matches any port (the URLPattern standard; Tauri parses `remote.urls` with the `urlpattern` crate, `tauri-utils`
  `acl/mod.rs`, `RemoteUrlPattern::from_str`), and a capability can be added at run time (`Manager::add_capability`,
  behind the `dynamic-acl` feature, which is in Tauri's default features). The port wildcard itself is not covered by
  Tauri's own tests; a unit test in the slice confirms it (only on A).

---

## 2. The Platform items

Weights by PROCESS.md §3's review budget. Estimates are agent days of build, before review rounds. "Screen" names the
mock-up's board. Where Q1's answer changes a slice, both forms are given: D (picked) and A (the fallback if the spike
fails). Each slice has its backlog row (§2.8).

### 2.1 The desktop shell (the roadmap's "supervisor, with Reveal")

| # | Item | What it is | Who needs it, and when | Weight | Estimate | Screen |
|---|---|---|---|---|---|---|
| SPK | Origin spike (Q1 D) | On macOS, Windows and Linux: a page on the app's scheme calls `http://127.0.0.1:<port>` with a preflight and a token header and reads the real answers, a streamed one included (each answer carries `Access-Control-Allow-Origin` for exactly the app's origin; the preflight names the allowed methods and headers), and keeps its storage across launches. If it fails on any system, the slices take their A form | Before SH1b-1 | Light (spike, not shipped) | 0.5 d | no |
| SH1b-1 | The supervisor's start | The shell makes the token, spawns the sidecar off the main thread, reads `FT_READY`, opens the window, injects `window.__FT_SHELL__` (frozen; the script checks the window's origin first, since Tauri runs it on every top-level navigation, in the main frame only except on Windows, where subframes get it too: Tauri's `src/webview/mod.rs`, `initialization_script`), blocks navigation off the app's origin. **D:** the window loads the app from Tauri's bundle; the API base comes from the shell; the caller gate answers the preflight for exactly the app's origin; `connect-src` gains the sidecar; the AI apps' change links (`--ui-origin`) get their desktop form or become null. **A:** the window loads from the sidecar, which serves the bundle by an allowlist with the CSP header (BL-0324's and BL-0095's obligation), `no-cache` on the page and long caching on hashed files, the cap on token-less answers in flight (S0299 R2-4), the stable port, the remote capability, and BL-0071's bundle part (the harness loads the page from the sidecar). Both: on Windows the socket gets `SO_EXCLUSIVEADDRUSE` (§8) | Every desktop user; WS0's dialogs and reveal live in this window; the owner's macOS acceptance run | Full (security surface) | D: 2-2.5 d · A: 3-3.5 d | no |
| SH1b-2 | The shell page and the start's edges | The shell page (boards 1, 2): starting, still starting, the six start refusals in the window, a relaunch that finds the last run still closing (it waits by itself); the sidecar exits when its stdin closes, on every OS (BL-0073's parent-death exit, the same signal as SH2's stop); the app folder made private before any window (S0323 V2-1: on Linux and Windows Tauri's webview makes its data folder before the setup hook) | Every launch | Full (security: the app folder's privacy) | 1.5-2 d | boards 1, 2 |
| SH2 | Quit and close | Closing the window quits Finzytrack on all three systems, as v0.3 did (the shell takes Tauri's `CloseRequested`, which it can prevent); then `confirmLeaveAll()`, `POST /api/app/quiesce`, the stop only after `DONE`, a changed confirmation shown again and never re-sent. **The stop is "close the sidecar's stdin" on every OS** (BL-0296: Windows has no SIGTERM, `Popen.terminate()` is `TerminateProcess`; SIGTERM stays for POSIX service managers). After `DONE` the shell waits the display delay, then ends the sidecar's process group itself and exits (no Quit now button: `DONE` means no save runs) | Every quit | Full (data: tests that a quit cuts a save only by Quit anyway, and that the next start recovers it) | 1.5-2 d | board 6 |
| SH3 | Crash, hang and the restart | Restart with backoff on the same token (D: any free port; A: the stable port); a hang found by the health probe with a limit from the probe's own history; "three in a row" counts restarts that end before the workspace is open again (reaching it resets the count; no timer); the stopped page with a next step per cause; Quit and ⌘Q during a restart or after a stop quit at once, after the page's unsaved guard. **A hang judged during a save can cut it, and what the page then says is a write outcome:** SH3 needs the window's "Checking whether your change was saved" (BL-0355, with BL-0092's messages); until that lands with Accounts' first save screen, SH3 brings it for the window's existing writes (Undo, the AI apply). Must-not-pass test: a restart judged during a save never yields a false "saved" or "not saved" | Every desktop user | **Full + data-safety red team** | 2.5-3 d | boards 3, 4 |
| SH3w | The window's own failures, cheap form (Q5 A) | "Reload window" in the menu on all three systems, in the `?` list and the key registry; the shell page "This window could not load its page." | Rare | Light | 0.5-1 d | board 5 |
| SH4 | CLI, forward, zoom | The shell's `--workspace`, `--app-root`; the forwarded launch's path opened as a switch; "already running with another data folder" (BL-0335); zoom with Ctrl/Cmd +/−/0 by **our own key handler**, remembered (Tauri's zoom script keeps its own `let zoomLevel = 1`, `src/webview/scripts/zoom-hotkey.js`, so a restored level would put its keys out of step; its option stays off); WebView2's browser keys (BL-0528) | Power users, docs, v0.3's zoom | Full (BL-0335: the red team joins when forwarded arguments act) | 1.5-2 d | board 7 |
| SH5 | Outside links (Q6 A) | A second opener permission for the fixed list only; then the notices' Learn more (BL-0368), About's links, "Read the guide", the AI page's "What is shared with the AI service", the stopped page's Report a problem… | The desktop window (a browser opens links already) | Full (security surface) | 1 d | boards 4, 7 |
| — | Reveal, dialogs, open a folder | **L-Workspaces WS0** (designed: reveal any path, open only the workspace folder and `.finzytrack/`, never a file or URL). It comes after SH1b-1: its dialogs live in the window | — | — | — | — |

**Packaging and test changes these slices carry**, by Q1's answer:
- **The CSP's one source** stays `tauri.conf.json`'s `app.security.csp`, read today by `vite preview`
  (`frontend/vite.config.ts`) and `scripts/tests/test_shell_config.py`. The sidecar's header (headless on D; the
  desktop and headless on A) reads a copy made at build time, with a test that the copy equals the source plus the
  header-only `frame-ancestors 'none'`. The acceptance harness tests `vite preview`'s header, not the shipped path, so
  each answer adds one test on the shipped path (D: the smoke test sees a CSP violation report from the Tauri page; A:
  the sidecar's header).
- **A only:** `frontendDist` becomes the shell page alone; `shell/sidecar/build_sidecar.py` (which ships no frontend
  today) adds the built frontend to the sidecar tree; `smoke.rs`'s check that the bundle embeds the frontend's
  `index.html` (its `asset_resolver().get("index.html")` check) becomes "the shell page loads and the sidecar serves
  `index.html`"; `packaged.yml` runs it.
- **D and A:** HL3's server package ships the frontend build; `smoke_packaged.py` checks it.

### 2.2 Headless mode (BL-0519, BL-0359, BL-0362)

| # | Item | What it is | Who needs it | Weight | Estimate | Screen |
|---|---|---|---|---|---|---|
| HL1 | Headless for AI apps (Q2 A) | `--headless` with no shell and no page: loopback only, a token made and never handed out, so the window API is closed; AI apps through the existing bridge and run file (`bridge.py` reads it for every request and trusts it only when owned by this OS user with no group or other bits, so Hermes must run as the same user); S-K's K4 (`finzytrack agents …`, only while Finzytrack is stopped); **a stop from the service manager (SIGTERM) quiesces first** (today a SIGTERM ends the server and closes the engine, which cuts a save before its commit point, failure-modes M7), with a test; a systemd unit example; `finzytrack status`; the bridge's cached tool list while the app is down (BL-0519; not built: `bridge.py` has no catalogue); user docs per client; CLI texts in §3.3 | The owner's Hermes setup (BL-0519). Hermes runs stdio MCP servers (§8), so S-K §4.3's Bearer-over-HTTPS fallback is not needed | Full + security red team | 2-3 d | board 10 (text, §3.3) |
| HL2 | Headless in a browser | BL-0359: `--host`, allowed `Host` names, the trigger is headless mode itself (decided); the sidecar serves the bundle with its CSP header (BL-0324; on A this exists from SH1b-1); the sign-in page and its session (Q3 A: the session cookie); a refused start for an access token shorter than 32 characters or not of the token's shape; sign-out in the workspace menu and in ⌘K; WS0b's headless tests; BL-0071's bundle part on D; the "Self-hosting on a VPS" page | The owner's 2026-12-01 requirement; after WS0b | Full + security red team | D: 3-4 d · A: 2.5-3.5 d | board 8 |
| HL3 | Server-only package | BL-0362, with the frontend build inside | Release time | Light (tooling) | 1.5-2 d | no |

### 2.3 Safe markdown

Only the AI Assistant renders markdown (no notes, dashboard or investment text does; checked in A-accounts, B-*,
I-investments, A-transactions). It is L-Assistant's AS2 (Full, INV-09, 1.5-2 d, before the chat UI AS3a), which
already reads "SafeMarkdown (if not built)". This design hands SafeMarkdown to AS2 and keeps the CSP with SH1b-1 (the
desktop) and HL2 (headless). **Stated limit:** the owner's runs through the dev launcher (Vite's dev server) have no
CSP; SafeMarkdown is the defence that matters there.

### 2.4 Logging and diagnostics

| # | Item | What it is | Who needs it | Weight | Estimate |
|---|---|---|---|---|---|
| LG1a | Backend half | BL-0093 and BL-0099: `POST /api/app/client-log`, `correlation_id` and `ws` bound per request, the live level through the log's callback (L11-03), raw engine text never a plain `str`, the shell's `shell.jsonl` | Settings → Backups and logs; AS14 | Full (a new input) | 1.5-2 d |
| LG1b | Frontend logger | `platform/logger.ts`, `no-console`, global handlers | Same | Light | 1 d |

**Which logging design wins:** ARCHITECTURE §6A says a time-limited debug mode (24 h) that may add account names, and
rotation of 10 MiB × 6 (built so in S0039's `LogSettings`: 10 MiB, 5 backups); L-Assistant's accepted Settings design
says a lasting level "Errors · Warnings · Info · Debug" where Debug "adds timings and codes, never amounts, names or
texts", and "Largest log file [5] MB · Old log files kept [3]". **The L-Assistant design wins** (agent decision; the
owner may overrule): it is the newer owner-accepted design and the safer one. ARCHITECTURE §6A carries a note; LG1a
changes `LogSettings`' defaults and the rest of §6A.1 and §6A.3 (BL-0093).

### 2.5 Boot and notice leftovers

| # | Item | What it is | Weight | Estimate | Screen |
|---|---|---|---|---|---|
| BT1 | Small batch | Copy diagnostics on the boot problem cards, from the window's own summary (built, `app/errors/diagnostics.ts`), so it no longer waits for §6A.4's route (BL-0333's last open way out besides the deferred Locate); BL-0369 (focus lost when the band withdraws a focused line); BL-0664 (the toast's success icon) | Light | 0.5-1 d | board 9 |
| OFF | Offline flow (Q7 A) | One acceptance flow with the network blocked | Light | 0.25-0.5 d | no |

The problem card's **Forget** is L-Workspaces' (its Screen 9, slice WS6); board 9 draws it for completeness.

### 2.6 Release, hardening and rows to name

- **Installers and licences:** CAP-DESK-INSTALLERS, CAP-DESK-LICENSE-NOTICES; BL-0044, BL-0051, BL-0053, BL-0086;
  BL-0085 (the owner's legal advice). Light, about 2-3 d, at the v0.4 exit.
- **User docs rows that land with these slices:** BL-0336 (one Finzytrack per user account) with SH1b-2; BL-0157
  (opening a ledger runs its plugins) with the first desktop open and HL2's self-hosting page. The Platform docs slice
  (§2.8) writes the rest of [`user-docs.md`](user-docs.md)'s Platform pages.
- **Rows these slices close or depend on:** BL-0095 (SH1b-1, SH1b-2, SH2, SH3), BL-0073 (SH1b-2), BL-0296 (SH2),
  BL-0092 and BL-0355 (SH3), BL-0096 (SH3w), BL-0071 (HL2 on D; SH1b-1 on A), BL-0324 (HL2 on D; SH1b-1 and HL2 on
  A), BL-0103 (recovery before any open: largely built in S0179-S0191 by its notes and still `open`; a restart's boot
  relies on it, so its status needs a check).
- **Security and invariant enforcement** still open at Platform: BL-0004, BL-0029, BL-0030, BL-0031, L11.M-3, L11.M-8,
  BL-0553, BL-0554, BL-0329 and L9-10. One batch per kind before the Platform exit.
- **Tooling and flakes:** already queued; unchanged.
- **Platform rows that are write core, not shell** (CAP-DATA-WRITE, -MULTIFILE, -EXTERNAL-EDIT, -ENGINE-JOBS, -MIRROR,
  -WRITE-GATE, CAP-WS-RECOVER-FIRST, CAP-ACT-PAGE): status checks at the exit. CAP-NOTIFY-ERRORS reads `partial` with
  its three rows done: a status check.

### 2.7 Totals

| Slice | D (picked) | A (fallback) |
|---|---|---|
| SPK | 0.5 | — |
| SH1b-1 | 2-2.5 | 3-3.5 |
| SH1b-2 | 1.5-2 | 1.5-2 |
| SH2 | 1.5-2 | 1.5-2 |
| SH3 | 2.5-3 | 2.5-3 |
| SH3w | 0.5-1 | 0.5-1 |
| SH4 | 1.5-2 | 1.5-2 |
| SH5 | 1 | 1 |
| HL1 | 2-3 | 2-3 |
| HL2 | 3-4 | 2.5-3.5 |
| LG1a + LG1b | 2.5-3 | 2.5-3 |
| BT1 | 0.5-1 | 0.5-1 |
| OFF (Q7 A) | 0.25-0.5 | 0.25-0.5 |
| **Total** | **19.25-25.5** | **19.25-25.5** |

Plus at release time HL3 (1.5-2) and the installers (2-3): 3.5-5 more. SafeMarkdown (AS2, 1.5-2) is counted in
L-Assistant. If the spike fails after its half day, A's total stands and the spike's half day is spent.

### 2.8 The backlog rows (S1036)

| Slice | Row | Slice | Row |
|---|---|---|---|
| SPK | BL-1110 | SH5 | BL-1117 |
| SH1b-1 | BL-1111 | HL1 | BL-1118 |
| SH1b-2 | BL-1112 | HL2 | BL-1119 |
| SH2 | BL-1113 | HL3 | BL-0362 (the row is the slice) |
| SH3 | BL-1114 | LG1a | BL-1120 |
| SH3w | BL-1115 | LG1b | BL-1121 |
| SH4 | BL-1116 | BT1 | BL-1122 |
| | | OFF | BL-1123 |

Each slice row names the existing rows it closes; those rows keep the requirements and are closed by the slice.

---

## 3. The boot and notice screens

### 3.1 Built (checked)

| Screen | Where | State |
|---|---|---|
| Boot states inside the shell (owner's "Boot states B") | `frontend/src/app/boot/*` | starting, checking for unfinished saves, opening, welcome card, every problem in the server's words, unreachable with Try again |
| Problem cards | `app/switch/ProblemCard.vue`, `view.ts` | Retry, Keep the files as they are now, Open another workspace; Copy diagnostics missing (BT1); Forget added by L-Workspaces WS6 |
| Quit card | `app/quit/QuitScreen.vue` | the server's text, Quit anyway… after the display delay, "Finzytrack is closing." |
| Notice band, bell, toasts, load-errors dialog, drive, lost-edits and undone-save notices | `app/shell/*`, `app/notices/*`, `unsavedFlag.ts` | built |
| Welcome | L-Workspaces WS5a | designed and accepted |

### 3.2 Missing before this design, drawn on mock-up 2

Texts existed in `design/specs/failure-modes.md` and the backend; the design (where, which buttons, which keys) did
not. Where these texts differ from failure-modes' rows, these win.

1. **Starting** (shell page, board 1): "Starting Finzytrack…"; after the display delay "Still starting…" with Copy
   diagnostics and Quit. What bounds a hang before the service is ready: no fixed time; the shell keeps how long its
   last starts took and judges a start that runs far past them as hung (then board 4); until it has that history, the
   user has Quit and Copy diagnostics.
2. **Cannot start** (shell page, board 2): the six refusals; folder refusals add Show in Finder (Explorer, Files) and,
   with SH5, Learn more. A relaunch that finds the last run still closing says "Finzytrack is still closing from last
   time. It opens by itself when that is done." and retries by itself; if it never ends (a process stuck on a dead
   disk), the card keeps Quit and Copy diagnostics, and after the display delay adds "If this does not end, restart your
   computer."
3. **Restarting** (in the window, board 3): the cause on the card, not a band line; a save that was running gets "A save
   was running. Finzytrack checks whether it was saved when it starts again; Activity shows the result."; afterwards
   one bell entry with the cause. Edits open in the page: on D the page stays, so edits on the page survive unless the
   boot card replaced it (a dialog's typed text is lost); on A they are lost; in both, the lost-edits notice shows **at
   once** when the workspace is open again, and drafts are kept on disk anyway (conventions §6: "A draft is kept on
   this computer … a restart keep[s] it").
4. **Stopped** (shell page, board 4): a next step per cause; Restart, Copy diagnostics, Report a problem… (with SH5;
   before it, the address with Copy), Quit; "A save was running…" when one was.
5. **This window could not load its page** (shell page, board 5): Reload window, Copy diagnostics, Quit.
6. **Closing** (board 6): "Finzytrack is closing." without "Everything is saved." (false after Quit anyway or a
   Discard), and no Quit now: the shell ends a lingering service itself after `DONE` and the display delay.
7. **Shell notices** (board 7): "already running with another data folder" with its next step; a settings-reset notice
   (A only, when the saved port was taken); "was reloaded" is not shown (Q5 A: the user reloaded it).
8. **Headless sign-in** (browser, board 8): drawn for Q3 A, with its states: signing in, wrong token, the server's
   token changed, the server does not answer, plain HTTP, Show/Hide on the field, "Remember on this browser" (on: the
   cookie is kept until the server ends the session, at most 30 days after sign-in; off: the browser drops it when it
   closes; either way the server also ends a session after an idle limit HL2 fixes: the "short-lived" of Q3 A), and the
   narrow (phone) width.
9. **Boot problem card** with Forget (L-Workspaces) and Copy diagnostics (board 9).

### 3.3 HL1's command-line texts (board 10)

```
$ finzytrack --headless --workspace ~/books/household
Finzytrack 0.4.0 is running for AI apps on this computer. It has no window.
Workspace: household. Stop it with Ctrl-C or with your service manager.

$ finzytrack status
Finzytrack is running for AI apps. Workspace: household. AI apps: allowed.

$ finzytrack agents allow on        (while Finzytrack runs)
Finzytrack is running. Stop it first, then try again. AI apps are managed only while Finzytrack is stopped.

$ finzytrack agents create Hermes --may change --per-hour 30 --config server
Made a key for Hermes. It is shown once. Keep it in a file only you can read, and point Hermes at that file.
<the key>

(a stop while a save runs)
Finishing a save before stopping…
Stopped.
```

The `agents` texts follow S-K §8 (its "Use Settings, AI apps … or stop Finzytrack first" becomes the line above while
there is no Settings on the server).

### 3.4 Decisions this design makes (agent; the owner may overrule)

- **One shell page** for the shell's own states; it follows the system's light or dark setting (on D it can follow the
  user's own theme choice, being on the app's origin).
- **One word for trying again:** "Try again" on the shell pages; "Restart" on the stopped page (it restarts); "Retry"
  stays on the built problem cards, a named departure kept as built and as L-Workspaces drew them.
- **Key caps on the shell buttons:** ↵ on the primary, ⌘Q on Quit.
- **Copy diagnostics** on every board copies fixed fields only (version, system, window engine, the cause or code in
  words, restarts, time in UTC), never a folder, name or amount; a polite live line says "Diagnostics copied."
- **No "your files are safe"** on any shell screen: the shell cannot know.
- **Close = quit** on all three systems (v0.3 parity); on macOS Finzytrack does not stay in the Dock after its window
  closes.
- **Logging:** L-Assistant's design wins over ARCHITECTURE §6A (§2.4).
- **Closing:** the shell ends a lingering sidecar itself after `DONE` (§3.2 item 6; engine-jobs §9.3 step 5 carries a
  note).

---

## 4. CAP-NOTIFY-STARTUP's migration gate: the evidence for Q4

**What it was:** "Startup tasks: a blocking gate for migrations needing consent and dismissible notices (seed content,
recipe migration)…" (`capabilities.toml`); its dialog rule is BL-0349, its framework L10-10; the intent table listed
it `pending: BL-0311`.

**v0.3's gate ran two tasks** (its `backend/app/startup_tasks/tasks/`): `recipe_migration_task.py` and
`seed_content_task.py`. **v0.4 replaced both:** dashboards upgrade in memory and are written on the next save, "no
startup task and no backups" (CAP-DATA-RECIPE-MIGRATION, from B-core A.2); a newer shipped dashboard is offered on that
dashboard (B-core A.3), and a pristine one is served as the current version (ADR-0019 amendment of 2026-12-14).

**Every versioned file v0.4 keeps, and how it treats another version** (checked in code at `a1bf9558`):

| File | Format | Another version |
|---|---|---|
| Workspace manifest, workspace registry | `FORMAT = 1` (`workspaces/format/manifest.py`, `registry.py`) | the first format; a newer one is refused (INV-17) |
| Save journal | `VERSION = 6` (`ledger_engine/ledger/core/journal.py`) | an older app refuses a newer version; the never-released format 5 reads as an unknown version |
| Trail (Activity) | pending format 3, outcome format 1 (`platform/trail.py`) | formats 1 and 2 are read in place |
| Transaction drafts | `FORMAT = 1` (`transactions/drafts.py`) | a line of a newer format is refused |
| AI app keys, AI apps switch | `FORMAT = 1` (`platform/agent_keys.py`, `agent_access.py`) | a newer file fails closed |
| Sessions, undo records, the run file | format or version 1 (`platform/sessions.py`, `changes/undo.py`, `mcp/bridge.py` `RUN_FORMAT`) | the first format |
| Paging cursor | `FORMAT = 2` (`ops/paging.py`) | format 1 is not read; a cursor lives only during one listing |
| The mirror's query surface | `SURFACE_VERSION = 1` (`query/surface_gen.py`) | the mirror is a cache, rebuilt (ADR-0015) |

**Ledger content read differently by v0.4** needs none either: CAP-DATA-CURRENCY-UPGRADE (v0.3's "currencies vs holdings" upgrade, which review:11 Q3 planned as a one-time reclassification of ISO codes as cash) is a read rule in v0.4, applied at every mirror build (`commodities.is_currency`, built by S0086; ADR-0025 amendment of 2026-11-08), so nothing in the ledger is rewritten and the row is cut as an upgrade step (S1036 verifier round 1, F1).

None needs a consented migration: each is a first format, is read by version in place, refuses a newer one, or is
rebuilt. ADR-0019's `APP_UPGRADE_PENDING` and `UPGRADE_PENDING` are not in the code's `AppPhase` (`boot/core.py`),
correctly. Ledger metadata: ADR-0026's cleanup is optional, in Settings, never a start gate; the one ledger migration
v0.3 had (`import.bank-id-migration`) is cut. Moving from 0.2/0.3 is a docs page plus "Open your ledger…" copying each
ledger in (CAP-LEGACY-ADOPT as amended by L-Workspaces), not a migration in place.

**Applied with Q4 A (S1036):** CAP-NOTIFY-STARTUP `cut` (its notice half is the band and the dashboards' own notices);
BL-0349 and L10-10 `post-v0.4` ("with the first format change"); its `pending: BL-0311` line in the intent table
dropped; ADR-0019 amended (2026-12-26).

---

## 5. Headless: what is decided

**Decided:** one person (S0201); the trigger is headless mode itself (ADR-0040, 2026-12-18); path operations admitted
with the token; the server file picker later (BL-1070); HTTPS from a reverse proxy; a list of allowed `Host` names; the
token read at start from a file or an environment variable; AI apps first (Q2 A, HL1), then the browser (HL2); the
browser's sign-in a session cookie (Q3 A; ADR-0040 amendment of 2026-12-26).

**Still open:** L-Workspaces Q-D (plugins run on the server for the token holder) stays with WS0b's red team.

---

## 6. Updates

None in v0.4 (deferred by ADR-0072, BL-0338 with them). An upgrade is a manual install; the next start recovers any
unfinished save first (ADR-0063). With D the page ships inside the app, so a new version's page is never stale; with A
the sidecar serves it `no-cache`. Either way CAP-DESK-CACHE-RESET's wipe is `cut` (S1036).

---

## 7. Order (one writer on `next`)

| Step | Slice | Why then | Unblocks |
|---|---|---|---|
| 1 | **HL1** | The owner's setup, asked for "right after U2-11"; needs nothing from the shell; K1a-K2 are built (ADR-0040's "Built in S1006", "Built in S1008") | Hermes on the VPS |
| 2 | **BT1** | Light; any Light batch on `next` | Copy diagnostics on boot problems |
| 3 | **SPK**, then **SH1b-1**, **SH1b-2** | Before L-Workspaces WS0 and the owner's macOS acceptance run in the window. On A, draft 1's SH1a (the bundle served with its CSP) ships inside SH1b-1, not ahead of it: one surface, one red team (the owner's runs use the dev server, which sends no CSP, so serving the bundle earlier protects nothing) | WS0; the desktop app |
| 4 | **SH2**, **SH3** (after BL-0355, or bringing its check), **SH3w** | Before anyone uses the desktop app daily | Dogfooding v0.4 instead of v0.3 |
| 5 | **SH5** | With or before WS5a ("Read the guide") and Settings' About | Outside links |
| 6 | **SH4** | After L-Workspaces WS2 (opening a folder is a switch) | CLI, zoom, forward |
| 7 | **LG1a**, **LG1b** | Before Settings' Backups and logs and AS14 | The log level |
| 8 | **HL2** | After WS0b | Self-hosting from a browser |
| 9 | HL3, installers, the hardening batch, the status checks, OFF | v0.4 exit | Release |

SafeMarkdown is AS2, before the chat UI, with no Platform dependency on D (the window gets Tauri's CSP); on A, the
desktop's CSP arrives with SH1b-1. AI0b (Settings → AI Assistant) waits for Θ2 P1, not for Platform. No Platform slice
blocks the lanes' current work; Platform blocks the move from the dev launcher to the desktop app.

---

## 8. Answers to the reviewers' checkable questions

- **Can Hermes run a stdio MCP server?** Yes, by its docs (the Hermes agent's user guide, "MCP": servers under
  `mcp_servers` in its config file with `command`, `args` and `env`; stdio servers get a filtered environment, so the
  key goes in a file through `--key-file`, which the bridge has). Seen through a web search on 2026-12-26, not by
  running it; HL1's brief confirms with one run.
- **Does the initialization script run in every frame?** No: in the main frame only, except on Windows, where Tauri
  adds it to subframes too; and on every top-level navigation, so the script checks `window.location` before it sets
  the token (Tauri's `src/webview/mod.rs`, the doc comment of `initialization_script`).
- **Can another user take a stable port on Windows?** Not settled. Checked: CPython's `socket.create_server` sets
  neither `SO_REUSEADDR` nor `SO_EXCLUSIVEADDRUSE` on Windows, and its comment says it leaves `SO_REUSEADDR` off there
  because with it "another socket is free to bind() on the same address" (`socket.py`); `main.py`'s `bind` relies on
  that. Whether another account can bind over a socket that set neither option is not checked here. The exposure is
  the same with port 0 for the life of a run, so the answer does not depend on Q1: SH1b-1 sets `SO_EXCLUSIVEADDRUSE`
  on Windows, with a test.
- **Is Ctrl+Alt+R free on Linux desktops?** Not checked (it depends on the desktop environment); SH3w's brief checks
  GNOME and KDE and picks another chord if it is taken.

---

## 9. Records changed by S1036

| Record | Change |
|---|---|
| `design/decisions/ADR-0040-security-foundations.md` | Amendment of 2026-12-26: the window's origin (Q1 D, A if the spike fails), with F1-F3 and their evidence; the browser's sign-in (Q3 A); the outside-link list (Q6 A) |
| `design/decisions/ADR-0019-workspace-and-app-lifecycle.md` | Amendment of 2026-12-26: the startup migration gate cut; the framework and the upgrade phases with the first format change after v0.4.0 (Q4 A) |
| `design/decisions/README.md` | The two ADRs' status cells |
| `design/specs/roadmap.md` §1 | The Platform row and the Platform work list: the slices of §2 and the order of §7 |
| `design/backlog.md` | BL-0095 (the SH1b-1, SH1b-2, SH2, SH3 split; the stdin stop; close = quit; the automatic end after `DONE`; the origin), BL-0324 (HL2's on D; desktop too on A), BL-0073 and BL-0296 (the stdin stop), BL-0071 (its bundle part's slice), BL-0092 and BL-0355 (SH3's dependency), BL-0349 and L10-10 (`post-v0.4`, Q4), BL-0096 (Q5 A), BL-0368 (Q6 A), BL-0333 (Copy diagnostics no longer waits for §6A.4), BL-0359 (Q3 A; the short-token refusal; sign-out), BL-0519 (HL1's scope), BL-0093 (the logging decision), BL-0311 (CAP-NOTIFY-STARTUP's line gone), BL-0362 (HL3's weight and estimate); new rows BL-1110 to BL-1123 (§2.8) |
| `design/capabilities.toml` | CAP-NOTIFY-STARTUP and CAP-DESK-CACHE-RESET `cut`; CAP-APP-OFFLINE kept (one flow); notes on CAP-DESK-STARTUP (the shell page), CAP-DESK-ZOOM (our own key handler), CAP-DESK-HEADLESS (HL1, HL2, the cookie), CAP-NOTIFY-ERRORS (a status check at the exit) |
| `design/specs/write-path/intent-table.toml` | CAP-NOTIFY-STARTUP's `pending: BL-0311` line dropped (a cut row may have none) |
| `design/ARCHITECTURE.md` §5 and §6A | §5: the origin, the CSP's source and where it applies, the capability, the shell page, the stdin stop, close = quit; §6A: the logging decision |
| `design/specs/shared-layer.md` §3 (apply) | The change link's UI origin on the desktop under D |
| `design/specs/engine-jobs.md` §9.3 step 5 and §11 | No Quit now; the shell ends a lingering sidecar after `DONE` |
| `design/specs/failure-modes.md` | A note: the texts of this design's §3.2 win over the M, S and W rows' texts |
| `design/specs/verticals/L-workspaces.md` | WS0's "After" (SH1b-1), and its opener's "never a file or a URL" beside SH5's separate list |
| `design/specs/verticals/L-assistant.md` | "SafeMarkdown and the CSP header (Platform)" becomes "SafeMarkdown (AS2); the CSP (Platform)" |
| `design/specs/verticals/S-K-ai-app-keys.md` | K4's "BL-0359 for headless" becomes HL1 (BL-1118) |
| `design/inbox/answered/20261130-window-origin-and-the-caller-gate.md` | A dated line: reopened 2026-12-26, D picked |

Not changed here: `LogSettings`' defaults (code; LG1a, BL-0093); the code's docstrings that say `APP_UPGRADE_PENDING`
"arrives with the migration framework, M3" (`boot/core.py`, `workspaces/format/assess.py`; L10-10's slice, noted on
its row).
