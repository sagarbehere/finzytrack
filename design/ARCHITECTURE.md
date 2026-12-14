# Architecture of Finzytrack v0.4

This file is the target system picture of the v0.4.0 rebuild: components, package map, API shape, flows, the stack pins and the repository layout.

- **Status:** current as of 2026-10-27: §0 states where the design converged, and the convergence audit's findings were fixed in S0047. First written from the owner decisions of 2026-10-24 (including the final review's decisions: ad-hoc-signed macOS without notarization, M1 split into M1a/M1b, replace by atomic swap, the write-intent journal, the workspace invariants INV-28–31). Migrated from the review's architecture overview (review:25).
- **It decides nothing new about the product.** Decisions live in `design/decisions/` (ADRs); this file points to them. Where it states an agent-level choice within the decided stack, that choice is recorded in ADR-0050.
- **Rules it follows:** the engineering principles in `design/ENGINEERING.md` (EP-nn) and the owner-owned invariants in `design/INVARIANTS.md` (INV-nn).
- **Frontend:** Vue 3 (ADR-0053, which superseded ADR-0006 after spike S13); §3 describes it and §10 lists its pins.
- **Generated sections** (the package diagram, the API reference, the statechart diagrams) live in `design/generated/` and are never hand-edited.
- Private review evidence is cited as `review:<doc> §<section>`; finding IDs (`I4`, `L5-07`, `M-1`, …) are kept as they are.

**Decisions that shape this picture** (each detailed in its ADR):
- greenfield app on `next`, old app as differential oracle (ADR-0002, ADR-0014);
- write-safety contract, splicing, overlay load, no resident ledger, write-intent journal, atomic-swap replace (ADR-0008 to ADR-0013);
- the mirror as an atomically published cache; SQLite only (ADR-0015, ADR-0016);
- portable workspace folders, workspace-addressed API, lifecycle, legacy adoption (ADR-0017 to ADR-0021); one open workspace at a time, and every unfinished save recovered before any workspace opens (ADR-0063);
- Tauri 2 shell with a Python sidecar, identifier `com.finzytrack.desktop`, Apple-silicon macOS (ad-hoc signed), Windows x64, Linux x64 (ADR-0007);
- Vue 3 frontend, a Vite single-page app in the system webview (ADR-0053, superseding ADR-0006);
- licence GPL-2.0-or-later for the owner's code, notices and licence checks (ADR-0042);
- agents run locally; CI runs deterministic gates only (ADR-0045);
- v0.2.2 table and function names keep working through 0.4.x (ADR-0048);
- Finzytrack AI mode deferred; bring-your-own providers and local models stay (ADR-0034, ADR-0043).

## 0. The converged design (2026-10-27)

Between 2026-10-26 and 2026-10-27 the design grew (parallel engines, Share workspaces, shared files between workspaces) and was then simplified by the owner. This section states where it converged. Anything in `design/` that contradicts it is stale, unless it is history (journals, the "rejected alternatives" of an ADR).

