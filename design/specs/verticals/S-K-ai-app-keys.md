# S-K: AI app keys (named, scoped, capped, revocable), "undo an app's recent changes", Settings → AI apps (BL-0518, BL-0526)

- **Status:** picked (owner, 2026-12-13, in session: "As recommended for Q1 to Q5"; §14). The short design BL-0518's row
  asks for (shared-layer §4, ADR-0040 note of 2026-12-13). Written on `next` at `55d0ac41` (read only); draft 2, after one
  technical review (applied as §15 lists; the review and draft 1 stay in the owner's private archive, `finzytrack-design`
  session-1213 `bl0518/`). Docs only; the K slices (§12) build it.
- **Name:** not a lane's vertical but Phase S work (BL-0518, BL-0526), so the file takes the slices' letter, K, in place
  of `<milestone>` (as `S-U2-changes-activity.md` does; README).
- **Mock-up:** [`assets/S-K-ai-app-keys/mockup.html`](assets/S-K-ai-app-keys/mockup.html) (IMP-0122; demo data only;
  the yellow notes sit outside the drawn screens). It shows §9's states.
- **Capabilities:** CAP-MCP-KEYS, CAP-MCP-UNDO-RECENT (planned, added with this design); CAP-MCP-SERVER and
  CAP-MCP-AGENT-SWITCH change. **Neighbours:** `shared-layer.md` §2.4, §3.3, §4; `S-U2-changes-activity.md` (Activity,
  the Undo chain); BL-0359, BL-0362 and BL-0519 (headless and the server).

Checked in code: `app/mcp/signing.py`, `bridge.py`, `app/api/callers.py`, `mcp_route.py`,
`app/platform/agent_access.py`, `plans.py` (`PlanCaller`), `trail.py` (exact caller key set, `PENDING_FORMAT` 2),
`app/workspaces/applies.py` (`may_apply`; `apply` lines 588-612), `app/ops/dispatcher.py:230` (answer book key),
`app/importing/operations.py:105` (session owner), `app/changes/activity.py:293` (client filter),
`frontend/src/features/changes/useUndo.ts` and `undoChain.ts` (S0280's chain), `app/main.py` (no CLI subcommands),
`contracts/operations.json` (18 operations, 17 for agents); the MCP authorization spec 2025-11-25 (§4.3).

## 1. Decided already, and what this adds

- **Owner, 2026-12-12:** "Named tokens + scope + cap (Recommended)" (BL-0518); "three levels are fine" (BL-0526, since
  replaced by two levels: §14 Q1); both right after U2-11 with BL-0359. ADR-0076: AI apps apply, people review
  afterwards; keys are part of that safety net.
- **Stays (owner):** the bridge's per-launch token and the signed exchange (ADR-0040 notes of 2026-12-04, 2026-12-06).
- **Words.** In the UI: a **key** ("Each AI app gets its own key"), **Settings → AI apps**, levels "Read only" and
  "Read and change" (§14 Q1); an app is shown by the name *you* gave its key. "Token" and "agent" never appear in the UI.
  This departs from conventions §1 "AI names" (the name the app gives itself, never written into Finzytrack); the same
  slice amends conventions §1 (K1c): the name is the key's, chosen by you; what the app calls itself is shown only as
  "last seen as …", marked as the app's claim (§3). Here: "key" = the named credential; "launch token" = today's
  per-launch token in the run file.

## 2. Threat model in plain words

**What keys protect against**
- **Not knowing which app did what.** Today all outside apps share one launch token and name themselves; one can claim
  another's name, or none, and apply its plans (S0317 security RT-3). With keys, Activity's "who" is the key's name,
  set by the server.
- **Stopping one app without stopping all.** Revoke one key. "Allow AI apps" still stops all at once.
- **An app doing more than you meant.** A "Read only" app cannot change the ledger and does not see the tools that would.
- **An app stuck in a loop, or misled.** Each key has a changes-per-hour limit. Example: Tallyfox, misled by text in a statement,
  saves in a loop; after 60 changes in an hour it is refused and told how you raise the limit. "Undo recent changes…"
  then takes its last changes out.
- **A copy of Finzytrack's files.** The app folder keeps only a fingerprint of each key (a SHA-256 hash: easy to compute
  from the key, impossible to turn back into it). A backup or synced copy gives nobody a working key. A plain SHA-256 is
  enough because a key is 32 random bytes; slow hashes are for passwords people choose.
- **Noticing a copied key.** Each key shows the name the app last gave itself ("last seen as …"); a key copied into
  another app shows up there.

**What keys do not protect against**
- **A program running as you.** It can read the key from the AI app's config (Claude Desktop keeps it in plain text),
  the run file, or the ledger itself (ADR-0040 "Not covered", unchanged).
- **An app you allowed to change, misled by what it read.** Within its limit it can save changes and undo any change,
  which is final (ADR-0076 note of 2026-12-13). The safety net stays Activity, "Not reviewed", the band, and Undo.
- **A burst under the limit.** A key with 60 per hour can make 60 in one minute; for that minute a proposal you hold in
  the window keeps going stale (S0317 RT-1, partly closed; stated, §14 Q4).
