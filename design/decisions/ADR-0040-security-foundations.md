# ADR-0040: Security foundations are part of the shell from the first build

This record states the security requirements every v0.4 build meets from the start, and how security work is handled in a public repo.

- **Status:** Accepted. Amended 2026-10-29 (S0056): no trust prompt on desktop in v0.4.0 (a same-day amendment that asked for one is superseded). Amended 2026-11-30 (S0194): the shell token on every API request, and a `Host` check; the same day, the desktop window loads the app from the sidecar, whose own bundle files will be the one exception to the token.
- **Date:** 2026-10-24
- **Deciders:** owner
- **Area:** security, privacy

## Context

Ledger text, payees, metadata, import files, emails, recipes and model output are all data a user may not have written. The repository is public (INV-23). The owner decided not to ship a separate security release of the old line; v0.4.0 is to ship quickly and users are encouraged to upgrade.

## Decision

(owner, 2026-10-24)
- **Data is never markup** (INV-09): assistant and user markdown is rendered with HTML disabled and sanitized (markdown-it + DOMPurify) through one `SafeMarkdown` component, the only raw-HTML site. Recipe and chart option strings are data; HTML and JavaScript formatters are rejected by the validator; chart tooltips never inject formatter output as HTML.
- **A strict Content Security Policy** for the desktop webview and as an HTTP header in browser and headless mode (`script-src 'self'` plus the hash of the pre-paint script, no inline script, `object-src 'none'`).
- **IMAP verifies server certificates** (`ssl.create_default_context()` on every connect).
- **No pickle cache is read or written** next to a ledger; `beancount_port` disables Beancount's cache.
- **Secrets never reach the model:** secrets are redacted on every read the AI can see; rules hold `${NAME}` references only; secret values live in machine-local `app/secrets/`, scoped per workspace (ADR-0021).
- **Query engines are confined** (ADR-0016): the hardened SQLite runner; BQL statement allowlist.
- **Ledger loads go through `LoadPolicy`** (ADR-0010). On desktop, a ledger that runs code (`insert_pythonpath`, non-allowlisted plugins, plugins that evaluate non-literal config) asks "This ledger runs code … Trust?" on first open; the answer is machine-local; until trusted, it loads under the restrictive policy.
- **Destructive document operations never touch ledger sources** (the orphan scan excludes includes, the sidecar and every `*.beancount` file).
- **Headless LAN mode:** when the backend is bound beyond loopback, path-taking endpoints (open by path, Locate, the server file picker) are disabled or require the shell token.
- **The webview has no file-system access** (no Tauri `fs` plugin); its only route to disk is the backend API (ADR-0007).
- **Approvals bind to server-side plans** (ADR-0033).
- **Public-repo rule:** tests and repros that work against a released version stay in the private review archive until v0.4.0 ships. On `next`, a fix lands with a neutral regression test that states the requirement, not the attack.

## Alternatives considered and rejected

- **Patch releases of the v0.2 line during the rebuild.** Rejected by the owner (few users); v0.4.0 ships quickly instead, and users are encouraged to upgrade.
- **A hand-written markdown renderer or a "safe" regex escaper.** Rejected: not safe by construction.
- **A security review only at the end.** Rejected: the security red team runs once per area and for each change that adds a new input (ADR-0044).

## Consequences

- Hostile-input corpora (markup in payees and metadata, chart formatters, markdown, SQL/BQL escapes, path traversal) are repo assets that run in T1.
- Release notes say that known security issues of earlier versions are fixed and encourage upgrading.

## Amendment (2026-10-25): desktop CSP details from spike S2