- **One running Finzytrack at a time** (ADR-0062): a single v0.4 instance per app root; no ledger shared with a running legacy app; legacy ledgers come in by Copy; a held legacy lock is only detected and refuses the Copy (ADR-0068 D4: a save does not try it, since S0071). Owner: "no two instances of Finzytrack should be running at the same time; if the user does that, it's on them."
- **One open workspace at a time** (ADR-0063 decision 1, INV-28, INV-31): opening another is a switch that assesses the target, then quiesces and closes the current one; a request for a workspace that is not open is refused (`WORKSPACE_NOT_OPEN`). Owner: "Finzytrack is just about one instance, working with one workspace at a time."
- **Every unfinished save is recovered before any workspace opens** (ADR-0063 decision 2, INV-32): journals name files by canonical path; a journal that cannot be recovered blocks only its own workspace (also moved or copied) and the copies that would read its files, with "Keep the files as they are now" as the way out. Two workspaces sharing a file is not supported: a workspace that shares a file with such a journal is not blocked, a stated limit (owner, 2026-11-29: "Policy: block only A (Recommended)"; ADR-0063 amendment). Owner: "Yes, write both into the hand-off and give me the prompt" (the recovery rule).
- **One engine doing one job at a time** (ADR-0064, `design/specs/engine-jobs.md`): a FIFO queue in the sidecar where a job the user waits for goes ahead of background work; Cancel ends that job's engine and is not a crash; a crash is noticed by the process exiting, with S0040's bounded restart; no automatic killing of slow jobs ("Still working…" with Cancel); one load at a time bounds memory. Owner: "we go back to one engine doing one job at a time and massively simplify everything."
- **"Saved" after commit and read-back; then a background rebuild with Beancount's real loader updates the screens** ("Checking…" until it ends), in every mode. The save does no Beancount load of its own: the preview's load, made on the fingerprint the save checks before writing, is the prediction (ADR-0068 D1, S0070); nothing compares the rebuild's result with it.
- **Integrity blocks, accounting advises** (ADR-0067): a save is refused only when Finzytrack cannot write exactly what was asked safely (contract steps 1, 2, 2b, 4-6, recovery) or a check cannot run (INV-22); the new errors the overlay load reports (failing assertions, booking and plugin errors) are listed in the preview and the user may save anyway.
- **The frontend is Vue 3** (ADR-0053, decided 2026-10-25 by spike S13 under ADR-0006's rule): a Vite single-page app with composables, `.vue` files, vue-router, TanStack Vue Query, shadcn-vue on Reka UI and `vue-tsc` as the type gate (§3, pins in §10).

**Abandoned, so stale wherever it is stated as current:** Share workspaces and the legacy-lock waits; an engine pool, slots, admission, lanes, memory-pressure levels, Run anyway, learned "usual" values, automatic runaway or stall stops; the heavy-load semaphore and the per-workspace write limiter; territories, `LEDGER_SHARED`, `LEDGER_OUTSIDE_FOLDER`, `FOLDER_IN_OTHER_WORKSPACE`, the cross-workspace journal index and recovery of another workspace's journal from an open one; several open workspaces, several native windows, a warm idle container; the React frontend target of ADR-0006 (React 19, the React Compiler, shadcn/ui on Radix, `@tanstack/react-*`, `@ai-sdk/react`, `tsc --noEmit` as the type gate), replaced by Vue 3 (ADR-0053).

---

## 1. The system in one picture

```mermaid
flowchart LR
  user([User])
  subgraph Desktop["Finzytrack 0.4 (one install)"]
    shell["Tauri 2 shell (Rust)\nwindow, menus, file association,\nsingle instance, updater,\nsidecar supervisor"]
    web["Web UI (Vue 3 + TS, ADR-0053)\nin the system webview"]
    side["Main sidecar (Python 3.13, FastAPI)\nloopback only; never imports Beancount\n(ADR-0054)"]
    eng["Ledger engine (Python 3.13)\nBeancount, overlay load, write contract,\nmirror build, BQL (ADR-0054)"]
  end
  subgraph Disk["Local disk"]
    wsf["Workspace folders\nledger set + .finzytrack/\n(portable, INV-27)"]
    appd["app_local_data_dir\nregistry, app settings, secrets,\nlocal/<key>/ backups, sessions,\njournals, locks, logs"]
    cache["app_cache_dir\nmirror generations, models"]
  end
  subgraph Ext["Outside services (optional)"]
    llm["LLM provider: bring your own\n(OpenAI-compatible or Anthropic)\nor a local model"]
    px["Price sources\nYahoo, AMFI, I-bonds"]
    imap["IMAP servers"]
    gh["GitHub Releases\n(signed update manifest)"]
  end
  tools["Outside tools\nFava, editors, git, sync clients,\nSQLite viewers (read-only)"]
  legacy["Finzytrack 0.2 / 0.3\n(legacy install: read only,\nadopted by Copy, ADR-0062)"]

  user --> shell
  shell -- "spawns, handshake,\nkills on exit" --> side
  shell -- "hosts" --> web
  web -- "HTTP + SSE on 127.0.0.1\n/api/boot, /api/app, /api/w/{ws}/..." --> side
  web -- "ShellPort (IPC):\npick folder/file, reveal, recents,\nopen-target, close guard" --> shell
  side -- "plain-data protocol\n(JSON over a local pipe)" --> eng
  eng --> wsf & cache
  side --> wsf & appd & cache
  side --> llm & px & imap
  shell --> gh
  tools -. "edit ledger files;\nread mirror read-only" .-> wsf
  tools -. "open current.db" .-> cache
  side -. "reads only: probe and Copy\n(INV-26)" .-> legacy
```

Boundaries that matter:
- **The shell holds no business logic** (ADR-0007). It supplies paths, native dialogs and process control. Every path it returns is judged by the backend.
- **The web UI never touches the file system.** Tauri's `fs` plugin is not enabled. The UI's only route to disk is the backend API.
- **Two backend processes (ADR-0054):** the ledger engine holds Beancount (GPL-2.0-only) and does every ledger load and write and the mirror build; the main sidecar holds everything else and never imports Beancount. They talk only through the versioned plain-data protocol `contracts/engine-protocol.schema.json`.
- **The backend is the only writer** of the ledger set, the `.finzytrack/` tool state and the mirror. The mirror is a cache that outside tools may *read* (INV-05, review:00 §1b).
- **Outside services are reached only through backend ports** (§2.3). Each one is optional, and its absence is a typed "unavailable" error, never a crash (§6).

The same backend can later run in hosted mode under a hosted user root (ADR-0041). Nothing in this picture assumes desktop except the shell, which follows "don't foreclose, don't build" (ADR-0041).

---

## 2. Backend

### 2.0 Two processes (ADR-0054)

The Python backend is two programs. Where this document names `ledger.*` or the build half of `mirror` (row builders, DDL, generation publish), that code runs in the **ledger engine**; the main sidecar reaches it only through the `EnginePort` (§2.3) and reads the published mirror itself.

| Process | Holds | Licence of the combined program |
|---|---|---|
| **Ledger engine** (`engine/`, package `ledger_engine`, its own environment and lockfile) | `beancount`, `beanquery` (since S0037) and their own dependencies; our packages `protocol` (the message models, the schema generator, the server), `ledger` (overlay load, `LoadPolicy`, `beancount_port`, grammar and tolerance, the write-safety contract and writer, journal, recovery) and the build half of `mirror`; BQL execution; one job at a time (ADR-0064) | GPL-2.0-only (our code is GPL-2.0-or-later) |
| **Main sidecar** (`backend/`, package `app`) | FastAPI and every other package of §2.2: workspaces, boot, recipes and SQL over the published mirror, importing readers, categorizer, prices, AI, logging; the `EnginePort` and its adapter `platform.adapters.engine_client` | GPLv3 (via "or later"); never imports `beancount` |

- **Protocol** (S0035): JSON Lines, one request per line on the engine's stdin and one reply per line on its protocol channel, a private copy of its original stdout; fd 1 points at stderr inside the engine, so a stray print (a user's plugin) cannot corrupt a reply. Every message carries `v` (its sender's protocol version: the one field no version may move, so a peer of another version is recognised and called incompatible), `id` and `op`; a reply adds `ok` and `result` or `error {key, message}`; `handshake` comes first; at most 256 MiB per line, a guard against a broken peer (S0120; a preview's answer over it is refused `engine.result_too_large` by the engine, engine-jobs §5.5); one request in flight. The schema `contracts/engine-protocol.schema.json` is generated from the engine's message models (`ledger_engine.protocol.messages`) and diff-checked (`scripts/check_generated.py`); the main side decodes with its own strict codec (`app.platform.engine_protocol`), held to the schema by contract tests. **Version 2** (S0057; `specs/engine-jobs.md` §5.4, §5.5, §6.1, §12): before its reply a request may send job messages with its `id` and `op`: `event: progress` with a phase (any number), `event: gate` (at most once: the engine then reads nothing but the sidecar's `control: proceed` for that request, the commit point of §4) and `event: committed` (only after `proceed`); a reply may carry the engine's `decision {table, version, inputs, output}` (flat scalars, for the decision log). At the gate, end of input never proceeds (the engine ends) and any other line refuses the request with nothing done past the gate. It will carry intents and plans, refusals with error keys, semantic diffs, located errors, query tables, ledger facts (Ledger Profile, account grammar pattern, tolerances) and mirror-generation ids. No Beancount objects, pickles, callbacks or shared memory. Entries never cross per request. Ops: `handshake`, `ping`, `recover_list`, `recover_try`, `recover_act`, `open`, `rebuild`, `save`, `save_outcome`, `create`, `create_outcome`, `copy`, `copy_outcome` (the list is `ledger_engine.protocol.messages`, held by the generated schema).
- **Reads** use the published mirror from the main sidecar (§9.1, unchanged). **Writes, BQL, the rebuild after a save and Beancount-derived facts** go to the engine.
- **Supervision** (S0035; S0040; since S0057 the engine-jobs spec §5.1-§5.5): `EngineClient` spawns the engine as `python -s -S -B -P -c <bootstrap> <engine site> --parent-pid <pid>` (the same bootstrap in development, with the virtual environment's site-packages, and in the bundle; never `-I`, which implies `-E` and so ignores `PYTHONHASHSEED`), with the parent's environment minus `FT_*` and every `PYTHON*` variable, plus `PYTHONHASHSEED=0`, as the **leader of its own process group**; handshakes; sends each request; and never resends one. **The status** (S0177, BL-0094): `state` is the table's state as last published; `fresh_state()` makes it current for `/health` with no call in flight (a dead idle engine is a stop, a passed window is no longer unavailable), starts nothing and never waits for a call in flight; each stop carries the leader's exit code or signal when read (the drain reads it before its first signal; a call whose engine's output ended waits at most `EXIT_GRACE`, 0.5 s, only to read it). **There is no time limit** on a start, a handshake or a request (§5.4): a call waits until the engine answers or ends, or until we end it. A writer thread owns the engine's stdin, so an engine that stops reading cannot hold the caller in a write (S0042). **Our ends** (§5.2, §5.3): `end(reason)` (`cancel`, `retire`, `quit_anyway`) records the reason, then signals the engine's group once, from any thread and without waiting, also during a start, a handshake or a backoff; the call it ends fails `cancelled`, and none of our ends is a stop. **Past a job's commit point** (`proceed` sent) only Quit anyway ends the engine: a Cancel or a close changes nothing and the job finishes (spec §4; INV-01; S0057 verifier R1-F1). Each engine has a **reaper thread** (`app.platform.adapters.engine_group`): once the leader exits it is held unreaped (`waitid` with `WNOWAIT`; a stop report of a frozen engine is consumed and not taken for an exit), the group is signalled until it has no live member (macOS: no process but the held leader listed by libproc, zombies not counted; Linux: none in `/proc` but zombies; cut in S0073 and restored in S0075, since on macOS one signal misses a member forked while it is delivered), then `wait4` reaps it, the reply stream is ended after whatever the engine left in it (so a child that left the group holding the output cannot hold a call), and the end is reported (`on_engine_ended`: spawn serial, pid, who ended it: a caller's reason, `close`, `stop` for the table's own end after a failure, `input_closed`, or None when it ended by itself; exit; peak memory); after the reap no signal goes to that group. A new engine is spawned only after the previous one is drained. **`close()`** records `close` and signals the group once, without the call lock; then it waits for the drain of every engine that is ending (not one it did not signal, past a job's commit point), and for its close step to have logged `engine.closed` (run by a call in flight on its own thread; S0078, BL-0176), for at most the display delay (`CLOSE_WAIT`, 2 s) in all, so at a quit the drain's later signals reach a member forked during the first one before the sidecar exits; a drain still going then (a stuck process) ends with the sidecar (engine-jobs §9.3 step 4, §15; S0076, BL-0194). **A job's messages**: `call(..., on_event=…)` delivers progress, `gate`, `committed` and the reply's decision; `proceed()` answers a pending gate and sends nothing otherwise; a second gate, `committed` before `proceed`, or a reply while the gate waits is a protocol violation; **after `proceed`** a violation does not signal the engine: its input is closed and its output discarded until it exits, and the stop is counted then (§5.3). **The bytecode directory** (`app_local_data/engine/bytecode/<build>/`, §5.1): filled once in the background by `compileall` under `-X pycache_prefix`, marked complete last, then read by every engine with `-X pycache_prefix`; an engine that fails to start while using it gets it deleted and is started once without it, not a stop. Params that are not JSON data raise before anything is sent; a request over the line limit is `too_large`, not sent and not a stop. The stderr tail of the last stopped engine is kept for diagnosis; a line is in it once the engine's stderr thread has read it, which nothing waits for, so it may come after the failure is answered, and its `engine.stderr` log line, which carries no engine serial, even after the next engine's `engine.ready` (rare; BL-0482, S0274). A crash or an invalid reply stops the engine and the caller gets a typed `EngineFailure`; the next request restarts it after a growing delay (0.5 s, 2 s, 8 s), and after three stops in five minutes it is `unavailable` until the window passes or `reset()`. An engine that speaks another protocol version is `incompatible` and never retried. These rules are a statechart (§7, "Engine supervision"): the pure table `app.platform.engine_supervision` decides, `EngineClient` observes the process and carries out its effects, and `EngineClient.state` is the current state, read without waiting for a call in flight (so it can show `Busy`); the stop that reaches the bound makes the state `Unavailable` at once. Every start, stop and end of ours is logged (`engine.ready`, `engine.start_failed`, `engine.stopped`, `engine.unavailable`, `engine.ended`, `engine.bytecode`, `engine.closed`); a log sink that fails loses its line and changes nothing else (S0041). What each failure of the engine, the sidecar, the webview and the shell does to the others, to data and to the user, row by row with its test: [`specs/failure-modes.md`](specs/failure-modes.md) (S0041). The engine answers every line with exactly one reply line and never dies on input (a last-resort `engine.internal` reply in its read loop). It exits on stdin EOF and, on POSIX, when its parent is no longer `--parent-pid` (spike S1's watchdog; not when the parent is pid 1, where only stdin EOF applies); **both end its whole group** (`killpg(0, SIGKILL)`) when it leads one, so a plugin's child cannot outlive the sidecar holding a ledger lock (one signal with no drain after it when the sidecar is gone: engine-jobs §15, BL-0194); on Windows (S0129) the client puts it in a Job Object of its own right after the spawn, before the handshake (`app.platform.adapters.windows_job`: nested in the shell's, kill-on-close, no breakaway; the same drain runs over it, "no live member" being no listed member and every held member's process signalled), so when the sidecar is gone Windows ends the engine and all it started; it is spawned there with `CREATE_NO_WINDOW`, and has no bytecode directory yet (BL-0288). It keeps no resident ledger (INV-10).
- **In the product** (S0038; since S0058 through the scheduler): the composition root (`app.main`) builds the `EngineClient` and the engine job scheduler (`app.platform.engine_jobs.scheduler.EngineJobs`) and starts the scheduler before the bind. **No engine starts at boot by itself**: the scheduler waits for the engine lock on a thread of its own and queues the boot's `recover_all`, whose engine is the session's first (engine-jobs §5.1, §5.5), so the engine still starts in parallel with the bind and the `FT_READY` handshake; recover-all (built in S0062, engine-jobs §8.1) runs no user code, so its engine serves the next job. The outcome is the job's and an event (`engine.ready`, `engine.start_failed`, logged by the client's table since S0040), never a crash: the sidecar answers either way. On exit, SIGTERM included, the sidecar closes the engine (`engine.closed`): it signals the engine's group and waits for its drain at most the display delay (S0057, S0076). **The API is served** (S0048, BL-0105): uvicorn on the loopback socket `app.main` binds and listens on before the handshake, with `app.api.create_app` and the composition root's container (`SidecarContainer`: the version, uuid7 ids, the `NoWorkspaces` gate until BL-0102, the structured log); uvicorn's logging setup, access log, lifespan, proxy headers and websockets are off. **Waiting connections are capped** (S0299, BL-0449; ADR-0040 note of 2026-12-12): the h11 protocol is `app.main.CappedH11`, which keeps the connections whose request head has not fully arrived (from the accept, and again after each response on a kept-alive connection) in the order their waiting began and closes the oldest when one more would pass `ServePolicy.max_waiting` (64); a byte received keeps a connection's place, a connection with a request in progress is never counted, and neither is a kept-alive connection of a caller the gate admitted (`CALLER_KEY`, a proved agent hello included; S0299 RT-1); on POSIX uvicorn's `backlog` is `ServePolicy.accept_batch` (16; Windows' Proactor accepts one socket at a time and keeps uvicorn's 2048), so a burst of connects cannot take every descriptor before the cap sees it; asyncio also makes it the listen queue, which `ApiServer.startup` sets back to `LISTEN_QUEUE` (2048, capped by the OS: 128 on macOS) once serving, since macOS resets a connect past a full queue (S0299 fix round 2). No clock: a slow client is cut only while 64 other connections wait. **The stop:** SIGTERM and SIGINT (SIGBREAK on Windows) have one handler for the process's life (`app.main.StopRequest`), installed before the engine can start; it only records, never raises, so a signal at any line cannot cut the way to `engine.close()`, which every path reaches through one `finally` (failure-modes M7, decision 6). The first signal ends the serve, which waits for the requests in flight with no time limit; a later one closes their connections (`app.main.ApiServer`), since uvicorn's own `force_exit` leaves asyncio's `Server.wait_closed` waiting for open connections; the serve then ends and the engine is closed. Work on a worker thread (§2.5's execution rule for sync work) cannot be ended from outside: it holds the process's exit, not the engine's close, until it returns (S0048 verifier F1; the shell's **Quit now** of engine-jobs §9.3 ends such a sidecar, BL-0095). uvicorn's own signal handling (replace the handlers while serving, then raise each caught signal again) is kept out. The quit of the engine-jobs spec (§9.3: quiesce, Quit anyway) replaces the second-signal rule (BL-0154, BL-0095); `close()` already waits for the engine's drain at most the display delay (S0076). The engine's stderr lines are forwarded as `engine.stderr` events (`source: engine`), whose `line` is untrusted text (S0039: written to §6A's log, redacted outside debug mode). The engine command is the packaged one (below) unless `--engine-venv DIR` (development, tests, the acceptance harness) names a virtual environment.
- **Packaged layout** (S0038; ADR-0056): one python-build-standalone interpreter, two separate site-packages. `sidecar/python/` is the interpreter, with the main sidecar and its locked closure in its own site-packages; `sidecar/engine/site-packages/` holds the engine and its locked closure. The engine runs as `python -s -S -B -P -c <bootstrap> <engine site>` (`EngineCommand.for_packaged`; S0057, engine-jobs §5.1): `-S` keeps the interpreter's own site-packages off the engine's path, and the bootstrap adds only the engine's site; the main sidecar's path never holds the engine's site. So the engine's GPL-2.0-only closure and the main sidecar never share a process (ADR-0054 decision 5). The build refuses a tree where either site-packages holds more or less than its own locked closure or the other side's packages, and runs the package's self-check (`app.selfcheck`: a real handshake and ping, and both sides' paths), which the packaged `--smoke-test` judges again (§5).
- **Enforcement:** `scripts/check_engine_boundary.py` (only `engine/`, `scripts/oracle/` and `corpora/` import `beancount`/`beanquery`; inside the engine only `ledger_engine/ledger/beancount_port.py`; the engine never imports `app`; nothing outside the engine imports `ledger_engine`; inside `engine/src` only the gateway may use `import_module`, `__import__`, `runpy`, `pkgutil.resolve_name`, `exec` or `eval`); per environment, the main one cannot import Beancount (`backend/tests/architecture/test_contracts.py`, `.importlinter`) and the engine's cannot import `app` (`engine/tests/architecture/test_boundaries.py`); two licence lists (`licences.allow.toml`: `[engine]`, GPL-2.0-compatible plus the reviewed Beancount dependencies; the shared list for the main sidecar); protocol contract tests on both sides.
- **Built in the engine** (S0049): `ledger/beancount_port.py`, `ledger/overlay.py`, `ledger/policy.py`, `ledger/grammar.py` (§2.2, §2.4 rule 4); the overlay load is reached over the protocol through the `open` op (the rebuild runs Beancount's own load, ADR-0068 D1). The mirror build (S0050): `mirror/build.py` writes the rows of one load into a fresh SQLite file (`mirror/core/schema.py`, `mirror/core/rows.py`); every table has its rows (the `commodities` rows since S0086, BL-0120), and the generation publish wraps it (S0087, `mirror/publish.py`, `mirror/store.py`): the rebuild after a save publishes each loaded result, and so does the open (S0088, `ledger/opening.py`, the `open` op); the boot runs it since S0184, the switch is BL-0154. The splicing primitives (S0115, ADR-0009 stage 2): `ledger/core/source_edit.py`; no mutator calls them yet. The contract's prepare (S0116, ADR-0008 steps 1-3): `ledger/contract.py` over `ledger/core/semantic_diff.py` and `ledger/core/entry_keys.py`, served as the `preview` op (`ledger/preview.py`); its producers are registered in `preview.PRODUCERS` (S0235: `txn.add`, the first), and any other mutator is refused; the sidecar's preview use case, the `PlanStore` and the routes come with the confirm (BL-0106).
- **The engine lock** (S0053; engine-jobs spec §5.1; ADR-0064 amendment of 2026-10-28): the composition root names `app_local_data/locks/engine.lock` (`EngineCommand.engine_lock`), the client passes it as `--engine-lock` with the app folder's identity from start (`--app-folder-id DEV:INO`, S0102), and every such engine takes a whole-file `flock` on it right after its handshake reply and holds it for its life; the scheduler waits for it (`app.platform.adapters.engine_lock.wait_engine_lock`, on a thread of its own) and releases it at once **before every fresh engine** (S0058; the queue table asks for the wait at boot and whenever a fresh engine is needed, §5.1, §15), so an engine of an earlier session has ended before this session's first engine does any work, and a plugin's child that left an engine's group holding the lock delays the next engine with the advice; while a wait lasts past the display delay the advice (`msg:advice`, `design/generated/engine-job-texts.md`) shows. A wait that fails (an `OSError`) starts no engine: it is logged `engine.start_failed`, the jobs that need an engine end `ENGINE_UNAVAILABLE {cannot_start}`, and the next job that needs one waits again. Both sides create `locks/` if it is missing (on POSIX). On Windows (S0128, S0129) the engine takes `LockFileEx` over the whole file and the sidecar's wait takes the same through `app.platform.adapters.windows_files`, holding the app folder without delete sharing after checking its identity, and making nothing.
- **The app-local-data folder** (S0100, BL-0163 (a); ADR-0012 amendment of 2026-11-11): the composition root makes it if it is missing (never its parents) and syncs its parent at every start, before the log is opened in it (`app.platform.adapters.app_folder`); a failure exits with code 2 before the handshake (`msg:start.app_folder`). The save, recovery and the engine lock write and sync only inside it. `prepare` answers its identity `(st_dev, st_ino)` (`AppFolder`, S0102, BL-0244; on Linux with the birth time, BL-0262; on Windows the volume serial and the file ID, the file ID again as `born` on NTFS and ReFS, as the engine computes it, S0129): the lock wait, the engine lock, the save, the recovery ops and the bytecode fill write there only while it is that object; a folder removed or replaced while the app runs gets nothing, and the jobs end `ENGINE_UNAVAILABLE {app_folder_missing}` or `CHANGE_NOT_SAVED {app_folder_missing}` (quit and reopen; engine-jobs §6.1 step 8).
- **The app-instance lock** (S0176, BL-0100; ADR-0062 decision 3): right after the app folder is made, before the log, the composition root takes `app_local_data/locks/instance.lock` without waiting (`app.platform.adapters.instance_lock`: `flock(LOCK_EX | LOCK_NB)` through the app folder's checked descriptor, `O_NOFOLLOW`, never inherited; on Windows `LockFileEx` with `LOCKFILE_FAIL_IMMEDIATELY`, `windows_files.take_lock_now`) and never lets go of it: the process's end does, a kill included, so a sidecar whose exit is held by work on a worker thread still holds it. Held by another process: exit 2 before the handshake with `app.main: refused: Finzytrack is already running.` (`msg:start.already_running`), nothing written. Any other failure (the folder replaced, a link at the name, a file system that cannot lock): exit 2 with `msg:start.instance_lock`, never "already running" and never a start without the lock. `--workspace` inside the app-local-data or app-cache folder, or containing one of them, is refused at parse (S0173 F4; S0176, BL-0330); the boot's open refuses the same for every target by the folders' identity (`path_key`), so another spelling or the registry's target is caught too (`WORKSPACE_NOT_OPENED {app_folder}`, S0184 round 1).
- **The app cache folder** (S0087 round 1): the composition root starts every engine with `--app-cache <app cache>` (`EngineCommand.app_cache`), the only place the mirror's publish writes (`design/specs/mirror/publish.md` §2); no request names a folder.
- **The scheduler** (S0058; engine-jobs §3-§5, §11; ADR-0064): `EngineJobs` runs the queue table (`app.platform.engine_jobs.queue`) on one scheduler thread and the running job on a worker thread; requests (submit, Cancel, a client that goes away, Try again) are table steps; a job's requests go only to the engine its `Start` gave it (`EngineClient.call(..., spawn=False)`); the client reports each engine it spawns (`on_engine_spawned`) and each end (`on_engine_ended`), and the scheduler names the engine by the queue's number of its `Start` (§5.3); after a job's failed call it reads the client's state, so the restart bound and an incompatible engine make the queue's engine unavailable (`ENGINE_UNAVAILABLE` for every job meanwhile) until the window lets a stop go or Try again (a table step whose reset of the client runs on its own thread; the caller never waits for the engine); every effect of a step is carried out even if one raises (a bug, logged `jobs.internal_error`), and the status is published before a request is answered; each engine's end is logged with its job (`engine.exit`). What a job shows (its phase, "Still working…", Cancel where it would do something, the advice) is `app.platform.engine_jobs.text`, for the UI of BL-0092.
- **Recover-all's ops** (S0062; engine-jobs §8.1): `recover_list`, `recover_try`, `recover_act` (`ledger_engine.protocol.recovery`), refused `engine.no_engine_lock` by an engine that has not taken the engine lock, so the listing, every try and the blocked screen's actions run only in an engine that excludes every engine of an earlier session; the sidecar decodes them strictly (`engine_protocol.decode_recover_*`) and orders them in the boot's `recover_all` (`app.platform.engine_jobs.recovery`).
- **The folder identity op** (S0184; engine-jobs §6.3): `identify` (`ledger_engine.protocol.identify`) answers a folder's canonical path and `path_key` (read only, in an engine holding the engine lock); the boot's open asks it first, so the registry key and the registry's `folder_key` come from the engine's one home for `path_key` (`app.platform.engine_jobs.opening.run_folder_open`), and then for the app's own folders, so a folder that is, holds or is inside one is refused by identity (S0184 round 1).
- **Not built yet:** the engine's other operations over the protocol (BQL, facts) and, with the first op that returns rows, the refusal of a reply over the line limit and paging (BL-0082; the protocol's cost per write was measured in S0106: 25-31 ms at 54k entries, `backend/scripts/measure_protocol.py`); the rest of §6A (BL-0093); the decision log of engine-jobs §12 (BL-0154).

### 2.1 Shape: vertical feature slices over a shared kernel, functional core and imperative shell

The main sidecar is one Python package, `app`, in `backend/src/app/`; the ledger engine is `ledger_engine`, in `engine/src/` (§2.0). Two axes organize both:

1. **Kernel versus slices (EP-11).** A small set of shared packages (`domain`, `platform`, `ledger`, `mirror`, `workspaces`) is the kernel. Every user-facing capability lives in one **feature slice** (`accounts`, `transactions`, `importing`, `recipes`, `investments`, `prices`, `budgets`, `documents`, `settings`, `ai`). Slices depend on the kernel. They never depend on each other, except through a small set of declared edges (§2.4).
2. **Core versus shell, inside every package (EP-01).** A package's `core/` is pure: functions and frozen value types over plain data, with no I/O, no clock and no framework. The package's shell (`usecases.py`, `http.py`, the adapters) orchestrates the I/O through injected ports and calls the core. Core modules are *deep* (EP-02): a few public functions over a cohesive implementation, not a scatter of tiny helpers.

This is the review:L1 §1.2 layering (`api → usecases → domain`), corrected in three ways:
- **Vertical slices.** L1 had horizontal `usecases/` and `domain/` trees with one module per feature. For a tree built one vertical at a time (ADR-0002), co-locating a feature's core, use cases, HTTP edge and AI capabilities keeps each slice reviewable as one unit (`PROCESS.md` (area review)). The layering survives inside each slice, and import-linter enforces it.
- **`ledger/` carries no resident snapshot.** ADR-0011 supersedes review:L1 §1.4. The loader runs once per operation and its result is released.
- **`integrations/` dissolves into ports and adapters.** Pure parsing and request-building live in the slices' registries. The I/O adapters live in `platform/adapters/`.

### 2.2 Package map

The tree below is the target tree of the review (review:L1, review:backend-survival), corrected as above. review:99 called the boot package `app/lifecycle`; this document uses `app/boot`, as ADR-0002 and review:backend-survival §5.4 do.

```
backend/src/app/
  domain/        KERNEL, pure. Money/Amount, Commodity, AccountName and Tolerance as value types
                 (their only constructors live in ledger), dates.civil_date (today),
                 rounding policy, metadata vocabulary, PriceIndex,
                 the DomainError taxonomy, the shared tagged-union Result types; accounts.KINDS,
                 the five canonical account kinds' one display order (S0251),
                 parse.py (S0282): the one amount and date parser for import (every sign form, digit groups
                 checked, impossible dates refused)
  platform/      KERNEL, mostly ports. Port protocols (Clock, Ids, Rng, FileSystem, Http, Imap,
                 Llm, SecretResolver, Locks, ProcessInfo, EnginePort), the registry base
                 (self-describing catalogs), observability (log context, @timed), the PlanStore,
                 the error-code registry
    engine.py    EnginePort and its typed results (EngineInfo, EngineRefusal, EngineFailure), a job's events and
                 the engine's end report (S0035, S0057)
    engine_protocol.py  the protocol codec: encode requests and proceed, decode replies and job messages strictly
                 (pure) (S0035, S0057)
    engine_supervision.py  the engine's supervision statechart: RestartPolicy and the pure transition table (S0040,
                 S0057)
    engine_jobs/queue.py  the engine job queue's decisions: dispatch, Cancel (your own job only), the commit-point
                 step, the advice on the timer, the lock before every fresh engine, the engine unavailable; a pure
                 table (engine-jobs spec §3-§5, S0053, S0058)
    engine_jobs/scheduler.py  the scheduler shell: runs the table on one thread against the engine client; jobs,
                 tickets, the engine's books, the lock wait, the timers (S0058)
    engine_jobs/text.py  what the user reads about a job: its phase, Still working, Cancel, the advice (S0058);
                 every text of the three text modules is rendered in design/generated/engine-job-texts.md (S0079);
                 the quit's state and its two confirmations, `quit_view` (S0189)
    engine_jobs/quit.py  the quit's actions over the scheduler, `Quit`: begin (the quiesce with no target), Quit
                 anyway, the view; no state of its own (engine-jobs §9.3, S0189)
    engine_jobs/recovery.py  recover-all's work: the listing, the blocked screen's actions, each journal's try,
                 all as engine ops; Cancel per journal, a death, `not_tried`; the report and its match to a workspace
                 by registry key, lineage and `path_key` (engine-jobs §8.1, S0062)
    engine_jobs/recovery_text.py  §11's blocked-screen texts and confirmations, the undo notice, the Reopen
                 texts for the save (S0062)
    engine_jobs/recovery_actions.py  the blocked screen's offers (Keep, Delete the kept copy, Delete it) built from
                 a report, each bound by an id over the facts its confirmation comes from; `resolve` at the press;
                 what the action did (`acted_of`) and its outcome sentence (engine-jobs §8.1, S0191)
    engine_jobs/opening.py  the open job's work (engine-jobs §2, §7, S0088): the `open` op, at most 3 tries in a fresh
                 engine each, then `LEDGER_CHANGING`; `WRITES_PAUSED` on an `.open` journal; `Opened` with whether
                 its mirror is ready for saves; submitted as the switch's own job (the switch: BL-0154); the
                 open of a folder (S0184): `identify` first, the registry key for its `path_key`, then the open
    engine_jobs/save.py  the save job's work: one `save` op; after an engine death, the outcome read from disk by a
                 fresh engine (`save_outcome`) and decided by the pure `save_outcome` (§6.6); each answer as a
                 registry error; lower-case session ids (engine-jobs §6.1, §6.6, §11, S0063); save_text.py §11's
                 texts for a save that did not end "saved" (S0063)
    engine_jobs/preview.py  the preview job's work: one `preview` op, at most 3 tries in a fresh engine each
                 (`moved`), then `LEDGER_CHANGING`; its refusals as the contract's codes, `stale` as
                 `WORKSPACE_NOT_READY {WARMING}` (engine-jobs §2, §7, §11, S0117)
    plans.py     write plans (texts and hashes, never entries), the preview hash and the bounded `PlanStore`
                 (TTL, count and bytes, the newest kept; a plan used once; a switch drops plans) (§2.5, S0117,
                 S0120); `LARGE_FILE_BYTES`, the large-file tip's threshold; since S0238 the plan's `Binding` (what
                 the propose showed, the reason included, all in the hash), quotas per caller class, an apply's claim
    trail.py     the activity trail's port, its pending and outcome records and their strict codec (S0238;
                 shared-layer §3); its bound and the trim's pure choice (`TrailPolicy`, `trimmed`; S0244)
    engine_jobs/create.py  the create job's work: one `create` op; after an engine death, a refusal or a bad
                 reply, the outcome read from disk by a fresh engine (`create_outcome`) and decided by the pure
                 `create_outcome` (engine-jobs §1, §8.2, S0080); create_text.py §11's texts for a create that did
                 not end "created", naming what the job left; `FolderJob`, that work for a create or a copy
    engine_jobs/copy.py  the copy job's work: one `copy` op, read from disk after a death (`copy_outcome`), on
                 the create's `FolderJob` (engine-jobs §8.2, S0081); copy_text.py §11's texts for a copy that did not
                 end "copied"
    adapters/    the only place that does real I/O: real fs (atomic replace, fsync_dir), portalocker
                 locks (incl. the legacy-lock detection, ADR-0062), httpx, imaplib+TLS,
                 Pydantic AI gateway, .env resolver,
                 engine_client (spawns and supervises the ledger engine, S0035; no time limits, S0057),
                 engine_group (one engine's process group: signal, drain before the reap, S0057),
                 windows_job (the engine's Job Object on Windows, S0129), windows_files (the app folder's
                 identity and sync and the engine-lock wait on Windows, S0129; the app-level files'
                 handle-relative create, rename, removal and read, S0185; the trail's folder make and open,
                 listing through a handle and exclusive rename, S0246),
                 engine_lock (the sidecar's wait for the engine lock at start, S0053),
                 instance_lock (the app-instance lock: one Finzytrack per app folder, S0176),
                 app_files (the app-level files' bounded read, never through a link, and their whole-file
                 replace: a new temporary synced, renamed over, the folder synced, through the app folder's
                 checked descriptor; S0182; on Windows the same steps through the app folder held without
                 delete sharing, the temporary renamed through its own handle, a share refused, S0185),
                 trail_files (the activity trail's records in `local/<key>/activity/`: created once, never through
                 a link, synced with their folders, S0238; the trim's deletes, the outcome before its
                 pending record with a sync between, and leftover `.part` files, S0244; one set of rules
                 over a folder port with a POSIX and a Windows form, on Windows the record renamed to its
                 name through its own handle without replacing, a share refused, S0246)
  mirror/        KERNEL, the read half (the build half is in the engine, below).
    files.py     the read-only open of a mirror file, checked to be one (header in rollback mode, no hot
                 journal, a well-formed `meta`; `mode=ro`, `query_only`; MirrorUnavailable) (S0052);
                 pin(mirror_dir): one readlink of current.db, the generation's path for a request's
                 whole life (publish.md §7; S0087)
    model_map.py the mirror-publish model's no-op marker `tla_action` (formal/tla/mirror-publish/MAPPING.md; S0087)
    reader.py    typed reads returning domain DTOs (built S0052: `info`, `ledger_errors`)
    query.py     QueryRunner: the one hardened runner for user SQL (L5-07; built S0052: authorizer
                 allowlist, working timeout, row cap, memory bounds held while it runs, no temp
                 file); later dsum, price_asof,
                 steps schema (ADR-0029, M7)
  workspaces/    KERNEL. The workspace format and the open/switch machinery (ADR-0017 to ADR-0021, ADR-0063).
    format/      manifest models, per-file markers, assess_workspace, assess_portability,
                 resolve_open_target, safe export/import plans (pure; extractable as one package; built:
                 manifest.py, `read_manifest(bytes) -> Manifest | ManifestNewer | ManifestInvalid`, S0051;
                 `encode_manifest`, S0080; registry.py, the registry's format 1 and its pure operations:
                 registry key vs lineage id, one row per folder `path_key`, `record_opened`, `forget`, `recent`,
                 S0182; assess.py, `assess_workspace(folder, probe)` over what the read-only
                 probe saw, S0173)
    probe.py     the open's read-only look at a folder: `stat`s and one bounded manifest read, never a write
                 (`probe_workspace`, S0173; INV-30)
    writes.py    the write contract's preview and confirm use cases: the plan kept, bound to its workspace, root,
                 generation and hash, the acknowledgements, the plan's own checks and the promotion guard
                 (ADR-0014), then the save job (§9.2, S0117); `WorkspacePreviews`, a propose's preview for the open
                 workspace's container (S0236)
    applies.py   `changes.apply`'s use case: an AI caller applies only its own plan (S0286, `may_apply`), the
                 confirm's checks, a change id claimed for the plan, the trail's
                 pending record before the save and its outcome after, a repeat answered from the trail; the
                 change's status for `changes.get` (S0238)
    settling.py  the open's settling of the trail (S0259, BL-0423): a change a crash left without an outcome
                 gets the one its save's own journal entry proves (`save_outcome`, engine-jobs §6.6), before
                 the engine's `open`, after recover-all
    diff.py      a planned file's change as unified-diff hunks from protocol v3's splices (S0236)
    creation.py  a new workspace's `.finzytrack/` files for the create job: the manifest with a new lineage id
                 (engine-jobs §8.2, S0080); a copy's, with a new lineage id and the source root's name (S0081)
    open_record.py  the open-workspace record's table: at most one open workspace, `switching` while a switch closes
                 it, an open accepted only after a recover-all begun since the last close has ended and does not
                 block it, recover-all only while none is open; the gate's answer (`access`) (S0179; INV-28, INV-31,
                 INV-32)
    open_workspace.py  its shell, the API's workspace gate: the record under one lock, telling the job scheduler
                 and the plan store each open and close (S0179)
    switch.py    the switch's table (S0188; ADR-0063 decision 1, engine-jobs §9.1): assess, quiesce, close and
                 recover, open; Stay before the close, Cancel of its own job after it; each end's screen actions
    registry.py  the registry's holder `WorkspaceRegistry`: `workspaces.json` read once at wiring (never
                 written by the read), the gate's `registered` and the open's `resolve(key)` from memory, and its
                 one writer under one lock (`record_open` only for an open job's `Opened`, INV-29; `forget`, the
                 row only); a newer or damaged file refused, never written (S0182, BL-0337; INV-17)
    containers.py  the open workspace's `WorkspaceContainer` (its key, mirror folder and reads; never a ledger,
                 never a connection kept), the `WorkspaceSlot` the record keeps in step (built at the open, the
                 same object after Stay, released at the close; a second one raises: ADR-0063) and the user
                 container's `GenerationFloors` (publish.md §3) (built S0204, L1-07). The `UserContainer` itself
                 lives in `main.py`: it holds the boot's and the switch's shells, a layer above this package
    legacy.py    legacy detection, classification, adoption plan (Copy only), legacy-lock detection (ADR-0020, ADR-0062)
  boot/          assess_app, app-level transitions, the lifecycle executor (plan -> consent ->
                 backup -> apply -> record), the migration framework, content packs, demo workspace (built,
                 S0173: core.py, the boot's end from its recover-all and its target's assessment; sequence.py,
                 the `Boot` holder and the one boot order; text.py, the problems' cause sentences;
                 opening.py, the boot's and the switch's open of a folder: identify, the open job, the record,
                 "last opened", S0184; switching.py, the switch's shell `Switcher`: the table under one lock, its
                 thread, the record, the queue's quiesce and window, the boot's open path, S0188)
  content/       shipped, read-only content packs: widget library, seed dashboards, rule templates,
                 themes, demo scenario fragments + the deterministic demo/corpus generator (ADR-0022)

  accounts/      SLICE. Ledger Profile, account catalog, period balances (ADR-0049, L3-06),
                 open/close/update, move_postings/rename/merge/delete (ADR-0049), booking-method field
  transactions/  SLICE. Filter/list (exact account or subtree); add.py: `transactions.add`, the first propose
                 (S0236: the accounts checked against the mirror, INV-15; the `Proposal`); single-entry edit/delete (write stage 4,
                 @@, typed metadata merge), bulk edit, account statement with running balances, undo
  changes/       SLICE (shared). `changes.apply`, the one apply, and `changes.get`, a change's status and record in
                 the activity trail (S0238; shared-layer §2.4 item 4, §3); `changes.list` (S0240) with its pure rules in
                 `activity.py` (order, filters, outside rows from the sha chains, keyset pages; S0251: the net
                 effect's order and the trail's client names); `undone.py` (S0261), the one "undone" rule the
                 list, `changes.get` and `propose_undo` share; `undo.py` (S0267), `changes.propose_undo`, with
                 `undo_request.py`, the pure builder of the engine's `data.undo` request; an undo's plan is applied
                 by `changes.apply` and recorded with `undoes` (S0276)
  importing/     SLICE. Import pipeline (ADR-0027): read -> adapt -> normalize -> resolve -> reconcile -> match ->
                 suggest; Draft sessions; matcher (bank and holdings reconciliation); categorizer;
                 RuleStore; commit via contract inserts. Adapter registry = importers + statement parsers.
                 Built (S0282): `core/buckets.py` (lines, not transactions, rejected rows; `tally`),
                 `core/csv_rows.py` (a CSV file's rows streamed from its bytes, the rule's first and last physical lines cut
                 off first, S0290), `core/rows.py` (a source's rows in their part: header, body, footer),
                 `core/tabular.py` (`read_rows`: a rule's rows into outcomes, every row in one bucket, by the rule's stated
                 `column_count`; without it, the proposal to confirm),
                 `core/sheet_rows.py` (a sheet's typed cells as text, the sheet's table; S0296),
                 `adapters/spreadsheet.py` (XLSX: the expansion-ratio guard, the parts it needs streamed
                 through defusedxml, the rule's sheet, rows to `grid_rows`; S0296),
                 `adapters/old_xls.py` (the old binary XLS: its records scanned for the sheets, the stated
                 range and the formulas, its shared strings walked, then read by xlrd on the bare stream holding
                 only the records the reader needs; S0332, BL-0512),
                 `adapters/compound_file.py` (one stream of an OLE2 compound file, each sector read once),
                 `rules/model.py` (v0.3's rule format read from its mapping); the parsers are
                 the kernel's (`domain/parse.py`)
  recipes/       SLICE. Validator (strict, located issues), step DAG interpreter, memo, ledger step
                 measures, transforms, compute functions, viz registry + viz-input adapters, BQL steps,
                 ad-hoc query (Analyze)
  investments/   SLICE. Holdings/value as of a date from booking, simple gains, CDs, booking-method
                 previews and lot picker data, one-upload sync (on importing's matcher)
  prices/        SLICE. Price-source registry (pure request builders + parsers), cadence and staleness,
                 price writes through the contract (sidecar as member file)
  budgets/       SLICE. custom "budget" directives (contract inserts/replaces), budget_resolver (ported)
  documents/     SLICE. Document store, orphan scan (never ledger sources, M-2)
  settings/      SLICE. App and workspace settings stores (ConfigStore successor: no path fields, INV-27)
  ai/            SLICE. Capability registry consumer, capability profiles, conversation store,
                 proposal flow (plans bound to ws + conversation), LLM provider profiles (ModelCaps)

  ops/           KERNEL (S0228; shared-layer §2.2): the operations contract. op.py (`Op`: name, version, kind,
                 scope, input/output models, declared errors, `run`; `Caller`), context.py (`OpContext`, what a run
                 receives), registry.py (`Registry`, the one explicit tuple, checked), dispatcher.py (gate,
                 container, worker thread, run, the gate again, envelope, bytes), gate.py (the workspace gate's
                 rule), paging.py (`Page[T]`, the opaque cursor), envelope.py (the answer's models), proposal.py
                 (a propose's answer; answered since S0236), guard.py (the reconciled-balance guard, S0239: the
                 balance assertions a plan breaks that passed in the baseline generation, handed to the preview
                 by the operation, bound in the plan). No fastapi
  status/        SLICE (shared; S0228): operations.py: `workspaces.current`, `ledger.errors`, `workspace.version`
  query/         SLICE (shared; S0228): operations.py: `query.schema` (from surface_gen.py, generated from the
                 mirror surface spec) and `query.sql` (over the one QueryRunner)
  mcp/           EDGE, framework-free (S0232; `mcp-framework-free` contract: no fastapi, starlette, uvicorn, httpx):
                 `server` (JSON-RPC over bytes: initialize, ping, tools/list, tools/call through the dispatcher;
                 the agents' in-flight bound), `encoding` (untrusted texts wrapped, the tool result's JSON);
                 mounted at `POST /mcp` by `api/mcp_route.py`; an agent's ledger read checks freshness first
                 (S0248); `bridge` (S0248): the stdio bridge Claude Desktop starts (`python -I -m app.mcp.bridge
                 --app-local-data DIR`), standard library only, the run file read and checked per request
  api/           EDGE. App factory, envelope, error translation table, request-id middleware, LAN guard
                 and shell token, ws resolution dependency, route assembly, openapi export (built: health, boot,
                 switch, quit.py the quit's routes, S0189; agents.py "Allow AI agents", S0248); ops_routes.py, one generated route per registered
                 operation (S0228); it reads only the registry, never a slice
  main.py        COMPOSITION ROOT + sidecar entry: CLI args, roots, `build_user_container` -> `UserContainer`
                 (the API's container, S0204), uvicorn; `REGISTRY = Registry(status.OPERATIONS + query.OPERATIONS
                 + …)`, every slice's operations (S0228)
```

The ledger engine's tree (ADR-0054; `engine/`, its own environment):

```
engine/src/ledger_engine/
  __main__.py    the engine process, run by the sidecar's bootstrap under `-s -S -B -P` (S0035, S0057)
  protocol/      messages.py (the message models: the schema's single source), schema.py (generates
                 contracts/engine-protocol.schema.json), server.py (the stdio loop, channel, watchdog) (S0035)
  ledger/        KERNEL. Beancount wrapped, never re-implemented (EP-03, INV-02).
    core/        source_edit.py (Fava-ported splicing, pure over a Snapshot of bytes: locate, route_insert,
                 replace_token, apply_edits, revert; the Edit/EditPlan types; S0115); entry_keys.py (an entry's
                 canonical key: the parsed value without location; an error's key: type, entry and message
                 without locations, from a `ledger_errors` row; S0116); semantic_diff.py (IntendedChange and the
                 contract's steps 1, 2 and 2b: parse, diff, outside_spans; S0116);
                 ledger_set.py: LedgerSet, the extended Fingerprint as a value, encode/digest (S0051)
    overlay.py   load(root, overlay, policy) -> Loaded | LoadRefused  (the D2 replica of _parse_recursive, pinned;
                 ADR-0010; encrypted files, unreached candidates and policy refusals refuse the whole load) (S0049);
                 every file parsed from the bytes it read, so `Loaded.fingerprint` is what the load read (S0051);
                 Beancount's documents step walks the listing it took, with the files the save creates under a
                 root (matched by path_key) added, so the prediction sees the disk after the write (S0067);
                 Beancount's own load raising on the ledger is `LoadRefused` (number-failed, beancount-failed),
                 never raised; `Loaded.warnings` on numbers Beancount rounded, apart from its errors; every load in
                 `beancount_port.BEANCOUNT_CONTEXT`, the caller's context restored (S0098)
    precision.py the warnings on numbers Beancount's 28 digits rounded: written numbers (its lexer), filled-in
                 amounts (its own fill at 64 digits); divisions never warn (BL-0123, owner 2026-11-10, S0098)
    load_failure.py what a load names when Beancount's own load raises: why, the file and line (S0098)
    fingerprint.py  observe(ledger_set) -> Fingerprint: the disk asked the loader's own questions (S0051; ADR-0008
                 step 4, ADR-0015; SHA-256 per file per the engine-jobs spec §1, not ADR-0015's mtime and size;
                 also each include's glob answer, plain paths too, documents listings with each name's presence, the
                 files of the `document` entries Beancount checks; since S0099 each module the load's imports
                 looked up, asked again of the path search with the same folders and the file found hashed)
    imports.py   recording(into): what a load's imports read, for its fingerprint: every path-search lookup with its
                 folders, its answer, the found file's SHA-256 taken before the loader reads it and a package's
                 folders' importable names; sources only, never cached bytecode (S0099 r1); one load with
                 plugins per engine process (S0099, BL-0124)
    policy.py    LoadPolicy: may_read, may_run_plugin, may_add_pythonpath, may_scan_documents (built: the desktop
                 body, which allows all: v0.4.0 has no trust prompt, so a ledger's plugins and insert_pythonpath
                 run as Beancount runs them, as bean-check and Fava do; limit: opening a ledger runs its code, so
                 open only ledgers you trust (ADR-0040 amendment "no trust prompt on desktop in v0.4.0"); a later
                 trust prompt is BL-0156 and the hosted body ADR-0041, both post-v0.4) (S0049)
    contract.py  the write-safety contract's prepare (ADR-0008 steps 1-3, S0116): apply_edits, parse, semantic
                 diff, outside-span identity, the overlay load of the candidate, the new error keys against the
                 baseline; each step fail-closed; Prepared (texts, hashes, the plan's fingerprint, new errors)
                 or Refused naming the step
    preview.py   the preview job (engine-jobs §2, §7, S0116): the `.open` journal, the published generation the
                 plan was made on as the baseline (fresh, this ledger's, this build's), the snapshot of its
                 files, the mutator's producer (`PRODUCERS`; S0235: `txn.add`), prepare, the re-check; it
                 writes nothing; protocol/preview.py its op preview
    writer.py    the single commit path: locks -> fingerprint -> backup -> atomic write -> read-back; built:
                 durable_commit, the durable order of engine-jobs §6.1 step 8 through `fs.port` (S0060), with
                 the rollback of §6.4 on any failure from the `.open` journal on (S0061)
    restore.py   the restore shared by the rollback (§6.4) and recovery's per-journal try (§8.1 steps 2-4):
                 restore, recover_journal (S0061); handles.py the per-folder handles with the path guard and,
                 for the undo, the folder check (each folder still the one its journal records, S0089), the
                 owner's hard-link rule, the write mode per volume (write_mode: the swap, or the best-effort
                 mode without it, with move, ADR-0068 D2, S0071), and displaced/keep: an outside save a swap or a clean-up
                 meets goes to a kept name beside the file, never swapped back (ADR-0013 amendment, S0061 r1)
    recover_all.py  recover-all on disk inside an engine that holds the engine lock: list_journals (each journal
                 folder synced first, `.part` removed; a link in place of a key or journal folder listed read-only
                 and unlisted `linked` when it holds an `.open` record, S0077), inspect, keep, delete_kept,
                 delete_created (engine-jobs §8.1 "Afterwards", S0062); protocol/recovery.py its ops recover_list,
                 recover_try, recover_act
    save.py      the save job in the engine (engine-jobs §6.1 steps 1-7 and 9-11 around `writer.durable_commit`):
                 an encrypted file name refused first, this workspace's records, no lock of its own (ADR-0068
                 D3, D4, S0071: the engine lock is the guard), the gate, the commit point; no Beancount load (ADR-0068 D1, S0070);
                 and `outcome`, §6.6's reading of the disk after a death (S0063);
                 protocol/save.py its ops save, save_outcome
    rebuild.py   the rebuild after a save (engine-jobs §6.7, S0070): Beancount's own loader without the pickle
                 cache between two observations of the ledger set; `loaded` with counts, or `moved` with the set
                 to try next, or `refused` when Beancount's load raises (S0098); then the publish
                 (mirror/publish.py, S0087) with the precision warnings; protocol/rebuild.py its op rebuild
    opening.py   the open job (engine-jobs §2, §7, S0088): the cleanup, the `.open` journal, a fresh generation
                 kept, else the overlay load and its publish, stamped with exactly what it parsed; it writes only
                 the workspace's mirror folder; protocol/opening.py its op open
    publishing.py what the open and the rebuild share (S0088): the target, the `.open` look (the preview's too),
                 freshness, the re-check
    create.py    the create job in the engine (engine-jobs §8.2, S0080): an empty target, exclusive writes, read-back,
                 Beancount's own load of the new ledger (no error, only the job's files), the commit point,
                 `.finzytrack/` last by an exclusive rename, read back; a stop removes only what the run made and names what
                 it keeps (owner, 2026-11-07); and `outcome`,
                 §1's "resolved from disk" after a death; protocol/create.py its ops create, create_outcome; `Run`
                 with `Steps` is the writer a copy shares
    copy.py      the copy job in the engine (engine-jobs §8.2, S0081): the legacy locks tried and held for the reads,
                 the source loaded once (the overlay load: its fingerprint is checked again just before the commit
                 point), no `.open` journal naming a source, the layout and rewrites of `include`, documents and
                 `document` lines (core/copy_layout.py, pure), no file the file system encrypts (Windows' EFS:
                 the port's `EntryStat.encrypted`, asked before anything is written and again at the re-check, S0138),
                 every file streamed into the create's writer, "loads the same" (loads_same.py: entries, errors and
                 options, paths mapped back) on the copy loaded in a fresh process (fresh_load.py, copy_check.py);
                 protocol/copy.py its ops copy, copy_outcome
    history.py   the history trim after a landed save, in the save's engine (engine-jobs §6.5, S0074): the newest
                 16 of each kind kept in the key's journal and backups folders; never an `.open` or `.part`
                 journal or its backups, nor the save that just landed; core/history.py the pure choice
    core/recovery.py  the per-file judgement of recovery (pre, post or a stop; the temp rule) (S0061)
    paths.py     canonical_path, path_key over `fs.port` (engine-jobs §6.3; S0060); core/paths.py the folding
    core/journal.py  the write-intent journal's record: fields, versioned encoding, names (ADR-0012; S0060)
    grammar.py   parse_account(text, roots), account_root, account_roots, parse_currency, transaction_balance,
                 balance_assertion, via beancount_port (ADR-0024) (S0049); the one home of the account and currency
                 grammar, the root names and the balance check (`@concept`, scripts/concept_counters.py, S0104)
    beancount_port.py  the only module that imports beancount.*: typed facade, its LOAD_STAGES and WRAPPERS; the
                 one home of the tolerance and of number reading (`@concept`, S0104);
                 untyped Beancount modules have local stubs in engine/typings/ (S0049)
  fs/            pathmodel.py (S0127, BL-0279: the path model per OS, pure; HOST by sys.platform, host() at each use:
                 POSIX exactly as before, Windows a drive, UNC or volume-GUID root first, `\`, the `\\?\` prefix as a
                 spelling, reserved device names, trailing dots and spaces and Windows' invalid characters refused,
                 ordinal upper-case folding; split, join, normal form and the copy layout's lexical operations; every
                 absolute path of the engine, the journal and the protocol goes through it; `simulating` for tests only);
                 the file-system port for writes (S0060): port.py (FileSystem.resolve with the object's identity,
                 open_dir -> DirHandle: read, stat, sync_file, create exclusively with the xattrs of the file it replaces and
                 sync, swap, exclusive rename, plain rename (S0065), remove, mkdir, rmdir, sync, path by F_GETPATH,
                 allowed (access(2) with ACLs), caps (the volume's RENAME_SWAP and RENAME_EXCL, S0065), volume_id and mark (the drive's volume UUID, the file system, the folder's creation time, S0089), acl (the folder's ACL entries, each
                 with its kind, bits and flags, never its subject, S0061 r6-r7; judged by ledger/handles.blocking_entry); LegacyLocks, the legacy app's
                 write lock for Copy (BL-0026); same_path, the path guard's comparison), darwin.py (F_FULLFSYNC, renameatx_np on the folder's
                 descriptor, a file resolved through its folder and stored name, never F_GETPATH on a hard-linked
                 file; fcopyfile for xattrs only, no ACL; acl_get_fd_np for acl, _RMFILE_OK for
                 REMOVE_ENTRIES, X_OK for SEARCH; DarwinLegacyLocks, flock as portalocker 3.2.0; macOS-only: its
                 import raises ImportError elsewhere), linux.py (S0125: renameat2 RENAME_EXCHANGE and RENAME_NOREPLACE
                 on the swap file systems by mount type, fsync, /proc/self/fd for a folder's path, drive UUID by
                 BTRFS_IOC_FS_INFO, FS_IOC_GETFSUUID or udev, statx birth time, case folding by mount type and
                 FS_CASEFOLD_FL, access(2) plus statx lock flags; Linux-only), posix.py (what the two share: the
                 reads, the exclusive create, the entry operations, the resolve walk, the legacy flock; imported
                 only by the adapters), this_os.py (the one selection point, S0113: for_this_os,
                 legacy_locks_for_this_os give the macOS adapters on macOS, the Linux ones on Linux, the Windows
                 ones on Windows in the engine's placeholder mode (S0150), and raise UnsupportedPlatform
                 elsewhere; folder_identity is POSIX's; nothing else imports an adapter,
                 tests/architecture/test_platform_selection.py); the
                 in-memory fake with a durable layer and crash/power-loss injection is engine/tests/fakes/memfs.py
  mirror/        the build half: projection of a LoadResult into SQLite.
    core/        schema.py: the tables, the DDL, the r_* and compatibility views (S0050); rows.py: the row
                 builders, pure (S0050), the one home of the account kind (`@concept`, S0104)
    build.py     build(loaded, path, today, stamp) -> Built | BuildFailed: a fresh file or none (S0050)
    publish.py   generation publish: open_folder, clean, new_name, publish, swap, read_published, fresh
                 (design/specs/mirror/publish.md, S0085; built in S0087; Windows' pointer file S0130), all
                 through one folder handle of the file-system port that follows no link
    store.py     SqliteStore: the build into a created generation (SQLite's mode=rw open, the identity
                 check) and the read of a generation's meta (S0087)
```

Each slice has the same internal layout, so an agent finds things by convention:

```
<slice>/
  core/          pure: plans, edit producers, state tables, calculations   (no I/O imports)
  ports.py       optional: slice-specific port protocols (e.g. CategorizerModelStore)
  usecases.py    the slice's public interface; shell orchestration through ports
  schemas.py     Pydantic edge models (request/response); parse into core types, never leak into core
  operations.py  the slice's operations, declared as data (`app.ops.Op`) over its use cases; the HTTP
                 routes and the MCP tools are generated from them (S0228, shared-layer §2.2: replaces the
                 planned http.py and capabilities.py; no fastapi in a slice)
  registry.py    only where variation is real (EP-05): adapters, sources, functions, transforms, viz
```

### 2.3 Responsibilities, public interfaces and allowed dependencies

"Public interface" means what other packages may import. Everything else is private, and the import-linter contracts in §2.4 enforce it.

| Package | Responsibility | Public interface (ports / entry points) | May import |
|---|---|---|---|
| `domain` | Domain primitives and their rules; the error taxonomy | `Amount`, `Commodity`, `Currency` (a refinement, §2.6), `AccountName` and `Tolerance` (brands/value types; their only constructors live in `ledger.grammar`, ADR-0024), `dates.civil_date(instant, tz=None)` ("today" is `civil_date(clock.now())`, in the zone the app runs in unless one is given; built S0092), `quantize_derived`, `PriceIndex`, `MetadataKey`, `DomainError` subclasses, `Result` unions | stdlib, `decimal`, `zoneinfo`, `dateutil` (nothing else) |
| `platform` | Ports, concurrency primitives, registries, observability, plans, error registry | Protocols: `Clock`, `Ids`, `Rng`, `FileSystem`, `Locks`, `Http`, `Imap`, `Llm`, `EnginePort`, `SecretResolver`; `Registry[T]`, `PlanStore`, `log_context`, `timed`, `ErrorCode` | `domain`, stdlib; `platform.adapters` alone may import portalocker, httpx, pydantic_ai, imaplib, ssl |
| `ledger` (engine) | Read and write the ledger set through Beancount; the write-safety contract | `overlay.load` (built S0049; its result carries the load's `Fingerprint`, S0051), `fingerprint.observe(ledger_set)`, `core.ledger_set.digest` (built S0051), `core.semantic_diff.parse` (the contract's step 1, parser only; S0116), `grammar.parse_account(text, roots)`, `grammar.account_parents` (S0243), `grammar.parse_currency`, `grammar.transaction_balance`, `grammar.balance_assertion` (the Beancount grammar and tolerance behind `beancount_port`, passing the domain vectors; INV-02; built S0049), `LoadPolicy`, `Edit`, `EditPlan`, `IntendedChange`, `contract.prepare(snapshot, produced, root, baseline, policy) -> Prepared \| Refused` and the `preview` op around it (`preview.run`, `preview.PRODUCERS`; S0116), `writer.durable_commit(fs, commit) -> Outcome` served by the `save` op (S0063), `ErrorKey`, `CanonicalEntryKey` | the engine's own packages and its environment; `beancount_port` alone imports `beancount` (§2.0) |
| `mirror` | Build and publish (in the engine), read the SQLite projection and run hardened user SQL (main sidecar) | engine: `build.build(loaded, path, today, stamp) -> Built | BuildFailed` (built S0050; the load's parse keys ride on `Loaded.keys` since S0234), `publish(gen)`; main: `Reader` (typed reads: `info()`, `ledger_errors(limit)`; built S0052; the list reads `list_accounts`, `list_transactions`, `posting_amounts` over `listing`'s SQL, S0231; a transaction told apart by the mirror's `transaction_ordinal`, S0234), `QueryRunner.run_user_sql(UserSql, params) -> QueryRows \| QueryRefused \| MirrorUnavailable` (built S0052), `ledger_version()` | main: `domain`, `platform`; stdlib `sqlite3` |
| `workspaces` | Workspace format, registry, open/switch, containers, legacy adoption | `access.WorkspaceAccess` (the open-workspace gate's answer for a key: `Open \| Unknown \| NotOpen`, no `NotReady` since S0205; built S0046; since S0179 answered by `open_workspace.OpenWorkspace` over the record `open_record`, with `NoRegistry` until BL-0337), `format.manifest.read_manifest` (built S0051), `format.assess_workspace`, `format.assess_portability`, `format.resolve_open_target`, `Registry`, `open_workspace(key) -> Opened \| NotOpened` (S0205: an open is `READY` or refused) (a switch when another workspace is open: assess, quiesce and close it, then open; ADR-0063), `WorkspaceContainer`, `UserContainer` | `domain`, `platform`, `ledger`, `mirror`; `format/` imports only `domain` + pydantic (extractable, ADR-0017) |
| `boot` | App-level assessment and lifecycle runs; migrations; content packs; demo | `assess_app(probe) -> AppPhase`, `LifecyclePlan`, `execute(plan, consent)`, `Migration` registry, `ContentPack` | kernel packages; `content` |
| `content` | Shipped read-only content and the demo/corpus generator | `packs.load(id, version)`, `demo.generate(anchor_date, size, fragments)` (built S0027: `Fragment`, `Size` demo/5k/54k, `default_fragments()`) | `domain`, `ledger.core` (printer-free text builders) |
| feature slices | One capability each (§2.2) | `<slice>.usecases` functions, `<slice>.operations` (its `OPERATIONS`, the declarations `app.main.REGISTRY` lists; S0228), `<slice>.registry` | kernel packages; other slices only through the declared edges (§2.4) |
| `ai` | One assistant over the capabilities | `chat_stream(ws, conversation, message)`, `confirm(plan_id, preview_hash)` (shared with the UI) | kernel; the operations registry (read-only declarations; shared-layer §2.3) |
| `ops` | The operations contract (S0228, S0230) | `Op`, `Caller`, `OpContext` (its `read()`: the call's one `PinnedRead`), `Registry`, `Dispatcher.call(name, ws, input, caller, *, request_id=None, encode=http_json) -> Answered`, `Page[T]` (`next_cursor`, `prev_cursor`), `encode_cursor`/`decode_cursor`, `propose`, `Proposal` (answered by `transactions.add` since S0236) | `workspaces`, `mirror`, `platform`, `domain`, pydantic; never fastapi |
| `api` | HTTP edge | `create_app(container_factory, routers=None, *, callers, ops) -> FastAPI` (the factory is asked once per request for the caller's `ApiContainer`; `routers` defaults to the product's; `ops` is the registry whose every operation gets its generated route, S0228), `export_openapi(ops) -> dict` (built S0046; served from `main` since S0048), `operations_catalogue(ops)` (`contracts/operations.json`, S0228; self-contained schemas since S0230) | everything above; it reads only the registry, never a slice; nothing imports `api` |
| `main` | Composition root | `build_user_container(args, folder, log, app_version) -> UserContainer` (built S0204; settings join with BL-0229); the CLI | everything |

**Ports and their adapters (EP-07).** Every outside effect goes through one of these. Tests inject fakes, and the Hypothesis write model (§8.2) injects a crashing file system.

| Port | Real adapter | Test adapter | Notes |
|---|---|---|---|
| `FileSystem` | `platform.adapters.fs` (read, `atomic_replace` = temp + fsync + `os.replace` + `fsync_dir`, stat, list, `newline=""`) | in-memory FS with crash injection at every call | Confined: takes `WorkspacePath` / `AppPath` only (§2.6) |
| `Locks` | portalocker 3.2.0 semantics (`flock` on POSIX; `msvcrt.locking` for exclusive locks on Windows), a one-shot non-blocking try of a legacy `.write.lock` before a Copy, never waited for; the app-instance lock (ADR-0062) | in-process fake with an interleaving scheduler | The primitive is pinned in ADR-0005. The legacy-lock try is the engine's adapter (`ledger_engine.fs.posix.PosixLegacyLocks`, as `DarwinLegacyLocks` and `LinuxLegacyLocks`, `flock` as portalocker 3.2.0 calls it on POSIX, tested against a portalocker 3.2.0 holder; S0063; portalocker a test-only dependency: ADR-0062's 2026-10-31 amendment), for Copy only since S0071 (ADR-0068 D4; BL-0026) |
| Ledger store | `ledger.overlay` + `ledger.writer` over `FileSystem`, in the engine | the same code over the fake FS | Not a separate port inside the engine: it *is* the kernel; its I/O goes through `FileSystem` |
| Engine `FileSystem` (writes) | `ledger_engine.fs.darwin` (S0060) and `ledger_engine.fs.linux` (S0125), sharing `ledger_engine.fs.posix`, selected only by `ledger_engine.fs.this_os.for_this_os` (S0113; other OSes: `UnsupportedPlatform`, an `OSError`, while the handshake and ping still work, and an op that needs the port is refused `engine.unsupported_platform`, BL-0261): a handle per directory, so the path check and the write use one descriptor; `F_FULLFSYNC`; `RENAME_SWAP` and `RENAME_EXCL`, each only where the volume's capabilities offer it, and a plain `renameat` only for the best-effort mode on a volume without the swap (ADR-0012 amendment of 2026-10-25, ADR-0013, ADR-0068 D2; S0065, S0071); `rmdir` (S0061); the legacy lock for Copy (`DarwinLegacyLocks`, ADR-0062, BL-0026); `sync_file`, `F_FULLFSYNC` on a read-only descriptor of a file the save replaces (S0061 round 4); on Linux `fsync`, `renameat2` with `RENAME_EXCHANGE` and `RENAME_NOREPLACE` on the file systems that make them one operation (by mount type), else the best-effort mode, and the folder identity with its birth time (BL-0262); `ledger_engine.fs.windows` (S0128, ADR-0069), every entry by its folder's handle (`NtCreateFile`, `NtSetInformationFile`), `FlushFileBuffers`, no swap (the best-effort mode on every volume), identity by the volume serial and the file ID, `LockFileEx` for the engine lock and the legacy lock, removals decided per entry on local NTFS (`Caps.delete_by_entry`: the `delete_child` of each entry's folder or the entry's own `DELETE`, level by level, `AccessCheck` for the entries the save makes; shares and other volumes the folder's own `delete_child`; S0151, ADR-0013 amendment of 2026-11-23), a folder the caller's own job made removed with its read-only attribute cleared first (`rmdir(name, made=True)`: OneDrive marks every folder made in it; only the undo and the create's cleanup pass it; S0152, ADR-0069 amendment of 2026-11-26); `this_os` selects it in the engine's pinned placeholder mode since S0150 (BL-0087; ADR-0070), refusing in any other mode (the engine lock excepted) | `engine/tests/fakes/memfs.py`: in-memory, a separate durable layer, crash, I/O-error and power-loss injection at every effect (§13's file-system assumptions) | `engine/tests/architecture/test_write_port.py`: the write path imports nothing that touches files |
| `EnginePort` (main sidecar) | `platform.adapters.engine_client.EngineClient` (spawn, handshake, our ends and the process group, bounded restarts; S0035, S0057; driven by the statechart `platform.engine_supervision`, S0040) | a fake `EnginePort` | The only way the main sidecar reaches the ledger engine (§2.0); results are tagged unions (EP-13) |
| Mirror | `mirror.publish` / `mirror.reader` over SQLite files in the cache dir | the same over a temp dir | Generation files behind a symlink (macOS, Linux) or the pointer file `current.txt` (Windows, S0130) |
| `Clock` | `zoneinfo`-aware system clock | `FrozenClock` | "today" derives from it: `domain.dates.civil_date(clock.now())` (INV-07). The frontend's: `src/platform/clock.ts` (`nowMs`, an instant for the bell's times and pruning, never a date; the one file its lint lets read the clock, IMP-0101), injected into the notices store |
| `Ids`, `Rng` | uuid7 (`uuid-utils`), `secrets` | seeded sequences | Every id in the core is injected (EP-10) |
| `Http` | httpx with timeouts, used by price sources | recorded-response replayer | Price sources build requests as data (EP-08) |
| `Imap` | imaplib with `ssl.create_default_context()` (M-4) | fake mailbox | — |
| `Llm` | Pydantic AI agents with per-server model profiles | OpenAI-compatible stub server (acceptance) and a FunctionModel (unit) | `ModelCaps` per model (L6-08, ADR-0034) |
| `SecretResolver` | per-workspace `secrets/<key>.env`; app `secrets/app.env` | dict | Rules see only their workspace's scope (ADR-0021) |
| Shell interface | backend side: CLI args (roots, port, shell token, `--app-root`, `--workspace`) and stdout handshake; frontend side: `ShellPort` (§5) | browser `ShellPort` | No other channel between shell and backend |

### 2.4 Dependency direction, enforced

import-linter (`backend/.importlinter`, T1) holds these contracts from the first commit, with no transitional exemptions (`PROCESS.md` (structural checks)):

1. **Layers (kernel):** `main` > `api` > `mcp` > (slices) > `ops` > `boot` > `workspaces` > `mirror` > `platform` > `domain` in the main sidecar (S0228, shared-layer §2.2: `ops` is the operations kernel; the slices are independent siblings; `api` and `mcp` read only the registry, a contract of its own, and no fastapi below `api`); `ledger` and the mirror's build half are in the engine (§2.0). `boot` may import `workspaces` (its lifecycle executor assesses and migrates workspaces, §2.3); `workspaces` never imports `boot` (S0006 settled the earlier "siblings" wording, which contradicted §2.3).
2. **Per-slice layers**, for every slice: `operations` > `usecases` > `core` (S0228: `operations.py` replaces the planned `http.py`), with `schemas` importable only by `operations` and `usecases`.
3. **Purity (forbidden):** no `*.core` module and no `domain` module may import `fastapi`, `pydantic`, `sqlite3`, `httpx`, `portalocker`, `os`, `pathlib`, `subprocess`, `socket`, `time`, `random`, `secrets`, `uuid`, `beancount` or `app.platform.adapters`. Pydantic stays at the edges (EP-06). In the engine, `ledger.core` may import `ledger_engine.ledger.beancount_port`'s pure parser facade only.
4. **Single Beancount gateway and the load rule** (stated once here; ADR-0043 and ADR-0010 point to it): full loads are invoked only from `ledger/overlay.py` (the `_parse_recursive` replica) the rebuild after a save (`ledger/rebuild.py`: Beancount's own loader without the pickle cache, BL-0118; ADR-0068 D1, S0070) and the create's load check (`ledger/create.py`, S0080), all inside engine jobs that run one at a time (ADR-0064). The port's load stages (`beancount_port.LOAD_STAGES`) are reachable only from the overlay, and the real loads (`beancount_port.REAL_LOADS`: `real_load`, over the loader's internal `_load` and `_parse_recursive`; it never decrypts a file, `EncryptedFileMet`) only from `ledger/rebuild.py` and `ledger/create.py`; every other function the port exports (`__all__`) is in `WRAPPERS` (parser-only calls and the semantic calls); other modules use only the names in `__all__` (Beancount's own names sit in the port under private aliases); and the port offers no `load_file` or `load_string`, whose pickle cache reads and writes beside the ledger (ADR-0040). Only `beancount_port` imports `beancount` (`scripts/check_engine_boundary.py`, S0035, with the main sidecar's ban and the rest of §2.0's boundary). The AST test of the call sites: `engine/tests/architecture/test_load_rule.py` (S0049, BL-0002); it resolves engine imports, so the port is followed through any module that holds it (the overlay's `port`, the `ledger` package).
5. **Slice independence:** slices do not import each other, except these declared edges, each with an ADR reference in the contract file:
   - `investments → importing.usecases` (the holdings reconciliation reuses the matcher and the report shape, ADR-0032);
   - `ai → <slice>.capabilities` (declarations only);
   - `recipes → budgets.core`, `recipes → investments.core` (measures of the `ledger` step);
   - `importing → accounts.usecases` (anchor-account resolution; the Profile).
6. **Nothing imports `api` or `main`.**
7. **`content` is pure** (S0027): no `app.platform`, kernel or edge package above it, and none of rule 3's I/O, clock or randomness modules. The demo generator writes ledger text only; its Beancount checks run in the oracle environment (ADR-0054).

A generated package diagram (from the contract file plus the actual import graph) goes to `design/generated/backend-packages.md` on every T1 run (EP-20).

### 2.5 Concurrency, memory and state (the explicit stateful parts)

The core is stateless. **These are all the stateful parts of the backend, and nothing else may hold state across requests** (EP-04, INV-10, INV-11). The globals-allowlist test (review:18 §2 inv. 2) reads this list from `platform/state_registry.py`, where each item declares its bound and its eviction. The cache registry test (`tests/architecture/test_caches.py`, INV-10, S0093) walks what the composition root keeps for the process's life at run time: anything in it that can change must sit inside a registered holder, every entry must be reached, and a bound or eviction that says "none" is refused; it also scans the engine's source for caches (memoizers, `global`, writes into module-level or class-level names, default arguments or their aliases), since an engine serves job after job, and the engine's no-resident-ledger test checks that the `Engine` object holds after its jobs what it held before. Long-lived parts that hold nothing are frozen dataclasses or have empty `__slots__` (`SidecarContainer`, `Wiring`, `FrozenClock`, `SystemClock`, `Uuid7Ids`, `NoWorkspaces`). INV-10 covers in-memory caches; the caches on disk have their own bounds (the mirror's keep set, ADR-0015; the log's `LogSettings`; the engine's bytecode, BL-0228). The inventory behind this list, with counts: the S0093 journal.

| State | Lives in | Bound | Notes |
|---|---|---|---|
| Engine job queue and scheduler | `UserContainer` (ADR-0064; ADR-0054 decision 4 as amended) | one engine process running one job at a time; at most `max_queued` jobs, configurable | a job the user waits for goes ahead of background work (the rebuild after a save, ADR-0068 D1; price saves); Cancel ends the job's engine; one load at a time bounds memory (`design/specs/engine-jobs.md`). Its decisions are built as a pure table (`app.platform.engine_jobs.queue`, S0053); the holder that runs it on one scheduler thread (`app.platform.engine_jobs.scheduler.EngineJobs`, S0058) is registered in `platform/state_registry.py` |
| Structured log (`EventLog`) | built by the composition root, one per launch, handed on as the `EventSink` (S0039) | one open file, no buffered lines; on disk `max_bytes × (backups + 1)` | kept until the process ends; registered in `platform/state_registry.py` |
| Engine client (`EngineClient`) | `UserContainer` (one engine serves the user container, ADR-0054) | one engine process with three pipe threads (S0042) and a reaper thread (S0057), the previous engine until its group is drained, one request in flight, the last 200 stderr lines, one bytecode fill at a time, one supervision state holding at most 3 stop times (S0040) | `close()` with the container: it signals the engine's group and waits for the drain of the engines that are ending and for its own `engine.closed` line, at most the display delay (S0057, S0076, S0078); registered in `platform/state_registry.py` (S0035) |
| Conversation store | `UserContainer`, keyed by (ws, thread) | TTL + LRU | ADR-0033 |
| `PlanStore` (previews and AI proposals) | `UserContainer`, keyed by ws | TTL + count + bytes (the newest plan always kept); each plan holds texts and hashes, never entries | §4.2, §4.5; a switch drops the closed workspace's plans (ADR-0063). Built in S0117: `app.platform.plans.PlanStore` with `PlanPolicy` (15 minutes, 4 plans by default; since S0120 128 MB over the held plans' texts, the oldest let go first, the newest kept even alone over it), held by the composition root's `Wiring` and registered in `platform/state_registry.py`; the switch's calls are BL-0154. Since S0238 the window's plans and the AI callers' have their own count and byte budget (4 plans and 128 MB; 4 plans and 64 MB), an apply claims its plan, and a taken plan's change id is remembered; this session's changes in flight are `app.workspaces.applies.ChangeMemory` (256 ended ones kept) |
| Open workspace (its registry key and a `switching` flag with the target) | `UserContainer` | one | ADR-0063; the gate behind `WORKSPACE_NOT_OPEN`; never a routing target (INV-28). Built in S0179: `app.workspaces.open_workspace.OpenWorkspace` over the table `app.workspaces.open_record` (the open or closing key and its mirror phase, or none open with this shut period's recover-all and the `switching` flag; the switch's target is held by the switch, BL-0154); registered in `platform/state_registry.py`. S0188: the switch's own holder `app.boot.switching.Switcher` (one switch at a time: its phase or how the latest ended, its recover-all ticket, one thread per switch), registered too |
| Workspace registry (`workspaces.json`) | `UserContainer` | one registry read from the file, at most `MAX_REGISTRY_BYTES` (1 MiB; a change that would exceed it is refused) | ADR-0017, ADR-0019; the gate resolves `{ws}` in it (INV-28). Built in S0182: `app.workspaces.registry.WorkspaceRegistry` over the pure format `app.workspaces.format.registry`, written by `app.platform.adapters.app_files`; a newer or damaged file refuses every change (INV-17) and stops the boot in the app's own phase (S0183); registered in `platform/state_registry.py` |
| The boot's state (`app.boot.sequence.Boot`, S0173) | `UserContainer` | one published state (`Recovering`, then one `Ended`) and one boot thread, which ends once the boot's recover-all has answered and the target is probed | replaced once at the boot's end; registered in `platform/state_registry.py` |
| "Copy to workspace…" item carried across a switch | `UserContainer` | at most one item (a dashboard, rule or theme file's text) | ADR-0063, ADR-0021 amendment; dropped when the user cancels or after the target adds it or declines |
| Recipe memo | `WorkspaceContainer` | configurable bytes, LRU | Keyed on `ledger_version` + transitive step-input hash (ADR-0029) |
| Categorizer model handle | `WorkspaceContainer`; persisted per `ledger_version` in the cache dir | 1 per ws | L4-13 |
| Import sessions (and Reconcile's, `reconcile-sessions/`) | disk, `local/<key>/import-sessions/`, read per call, never held (S0307, `app.platform.sessions`) | per caller and family, declared once in `app.platform.staged` (the window one import, an AI client four); never evicted, never deleted by age (A-import D9); the ending answers of the last 256 ended sessions of a family (`.ended/`, a few hundred bytes each) | ADR-0027; ends only at commit or discard |
| Session queues (`SessionQueues`) | `UserContainer` (its `WorkspaceSlot`, shared by every open; S0307 and its fix round 1, RT-2; `app.workspaces.queues`) | one entry per workspace and session or creation key with a call queued or running: the calls in flight | entry evicted when its last call ends; a queued call whose open ended is refused at its turn (JB-3) |
| Stage answer book (`StageAnswers`) | `UserContainer` (its `WorkspaceSlot`; S0307 fix round 1, F9; `app.workspaces.answers`) | at most 256 results of stages that keep no answers of their own (the trail's set-aside and review marks) | oldest first past the bound; a failed call leaves none; memory only (a repeat after a restart runs again) |
| Workspace containers | `UserContainer` (its `WorkspaceSlot`) | at most one open; a closed workspace's container is released at once, never kept for a quick return (ADR-0063, superseding review:23 §3.8) | a switch releases the current one before the target opens (ADR-0063). Built in S0204: `app.workspaces.containers.WorkspaceSlot`, a listener of the open-workspace record (built when it tells the open, before the gate serves; released when it tells the close; a second one raises); the `WorkspaceContainer` holds its key, its mirror folder and the floors, and nothing resident: each read pins and opens its own connection |
| Generation floors | `UserContainer` | one number per workspace key still registered (and the one being opened) | publish.md §3: the highest generation number published or served this session, sent with every open; survives a switch, so a workspace's `ledger_version` never goes back within a session. Built in S0204: `app.workspaces.containers.GenerationFloors` (the rebuild sends it with BL-0215) |

**App-level files** (`workspaces.json`, `settings.yaml`, `.app.json`) are written under one app-level lock with atomic replace (review:F B-2.18). Built for `workspaces.json` in S0182: the holder's lock around each read, change and replace, and `app_files.replace_app_file` (a new temporary made `O_EXCL | O_NOFOLLOW`, mode 0600, synced, renamed over the file, the folder synced; a crash leaves the old file or the new one). No cross-process lock: the instance lock already refuses a second process (ADR-0062). `settings.yaml` and `.app.json` share the writer when they arrive (M3). A second process on the same app root is refused at start: the process serving the API holds an app-instance lock for its life, and a second one exits with "Finzytrack is already running." (ADR-0062; built in S0176, §2.0 "The app-instance lock").

Execution rule: every `async def` handler only `await`s. Sync work runs on a worker thread via `anyio.to_thread.run_sync`; engine work goes through the engine job queue (ADR-0064). An AST test enforces it (review:L1 §1.5; built in S0103: `backend/tests/architecture/test_async_edge.py`, EP-25). The loop writes only log lines, accepted as small writes of the log (S0103 round 1 decision): the edge's line on an `INTERNAL` answer, and the library warnings `capture_process` routes into the same handler from the loop thread (uvicorn's "Invalid HTTP request received.", asyncio's own warnings). Each is a buffered append and a flush to the OS, never a sync; once per 10 MiB the handler rotates (renames and a new file) on the thread that writes the line. A local disk that stalls stalls that write.

### 2.6 Domain types (summary; the rules are EP-21 and EP-22)

| Concept | Python | TypeScript | Produced only by |
|---|---|---|---|
| Amount (number + commodity) | `@dataclass(frozen=True, slots=True) Amount(number: Decimal, commodity: Commodity)` | `{ number: Money; commodity: Commodity }` | `domain.parse_amount`, `beancount_port` conversion |
| Money number | `Decimal` (no float, INV-06) | `Money` (branded string over decimal.js, as today) | edge parsers and decoders |
| Commodity | `NewType("Commodity", str)` | branded `string` | Beancount currency grammar |
| Currency | `NewType("Currency", Commodity)`, a *role* | branded | **only** `profile.as_currency(c)` (ADR-0025: a role the Profile assigns, not a lexical class) |
| AccountName | `NewType("AccountName", str)` | branded `string` | `ledger.grammar.parse_account(text, profile)` (the Beancount grammar behind `beancount_port`, L3-04); `domain.AccountName` is a brand whose only constructor lives in `ledger`. `Tolerance` likewise (ADR-0024) |
| CivilDate | `datetime.date` (already distinct; no wrapper) | `Temporal.PlainDate` | `parse_date`, the clock |
| WorkspaceKey / LineageId | two `NewType`s over `str` (`LineageId`: canonical lower-case UUID text; built S0046 / S0051) | two brands | the registry (`workspaces.format.registry`: 16 lower-case hex digits, random, `app.workspaces.registry.new_workspace_key`; S0182) / the manifest (`workspaces.format.manifest.read_manifest`) (ADR-0017: confusing them is the costly mistake) |
| TransactionId | `NewType`: the legacy `id`/`transaction_id` meta, else `k:` + the entry's first `import-key` element, else the fallback content hash + ordinal (INV-21 data contract). Mutating requests pair it with an `entry_hash` (canonical whole-entry hash); write responses return an old→new id map (ADR-0026; not built: BL-0059) | brand | the mirror |
| CanonicalEntryKey, ErrorKey | `NewType`s over `str` | — | `ledger.core` (ADR-0008) |
| LedgerVersion | `@dataclass(frozen=True, order=True)` (generation, fingerprint hash) | brand + comparator | `mirror.ledger_version()` |
| PlanId, PreviewHash | `NewType`s | brands | `PlanStore` |
| WorkspacePath | frozen value: relative POSIX, normalized, non-escaping and nameable on every OS (no `\`, `:`, control character or `"*<>?|`, no component ending in a dot or space, no Windows device name such as `NUL` or `com1.txt`), validated on construction (`domain.paths`, S0051) | brand | `WorkspacePath.parse(text)` (lexical; a symlink out of the folder is the open's check) |
| AppPath | frozen value under one of the app roots | — | `main` (from the shell's args) |
| UntrustedText vs markup | `UntrustedText` wrapper (payees, narrations, metadata values, attachments, email bodies, model output) | the same brand; markup only as `SafeHtml` from `renderMarkdown()` | edge parsers; `SafeHtml` only from markdown-it + DOMPurify |
| User query text | `UserSql`, `UserBql` NewTypes; internal SQL is `LiteralString` | brands in the recipe and Analyze editors | the recipe validator / the Analyze endpoint |

---

## 3. Frontend — Vue 3 (ADR-0053)

**Framework: Vue 3 (ADR-0053).** The frontend is a Vue 3 + Vite single-page app (no Nuxt, no server rendering), in TypeScript with `<script setup>` single-file components. Spike S13 decided it on 2026-10-25 under ADR-0006's rule: in WebKit, timing was a tie and the Vue prototype's webview process used less memory (the other one used 22–64% more by RSS). The stack is the one ADR-0006 named for Vue and ADR-0053 adopted: vue-router, TanStack Vue Query / Table / Virtual, TanStack Form, shadcn-vue on Reka UI, `@lucide/vue`, `vue-sonner`, `xstate` on its own `createActor` (ADR-0053 amendment of 2026-12-08: `@xstate/vue` is not used; see the frontend rules below), `@ai-sdk/vue`, `eslint-plugin-vue` + `eslint-plugin-vuejs-accessibility`, and `vue-tsc` as the type gate. Logic sits in domain modules, composables (Vue's `use…` functions) and machines, never in components (INV-12). Everything below except these bindings is framework-neutral. Built today: the shell (`main.ts`, `App.vue`), the lint, type and test gates, the layer map, the generated API types and the acceptance harness (M0); the data layer of S0166: `api/client.ts`, `api/errors.ts`, `api/keys.ts` with the generated `keys.gen.ts` and `errors.gen.ts`, `app/errors/` and `app/queryClient.ts`, installed by `main.ts`; the UI foundations of S0169: the theme (`app/theme.css`, Tailwind v4 with shadcn-vue's token names, light on `:root` and dark on `.dark`) with the pre-paint script inline in `index.html`, and `components/ui/` with the vendored `button` and `input`; the visual language of S0170 (`specs/visual-language.md`): `app/theme.css` as the one source of the look (colour, type, density, radius and shadow tokens; the lint `ft/no-raw-colour` refuses raw colours elsewhere), the vendored `checkbox`, `components/app/DestructiveButton.vue`, and the dev-only design gallery `app/gallery/` (mounted by `main.ts` at `/dev/gallery` under the dev server only; a production build leaves it out); the shell of S0175: `app/install.ts` (every plugin in one place), `app/router.ts` (the pages and Settings as empty page templates, `app/pages/`; since S0220 each at `/w/<workspace key><v0.3 path>` (ADR-0018), a path without a workspace rehomed to the open one, another workspace's address answered by the workspace card `app/pages/WorkspaceCard.vue` (S0221; Open it, or go to the page in the open one), the rules pure in `app/routes.ts`; Query left in S0220), `app/shell/` (the sidebar, top bar, notice band, page search, `?` list, the theme toggle `shell/theme.ts`, the pure keymap `shell/keymap.ts` with its one window listener `useShortcuts`), `app/boot/` (`view.ts`: one `GET /api/boot` answer to what the shell shows; `useBoot.ts`: the query, polled while `RECOVERING`), `app/notices/` (the band's and the bell's typed store; sources BL-0331), `platform/storage.ts` and `platform/os.ts`, `components/app/IconButton.vue`, and the vendored `dialog`, `popover`, `tooltip` and `kbd`. The confirmation and dialog primitives of S0197 (ADR-0035, amendment of 2026-11-30): `components/app/useConfirm.ts` with one `ConfirmHost.vue` (mounted in the shell) over `ConfirmDialog.vue` (an alert dialog, focus on the safe button), and `DialogShell.vue` (asks before a close while `dirty`); the lint refuses the browser's own `confirm`, `alert` and `prompt` everywhere in `src`, and the dialog parts outside `components/ui` and `components/app`. The toasts of S0198 (ADR-0035, amendment of 2026-12-01): `components/app/useToasts.ts` (one store; `TOAST_DURATION_MS` is the one timed duration) with one `ToastHost.vue` (mounted in the shell, outside the main region and the dialogs) over the vendored shadcn-vue toaster (on vue-sonner), each toast drawn by `ToastCard.vue`; `components/app/modalPresence.ts` (ConfirmDialog and DialogShell report while open, and ignore a press on a toast); the error path shows its errors there (`app/errors/present.ts`, S0203). The loading, empty and error states and the error dialog of S0203 (ADR-0035, amendment of 2026-12-01): `components/app/useQueryState.ts` with `QueryState.vue`, `EmptyState.vue`, `ErrorState.vue` and `UpdatingNote.vue`; `ErrorDialog.vue` with one `ErrorHost.vue` (mounted in the shell) over `useErrorDialog.ts`; Copy diagnostics through `components/app/diagnostics.ts`'s port, built by `app/errors/diagnostics.ts` with `platform/clipboard.ts` and `platform/time.ts`. The page asks its own origin for `/api` (the sidecar serves the bundle, BL-0324; the acceptance harness sends the preview origin's `/api` to the run's sidecar). The other folders below arrive with the slices that need them.

### 3.1 Structure

```
frontend/src/
  main.ts, App.vue  entry: createApp, plugins, global error handlers (§6A.2), mount
  app/              shell: router (/w/:ws/... routes, vue-router), the Vue Query plugin (queryClient.ts),
                    app-level machines (boot, workspace switch, updater), error host (errors/: presentError's sink)
                    theme.css (the one source of the look, S0170), gallery/ (the dev-only design gallery);
                    as built: boot/ (S0175), switch/ and quit/ (S0195: each a pure view of its route's answer,
                    view.ts, and a composable over Vue Query, useSwitch / useQuit; the cards in the main region;
                    fencedRead.ts: a press's answer is never overwritten by a poll sent before it); shell/'s
                    switcher list (S0196: switcher.ts its pure view, useWorkspaces over GET /api/workspaces, read
                    each time it opens; WorkspaceMenu.vue anchored at the workspace, so a boot screen's "Open
                    another workspace" opens it too; a row's Enter is the switch's own press)
  api/              the only module that talks HTTP
    generated/      openapi-typescript output (types only; never hand-edited)
    client.ts       createApi over openapi-fetch: envelope unwrap, AppError, AbortSignal, the meta.workspace_id
                    check; readQuery (key and request from the same parameters); post (S0195: the app-scoped
                    POST routes, each answering its state; nothing retries a press); installApi / useApi
    errors.ts       AppError, the envelope decoder, the client codes and their messages
    keys.ts         query keys from the declared scope (['app', path, pathParams, query],
                    ['ws', ws, 'config'|'ledger', path, otherPathParams, query]): every path and query parameter sent is in the key (header and cookie parameters are not: no GET has one yet)
    generated/keys.gen.ts    each operation's x-ft-scope and x-ft-writes (gen-api-extras.mjs)
    generated/errors.gen.ts  each error code's class (gen-api-extras.mjs)
    decode.gen.ts   generated decoders: wire brands -> domain types (Money check, PlainDate, ...) (BL-0107; S0206)
    sse.ts          typed reader for the non-chat event streams
    chat.ts         AI SDK chat transport (@ai-sdk/vue; Vercel AI UI message stream, v7 protocol)
  domain/           pure kernel: money.ts, format.ts, dates.ts (Temporal), accounts.ts, commodities.ts,
                    metadata.ts, tolerance.ts, parse.ts, brands.ts, untrusted.ts (SafeHtml)
  platform/         clock.ts, ids.ts, storage.ts (scoped keys ft/v1/app|ws/...), logger.ts,
                    shell/ (ShellPort + tauri.ts + browser.ts)
  catalog/          shared catalog query composables: Ledger Profile, accounts catalog, commodities
                    (components/app may read these, ADR-0035)
  components/
    ui/             vendored shadcn-vue on Reka UI (the CLI's bytes, except the type-gate patches listed in
                    ui/PATCHES.md; ADR-0035 amendment of 2026-11-28); prettier, two style rules and the raw-colour rule are off here
    app/            domain primitives: AccountCombobox, CommodityCombobox, MoneyText/Cell/Input,
                    DateField/DateRangeField, ConfirmHost + useConfirm, DialogShell/SheetShell,
                    useUnsavedGuard, Field + useFieldErrors, QueryState/EmptyState/ErrorState,
                    PageHeader/PageTabs, IconButton, FileDropZone/ServerFilePicker, DataTable,
                    SafeMarkdown, useECharts (a thin own composable over echarts, ADR-0050 item 11);
                    built so far: ConfirmHost + useConfirm, DialogShell (S0197), ToastHost + useToasts
                    (S0198), IconButton, Field (file FormField.vue) + useFieldErrors, PageTabs and the
                    popup layer (PopupLayer + popupLayer.ts; S0175, S0200), useUnsavedGuard (S0202:
                    one registry; the router's page-change guard, ⌘R, the switcher list, PageTabs and
                    DialogShell ask "Discard unsaved changes?"; the lost-edits flag app/shell/unsavedFlag.ts)
  features/<name>/  workspaces, boot, accounts, transactions, importing, dashboards, investments,
                    assistant, settings:
    index.ts        the feature's public surface (routes + anything another feature may use)
    queries.ts      TanStack Vue Query composables over api/ (keys from keys.gen.ts)
    machines/       XState machines for this feature's workflows (*.machine.ts) + their model tests
    composables/    the feature's composables: headless logic (useEditBuffer, useImportSession,
                    useBudgetDrafts, ...); forms use TanStack Form
    views/          thin route views, *.vue (compose composables + components; no business rule, INV-12)
    components/     feature-specific components (*.vue)
  features/dashboards/viz/   the viz registry (the GUI-builder extension point; lint exemption, ADR-0035)
```

The rules come from ADR-0035, ADR-0036 (including the phone principle) and ADR-0037:
- **Server state lives in TanStack Vue Query only** (ADR-0037). Keys are workspace-scoped (ADR-0037) and generated (§4.1), and are never hand-built.
- **Client state** lives in side-effect-free module stores keyed by workspace (ADR-0037), read by components through composables. Module-level `ref`/`reactive` is allowed only in `catalog/` and the listed stores (EP-04). There is no Pinia, Redux or Zustand.
- **Workflows with real states** use XState machines (§7). A composable owns a machine instance and exposes a small interface. Views never send raw machine events they don't own. The rule (EP-17, ADR-0053 amendment of 2026-12-08, owner): the composable creates the actor with xstate's `createActor`, mirrors its snapshot into a `shallowRef`, and keeps it running past the screen while a write is in flight; `@xstate/vue` is not used, since its `useActorRef` stops the actor when the component unmounts, and a write in flight must still be told (first built in S0264). A machine module imports only `xstate` and types, and its effects are named actions the composable provides (INV-12).
- **Views are thin.** A business rule lives in `domain/`, a composable or a machine, never only in a template. This is the phone principle, and INV-12.
- **Lint and types are strict.** `frontend/eslint.config.js` runs typescript-eslint's strict type-checked rules and the recommended rules of `eslint-plugin-vue` and `eslint-plugin-vuejs-accessibility`, with `--max-warnings 0`; `vue-tsc --noEmit` is the type gate over `.ts` and `.vue` files, templates included (`strictTemplates`; `frontend/tsconfig.json`, pinned by `tests/unit/gates.test.ts`). On any component it accepts, beyond the declared props, only the names in `src/app/vendored-ui.d.ts`: the vendored copies' `data-*` names, every ARIA attribute and `id`, `type`, `disabled`, `placeholder` (ADR-0035 amendments; S0169, S0171).
- **eslint-plugin-boundaries** enforces the dependency direction: `app` → `features` → (`catalog`, `components/app`, `api`, `platform`) → `domain`. `components/ui` imports nothing app-specific. `components/app` may import `catalog` and `domain`. A feature imports another feature only through its `index.ts`, and only along edges listed in the ESLint config. `api/generated` is imported only by `api/`. Built: `frontend/eslint.boundaries.js` (INV-12, S0018).

### 3.2 TanStack Vue Query and the API binding

- **`ws` comes from the route** and flows into the query key and the request together. The generated client takes `ws` as an explicit path parameter (ADR-0018). No interceptor reads a global "current workspace".
- `staleTime: Infinity` for ledger-derived data. Invalidation is driven by domain events: the response `meta.ledger_version` (monotonic) or `meta.writes_ledger`, the focus-time version check (`GET /api/w/{ws}/ops/workspace.version`) and config writes. These rules come from ADR-0037.
- **Every `queryFn` consumes `signal`**, so a workspace switch aborts its queries. The server stops recipe runs between steps.
- Large results skip structural sharing (`structuralSharing: false`), are held in `shallowRef` (no deep reactivity over 54k rows, ADR-0053) and are shaped with `select`. Recipe widgets are one query per widget (`['ws', ws, 'ledger', 'recipe-run', widgetHash, params]`), with a run token (I7).
- The transaction grid is TanStack Vue Table + TanStack Vue Virtual (54k rows), the shape S13 measured.
- **Built (S0166).** `app/queryClient.ts` makes the one `QueryClient` with its bound (INV-10): `gcTime` and a cap on cached queries (`CacheBounds`, desktop defaults `DESKTOP_CACHE_BOUNDS` injected by `main.ts`; the oldest unobserved query goes first, an observed one never; since S0226 also `maxListPages`, the pages one paged list holds, 10 on the desktop, which `api/pages.ts` takes as its infinite query's `maxPages`), `staleTime: Infinity`, no automatic retry, and no read or write paused for the OS's network state (`networkMode: 'always'`, S0204, BL-0364: the sidecar is on localhost); a bound that is not finite is refused, and the lint refuses a `QueryClient` made elsewhere and `gcTime: Infinity` anywhere in `src/`. Stated limit: the eviction can remove an unobserved query that `fetchQuery`/`ensureQueryData` is still fetching, which cancels that fetch (a screen reads through `useQuery`, whose query is observed). Keys come from `api/keys.ts` over the generated scope table; `api/client.ts`'s `readQuery(api, path, params)` gives a query its key and request from the same parameters and passes the signal. **The event invalidation (S0206, BL-0323):** the API layer feeds every `ledger`-scoped answer's `meta.ledger_version` to one version tracker per app (`api/versions.ts`, wired to the `QueryClient` by `app/ledgerVersions.ts`), which keeps the highest generation number seen in the open workspace: a higher number invalidates that workspace's `['ws', ws, 'ledger']` queries once (`cancelRefetch: false`, the answering query left out); an equal one does nothing; a lower one is a late answer (it never moves the version back) and its read is asked once more, the server's floor making the second answer at least as new; every open starts afresh (the shell says which workspace is open: the workspace's ledger queries cached from an earlier open are invalidated then), and an answer to a request of an earlier open is ignored, which covers ADR-0015's one exception (numbers starting lower after a purge between sessions). The focus check's client (`app/focusCheck.ts`): on the window's focus and visibility and before ⌘R's and Refresh's re-read, `GET /api/w/{ws}/ops/workspace.version`, one per open at a time (a second trigger joins it, nothing aborts it, a switch drops it); while it waits the pages show E3's "Updating…" (`components/app/ledgerChecking.ts`); a failed check (S0207, the owner's pick P5a) keeps the screens' data and, when it is not retryable, shows a band notice in the server's words (the message, then the next step) on focus and on ⌘R, never the error dialog, until a check succeeds or the user dismisses it (⌘R shows a dismissed one again); a retryable one shows nothing on focus and a toast on ⌘R. **Built (S0207):** the load-errors notice (`app/notices/ledgerErrors.ts`, `GET /api/w/{ws}/ops/ledger.errors?limit=100`, one ledger query per open, so the tracker reads it again), its Show details dialog, and the bell's entries (every toast through the toasts' recorder, every error the dialog shows, pruned after an hour by the frontend's one clock, `platform/clock.ts`, IMP-0101). The per-write invalidation (`x-ft-writes`) is BL-0366, with the first screen that writes.

---

## 4. API shape

### 4.1 Contract and generation (schemas as the single source, EP-16)

**One contract file, generated offline.** `backend/scripts/export_openapi.py` imports `app.api.create_app` with a no-I/O container factory and writes `app.openapi()` to `contracts/openapi.json` (sorted keys, stable output). No server is started. **Built (S0046):** the export refuses a contract that breaks `app.api.contract.contract_problems` (every operation declares `x-ft-scope` and `x-ft-writes`, answers errors with the error envelope as `default` and as every other non-2xx answer it declares, and success inside `{data, meta}`; every field of a response schema is required; no FastAPI default error schema, no separate input/output schemas); `frontend/scripts/gen-api-types.mjs` generates `frontend/src/api/generated/openapi.ts` from it with openapi-typescript; both files are registered in `scripts/check_generated.py` (the contract's source is the whole `backend/src/app/` folder), so T0 refuses a commit that changes the backend without both, and T0 pre-push and T1 refuse drift. FastAPI's own `/openapi.json` route and documentation pages are off, as are its trailing-slash redirects (an address with a trailing slash is `ROUTE_NOT_FOUND`), and so is its built-in OpenTelemetry (it would record request bodies and stack traces; S0046). `openapi-fetch`, `client.ts`, `keys.gen.ts` and `errors.gen.ts` are built (S0166; `frontend/scripts/gen-api-extras.mjs`, both registered in `check_generated.py`); the `x-ft-type` brands and `decode.gen.ts` are BL-0107; the breaking-change check is BL-0108. This replaces today's "restart the backend, then `npm run generate-api`" step: **the root `CLAUDE.md` backend-then-frontend rule is retired on `next`.** A schema change and its client regeneration land in the same commit.
- **Pre-commit (T0):** if anything under `backend/src/app/` (or the export script, `backend/pyproject.toml`, `backend/uv.lock`) is staged, the hook re-exports the spec, and if the spec is staged it regenerates `frontend/src/api/generated/openapi.ts` and `keys.gen.ts` / `errors.gen.ts` (`node frontend/scripts/gen-api-extras.mjs`). It blocks the commit if either differs from the staged copies (`check_generated.py --staged`); it does not write them: run `backend/.venv/bin/python -I backend/scripts/export_openapi.py`, then `node frontend/scripts/gen-api-types.mjs`.
- **CI (T1):** the same regeneration from a clean checkout, then `git diff --exit-code`. A second job compares `contracts/openapi.json` with the previous release's spec through a breaking-change check (`oasdiff`, pinned binary) and fails on an unlabelled break (EP-14).
- Testing against a *running* backend is still required for acceptance flows. Agents start their own isolated backend on its own port and data dir (INV-24). They never restart the owner's backend. The acceptance harness does this per Playwright worker (S0030): `scripts/acceptance/launcher.py` makes a fresh `mkdtemp` root, generates the demo into it, starts the sidecar with `--port 0`, folders it made itself, `--frozen-clock` and a fresh shell token in its environment (S0194), starts the LLM stub, and announces the run (the token included); `frontend/e2e/harness/fixtures.ts` arms the test's browser context and every context the test opens (all their pages and popups): it freezes the clock, sets the run's token as the shell's window does (`window.__FT_SHELL__`), aborts any request to an origin that is not the preview server or the run's sidecar, refuses WebSockets, and fails a test on console errors, page errors, failed or HTTP-error requests (except a GET `/api/` read the browser cancelled after the page's URL changed: the app ends a left page's reads, S0279), axe violations on the pages left open and unscripted LLM calls. Requests test code sends itself (`page.request`, `context.request`, `fetch`) are not checked yet (BL-0071).

**Codegen choice: `openapi-typescript` 7.13.0 + `openapi-fetch` 0.17.0** (types only, with a small runtime that has native `AbortSignal` and middleware). It replaces `openapi-typescript-codegen`, whose README states that the project is unmaintained and directs users to `@hey-api/openapi-ts` (checked on npm, 2026-10-24). `@hey-api/openapi-ts` 0.99.0 was evaluated and **not chosen**:
- Its generated TanStack Query helpers build their own query keys (operation id + parameters). Our invalidation model needs keys grouped by *scope class* (`['ws', ws, 'ledger', …]` vs `['ws', ws, 'config', …]`, ADR-0037). With generated helpers we would either lose prefix invalidation or patch generated code, and generated code is never hand-edited (INV-19).
- It is still at 0.x with frequent breaking minor releases (0.97 → 0.99 between May and June 2026), and its runtime client is a larger dependency than openapi-fetch.
- openapi-typescript's `transform` hook covers the one thing we need from codegen: mapping our schema annotations to branded TS types.

Hand-written TanStack Vue Query composables live in `features/*/queries.ts`. They are thin (one `useQuery` per operation), and their keys come from **`keys.gen.ts`**, which a small generator (`frontend/scripts/gen-api-extras.mjs`) emits from the vendor extensions in the spec:
- `x-ft-scope: app | config | ledger` on every operation, so the route-scope test (INV-28) and the key factory read the same declaration; the generator refuses a `config`/`ledger` operation outside `/api/w/{ws}/` and an `app` one inside it (S0166), since its key would escape the workspace's prefix;
- `x-ft-writes: ledger | config | none` on mutations, which drives invalidation.

**Domain types survive codegen (EP-21).** Pydantic edge types carry JSON-Schema annotations, for example `Annotated[Decimal, PlainSerializer(str), WithJsonSchema({"type": "string", "format": "decimal", "x-ft-type": "Money"})]`. The same applies to `AccountName`, `Commodity`, `CivilDate` (`format: date`), `WorkspaceKey`, `TransactionId`, `LedgerVersion`, `PlanId`, `UntrustedText` and `UserSql`.
- `openapi-typescript`'s `transform` maps each `x-ft-type` to its brand from `domain/brands.ts`.
- `decode.gen.ts` (same generator) walks each response schema and lifts wire values to domain values at the edge: it checks the `Money` string grammar, converts `CivilDate` strings to `Temporal.PlainDate`, and leaves `UntrustedText` branded so it can never reach raw HTML (only `SafeMarkdown` renders markup).
- The `api/client.ts` middleware applies the decoder of the operation it called. Feature code never sees a wire type.
- **Built (S0206, BL-0107)** for the three annotated fields (`LedgerVersion` and `WorkspaceKey` on `meta`, `UntrustedText` on the load errors' text): `gen-api-types.mjs`'s `transform` types each as the structural brand `string & { readonly __ftBrand: '<name>' }` that `domain/brands.ts` names the same way (so `api/generated` imports nothing of ours); `gen-api-extras.mjs` writes `decode.gen.ts`, the branded fields of `meta` and of each operation's 2xx `data` as paths, and stops on an unknown brand, a brand on a non-string, a brand inside a union of object shapes or under `additionalProperties`, and an unresolved reference; `api/decode.ts` checks each on every answer with its brand's one check (`parseLedgerVersion`: `<N>/sha256:<64 hex>`, N 1 to 12 digits with no leading zero; `parseWorkspaceKey`: 16 lower-case hex digits), and `api/client.ts` answers `CLIENT_DECODE` when one fails. The values stay strings. `Money` (`domain/money.ts`: `-?digits[.digits]`, no exponent, no grouping, no `+`) and `CivilDate` (a real calendar date `YYYY-MM-DD`) are in `BRANDS` and both generators since S0222; the contract names `CivilDate` on S0231's answers and `Money` on their amounts (S0222, BL-0391). Not built: ADR-0038's unknown-key check of closed objects (BL-0367).

**One envelope for every endpoint** (ADR-0037, ADR-0018). This removes today's recipe exception (`frontend/CLAUDE.md`: raw JSON for `/api/recipes/...`). That exception existed because AI tools read recipes through the HTTP layer; in the new design AI capabilities call use cases directly (ADR-0033), so it has no reason left.
- Recipe documents travel as `data: RecipeDocument`. Its schema is generated from `contracts/recipe.schema.json` with `additionalProperties` preserved, which keeps the lossless round-trip the GUI builder needs (ADR-0029).

```jsonc
// success
{ "data": <T>, "meta": { "request_id": "…", "workspace_id": "…", "ledger_version": "…", "config_version": "…" } }
// error (HTTP status from the error class, §6)
{ "error": { "code": "LEDGER_EXTERNALLY_CHANGED", "class": "conflict", "message": "…", "data_safe": true,
             "next_step": "…", "issues": [ { "path": "/postings/1/amount", "message": "…" } ],
             "retryable": true, "retry_after_ms": null, "details": { /* typed per code */ },
             "correlation_id": "…" },
  "meta": { "request_id": "…", "workspace_id": "…" } }
```

### 4.2 Routes

| Prefix | Scope | Examples |
|---|---|---|
| `/health` | app | `GET` → `{status: "ok", version, engine: {state, stop, exit_code, signal}}` in the envelope; no ledger work and no engine start, so it answers during a 54k load (failure-modes M2, M3; built S0046). **The engine's live status (S0177, BL-0094):** `state` is `idle \| starting \| ready \| working \| stopped \| unavailable \| incompatible \| closed`, from `EngineClient.fresh_state()` on a worker thread (a dead idle engine is a stop, a passed window is no longer unavailable; a call in flight is never waited for); for `stopped` and `unavailable`, `stop` (`crashed \| killed_by_system \| protocol_violation \| start_failed`) and the exit code or signal when read (`app.api.health`) |
| `/api/boot` | app | `GET` → `{app: {phase, version, plan?}, last_workspace?: {...}}` (ADR-0019); answers before ready. **Built (S0173):** `{app: {phase: RECOVERING \| NO_WORKSPACE \| APP_READY, version}, workspace: {name, path, phase: READY \| LEDGER_UNAVAILABLE \| WS_CONFIG_INVALID \| NEWER_WORKSPACE \| RECOVERY_BLOCKED, problem} \| null, engine: problem \| null}`; a problem is a registry code with its message, data-safety statement, next step, `retryable`, a cause sentence and typed details (`app.api.boot`); `engine` is the boot's own fact (what its recover-all met), kept until the boot runs again, never the live status, which is `/health`'s (S0177); `plan` arrives with app migrations (M3). **S0183:** `app` also carries `problem` (null, or the app's own problem) and its phase may be `APP_CONFIG_INVALID`, `NEWER_APP_STATE` or `APP_CONFIG_UNREADABLE`: the workspace registry is one this app may not write (`app.boot.core.assess_app`), so no workspace is assessed (`workspace` null). **S0184:** the workspace's phase may also be `OPENING` (the boot's open runs) or `NOT_OPENED` (S0205: there is no `WARMING`; an open whose mirror could not be published is `NOT_OPENED` with `WORKSPACE_NOT_OPENED {not_prepared}`, ADR-0015 amendment of 2026-12-01) (the open's own code, or `WORKSPACE_NOT_OPENED {reason, path, line, errno}`); `notices: [{key: "recovery.undone", text}]` names each workspace whose interrupted save the boot's recover-all undid. **S0212:** the workspace carries `drive_notices: [{key, text}]`, when `READY` the best-effort notices of engine-jobs §11 for the drives of its ledger's folders (also on `/api/switch`'s opened end) |
| `/api/app/…` | app | settings, AI provider, update channel, `quiesce` (before a quit and an update), `client-log` (§6A.2), `report:preview` / `report:save` (§6A.4), `diagnostics` (§6.6), packs. **Built (S0189, `app.api.quit`):** `POST /api/app/quiesce` begins the quit (engine-jobs §9.3 step 2), `GET /api/app/quiesce` reports it, `POST /api/app/quiesce/anyway` is Quit anyway, whose JSON body is the confirmed facts `{saving, waiting, recovering, making}` (it acts only if they still hold, else answers the state of now; S0189 round 1); each answers `{phase: IDLE \| FINISHING \| DONE, text, confirm, quit_anyway, saving, waiting, recovering, making}`; a step that did not run answers `INTERNAL`. **Built (S0248, `app.api.agents`):** `GET /api/app/agents` answers `{allowed, desktop_config}`; `POST /api/app/agents` with `{"allowed": <boolean>}` turns "Allow AI agents" on or off (`agents.json`; a failed write is `AGENT_SWITCH_NOT_SAVED` and agents are off; shared-layer §4.2) |
| `/api/workspaces/…` | app (registry) | list, `{key}/open` (the switch, ADR-0063), `create:plan` / `create:apply`, `adopt:plan`, `import:plan`, forget, `legacy/probe`. **Built (S0188):** `POST /api/workspaces/{key}/open {retry?}` starts a switch to a registered key (Retry, Back and Reopen are this route with the target's, the previous workspace's or the open workspace's key), refused `WORKSPACE_UNKNOWN`, `OPEN_UNDER_WAY` (the boot or a switch runs), `SWITCH_BROKEN` (the switch met an unexpected exception: fail-stop until a restart, S0188 round 2) or with the app's own problem; `GET /api/switch` reports it, `POST /api/switch/stay` and `POST /api/switch/cancel` (`app.api.switch`): `{phase: IDLE \| ASSESSING \| CLOSING \| RECOVERING \| OPENING \| BROKEN, target, previous, text, job: {text, cancel}, stay, end: {outcome: OPENED \| STAYED \| NEEDS_USER \| CANCELLED \| NOT_OPENED \| BROKEN, message, workspace (the boot's phase and problem words), actions, acted}, notices}`. **Built (S0191):** `{confirm}` (the id of a `RECOVERY_BLOCKED` answer's offer) is Retry with that blocked screen's action first, built from the latest recover-all the record holds, refused `CONFIRMATION_CHANGED` when no offer of a journal blocking that key's workspace, shown on its screen, has that id (the id binds the key, S0191 round 1); `acted: {kind, outcome: DONE \| REFUSED \| NOT_DONE \| UNKNOWN, text, cause, removes}` says what it did. The `RECOVERY_BLOCKED` problem carries `actions`, `offers: [{kind, text, removes, confirm}]` and `files` (engine-jobs §8.1). **Built (S0196, `app.api.workspaces`):** `GET /api/workspaces` (the switcher's list; no parameter, writes nothing) → `{workspaces: [{key, name, path, pinned, status: OPEN_NOW \| AVAILABLE \| UNAVAILABLE \| BLOCKED, status_text}], problem}`, the last opened first; the status is judged by `app.workspaces.listing.status_of` (Open now: the open-workspace record serves the key; Unavailable: one `stat` and one `access` of the folder, and of the external ledger's root file, say it cannot be looked at; Blocked: the latest recover-all the record holds blocks its open, by key and lineage; Available otherwise), its words from `app.workspaces.text`; a refused registry (S0183) lists nothing and `problem` is the app's problem in the boot's words |
| `/api/ops/<name>`, `/api/w/{ws}/ops/<name>` | app, workspace | **Every operation (S0228; ADR-0073; `design/specs/shared-layer.md` §2.3):** one generated route per registered operation (`app.api.ops_routes` from `app.main.REGISTRY`): a `query` is `GET` with its flat input in the query string, a query declared `transport="post"` (`query.sql`) and every `propose` and `stage` are `POST` with `x-ft-writes: none`. Built: `workspaces.current`, `query.schema` (app); `ledger.errors`, `workspace.version`, `query.sql` (workspace); `accounts.list`, `transactions.list`, `transactions.totals` (workspace, S0231; shared-layer §5). The catalogue is `contracts/operations.json` |
| `/api/w/{ws}/…` | workspace | `profile`, `accounts`, `accounts/balances?from&to`, `transactions?…&cursor`, `transactions/{id}:preview`, `import/sessions/{id}/…`, `recipes:run`, `dashboards/…`, `rules/…`, `prices/…`, `investments/holdings?as_of`, `documents/…`, `plans/{id}:confirm`, `chat` (SSE) |

- **The caller gate (S0194, BL-0115; ADR-0040 amendment of 2026-11-30).** Before anything else, for every request and every path (`app.api.callers.CallerGate`, the outermost middleware, outside the edge): exactly one `Host` header that is `127.0.0.1:<port>` or `localhost:<port>` for the bound port, and exactly one `X-FT-Token` header equal to the launch's shell token (constant-time compare); else `403 CALLER_NOT_ALLOWED` (no details, request id `unassigned`, not logged), and neither the container nor the body is touched. Then the body is read up to 1 MiB (a declared `Content-Length` over it is refused without reading, a longer stream when it passes it: `422 REQUEST_TOO_LARGE`) and handed on. Every refusal carries `connection: close`, so the server reads no more of a refused body (S0194 round 1, SEC-F1). **Nothing a stranger sends is logged around the gate either** (S0308, BL-0514): uvicorn's h11 protocol writes its warnings about a peer's bytes (a head that is not HTTP, a head asking for an upgrade) at debug, below what the structured log admits (`app.platform.observability.PeerLog`; its errors are unchanged), and a request whose body uvicorn answers with its own 400 counts as disconnected from that moment (`app.main.CappedH11.send_400_response`), so the gate's refusal is dropped instead of raising in the app, which uvicorn logged as an error with its exception. Today no route is exempt, `/health` included; a websocket is closed; no CORS. The one planned exception (ADR-0040 amendment, the owner's second answer of 2026-11-30): `GET`/`HEAD` of the app bundle's own files, by an explicit allowlist from the build output (never a path prefix or pattern that could reach `/api`, `/health` or a data file), once the sidecar serves them (BL-0095 / BL-0324); the `Host` check stays on them, and the token is never written into a served file (the window gets it only from its initialization script). A route that takes a file (M5's import) raises the limit for its own path. `tests/api/test_callers.py` sends every route of the product's route table, with every method it serves, as every kind of foreign caller. **The agent token** (S0232; shared-layer §4.2, T6): a second token, made fresh by the sidecar at each start (32 random bytes, base64url) and handed to the MCP bridge only in the run file `mcp.json` in the app folder (`{format, port, token, pid, started_at}`, mode 0600, written before the handshake, removed at the stop; never logged, never in argv); the gate admits it **only on `POST /mcp`** and admits only it there (the shell token on `/mcp`, or the agent token anywhere else, is `CALLER_NOT_ALLOWED`), and leaves the admitted caller (`window` or `agent`) in the request's scope for the route to check again. A `POST /mcp` that carries an `Origin` header, whatever its value, is refused the same way (S0232 round 1: MCP's HTTP transport asks a server to check `Origin`; the bridge sends none, a browser always does). Whether agents are allowed is the dispatcher's caller policy (`AGENT_ACCESS_OFF`), not the gate's. **Since S0248 round 1 the agent token is never sent** (owner, 2026-12-06: "Signed exchange now (Recommended)"; `app.mcp.signing`, shared-layer §4.2): on `POST /mcp` the gate answers a signed hello itself with a single-use challenge and its proof, and admits a call only when its challenge is unused, checked and used up from its headers before any byte of its body is read (S0260, BL-0425: a caller without the token never makes the app hold a body), and its HMAC over both nonces and the body holds; a token header there is refused (no raw-token fallback); the route streams the answer (a space every 5 s while it works) and signs it.
- **The first workspace read (S0204, BL-0126; the operation `ledger.errors` since S0228).** `GET /api/w/{ws}/ops/ledger.errors?limit=` (`app.status.operations`; `ledger`, writes `none`): the open workspace's load errors, `{total, errors[{id, source_file, line_number, message, error_type}]}` (no `entry_json`; `limit` 1 to 1000, default 100), from the one generation it pins, with that generation's `meta.ledger_version`. The read and the answer's JSON run on one worker thread (the handler returns the encoded bytes, so FastAPI never encodes a model on the loop). After the read the gate is asked again: a workspace no longer served gets the gate's refusal, an earlier open of the same workspace (A→B→A, a new `WorkspaceContainer`) `MIRROR_UNAVAILABLE {busy}`; a read that got nothing is `503 MIRROR_UNAVAILABLE {busy | gone}` ("try again"; nothing is rebuilt for it). `message` and `source_file` carry `x-ft-type: UntrustedText`, `meta.ledger_version` `LedgerVersion` and `meta.workspace_id` `WorkspaceKey` (BL-0107's backend half).
- **The focus check (S0205, BL-0215; ADR-0037; the owner's "F2: on focus and ⌘R (Recommended)", 2026-12-01).** `GET /api/w/{ws}/ops/workspace.version` (the operation `workspace.version` since S0228, `app.status.operations`; `ledger`, writes `none`) → `{ledger_version}` with the same `meta.ledger_version`: the open workspace's container (`WorkspaceContainer.check_version`) pins the published generation and queues a waited-for `rebuild` from its stamp with the session's floor (a stamp whose root is spelled otherwise than the open's is compared by the engine's identity, so a case-only rename is the same ledger; verifier Q1); requests are joined (`CheckJoin`: one asked for before the job started shares its answer and holds no worker thread, so a burst never takes the pool the routes share; verifier V1); the engine answers `fresh` (nothing changed, nothing loaded, its engine kept) or loads and publishes a newer generation. The version answered is the engine's, never the pin's. Errors carry no version: `LEDGER_CHANGING`, `WRITES_PAUSED {unfinished_save}`, `409 MIRROR_NOT_UPDATED {reason, path, line}` (the ledger changed and the app's copy could not follow; its cause by reason), `MIRROR_UNAVAILABLE {gone}` when no generation is published or its stamp names no root (nothing queued), or when the check's job finds the stamp's root another file than the open's by the engine's identity (nothing rebuilt), the queue's own codes; after the job the gate is asked again, as the read route does. The workspace stays served throughout: reads go on from the generation they pin (ADR-0015). The client side (on focus, ⌘R and Refresh) is built (S0206, BL-0323; §3.2's event invalidation).
- **The operations dispatcher (S0228; shared-layer §2.3).** Every operation's route hands the call to `app.ops.dispatcher.Dispatcher`, which the MCP server (`app.mcp`, S0232) and the operations' tests call in process too: first the caller's policy (an outside agent while "Allow AI agents" is off is `AGENT_ACCESS_OFF`, before the operation is even looked up, S0232), then the operation by name (`OPERATION_UNKNOWN`, S0230), an operation declared `agents=False` unknown to every caller but the window (S0230), and an `apply` refused to every caller but the window (`AGENT_APPLY_NOT_YET`, S0232: until S-W2 and S-U2); the address (a workspace for an app operation, or none for a workspace operation, is `VALIDATION_FAILED` at `/workspace`, S0230) and the input validated against the operation's model (`VALIDATION_FAILED`); for a workspace operation the gate (`app.ops.gate.served`) and the open workspace's container (none: the gate asked again, then `INTERNAL`); the run on a worker thread (a joined operation's concurrent calls share one run until it starts, `CheckJoin`); on a worker thread again, for a `query` or `propose` only (a `stage` or `apply` outcome stands, S0228 T1), the gate asked again (its refusal wins) and the same open (`same_open`; else `MIRROR_UNAVAILABLE {busy}`; so is an operation's `WORKSPACE_NOT_OPEN` while the gate serves this very open again, S0205 V4); a read that got nothing logged by reason and answered `MIRROR_UNAVAILABLE {busy \| gone}`; a code the operation does not declare answered `INTERNAL` and logged `op.undeclared_error` (tests run a strict dispatcher that raises); a `ledger` operation that names no `ledger_version` answered `INTERNAL` and logged `op.no_ledger_version` (strict: raises; S0230); then the envelope with the run's `ledger_version`, encoded to bytes on that thread by the caller's encoder (the HTTP edge's `http_json`; S-M passes its own). An operation reads the mirror through `OpContext.read()` (`WorkspaceContainer.pinned()`: one pin, one `meta` read, one floor raise per call; S0230). The registry (`app.ops.registry.Registry`, one explicit tuple in `app.main`) refuses a name outside `area.verb[_object]`, over 64 characters or whose MCP form collides, a kind other than `query` until S-W1 (BL-0013), a GET input that is not flat, an input field named `workspace` (S0230), and more than one joined operation.
- **The workspace gate (S0046).** Every `/api/w/{ws}/…` route is a `GatedRoute`, made by `app.api.workspace.workspace_router()`: as soon as the route matched, the gate asks the caller's container about the key in the path, and nothing else, before the body is parsed (the caller gate has read it, S0194) and before any dependency runs (the dependency `open_workspace` only hands the admitted key to the handler). **Precedence:** an unknown route is `ROUTE_NOT_FOUND`; then the gate's answer; only an admitted request has its body and parameters validated (`VALIDATION_FAILED`). So a malformed body sent to a workspace that is not open gets `WORKSPACE_NOT_OPEN`. The answers: open → served, with `meta.workspace_id` set; unknown → `404 WORKSPACE_UNKNOWN`; registered but not open, or a switch is closing it → `409 WORKSPACE_NOT_OPEN {open_workspace, switching}` (`open_workspace`: the workspace a request may name now, or the switch's target while it runs; null when none is open); there is no "not ready" answer since S0205 (an open whose mirror could not be published is refused, ADR-0015 amendment of 2026-12-01; the open workspace is never `RECOVERING` either, since every unfinished save is recovered before any workspace opens, ADR-0063 decision 2; S0047). `WORKSPACE_NOT_READY {WARMING}` is the save's and the preview's own answer while the published generation is stale. A refusal happens before any handler runs; a gate answering "open" for another key fails closed as `INTERNAL`. `app.api.routes.route_scope_problems` runs when the app is built and refuses a route whose declaration does not match its path and gate, including a workspace path that is not a `GatedRoute` (INV-28's route-scope test).
- **Writes follow plans as data (EP-08).** A mutating capability exposes `…:preview`, which returns a `WritePlan {plan_id, preview_hash, diff, new_error_keys, warnings}` (INV-16), and the shared `POST /api/w/{ws}/plans/{plan_id}:confirm {preview_hash, acknowledged_error_keys}`. `acknowledged_error_keys` is the user's Save anyway on the errors the preview listed (ADR-0067: no error class is refused). A non-destructive insert may combine the two in one call when the preview lists no new error. **AI proposals are plans of the same type in the same `PlanStore`**, confirmed through the same endpoint (ADR-0033: the approval names a server-side id plus a preview hash), so the UI and the AI share one write model.
- Lists are cursor-paginated and filterable (the phone principle: "capabilities, not screens").
- Every endpoint requires the shell token and our `Host` (the caller gate above; ADR-0040 amendment of 2026-11-30); path-taking endpoints (open by path, Locate, the server file picker) are also disabled when the backend is bound beyond loopback (ADR-0040).

### 4.3 Streams

- **Chat** (`POST /api/w/{ws}/chat`) speaks the **Vercel AI UI message stream protocol, v7**, produced by Pydantic AI's `VercelAIAdapter(sdk_version=7)`. The installed `pydantic-ai-slim` 2.55.0 source supports `Literal[5, 6, 7]`; checked 2026-10-24. Keeping the types in sync works in three parts:
  1. The protocol types are the `ai` package's own (`UIMessage`, `UIMessageChunk`). We do not regenerate them.
  2. Our custom parts (`data-proposal`, `data-plan-status`, `data-citation`) and the message metadata are Pydantic models exported into `contracts/openapi.json` `components.schemas` (via `x-ft-stream-parts`), so they reach TS through the normal codegen. They are declared to the AI SDK's chat binding (`@ai-sdk/vue`) as `UIMessage<ChatMetadata, ChatDataParts>`.
  3. A contract test records a backend stream from the stub-LLM run and parses it in vitest with the AI SDK's own stream reader, asserting the expected parts. `ai` / `@ai-sdk/vue` and pydantic-ai's `sdk_version` are upgraded together in one dependency slice.
- **Other streams** (email fetch progress, mirror rebuild progress) are typed SSE event unions (Pydantic discriminated unions exported into the spec) read by `api/sse.ts`. They carry the envelope's `error` shape in their terminal error event.

---

## 5. Tauri shell boundary and sidecar

**Two levels of supervision (ADR-0054).** The shell spawns and supervises the **main sidecar** only. The main sidecar spawns and supervises the **ledger engine** through `EngineClient` (§2.0, S0035): handshake, no time limits (our Cancel, retire and Quit anyway end an engine instead, S0057), restart with backoff, a bound after which it reports the engine unavailable. Both processes are signed and covered by the orphan rules below; the engine also exits by itself when its stdin closes or (POSIX) its parent changes. Both Python trees ship in the bundle (S0038; §2.0 "Packaged layout"). The rest of this section is rewritten in the first shell slice (spike S1: a onedir tree ships as `bundle.resources`, not `externalBin`; python-build-standalone, not PyInstaller; Linux ships AppImage and `.deb`, ADR-0056).

**Identifier and platforms (owner, 2026-10-24; ADR-0007):** the Tauri identifier is `com.finzytrack.desktop` (permanent; it fixes `app_local_data_dir` and how updates find the app), product name "Finzytrack". Builds: Apple-silicon macOS (ad-hoc signed, not notarized), Windows 10/11 x64 (unsigned; the SmartScreen warning is documented), Linux x64 (Ubuntu 22.04 or newer; AppImage and `.deb`, both updated by the updater, ADR-0056). Intel Macs are not built. **Minimum macOS 14 (Sonoma); WebKit baseline Safari 17** (ADR-0007 amendment, owner 2026-10-25).

**Packaging** (ADR-0056; S0012). `shell/sidecar/build_sidecar.py` builds `build/sidecar/python/`: the python-build-standalone runtime pinned in `shell/sidecar/pbs.lock.json` (hash-checked, extracted with tarfile's `data` filter), with the main sidecar's locked runtime closure and its own wheel installed; and `build/sidecar/engine/site-packages/`: the engine's locked runtime closure and its own wheel, installed with `--target` (never into the interpreter), console scripts removed (S0038). Both are trimmed, compiled to unchecked-hash bytecode, with no symlinks left (the resource copy follows them), and on macOS every Mach-O ad-hoc signed inside-out; then the build checks the two sides apart and the engine answering (§2.0 "Packaged layout"). `shell/package_app.py` builds the frontend and runs `tauri build` with `tauri.packaged.conf.json`, an override that may only set `bundle` (the tree ships as `bundle.resources` at `sidecar/`, never `externalBin`; ad-hoc signing identity `-`; NSIS per-user install), which `scripts/tests/test_shell_config.py` checks merged. **`--smoke-test`** (`shell/src-tauri/src/smoke.rs`, the spec): exit 0 with one `FT_SMOKE_OK` line only when the main window's page finished loading, the package's own interpreter, run with `-I`, is 3.13 with its prefix and the `app` package inside the resource directory, and the packaged engine, started by `app.selfcheck` exactly as the sidecar starts it, handshaked with a Beancount version and answered a ping, with its site inside the resource directory and the two sides apart (S0038); otherwise `FT_SMOKE_FAIL` and exit 1. `.github/workflows/packaged.yml` runs it on the three platforms, on the installed package where the format allows, and again with the engine's site moved away and with the runtime moved away, each of which must fail with its own reason. Linux and Windows are proven only by that manual run (ADR-0061). A platform deferred to its row's milestone (ADR-0061 decision 4b; since its amendment of 2026-11-14 the next milestone, not M11) is not hidden: its matrix entry names its row's known failure, and its first smoke run passes only when it fails with that reason (`smoke_packaged.py --expect-fail`: the `FT_SMOKE_FAIL` reason contains it), so any other failure or an unexpected pass fails the run (S0114; none today: Linux's AppImage is strict since S0153, BL-0263). The self-check's engine-view probe runs with the environment the engine starts with (`engine_client.engine_env`: no `PYTHON*` or `FT_*` variable of the parent), since the AppImage's launcher sets `PYTHONHOME` and `PYTHONPATH` to its mount and a Python started without `-E` under them cannot import its standard library (S0153). A failed engine-view probe is reported as `engine view: <exception name>` followed on the same line by a JSON object of the probe's exit code, the end of its stderr and stdout (decoded with replacement), its argv, working folder and the variables of its environment that steer Python, the loader or an AppImage (a value whose name holds TOKEN, SECRET, KEY or PASSWORD shown `<hidden>`), each spelling of the home folder written `~` (S0153). The self-check's `main_sites` are the main side's real site-packages folders: Windows' `site.getsitepackages()` also lists the interpreter's prefix, which holds the standard library, and is left out (S0114).

**Rust side** (`shell/src-tauri/`, Tauri 2.12):
- **Sidecar supervisor.** It spawns the backend built with python-build-standalone (ADR-0056; the main sidecar starts the ledger engine itself, §2.0; every binary signed: ad-hoc on macOS until an Apple Developer ID exists) with arguments `--app-local-data … --app-cache … --port 0 --shell-token-env FT_SHELL_TOKEN --session-id ID [--workspace PATH]` (`--session-id`: this launch's id for the log, §6A.1; without it the sidecar makes one, S0039). The backend binds a free loopback port and prints one handshake line (`FT_READY {"port":…, "version":…}`) on stdout. A test-only `--frozen-clock <ISO instant with offset>` makes the composition root wire `FrozenClock` instead of the system clock; the acceptance harness uses it (S0030). The API is served on that port since S0048 (`GET /health`; the acceptance harness checks that it answers with the handshake's version before it announces a run). The shell then waits for `GET /api/boot` (L10-09, BL-0095), opens the window and injects the port and token through an initialization script.
  - **The shell token** (S0194, BL-0115; ADR-0040 amendment of 2026-11-30; the shell's half is BL-0095). The shell makes it before it spawns the sidecar (32 bytes from the OS's random source, base64url without padding, 43 characters) and keeps it for its own run: it goes only into the sidecar's environment (`FT_SHELL_TOKEN`, named by `--shell-token-env`; never argv, never a URL, never a log) and into the window's initialization script as `window.__FT_SHELL__ = {token}`, which `frontend/src/platform/shellToken.ts` reads and `api/client.ts` sends as `X-FT-Token` on every request. The sidecar reads the variable first, removes it from its environment (the process's original environment block stays readable by the same user, as ADR-0040's "Not covered" says), and exits 2 with `app.main: refused: …` (before anything is written) when the flag is missing or the value is not 32 to 128 characters of `A-Z a-z 0-9 - _`; the start screens show that as a start failure, never restarted. **A restarted sidecar** gets the same token, so the window keeps working without a reload; a new shell run makes a new one. A `CALLER_NOT_ALLOWED` answer to the shell's own request can only be a shell bug: the "backend stopped" screen with Copy diagnostics, no restart (the same token cannot succeed). **The single-instance forward** (S0176) never touches the API: the second launch exits inside the plugin before it makes a token or spawns anything. **Same origin** (owner, 2026-11-30: "Let's go with option 1"; ADR-0040 amendment): the window loads the app from the sidecar (`http://127.0.0.1:<port>/`, as `frontend/src/main.ts` assumes), so there is one origin and no CORS. A browser sends no custom header on a page load, so only the app's own files (the page, scripts, styles, fonts: public bundle code, no data) are served without the token, `GET`/`HEAD` only, by an explicit allowlist built from the build output (never a path prefix that could reach `/api`, `/health` or a data file), with the `Host` check; every `/api/` call and `/health` still need it, and the token is never written into a served file (the window gets it only from its initialization script). Today the sidecar serves no files, so nothing is exempt; the row that first serves the bundle (BL-0095, or BL-0324 for browser mode) builds the allowlist with tests that a token-less request reaches no route and no data. Browser and headless mode need their own way to deliver the token (BL-0095, CAP-DESK-HEADLESS); until then there is no tokenless mode. A sidecar that exits with code 2 before its handshake prints one line, `app.main: refused: <text>`, on stderr; `Finzytrack is already running.` is the app-instance lock held by another process (S0176), which the shell shows as is, or as "Finzytrack is still closing from last time. Try again in a moment." when its own single-instance check found no other window (ADR-0062 amendment; BL-0095). Until the supervisor's parent-death exit lands (BL-0073, with BL-0095), a sidecar whose shell died keeps the lock and that relaunch is refused.
  - Exit: graceful `POST /api/app/quiesce`, then terminate only once an answer is `DONE` (`GET /api/app/quiesce`, or Quit anyway's `POST /api/app/quiesce/anyway`, which answers `FINISHING` with a new confirmation when the one the user saw is no longer true: the shell shows it again and never re-sends it by itself); the server half is built (S0189), the shell's part is BL-0095.
  - Orphans: the shell kills the process group on POSIX and uses a Job Object on Windows. The ledger engine leads its own process group (S0057), so the shell's group kill of the sidecar does not reach it: its watchdog and its end of input end that group when the sidecar is gone, normally within 0.25 s (`specs/engine-jobs.md` §5.2; on Windows the engine's own Job Object, nested in the shell's, ends it and all it started when the sidecar's handle closes, S0129); every engine holds the engine lock for its life, and a new start waits for it before its first engine, so an engine of an earlier session ends before the new session does any ledger work (§5.1). The sidecar closes the engine itself on SIGTERM (S0038).
  - Crash: restart with backoff; after three crashes the shell shows a "backend stopped" screen with diagnostics. This is the sidecar statechart in §7. The failure modes this supervisor must handle (crash, hang, slow, killed for memory, parent gone, fails to start, told to stop, for the sidecar, the webview and the shell itself), with what the user sees and the test each needs, are rows M1–M7, W1–W7 and S1–S7 of [`specs/failure-modes.md`](specs/failure-modes.md); built with BL-0095, BL-0096 and BL-0073.
- **Plugins:** `dialog` (pick folder/file), `opener` (reveal), `single-instance` (forwards a second desktop launch and its path to the running window; it keys on the app identifier, so a launch with another `--app-root` is forwarded too and the window says "Finzytrack is already running with another data folder."; the app-instance lock gives one API process per app root, ADR-0062; **built in S0176:** registered first, its callback shows and focuses the `main` window and reads none of the forwarded arguments (`shell/src-tauri/src/instance.rs`); the path and the other-data-folder text are BL-0335, with the shell's `--app-root` and file opening), `updater`, `process` (relaunch), `log`. **No `fs` plugin, and no `shell:allow-execute` for the webview.** The Tauri capability file grants the webview only the dialog, opener, updater and process permissions it needs.
- File associations for `.beancount` and `.bean` at alternate rank (ADR-0007). OS recents come from the registry. Close requests are forwarded to the web UI's unsaved guard: the page calls `confirmLeaveAll()` (`components/app/useUnsavedGuard.ts`, S0202) and begins the quit only on its true (BL-0095); until then the next start says that unsaved changes were lost (BL-0097).
- **CSP** in `tauri.conf.json`: `default-src 'self'; script-src 'self' 'sha256-<pre-paint>'; style-src 'self'; img-src 'self' data:; connect-src 'self' ipc: http://ipc.localhost; object-src 'none'; base-uri 'self'; form-action 'self'` (the shell slice adds the sidecar's `http://127.0.0.1:*` to `connect-src`), with Tauri's script-src rewriting off (`dangerousDisableAssetCspModification: ["script-src"]`; ADR-0040 amendment, spike S2). The one hash is the pre-paint theme script's, the only inline script of `frontend/index.html`; `scripts/tests/test_shell_config.py` holds the whole policy to the reviewed one: a directive it does not list, or a source a listed directive does not allow, is refused (`frame-src *`, `connect-src *`, `style-src 'unsafe-inline'`); `default-src`, `script-src` (with exactly the pre-paint hash), `object-src`, `base-uri` and `form-action` must be present with exactly their sources; a directive written twice (in any letter case) or a name not in lower case is refused, since browsers keep a directive's first copy but Tauri's header keeps its last; and the page may hold no other inline script, inline handler, `<style>` or style attribute (S0169). The same CSP is the HTTP header of `vite preview` (`frontend/vite.config.ts` reads it from `tauri.conf.json`), so the acceptance harness loads the page under it and a violation fails the run as a console error; the dev server sends none (hot reload injects inline styles and opens a WebSocket). The backend sends it when it serves the page in browser and headless mode (BL-0324; INV-09, ADR-0040).

**TypeScript side.** One `ShellPort` with a Tauri implementation and a browser implementation (ADR-0007): `pickFolder`, `pickFile`, `reveal`, `setRecents`, `onOpenTarget`, `onCloseRequested`, plus `checkForUpdate` / `installUpdate`. The `ShellPort` is the only module that imports `@tauri-apps/*`, which ESLint enforces.

**Headless mode** (`--headless --host … --port N`) keeps a stable port for browser and phone access, with the LAN guard (ADR-0040). Not built yet (BL-0359). It also serves one person self-hosting on a VPS behind a reverse proxy (owner, 2026-12-01, S0201): allowed Host names besides loopback, the token entered once in the browser, HTTPS from the proxy, the workspace given at start; a server-only Linux package without the shell (BL-0362, M11).

---

## 6. Error model

This replaces today's three backend channels (L1-05: HTTP errors raised from core, string-matched `ValueError`s, catch-all 500s) and the seven frontend error patterns. It reuses three things that work today: the error-code registry idea, `errorHandler.display()`'s routing by code, and ADR-0039's notification semantics. The engineering rule is EP-13.

### 6.1 Taxonomy

The taxonomy lives in `app.domain.errors`, and the code registry in `app.platform.errors.registry`, which is the **single source** for codes. Each code declares its class, HTTP status, a `retryable` flag, a default presentation, a plain-language message template, the data-safety statement and the next step, and a typed `details` model.

| Class (`DomainError` subclass) | HTTP | Typical codes | Default presentation (ADR-0039) |
|---|---|---|---|
| `Invalid`: validation, with located issues (JSON path / field) | 422 | `VALIDATION_FAILED`, `REQUEST_TOO_LARGE` (a body over the caller gate's 1 MiB, S0194), `RECIPE_INVALID`, `ACCOUNT_NAME_INVALID`, `AMOUNT_UNPARSEABLE` | inline field errors (`Field` / `useFieldErrors`), else a toast |
| `NotFound` | 404 | `WORKSPACE_UNKNOWN`, `ROUTE_NOT_FOUND` (no route for this path or method; S0046), `TRANSACTION_NOT_FOUND`, `PLAN_EXPIRED`, `PLAN_UNKNOWN` (an id this run never knew: an earlier confirm may have saved it; S0117 round 3) | toast |
| `Conflict`: state moved underneath | 409 | `LEDGER_EXTERNALLY_CHANGED` (the contract's fingerprint check), `PREVIEW_STALE`, `PLAN_ALREADY_CONFIRMED` (a second confirm of a plan this session confirmed; S0117 round 1), `WORKSPACE_NOT_READY {phase}` (since S0205 only the save's and the preview's, while the published generation is stale), `MIRROR_NOT_UPDATED {reason, path, line}` (the focus check: the ledger changed and the app's copy could not follow; S0205), `WORKSPACE_NOT_OPEN {open_workspace, switching}` (a registered workspace that is not the open one, ADR-0063), `RECOVERY_BLOCKED {reason: stopped \| failed \| cancelled \| not_tried \| not_listed, path, workspace}` (this workspace's own unfinished save, or one naming a file this copy would read, that recovery could not undo, or did not finish or try; `not_listed`: recover-all could not list the journals, so every open waits; a file another program holds is told as `failed`; ADR-0063, INV-32, `specs/engine-jobs.md` §8.1; registered S0173), the open's other failed phases (ADR-0019; registered S0173, first reported by `GET /api/boot`): `LEDGER_UNAVAILABLE {reason, path, errno}`, `WS_CONFIG_INVALID {reason, path, field}`, `NEWER_WORKSPACE {format, min_reader}`, the app's own phases for a refused workspace registry (ADR-0019; registered S0183, reported only by `GET /api/boot`): `APP_CONFIG_INVALID {reason, path, field}`, `NEWER_APP_STATE {format, min_reader, path}`, `APP_CONFIG_UNREADABLE {path, errno}` (since S0188 also the switch's route's refusal), `OPEN_UNDER_WAY` (a switch asked for while the boot or another switch runs; registered S0188), `SWITCH_BROKEN` (a switch asked for after the switch met an unexpected exception; a restart ends it; registered S0188 round 2), the open refused (registered S0184, reported only by `GET /api/boot`): `WORKSPACE_NOT_OPENED {reason: encrypted \| number_failed \| beancount_failed \| cache_on_share \| cloud_unavailable \| not_recorded \| app_folder, path, line, errno}`, `SYNC_CONFLICT_WRITES_BLOCKED` | modal with reload / re-plan |
| `ContractRefused`: the write contract refused (semantic diff mismatch, a step failed closed) or needs the user's Save anyway (new errors listed by the preview, ADR-0067: never refused for their class) | 409 (needs acknowledgement) / 422 (refused) | `ACK_REQUIRED {error_keys}`, `ACK_UNEXPECTED` (acknowledgements where none is listed, S0117 round 1), `WRITE_REFUSED_UNINTENDED_CHANGE {step}`, `WRITE_REFUSED_CHECK_FAILED {step}`, `ENCRYPTED_FILE_NOT_EDITABLE {path}` | modal; says the change was not saved, never "your ledger is unchanged" (that is said only after a re-hash, engine-jobs §11, and these refusals write nothing and hash nothing) |
| `Forbidden`: permission and confinement (ADR-0040, ADR-0041) | 403 | `CALLER_NOT_ALLOWED` (the caller gate: not our `Host` or not the shell token, S0194), `PATH_OUTSIDE_WORKSPACE`, `LOAD_POLICY_REFUSED`, `LAN_PATH_DISABLED`, `AI_DISABLED_IN_WORKSPACE`, `UNPROMOTED_MUTATOR_ON_REAL_LEDGER` | modal |
| `Unavailable`: a dependency is down or busy | 503 | `LLM_UNAVAILABLE`, `IMAP_UNAVAILABLE`, `PRICE_SOURCE_UNAVAILABLE`, `NETWORK_UNAVAILABLE`, `ENGINE_QUEUE_FULL` (the engine queue is full, engine-jobs spec §3), `MIRROR_UNAVAILABLE {busy | gone}` (a workspace route's mirror read got nothing: try again, nothing rebuilt; S0204), `SECRET_MISSING` | toast with **Retry** (`retryable: true`, `retry_after_ms`) |
| `Internal`: a bug | 500 | `INTERNAL` | modal with the correlation id and **Copy diagnostics** |

**Built (S0046):** the taxonomy (`app.domain.errors`; `ContractRefused` joined in S0117 with its four codes, and `PLAN_EXPIRED`, `PLAN_UNKNOWN`, `PLAN_ALREADY_CONFIRMED`, `PREVIEW_STALE` and `UNPROMOTED_MUTATOR_ON_REAL_LEDGER` with the confirm; the edge's `status_for` gives that one class two statuses by code, BL-0106), the registry (`app.platform.errors`: `specs()`, `error(code, details)`, `registry_problems`) with `VALIDATION_FAILED`, `ROUTE_NOT_FOUND`, `WORKSPACE_UNKNOWN`, `WORKSPACE_NOT_OPEN`, `WORKSPACE_NOT_READY` and `INTERNAL`, and the edge (`app.api.errors`): the class → status table, a handler per error source, and the middleware with the one catch-all. The error `meta` carries the same four fields as success (null where empty). `correlation_id` is the request id, bound to every log line of the request. A `DomainError` the registry does not describe (unknown code, another class, details of another type) fails closed as `INTERNAL`.

**Engine-job codes** (defined by `specs/engine-jobs.md` §11). Registered since S0058, with a test through the API each: `ENGINE_QUEUE_FULL` (`Unavailable`, retryable), `JOB_CANCELLED {cannot_stop_ahead}` (`Conflict`: the user's own end of the request; not retryable), `ENGINE_STOPPED {crashed | killed_by_system}` (`Unavailable`, retryable; `killed_by_system`: a read job's engine ended by a SIGKILL we did not send, S0177; its envelope's message is the reason's, S0203), `ENGINE_UNAVAILABLE {stopped_often | incompatible | cannot_start | closing | app_folder_missing}` (`Unavailable`; its envelope carries the reason's own message, next step and Try again, composed at the edge by `app.platform.engine_jobs.text.envelope_words` since S0203: retryable only for `stopped_often` and `cannot_start`; the window shows the words as they come and never words a reason itself, G1 lens L2-F3's read side), `CHANGE_OUTCOME_UNKNOWN` (`Unavailable`, not retryable, says nothing is safe: a save whose engine died past its gate when no engine could read its outcome from disk (§6.6, S0063), or a create past its commit point whose folder no engine could read (§8.2, S0080)). Since S0063, the save's (`Conflict` each, `app.platform.engine_jobs.save_text` words them): `LEDGER_EXTERNALLY_CHANGED` (the ledger moved since the plan or during the commit's load; not retryable: review again), `WRITES_PAUSED {reason: unfinished_save, file}` (this save's journal left open: Reopen; `file`: the created file Reopen will ask about) or `{reason: earlier_unfinished}` (an earlier save's journal refused this one, S0100; nothing else pauses saves, ADR-0067), `CHANGE_NOT_SAVED {reason, path, folder, acl_entry, unchanged}` (the writer's refusals `hard_linked`, `locked`, `not_a_file`, `permission`, a failure, or an engine death found "not saved"; "unchanged" only after the re-hash). Since S0088: `LEDGER_CHANGING` (`Unavailable`, retryable: the ledger moved in each of the open's 3 tries, engine-jobs §7; its words promise no update by itself).

**Expected outcomes are not errors.** "This open needs an upgrade", "this preview introduces two new errors" and "this row is a duplicate" are tagged-union results of the use case (EP-13). They become a `DomainError` only when the caller insists past them, for example confirming without the acknowledgement.

### 6.2 Translation once, at the edge

- Core and shell code raise `DomainError` subclasses built with registry codes. **No module below `api` knows an HTTP status.** `api/errors.py` holds the one class → status table and the one exception handler that builds the envelope's `error` object (§4.1) from the code's registry entry and the error's typed details.
- The registry is exported into the OpenAPI spec as `ErrorEnvelope.error`: a union of one error shape per code (`<Code>Error`, its `code` and `class` constants and its typed `details`), discriminated by `code` (S0046). The generated types therefore carry the code union as `components["schemas"]["ErrorEnvelope"]["error"]["code"]` and each code's details by narrowing on `code`; no separate `ErrorCode` enum schema is exported. The generator emits `errors.gen.ts`, each code with its class (S0166); the presentation follows the class (§6.1, §6.4). The client-only codes and their messages are written in `api/errors.ts`: `CLIENT_NETWORK` (no answer, known only to `api/client.ts`'s own failed request; retryable), `CLIENT_DECODE` (an answer that is not a valid envelope, an unknown code or a code with another class), `CLIENT_WRONG_WORKSPACE` (a workspace call answered for another workspace, INV-28), `CLIENT_UNEXPECTED` (a thrown value that is not an `AppError`, a bug; its own text is never shown) and `CLIENT_ABORTED` (never shown). A client code claims nothing about the user's data (`data_safe` false): the client cannot know whether a request it sent ran. There is no `CLIENT_TIMEOUT`: the client sets no time limit.
- **No string matching anywhere.** Code compares codes, never messages. Lint and an AST test enforce this (EP-13).

### 6.3 No swallowing; fail closed

- `except Exception` (and bare `except`) is allowed in three places (and the boot's and the switch's threads, each listed in the allowlist test below): the API edge (`app.api.errors.Edge`), the scheduler thread's loop (`app.platform.engine_jobs.scheduler`: its loop, a request's step, one effect of a step, a join) and the job runner (on the job's worker thread), with Try again's reset (on a thread of its own beside the scheduler thread). Each logs (with the correlation id at the edge) and converts to `INTERNAL` or the caller's fallback. Beside them, a log sink or a report receiver that raises loses its line or report, never a decision (S0041: `contextlib.suppress(Exception)` around a log call, the engine client's stderr pump), and a handler that cleans up and re-raises is not a catch-all. Ruff `BLE001` / `S110` / `TRY` rules plus an AST allowlist test enforce this (`backend/tests/architecture/test_error_model.py`, S0103: every site reviewed, counted per function).
- The write contract never fails open (INV-22). Any exception inside a contract step becomes `WRITE_REFUSED_CHECK_FAILED`, and no byte reaches disk. There is a fault-injection test per step (ADR-0008).

### 6.4 One frontend path

- `api/client.ts` turns every non-2xx response, network failure and decode failure into one typed **`AppError`** (`api/errors.ts`: code, class, message, data safety, next step, issues, retryable, retry delay, correlation id, details, status). Nothing else reads response bodies, and the lint refuses `fetch`, `XMLHttpRequest`, `EventSource`, `WebSocket` and `openapi-fetch` in `src/` outside `src/api` (S0166).
- **One handler** in `app/errors/` maps each error to its presentation by class (§6.1) and ADR-0039's rules. **Built (S0166):** the app's error sink (`createErrorSink`, `installErrors`, `useErrors`; `present(thrown)` records each failure once, never a cancelled request, and keeps the last 50); the form context came with the UI primitives (L9-06, S0200, below); Retry and the error modal: BL-0352, built in S0203 (below). **Built (S0198):** every error the sink records from then on shows as an error toast in the error's own words (message, then next step), the same error again as the same toast with its count; until the error modal exists, `modal`-class errors show the same way (owner, 2026-12-01). A query whose screen shows its own error (`meta.errors: 'state'`, the boot's among them) never reaches the sink. The rules:
  - toast-class errors show as toasts and stay in history; an error toast stays until dismissed (the owner's pick D4b, 2026-12-01, replacing "auto-dismiss": only info and success toasts close by themselves);
  - modal-class errors are sticky;
  - when `context.form` is given, located issues go to `useFieldErrors` (the `Field` primitive, ADR-0035), and the rest go to a toast. **Built (S0200):** `present(thrown, { form: form.target(attempt) })`: an `invalid` answer whose every issue names a field of the form (by its JSON-pointer path, `/<name>` unless the form says otherwise), for the form's latest submit, while the field still holds the value sent, marks those fields, moves focus to the first, and is not toasted; any other answer (another class, no issues, an issue no field claims, a field edited since, an older submit, a form reset or gone) is toasted as without a form (a field it can still place is marked too; an older submit or a closed form marks none), so a failed save is never silent;
  - `retryable` errors offer **Retry**, which re-runs the failed query or mutation. **Built (S0203):** a retryable query error's toast offers Try again (the query read again, joining a read already running; a mutation's Retry is BL-0355's); `modal`-class errors open the error dialog (ADR-0035, amendment of 2026-12-01), a conflict's with Reload (the page's data read again; since S0206 Reload is ⌘R's refresh, so it runs the focus check first, whose failure shows in the band, never in this dialog: S0207), and fall back to a sticky toast when the dialog is taken or not mounted; the sink records a query's error only when its workspace (the key's `ws`) is the open one, which the shell tells it (INV-28).
- TanStack Query's global `QueryCache.onError` and `MutationCache.onError` call the handler unless a query opts into `meta.errors: 'state'`. Errors then render through `QueryState` / `ErrorState`.
- Statecharts have explicit error states (§7). A machine's error state shows the same presentation through `presentError`, so a workflow never invents its own error UI.
- **Banned by lint:** `console.error`/`console.warn` outside `platform/logger.ts`; reading `.body`, `.json()` or `.response` of errors outside `src/api`; empty `catch`; `throw` of non-Error values; floating promises.

### 6.5 Messages users see

Every registry entry has three short parts: **what happened**, **whether your data is safe**, and **what to do next**. For example: "Finzytrack did not save this change because the ledger file changed outside the app. Your ledger is unchanged. Reload and try again." A message may say "Your ledger is unchanged" only after the targets were hashed again and equal the pre-image. A refusal because another program changed a file says so and offers **Review**, and the workspace does not enter `RECOVERING`; only an unfinished save of Finzytrack's own pauses writes, with **Reopen** (`WRITES_PAUSED {unfinished_save}`; ADR-0008 and ADR-0012 amendments of 2026-10-27).
- The wording is plain English for non-native speakers: no idioms, no jargon (owner rule). Codes and correlation ids appear only in the details area.
- **Whether your data is safe, shown (S0203; the owner, 2026-12-01: "Batch 5 screens only (Recommended)"):** the server's texts never say it. The batch 5 read-error places (`ErrorState`, the stale strip of `QueryState`, the error dialog) add "Your ledger files are safe." when the answer's `data_safe` is true (`components/app/errorFacts.afterMessage`; `ErrorState` draws it as its own line). Every other screen keeps its wording from before S0203: the boot and switch problem screens add it only for a workspace problem `ENGINE_UNAVAILABLE {stopped_often, app_folder_missing}`, whose server words said it then (`errorFacts.problemNextStep`, one closed list); the toasts, the switch's and quit's strips and the switcher list never add it. The client codes' next step is "Quit Finzytrack and open it again." (nothing in the app reloads the window since E10a; a real window reload is BL-0096's).
- A message template is reviewed like UI copy, and the doc auditor checks new codes against the rule.

### 6.6 Logs and diagnostics

Every error envelope carries the `correlation_id` of its log lines. The error modal's **Copy diagnostics** copies a short redacted summary (versions, phases, the correlation id and its log lines). **Built (S0203; the owner's pick E9a):** the summary is built in the window from fixed fields only (app version, system family and window engine, the error's time in UTC, code, class, HTTP status, correlation id, the page's name, the app's phase, whether a workspace is open), each from a closed list or checked to a plain shape, never the message, details, a path, a name or ledger content; the log lines join with §6A.4's route (BL-0093). The same Copy diagnostics is on a page's inline error. **Report a problem** (§6A.4) builds the full bundle. Both follow §6A.

### 6.7 Tests

- Every registry code has at least one test, tagged `@pytest.mark.error_code("CODE")`, that triggers it through the API. A T1 check fails when a code is unused or untested.
- The acceptance suite covers the user-visible behaviour of each class:
  - an inline field error;
  - a conflict modal with reload;
  - a retryable "unavailable" toast whose Retry succeeds against the stub;
  - an `INTERNAL` modal with working Copy diagnostics;
  - an `ACK_REQUIRED` flow.

---

## 6A. Logging and diagnostics

**Today (v0.3, checked in the legacy worktree):**
- a root logger with a text `RotatingFileHandler` at the cwd-relative `./logs/finzytrack.log`;
- 93 modules log unstructured f-strings with no correlation ids;
- some info-level lines contain financial data;
- `ai/diagnostics.py` writes a cwd-relative `ai_diagnostics.jsonl`;
- the frontend has 33 raw `console.*` calls and **no global error handler** (no `app.config.errorHandler`, `window.onerror` or `unhandledrejection`), so its errors never reach a file.

The target makes the log good enough to analyse a user's report and safe enough that the user can attach it. The rules are EP-15 (observability) and EP-26 (privacy-safe logging).

### 6A.1 One structured log per installation

- **Location:** `<app_local_data_dir>/logs/finzytrack.jsonl`, from the Tauri identifier paths that the shell passes to the sidecar (ADR-0017). In headless mode it goes under `--app-root`. It is never inside a workspace folder (INV-27, which also keeps it out of syncs and exports), and never relative to the cwd. A startup check refuses a log path outside the app dirs.
- **Format:** JSON lines. **Library: `structlog` 26.1.0 on top of stdlib `logging`.** structlog builds and processes the events (contextvars binding, the redaction processor, JSON rendering). stdlib `logging` supplies the handler (`RotatingFileHandler`) and also captures third-party libraries' records (uvicorn, httpx, Beancount warnings) through the same processor chain. A plain stdlib JSON formatter was considered: it has no contextvar binding or processor pipeline, and both would have to be hand-written.
- **Every line carries** `ts` (UTC, ms), `level`, `event` (a registered name, §6A.3), `session_id` (one per app launch; the shell generates it and passes it to the sidecar and the UI), `correlation_id` (= the request id, the same as in the error envelope, §6.1), `ws` (the registry key, when the event is workspace-scoped), `source` (`backend` / `ui` / `shell`), `feature` (the slice), `app_version`, and the event's own typed fields.
- **Rotation:** size-based. Defaults of 10 MiB × 6 files (the current one and 5 backups; S0308 verifier) are an **app setting** sized per deployment, not a development budget (`PROCESS.md` (thresholds)). Disk use is set by rotation. There is no byte budget per event.
- **Built** (S0039): `app.platform.observability` on the main side. `EventLog` writes registered events through structlog's `ProcessorFormatter` on a `RotatingFileHandler` (`LogSettings`, 10 MiB, 5 backups); the composition root builds it before anything logs and routes the rest of the process into the same handler (`EventLog.capture_process`: other libraries' records at warning and above, `warnings`, uncaught exceptions on any thread and unraisable ones; uvicorn's warnings about a peer's bytes are written at debug, so a program without the token writes nothing here, S0308), so no event and no traceback goes to stderr. `log_file` refuses a path that leads outside the app-local-data folder (a linked `logs` folder or file) or lies inside the `--workspace` folder, judging folders by identity (device and inode), so another case on a case-insensitive file system or a link is the same folder, and it creates nothing before deciding; the sidecar then exits with code 2 before its handshake. `session_id` comes from `--session-id`, else one is made per launch; `correlation_id` and `ws` are bound per request with `bound_context` (nothing binds them yet: the API edge, BL-0093). Timestamps are real time, also under `--frozen-clock`. A line that cannot be written is dropped and one fixed notice goes to stderr: the stdlib's error dump, which prints the raw record, never runs. The engine's events (`engine.ready`, `engine.start_failed`, `engine.stopped`, `engine.unavailable`, `engine.stderr`, `engine.closed`; the lifecycle ones from its supervision table since S0040) are in the file; the acceptance harness reads its engine verdict there. One sidecar per app-local-data folder is assumed: two processes rotating one file would interleave (the app-level lock of §2.5 refuses the second, M2).
- **The shell** logs through `tauri-plugin-log` to `logs/shell.jsonl` in the same directory and with the same line schema. It needs its own file because it must log before the sidecar starts (spawn and handshake failures) and after the sidecar exits. Report a problem bundles both files. This is the one exception to "one stream".

### 6A.2 The frontend logs into the same stream

- **`platform/logger.ts`** is the only frontend module allowed to call `console.*` (ESLint `no-console` everywhere else; error severity from the first commit).
  - It batches events, with a flush interval and a size cap, plus an immediate flush on `error` and on `pagehide`.
  - Batches go to `POST /api/app/client-log`, which tags them `source: ui` and writes them through the same backend redaction and handler.
  - While the backend is unreachable, events wait in a bounded in-memory ring and are replayed when the backend comes back. In development builds they also go to the console.
- **Tauri's log plugin, evaluated as the frontend's channel: not chosen.** It would put UI events in a second file outside the backend's typed redaction, and it doesn't exist in browser or headless mode. It is kept only for the shell's own lines (§6A.1).
- **Global handlers**, installed in `src/main.ts` before mount, route every uncaught error to the log **and** to the user through `presentError` (§6.4, ADR-0039: an `INTERNAL` modal with the correlation id, or a toast for a minor client fault):
  - Vue's `app.config.errorHandler` (errors in components, watchers and lifecycle hooks);
  - `window.onerror`;
  - `window.onunhandledrejection`;
  - TanStack Query's `QueryCache` / `MutationCache` `onError`;
  - an XState inspection hook that logs every machine reaching an error state and every event that reaches no transition.
- **Client errors get a correlation id too.** An `AppError` from the API carries the server's id. A client-only error gets a client-generated id, which the log endpoint keeps, so a user can quote the id from the dialog and the log line can be found.

### 6A.3 Privacy by construction

- **Events are declared, not ad hoc.** `platform/observability/events.py` is a self-describing registry (EP-05). It is the source for both sides, and generated into `errors.gen.ts`'s sibling `events.gen.ts` (with the frontend logger, BL-0093). Each event declares its name, its level class (§6A.5), its feature, its source and its typed fields. Field kinds are `id`, `count`, `duration_ms`, `bytes`, `enum`, `code`, `safe_text` (developer-written constants only) and `name` (an outcome name another process sends; S0192), plus `debug_detail` for a field shown only in debug mode. `code` joins with the error registry (BL-0093). `registry_problems` is the schema check: no name twice, dotted lower-case names, no field shadowing a common field, `enum` and `safe_text` with their values.
- **A safe kind is checked, not trusted** (S0039, `app.platform.observability.redaction`): `id` is an int ≥ 0 or 1 to 128 letters, digits and `._+-` (no spaces or colons, so no account name or sentence; never `UntrustedText`); `count` and `bytes` an int ≥ 0; `duration_ms` a finite number ≥ 0; `enum` and `safe_text` one of the declared values; `name` 1 to 64 lower-case letters in words joined by `_` (no digit, dot, capital, colon or `/`, so no path, file name, amount, date, hash value, currency or account; S0192, for the engine's decision outputs and inputs). A value that does not fit is redacted by its type. Stated limit: a one-word plain `str` that fits the `id` shape is shown in an `id` field, and a lower-case letters-only word (a tag) in a `name` field; the kind is the developer's declaration. Text is read with `str`'s own methods, so a `str` subclass cannot change what is checked or written.
- **The redaction processor is default-deny.** Any field value outside the declared safe kinds is redacted before it reaches a handler:
  - `Decimal`, `Amount`, `Money` → `<money>`;
  - any plain `str` → `<text len=N>`. This covers `AccountName`, `Commodity` and other `NewType`s, which are plain `str` at runtime, so a brand cannot leak just because it was erased;
  - `UntrustedText` (payees, narrations, metadata values, email bodies, model output) → `<untrusted len=N>`;
  - secrets → `<secret>`;
  - paths: those under the app dirs are made relative (`app:/logs/…`); every other path → `<path>`;
  - exception messages: replaced by the exception type and the registry error code. Tracebacks keep only code locations.

  A field is shown only when its event declares it with a safe kind. Redaction is the mechanism; there is no "remember not to log X" rule.
- **What is not a declared field is never written, not even its name** (S0039): an undeclared field and any bound context other than `correlation_id` and `ws` only add to the line's `undeclared_fields` count; an `Event` that is not in the registry is written as `log.unregistered` with no name and no field; another library's record is `lib.record` with its logger name (an `id`), its message (`debug_detail`) and its exception; an uncaught exception is `app.uncaught`. Common fields always come from the log itself. Only `app.platform.observability` imports `logging` or `structlog` (`.importlinter`, "One logger").
- **Policy:** no financial content at info level, or at any level outside debug mode. Event shapes, ids, counts, timings, error codes and phase names are fine.
- **Debug mode** is opt-in (Settings → Diagnostics), with a warning that explains what it records. It is time-limited (default 24 h; it switches itself off), and its lines are marked `debug: true`. It relaxes redaction only for declared `debug_detail` fields: account names, but never secrets, and never full file contents. As built (S0039), the log reads debug mode per line from an injected predicate; a `debug_detail` field then shows a text or number as itself, cut at 2000 characters, and any other type stays redacted. Nothing can switch it on yet: the Settings switch is BL-0093.
- **AI diagnostics** (prompts, tool calls, responses) are off by default. They are opt-in under the same rules, written to `logs/ai-diagnostics.jsonl` with the same TTL and the same redaction of secrets. This replaces the cwd-relative `ai_diagnostics.jsonl`.

### 6A.4 "Report a problem"

1. Help → **Report a problem** (also in the `INTERNAL` modal) calls `POST /api/app/report:preview`. The backend builds a **bundle plan** (EP-08) holding:
   - the recent log files (both streams; debug and AI-diagnostic lines only if the user ticks them);
   - app, shell, sidecar, Beancount and OS versions;
   - boot and workspace phases;
   - **workspace statistics only**: entry, account and file counts, ledger size buckets, booking methods in use, plugin names mapped to "built-in name / custom", feature flags, mirror generation age. **Never ledger content.**
2. A **final scrub pass** runs over every text line: email addresses, digit runs of 8 or more (account and card numbers, with a Luhn check for cards), IBAN, PAN (`[A-Z]{5}[0-9]{4}[A-Z]`), API-key shapes and home-directory paths are replaced. The privacy scanner's pattern set (the privacy gate in `PROCESS.md`) is reused.
3. The UI **shows exactly what is inside**: a file list plus a text viewer of each scrubbed file. The user may untick files.
4. On **Save…**, `ShellPort.pickSaveFile` → `POST /api/app/report:save {plan_id, path}` writes one zip. No separate script exists or is needed.

### 6A.5 Levels and volume

| Level | Event classes |
|---|---|
| `error` | a failed operation with an `INTERNAL` or unexpected code; a contract step that failed closed; a sidecar crash; the ledger engine failing to start or `unavailable` (`engine.start_failed`, `engine.unavailable`: no ledger write, BQL query or mirror rebuild can run until it is back; S0040) |
| `warning` | a refused write (`ContractRefused`, `Conflict`); a degraded dependency (`Unavailable`; for the engine, one stop that the next request restarts, `engine.stopped`); a port call over its slow threshold; a rebuild after a save that reached no result (`rebuild.not_loaded`, ADR-0068 D1); a rebuild the queue refused to take (`rebuild.not_queued`: the asking job, the workspace key and the refusal's code; S0118, BL-0255); an open that reached no result (`open.not_loaded`: the ledger kept changing, an unfinished save, an encrypted file, a broken answer; S0088); a migration rolled back |
| `info` | lifecycle: boot phases, workspace open/close and phase, a commit done (mutator, files touched, counts, `duration_ms`), import session state changes, plan confirmed or rejected, update steps, a mirror generation published (`rebuild.loaded`, `open.loaded`: counts only) |
| `debug` | port calls with timing (`port`, `op`, `duration_ms`); recipe step timings and memo hits; query plans; the decision log's `sched.input` and `sched.decision` lines (S0192, engine-jobs §12: every step of the queue's table and every engine decision, content-free, written in every mode); anything in debug mode |

### 6A.6 Tests

- A **redaction corpus** (`backend/tests/contract/test_log_redaction.py`): events carrying each sensitive type (Decimal, Amount, AccountName as `str`, UntrustedText, a secret, a path outside the app dirs, an exception whose message contains a payee) must come out redacted, at every level outside debug mode. Every registered event is emitted once with hostile field values. As built (S0039): every field of every registered event with each hostile value, plus the other ways into the file (undeclared fields, bound context, an unregistered event, another library's record, warnings, uncaught exceptions, a line that cannot be written, a closed log) and debug mode. `Amount` and `Money` do not exist yet; the slice that adds them adds their `<money>` rule and corpus case (until then such a value would be `<value type=Amount>`, still redacted).
- **Frontend uncaught error** (Playwright): a seeded component error and a rejected promise each produce a user-visible notification and a `source: ui` line in `finzytrack.jsonl` with the same correlation id.
- **Correlation id round trip:** a provoked API error shows its id in the UI, and exactly that id is found in the backend log line and in Report a problem's bundle.
- **Report-a-problem scrub:** a fixture log seeded with emails, account numbers, a PAN and an IBAN produces a bundle with none of them.
- An architecture test checks that no module calls `logging.getLogger(...).info(f"...")` or `print(...)`: only the registered-event logger is used (ruff `T20`, `G004`, plus an AST check). As built (S0039): ruff `T20` and `G004` (`backend/tests/architecture/test_gates.py`) and the "One logger" import contract in place of the AST check (`test_contracts.py`): a module that cannot import `logging` cannot call it.

---

## 7. Statecharts

Frontend workflows are **XState v5** machines with model-based tests: `@xstate/graph` generates shortest and simple paths, and every state and transition must be covered. Backend workflows are **pure transition functions over explicit tables**: `transition(state, event) -> (state, effects)`, where effects are data that the shell executes. An exhaustive (state × event) test checks that undefined pairs raise `IllegalTransition`, and Hypothesis random walks check the invariants. Diagrams are generated from both kinds into `design/generated/statecharts/` (EP-20). As built for the engine supervision (S0040): the table is a tuple of rows, each a (state class, event class) pair with its handler, the states it may lead to and the effects it may emit; `transition` raises `IllegalTransition` for an unlisted pair; the exhaustive test compares the table with one written from the brief, and the random walks check each step against its row; the reference is generated from the same table (`backend/scripts/gen_statecharts.py`). Where a workflow has a backend authority and a UI, **the backend table is the truth**, and the frontend machine only models UI states over it. The backend state comes back in API responses as a tagged union.

| Machine | Where | States (outline) | Events (outline) |
|---|---|---|---|
| **Boot** (app) | BE table `boot.core.app_phases` (as built in S0173: one event with two outcomes, so `app.boot.core.boot_end` and a tagged union, `Recovering \| Ended`; the table comes with the boot's first user event, Retry, Cancel or Open another workspace, BL-0333; the S0173 journal records the EP-17 deviation; S0184 adds `Opening` and the open's ends, `WorkspaceOpened`, `OpenFailed`, carried out by `app.boot.opening.BootOpener`); FE `app/machines/boot` (as built in S0175: no machine yet, since the boot has no user event; `app/boot/view.ts` maps each answer and `useBoot` polls while `RECOVERING` or the workspace is `OPENING` (S0184) and hands the boot's notices to the notice band; the machine comes with Retry, BL-0154, BL-0333; the S0175 journal records the deviation) | BE: `RECOVERING`, `APP_CONFIG_INVALID`, `NEWER_APP_STATE`, `APP_CONFIG_UNREADABLE`, `APP_UPGRADE_PENDING`, `NO_WORKSPACE`, `APP_READY` (ADR-0019; built in S0183 for the workspace registry: `APP_CONFIG_INVALID` damaged or holding fields this app does not know, `NEWER_APP_STATE` any newer format, `APP_CONFIG_UNREADABLE` a read the system refused, named by ADR-0019's amendment of 2026-11-29; the boot reports them once its recover-all has ended, with no workspace assessed; `APP_UPGRADE_PENDING` is M3). FE: `waitingForBackend` → `fetchingBoot` → {`welcome`, `welcomeWithProblem`, `appUpgrade`, `recovering`, `configInvalid`, `newerAppState`, `openingLast`} → `ready`; `backendLost` | `BOOT_RESULT(phase)`, `RETRY`, `CONSENT_UPGRADE`, `RESTORE_BACKUP`, `OPEN_LAST_OK/FAILED`, `SIDECAR_LOST` |
| **Workspace open / switch** | BE `workspaces.format.assess_workspace` + open table (as built in S0179: the open-workspace record's table `app.workspaces.open_record.transition`, phases `Shut(recovery, switching)`, `Serving(key)`, `Closing(key)` (S0205: no mirror state, no `MirrorPublished`), events `RecoveryStarted`, `RecoveryFinished`, `WorkspaceLoaded` (its root and lineage told to the listeners, S0205), `SwitchStarted`, `Stay`, `CurrentClosed`, `SwitchStopped`, exhaustive and random-walk tests; since S0187 `SwitchStarted` and `Stay` tell the queue's quiesce (`ToldClosing`, `ToldStayed`); the switch's own steps around it, BL-0154; **as built in S0188:** the switch's table `app.workspaces.switch.transition`, phases `Idle(last)`, `Assessing`, `Quiescing`, `Recovering`, `Opening`, `Broken` (round 2: fail-stop until a restart), events `Requested`, `TargetReady`, `TargetNeedsUser`, `StayPressed`, `Quiet`, `JobQueued`, `RecoveredReady`, `RecoveredEnded`, `OpenEnded`, `CancelPressed`, `Broke` (the shell's mark after an unexpected exception, set under its lock in the step that raised), exhaustive and random-walk tests, its shell `app.boot.switching.Switcher`); FE `features/workspaces/machines/switch` (**as built in S0195:** no client machine: the screens are a pure view of `GET /api/switch`'s answer, `app/switch/view.ts` `switchShell`, and of `GET /api/app/quiesce`'s, `app/quit/view.ts`; the client keeps only "a press in flight" (one at a time, never re-sent), Stay acknowledged on a "needs the user" end, and the refused press's words; a press's answer is written through a fence (`app/fencedRead.ts`), so a poll sent before it never overwrites it, and the shell is not active until both reads have answered once (round 1); `guardingLeave` and `settlingMutations` wait for the first editing screen, BL-0065) | BE: `RECOVERING`, `WS_CONFIG_INVALID`, `LEDGER_UNAVAILABLE`, `RECOVERY_BLOCKED`, `NEWER_WORKSPACE`, `UPGRADE_PENDING`, `READY` (no `WARMING` since S0205), with sub-flags `syncConflict`, `secretsMissing`; the switch (ADR-0063): assess the target, quiesce and close the current workspace, recover every unfinished save, open the target. FE: `idle` → `guardingLeave` → `settlingMutations` → `assessingTarget` → `closingCurrent` ("Just a moment… switching workspaces.") → `opening` → {`navigating`, `dialog.<phase>`} → `idle`; `cancelled` (Stay, until the current workspace has shut); `closedElsewhere` (another tab switched) | `SWITCH(to)`, `LEAVE_OK/CANCEL`, `MUTATIONS_SETTLED/TIMEOUT`, `ASSESS_RESULT(phase)`, `CLOSED`, `BACK`, `NOT_OPEN(open_workspace)`, `OPEN_RESULT(phase)`, `RETRY`, `LOCATE(path)`, `STAY`, `FORGET`, `UPGRADE`, `REBUILD_PUBLISHED` |
| **Import session** | BE `importing.core.session` (authoritative, persisted); FE `features/importing/machines/session` | BE: `created` → `read` → `reviewing` ↔ `revalidating` (ledger_version changed) → `committing` → {`committed`, `commitRefused`}; `discarded`, `expired`. FE: `selectingSource`, `mappingColumns`, `parsing`, `reviewing`, `confirming`, `committing`, `done`, `error` | `UPLOAD`, `MAPPING_SET`, `PARSED`, `EDIT_DRAFT`, `LEDGER_CHANGED`, `REVALIDATED`, `COMMIT`, `COMMIT_OK/REFUSED`, `DISCARD`, `EXPIRE` |
| **Edit buffer and save** (transactions grid, settings sections, rule and dashboard editors) | FE `features/transactions/machines/editBuffer` (generic over the item type) | `clean`, `dirty`, `saving` (with `dirtyWhileSaving` and per-op inverse patches), `conflict` (externally changed), `saveFailed`, `discarding` | `EDIT(op)`, `UNDO`, `REDO`, `SAVE`, `SAVE_OK(ids)`, `SAVE_FAILED(err)`, `CONFLICT`, `RELOAD`, `DISCARD`, `QUERY_CHANGE` (guarded: dirty → ask) |
| **AI proposal** | BE `ai.core.proposal` over the `PlanStore` plan; FE `features/assistant/machines/proposal` (the card) | BE: `drafted` → `previewed(hash)` → {`confirmed` → `committing` → {`committed` → `undone`?, `refused`}, `rejected`, `expired`, `stale`}. FE: `shown`, `confirming`, `committed`, `refused`, `stale`, `expired` | `PREVIEW`, `CONFIRM(hash)`, `REJECT`, `HASH_MISMATCH`, `TTL`, `COMMIT_OK/REFUSED`, `UNDO` |
| **Window save** (added, S0264; built; XState since fix round 1; the undo kind since S0280) | FE XState v5 machine `features/changes/proposalMachine.ts` (`proposalMachine`, the pure `step` over xstate's `transition`, `viewOf`, `isOpen`), run by `useProposal` as an actor of its own (S0280: also for an undo, `useUndo` in the shell's `UndoHost`: the machine unchanged, `decideUndo` and Undo's words, no hold after Cannot tell: `DISCARD` on its close; the one `changes.apply` outside the flow is the undo chain's own (`useUndo`'s `chainStep`): only for a plan `decideUndo` calls direct, never with acknowledgements, its answer read by `applyOutcome`) (xstate's `createActor`, not `@xstate/vue`'s `useMachine`, which stops the actor when the caller unmounts: a save in flight must still be told; ADR-0053 amendment of 2026-12-08); reference `design/generated/statecharts/window-save.md` (`frontend/scripts/gen-statecharts.mjs`); over the backend's `changes.apply` and its trail (the backend's outcome is the truth: the window's outcome rule is `features/changes/applyOutcome.ts`; a re-sent held plan's, `recheckOfAnswer` and `recheckOfError`) | `idle` (a held plan may wait), `proposing` (save, review; or with the dialog open: Preview again, a check that could not tell), `reviewing`, `applying` (direct or in the dialog), `checking` (the held plan re-sent, owner 2026-12-08; Close keeps the hold), `waiting` (fix round 2, renamed in fix round 4: the server said its first save still runs, or a re-send had no answer about the plan; the same plan re-sent about every second), `notSaved` (retry only when the refusal may pass), `stale`, `unknown` (the plan held); each with the number of its last attempt | `SAVE`, `REVIEW`, `PROPOSED(attempt, decision, ws)`, `PROPOSE_FAILED`, `CONFIRM`, `ANSWERED(attempt, outcome)`, `CANCEL`, `PREVIEW_AGAIN`, `DISCARD` (the caller's draft discarded: the hold let go), `STILL_SAVING(attempt, changeId)`, `WAITED(attempt)` (the wait's end, effect `wait`), `CHECK_LOST(attempt, error)` (fix round 3: a re-send's answer says nothing about the plan; the check waits and asks again, owner 2026-12-08: "Keep waiting", on every check since fix round 4; `error` gives the dialog its words), `LEFT` (the caller has left: a check in flight is told as a toast, nothing new proposed or re-sent); `REVIEW` does nothing while a plan is held (owner, 2026-12-08). A pair with no transition is ignored (XState's rule; the exhaustive state × event test lists every pair), model-based coverage with `@xstate/graph` (every state and transition) and random walks in `tests/unit/features/changes/proposalMachine.test.ts` |
| **Updater** | FE `app/machines/updater` over `ShellPort` | `idle` → `checking` → {`upToDate`, `available`} → `downloading` → `verifying` → `readyToInstall` → `quiescing` → `installing` → `relaunching`; `failed`; `postponed` | `CHECK`, `FOUND/NONE`, `DOWNLOAD`, `PROGRESS`, `VERIFIED/BAD_SIGNATURE`, `INSTALL`, `QUIESCED/BUSY`, `POSTPONE`, `ERROR` |
| **Engine supervision** (added, S0040; built) | BE table `platform.engine_supervision` (`ROWS`, `transition`), driven by `platform.adapters.engine_client.EngineClient`; reference `design/generated/statecharts/engine-supervision.md` | at rest: `Idle`, `Ready`, `Crashed` (below the bound), `Unavailable` (3 stops in 300 s), `Incompatible`, `Closed` (final); within one call: `Starting`, `Handshaking`, `Busy` (one request, no time limit), `Finishing` (a violation after the commit point: input closed, output read to the exit), `Restarting` (backoff 0.5 s, 2 s, 8 s) | `Request(now)`, `Spawned`, `SpawnFailed`, `HandshakeOk`, `HandshakeForeign`, `HandshakeFailed`, `BackoffElapsed`, `Send`, `Answered`, `Ended`, `Violated`, `ViolatedPastCommit`, `Exited`, `Interrupted`, `Cancelled`, `Retired`, `Reset`, `Close` (since S0057 our ends `Cancelled`, `Retired` and `Close` are never stops), `Look(now)` (S0177: a reader of the status between calls; `Unavailable` → `Crashed` once the window let a stop go); no timer: each `Request` and `Look` carries the time; `Ended` and `Exited` carry the engine's exit when read, which the stop's state keeps (BL-0094) |
| **Sidecar** (added) | Rust supervisor (a small explicit enum, mirrored in TS for tests) | `spawning` → `handshaking` → `ready` → {`stopping`, `crashed` → `restarting` → `handshaking`, `gaveUp`} | `SPAWNED`, `READY_LINE`, `BOOT_OK`, `EXIT(code)`, `TIMEOUT`, `QUIT` |
| **Lifecycle run** (added: migrations, adoption, create) | BE `boot.core.run` | `planned` → `awaitingConsent` (gate class) → `backingUp` → `applying` → `recording` → `done`; `rolledBack`, `refused` | `CONSENT`, `DECLINE`, `BACKUP_OK/FAILED` (no backup → `refused`), `STEP_OK/FAILED`, `CRASH_RECOVERED` |

Model-based coverage is a T1 gate: for each FE machine, the generated paths must cover 100% of states and transitions, and the test run must execute every path.

---

## 8. Executable models of the write core

### 8.1 What exists where

| Model | Checks | Runs |
|---|---|---|
| D1 corpus + Hypothesis property tests (review:D1 §6) | apply/inverse, contract steps 2 and 6 per edit; planned (A-transactions TS2, B.2.4): one property test over every registered producer (parses clean, only targeted bytes change, apply then undo restores the bytes, the preview matches the bytes written) | T1 (small), T2 (full) |
| **Hypothesis `RuleBasedStateMachine`** (`engine/tests/ledger/test_write_sequence_model.py`, S0121) | sequences of the engine's real jobs (preview, save, rebuild, open, recover-all, Keep) over the in-memory file system, with outside edits, crashes, I/O errors, power loss and restarts between and inside them, against a reference model of the ledger's bytes and entries, the saves called saved, the history and the published generation (§8.2) | every push and T1 (the bounded profile), T2 and the owner's long runs (`FT_WRITE_MODEL=long`) |
| **TLA+ model** (`formal/tla/engine-jobs/`, §8.3) | the durable core of the engine-jobs design (the save, its rollback, recovery, Keep, create and copy) under all interleavings, crashes, power loss and an outside editor (durability only, EP-19) | small tier: agents and T1; medium and large tiers: the owner, with `run_all.sh` |
| **TLA+ model** (`formal/tla/mirror-publish/`, §8.3) | the mirror's generation publish: readers see only whole, complete generations of committed ledger states, under crashes, power loss, an outside editor and a cut save (durability only, EP-19; S0085) | small tier: agents and T1; medium and large tiers: the owner |
| Statechart tables / XState models (§7) | lifecycle and workflow correctness | T1 |

### 8.2 The Hypothesis sequence model

`engine/tests/ledger/test_write_sequence_model.py` (S0121; owner, 2026-11-15, "Sequence model only"). It checks what no other test checks: **sequences** of jobs, at the level of the ledger's **entries**. Each effect of one job under a crash, an I/O error or a power loss is swept by `test_writer.py`, `test_restore.py`, `test_history_trim.py` and `test_publish_crash.py`; the TLA+ models' traces are replayed through the save, recover-all, create, copy and the publish (§8.3). The model does not repeat those sweeps.

- **System under test:** the engine's own jobs over the in-memory file system (`engine/tests/fakes/memfs.py`): the preview (`ledger.preview.run`, with the contract's prepare and the test producer `engine/tests/ledger/producer.py`), the save (`ledger.save.run`, its gate, commit point and history trim), the rebuild with its publish (`ledger.rebuild.run`), the open (`ledger.opening.run`), recover-all in the sidecar's order (`recover_all.list_journals`, then `restore.recover_journal` for each listed record) and Keep (`recover_all.keep`). Their load, read and observation ports read the fake (`engine/tests/ledger/memledger.py`): the load is the product's overlay load, its two disk-facing names pointed at the fake for the call, so Beancount parses, books, runs its own plugins and validates the fake's bytes. The rebuild's real load is replaced by that load with nothing in its overlay (its equality with Beancount's loader is pinned on the real disk by `test_overlay.py` and `test_parity_corpus.py`).
- **Fidelity limit:** plain `include`s only; no plugins of the ledger's own, no documents roots or `document` files, no encrypted, linked or special files; Beancount's own plugin modules are imported before the model's first load, so no load records a module lookup. Each is covered on the real disk by the tests `memledger.py` names. The ledger's set of files is fixed: no edit adds or removes an `include`.
- **Rules:** a preview of a one-transaction insert, replace or delete, or one account token (`stale`, `moved`, `paused` and refusals are legal outcomes, recorded); `confirm` (the last prepared plan, used once); `write` (an insert previewed and confirmed at once, optionally with an outside edit between); `confirm_beside_unfinished` (two plans held, the second's save cut with its journal `.open` and the files at pre, then the first confirmed: only the gate's `.open` check refuses it); `confirm_on_a_newer_generation` (an open publishes a generation of an edited disk, the file is put back to the plan's bytes, then the plan is confirmed: only the gate's freshness check refuses it); `rebuild` (from the hint the sidecar would pass: the saved plan's fingerprint, or a `stale` preview's hint); `open`; `outside_edit` (a whole transaction added, removed or rewritten, or only a comment; durable, or left unsynced as a weaker editor does; and `edit_unfinished`, on the file an unfinished save writes); `crash_during(job, k)` (a crash or an I/O error at the job's k-th step: an effect of the fake or a port call) and `crash_during_save`, its save case as a rule of its own; `purge_mirror` (the cache emptied); `power_loss` (one durable state of `MemFS.power_loss_states`, then a restart); `restart`, `restart_and_recover`, `recover`; `keep` (Keep on the blocked screen, also pressed right after recover-all); `read_mirror`. After a restart no job but recover-all runs until it ended (INV-32).
- **Reference model:** per ledger file, the bytes expected; the multiset of the whole ledger's entry keys (`ledger.core.entry_keys`, location-free), moved only by the intents the engine called saved (worked out by the test from the request, apart from the producer's plan) and by the outside edits; the unfinished save, if any, with its pre and post bytes; the saves that landed; every generation the jobs published, with its stamp; the journals recover-all reported blocking.
- **Invariants after every step:** each ledger file holds its expected bytes or an unfinished save's post bytes, never partial; the entry multiset parsed from the disk equals the reference's; no change the engine called saved is lost, unless a later outside edit or save replaced it; the mirror's `current.db` resolves to a complete generation a job published, with that job's stamp; every `.open` record and each of the newest 16 landed saves has its record and backups holding the pre bytes; no `.open` journal is left but the unfinished save's or one recover-all reported blocking. **In the rules:** a refusal before the commit point, every preview, rebuild and open leave every ledger file byte-identical (a preview writes nothing at all); a save passes its gate only on a disk at the plan's fingerprint, a fresh mirror and no `.open` journal (each of the three refusals reached in the bounded run), and a refusal's reason is true of the disk; the freshness a preview or a gate acted on agrees with the disk (fresh exactly when the stamp's ledger set observed now has the stamp's state); a `loaded` rebuild or open stamps exactly the files the disk holds and never publishes beside an `.open` journal; no job that met no injected fault answers `moved` (nothing acts during a job here, so the disk did not move); a prepared plan's entries are the intent's; an engine death is read by §6.6's `save.outcome`.
- **Runs:** the bounded profile (derandomized, no example database) runs at every full push (S0141) and in T1, and asserts that every rule fired, and that a crash during each job kind and a power loss happened; `FT_WRITE_MODEL=long` runs the long profile (random, Hypothesis's database in the ignored `.hypothesis/`) for T2 and the owner's long runs. Each invariant has a self-test that a hand-broken disk or reference fails. The history's limit (16 `.closed` records) is reached by a sequence of its own, 18 saves in a row, not by the bounded run. Stated limits (in the test's docstring): recovery's flush of a file found at pre is rarely drawn, and a rollback that fails too cannot happen with one fault per job; the per-effect suites cover both.

### 8.3 The TLA+ models (`formal/tla/engine-jobs/`, `formal/tla/mirror-publish/`)

Two models, both durability only (EP-19), each run by its `run_all.sh` over the shared runner `formal/tla/run_model.sh`. The second, `formal/tla/mirror-publish/MirrorPublish.tla` (S0085), checks the mirror's generation publish (`design/specs/mirror/publish.md` §10): `ReadersSeeCompleteGeneration` and `SnapshotIsSomeCommittedState`, with its own `MAPPING.md` (spec ↔ model ↔ code, both ways), a seeded mutant per property and vacuity witnesses; its code is S0087's (BL-0113), and its traces are replayed through it since S0091 (BL-0210). The rest of this section is the engine-jobs model.


One model checks the durable core of the engine-jobs design: `formal/tla/engine-jobs/EngineJobs.tla`, built from `design/specs/engine-jobs.md` §13 and the code as built (S0072), with `MAPPING.md` (spec section or property ↔ model action or invariant, both ways), at least one seeded mutant per property and a vacuity witness per branch its base worlds must reach (EP-19). §13 lists its world, actors and properties; they are not repeated here. It checks durability only (ADR-0068 D5): backups, the write-intent journal, the staging name, the swap and exclusive create, the kept-name moves, read-back, rollback, recovery, Keep, create and copy, under engine and app crashes, power loss, I/O errors and an outside editor writing at any moment. The queue, Cancel, the switch, boot, quit and update are checked by their tables and stateful tests.

- **Who runs what.** `run_all.sh --tier S` (the small configurations, every mutant and witness, about a minute) is what an agent or the manual T1 run may run. The medium and large tiers run on the owner's machine only, as a plain script outside any agent session (`HOW_TO_RUN.md`), beside the slice and never before it (PROCESS.md §3). `scripts/tests/test_tla_engine_jobs.py` keeps the model's names in step with §13 at every full push.
- **It replaces the planned `formal/tla/WriteProtocol.tla`** (S0047; never built). That plan modelled writers queued per ledger root with lock time limits, `RECOVERING` on the next open and a legacy app v0.4 waited for; the converged design has none of these (one engine job at a time, ADR-0064; no engine job has a time limit; every unfinished save recovered before any workspace opens, ADR-0063; a held legacy lock only refuses, ADR-0062). Everything else it planned is in §13's model, except the mirror's generation publish (pointer swap, reader pinning, GC, the stale-WAL rule; `ReadersSeeCompleteGeneration`, `SnapshotIsSomeCommittedState`): it stays in formal scope and has its own model since S0085 (`formal/tla/mirror-publish/`), which checks only those two properties (EP-19; BL-0113; owner: "I agree with both recommendations, including that EP-19 keeps requiring a formal model for the mirror publish", 2026-10-27). Its code is replayed against it (S0091), and the Hypothesis sequence model (§8.2) checks the published generation across sequences of jobs.
- **Code mapping.** Each engine action of the model names the code function that carries it out, which carries a no-op `@tla_action("…")` marker (`ledger_engine.tla.tla_action`); a test parses the model's `Next` relation and the markers and fails on an action with no function or a marker that names no action (`backend/tests/architecture/test_tla_mapping.py`, S0053, reading `engine/src` from the source); its `PLANNED` list names, for each engine action not built yet, the backlog row that builds it (registering a created workspace, BL-0102), and a stale row fails. The check sees which actions are marked, not whether the marked code does what the action does: **the conformance replays** (the save's, S0064, S0072; the create's and the copy's, S0084; recover-all's, S0091) do, by behaviour. `formal/tla/engine-jobs/gen_traces.py` walks small save, create, copy and recover worlds of the model (create and copy since S0084, recover since S0091; each job's actions only in the worlds that name it, so the other worlds' traces stay as they were) with TLC's simulate mode (fixed seed; the actions replayed elsewhere or later left out) into a committed corpus (`traces/corpus.json`, with the model's, the worlds' and the generator's hashes, so a changed model fails the test until the corpus is regenerated); `engine/tests/ledger/test_save_conformance.py` replays the corpus's saves through `ledger_engine.ledger.save.run` over the in-memory file system, the model's files and records projected onto it, and compares the fake with the model at each step the code reaches (files, record, temps and staging files, restore temps, kept copies, backup) and the answer with what the model told. A step counts as walked only when the code carried it out at one of its hooks, the syncs may never be passed, every branch of `BRANCHES` must be walked (the kept-name moves and the untouched created path among them), and each comparison has a self-test; since S0072 no save step stops the replay. `engine/tests/ledger/test_create_conformance.py` (S0084) replays the corpus's create and copy worlds through `ledger_engine.ledger.create.run` and `copy.run` the same way: at each hook the create's target is compared with the model's, what a power loss may leave at each name included, and the copy's refusal, its writes (only in its target) and its answer with the model's. `engine/tests/ledger/test_recover_conformance.py` (S0091) replays the recover worlds through `ledger_engine.ledger.recover_all.list_journals`, `restore.recover_journal` and `recover_all.keep`, playing the sidecar's order (`formal/tla/engine-jobs/MAPPING.md` §7). The mirror-publish model has its own corpus and replay (S0091: `formal/tla/mirror-publish/gen_traces.py`, `engine/tests/mirror/test_publish_conformance.py`, through `ledger_engine.ledger.rebuild.run`; its `MAPPING.md` §5). User, OS and outside-editor actions need no code function. The check reads every group of `Next` whole (blank lines and comments included) and fails on a group it does not classify, and on a disjunct it cannot read, rather than dropping it.
- **Not modelled** (§13): Beancount semantics (the corpus and the Hypothesis model), digests beyond equal or not, and OS rename atomicity beyond the stated swap and exclusive-create primitives. The swap is assumed: the best-effort mode on a volume without it (engine-jobs §6.8, ADR-0068 D2) is outside the model, checked by the fake's sweeps in both no-swap modes, by the share sweeps (`engine/tests/ledger/test_share_saves.py`: a Windows network share, whose folder flush the server refuses and the save counts as done, S0136) and on real volumes.

Toolchain: TLA+ tools `tla2tools.jar` **1.7.4** (latest stable; 1.8.0 was still a pre-release on 2026-10-24), Java 21 (Temurin LTS), pinned by checksum in `formal/tla/tools.lock`.

---

## 9. Key data flows

### 9.1 Read (dashboards, lists, balances)
1. The view's query composable calls `GET /api/w/{ws}/…`, with the key from `keys.gen.ts` and `signal`.
2. `api` resolves `{ws}` in the caller's registry to a `WorkspaceContainer`. An unknown key returns `WORKSPACE_UNKNOWN`; a registered workspace that is not the open one returns `WORKSPACE_NOT_OPEN` (ADR-0063; INV-28). The open workspace is always ready (S0205, ADR-0015 amendment).
3. The use case pins the generation `current.db` names once and reads through `mirror.reader`, or `QueryRunner` for user SQL, on a worker thread, where the answer is also encoded. **No ledger load** (INV-10, ADR-0011). After the read the route asks the gate again: an answer whose open has ended is refused (S0204).
4. The envelope carries `meta.ledger_version` of the pinned generation. When a response shows a newer version, the client invalidates `['ws', ws, 'ledger']` once.
5. The focus-time version check (`GET …/ops/workspace.version`, the operation `workspace.version` since S0228; ADR-0037; built S0205) catches edits made in Fava or an editor: a waited-for `rebuild` from the published generation's stamp, whose fresh shortcut is the engine's freshness check (ADR-0054). A stale generation is rebuilt and published while reads continue from the previous one; the workspace's state does not change (no `WARMING`), and a save meanwhile is refused by the engine's own gate while the generation is stale (publish.md §7; ADR-0015, ADR-0064).

```mermaid
flowchart TB
  view["View's query composable"] --> api["GET /api/w/ws/…"]
  api --> ws{"Workspace known and open?"}
  ws -- "no" --> err["WORKSPACE_UNKNOWN or WORKSPACE_NOT_OPEN"]
  ws -- "yes" --> read["one pin; mirror.reader or QueryRunner on a worker thread; no ledger load"]
  read --> again{"Same open still served?"}
  again -- "no" --> refused["the gate's refusal, or MIRROR_UNAVAILABLE"]
  again -- "yes" --> env["Envelope with meta.ledger_version, encoded on the worker thread"]
  env -- "newer version" --> inv["Client invalidates the ledger keys once"]
  focus["Focus-time version check: a waited-for rebuild"] -- "stale mirror" --> warm["old generation read meanwhile; new generation published"]
  warm -- "newer version" --> inv
```

### 9.2 Write (the write-safety contract with the overlay load)
1. `POST …/<capability>:preview` (the route comes with the first mutator, BL-0268) → `app.workspaces.writes.submit_preview(services, target, generation, mutator, request)`: the mutator by its intent-table id, its request an untyped JSON object (`PreviewParams.request` in `ledger_engine.protocol.messages`; each producer reads its own), queued as the engine's `preview` job (`app.platform.engine_jobs.preview`).
2. **Plan (pure, in the engine):** `ledger_engine.ledger.preview` reads every ledger file the published generation's fingerprint names into one `Snapshot`, each at the bytes that generation hashed (else `moved`), and runs the producer registered for the mutator in `preview.PRODUCERS` (keyed by intent-table id; S0235 registered the first, `txn.add`, `ledger.core.txn_add`; any other mutator is refused `unknown_mutator`), which returns an `EditPlan {edits, intent: IntendedChange}` over that snapshot. The producers live in the engine, beside the contract, since only the engine parses Beancount (ADR-0054); the sidecar's slices send only the request. A transaction edit merges the request against the parsed source entry and never takes a router-built `Transaction` (ADR-0009). Finding the target by `(TransactionId, entry_hash)` through a fresh mirror, refusing on a mismatch (ADR-0026), is BL-0059's resolver (M5), not built; where it runs is that row's brief. The edit primitives built are `Insert`, `Replace`, `Delete` and `ReplaceToken` (`ledger.core.source_edit`); the intent table's `option_line`, `new_file` and `replace_file` are not (BL-0312), and the preview cannot plan a file create. A metadata line added, removed or changed is a `Replace` of its entry whose text the producer splices from the entry's own bytes, never re-printed (ADR-0009 amendment of 2026-11-28).
3. **`ledger.contract.prepare`** (built in S0116, served as the engine's `preview` op; `ledger/preview.py` around it): `apply_edits` (pure, bottom-up, span hashes checked) → step 1 parse of old and new text of each edited file (a parser error the new text adds refuses) → step 2 semantic diff of old vs new parser output (`ledger/core/semantic_diff.py`: options unchanged, each target the intended entry, the plan's edits the intent's, the untargeted entries identical and in order with exactly the intended new ones among them, by canonical key, `ledger/core/entry_keys.py`) → step 2b outside-span identity (the old text with each planned span replaced by the plan's own text for it, byte for byte) → step 3 **overlay load** `overlay.load(root, overlay=candidates, policy)` as an engine job (ADR-0064) → error keys compared with the baseline, the `ledger_errors` of the published mirror generation the plan was made on (`mirror.publish.read_baseline`; the job refuses `stale` when that generation is not fresh, not this ledger's or another build's): the new ones are the preview's list (ADR-0067: the user may save anyway; no error class refuses), each with the account and date of the entry it names; from the same load, the plan's effect (protocol v3, S0235, `ledger/core/effect.py`): `net_effect`, every balance's change over the whole ledger (the candidate's postings summed minus the generation's `m_postings`, exact or refused), and `entries`, the transactions it adds, removes and changes (protocol v6, S0268: a removed or changed entry's values before from the generation's `m_postings` rows of its key digest at its place, `SqliteStore.booked`; exact or null). Every step fails closed (INV-22). The result is `Prepared` (texts, hashes, splices, the plan's fingerprint `ledger_set.as_before` of the load's, new error keys, the effect) or `Refused` (naming the step: steps 1-2b, a load that cannot run, a fault). The `WritePlan` (texts, hashes, fingerprint, new error keys; never entries) goes into the `PlanStore`, and the preview returns (the sidecar's part, built in S0117: `app.platform.engine_jobs.preview`, `app.workspaces.writes.submit_preview`; a `moved` answer is tried again in a fresh engine, at most 3 tries, then `LEDGER_CHANGING`; `stale` is `WORKSPACE_NOT_READY {WARMING}`, and the caller plans again on the new generation).
4. **Confirm:** `POST …/plans/{id}:confirm {preview_hash, acks}` (the route comes with the first mutator, BL-0268; since S0205 the gate never answers `WORKSPACE_NOT_READY`, so a confirm resent after its plan's own landed save reaches the plan store's fate and is never told "preview it again", which would invite a second write (engine-jobs §11); the use case `app.workspaces.writes.submit_confirm` is built, S0117: the plan found in this workspace for this root, else `PLAN_ALREADY_CONFIRMED` when this session confirmed it (S0117 round 1), `PLAN_UNKNOWN` for an id this run never knew (S0117 round 3) or `PLAN_EXPIRED`; its hash, else `PREVIEW_STALE`; its own texts and names, `ENCRYPTED_FILE_NOT_EDITABLE` or `WRITE_REFUSED_CHECK_FAILED`; the promotion guard, step 6; the acknowledgements exactly the new error keys, else `ACK_REQUIRED {error_keys}` (`ACK_UNEXPECTED` when none is listed); then, inside the save's job, the plan taken (used once; a second confirm `PLAN_ALREADY_CONFIRMED`) and the published generation equal to the plan's, else `PREVIEW_STALE`; an unpromoted mutator's save request carries the test copy's folder as its mark recorded it (real path and identity, S0117 round 2) as `confine`, never resolved by the sidecar; the engine's writer, after the gate, refuses unless the folder at that path, with no link in it or above it, has that identity, and then reaches every file from the folder's handle one name at a time, following no link (S0117 round 3): `CHANGE_NOT_SAVED {outside_folder | link_in_copy | copy_folder_moved | copy_folder_missing}`, nothing written) → the engine job queue (ADR-0064; the save's steps and Cancel: `design/specs/engine-jobs.md` §6) → `writer.commit`:
   1. a change to an encrypted file name (`.gpg`, `.asc`) is refused before anything else (ADR-0059; spec §6.1 step 0); an `.open` journal of this workspace refuses with `WRITES_PAUSED {earlier_unfinished}` (S0100); nothing else on disk gates a save (spec §6.1 step 1);
   2. *(removed, ADR-0068 D3 and D4; S0071)* no legacy lock and no per-file lock: the engine lock is the guard, and the engine's save op refuses without it;
   3. the gate: full extended fingerprint equal to the plan's (on mismatch, `LEDGER_EXTERNALLY_CHANGED` and re-plan, re-resolving every `TransactionId` through a fresh mirror, never through cached positions, ADR-0026), the published mirror's equal too (else `WORKSPACE_NOT_READY {WARMING}`, and the job queues the background rebuild, as a preview's `stale/not_fresh` with a stamp of this ledger does: S0118, BL-0255), and no `.open` journal (else `WRITES_PAUSED {earlier_unfinished}`) for this workspace, re-read from disk;
   4. *(removed, ADR-0068 D1; S0070)* no load and no re-check inside the save: the preview's load (step 3 above) was made on the plan's fingerprint, which the gate has just checked;
   5. the commit point: one table step lets the save go on or ends it for a pending Cancel; after it the save is not cancelled (ADR-0064 decision 3);
   6. backups written and synced, and their directory synced; then the write-intent journal, naming every file the commit replaces or creates by its canonical path and `path_key`, resolved now, is written as `.part`, synced, renamed `.open`, and its directory synced, so an `.open` journal is never torn; the steps below write exactly those paths (ADR-0012 amendment, ADR-0063);
   7. per file, children first and the root last: temp written and synced, then **replace by atomic swap**, or an **exclusive create** for a file the save creates (it fails if a file appeared); on a volume without the swap, best effort: a plain rename, with the backup and the read-back kept, and a check of the file's entry only, so another program's write into the file at any time from its backup's read to its rename is lost (spec §6.8 "Limit (no swap)", §15; ADR-0068 D2, S0071, its note of 2026-11-27); every swap hashes the displaced file against the planned pre-hash (ADR-0013); a symlinked file is written at its real path, file mode preserved; the directory synced, except on a Windows network share, whose server refuses a folder's flush: there that one refusal of a ledger folder's sync counts as done, so "saved" means the file server accepted every rename (spec §6.8 "On a network share", ADR-0068 amendment of 2026-11-20, S0136). Every other sync is `durable_sync` (`F_FULLFSYNC` on macOS; spec §6.2);
   8. read-back byte equality, then our temps removed. **Any failure after the first replace (a read-back mismatch included) rolls back in-process from the journal**; if the rollback fails, the journal stays `.open`, this workspace's later saves are refused with `WRITES_PAUSED {earlier_unfinished}` and its open and rebuild with `{unfinished_save}`, and the user is offered **Reopen**, which recovers it; the workspace does not enter `RECOVERING` (ADR-0012 amendment of 2026-10-27, ADR-0064);
   9. close the journal: `.open` renamed `.closed` and the directory synced. **"Saved" is reported once the close is durable**, never before;
   10. end the engine and queue a background rebuild of the mirror with Beancount's real loader (ADR-0068 D1, S0070; it publishes the mirror, S0087); a failed rebuild leaves the save saved. The response is to carry the old→new `TransactionId` map (ADR-0026; not built: BL-0059, M5, with the first mutator that addresses an entry by its id); the undo journal stores canonical entry text, not ids (ADR-0026).
5. Right after "saved": the rebuild of step 4.10 runs as background work; it publishes a new mirror generation (`design/specs/mirror/publish.md` §4, S0087), and the screens show "Checking…" until it ends (BL-0211), then Beancount's own result and errors. Nothing compares the result with a prediction (ADR-0068 D1; `app.platform.engine_jobs.save.submit_save` queues it, `app.platform.engine_jobs.rebuild` runs it, at most 3 tries in a fresh engine each, sent uncounted so its engine's death is no stop toward the restart bound). It gates no save; the next save's gate reads the generation it published (publish.md §7).
6. Every step fails closed. An unpromoted mutator refuses to run on a ledger that isn't a copy (`UNPROMOTED_MUTATOR_ON_REAL_LEDGER`, ADR-0014; built in S0117 as `app.workspaces.writes.promotion_refusal`: `txn.add` and `data.undo` are promoted since S0281 (W2e, the owner's one line), and no workspace carries the test-copy mark before CAP-WS-TEST-COPY (M3), so every confirm of any other mutator is refused; the half that needs the registry is BL-0267; the engine's writer also checks a test copy's save against the folder's recorded path and identity after the gate, engine-jobs §6.1 "A confined save", S0117 rounds 1 and 2).

```mermaid
flowchart TB
  preview["Preview: plan, apply edits, diff, overlay load"] --> plan["WritePlan in the PlanStore"]
  plan --> confirm["Confirm: a save job in the engine queue"]
  confirm --> pre["An .open journal refuses"]
  pre --> gate{"Gate: fingerprint and mirror as planned"}
  gate -- "refused or moved" --> refused["Refused, nothing written"]
  gate --> commit["Commit point"]
  commit --> durable["Backups, journal .open, swaps (best effort without the swap), read-back"]
  durable -- "failure" --> rollback["Rollback from the journal"]
  durable --> closed["Journal .closed: saved"]
  closed --> rebuild["Background rebuild with Beancount's loader: the screens"]
```

### 9.3 Import → reconcile → commit
1. Upload the file (or paste, or an email fetch) → `importing.usecases.start_session`.
2. The adapter registry sniffs or uses the declared rule: tabular / OFX / email / LLM-reader / CAS / positions export. Each adapter is pure `bytes → Statement`.
3. Normalize (L3 parsers, written scale kept, every row bucketed, INV-14) → resolve the anchor account (`account_number`/`ofx-bank-id` on the `open` directive; ADR-0027, ADR-0026) → statement arithmetic (opening + Σ = closing validates the parse).
4. Match against the anchor account's mirror postings, whatever created them: versioned idempotency key, date window, references, one-to-one assignment → outcomes duplicate / transfer-counterpart / settle-pending → reconcile report (matched / missing / ledger-only / amount differs / residual, ADR-0028).
5. Suggest categories for open slots only (L4-01), with a batch-predicted, cached model.
6. The session is persisted to `local/<key>/import-sessions/`. Review edits patch the session.
7. Commit → re-match against the current `ledger_version` (idempotent, INV-14) → domain builders, which write entry meta only from the ADR-0026 contract (`import-key` on every anchor posting, plus `txn-date`/`original`/`statement-amount`/`memo` when they apply; never client-supplied meta) → insert edits (plus a `balance` assertion dated closing + 1, under the auto-accept conditions of ADR-0028) → the §9.2 contract → the session is deleted.

The investment "one upload, one confirm" sync is the same pipeline, run with the holdings matcher (ADR-0032).

### 9.4 Recipe run
1. `POST /api/w/{ws}/recipes:run {recipe | ref, widget?, params}` → the strict validator returns located issues (L5-03) → the step DAG is planned (pure).
2. Each step is looked up in the memo, keyed on `ledger_version` + transitive input hash. Missing steps execute:
   - `ledger` measures (kernel + mirror);
   - `sql` (QueryRunner: hardened, with `dsum`, `price_asof` and the in-memory `steps` schema);
   - compute functions and transforms (registries, pure);
   - `bql` (one transient load per run, an engine job (ADR-0064); statements allowlisted).
3. The viz-input adapters shape the result in decimal. The response returns frames with column metadata (ADR-0029). The run checks for cancellation between steps.

### 9.5 AI proposal
1. `POST /api/w/{ws}/chat` (AI SDK v7 stream) → `ai.usecases.chat_stream`. The capability profile picks a small tool set; `list_capabilities` / `load_guide` expand it (ADR-0033).
2. Read capabilities call use cases and return data. Content from attachments, emails and payees is `UntrustedText` (marked). Since ADR-0076 (owner, 2026-12-12) reading it no longer stops an apply: an AI change is applied by naming its plan and reviewed afterwards in Activity.
3. A write capability calls the slice's `preview_*`, which creates a plan in the `PlanStore` bound to (ws, conversation, preview hash). The stream emits a `data-proposal` part, and the card shows the diff.
4. The user confirms → `POST …/plans/{id}:confirm` (**not** through the chat message array, which the client controls): the preview is recomputed, the hash compared, the plan used once, and the server's stored change committed (ADR-0033). An undo plan is offered.

### 9.6 Workspace open / switch
Per review:23 §3.3 and ADR-0063 (one open workspace at a time), driven by the switch machine (§7). The jobs, their order and the waits of step 3 are the engine-jobs spec's.
**As built (S0179):** the user container's open-workspace record (`app.workspaces.open_record`, its shell `open_workspace.OpenWorkspace`) holds steps 3-5's order: it records an open only after a recover-all that began after the last close has ended and does not block that workspace, and accepts a recover-all only while no workspace is open or closing; it is the API's workspace gate. The boot hands it its recover-all. **The quiesce of step 3 (S0187):** the record's `SwitchStarted` tells the queue, whose table refuses A's new jobs, drops and ends what loses nothing and keeps confirmed saves; `EngineJobs.wait_quiet` says when A may close (engine-jobs §9.1, "Built (S0187)"). **The switch (S0188):** steps 2-6 below are built server-side (`app.api.switch`, `app.boot.switching.Switcher` over the table `app.workspaces.switch`): step 2 also refuses, with Stay and Retry, a target the latest recover-all left blocked; step 3's close is fed only on the switch's own quiet, checked again in the step that closes; step 5 is the boot's open path; a failure after the close offers Retry and Back, each recovering first. The screens wait for the owner's mock-up (ADR-0071).
1. The leave guard runs; pending mutations settle.
2. `POST /api/workspaces/{B}/open` → a cheap probe → `assess_workspace` (pure, read-only). A phase that needs the user is shown with Stay; A stays open and nothing is recorded (INV-29). A journal of B's own (by registry key or lineage id) makes B report `RECOVERING` when it looks recoverable read-only, which needs no answer, and `RECOVERY_BLOCKED` with Stay when it does not; a journal of another workspace never blocks B, even one naming a file B shares (INV-32, a stated limit), and step 5 recovers it anyway.
3. A is quiesced: new requests naming A get `WORKSPACE_NOT_OPEN`; reads, previews, rebuilds and queued background jobs end; a confirmed save and a running recovery finish; a queued rebuild is dropped (the next open builds the mirror from the disk; ADR-0068 D1). The UI shows "Just a moment… switching workspaces." Stay cancels until A has shut.
4. A closes: its container, caches and handles are released (INV-31); its folder is not written (INV-30).
5. While no workspace is open, every write journal in `local/` is recovered, whichever workspace it belongs to (ADR-0063 decision 2, ADR-0012 amendment), with a one-line notice naming the workspace; one that cannot be recovered stays. Then B opens: `assess_workspace` again on the recovered files (`RECOVERY_BLOCKED` if a remaining journal is B's own, by registry key or lineage id, or cannot be read; the screen offers Retry, Stay or Back, and "Keep the files as they are now", which drops the journal and writes nothing to the ledger files) → the fingerprint check rebuilds the mirror if a file changed (ADR-0015) → on `READY` only, the registry records the open (INV-29; no open reaches `WARMING` since S0205, ADR-0015 amendment of 2026-12-01). Opening never writes the folder except by recovery (INV-30). A failure here offers Back to A.
6. The frontend navigates to `/w/B/…`. Nothing needs invalidating, because the keys change. Another tab still on `/w/A/…` gets `WORKSPACE_NOT_OPEN` on its next request and offers to switch back.

### 9.7 Boot and upgrade
**As built (S0173):** the order is `app.boot.sequence`'s docstring: app folder, log, the services that need no setup decision, the scheduler's start with the boot's `recover_all`, the bind and handshake; then the boot's thread assesses the workspace `--workspace` names, read-only, once recover-all has ended (`app.boot.core.boot_end`), and `GET /api/boot` reports it. A missing folder or ledger is `LEDGER_UNAVAILABLE`, never created (INV-29, L10.M-1). The instance lock is built (S0176): first after the app folder, before the log (§2.0). The boot's open is built (S0184): the target is `--workspace`, else the registry's last opened workspace; an `Openable` target is opened in the boot's window (`app.boot.opening`: the engine's `identify`, the app's folders kept apart by identity, the open job with the registry key for its `path_key` after a block check by that key, the open-workspace record, then "last opened"), and the window ends with the boot; the undone notices ride on every end. Retry is BL-0333. A workspace registry this app may not write ends the boot in the app's own phase, with no workspace assessed, and logs `boot.registry_refused {phase, reason}` at the start (S0183).
1. The shell spawns the sidecar with the roots and port 0 → handshake → `boot.assess_app(probe)`.
2. Every write journal in `local/` is recovered before any workspace opens (ADR-0012 and its amendment, ADR-0063; the inner write journal first, then the lifecycle run record). App-level artifacts migrate eagerly (lossless steps automatically, with undo; gate-class steps with consent, ADR-0019).
3. `GET /api/boot` answers with the phase. The last workspace is assessed lazily.
4. A newer app state or a newer workspace is refused, with "restore backup of run X" (ADR-0019, INV-17).
5. **Version-independent restore format**: `runs/<id>/RESTORE.json` + plain file copies, frozen so any later version can restore it; test "install N, upgrade to N+1, reinstall N, restore". A save that upgrades a file's format writes a pinned backup.

### 9.8 Update
1. The updater machine checks the signed GitHub Releases manifest (stable channel; the beta channel is deferred to after v0.4.0, owner, 2026-10-24; ADR-0043).
2. Download and signature verification → `POST /api/app/quiesce` (refuses new writes, lets a running save finish; Quit anyway there is an ordinary quit: the app quits **without installing**, the next start recovers what the journal names, and the update is offered again; engine-jobs spec §9.3) → install → relaunch. **Install never proceeds while a write journal is open**: an in-session `.open` journal (a failed rollback or an engine death) does not finish by waiting, so the update is refused at once with "Finzytrack has an unfinished change to undo first." and **Reopen** (which recovers it), never a wait without an exit; a blocking journal of another workspace refuses it the same way, with that journal's Retry and "Keep the files as they are now" (INV-32). A `.closed` record does not stop the install (it is the save's last state; nothing is owed after a save, ADR-0067, ADR-0068 D1).
3. The new version boots through §9.7. **An update never runs migrations silently** (ADR-0007). Rollback means installing the previous version and using "restore pre-upgrade backup"; nothing downgrades automatically.

---

### 9.9 Tool-state writes
Saves of rules, dashboards, themes and settings carry an expected content hash (from the read the editor started from), checked under a per-file lock, then written by atomic replace with a backup. A mismatch returns a conflict, which the edit buffer's `conflict` state shows.

---

## 10. Stack and toolchain pins

**Rule (EP-24):** exact pins in lockfiles; a release must be **at least 14 days old** when adopted; upgrades are their own slices. The tools enforce the age rule themselves:
- `uv` with `[tool.uv] exclude-newer = "14 days"` (uv accepts friendly durations, per its settings reference, checked 2026-10-24);
- pnpm with `minimumReleaseAge: 20160` (minutes) in `pnpm-workspace.yaml`;
- Cargo has no such setting: `scripts/check_cargo_age.py` checks every `Cargo.lock` entry against the commit that adopted it, with the publish dates in `shell/src-tauri/Cargo.lock.dates` (S0013).

The versions below are the newest stable releases published on or before **2026-10-10**, checked against PyPI, npm, crates.io, python.org, nodejs.org and endoflife.date on 2026-10-24. The lockfiles decide transitive versions.

**Runtimes and tools**

| Item | Pin | Why |
|---|---|---|
| Python | **3.13.16** (2026-09-30); 3.14 **after v0.4.0** | Kept on 3.13 through v0.4.0 (ADR-0004 and its amendment of 2026-12-03: one runtime change at a time). The legacy oracle runs Beancount 3.2.0 on 3.13; v0.4 runs 3.2.3, whose default behaviour is 3.2.0's (S0213). 3.15.0 came out 2026-10-09, too new. Move to 3.14 in the first slice after v0.4.0 (ADR-0004) |
| Package manager (Python) | **uv 0.13.0** | lock, venvs, Python install, `exclude-newer`; build backend `uv_build` 0.13.0 (S0006) |
| Node.js | **24.21.0 LTS "Krypton"** (2026-09-07) | Node 26 is not LTS yet (26.11.1 on 2026-10-07; LTS expected late October) |
| Package manager (JS) | **pnpm 12.12.0** | strict `node_modules` (no phantom dependencies, which helps the boundary rules); `minimumReleaseAge`. Legacy used npm |
| Rust | **1.99.0** (2026-10-01), via `rust-toolchain.toml` | Tauri 2.12 |
| Tauri | **tauri 2.12.3, tauri-build 2.7.2, @tauri-apps/cli 2.12.2, @tauri-apps/api 2.12.3** | ADR-0007 (3.0 is alpha, excluded) |
| Tauri plugins | dialog 2.8.2, opener 2.7.1, updater 2.13.3, single-instance 2.5.5 (crate; added in S0176), process 2.4.0, shell 2.5.0 (sidecar spawn, Rust side only), log 2.10.1 | crates and JS packages at matching versions |
| Java (TLC) | Temurin 21 LTS | TLA+ tools 1.7.4 |
| python-build-standalone | **release 20261009** (CPython 3.13.16, `install_only_stripped`; hashes in `shell/sidecar/pbs.lock.json`) | the packaged runtime of both Python processes (ADR-0056, replacing PyInstaller) |

**Backend libraries** (two environments, ADR-0054: `engine/uv.lock` for the ledger engine, `backend/uv.lock` for the main sidecar; each library joins its environment with the slice that first imports it)

| Library | Pin | Notes |
|---|---|---|
| beancount | **3.2.3** (ADR-0004, amended 2026-12-03, S0213; the legacy app keeps 3.2.0) | engine only; wrapped by `ledger.beancount_port`; its dependencies click 8.5.0, python-dateutil 2.9.0.post0, regex 2026.9.29, six 1.17.0, as in `scripts/oracle` |
| beanquery | 0.2.0 | engine only (since S0037); BQL steps, statement allowlist (L11-07). Its dependency TatSu-LTS 5.16.0 (via the lock; click and python-dateutil as for Beancount) is on the engine's reviewed licence list pending legal advice, by the owner's decision (ADR-0054 amendment 2026-10-26, BL-0085); its required acknowledgment is in `THIRD_PARTY_NOTICES` |
| fastapi | 0.143.0 | Starlette is resolved by the lock |
| uvicorn | 0.54.0 | since S0048: plain h11 and asyncio (no `[standard]` extras: no uvloop, httptools, websockets or watchfiles); its h11 0.16.0 and click 8.5.0 join the sidecar's runtime closure |
| pydantic | 2.14.0 | edges only (EP-06); in the engine since S0035, for the protocol's message models (pydantic-core 2.50.0 via the lock; a direct pin of the sidecar since S0232, whose encoders call its `to_json` on slices of a large answer, BL-0384) |
| pydantic-ai-slim[openai,anthropic] | 2.55.0 | Vercel adapter `sdk_version=7`; requires pydantic ≥2.12, anthropic ≥1.12.1, openai ≥3.26 |
| anthropic | 1.13.0 | **2.3.0 is the latest but under 14 days old**; the lock checks compatibility with pydantic-ai |
| openai | 3.27.0 | |
| anyio | 4.15.1 | `to_thread` |
| mcp-types | 2.3.0 | since S0232: the MCP protocol's revisions (`mcp_types.version`); the full `mcp` SDK is not used (shared-layer §4.1: its dependencies) |
| portalocker | **3.2.0 (pinned on purpose; 4.4.0 exists)** | ADR-0005, ADR-0062: detecting a held legacy lock needs the same lock primitive and byte range as the legacy apps, which pin 3.2.0. Upgrading needs an ADR and INV-26's detection test |
| structlog | 26.1.0 | EP-15 |
| uuid-utils | 0.17.1 | uuid7 ids (the 1.x line is under 14 days old); since S0048, the request ids (`app.platform.adapters.ids.Uuid7Ids`) |
| python-dateutil | 2.9.0.post0 | 3.0.0 is under 14 days old |
| tzdata | 2026.5 | Windows `zoneinfo`; a test dependency (the `dev` group, `sys_platform == 'win32'`) until product code names a zone: the sidecar's "today" reads the machine's zone through the C runtime (S0131) |
| casparser | 1.4.1 | CAS adapter (ports) |
| ofxtools | 1.0.1 | OFX parsing moves to the backend (ADR-0027); 1.1.x is under 14 days old |
| openpyxl / xlrd | 3.1.5 / 2.0.2 | tabular reader (XLS semantics characterized first, review:12 M5); openpyxl since S0296 as a **test** dependency only (it writes the fixtures; the reader reads XLSX's parts itself, fix round 1); xlrd since S0332 (the old binary .xls; BL-0512), on the main sidecar's reviewed list pending legal advice (`[backend.reviewed]` in `licences.allow.toml`, David Giffin's acknowledgment in `THIRD_PARTY_NOTICES`; owner, 2026-12-12: "Bundle xlrd, ask lawyer (Recommended)"; the question is in BL-0085; fallback the reader's own BIFF8 cell reader, BL-0635, owner, 2026-12-14), given only the bare record stream (its own compound-file reader never runs); xlwt 1.3.0 a **test** dependency (it writes the .xls fixtures) |
| defusedxml | 0.7.1 | since S0296: every XLSX part is parsed with its `iterparse`, no DTD allowed (A-import T9) |
| pdfplumber | 0.11.10 | LLM-reader text extraction |
| scikit-learn | 1.9.1 | categorizer (with numpy 2.5.x and scipy 1.18.1 via the lock) |
| rapidfuzz | 3.14.6 | matcher text similarity |
| ruamel.yaml | 0.19.1 | round-trip YAML for settings and rules |
| jsonschema | 4.26.0 | recipe-schema validation, if the validator keeps a JSON-Schema stage; a dev dependency of both environments since S0035 (protocol contract tests) |
| httpx | 0.28.1 | Http port |

**Backend dev and verification tools**

| Tool | Pin | Use |
|---|---|---|
| pyright | 1.1.414 | **the single type gate, in strict mode** (ADR-0050: `LiteralString` support and speed), run once per target platform with `--pythonplatform` (`scripts/pyright_platforms.py`: macOS and Linux, S0113; Windows since S0127, BL-0260), the pinned config unchanged, the wheel's bundled pyright with no network request (S0178: `PYRIGHT_PYTHON_IGNORE_WARNINGS=1` skips the wrapper's pypi.org version question). mypy is not run |
| ruff | 0.17.0 | format + lint, incl. `TID251` banned APIs, `DTZ`, `BLE`, `S`, `TRY` |
| import-linter | 2.15 | §2.4 contracts |
| pytest | 9.1.1 | with pytest-xdist 3.8.0 (also in the engine's dev group since S0172, BL-0317) and coverage 7.16.2 |
| hypothesis | 6.168.4 | properties + `RuleBasedStateMachine`; also in the engine's dev group (S0051) |
| syrupy | 6.1.1 | golden snapshots (subject to the golden change rule in `PROCESS.md`) |
| mutmut | 3.8.0 | T2 mutation testing |
| deptry | 0.25.1 | unused or undeclared dependencies |
| detect-secrets | 1.5.0 | part of the T0 privacy scanner (rule `secret-entropy`), in its own pinned environment `scripts/secrets-scan/` (S0016) |
| oasdiff (Go binary) | pinned by checksum | API breaking-change check |

**Frontend libraries — Vue 3 (ADR-0053).** The pin of an installed library is the exact version in `frontend/package.json` and `frontend/pnpm-lock.yaml`. A library not installed yet is **pinned when first used**, under the dependency policy (ADR-0050 item 12: an exact pin, at least 14 days old); its candidate is the newest stable release published on or before 2026-10-10 (checked on registry.npmjs.org on 2026-10-24), and the slice that installs it checks it again.

| Library | Pin | Notes |
|---|---|---|
| vue | 3.5.43 | ADR-0053; `<script setup>` single-file components |
| vue-router | 5.4.0 (S0175) | SPA routes `/w/:ws/…`; no data loading in routes (ADR-0050 item 10) |
| @tanstack/vue-query | 5.104.1 | ADR-0037 (S0166); its dependency vue-demi's install script is not run (`allowBuilds`), the shipped build already targets Vue 3 |
| @tanstack/vue-table | 9.3.1 | ADR-0035 (v9 for the grid; S0223: the DataTable's column model only, `components/app/table/useColumnModel.ts`); brings `@tanstack/table-core` 9.3.1 and `@tanstack/store` 0.11.2 |
| @tanstack/vue-virtual | 3.13.52 | S0223: the DataTable's virtualization by block; already in the lockfile through reka-ui |
| @tanstack/vue-form | pinned when first used | forms with `useFieldErrors` (the `Field` primitive, ADR-0035) |
| reka-ui | 2.11.0 | vendored shadcn-vue 2.9.0 (style new-york-v4; ADR-0035): the CLI's bytes except the recorded type-gate patches (S0169); the copies also need `cn` 0.5.2 (shadcn's class merging, which replaced clsx + tailwind-merge in the registry), `class-variance-authority` 0.7.1 (Apache-2.0, pending legal advice) and `@vueuse/core` 14.4.0 (the line reka-ui itself resolves, so one copy) |
| tailwindcss + @tailwindcss/vite | 4.3.3 | dev dependencies (build time); the theme is `src/app/theme.css` (S0169), the one source of the look (S0170, ADR-0035 amendment) |
| @lucide/vue | 1.55.0 | ADR-0035; the one icon set (lint refuses `lucide-vue-next` and `@heroicons/*`, S0169) |
| vue-sonner | 2.0.9 | toasts outside inert regions (ADR-0035; S0198, MIT, 2025-10-01); the vendored shadcn-vue toaster over it; vue-sonner never times a toast, and its ids are reused once its item has left the page and two frames more, after the leaving item's own last dismiss (`useToasts.ts`; S0270) |
| xstate / @xstate/graph | 5.33.4 / 3.0.4 (S0264 fix round 1; MIT; @xstate/graph a dev dependency) | §7; `@xstate/vue` not adopted: its `useActorRef` stops the actor when the component unmounts, which would drop a save in flight (S0264); a composable owns the actor with xstate's `createActor` (ADR-0053 amendment of 2026-12-08, EP-17) |
| temporal-polyfill | 1.0.8 (S0227; brings temporal-spec 1.0.1, temporal-utils 1.0.4) | ADR-0023 |
| decimal.js | pinned when first used (candidate 10.6.0) | behind `Money` |
| echarts | pinned when first used (candidate 6.1.0) | behind the own `useECharts` composable (ADR-0050 item 11); ADR-0053 also allows `vue-echarts` (candidate 8.3.2), not adopted |
| markdown-it / dompurify | pinned when first used (candidates 14.3.2 / 3.4.16) | html off + sanitize |
| ai / @ai-sdk/vue | pinned when first used (candidates 7.0.136 / 4.0.136) | AI SDK v7, matched to pydantic-ai `sdk_version=7`; upgraded together (§4.3) |
| openapi-typescript / openapi-fetch | 7.13.0 / 0.17.0 | §4.1; openapi-typescript is a dev dependency (S0046) and declares a peer `typescript ^5`; it runs on 6.0.3 (the generated types are checked by `check_generated.py`); openapi-fetch since S0166 |
| zod | pinned when first used (candidate 4.6.4) | parsing non-API edges only: localStorage, route params, shell messages (EP-06) |

**Frontend dev and verification tools**

| Tool | Pin | Notes |
|---|---|---|
| typescript | **6.0.3** | **TS 7.0.2 is excluded:** typescript-eslint 8.71.1 declares `typescript >=4.8.4 <6.1.0` |
| vue-tsc | 3.3.13 | `vue-tsc --noEmit` is the type gate (`.ts` and `.vue`) |
| vite / @vitejs/plugin-vue | 8.3.4 / 6.0.10 | |
| vitest | 5.0.3 | with happy-dom 20.14.6 and @vue/test-utils 2.5.1; @testing-library/user-event pinned when first used (candidate 14.6.7); no per-test or per-hook time limit (`testTimeout`, `hookTimeout` 0; S0181) |
| eslint | 10.12.0 | + typescript-eslint 8.71.1 (strict type-checked), eslint-plugin-vue 10.11.1 with vue-eslint-parser 10.4.1, eslint-plugin-vuejs-accessibility 2.6.1 (INV-18), eslint-plugin-boundaries 7.2.0 (INV-12), globals 17.13.0 |
| prettier | 3.9.10 | + eslint-config-prettier 10.1.8 (S0032): turns off the ESLint layout rules that fight prettier (8.10.1, 9.1.1, 10.1.6 and 10.1.7 were the compromised releases of 2025-07; never adopt them) |
| @playwright/test / @axe-core/playwright | 1.64.0 / 4.13.0 | Chromium and WebKit (S13 measured in WebKit) |
| knip | 6.41.0 | unused files and exports |
| fast-check | pinned when first used (candidate 4.10.2) | FE property tests (parsers, money, format) |
| jscpd | pinned when first used (candidate 5.4.1) | duplicate detection (also run on Python) |
| @stryker-mutator/core | pinned when first used (candidate 10.0.0) | T2 mutation on `src/domain` |
| json-schema-to-typescript | pinned when first used (candidate 16.0.0) | recipe schema → TS |

**Licence checks (T1) (owner, 2026-10-24; ADR-0042).** A `THIRD_PARTY_NOTICES` file at the repo root is generated from the lockfiles, and T1 fails on a dependency whose licence is not on the allowlist: pip-licenses 5.5.5 (Python), license-checker-rseidelsohn 5.0.1 (JS), `cargo metadata` judged by the same allowlist (Rust; cargo-about 0.9.2 collects the licence texts at bundling; ADR-0042 amendment). Two lists (ADR-0054 decision 5; S0035): the ledger engine is judged by `[engine]` in `licences.allow.toml` (GPL-2.0-compatible licences, plus Beancount's reviewed dependencies `regex` and `python-dateutil`, which warn while pending legal advice); everything else by the shared list. Where pip-licenses reports a trove-classifier name, `[mapping]` gives the reviewed SPDX id for one exact version (BL-0050). For both Python processes the check also reads every licence and notice file each bundled distribution declares or lists, in that venv, and refuses a licence clause that asks for an acknowledgment the notices do not carry (`[acknowledgment]`, S0037) and a package that ships no licence text, unless `[no_licence_text]` names its exact version and where its licence was read. The owner's own code is declared GPL-2.0-or-later; Beancount is GPL-2.0-only, and the bundle question goes to legal advice before v0.4.0.

---

## 11. Repository layout on `next`

```
/
  README.md  LICENSE  CLAUDE.md                 CLAUDE.md = pointers into design/ + a few working rules
  THIRD_PARTY_NOTICES                           generated from the lockfiles; licence check in T1 (§10; ADR-0042)
  design/                                       tracked (ADR-0001): README, PROCESS, INVARIANTS, ENGINEERING.md,
                                                ARCHITECTURE.md (this file), capabilities, decisions/, specs/,
                                                journal/, backlog.md, glossary.md, generated/
  contracts/                                    the cross-package contracts, all committed:
    openapi.json                                  generated (offline export, S0046); never hand-edited
    recipe.schema.json                            SOURCE of the recipe format (moved from frontend/src/types)
    workspace-manifest.schema.json                generated from `ManifestV1` (S0051, `backend/scripts/export_manifest_schema.py`)
    app-manifest.schema.json                      generated from its Pydantic model (with the app manifest)
    error-codes.json                              generated from the registry (also inside openapi.json)
    mirror-ddl.sql                                generated snapshot of the mirror's DDL, from the build's table list (S0050);
                                                  the views' column documentation is design/specs/mirror/surface.md
    engine-protocol.schema.json                   generated from the engine's message models (S0035; §2.0)
  engine/                                       the ledger engine (ADR-0054), its own environment (S0035)
    pyproject.toml  uv.lock  .python-version  pyrightconfig.json  ruff.toml  CLAUDE.md
    src/ledger_engine/…                         §2.2 (the engine's tree)
    typings/beancount/                          local strict stubs for the Beancount surface we use (with beancount_port)
    tests/  protocol, schema and process tests · architecture/ (the environment's boundary checks)
  backend/                                      the main sidecar
    pyproject.toml  uv.lock  .python-version  .importlinter  pyrightconfig.json  ruff.toml
    src/app/…                                   §2.2
    tests/  unit/ (mirrors src) · properties/ · models/ (RuleBasedStateMachine) · contract/ (API,
            error codes, streams) · corpus/ (D1, D2 equivalence) · goldens/ · architecture/ (AST bans,
            globals, route scope, tla mapping) · platform/ (incl. the engine client against the real
            engine and the protocol contract test, S0035)
    scripts/                                    backend-internal tools (cwd = backend/): export_openapi.py,
                                                gen_demo.py (writes the demo ledger or a 5k/54k corpus into an
                                                output folder with generated-for.json; anchor from --anchor or
                                                SOURCE_DATE_EPOCH, never the clock; S0027)
  frontend/
    package.json  pnpm-lock.yaml  pnpm-workspace.yaml  tsconfig.json  eslint.config.js  vite.config.ts
    playwright.config.ts  knip.json  .prettierrc.json                (S0009)
    src/…                                       §3.1 (*.vue and *.ts)
    tests/  unit/ · machines/ (model-based) · contract/ (stream fixtures)
    e2e/                                        Playwright acceptance flows + exploratory charters; harness/ (fixtures.ts,
                                                policy.ts, routeGuard.ts (S0273), selftest/: the acceptance
                                                harness's browser side, S0030)
    scripts/                                    frontend build tooling (.mjs): gen-api-types (S0046), gen-api-extras,
                                                gen-recipe-types
  shell/
    src-tauri/  Cargo.toml  Cargo.lock  rust-toolchain.toml  tauri.conf.json  tauri.packaged.conf.json  capabilities/
                src/main.rs  src/smoke.rs  icons/   (S0010, S0012; src/sidecar.rs arrives with the sidecar supervisor)
    sidecar/    build_sidecar.py + pbs.lock.json: the python-build-standalone build of both Python processes
                (ADR-0056, ADR-0054; S0012, S0038: the interpreter with the main sidecar, and the engine's
                own site-packages beside it), output in build/sidecar/
    package_app.py  smoke_packaged.py           the packaged build for this platform and its smoke check (S0012)
  formal/
    tla/        tools.lock  fetch_tools.sh (the pinned jar into tools/, not committed)
                engine-jobs/: the model of design/specs/engine-jobs.md §13 (EngineJobs.tla,
                MAPPING.md both ways, gen_cfgs.py → cfg/ + configs.txt, run_all.sh, HOW_TO_RUN.md);
                scripts/tests/test_tla_engine_jobs.py keeps its names in step with the spec
  corpora/                                      shared repo assets: nasty ledgers, XSS/SQL/path attack-input corpora,
                                                anonymized exports (owner-reviewed, privacy gate), old-workspace fixtures,
                                                vectors/ (the Beancount domain vectors, S0024)
  scripts/                                      repo-wide tools (run from root): check_invariants.py, check_capabilities.py,
                                                privacy_scan.py, check_deferrals.py (S0033), check_engine_boundary.py (S0035), mutants.py (self-mutation before hand-off, ADR-0057), git_env.py (git's repository-locating variables the gate runners clear, S0229), concept_counters.py, gen_diagrams.py, oracle/ (the
                                                differential-oracle harness launching the legacy worktree on
                                                ledger COPIES only; it refuses the owner's live
                                                v0.3 data folder; owner, 2026-10-24): launch_legacy.py,
                                                copies.py (copy guards, stdlib), semantic_diff.py (D1 step 2),
                                                model.py (expected changes), adapters.py (one per mutator),
                                                classify.py (ADR-0014 classes), harness.py,
                                                legacy_api_tests.py + legacy_shim.py (S12), gen_domain_vectors.py
                                                (the Beancount domain vectors; the main sidecar has no Beancount,
                                                ADR-0054); own pinned env; acceptance/launcher.py (the acceptance
                                                harness run: temp root, demo, sidecar, LLM stub; S0030);
                                                dev_launch.py (the owner's dev launcher, S0216: sidecar + Vite
                                                with frontend/scripts/dev-launch.mjs on loopback, the token in the
                                                page and in the sidecar's and Vite's environments, never
                                                argv, a URL or a log; --from-ledger copies a ledger in through
                                                backend/scripts/copy_in.py, the product's copy job; refuses only
                                                the live data folder, copies.refuse_live_data)
                                                (pyproject.toml + uv.lock, Beancount 3.2.3); secrets-scan/ (the
                                                privacy scan's detect-secrets environment, S0016)
  .githooks/pre-commit                          T0
  .github/workflows/  ci.yml (T1)  nightly.yml (T2)  packaged.yml (3-OS build + smoke)  release.yml
                                                deterministic gates only: no AI, no agent runs (owner, 2026-10-24)
  .claude/  agents/ (implementer, verifier, doc-auditor, drift-auditor, red teams, reflection)  skills/ (orient, slice)
                                                run locally in Claude Code on the owner's machine, never on GitHub
  .gitignore                                    keeps data, backend/config/, dev-docs/ permanently
```

**Repo hygiene** (owner, 2026-10-24; ADR-0002): the owner moved the live `backend/config`, `backend/data` and the private review archive out of the checkout before `next` was created; the guards stay anyway. `.gitignore` keeps `data`, `backend/config/` and `dev-docs/` permanently. The T-local real-ledger copies (`.local-corpus`) live **outside the repo**, at a path given by an environment variable. Agent settings deny `git clean -x/-X` and reads of real-data paths, including the owner's live data folder.

**Agents and CI** (owner, 2026-10-24; ADR-0045): every agent run happens locally in Claude Code on the owner's machine; the agent commits directly to `next` and pushes, without pull requests. CI (GitHub Actions) runs deterministic gates only. No doc or workflow assumes paid CI AI, a paid external review API or GitHub-hosted agent runs.

The three-`scripts/` rule of today's root `CLAUDE.md` survives: backend-internal tools, frontend build tooling and repo-wide tools stay separate. `desktop/` becomes `shell/`.

**`CLAUDE.md` files.** At `next` setup, every `CLAUDE.md` (root, backend, frontend) is rewritten to a short set of pointers into `design/` plus a few working rules (`PROCESS.md`). From then on, the doc auditor's no-drift rule (`PROCESS.md`) covers them like any other doc. Several of today's rules change or disappear:
- "restart the backend and regenerate the API" (§4.1);
- the Tailwind Plus class-string rules (ADR-0035: components, not class strings);
- the module-singleton composables (ADR-0037); `frontend/CLAUDE.md` was rewritten for Vue 3 at `next` setup (ADR-0053);
- the hand-written SSE rule (ADR-0034);
- the raw-JSON recipe exception (§4.1).

---

## 12. Decided design → implementing packages

| Decision | Implemented in |
|---|---|
| State placement, memory-frugal design, mirror readable by outside tools, reuse of libraries (review:00 §1b; ADR-0011, ADR-0015, ADR-0017) | `platform/state_registry`, `mirror/publish`, `workspaces/format` (layout), the §10 library choices |
| Integrity fixes by construction (review:10 I2–I11) | `ledger` (I2, I3, I9, I10, I11), `mirror/publish` (I4), `importing` (I5: legacy hashes tolerated, never matched), `workspaces` (I6), frontend `features/dashboards` + `api` (I7, I8) |
| Write serialization and memory (ADR-0011, ADR-0064) | the engine job queue, `platform/state_registry` |
| Envelope, ledger version, notifications, server state (ADR-0037, ADR-0038, ADR-0039) | `api` envelope, frontend `app/errors`, TanStack Query setup |
| Account move/merge/delete, catalog and period balances (ADR-0049) | `accounts` |
| Write-safety contract, splicing, overlay load, journal, swap, promotion (ADR-0008 to ADR-0014) | `ledger/core/source_edit`, `ledger/contract`, `ledger/writer`, `ledger/overlay`, `ledger/policy`, `ledger/core/journal`, `ledger/preview` (the edit producers, `preview.PRODUCERS`, one per mutator, in the engine); the promotion guard in the sidecar (`app.workspaces.writes.PROMOTED`, `promotion_refusal`); `scripts/oracle/` |
| Mirror and query engine (ADR-0015, ADR-0016) | `mirror/core`, `mirror/publish`, `mirror/reader`, `mirror/query` |
| Kernel: money, dates, formatting, Beancount oracle, Profile, finance semantics (ADR-0023, ADR-0024, ADR-0025) | `domain/`, `ledger/grammar`, `accounts` (Profile), `mirror/query` (`dsum`, `price_asof`), frontend `src/domain/`, `catalog/` |
| Ledger metadata contract (ADR-0026) | `importing/core` (entry builders), `mirror/core` (TransactionId, metadata JSON), `boot` (optional cleanup migration) |
| Import, categorization, reconciliation (ADR-0027, ADR-0028) | `importing/` (adapters, normalize, matcher, reconcile, categorizer, Draft, `RuleStore`), `accounts` (bank ids on `open`), frontend `features/importing` |
| Dashboards as recipes, budgets (ADR-0029) | `recipes/`, `budgets/`, `mirror/query`, `content/` (widget library), frontend `features/dashboards` (+ `viz/` registry) |
| Investments, prices, booking methods, broker sync (ADR-0030, ADR-0031, ADR-0032) | `investments/`, `prices/`, `importing` (holdings reconciliation, positions adapters), frontend `features/investments` |
| AI assistant and stack (ADR-0033, ADR-0034) | `ai/`, `<slice>/capabilities.py`, `platform/PlanStore`, `platform/adapters` LLM, frontend `features/assistant`, `api/chat.ts`, `components/app/SafeMarkdown` |
| UI layers, frontend structure, phone principle (ADR-0035, ADR-0036) | frontend `components/ui`, `components/app`, theme tokens + pre-paint script, ESLint rules, `features/*` (composables, machines) |
| Lifecycle, content packs, migrations, demo (ADR-0019, ADR-0022) | `boot/`, `content/` (demo fragments, `SOURCE_DATE_EPOCH` anchor), `workspaces/format` (manifests), frontend `app/machines/boot` |
| Workspaces and legacy adoption (ADR-0017, ADR-0018, ADR-0020, ADR-0021) | `workspaces/` (format, registry, containers, legacy: detects a v0.2/v0.3 install at the known roots **and** at a folder the user picks), `api` (`/api/w/{ws}`), `mirror` (extended fingerprint, persisted `ledger_version`), frontend `features/workspaces`, `platform/storage.ts`, `ShellPort` |
| Security foundations and hosted seams (ADR-0040, ADR-0041) | `ledger/policy`, `platform` (`SecretResolver`, state registry), `mirror/query` (hardening), `recipes` (BQL allowlist), `api` (LAN guard), `tests/architecture` (isolation matrix) |
| Tauri shell (ADR-0007) | `shell/` |
| Process, gates, capability map (ADR-0001, ADR-0044, ADR-0045) | `.githooks`, `.github/workflows`, `scripts/check_*`, `.claude/`, `design/` |
| Ported legacy code (review:backend-survival §2.2) | `mirror/core` (row builders, DDL), `budgets/core` (budget resolver), `importing/registry` (CAS, email extractors), `prices/registry` (Yahoo cleaning, AMFI, I-bonds), `platform/adapters/fs` (atomic backup), `boot` (provenance, v1→v2 converters), `shell/sidecar` (spec) |

---

## 13. Choices this document makes

The agent-level choices within the decided stack (vertical slices with per-slice core/shell; `integrations/` dissolved; `app/boot`; pyright strict as the only type gate; openapi-typescript + openapi-fetch with generated keys; pnpm; one `PlanStore` and confirm endpoint; `contracts/` at the root; TypeScript 6.0.3; vue-router without data loading in routes, since TanStack Query owns server state (item 10, written before ADR-0053 and carried to vue-router by it); a thin own `useECharts` composable) are recorded in **ADR-0050**. Each is reversible by a later ADR. The framework itself is an owner decision: Vue 3, by ADR-0006's rule applied in ADR-0053.

## 14. Resolved items and open questions

Resolved (were questions in the review's architecture draft):
1. Invariant ID collision → ADR-0003 (INV-28–31).
2. Python and Beancount versions → ADR-0004.
3. portalocker stays at 3.2.0 → ADR-0005 (since ADR-0062 only to detect a held legacy lock).
4. Multi-file commits not crash-atomic → the write-intent journal, ADR-0012.
5. Lock-ignoring external editors → accepted with detection by atomic swap, ADR-0013.
6. Two loads for two-phase writes (preview, then confirm) → accepted, ADR-0011.
7. `Currency` is a refinement of `Commodity` assigned by the Profile (a role, not a lexical class) → ADR-0025, §2.6.
8. The workspace id is two types, `WorkspaceKey` (machine-local) and `LineageId` (travels with the folder) → ADR-0017, §2.6.
9. v0.2.2 names keep working → ADR-0048.
10. Finzytrack AI mode is out of v0.4.0; the `Llm` port needs no cloud adapter → ADR-0034, ADR-0043.
11. The owner keeps using v0.3.0 until v0.4.0; the oracle uses copies only → ADR-0002, ADR-0014.
12. No ledger is shared with a running legacy app (Share removed, Copy only); one v0.4 instance per app root → ADR-0062.
13. The frontend framework → Vue 3, from spike S13's measurements → ADR-0053 (superseding ADR-0006).

Open:
- **`lots`:** under ADR-0048 the v0.2.2 `lots` table keeps working; the owner is asked to re-confirm (ADR-0048).
- **Documented mirror columns** `postings.transaction_content_hash` and `postings.source_account`/`source_account_type`: DECIDED (owner, 2026-10-25), ADR-0055: kept through 0.4.x, both computed by the mirror.