- **One app crowding out the others.** All keys share the same small budgets: 4 agent calls at once, 4 unsaved AI plans,
  one AI preview. A busy app makes the others answer "busy, try again". Stated; per-key shares are not built.
- **A key that leaked on the app's side** (pasted into a chat): it works until you revoke it.

## 3. The key

- **Format:** `ftk_<id>_<secret>`, read only by `^ftk_[A-Za-z0-9_-]{11}_[A-Za-z0-9_-]{43}$`: `id` 8 random bytes
  base64url (not secret, for lookup), `secret` 32 random bytes base64url. Base64url can hold `_` and `-`, so a key is
  never split at `_`; only the pattern reads it. Anything else is "no key".
- **Created** by the window (Settings) or the CLI while Finzytrack is stopped (§8), with a name, a level and a limit. The
  answer carries the key once (`Cache-Control: no-store`); never logged, never in a URL or argv (INV-23). The window keeps
  it only in the dialog's memory and clears it on close. Stated: a clipboard manager may keep a copied key. A 51st key:
  "Finzytrack keeps at most 50 AI app keys, revoked ones included. Remove a revoked key first."
- **Stored** by one `AgentKeys` in the composition root (`app.main.build_user_container`, beside `AgentSwitch`), which
  reads `agent_keys.json` in the app folder once at start (machine-local, never in a workspace, so never synced with the
  ledger); mode 0600, replaced whole (`replace_app_file`), written only by the running app, or by the CLI under the
  app-instance lock. Format 1: `{"format": 1, "keys": [{"id", "name", "may": "read"|"change", "per_hour",
  "created_at", "last_used_on", "last_seen_as", "revoked_at", "hash"}]}`; `hash` = SHA-256 of
  `"ftk-1\0" + id + "\0" + secret`, hex, null once revoked. At most 50 keys and 64 KiB (INV-10).
- **Fails closed** (INV-22): no key admitted, and Settings says which case:
  - **damaged** (not parsable, breaks the format): "Start a new list…", a ConfirmDialog with focus on Cancel; the old
    file is kept aside, never deleted; at most 3 set-aside files kept;
  - **a newer format** (INV-17): never rewritten; "This list was made by a newer Finzytrack. Open it there."; no
    "Start a new list…". A file over 64 KiB is newer when its first 64 KiB hold a top-level `format` member above 1,
    wherever it stands among the members (they are written sorted; S0323 round 2, V2-3); a newer list whose members
    before `format` fill 64 KiB is read as damaged (a stated limit);
  - **a read error that may pass** (permission, I/O): "Try again"; no "Start a new list…";
  - **a file another user account may change** (S0323 round 1, red team RT-1; POSIX: not owned by the user running
    Finzytrack, or its group or others may write it; what others may read is not judged, as the file holds
    fingerprints only): "Another user account on this computer may change the list of AI app keys. Make the file
    yours and writable only by you, then restart Finzytrack."; no "Start a new list…". Refused, never made private:
    a file's write bits decide its bytes, which another account may already have changed in a way no check can see.
    The app folder differs (S0323 round 2, V2-1; owner, 2026-12-13: "Yes, option b"): the start refuses one that
    belongs to another account (`msg:start.app_folder_shared`) and makes the user's own private, since a folder's
    write bits decide only what may be added from now on, and what another account added shows by its owner: every
    start looks at every entry in the app folder (links not followed) and refuses one of another account, at every
    start until it is gone (S0323 round 3, V3-1; owner, 2026-12-14: "As recommended for all 5 open questions"); an
    entry removed while the start looks is gone, never a refusal (V3-2); a folder in it that cannot be looked at
    refuses the start (`msg:start.app_folder_unchecked`). The look costs about 5 ms per 1,000 entries. Finzytrack
    writes the file 0600, so this meets only a file copied or restored by hand. **Limit (Windows):** neither is
    checked there (no mode bits; the app folder inherits the user profile's ACL). **Limit (macOS ACLs):** an access
    control list that lets others add to a folder whose mode is private is not judged (S0323 round 3, V3-4).
    **Limit (a folder swapped for a link):** a folder in the app folder that the user's own process replaces by a
    link between the start's look at it and its change of mode or listing is followed (the change reaches the
    link's target, the listing judges the target's entries); only the user's processes can do that, every folder
    above it being private (S0323 round 4, V4-1; the fix is BL-0551). The start's refusal names the entry it
    refused, relative to the app folder (V4-2).
- **Check:** find the entry by `id` (a dict); hash the secret; `hmac.compare_digest` with the stored hash; an unknown id
  is compared against a fixed dummy digest (kept; no claim that it makes timing uniform: the id is not secret).