Owner: "I am accepting Q16 recommendation." (2026-10-25, in session)
- `connect-src` includes `ipc: http://ipc.localhost` (Tauri's IPC); without it every IPC call raises a CSP violation and falls back to postMessage.
- Tauri's automatic CSP rewriting for scripts is turned off (`dangerousDisableAssetCspModification: ["script-src"]`), so the configured hash of the pre-paint script is the only inline script allowed; a modified inline script is blocked and reported. A test checks that the shipped pre-paint script matches the configured hash.

## Amendment (2026-10-29): a ledger that runs code does not open until the user trusts it

*Superseded the same day by the amendment "no trust prompt on desktop in v0.4.0" below (owner paused the feature, 2026-10-29); kept for the record.*

Owner, 2026-10-29, in session: "Yes, rename to composables everywhere including INV-12. Agreed with the rest. No, ledger that runs code dosen not open before I trust it." (option 1 of `design/inbox/answered/20261028-untrusted-ledger-load.md`); on how trust is stored, owner, 2026-10-29, in session: "Yes, that works" (that file's section "How trust is stored").
- **Replaces** "until trusted, it loads under the restrictive policy": on desktop, a ledger that runs code **does not open** until the user trusts it. No figure is ever shown that was computed without the ledger's own code. Example: a ledger whose plugin adds price entries would show a different net worth without it; such a ledger is not opened at all until trusted.
- **A ledger runs code** when it has any of: a `plugin` directive naming a module outside Beancount's own `beancount.plugins.*` and `beancount.ops.*`; an `option "insert_pythonpath"`; a plugin that evaluates its config as Python, given a config that is not a plain literal (one Python's `ast.literal_eval` accepts). The last one is about Beancount's own plugins: in Beancount 3.2.0, `check_average_cost`, `check_commodity` and `commodity_attr` pass their config to `eval` (the list is pinned to the Beancount version and redone on an upgrade). **Beancount's own plugins are otherwise trusted** and never ask, whatever their config (`currency_accounts` takes an account name, which is no Python literal and is never evaluated).
- **The trust screen** lists the code the ledger runs (each plugin module, each code folder, each non-literal config) with "Trust and open" and "Cancel". Cancel leaves the ledger unopened.
- **The answer is stored** as the inbox's "How trust is stored" section says: a machine-local record in `app_local_data/`, written atomically, never in the ledger or the workspace folder; keyed by the workspace's lineage id plus the code set (the plugin module names, whether each plugin's config is a plain literal, the resolved `insert_pythonpath` folders); a changed code set asks again, an edit to a trusted plugin's source does not; it records what was trusted and when; forgetting the workspace removes its trust; a setting revokes it; never a global "trust everything" switch, never trust by folder path.
- **`LoadPolicy`'s desktop body** allows a load only when the ledger runs no code or its code set is trusted; to judge a config, `may_run_plugin` receives each plugin's config (S0049 gives it only the name).
- INV-03 is not narrowed: a trusted ledger loads in full, as Beancount loads it; the only addition is the question before its code first runs. The hosted body stays deferred (ADR-0041).
- Built in M2 with the open flow: BL-0156 (it also closes the desktop part of L11-02, L11-06 and L11.M-1).

## Amendment (2026-10-29, later): no trust prompt on desktop in v0.4.0

Owner, 2026-10-29, in session, after the S0056 verifier found that one more of Beancount's own plugins (`beancount.plugins.pedantic`) passes its config to `eval`: "I'm wondering if we should remove this feature for now. None of the beancount tools I know have this.. it'll likely cause some confusion (unless explained well) to even well-versed users.. or, at minimum, add one more friction step whose answer is difficult to give precisely or correctly. I'd say, pause this feature. Mark it as something to be done later, and be done with it. What do you think?" The orchestrator agreed. This supersedes, for v0.4.0, the owner's earlier answer of the same day, "No, ledger that runs code dosen not open before I trust it." (the amendment above, now superseded).
- **Superseded:** the original decision's "asks 'This ledger runs code … Trust?' on first open; the answer is machine-local; until trusted, it loads under the restrictive policy", and the whole amendment above (no-open-before-trust, the trust screen, the trust record).
- **Instead, on desktop in v0.4.0 there is no trust prompt.** A ledger's plugins and `insert_pythonpath` run as Beancount runs them, as `bean-check` and Fava do. `LoadPolicy`'s desktop body allows everything, as S0049 built it (`ledger_engine.ledger.policy.DESKTOP`). This is option 3 of `design/inbox/answered/20261028-untrusted-ledger-load.md`.
- **The honest limit (for users):** opening a ledger runs its plugins and code folders, with your user's rights. Open only ledgers you trust, exactly as with `bean-check` or Fava. The user docs say so (BL-0157).
- **The seam stays.** `LoadPolicy` is still asked before every file read, plugin, code folder and documents root, so a later trust prompt (BL-0156, `post-v0.4`) and the hosted body (ADR-0041) need no change to the load.
- **Moot:** the question of the S0056 verifier (F3, second part) whether the pre-trust scan of a ledger's code reads includes outside any confinement: there is no pre-trust scan in v0.4.0. Also moot: which of Beancount's own plugins evaluate their config (F1) and whether the trust key holds each config's text (F2); BL-0156 records both for whoever builds the prompt.
- INV-03 is unchanged: every ledger loads in full, as Beancount loads it. CAP-WS-TRUST is `deferred`; L11-02, L11-06 and L11.M-1 are `post-v0.4` (only their hosted body is left).

## Amendment (2026-11-30): who may call the local API: the shell token on every request, and a `Host` check

Owner, 2026-10-28, in session (`design/inbox/answered/20261028-local-api-callers.md`): "For the model, let's go with B. For the security question, option 1." (the model part answers another question). Option 1: "Every API request carries the shell token (a header the window sends, from the shell's injection script; the browser and headless builds get it another way, decided with BL-0095), and the server also refuses a `Host` header other than `127.0.0.1:<port>` or `localhost:<port>`." Built in S0194 (BL-0115).

- **Why.** The sidecar serves HTTP on a loopback port, and any web page open in the user's browser can reach it. Example: while Finzytrack runs, the user visits a hostile page. The page tries ports one by one. It can send `POST /api/app/quiesce` as a simple request, which the browser sends without asking first (a write by CSRF); and by pointing its own domain at `127.0.0.1` (DNS rebinding) it can read answers such as `GET /api/boot`. The page has neither the shell's token nor a `Host` of ours, so both attacks fail.
- **Replaces** the decision's "path-taking endpoints … require the shell token" for loopback: **every** request needs it, `/health` included (refuse first: every caller starts the sidecar and holds the token from the start). Today no route is exempt; the one planned exception, the app's own bundle files once the sidecar serves them, is the second line below. The LAN rule for path-taking endpoints stays as written.
- **The caller gate** (`app.api.callers.CallerGate`) is the outermost of the API's middlewares, so it runs before the edge makes a request context, calls the container or reads the body. It admits a request only with exactly one `Host` header that is byte for byte `127.0.0.1:<port>` or `localhost:<port>` for the bound port, and exactly one `X-FT-Token` header equal to the launch's token (compared in constant time). Anything else answers `403 CALLER_NOT_ALLOWED` (one code for both checks, no details, not logged, and the connection closed so the server reads no more of the body). Then a body over 1 MiB answers `422 REQUEST_TOO_LARGE` before any route runs; a caller without the token never has its body read.
- **The token's way in.** The shell makes it (32 random bytes, base64url), passes it to the sidecar only in the environment variable that `--shell-token-env` names (never in argv, which other local users can list), and to the window in its initialization script as `window.__FT_SHELL__ = {token}`; the window sends it on every request. The sidecar removes the variable from its own environment (the process's original environment block stays readable by the same user, as "Not covered" says) and refuses to start without a valid token (exit 2, before anything is written). The token is never logged and never in a URL (INV-23). The shell's half lands with its supervisor (BL-0095); the acceptance harness does the same today.
- **No CORS** (unchanged): a page of another origin cannot send the token header without a preflight, and the sidecar answers none. So the desktop window loads from the sidecar's own origin (the second line below).
- **Not covered:** a local program running as the same user can read the sidecar's environment or the window's memory; the token keeps out web pages and other users, not malware with the user's rights.

**2026-11-30, the same day (S0194 verifier round 1, F1): how the desktop window loads the app.** A browser cannot attach the token header to a page load, to the page's scripts and styles, or to the preflight of a cross-origin call, so as first written neither plan worked (`design/inbox/answered/20261130-window-origin-and-the-caller-gate.md`). Owner, 2026-11-30, in session: "Let's go with option 1"; confirmed to the orchestrator: "Yes, option 1". Option 1: the window loads the app from the sidecar (`http://127.0.0.1:<port>/`, one origin, no CORS); only the app's own files (the page, scripts, styles and fonts: public bundle code, no data) are served without the token; the `Host` check stays on everything; every `/api/` call and `/health` still need the token. A web page using DNS rebinding still fails the `Host` check, and the files it could fetch otherwise are the same as in the public download.

- **Today:** the sidecar serves no files (no static route, no mount), so nothing is exempt and the gate refuses every request without the token. No exemption is built ahead of the code that serves the bundle.
- **The obligation on whichever row first serves the bundle (BL-0095 for the desktop window, BL-0324 for browser mode):** the exemption covers only `GET` and `HEAD` of the bundle's own files, named by an explicit allowlist built from the build output (`/` maps to the page), never by a path prefix or pattern that could reach `/api`, `/health` or a data file; the `Host` check applies to those files as to every request; they carry no ledger or app data, and the token is never written into a served file (the window gets it only from its initialization script); tests prove that a request without the token reaches no route and no data (every route of the route table and an unknown path still refused; a path outside the allowlist, a traversal, another method on a listed file all refused).

## Note of 2026-12-04 (S0232): the agent token
Built as the shared layer decided it (`design/specs/shared-layer.md` §4.2, the technical review's T6; ADR-0073): outside AI agents reach the sidecar with a second token, made fresh by the sidecar at each start and handed to the MCP bridge only in a 0600 run file in the app folder. The caller gate admits it only on `POST /mcp`, and only it there; the `Host` check is the same. A `POST /mcp` that carries an `Origin` header, whatever its value, is refused (`CALLER_NOT_ALLOWED`): the bridge sends none, a browser always does (S0232 round 1). Whether agents are allowed at all ("Allow AI agents", off by default) is checked after the gate, by the operations dispatcher, so a refused agent is told how to turn access on. "Not covered" applies unchanged: a program running as the same user can read the run file.

## Note of 2026-12-06 (S0248): the bridge's run file
The MCP bridge Claude Desktop starts (`app.mcp.bridge`) reads the run file for every request and trusts it only when it is this user's own and kept as the sidecar writes it: on POSIX a regular file reached without a link, owned by this user with no bit for group or others, in a folder owned by this user that others cannot write, naming a live process (on POSIX one this user may signal; on Windows the pid's owner is not compared). So another local user cannot plant a run file that would send the user's questions to a program they control. On Windows the app folder's place in the user's profile (its ACL) keeps other users out; the bridge refuses a link or reparse point there but does not check the ACL itself. "Not covered" applies unchanged: a program running as the same user can read or replace the run file. The window's "Allow AI agents" route is reachable with the shell token only.

## Note of 2026-12-06 (S0248 round 1): the agent token is never sent
The security red team showed that a run file left by a crash, with its pid reused by a live process and its port taken by another program, made the bridge send that program the agent token and the user's request and pass its answer to the agent (F2). Owner, 2026-12-06, in session: "Signed exchange now (Recommended)". The agent token now only signs (HMAC-SHA256, `app.mcp.signing`): on one connection the bridge sends a signed hello (a fresh nonce, no body); the gate answers at once with a fresh challenge and a proof that it holds the token; only then does the bridge send the call, signed over both nonces and the body; the app streams its answer and signs it over both nonces and the answer's bytes. A stranger on the port sees the nonce and the hello's signature only; an unproved peer or a mis-signed answer is "not running" and reaches no agent. Replay: each challenge is used once (no clock), at most 1024 are kept (INV-10). The agent route accepts only this form (no raw-token fallback); the window's shell-token path is unchanged. A silent peer is bounded by three missed heartbeats (the app streams a space every 5 s while it works), never the work itself.

## Note of 2026-12-12 (S0299, BL-0449): strangers cannot hold the sidecar's connections
The caller gate sees a request only once its head has arrived, and uvicorn closed a connection that waits only after a response (its keep-alive timer, which any byte received disarms); h11 has no timer. So a local program without the token could open connections that send nothing, or part of a head and a byte now and then, and hold every file descriptor (macOS gives a GUI app 256); accept then failed and the window's and the bridge's connections were reset (S0260's red team, RT-F2). The server now keeps at most `ServePolicy.max_waiting` (64) connections whose request head has not arrived, closing the oldest when one more comes (`app.main.CappedH11`); a byte received keeps a connection's place; a request in progress is never counted; and on POSIX uvicorn accepts at most `ServePolicy.accept_batch` (16) sockets per step (Windows' Proactor accepts one at a time), so a burst cannot take every descriptor before the cap sees it. **Not built:** a deadline for the request head (it bounds time, not the count: connections held = connect rate x deadline; and it is a fixed budget a slow legitimate client can hit), and a raised descriptor limit at start (without a cap it turns the hold into memory growth; with it, strangers hold at most about 128 descriptors, under 256). "Not covered" is unchanged: a program flooding the port with new connections as fast as it can still costs the sidecar CPU, like any local program.

## References

review:13 §1, §4; review:14 §0 (N1 constraint); review:18 §1–§2; review:23 §5.1; review:F §2 item 2; ADR-0007, ADR-0010, ADR-0016, ADR-0021, ADR-0033, ADR-0044; INV-09, INV-23.