- **When it is checked:** on the bridge path, after `Callers.call` has used up the challenge, read the body and found
  its signature good; only then does the key go into the request's scope and its "last used" change. On an HTTP path
  (§4.3, the fallback, if built) from the headers before the body, since there it is the only credential (S0260's rule).
- **Name:** 1 to 40 printable characters, unique in NFKC, case-folded form (NFKC, case folded, NFKC again, so the
  form is closed: S0323 round 2, V2-4) (`Café` typed two ways, a fullwidth letter
  and another case are one name; S0323 round 1, RT-5; look-alikes of another script, a Cyrillic `Т` for a Latin `T`,
  stay different names: names are typed only by you, in the window), chosen by you; display only: every check uses the id
  (§10). **Rename** changes the list; Activity keeps the name recorded with each change; "Undo recent changes" finds
  changes by id, so also those made under an old name.
- **Revoke, level and limit changes** work like the "Allow AI apps" switch (`AgentSwitch.turn`): they hold in memory at
  once (the next call is checked against them; a call already admitted finishes; "admitted" means dispatched: the MCP route checks the key and every
  dispatch asks the list again, `Dispatcher.check_caller`, built in K1c, S1006, BL-0552; for an apply the cut is
  later, at its place in the hourly count, just before the plan's claim: §6 "As built", K2, S1008), then the file is
  written. A failed write:
  the change's words (`AGENT_KEY_BLOCKED`): "Not saved: Finzytrack could not save the change to this AI app's
  key. The app is blocked until Finzytrack restarts. It may then connect again, as before the change. Try again."; a
  revoke's own words (`AGENT_KEY_REVOKE_NOT_SAVED`, S0323 round 1, RT-4): "Not revoked: Finzytrack could not save the
  revoke. The app is blocked until Finzytrack restarts, but then its key works again. Revoke the key again now." The
  registry's texts are fixed; the window shows the app's name with them (S0323 D11). Tests with a failing replace.
  A change that changes nothing writes nothing. A revoked key stays listed, dimmed, so its recent changes can still be undone; **Remove…** forgets it.
- **Last used and "last seen as"** (the bridge's `clientInfo.name`, at most 100 printable ASCII characters, untrusted,
  always shown marked as the app's claim): kept in memory on each admitted call; written to the file only when the day
  changes, on a worker thread; a failed write never fails the call. Stated: a crash or a stop at the moment of a
  day's first call (S1001) loses that day's use, which is never written; a failed write is not tried again that day.
  Until a later call writes its own day, the file shows the last day written, which can be several days back.
- **Not here:** a key per workspace, an expiry date, OAuth (so claude.ai's own web and phone connectors cannot connect).

## 4. How keys travel

### 4.1 An AI app on this computer (Claude Desktop, Claude Code): the bridge, plus the key
1. The AI app starts the bridge with `FINZYTRACK_KEY` in its environment (the MCP spec: stdio servers take credentials
   from the environment), or `--key-file PATH` (a 0600 file; §4.2); never in `args`, which other users can list.
2. The bridge reads the run file and sends the signed hello with the launch token; the app answers with its challenge
   and proof. Unchanged: a stranger on the port never gets more.
3. Only to a proved app, the call adds `X-FT-Agent-Key: <key>`, **unsigned**; the signature stays `ft-mcp-call-1`
   (T11, Cheapest). Why that is enough: the key goes only after the proof, on the same connection, to the loopback port
   the run file names, and a relay that could alter headers is ruled out already (shared-layer §4.2). No new label, no
   legacy path. `X-FT-Agent-Key` joins the exchange's single-header set (`EXCHANGE_HEADERS`): more than one, or
   non-ASCII, admits no key: the call is refused like any doubled exchange header (S0331 D1); a hello that carries one
   is refused too. `X-FT-Client` is still sent, but only as "last seen as …".
4. Missing, unknown or revoked key: the call is still admitted (the bridge proved the launch token, so it is the user's
   own bridge). Every `tools/call` answers one signed tool error: "This AI app has no valid Finzytrack key. In
   Finzytrack, open Settings, AI apps, and connect it again." `tools/list` keeps the public catalogue (as
   `AGENT_ACCESS_OFF`, S0232); `initialize` answers a keyless variant of the instructions carrying the same sentence.

The launch token now only proves the app and keeps strangers off the port; who calls, and what they may do, is the key's.

### 4.2 An AI app on a server (Hermes on the VPS)
The bridge again, so the signed exchange stays everywhere (§14 Q5, C).
- **Same server, same user:** Hermes starts the bridge as a command with `FINZYTRACK_KEY`.
- **Another user or another machine:** Hermes's command is `ssh finzytrack@server <bridge command> --key-file
  ~/.config/finzytrack/key`. SSH authenticates; the bridge runs as Finzytrack's user, reads the run file and makes the
  signed exchange there; the key stays on the server in a 0600 file.
- To check at BL-0519's brief: that Hermes takes a command-based MCP server. If it does not, §4.3 is the fallback
  (Q5's B: the key as a Bearer header only behind HTTPS).

### 4.3 The fallback HTTP path (only if Hermes cannot run a command; Q5's B)
`POST /mcp` with `Authorization: Bearer <key>`, only with `--headless` and only behind HTTPS (the web server in front of
Finzytrack); allowed Host, no `Origin`, key checked before
the body. A failure answers **403 `CALLER_NOT_ALLOWED`**, the gate's one code, nothing logged (T19). **The MCP spec
checked** (2025-11-25, Authorization): authorization is OPTIONAL, and its 401 ("Invalid or expired tokens MUST receive
a HTTP 401") binds servers that follow its OAuth flow. A 401 would make spec clients start OAuth discovery
(`WWW-Authenticate`, protected-resource metadata) that Finzytrack does not serve. So the spec does not force 401, and
403 is the better answer. The answer is plain JSON, no signature line.

## 5. Levels, and hidden tools

| Level (UI) | Operation kinds | The 17 agent operations on `next` |
|---|---|---|
| Read only | `query` | 12: accounts.list, changes.get, changes.list, import.sessions.get, import.sessions.list, ledger.errors, query.schema, query.sql, transactions.list, transactions.totals, workspace.version, workspaces.current |
| Read and change | every kind | the 12, plus transactions.add and changes.propose_undo (propose), import.sessions.discard and changes.set_aside_damaged (stage), changes.apply |

`lane/import`'s stage operations join "Read and change" when merged. Two levels (§14 Q1, B): a "Propose" level could
only make previews nobody can save since ADR-0076; it may return if a screen for AI proposals is ever built.
- **The level rule:** `query` needs `read`, every other kind `change`; a registry test pins the table.
- **Hidden:** `tools/list` lists only what the key's level allows; instructions have one variant per level within the
  25-line cap ("This connection may only read. To let it make changes, the user changes it in Finzytrack: Settings, AI
  apps.").
- **Called anyway:** a tool error, nothing run: "Tallyfox may only read your ledger. To let it make changes, open
  Finzytrack's Settings, AI apps." (name and level as details).
- **Stated:** AI apps read the tool list when they connect and get no notifications; after a level change, restart that
  app to see the new tools. Every call is checked against the level now.
- **As built (K2, S1008):** on `next` the table is 14 queries (the 12 above plus accounts.balances and guide.get) and 5
  more for "Read and change" (the 5 above); `tests/mcp/test_levels.py` pins it. The level is read from the key's entry
  in force (`AgentKeys.in_force`, in the same lookup that tells whether the list admits it; while a change is written, the more restricted
  version), in `Dispatcher.call` after the operation's name and before its address, input and gate. The "Read only"
  listing describes each tool among the listed ones only, so no "use <tool>" points to a hidden tool; stated: an
  operation's one-line summary may name one (`changes_get`'s names `changes_apply`), and `guide_get`'s recipes name
  the write tools (a "Read only" app that follows one is refused with the level's words). The refusal is
  `AGENT_READ_ONLY` with fixed words ("This AI app may only read your ledger." / "To let it make changes, open
  Finzytrack's Settings, AI apps."), the key's name (wrapped as text for the app) and level as details.

## 6. The hourly limit

- **Counts:** each AI-app `changes.apply` that reaches its claim (a change id made for it), whatever its outcome; an
  undo counts. **Not counted:** a refusal before the claim, a repeat apply (answered by `_repeat` before the count is
  checked), proposes, reads, stages.
- **Where (T3):** in `WorkspaceApplies.apply`, after `confirm_checks` and just before `plans.claim` (`applies.py:600-602`),
  a reservation under a lock (four calls at once cannot overshoot), released when the claim is lost (`:607`) or the
  apply is refused before it. So a repeat apply at the limit still gets its change id and status, and the app is never
  pushed to re-propose a saved change (test: a repeat at the limit answers the same change id and status).
- **Window:** the last 60 minutes, sliding, per key id; at most 1000 (`PER_HOUR_MOST`) times kept per key (INV-10:
  a lowered limit keeps the times made under the higher one until they leave the hour), monotonic clock, in memory. Stated: a restart starts every count again.
- **Refusal** (no elicitation), a tool error, not retryable; a registry message with name and minutes as details, never
  composed: "Tallyfox has made 60 changes in the last hour, its limit. It can make changes again in 12 minutes. To raise
  the limit, open Finzytrack's Settings, AI apps." The instructions say to relay it and not to retry before then.
- **Range** 1 to 1000; default 60 (§14 Q3). No "no limit". No separate burst limit (§14 Q4). The built-in
  **AI Assistant** has no key and no limit (stated).
- **As built (K2, S1008):** `app.platform.change_limit.ChangesPerHour`, one per app (made beside `AgentKeys`), asked
  by `WorkspaceApplies.apply` after `confirm_checks` and before `memory.queued` and the claim. It reads the key's
  entry in force, so a key revoked, blocked or set to "Read only" between the dispatch and the claim is refused there
  too (`AGENT_NO_KEY`, `AGENT_READ_ONLY`; stricter than "a call already admitted finishes", for applies only). Kept:
  a key's times grow only while fewer than its limit in force are kept, so never more than 1000 (`PER_HOUR_MOST`;
  after a limit is lowered, the times made under the higher one stay until they leave the hour), and none is dropped
  early; only keys the list admits. A refused reservation first asks for a repeat (another apply of the same plan
  that claimed meanwhile is the answer); refused at the limit while another apply of the same plan holds a place it
  has not yet tried to claim with, it waits for that claim first, on that apply's completion (`wait_for_plan`,
  `Reservation.settle`; fix round 1, red team F1), so a retry at the last place answers the change being saved
  (but for the instant of §13 item 20). The wait has no time backstop, by design: the holder's path from its
  reservation to `settle` is in memory only (the change id, `memory.queued`, the claim), with `settle` in a
  `finally`, so it always ends in a few steps; a time limit would only add a second outcome to explain.
  Between the reservation and the claim are a few in-memory steps: a revoke or "Read only" landing there does not
  stop that apply (stated, red team F2). Fixed words with details `{name, per_hour, minutes}`: "This AI app
  has made as many changes in the last hour as its limit allows." / "Tell the user. It can make changes again after
  the minutes in the details. To raise the limit, open Finzytrack's Settings, AI apps." The count for Settings' row
  ("12 in the last hour", state 10) is K3a's to read. Stated: on macOS the monotonic clock stops during sleep, so an
  hour holding a sleep lasts longer (stricter).

## 7. "Undo recent changes" (BL-0526): a new way into S0280's chain

S0280 already built "Undo this and every later change by <app>" (`useUndo.ts` `chain`, `undoChain.ts` `chainOf`,
`chainQuestion`, `chainToast`; 4 fix rounds). "Undo recent changes…" is **only a new start point into that chain** (T1):
- **The start:** the key's N-th newest change the chain would undo (N 1 to 50, chosen in the dialog); the chain then
  runs as it does today, from that change through every later change by the same app, newest first.
- **`chainOf` filters by the key's id** instead of the claimed name (T4). Its rules and outcomes are kept word for word
  (T2): skip what is already undone, an undo, a change not saved; end at the first change it cannot judge (`blocked`:
  "cannot tell", a newer Finzytrack's record) and say so before it starts; propose each undo, and stop before one that
  needs a look (a warning, a break, `ack_required`), naming it ("Open it"); else apply it itself, accepting no warning,
  and stop at the first change not undone: refused, stale (`PREVIEW_STALE`), or "Cannot tell whether "X" was undone.";
  one summary toast, counting saved undos only.
- **The question** (`chainQuestion`, INV-16, focus on Cancel) names the workspace (T6) in a line under the count: "Only in the
  workspace Household, which is open now." The chain works in the open workspace only (its host is per workspace); changes in other workspaces
  are not touched, and the dialog says so. Two added lines: the app's undos it skips ("Tallyfox also undid 2 changes. An
  undo cannot be undone; see Activity.") and a box, ticked when the key is "Read and change" (T16): "First set Tallyfox
  to Read only, so it cannot start new saves while you undo. A save it already started finishes." (§3's in-memory path.)
- **One dialog, the chain's own words:** the count field sits above `chainQuestion`'s title, body and action for that
  count ("Undo 5 changes by Tallyfox?" … "Undo 5 changes"), plus the workspace line and the box. There is no new
  progress screen and no "Stop" button (the chain has none): while it runs, every Undo is disabled (the chain's
  in-flight rule), and its one summary toast tells the end (`chainToast`: "Undone 5 changes by Tallyfox." or "Undid 2 of
  5 changes by Tallyfox." with where and why it stopped).
- **A test pins both entries** (Activity's "this and every later" and Settings' "recent N") to the same steps and words.
- **No CLI undo in v0.4** (T9, Cheapest and Cleanest): in headless mode Settings is served to a browser (BL-0359), so
  the one chain covers both; a third copy of the stop rule is not built.

## 8. CLI

Key commands only; each with `--app-local-data DIR`; the program's name follows BL-0362's package.
```
finzytrack agents allow on|off
finzytrack agents list
finzytrack agents create <name> --may read|change [--per-hour N] [--config claude-desktop|claude-code|server]
finzytrack agents rename <name> <new name>
finzytrack agents set <name> [--may read|change] [--per-hour N]
finzytrack agents revoke <name>
finzytrack agents remove <name>
```
`create` prints the key once on stdout, with the chosen config.

**Reaching the keys (§14 Q2, C):** the CLI tries the app-instance lock without waiting (ADR-0062). Free
(Finzytrack is stopped): it edits `agent_keys.json` under the lock. Held: "Finzytrack is running. Use Settings, AI apps
(in the app, or in your browser on a server), or stop Finzytrack first."

While the app runs, keys change only through the window's operations `agents.keys.*` (shell token only).
~~Routes, not registry operations~~ (reviewer's Q-b) **amended by S1038** (BL-1036; the G2 broad review's R-14; owner,
2026-12-18, OQ-1 B: "every durable action is a registry operation, marked window-only or AI-allowed"): the key writes
and the switch are **window-only registry operations** (`agents.keys.list`, `.create`, `.change`, `.revoke`,
`.remove`; `agents.get`, `agents.allow`), app-scope stages declared `writes="config"` and `agents=False`, so no AI
app and not the assistant can call them; still no plan and no Undo (a revoke's Undo would re-arm a key, which is why
OQ-1's option C was not taken). The routes `/api/app/agents…` are gone.

## 9. Settings → AI apps (mock-up: `assets/S-K-ai-app-keys/mockup.html`)

**States:** (1) "Allow AI apps" off: list dimmed, "Turn on Allow AI apps to let these apps connect."; (2) on, no keys:
"No AI app is connected yet." with Connect an AI app…; (3) the list; (4) Connect: name, level, changes per hour; (5) the
key shown once, with the settings for "An app on this computer", "Claude Code", "An app on a server"; (6) the ⋯ menu;
(7) rename, inline; (8) Revoke… (asks, focus on Cancel); (9) Undo recent changes: one dialog (the count, the chain's question
words, the workspace, the Read only box), then the chain's summary toast; (10) a key at its limit ("Limit reached, again in 12 min" in its row);
(11) revoked rows, dimmed; (12) the key list cannot be read: damaged / made by a newer Finzytrack / a read error, as §3;
(13) "Not saved" after a revoke or level change whose write failed (§3).

**The list:** a row-mode table: Name (AI-app icon; under it "last seen as "…"" in `muted-foreground`, marked as the
app's claim), May, Changes per hour ("12 in the last hour"), Last used, Created, ⋯. Nothing by hover alone.

**Claude Code** (T27): the JSON for Claude Code's user settings with a warning: "Add this to your user settings, never to
a project's .mcp.json, which may be shared or committed. Do not type the key on a command line: it stays in your shell
history."

**Keys (INV-33; added to the key registry, whose clash test runs over them; conventions §5):**

| Key | Does |
|---|---|
| ⌘, | Settings (shell) |
| ⌥N | Connect an AI app… ("New <the page's thing>") |
| ↑ ↓ · Home End | Move in the list |
| Enter · F2 | Rename the focused app (in row mode Enter opens the row; this row's one editable thing is its name). Enter keeps, Esc cancels |
| Shift+F10 | The row's ⋯ menu (also a click on ⋯) |
| ⌥Z | Undo recent changes… (Activity's ⌥Z, "Undo a saved change": the same meaning) |
| ⌘⌫ | Revoke… on an active key; Remove… on a revoked one. Silent while the name field is open (there it is the field's "delete the word before", conventions §5) |
| Space | Turn "Allow AI apps" on or off (when it has focus) |
| ⌘↵ · Esc | A dialog's main button · close it; focus returns to the row |

Focus order: the tabs, the switch, Connect an AI app…, the list (one Tab stop), the help. Shown-once dialog: focus on
Copy key; Done never disabled.

## 10. Identity by key id, everywhere (T4), and records

- `Caller` and `PlanCaller` gain `key` (the id). Five places compare `(kind, key, conversation)`, never the name, each
  with a rename test: `may_apply` (`applies.py:525`, the proposer rule), the dispatcher's answer book key
  (`dispatcher.py:230`), the import session owner (`importing/operations.py:105`), Activity's filter (`activity.py:293`,
  the new `key` filter), `undoChain.ts`. `client` keeps the name for display. RT-3 and shared-layer §2.4's "agents name
  themselves" limit close.
- The trail's caller is `{kind, client, conversation, key}`: **pending record format 3** (the outcome record has no
  caller). This build reads 1 to 3; a format-2 build reads format 3 as `Newer`. v0.4 is unreleased; every lane is at
  format 2. Tests (T23): a golden format-3 fixture, a format-2 round trip, a format-3 record read as `Newer` by the
  format-2 reader; the e2e harness creates keys for its agents.
- Activity's words follow the amended conventions §1: the key's name, the AI-app icon, "(connected AI app)" at first
  mention.
- **As built (K1c, S1006):** `Caller.key` and `PlanCaller.key` (the admitted key's id; the MCP route sets `client` to
  the key's name, the app's claim going only to "last seen as"); identity is `PlanCaller.same` (since S1035 the one
  `app.platform.callers.Caller.same`) (kind, key,
  conversation), used by `may_apply` (an AI app without a key never applies), the dispatcher's answer book, the
  session store (owner, reads, repeats, the count: `count_key` is `(kind, key)`; an owner is written as four items and
  one of three, written before, still reads), Import's `read_only`, `changes.list`'s `key` filter (either party,
  "Mark all" too) and `undoChain.ts` (the chain reads by `key` and is offered only on a change whose proposer has one).
  Trail format 3: each caller gains `key`, null or a key id, an `agent`'s only; golden `corpora/trail/format-3/`, the
  newer fixture moved to `format-4-newer/`. `Dispatcher.check_caller` asks `AgentKeys.admits` (listed, fingerprint
  kept, not blocked; in memory) after "Allow AI apps": `AGENT_NO_KEY`, nothing run. `Party` on the wire carries
  `key`. Not built here: Activity's words for an AI app ("(agent)" today) and its Who filter by key, BL-1006.

## 11. Migration

- `agents.json` ("Allow AI apps") is unchanged and checked first.
- No `agent_keys.json` → no keys → every bridge gets §4.1's message: only development setups (v0.4 is unreleased). K1a
  ships a minimal way to create a key (T7), so no slice gap leaves bridges without a way in.
- Format 1-2 trail records keep their claimed names; "Undo recent changes" cannot find them (no key id). Stated.
- `GET /api/app/agents`'s keyless `desktop_config` becomes connection help; the config with the key is shown at
  creation only.
- Docs in the same slices: shared-layer §2.4 (RT-1 note), §4.1, §4.2 (T6 limit closed); ADR-0040 (its note of
  2026-12-13 records this design's decisions; each K slice adds what it built, as S0232 and S0248 did; no separate ADR,
  decided when the design was committed); conventions §1 (K1c) and §5 (K3a); CAP-MCP-KEYS, CAP-MCP-UNDO-RECENT;
  INV-23's enforced-by; BL-0519's docs.

## 12. Slices (a security surface: Full review and a security red team on each backend slice)

| Slice | Contents | Depends on | Review |
|---|---|---|---|
| K1a (S0323) | `AgentKeys` (format, file, fail closed with its three cases, bounds, in-memory-first writes); window routes (create, list, rename, set, revoke, remove); a minimal "Connect an AI app" form with the shown-once box on the placeholder Settings page | U2-11 (done) | Full + security red team. Hand-off: S0323 |
| K1b (S0331) | Gate and bridge: `X-FT-Agent-Key` after the proof and after the signature holds; `--key-file`; the keyless answer and instructions; "last seen as". From S0323's red team (RT-9): the bridge drops `FINZYTRACK_KEY` from its own environment once read, so no child inherits it; `--key-file` refuses a file another user account may change or read (`kept_privately`, as the run file). Identity (Activity's "who", the proposer rule) stays the claimed name until K1c | K1a | Full + security red team. Hand-off: S0331 |
| K1c (S1006) | Trail format 3; identity by key id at the five sites; `changes.list` `key` filter; conventions §1 amended. The admitted key's id on `Caller`, checked again in `Dispatcher.check_caller` beside "Allow AI apps", so a revoke stops a call not yet dispatched (S0331 red team RT-1, BL-0552) | K1b | Full + data-safety red team. Hand-off: S1006 |
| K2 (S1008) | Levels (op table and test, hidden tools, per-level instructions, refusal); hourly limit (reservation before the claim) | K1b | Full + security red team. Hand-off: S1008 |
| K3a | Settings → AI apps, all §9 states; conventions §5 keys | K1a-K2 | Full (UI, keys, a11y) |
| K3b | "Undo recent changes": a start into S0280's chain, `chainOf` by key, the workspace named | K1c, K3a | Full + data-safety red team (the new start and filter) |
| K4 | CLI `agents …` (offline under the instance lock); the server path is the bridge over SSH (§4.2, with K1b's `--key-file`); §4.3 only if BL-0519's brief finds Hermes cannot run a command | K1a-K2; HL1 for headless (BL-1118, `specs/platform-shell.md` §2.2; S1036) | Full + security red team (with M2's exit red team) |

BL-0529 (switch-off generation) stays switch-off only (T28): a revoke or a lower level needs no plan drop, since the
proposer rule and the level check refuse such an apply anyway.
Rough size: K1a 1 d, K1b 1 d, K1c 1 d, K2 1 d, K3a 1.5 d, K3b 0.5 d, K4 0.5-1 d.

## 13. Risks and stated limits

1. Programs running as you read keys from AI apps' configs, the run file and the ledger.
2. A burst under the hourly limit still makes the window's proposals stale for its length (RT-1 partly closed).
3. One key can crowd out the others (shared calls, plans, preview).
4. The hourly count restarts with the app.
5. An app's tool list changes only when it reconnects; calls are checked live.
6. Format 1-2 trail records have no key: "Undo recent changes" does not find them.
7. A copied key may stay in a clipboard manager; typed on a command line, in the shell history.
8. No OAuth: claude.ai's own web and phone connectors cannot connect.
9. After a crash or a stop at the moment of a day's first call (S1001), or a failed write, "Last used" and "last seen as" show the last day written, which can be several days back, until a later call writes its own day.
10. The AI Assistant has no key or limit.
11. An app's undo of another change stays final; "Undo recent changes" skips the app's undos and says so.
12. "Undo recent changes" covers the open workspace only.
13. A revoke or level change whose file write failed holds until the next restart only (said in Settings).
14. A create whose answer never reached the window (it closed, or the request was cut after the server saved) leaves a
    key nobody holds: it counts toward the 50 and can only be revoked (S0323, RT-8). The window's dialog cannot be
    closed while its create is in flight.
15. Another user account that can change the key file, or that owns the app folder or an entry in it: refused, not
    defended (POSIX), at every start (S0323 round 3, V3-1); the user's own app folder that others may write in is
    made private at start (S0323 round 2, V2-1); on Windows neither is checked (S0323, RT-1), and on macOS an ACL
    that opens a folder of private mode to others is not judged (V3-4).
16. The undo chain cannot see a record a newer Finzytrack wrote (S1006 data-safety red team RT-2; since S0280): it
    reads Activity by the app's key, and a newer record's parties are not read, so its "stop before a change it cannot
    judge" never fires for one; each undo is still its own propose and the chain stops at one that needs a look. K3b
    fixes it (BL-1008).
17. Import sessions written by K1c (S1006) hold a four-item owner in session format 1: an older build reads them as
    damaged and offers to remove them (RT-3, D5). No released build reads sessions, so this stays a stated limit; the
    rule for the next change to a session owner's shape (or any other field an older build would refuse) is to bump
    the session file's `format` and give the reader a "newer" refusal first, as the trail did (INV-17).
18. A "Read only" app still meets write tools by name in an operation's summary line and in `guide_get`'s recipes
    (S1008); calling one is refused with the level's words.
19. On macOS the hourly window runs on a clock that stops while the computer sleeps, so an hour holding a sleep is
    longer (stricter, S1008).
20. A retry of an apply refused at the limit can still be told "limit reached" for a change the same plan's other
    apply saves, when a place frees in the instant between the retry's refusal and its look for that apply (the
    hour slides, or another plan's apply gives its place back) and that apply takes it just after (S1008 verifier
    round 2, V2-3; the case where that apply already holds the place is closed, red team F1). It needs two applies
    of one plan racing exactly as a place frees; `changes_list` and Activity then show the change saved.

## 14. Decided: the owner's answers to Q1-Q5

The owner, 2026-12-13, in session, verbatim: **"As recommended for Q1 to Q5"**. Each question as it was put, the
options in short, and the pick:

**Q1. What can a key allow: two levels or three?** The fact new since BL-0526's "three levels are fine" (2026-12-12):
the same day ADR-0076 removed the window's way to pick up and save an AI app's proposal, so a "Propose" app could only
show what it *would* change, while holding the one AI preview slot. Options: A, three levels, "Propose" meaning preview
only; **B, two levels, "Read only" and "Read and change"** (Cheapest and Cleanest, Recommended: a level whose result
nobody can save adds a choice to explain and nothing to gain); C, three levels plus a window screen for AI proposals
(undoes part of ADR-0076). **Picked: B.** "Propose" can return if a screen for AI proposals is ever built (§5).

**Q2. While Finzytrack runs, how does the command line change keys?** Options: A, the CLI uses the app's own access
token from a file (only if BL-0359 picks a token file); B, a separate, limited "control" token file (Cleanest); **C,
the CLI changes keys only while Finzytrack is stopped; while it runs, Settings (in the app, or in a browser on a
server)** (Cheapest, Recommended: nothing new to secure; A or B can be added later). **Picked: C** (§8).

**Q3. Changes per hour a new key allows by default.** One change is one save, however much it holds. Options: A, 20;
**B, 60** (Recommended: room for one-by-one work; an app stuck in a loop leaves at most 60 changes to undo); C, 200. **Picked: B,
60** (§6).

**Q4. Also limit bursts?** Options: **A, the hourly limit only** (Cheapest, Recommended: a burst costs a repeated
preview while it lasts; "Allow AI apps" off or Read only stops it at once); B, also at most a sixth of the hourly
limit in any 10 minutes (Cleanest). **Picked: A.** S0317's RT-1 stays a stated limit (§2, §13 item 2).

**Q5. How does an AI app on a server, or on another machine, reach Finzytrack?** The owner's "Signed exchange now"
(2026-12-06, ADR-0040 note) closed sending a secret openly to whatever holds the port; a plain Bearer key would bring
that back for a long-lived key. Options: A, HTTP with a Bearer key, plain HTTP on the server too (reopens that risk);
B, a Bearer key only behind HTTPS, apps on the server itself using the bridge; **C, the bridge everywhere, over SSH
for another user or machine** (Cheapest and Cleanest, Recommended: no HTTP key path to build or review; the signed
exchange stays everywhere). **Picked: C** (§4.2), the key in a protected (0600) file on the server. Whether Hermes runs
a command-based MCP server is checked in BL-0519's brief; if it cannot, B is the fallback (§4.3).

**Not a question: no command-line "undo recent changes" in v0.4** (technical review T9, Cheapest and Cleanest): on a
server Settings opens in the browser, so the one undo flow (§7) covers both.

## 15. Technical review: where each finding went

| Finding | Applied |
|---|---|
| T1, T2 | §7: a new start into S0280's chain; its outcomes and stop rule word for word |
| T3 | §6: reserve after `confirm_checks`, just before the claim; release when lost; repeat test |
| T4 | §10: five sites by key id, rename tests |
| T5 | §3: in memory first, as the switch; failed-write text; test |
| T6 | §7: the question names the workspace; per-workspace chain (limit 12) |
| T7 | §11, K1a: a minimal create form |
| T8 | §12: K1a, K1b, K1c, K3a, K3b |
| T9 | §7, §14: no CLI undo |
| T10 | §14 Q5 rewritten; recommendation changed to C |
| T11 | §4.1: `ft-mcp-call-1` kept; key unsigned after the proof; no legacy path |
| T12 | §4.1: in `EXCHANGE_HEADERS`; one, ASCII |
| T13 | §3: key in scope and last used only after the signature holds; write on a worker |
| T14 | §3: three cases; ConfirmDialog; at most 3 aside files |
| T15 | §6: "has made"; registry text; name and minutes as details |
| T16 | §7: "cannot start new saves…; a save it already started finishes" |
| T17 | §1, K1c: conventions §1 amended in the same slice |
| T18 | §9: Enter and F2 rename (row mode); ⌘⌫ silent in the field |
| T19 | §4.3: 403 kept; MCP spec checked |
| T20 | §3: the exact pattern |
| T21 | §3: the 51st key's text |
| T22 | §3: one `AgentKeys` in the composition root, read once |
| T23 | §10: fixtures and the harness's keys |
| T24 | §3: timing claim dropped |
| T25 | §14 Q2-A marked dependent on BL-0359 |
| T26 | §2, §13: stated |
| T27 | §9: Claude Code form and warning |
| T28 | §12: BL-0529 switch-off only |
| §15.1 | §4.1: public catalogue kept; keyless `initialize` variant |
| §15.2 | §3: ConfirmDialog, focus Cancel, damage only, at most 3 aside files |
| Q-a | §14 Q2 option C (Recommended) |
| Q-b | §8: routes kept, with the reason |
| Q-c | §3, §9: untrusted "last seen as …" |
| Q-d | §14 Q1 says what is new |
