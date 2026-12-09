# The shared layer of Finzytrack v0.4: design (revision 3)

- **Status:** revision 3, 2026-12-03. Revision 3 adds the full text of the UX decisions D1–D10. It adopts the technical review (T1–T10 and its overflow), the owner's answers of 2026-12-03 and the orchestrator's decisions. All three are recorded in §10, "Reviews". **Amended 2026-12-03 after revision 3** (S0218) with the owner's answers on the transaction table: direct save for the window and for agents, the totals rule, the band and bell, one table with two modes, Query leaving the sidebar in S-U1, and the correction of §7.3 (§10 D). The design decides nothing by itself: the decisions are ADR-0072, ADR-0073 and the ADRs cited below.
- **Repo state read:** `next` at 184a009c. The legacy v0.3 code and the review archive were read as evidence only.
- **Scope:** the thin foundation that must exist before 2-3 vertical lanes run in parallel (ADR-0072 decision 7; ADR-0073, Consequences).
- **Working rule:** reuse what exists, and add a mechanism only where an ADR asks for it. Anything that can wait for its first lane is marked **(waits)**.

---

## 1. Inventory of what exists, by behaviour

Line counts come from `wc -l`. "Reusable" means the shared layer builds on it unchanged, or nearly so.

### 1.1 Engine and write-safety core (`engine/src/ledger_engine/`, about 19k lines): reusable as is

| What it does | Where | Verdict |
|---|---|---|
| **Splicing.** `locate`, `route_insert`, `replace_token`, `apply_edits` and **`revert`** work over a byte `Snapshot`. `Applied.splices` records `(at, old, new)` per file. Offsets count code points of the decoded UTF-8 text (Python `str` indexes; `revert` slices `text[pos:…]`). | `ledger/core/source_edit.py:323,451,480,602,655` | Reusable. `revert` is the exact inverse that Undo needs (§3.3). |
| **Contract prepare** (ADR-0008 steps 1-3): apply, parse, diff, spans, the overlay load, and the new errors (ADR-0067: these advise, they never block). | `ledger/contract.py:121`; `NewError` at `:82` | Reusable |
| **The preview op**: baseline, snapshot, one **producer per mutator**, prepare, re-check. | `ledger/preview.py` (`PRODUCERS`: `txn.add` since S0235) | Reusable. Each lane registers its producers here. |
| **Save**: the gate, the atomic swap, the journal, read-back, rollback, recovery, and the history trim (16 per kind). | `ledger/save.py`, `writer.py`, `restore.py`, `recover_all.py`, `history.py` | Reusable; full rigour stays (ADR-0072, "Integrity stays") |
| **Mirror build and publish**: the `m_*` and `r_*` tables and the v0.2.2 names. Amounts are **TEXT** in plain notation (`surface.toml:177-186`). | `mirror/core/schema.py`, `mirror/publish.py` | Reusable. Money reads cast explicitly and sum in `Decimal` (§5). |
| **Protocol v2** | `protocol/messages.py`, `contracts/engine-protocol.schema.json` | Reusable. Moves to v3 once (§2.4). |

### 1.2 Backend layering and composition root (`backend/src/app/`)

| What | Where | Verdict |
|---|---|---|
| Import-linter layers: `main → api → boot → workspaces → mirror → platform → domain` | `backend/.importlinter` | Reusable; `ops` is added (§2.2) |
| `UserContainer`, which builds `EngineJobs`, the `PlanStore` and the workspace slot | `main.py:158,311,335,345` | Reusable |
| `PlanStore` and `WritePlan`: bounded, used once, bound to one workspace, dropped on a switch, remembers used ids, `preview_hash` | `platform/plans.py` | Reusable. It gains quotas per caller class and a used-plan→change map (§2.4). |
| `submit_preview` and `submit_confirm`: plan, hash, acknowledgements, promotion guard, confinement | `workspaces/writes.py:263,303` | Reusable. **`PROMOTED` is empty**, so every confirm on a real ledger is refused today (§8: S-W2 promotes). |
| Engine jobs: the FIFO queue, the preview, save and rebuild jobs | `platform/engine_jobs/*` | Reusable |
| Error registry: code, class, message, `data_safe`, `next_step`, details | `platform/errors/registry.py` | Reusable; operations declare their codes from it |
| `QueryRunner` (ADR-0016). No route uses it yet (BL-0365). | `mirror/query.py:305` | Reusable |
| Mirror `Reader` and `pin` | `mirror/reader.py:83`, `mirror/files.py:191` | Reusable |
| Atomic replace of app files, POSIX (`O_EXCL \| O_NOFOLLOW`, sync, rename, sync the folder) | `platform/adapters/app_files.py` | Its discipline is reused by the trail writer (§3.2) |
| uuid7 ids | `platform/adapters/ids.py` | Reusable for `change_id` |

### 1.3 API edge and read routes

| What | Where | Verdict |
|---|---|---|
| Caller gate: `Host`, `X-FT-Token`, 1 MiB body limit, outermost | `api/callers.py` | Reusable. It gains the agent token, admitted on `POST /mcp` only (§4.2). |
| Envelope, route-scope check, offline OpenAPI export, contract rules, `GatedRoute` | `api/envelope.py`, `routes.py`, `contract.py`, `workspace.py` | Reusable |
| **Read routes** `GET /api/w/{ws}/ledger/errors` and `/version` | `api/ledger.py` (147 lines), `api/version.py` | **Not a template.** Each hand-codes about 80 lines of edge: gate re-ask, thread, same-open check, unavailable mapping, encoding. The dispatcher (§2.3) does this once, and both become operations. **Done in S0228:** both are operations (`ledger.errors`, `workspace.version`; `app.status.operations`) run by the dispatcher (`app.ops.dispatcher`); the two route files are deleted. |
| App lifecycle routes: boot, switch, quit, workspaces, health | `api/*.py` | Kept as routes; they are not domain operations |

### 1.4 Generated client and data layer (frontend), reusable

- `createApi` (`api/client.ts`): unwraps the envelope, raises `AppError`, passes the signal, checks the workspace, sends the token, and never retries a `post`.
- Keys from the declared scope (`api/keys.ts`, `keys.gen.ts`), and `readQuery`.
- Brands and `decode.gen.ts`, the version tracker (`api/versions.ts`), the bounded `QueryClient`, and `fencedRead`.

### 1.5 UI primitives (`components/app/`, S0197-S0203), reusable

- **Components:** ConfirmDialog with ConfirmHost and `useConfirm`, DialogShell, ErrorDialog with ErrorHost, ToastHost with `useToasts`, FormField with `useFieldErrors`, QueryState with `useQueryState`, EmptyState, ErrorState, UpdatingNote, PageTabs, IconButton, DestructiveButton, PopupLayer, `useUnsavedGuard`.
- **Shell:** NoticeBand (the band), NotificationPanel and NotificationsButton (the bell), PageSearch, the keymap and ShortcutsDialog (INV-33), and the dev gallery.
- **Missing:**
  - money and number formatting (`domain/` has only `brands.ts`);
  - `features/` and `catalog/`;
  - TanStack Table and Virtual (not installed);
  - `/w/:ws/` routes (`router.ts` maps all nine pages to `EmptyPage`; the shell takes `ws` from the boot or switch answer, `AppShell.vue:106`).

### 1.6 Workspace open and switch, reusable

- Boot: recover-all first (INV-32), then the open of `--workspace` (`boot/sequence.py`, `boot/opening.py`).
- Switch (`boot/switching.py`), registry and switcher list.
- "Open folder…" and Locate (BL-0102) are not needed by the first lanes.

### 1.7 Gates, and git configuration as read

- **T0 pre-commit:** staged guard, privacy scan, generated headers, ruff and eslint, failing closed when a package's tools are missing.
- **Pre-push** (`check_push.py`): every pushed ref is HEAD, the tree is clean, and no replace objects exist.
- **Structure checks:** import-linter, eslint-boundaries, route scope, `contract_problems`, `check_generated.py`, the engine boundary, the write corpus.
- **Guard hooks** (`.claude/hooks/guards.py`): `guards.REPO` is the checkout the hook file lives in. The hooks that run are the session's project folder's (`$CLAUDE_PROJECT_DIR` in `.claude/settings.json`; §7.3). They refuse any use of the live data folder and writes into the legacy and release/0.2.x worktrees, each named, writes to `core.hooksPath` and to `.git/config` or a worktree's `config.worktree`, and `--no-verify`. They do not refuse a write outside the checkout (corrected in S0218; §7.3).
- **`.git/config`:** `core.hooksPath = .githooks` (relative) and `extensions.worktreeConfig = true`.

### 1.8 What the owner cannot do today

The Tauri window starts no sidecar: only `shell/src-tauri/src/smoke.rs` spawns a process (BL-0095 and BL-0324 are M2 steps 10 and 12). The acceptance harness runs the app for tests (`scripts/acceptance/launcher.py`, with the token set by `addInitScript` in `frontend/e2e/harness/fixtures.ts:131`). The owner chose a dev launcher (§10 B), which is slice S-L. **Built in S0216:** `python3 scripts/dev_launch.py --workspace <folder>`, or `--from-ledger <main.beancount> --workspace <new folder>` to copy a ledger in first through the product's `copy` job (`backend/scripts/copy_in.py`); its `--help` is the owner's guide. Since S0253 (BL-0411) it asks the system for Vite's loopback port before the sidecar starts and tells the sidecar the page's origin (`--ui-origin`, §2.4).

### 1.9 v0.3 evidence: what not to repeat

- **The AI was a parallel application.** Tools imported router internals, validators disagreed, writers had no server gate, and there were 21 hand-written schemas (L6-04, L6-13, L1-06, L5-03, L6-03, F20).
- **Parsing ran in the browser** (L4-03).
- **No dedupe or reconcile at commit** (L4-02, L4-04).
- **Lists were capped at 1000 rows and filtered client-side** (L8 H1-H3 and B11, L2-12).
- **No audit trail** (L10-16).

---

## 2. The operations contract

### 2.1 Declaration

Each slice declares its operations in one file, `<slice>/operations.py`. The declaration is data; its body is a plain function over the slice's use cases.

```python
# backend/src/app/transactions/operations.py   (no fastapi import: a rule, §2.2)
ADD = propose(
    name="transactions.add", version=1, mutator="txn.add",
    summary="Propose adding one transaction. Nothing changes until changes.apply names the plan.",
    input=AddTransaction,
    errors=(E.ACCOUNT_NOT_OPEN, E.TRANSACTION_UNBALANCED, E.WORKSPACE_NOT_READY, E.PLAN_QUOTA),
    run=usecases.plan_add,          # (ctx, inp) -> EngineRequest | DomainError
    describe=usecases.describe_add, # (inp) -> plain-language summary, from the input, never from an LLM
)
LIST = query(name="transactions.list", version=1, input=ListTransactions, output=Page[TransactionRow],
             errors=(E.CURSOR_STALE, E.CURSOR_MISMATCH, E.MIRROR_UNAVAILABLE), run=usecases.list_page)
OPERATIONS = (ADD, LIST)
```

**The fields of `Op`** (frozen):

- **`name`**: `area.verb[_object]`, a domain word, never a screen.
  - The registry refuses a name whose MCP form (`.`→`_`) collides with another, is longer than 64 characters, or falls outside `^[a-z0-9_.]+$`.
- **`version`**: an integer.
  - Additive changes stay in place: a new optional input with a default, or a new output field.
  - A breaking change is a new name (`…_v2`), and the old name stays until the next minor release.
  - `oasdiff` and the `operations.json` diff catch an unlabelled break.
- **`kind`**, a closed set:
  - `query`: reads the mirror or config, no effect;
  - `propose`: makes a plan, writes nothing;
  - `stage`: machine-local working state only, such as import sessions or review marks;
  - `apply`: only `changes.apply`.
  
  A ledger or config write is reachable only through `propose` and then `changes.apply`.
- **`scope`**: `ledger`, `config` or `app`.
- **`input` and `output`**: Pydantic models with `x-ft-type`.
  - A `query` whose input is flat (scalars, enums, lists of scalars) is served as `GET`.
  - A query with free text that does not belong in a URL (`query.sql`) is declared `transport="post"` and served as `POST` with `x-ft-writes: none` (§2.3).
- **`errors`**: declared codes.
  - Tests and dev builds assert that every raised code is declared.
  - Production answers an undeclared code as `INTERNAL`.
- **`idempotent`**: follows from the kind.
  - `query` is idempotent.
  - `propose` makes a new plan each call.
  - `stage` is keyed by its session id.
  - `apply` is used once, and a repeat answers the trail's status (T1, §2.4).
- **`agents`**: whether the op is offered to agents; `True` by default.
- **`run`**: receives an `OpContext`, never a FastAPI or MCP object.

**`OpContext`:**
- `ws` (the admitted `WorkspaceContainer`);
- `read()` (a pinned `Reader` and `QueryRunner`; built in S0230 as `OpContext.read()` over `WorkspaceContainer.pinned()`: one pin, one `meta` read and one floor raise per call, every read of the call from that generation, whose `ledger_version` the answer carries);
- `jobs`, `plans`, `clock`, `ids`, `trail` (the port);
- `caller: Caller(kind: window | agent | assistant, client: str | None "as claimed", conversation: str | None)`.

### 2.2 Where it lives (T10)

```
backend/src/app/
  ops/             KERNEL: Op, kinds, OpContext, Caller, Proposal, Page[T] + cursor codec, Registry (explicit
                   tuple), Dispatcher, guard.py (the reconciled-balance classifier, pure)
  platform/trail.py          the TrailStore port (protocol) and the record types
  platform/adapters/trail_files.py   its adapter (§3.2)
  changes/         SLICE (shared): operations.py and usecases.py for changes.apply/get/list/propose_undo/
                   mark_reviewed
  query/           SLICE (shared): query.schema, query.sql
  <slice>/operations.py      each vertical's declarations
  mcp/             EDGE, framework-free: JSON-RPC handling over plain dicts and `mcp-types` models; no fastapi
  api/ops_routes.py, api/mcp_route.py   EDGE: the generated op routes, and `POST /mcp`, which hands the body to app.mcp
  main.py          REGISTRY = Registry(changes.OPERATIONS + query.OPERATIONS + …)
```

- **Layers:** `main → api → mcp → slices → ops → boot → workspaces → mirror → platform → domain` (`boot` sits under `ops`, as built in S0228). Slices stay independent. `api` and `mcp` read only the registry. Every top-level package is a layer or a named exemption, and the slices' line is exactly what the edge may not import (S0230, `tests/architecture/test_contracts.py`).
- **No fastapi below `app.api`**, checked by import-linter. This replaces each slice's planned `http.py` and `capabilities.py` (ARCHITECTURE §2.2) with one file.
- **As built:** `changes/` holds `operations.py` (`changes.apply`, `get`, `list`, `set_aside_damaged` and, since S0254, `mark_reviewed`) and `activity.py` (the list's and the marks' pure rules); the use cases are `app.workspaces.applies.WorkspaceApplies` (the workspace's container reaches them), not a `usecases.py`. `propose_undo` is S-W2's.
- **ARCHITECTURE §2.2 and §2.4 are amended in S-O** (done in S0228; the slices `status/` and `query/` hold the first operations, and `guard.py` joins `ops/` with S-W1).

### 2.3 How the clients are derived

| Client | How | Generated |
|---|---|---|
| **HTTP** | `api/ops_routes.py` makes one `GatedRoute` per op. A `query` is `GET /api/w/{ws}/ops/<name>?…` (app scope: `/api/ops/<name>`). A `query` with `transport="post"`, a `propose` and a `stage` are `POST …/ops/<name>` with `x-ft-writes: none`. `changes.apply` is `POST …/ops/changes.apply` with `x-ft-writes: ledger`. The Dispatcher runs: gate → container → worker thread (EP-25) → `run` → re-ask the gate → envelope with the pinned `ledger_version` → bytes. | `openapi.json`, `openapi.ts`, `keys.gen.ts`, `decode.gen.ts`, all as today |
| **Catalogue** | `contracts/operations.json` holds name, version, kind, scope, hints, schemas, errors and description, held by `check_generated.py`. Since S0230 each schema is self-contained (the input as validated, the output as written, each with its own `$defs`), and the entry is the operation's own form: the MCP `inputSchema` adds `workspace` to a workspace operation's input, and the registry refuses an input field of that name. | yes |
| **MCP** | `tools/list` comes from the registry (`agents=True`). The tool name is the op name with `.`→`_`. `inputSchema` is the op's input plus `workspace`, and `outputSchema` is its output. `tools/call` runs `Dispatcher.call` **in process**. | at runtime; a snapshot test against `operations.json` |
| **Built-in assistant** | Pydantic AI tools from the same registry (ADR-0034) | **(waits)** |
| **Frontend** | Thin `readQuery` calls per feature, and one `useProposal` (§6). A `POST` query (`query.sql`) is a plain call, not a cached query. | types are generated |

`ledger.errors` and `workspace.version` become operations, and their hand-written routes are deleted. This proves the dispatcher.

### 2.4 Propose → plan → apply, through the existing core

**1. Propose.**
- `run` validates the input against the mirror and returns the mutator's engine request.
- The dispatcher calls `submit_preview` (`writes.py:263`). The engine runs the producer and `contract.prepare`, and answers `Prepared`.
- **Protocol v3** adds to the answer (built in S0235, `PROTOCOL_VERSION` 3; changed and removed entries built in S0268, protocol v6):
  - `splices` per file (already computed in `Applied.splices`);
  - `account` and `date` on each `NewError` (for the guard, §3.4), each null when the entry Beancount names has none (a transaction has no one account);
  - `net_effect: [{account, commodity, delta}]`, computed in the engine with `Decimal` in an exact context, for the review's net-effect strip (D2). As built it is the whole ledger's change: per account and commodity, the candidate load's posting units summed minus the baseline generation's `m_postings` summed, so what Beancount changes as a result (a `pad`, §3.4) is counted too, and zero changes are left out;
  - `entries: [{change: added|changed|removed, key_digest, content_hash, date, flag, payee, narration, postings [{account, amount, commodity}], old?: {the fields that changed}}]`, made from the `IntendedChange`.
    - `key_digest` is `entry_keys.digest`.
    - `content_hash` is the mirror's transaction hash (`surface.toml:54`), so a row on any screen can find the change that wrote it (D3).
    - This list is the source of D2's entry table.
    - As built (S0235): it lists the transactions the plan adds, each with `tags` and `links` too and its postings as Beancount booked them (an amount left out shows the amount filled in), and is `null` when the plan does anything else, never a partial list; `content_hash` is null when no one loaded transaction stands at the entry's place (a plugin removed or copied it).
    - As built (S0268, protocol v6, BL-0401's engine half; `ledger_engine.ledger.core.effect.entries`): it lists the transactions every plan adds, removes and changes, by file then line. A removed entry carries its values before (and the digest of its key before); a changed one its values after and `old {changed, date, flag, payee, narration, tags, links, postings}`, `changed` naming the fields that differ (at least one) and only those holding their value before. Values before come from the parse of the text before and, booked, from the baseline generation's `m_postings` rows of that key digest at that file and line (`SqliteStore.booked`, read by the generation's name after the plan); values after from the candidate's load at the entry's place. An undo's edit lists a removed and an added row (owner, 2026-12-08: "Removed + Added rows"). `entries` is `null`, never cut, when the plan touches an entry that is not a transaction (owner: "No list, say so"), changes a transaction only where no listed field shows it (a price, a cost or metadata; owner: "No list, say so"), removes one and adds one that show the same in every listed field (an undo of such an edit; S0268 round 1), or the baseline's rows cannot be read. Its size is bounded by bytes, never by a count (owner: "Cap the list", "the save never fails because of the list"; S0268 round 1): the engine sends no list over 32 MiB as sent, and the sidecar keeps one only while the change's record, measured with it at the propose, stays 1 MiB below the record's 32 MiB bound (`app.workspaces.records`); over it the plan, its hash and its record have none. A changed entry's before and after are compared like for like (booked with booked, else both as written). The sidecar's codec holds `old` to `change`, the plan's hash binds both, and the trail's format 2 records them as they are.

**2. The plan is kept.**
- `WritePlan` gains:
  - `op@version`;
  - `proposer: Caller`;
  - `reason` (untrusted text);
  - `summary`, `splices`, `net_effect`;
  - `source_files [{path, sha256}]`.
- `preview_hash` covers all of them, **`reason` included**: what was seen is what is bound (ADR-0033).
- **Quotas per caller class** (T7):
  - agents get their own `max_plans` (default 4) and byte budget, so an agent's proposals never push out the window's plans;
  - over the quota, the oldest agent plan goes, per the store's own rule.
- **As built (S0238):** the fields are `WritePlan.binding` (`app.platform.plans.Binding`: `op`, `proposer`, `reason`, `summary`, `net_effect`, `entries`, `source_files`) and each `PlannedFile.splices`; the preview hash covers each one, `reason` included (a `transactions.add` input field since S0238, at most 1000 characters, never sent to the engine). `source_files` is empty for `transactions.add` (it reads no outside file). The classes are the window's and the AI callers' (an agent and the assistant together): `max_plans` 4 and 128 MB for the window, `ai_max_plans` 4 and `ai_max_text_bytes` 64 MB for the AI callers, each class letting its own oldest unclaimed plan go and keeping its own newest; a plan an apply has claimed is never let go for room (S0238 round 1, SF3). The store also keeps the **claim** of an apply (`PlanStore.claim`: the plan's change id while its job waits) and each taken plan's change id and hash (`change_of`), the used-plan → change map of §1.2.

**3. The answer is a `Proposal`:**
- `{plan_id, preview_hash, summary, net_effect, entries, diff, new_errors, ack_required, warnings, breaks_reconciled, expires_at}` (`entries` added as a shape in S0230: `app.ops.proposal.ProposalEntry`);
- `diff` is per-file hunks derived from the splices.
- **As built (S0236, `transactions.add`):** `{plan_id, preview_hash, summary, net_effect, entries, diff, new_errors, ack_required, warnings, expires_at}`. `summary` is in Finzytrack's own words from the input (no payee, narration or account); every ledger text (accounts, payee, narration, tags, links, an error's message, a file's path, the hunks, a warning naming a file) is `UntrustedText`, so agents get it wrapped; `entries` is null when the plan does more than add transactions (S0235); each new error carries `type`, `account`, `date`; `ack_required` is true exactly when there is a new error; `expires_at` is the latest the store keeps the plan (newer plans can let it go sooner). The hunks are `diff -u`'s (`app.workspaces.diff`, held to `difflib`), made from the new text and the splices; splices that do not hold together raise (no diff that is not the plan's). The plan store's new fields and per-caller quotas (item 2) are built in S0238. **`breaks_reconciled` since S0239** (§3.4's guard): `[{key, account, date, commodity, expected, actual, off_by}]`, the accounts untrusted and the amounts `Money`; computed before the plan is kept, so the plan's binding holds it and the preview hash covers it; a plan made with no guard (only the S0117 confirm's tools) holds `None` and is never answered as a `Proposal` (`INTERNAL`), so no list that was never computed claims "breaks nothing". `ack_required` is unchanged: each row is a new error, whose key the apply must acknowledge.

**4. Apply** (`changes.apply {workspace, plan_id, preview_hash, acknowledged_error_keys, reason?}`):
- **Before the queue:** `submit_confirm` runs exactly as today, checking the plan, the hash, the promotion guard and the acknowledgements. Then a `change_id` (uuid7) is allocated.
- **In the save job, after `PlanStore.take`:** the trail writes the `pending` record (T7, T8). **A failed pending write refuses the apply** with `TRAIL_UNAVAILABLE`, and nothing is saved. Then comes the save.
- **At the job's end:** the outcome is written as a second, separate record file (§3.2).
- **The answer** is `{change_id, status, link}`.
  - `status` is one of `queued | pending | applied | not_applied | unknown`.
  - `link` is the change's stable address `<ui origin>/w/<ws>/activity/<change_id>` (D9, ADR-0018), so an agent can say "Applied 40 transactions. Review or undo: <link>".
  - The UI origin is the one the sidecar is told at start: `--ui-origin` from the dev launcher (S-L), or the sidecar's own origin once it serves the bundle (BL-0324).
  - Bringing the packaged desktop window to the front from that link **waits** for the shell (BL-0095).
- **A repeat apply of a used plan** answers the same `{change_id, status}`, read from the trail, never a blind "succeeded" (T1). An agent polls `changes.get {change_id}` until the status settles.
  - Within a session, a `change_id` with no record yet is `queued`; the dispatcher keeps the in-flight ids in memory.
  - After a restart, an issued id with no record means the job never reached its pending write. That job saved nothing, so the answer is `not_applied`, with the reason "no record: not saved".
  - **Corrected in S0238 round 1** (data-safety red team F2, the orchestrator's ruling): "no record" proves "not saved" only for an id this session issued here and ended with nothing saved, which its memory knows (`not_applied` with the code). Any other id with no record in this workspace's trail (an earlier run's whose records are gone or were never written, another workspace's, a folder moved from another machine, a trimmed change) answers `CHANGE_NOT_FOUND` ("This workspace has no record of that change."), never `not_applied`. A record that is there but cannot be read, or a folder of the trail that cannot be opened, is `unknown` (V1).
- **As built (S0238, the first part of §8 row 7; the rest is BL-0406, the guard (S0239), and BL-0409, BL-0410, BL-0411):** `app.changes.operations` (`changes.apply`, the one `apply`, which the registry refuses under any other name; `changes.get`) over `app.workspaces.applies.WorkspaceApplies`. The apply runs `writes.confirm_checks` unchanged, allocates the change id and **claims** the plan with it (a second apply meanwhile answers the first's id, `queued`), and waits for the save job; in the job: the claim's take, the generation check, the pending record (`TRAIL_UNAVAILABLE` and nothing saved when it cannot be written), the save (its journal tag is the record's), the outcome record. A job that never starts (the queue refuses it, or a cancel before it starts) unclaims the plan and records nothing. The window's answer is `{change_id, status: applied}`, or the save's own refusal (its registry text), the trail holding `not_applied` with that code or `unknown` (`CHANGE_OUTCOME_UNKNOWN`, this save's journal left open, an exception after the pending record). A repeat of a claimed or used plan answers `{change_id, status}` (§3.2's rule below) when it names the same hash, else `PREVIEW_STALE`; `PLAN_ALREADY_CONFIRMED` is not answered by it. Agents and the assistant stay refused `AGENT_APPLY_NOT_YET` at the dispatcher's step 1 (T2; the tool `changes_apply` is listed, `destructiveHint`). `link`, `--ui-origin` and `MCP_WAIT`: built in S0253 (below). No workspace carries a test-copy mark before M3 (`applies.no_mark`), so every product apply is `UNPROMOTED_MUTATOR_ON_REAL_LEDGER` until S-W2.
- **Declared errors** (as built in S0238, rounds 1-2; `contracts/operations.json` is the list): `PLAN_EXPIRED`, `PLAN_UNKNOWN`, `PREVIEW_STALE`, `ACK_REQUIRED`, `ACK_UNEXPECTED`, `UNPROMOTED_MUTATOR_ON_REAL_LEDGER`, `AGENT_APPLY_NOT_YET` (T2, §8; the dispatcher answers it before the operation), `ENCRYPTED_FILE_NOT_EDITABLE`, `WRITE_REFUSED_CHECK_FAILED`, `LEDGER_EXTERNALLY_CHANGED`, `WRITES_PAUSED`, `WORKSPACE_NOT_READY`, `CHANGE_NOT_SAVED`, `CHANGE_OUTCOME_UNKNOWN`, `ENGINE_QUEUE_FULL`, `ENGINE_STOPPED`, `ENGINE_UNAVAILABLE`, `JOB_CANCELLED`, `TRAIL_UNAVAILABLE`, `CHANGE_NOT_FOUND`, and every workspace operation's implied codes (`WORKSPACE_NOT_OPEN` among them). `AGENT_ACCESS_OFF` is the dispatcher's caller policy, answered before any operation. `WRITE_REFUSED_UNINTENDED_CHANGE` is the propose's (the apply never re-plans). `PLAN_ALREADY_CONFIRMED` is not answered: a repeat answers the change's `{change_id, status}`.

**5. Direct save** (ADR-0038 amendment of 2026-12-03). The window's ⌘S may combine preview and confirm when there is nothing to acknowledge and no changed row is off screen; otherwise the review opens and saves only on a press of its button, "Save with N warnings ⌘↵" (§6, ProposalReview). Agents always make two calls, a propose and then `changes.apply` naming the plan (INV-13); when they ask the user first is §4.4's rule.

**What an agent cannot do:** send a change itself. It sends an id, a hash, the acknowledgements and a reason.

**Sync or job id under MCP client timeouts** (review question 1). Decided:
- **`query`, `propose` and `stage` calls are synchronous.**
  - The preview targets about 5 s at 54k entries (ADR-0008); common clients time a tool call out at about 60 s.
  - If a client times out anyway, the job still finishes, and its plan simply expires unused. That is harmless, and a stated limit.
- **`changes.apply` waits at most `MCP_WAIT`** (a setting, default 25 s; a protocol constraint, not a work budget). Then it answers `{change_id, status: queued|pending}`.
  - The save is never cancelled by that answer.
  - The agent polls `changes.get`, which is the T1 path.
  - **As built (S0253, BL-0411):** `WorkspaceApplies.agent_wait` (`MCP_WAIT_S`, 25 s) for every caller but the window (an agent or the assistant); the window waits for the save. Past it, the answer is the change's status of that moment by the status rule (`queued` or `pending`; the ended status if the job ended meanwhile). A queued job that never starts (a cancel, a switch, the scheduler's close) ends its change `not_applied` with that code, and the plan may be applied again (one daemon thread per early answer waits for the job's end); the window's path ends such a change the same way. A job the queue refuses at its submit was named to no one: its change is forgotten (round 1, RT-1), so refusals never push a real change out of the session's memory. Every answer carries `link` (`app.workspaces.applies.change_link`), null without `--ui-origin`; `app.main` takes only `http` or `https`, a loopback host and an optional port, so a link never names another machine. Reachable by agents once U2-11 removes `AGENT_APPLY_NOT_YET`.

### 2.5 Fine-grained and task-level operations

- **Fine-grained ops** map to one mutator or one read.
- **Task-level ops** are a `query` or a `propose` that composes cores of the same slice, and **produce exactly one plan**: one change set, one Undo.
  - Example: `reconcile.propose_fix` → one `recon.proceed` plan.
- Agents see both kinds. Capability profiles (ADR-0033) **wait** for the built-in assistant.

### 2.6 Tests: operations are tested directly

- **Core:** unit and property tests.
- **Operations:** `Dispatcher.call(name, ws, input, caller=TEST)` runs on a copy of a demo ledger with a real engine (the `test_main.py` and harness fixtures), with no HTTP or MCP in between.
- **`@pytest.mark.op(name)`:** an architecture test fails when an op has no marked test, or raises an undeclared code. This is the `error_code` marker pattern.
- **One parametrised test per adapter**, checking that the HTTP route, the MCP tool and their errors are generated for every op.
- **Mutators get full rigour:** the D1 corpus, the fault tests, and the oracle where a v0.3 endpoint exists (BL-0001).

### 2.7 Examples

**`transactions.add`** (propose)
- **Input:** `{workspace, date: CivilDate, payee?, narration, postings: [{account, amount?: Money, commodity?}] (2+, at most one amount left out), tags?, links?, reason?}`.
- **Refused before planning:** an account the ledger does not know (INV-15: never invented; checked against the mirror's accounts, BL-0400). As built (S0236): every posting's account must be declared (an `open`, `m_accounts`) in the generation the call pinned, compared byte for byte (no case folding, no Unicode normalizing), else `ACCOUNT_UNKNOWN {accounts}`; the engine then plans on that same generation (a publish between is `WORKSPACE_NOT_READY`). The input's shape is refused `VALIDATION_FAILED` at its field (an amount in plain notation, at most 64 digits, never `-0`), and so is a request the engine's producer refuses (names with invisible characters or not in NFC, text Beancount reads otherwise).
- **Listed, never refused** (ADR-0067 decision 2, as `txn.edit`'s row; corrected in S0235 round 1, V-F7): a transaction that does not balance within tolerance, and an account not open on `date`. Each is Beancount's `ValidationError`, a new error in the `Proposal` that the user (or the agent, §4.4) acknowledges to save anyway (`ack_required`).
- **Mutator:** a new intent row **`txn.add`**: kind add, edits insert, "exactly one transaction built by the domain builders" (built in S0235: `ledger_engine.ledger.core.txn_add`).
- **Output:** a `Proposal`, for example `net_effect: Expenses:Food +45.00 USD; Liabilities:Card −45.00 USD`.
- **Bytes it protects:** the routed insert file only.

**`import.parse_file`** (stage; lane A, shown to fix the shape)
- **Input:** `{workspace, file: {path} | {upload_id}, anchor_account?, rule?, reason?}`.
- **Behaviour:** ADR-0027's pipeline. The session is spilled to `local/<key>/import-sessions/`. The file's raw text is never sent back.
- **Output:** `{session_id, anchor_account, buckets (INV-14), statement {opening?, closing?, as_of?, check}, drafts_page: Page[Draft]}`.

**`reconcile.find_gaps`** (query, task-level; lane A)
- **Input:** `{workspace, session_id, closing_balance?, as_of?}`.
- **Behaviour:** looks from the last `balance` assertion to `as_of`, and matches one-to-one.
- **Output:** `{ledger_balance, statement_balance, matched, missing_in_ledger, missing_on_statement, amount_differs, pending_before_as_of, residual, assertion_offered, why_not?}`, all computed in `Decimal`.
- **Next step:** `reconcile.propose_fix` → `recon.proceed`.

---

## 3. The activity trail and Undo

### 3.1 What a change set records

- `change_id` (uuid7, also unique across restarts) and `at` (the injected clock).
- `workspace`: the key and the lineage.
- **`proposer` and `applier`** (review question 4), each a `Caller` (`kind`, `client` "as claimed", `conversation`). An agent may propose and the human apply, or the reverse.
- `why`: `reason` (untrusted) and `summary`.
- `what`:
  - `op@version`, `mutator`, `target: ledger | config`;
  - per file `{path, pre_sha, post_sha, splices}`, where splice offsets are code points of the decoded text;
  - **the entries and accounts it touched** (D3): the plan's `entries` list and the set of accounts;
  - `net_effect`, the acknowledged keys, `breaks_reconciled`.
- `from`: `source_files`.
- `plan_id`, `preview_hash`, and **the save's journal tag** `<session>-<job>`.
- `undoes`, the changes an undo's own record undoes (format 2, S0256; empty for any other change; a format-1 record's `undo_of`, when set, is read as `undoes` of that one change).
- `undone_by` is **not stored**: it is derived from the records whose `undoes` names this one (T8; the rule is S-W2's, S-U2 B.2 item 7). **As built (S0261, W2a):** `app.changes.undone.undone_of`, below in §3.3.
- **As built (S0238, S0239, S0240):** the pending record is format 1 with `breaks_reconciled` a required key since S0239 and `seq` since S0240 round 1 (the change's place in the trail: the save job, which runs one at a time, gives one more than the highest the trail holds, remembered per workspace for the session; the list orders by it, never by the clock, which can step back); a record written before either lacks it and reads `Unreadable` (`unknown`), a stated limit: none exists outside tests, since no workspace is a test copy before M3 and nothing is promoted. A change id is a uuid7's shape (S0240 round 1, RT-3): the writer refuses any other, and the scan lists no other name.
- **As built (S0256, S-U2 U2-1, T1): format 2 and the read by version.** Every pending record is written in format 2 (`trail.PENDING_FORMAT`; outcomes stay format 1): format 1's keys without `undo_of`, plus `undoes` (the changes it undoes; empty until S-W2), each entry's `change` (`added`, `changed`, `removed`) and `old` (a changed entry's earlier values, only the fields that changed, present exactly for a changed entry: BL-0401's record half), `diff` (per file, the hunks the proposal showed, from the plan's files), `acknowledged_errors` (each new error saved anyway: key, type, message, account, date) and `account_kinds` (account → canonical kind for the net effect's and the broken balances' accounts, from the mirror the propose pinned, ADR-0024; kept beside the plan with the errors' texts, not in the preview hash, since the propose does not show them). The codec reads the `format` first: **format 1** as before, format 2's fields null, its entries `added`, its `undo_of` as `undoes` of that one change; **format 2** strictly; a format above the newest it knows is **newer** when it holds the envelope every format keeps (its kind, change id, an `at` with an instant in UTC and, for a pending record, a `seq`), whatever else it holds; anything else stays `Unreadable` (damaged). The envelope, the record size bound and the pair's order (the pending record first) are the contract later formats keep. A newer record is never damaged, never set aside and never trimmed (a change with one counts toward the bound and holds its place; the others around it are trimmed as before); numbering counts its `seq`; the list shows a newer pending record as a row with its time and `newer: true` (no change, selected only by the time filters and `reviewed`; the outside-change chains restart after it unless it was not applied), and a readable record beside a newer outcome as its change with status `unknown` and `newer: true`; `changes.get` answers `newer` and, for a newer pending record, no record. Stated: an outcome alone is damage whatever its format, and a newer outcome beside a damaged pending record is set aside with it. Golden records of each format: `corpora/trail/` (EP-14). A 1000-entry import measured about 0.53 MB as format 1 and 0.66 MB as format 2 (+26%: the diff repeats the inserted text).

### 3.2 Where and how it is stored (decision C: machine-local, ADR-0017)

**Placement.** `app_local_data/local/<key>/activity/`, the same class of file as journals and backups.

**Files.** Two per change, each created once and never rewritten:
- `<change_id>.pending.json`, written before the save;
- `<change_id>.outcome.json`, written with `applied` or `not_applied` at the job's end, or at the next open by settling (below). An `unknown` ending writes none since S0259 (S0244's F-C): the pending record alone reads `unknown` until settling proves an outcome.

The review mark of §6 is a third, empty marker, `<change_id>.reviewed`. **As built (S0254, S-U2 U2-3, T4; fix round 1):** only `changes.mark_reviewed` makes it, from the window (`agents=False`: an agent marking its own change would hide it from "Not reviewed"). It takes `{change_ids}` (1 to 1000) or the list's filters with `through` (the changes they select at or before that change's place, never one applied after the press) and `skip_flagged` (JSON `true` or `false`, null when not sent, which is true: Mark all leaves the changes not yet reviewed that broke a reconciled balance, D2; every field but the shape's own is null by default, so the window's ids body is `{change_ids}` alone), chosen from the list's own scan without the trail's lock (failing closed as the list does); an id not in the trail is `CHANGE_NOT_FOUND`. Under the trail's lock (`ChangeMemory.records()`, as the set-aside's moves) the folder is listed once; only a change whose pending record is still listed is answered at all (one the trim deleted meanwhile is in neither count and gets no marker; the window's own saves, reviewed by rule, are counted by the same rule, never made; a change whose marker the scan saw goes to the create like any other, so it is counted from the marker on disk, never from the scan's word: S0254 fix round 2). Each other chosen change gets its marker, `O_CREAT | O_EXCL | O_NOFOLLOW`, 0600, empty, with no file sync; the folder is synced once after the batch, and when that sync fails each marker made is answered as it reads back (no takeback), so the answer is what is on disk when it is given. An existing entry is already reviewed only when it is a regular file listed under the marker's exact name (on a volume that ignores case, `<id>.REVIEWED` is "not marked", as the scan reads it); any other entry (a folder, a link, a FIFO) or a create the system refuses is "not marked" and never written through. On Windows the marker is made `FILE_CREATE` as itself (any entry, a reparse point included, refuses) and the folder flushed once (S0246's form). A folder that cannot be written answers every change to make "not marked" and the window's own saves in neither count (not `TRAIL_UNAVAILABLE`, whose text tells a save's outcome). "Marked" means on disk when the answer is given, maybe not yet durable (accepted by the orchestrator, S0254 round 2: a power loss can only lose it, which reads "Not reviewed" again). It answers `{marked, not_marked, left_flagged}` (`marked`: reviewed now, by this call or before it). No record is ever opened, moved or removed. Stated: a marker a crash loses before or after a failed folder sync shows its change "Not reviewed" again on the next list (the safe direction).

**The writer** (`platform/adapters/trail_files.py`, T8):
- It makes `local/<key>/activity/` if missing, through the app folder's checked descriptor (`AppFolder.open`). It refuses a link at any component (`O_NOFOLLOW`, an identity check per folder) and syncs each folder it made.
- Each file is created with `O_CREAT | O_EXCL | O_NOFOLLOW` and mode 0600. It is written whole and synced, then its folder is synced. An existing name refuses, so a `change_id` collision can never overwrite a record.
- The POSIX discipline is `app_files`'.
- **On Windows (S0246, BL-0407; owner, 2026-12-05: "the trail on Windows is needed for parity"):** the same rules, written once over a folder port with a POSIX and a Windows form (`trail_files`' `_Folders`), with ADR-0069's calls as `app_files`' Windows path (S0185): the app folder held without delete sharing and its identity checked; each trail folder made `FILE_CREATE` and opened relative to its parent's handle as itself (`FILE_OPEN_REPARSE_POINT`), held without delete sharing, a junction or any reparse point refused (`ELOOP`); a record made at `<record>.part` (`FILE_CREATE`, sharing reading only), written whole, flushed, then **renamed to its name through the handle that wrote it without `ReplaceIfExists`** (the engine's exclusive rename: an existing name refuses, untouched; no hard link needed), the folder flushed; a record read as the entry itself (a folder or a reparse point at its name, or a file over the bound, is damaged; any other error opening or reading it passing); the folder listed through its handle; the set-aside's moves exclusive renames of the entry itself; the trim's removals of the entry itself. An app folder on a network share refuses every write, set-aside and trim before any effect (`TRAIL_UNAVAILABLE`, as `app_files`); reads and the list are not refused. FAT32, exFAT and ReFS take the same steps (ADR-0069; owner, 2026-12-05, answering S0246's brief: "Keep ADR-0069 (Recommended)"), with engine-jobs §6.8's "Limit (Windows durability)". Stated limits on Windows: on FAT32, exFAT and ReFS (no POSIX unlink) a removal is delete-on-close, so an outcome another handle holds open (an antivirus, or Finzytrack's own unlocked list read) keeps its name until it is closed, and a power cut then leaves an outcome alone (damaged, offered for set-aside); a junction or folder link at a trimmed change's record or marker name fails every trim (`EISDIR`) until removed by hand, as a folder at a marker's name on POSIX (only another program makes one); exFAT may answer an empty folder's listing "not found", told `TRAIL_UNREADABLE` until a record is there (not run). The Windows calls run only on the Windows runner (`tests/platform/test_trail_windows.py`, the manual CI run's `backend-windows` job); `test_trail_windows_fake.py` runs the Windows form over a model of them on every OS.

**Settling a record left without an outcome**, at open, after recovery (INV-32). Its own slice just before S-W2 (BL-0423; owner, 2026-12-05, in session, answering S0244's options: "Just before S-W2 (Recommended)"). **The evidence is the save's own journal entry, never the files** (owner, 2026-12-07, in session: "Journal entry (Recommended)", offered as: "Settle from the save's journal entry: finished becomes 'Saved', undone becomes 'Not saved', never started becomes 'Not saved' only when no later change exists, anything else stays 'Unknown'. It never records a false outcome and reads a retried save correctly. Cheaper than S1: no new engine operation."; `design/inbox/answered/20261207-settling-evidence.md`). It replaces the first design's hash rule (and S0244's S1), which an outside edit made while Finzytrack is closed (allowed, ADR-0063 amendment) could turn into a false outcome: a saved change put back by `git restore` would read "not saved".
- **As built (S0259, BL-0423):** `app.workspaces.settling.TrailSettler`, run by the open job (`app.platform.engine_jobs.opening`, `Settle`) once the open's key is known and has passed the block check, before the engine's `open` (that engine has run no user code), inside the boot's or the switch's window after recover-all, so no save races it. It scans the trail; a trail not read whole (a record that cannot be read, an outcome alone) or a folder that cannot be listed settles nothing (logged `trail.not_settled`). Each readable pending record (format 1 or 2; a newer build's never) with no outcome record of any kind, not in flight in this session's memory nor ended there with a told status (an ended `unknown` is asked), whose `journal_tag` the engine takes and which names a file, is asked of its save's journal entry through the engine's existing `save_outcome` (engine-jobs §6.6, the reading the save job makes after an engine death): `.closed` is `applied`; `.resolved` is `not_applied` (`CHANGE_NOT_SAVED`, the save job's code for it); no entry or a `.part` is `not_applied` only when no later change exists in the trail, the set-aside folder holds none (the engine keeps the newest 16 entries of each kind, S0244's F-E, so a later save may have removed it) and the engine's re-hash found every file of the change at its bytes before (round 1, the data-safety red team's RT-2: an entry or the journal folder removed from outside after the save finished reads "no entry" with the files at their bytes after); `.open`, `.kept`, an entry that cannot be read, or an entry of the save's name in a state this build does not know (a newer app's: the engine's `save_outcome` reads it `unknown` since round 1, RT-1, never "no entry") stays `unknown`. The outcome record is written under the trail's lock after the change is read again (never over an outcome written meanwhile, never beside a pending record gone meanwhile), created once. An engine refusal or an answer that breaks the protocol leaves that change `unknown`; a failed write is logged; none refuses the open. An engine failure stops settling and loses the job's engine, so that open ends `ENGINE_STOPPED` with Try again (§5.3 of engine-jobs); the workspace is remembered for the session (`ChangeMemory.stop_settling`), so its next open, the Try again included, settles nothing and opens (round 1, the verifier's F1); the call is sent uncounted (no stop toward the client's restart bound). Every save of a change has its trail record (the premise of "no later change"): the save job is queued only by `changes.apply` after its pending record (`writes.submit_confirm` has no product caller; a test pins it), and a new save path must write its pending record first. Lines are counts only: `trail.settled {applied, not_applied, left}`, `trail.not_settled {why, errno}`. A retried save (S0244's F-D) is told truthfully: the cut-off change is settled at the open before the retry exists, and each save has its own entry. Stated limits: a change whose entry the engine's history trim removed before the next open (16 or more later saves: only after an engine death in a session that went on saving), one recovery kept unfinished (`.kept`), one with no entry beside a later or a set-aside change, and one with no entry whose files were edited since or cannot be read stay `unknown`; after an engine failure while settling, one open ends with Try again and the workspace's changes stay `unknown` until the next start; an entry removed from outside together with every file put back at its bytes before (two outside edits, one in Finzytrack's own app folder, ADR-0062) would still read "not saved".

**As built (S0238):** `app.platform.trail` (the port, the record types, a strict codec: anything that is not one record of the change is `Unreadable`) and `app.platform.adapters.trail_files` (POSIX: `local`, `<key>` and `activity` each made if missing and opened `O_DIRECTORY | O_NOFOLLOW` from the app folder's checked descriptor, each folder made synced in its parent; a record created `O_CREAT | O_EXCL | O_NOFOLLOW`, 0600, written whole, synced, its folder synced, removed if a step after its create fails; a change id and a key must match `[0-9a-z][0-9a-z-]{0,63}` before any file call; a record over 32 MiB refuses; the fields a record gives that reach an agent bare (a digest in lower-case hex, a real calendar date, an amount in the wire's plain notation, `app.domain.money.PLAIN_NOTATION`, no digit cap) must have their shapes, else the record is `Unreadable` (round 1, SF2); a flag and a commodity are read as text with no control or separator character and answered as `UntrustedText`, so the sidecar judges no Beancount syntax (simplified in round 2, R2-1: the round-1 grammar refused records written from valid ledgers); on Windows the same rules since S0246, BL-0407, above). **The status** (`changes.get`; this session's memory read first, then the trail): the outcome record's; a change this session ended (its outcome record could not be written); a pending record (or one being written) while the change is in this session's memory: `pending`; a pending record otherwise (or one that cannot be read): `unknown` until settling at the next open proves an outcome (S0259); no record while queued: `queued`; no record of a change this session ended with nothing saved: `not_applied` with its code; no record otherwise: `CHANGE_NOT_FOUND` (S0238 round 1, F2). A repeat apply of a plan whose change the plan store remembers (issued here this session) answers `not_applied` when the memory has forgotten the change and the trail has no record of it (round 2, R2-2). Only a name that is not there is "no record": a folder of the trail that is there but cannot be opened (a link, a file, a permission taken away, no descriptor left, an I/O error, the app folder replaced) makes both records `Unreadable`, so `unknown` (round 1, V1). The trim (BL-0410, S0244) keeps this rule: a trimmed change is "not found", never "not applied".

**Bound** (INV-10). The trail keeps the newest 1000 changes **and at most 256 MB in all** (owner, 2026-12-05, in session, answering S0244's options: "1000 changes, 256 MB (Recommended)"; it replaces the first design's "1000 changes or 365 days, whichever keeps more, and 256 MB": a time rule needs the trail's times, which can step back with the clock, and "Clear activity older than…" below gives the user a cut by date).
- Both limits are settings (`trail.TrailPolicy`: `max_changes` 1000, `max_bytes` 256,000,000).
- The trim runs **at the first save of each session in a workspace**, inside numbering's read of the trail and under the trail's lock (the orchestrator, S0244, "W1"): it deletes only changes of earlier sessions, so a repeat apply never answers "not applied" for a change of this session (S0238 round 2, R2-2), and no save of the session races it. Oldest first by place (`seq`), the newest always kept; a change whose save's record name carries this session is never deleted, even when numbering reads the trail again in a session (after the memory forgot the workspace's place).
- **As built (S0244, BL-0410):** `trail.trimmed` chooses (pure): the newest run of changes that fits both bounds is kept, every older change goes, except this session's. A trail not read whole (a record that cannot be read, an outcome alone, a review marker that cannot be told) is never trimmed: a damaged record or an outcome alone until the set-aside moves it; a record whose read failed for a passing reason until a later read passes; a review marker that cannot be told (something other than a file at its name, which only another program or a disk fault in the app folder can make, ADR-0062) for good, since the set-aside never moves a marker alone (stated below; S0244's data-safety red team). `TrailStore.trim` deletes each change's outcome and review marker, syncs the folder, then deletes its pending record and syncs again, so a stop or a power loss leaves a pending record alone (`unknown`), never an outcome alone (damaged); a failure before the pending records go deletes none of them. In the same pass it removes the leftover temporary files `<change_id>.pending.json.part` and `<change_id>.outcome.json.part` a crash mid-write left (the orchestrator, "P1"), and nothing else; `set-aside/` is never touched. The trim is housekeeping: one that cannot run is logged (`trail.not_trimmed`) and the save goes on. A trimmed change is `CHANGE_NOT_FOUND`, never "not applied". Stated limits: within one session the trail may pass the bound by that session's own changes; a list or `changes.get` that reads a change while the trim deletes it may see its pending record alone (`unknown`) for that moment; a damaged record stops the trim until it is set aside (the list refuses meanwhile and offers the set-aside); a damaged record's bytes do not count toward the size bound.
- **The set-aside folder is never trimmed** (owner, 2026-12-05, in session: "Never trim, state both (Recommended)"). Stated with it, S0240 round 5's two leftovers: a set-aside that fails after making a change's folder leaves the folder empty, so after 100 such failures that change can no longer be set aside (DS5 F1); a folder with no permissions put at a record's name is told as a passing error, so it is never set aside (V5 F2). Both need a disk fault or another program writing in Finzytrack's app folder (ADR-0062). Of the same family (S0244's data-safety red team): a review marker that cannot be told stops every later trim, and the set-aside never moves a lone marker, so the trail then grows past the bound.
- A record holds about 1 KB per entry, so a 1000-entry import is about 1 MB.
- A trimmed change loses its Undo, and the Activity page says so. That is a stated limit.
- The user can also clear older changes by hand: Settings, "Clear activity older than…", which first says "removes N changes and their Undo" and asks to confirm (CAP-SET-ACTIVITY-CLEAR, the Settings lane; owner, 2026-12-03: "Yes, add it.").

**Finding changes** (D3). `changes.list` filters by `account`, `since`, `until` (aware times; `date_from`/`date_to` until S0240, Decisions), `client`, `kind`, `flagged`, `reviewed` and `entry` (a `content_hash` or `key_digest`).
- It scans the bounded record files.
- An in-memory index per open workspace, built at open and kept up to date, comes only if S-W1b measures the scan as slow.
- "Show in Activity" on a transaction or a balance passes its `content_hash`.
- **As built (S0240, BL-0409):** `changes.list` (`app.changes.operations`, the rules pure in `app.changes.activity`, the scan `TrailStore.scan` in `trail_files`) answers `Page[ActivityRow]`, newest first by the change's place in the trail (`seq`, §3.1; S0240 round 1, V2: never the clock), each row a change `{change_id, status, code, proposer, applier, reason, summary, net_effect (the first 20 in the server's order, each with its `account_kind`; S0251), net_effect_more, breaks_reconciled (a count; null: not checked), entries (a count), reviewed}` or an outside row (below). The status is `changes.get`'s rule (one function). **Fail closed** (S0240 round 2; owner, 2026-12-05, answering the orchestrator after two review rounds each found new edge cases in listing around unreadable records: "Fail closed (Recommended)"): when a trail folder cannot be opened or listed, or a record cannot be read for a reason that may pass (no descriptor left, a permission, an I/O error: S0240 round 4, V4-1), `changes.list` answers `TRAIL_UNREADABLE` (retryable; "Try again in a moment. If it keeps happening, copy the diagnostics and report a problem."); when a change has a damaged record (not a regular file, a link, over the size bound, or bytes that do not decode; or an outcome with no pending record: `trail.damaged`), `TRAIL_RECORDS_DAMAGED` (S0240 round 3; not retryable: waiting does not mend a record; next step "Set aside the damaged change records, then show the list again."), never a list around it. Numbering a change refuses the apply with `TRAIL_RECORD_UNREADABLE` ("Finzytrack could not read a change record in its activity list, so it did not save this change."; next step "Set aside the damaged change records, then preview the change again."; nothing saved) only when a **pending** record is damaged (its place is unknown), and with `TRAIL_UNAVAILABLE` when the folder or a pending record cannot be read for a passing reason; an outcome holds no place, so a damaged outcome or an outcome alone does not stop numbering (round 3, the owner's "Atomic + way out now"). `changes.get` of a record that cannot be read stays `unknown` (INV-22). **Atomic records** (round 3; owner, 2026-12-05: "Atomic + way out now"): the writer writes a record's bytes to `<record>.part` (a name the scan never lists), syncs them, links them to the record's name (`linkat`: an existing name refuses, so a record is still written once) and removes the temporary name, then syncs the folder; a crash leaves no record or the whole record, never a torn one, and a list while a record is written reads it absent (`pending` or the memory's status), never damaged. The writer also decodes each record before writing it and refuses one its reader would refuse (round 3, F4: the engine's protocol takes a flag of one space or a commodity with a zero-width character, which the codec refuses), `TRAIL_UNAVAILABLE`, nothing saved. **The way out** (round 3; round 4, owner, 2026-12-05: "Move only damaged records (Recommended)"): `changes.set_aside_damaged` (the first `stage`: machine-local state, no ledger byte; listed `destructiveHint`, since it moves records out of the activity list, round 4, the security red team; offered to agents, since it moves only damaged records, and an outcome whose own pending record is damaged, and no agent can damage a record) moves, read again at the move (`trail.set_aside_names`): a damaged pending record with its outcome and review marker; a damaged outcome alone, its readable pending record staying in the trail (its change then reads `unknown` and keeps its place); an outcome with no pending record, with its marker. A record whose read fails for a passing reason is never moved. The moves go into `activity/set-aside/<change_id>/` (`<change_id>.<n>` when that is taken), by `renameat` (the name moves; no link is followed), deleting nothing, and it answers `{moved}` (changes with records moved); a folder that cannot be read is `TRAIL_UNREADABLE`, a failed move `TRAIL_SET_ASIDE_FAILED` (those moved stay moved). Its scan runs without the trail's lock (round 4, the security red team); the re-reads and moves hold it, as a save job does while it numbers its change and writes its records. `changes.list` answers `set_aside`, how many changes have a record in the set-aside folder (folders of ours holding a record; null: cannot be told), so a moved record never vanishes silently (INV-22). `changes.get` of a change with no record left in the trail but one set aside (or when that cannot be told) is `unknown`, never "not found", so a repeat apply never answers "not applied" for a change that may have saved (round 4, both red teams). The window's "Set aside damaged records" is S-U2's. Filters: `account` (exactly; with `account_match: subtree`, S0250, BL-0414: the account or any account below it, the record's accounts given to the mirror's one subtree test, the transaction filter's, `listing.in_subtree`, and matched exactly against its answer, so an account's earlier changes are found under the parent its name had when the change was saved (a child renamed under an unchanged parent included; a change saved before its account moved to another parent stays under the old one: S0250 verifier L1) and a parent nobody opened works; the mirror unreadable is `MIRROR_UNAVAILABLE`, never a short list; outside rows are left out as under any account filter), `since` (inclusive) and `until` (exclusive) as aware times in place of `date_from`/`date_to` (the trail's time is an instant in UTC; a civil date has no zone: the window turns the user's day into instants; §3.3 already names `since`), `client` (the proposer's or the applier's claimed name, exactly), `reviewed`, `entry` (64 hex: a `content_hash` or `key_digest`), and since S0251 (BL-0428; S-U2 B.2 item 1) `kind` (`window`, `agent` or `assistant`: the proposer's or the applier's kind) and `flagged` (`true`: the change breaks one or more reconciled balances; `false`: every other change, one whose plan was not checked included, so the two halves partition the list; both hide outside rows, as any record filter). **The names in the trail** (S0251; S-U2 T10): the first page (no cursor) answers `clients`, the distinct claimed names of either party in the whole trail (a window party has none), newest first by place (never the clock), the proposer's before the applier's within a change, at most 50, and `clients_more` (how many more); every change counts whatever its status, and no filter narrows them; both are null on a page read by cursor (a `prev_cursor` back to the top included). **A row's net effect** (S0251; S-U2 T7, D9): ordered by the server (`activity.ordered_effect`): the accounts of the change's broken reconciled balances first (matched by account), then by `account_kind` (Assets, Liabilities, Equity, Income, Expenses; ADR-0024; a line of no known kind after them), then by name, then by commodity, by code point; the first 20 are answered and `net_effect_more` counts the rest. `account_kind` is the record's: a format-1 record holds none, so it is null (S0251, Decisions, as `changes.get` in S-U2 B.2 item 2), and the order is then broken accounts first, then names; the record's format 2 (S-U2's U2-1) brings it. **Find by entry lists every change that names the entry, with `total`:** two entries written alike share both digests, so a client never says "the change" where there may be two. **`reviewed`** (D1): true when the window applied the change (the person pressed Save) or its `<change_id>.reviewed` marker is a file; null when the marker is something else or cannot be read; `reviewed: false` takes the changes not known to be reviewed (null included). Paged like every list (§5: cursors bound to the filters and the pinned generation, `CURSOR_STALE` with a restart, within `MAX_CURSOR_CHARS`; the key is `(seq as 18 digits, change id, slot)`, all bounded: the codec reads a `seq` only below 10^18, S0240 round 2, RT2-1); `total` is counted. **No index:** the scan measured 11 ms for 100 changes, 60 ms for 1000 one-entry changes and 245 ms for 1000 forty-entry changes (S0240, an M-series Mac), and at the stated bound's size, 250 changes of 1000 entries (103 MB of records), 1.29-1.33 s and about 35 MB at its peak per call, with `/health` p95 96 ms while 4 agents list at once (S0240 round 1, V3, RT-2); an entry's digests are matched while each record is read and only when `entry` is asked, so a row holds no entry's data. The bound (BL-0410) keeps the scan at this size; the in-memory index waits for a measured need. A record's time with no instant in UTC is refused by the codec (S0240 round 1, DS V-4, RT-1), so it fails closed like any record that cannot be read. **Numbering's cost** (S0240 round 2, the verifier's fourth finding): the first apply of a session in a workspace reads every record of its trail to number the change (later ones use the place remembered), holding the engine's queue meanwhile: 1.29 s at 103 MB of records, about 3.3 s at the 256 MB bound (BL-0410). Decoding only the `seq` key is not cheaper: fail closed needs every record decoded whole by the strict codec. Stated limit: a record that becomes unreadable after the session first numbered changes in a workspace is not seen by the next apply (its place comes from memory, so no place is given twice); the list still refuses. Stated limits: names in the activity folder of another shape are not changes (Finzytrack alone writes there, ADR-0062); a crash part way through a record's write leaves its `.part` file, which the next session's first save removes (S0244's trim); on macOS and Linux the trail needs a file system with hard links (the app folder's own), else every write refuses (`TRAIL_UNAVAILABLE`; Windows needs none, S0246); a lasting error that is not damage (a record whose permission was taken away) is told as a passing one (retry, then report a problem) and never set aside; two calls numbering one workspace at once take turns (`ChangeMemory.next_seq`, round 3, DS4); a scan holds every row's summary and one record's bytes at a time, bounded by the trail's bound (BL-0410); find by entry finds only the entries a record lists (`transactions.add`'s; an operation that lists none is not found by entry).

**Outside changes in the timeline** (overflow).
- They are derived, never written. When a file's sha chain breaks between two records (record N's `pre_sha` ≠ record N−1's `post_sha` for that file), the list shows an **"Outside change, no Undo"** row between them.
- Stated limit: an outside edit made after the last app change shows only once the next app change exists. Load errors keep showing it meanwhile.
- **As built (S0240, rewritten in round 1 after V1, DS V-1 and DS V-2, simplified in round 2 by the owner's "Fail closed (Recommended)": every record is read, so no row is uncertain):** these rules, taken together, over each file's sha chain, in `seq` order. An **applied** record is a proof: the save's gate checked the file was at its `pre_sha`, and it left it at its `post_sha`, so the shas the file may have become `{post_sha}`. A change that **cannot be told** (`unknown`, `pending`) adds its `post_sha`s only when every one of its files' `pre_sha`s is one the file may have (a save is all or nothing: its gate checked every file; S0240 round 2, R3); its `pre_sha`s alone prove nothing. A **not applied** change leaves the file as it was. A **break** is an applied record whose `pre_sha` is none of the shas the file may have since the last proof: every way the recorded changes could have gone is excluded. The row `{files: [{path, last_change}], next_change}` sits just below that change (id `outside-<change_id>`), `last_change` the last applied change before it. Before a file's first proof nothing is excluded. Outside rows are listed only with no filter but `since`/`until` (by the later change's time). Stated limits: a file named by two spellings of its path is two chains; when a change's outcome is lost (`unknown`) and another program edited one of its files just before it (unsupported while the workspace is open, ADR-0063 amendment of 2026-12-05), an outside row may name a file the outside edit did not touch (S0240 round 3, DS1; owner, 2026-12-05: "Stated limit (Recommended)"); and when a pending record is damaged by something outside Finzytrack and set aside although its change had saved, the next applied change shows a certain outside row for Finzytrack's own edit (round 4, V4-2; the same family and answer). S0259's settling at open shrinks the first (a change whose save's journal entry proves its outcome is no longer `unknown`); the second stays.

**Git and portability.** The ledger is under the owner's git, and every change is a diff there. The trail adds who, why and source files, and gives Undo. A folder moved to another machine starts an empty trail, which is a stated limit.

### 3.3 Undo through the write core (T5)

- **Undo is a proposal like any other.** `changes.propose_undo {change_id}` makes a plan with mutator **`data.undo`**, and `changes.apply` applies it.
- **Scope** (owner, 2026-12-07, in session, S0261; asked: "How much undo should v0.4 have? Undo itself must stay: it's the safety net for AI agents writing your ledger (INV-13, ADR-0073). The design added extras on top: redo ('undo the undo') and undoing several changes as one. Most of the edge cases and review rounds come from those two extras. Remaining work at the current scope is roughly 4-5 days. Which scope?"; answered: "Undo once, no redo (Recommended)", offered as: "Cheapest and Cleanest. Each change can be undone once, one change at a time; an undo itself can't be undone (to get it back, re-apply or ask the agent again). 'Undo everything this agent did' becomes undoing them one by one, newest first. The 'undone' rule becomes trivial and most edge cases disappear; saves about 1-2 days plus likely fix rounds. Recommended because the extras are what's costly and they aren't needed for agent safety; redo and sets can return in a later version if you miss them."). It supersedes the owner's earlier answer of the same day in S0261 round 1 ("Limit redo by policy", kept as history in S-U2's Reviews). Each change is undone once, one at a time; an undo itself is never undone; no sets and no redo (both parked after v0.4: BL-0455).
- **Refusals before planning:**
  - a change that is `pending` or `unknown` (`CHANGE_NOT_SETTLED`; since S0259 an `unknown` change is one whose save's journal entry did not prove an outcome at the open after it, §3.2);
  - a change that is `not_applied`;
  - a change already undone, or one whose undo's outcome is not known (`CHANGE_NOT_SETTLED`);
  - an undo (it cannot be undone; to get the change back, apply it again);
  - a change whose record a newer Finzytrack wrote.
- **The producer, per file of the change:**
  1. **Exact:** the file is still at `post_sha`. `source_edit.revert` (`:655`) gives the pre bytes.
  2. **Mapped through the splice chain:** every later trail record for this file continues the sha chain without a break (each later `pre_sha` equals the earlier `post_sha`, up to the file's sha now). Each span of the change is mapped through the later records' splices by offset shift. If a later splice overlaps the span, the undo refuses: "a later change `<id>` touched these entries: undo it first".
  3. ~~Fallback by unique text~~ **Dropped: an outside edit refuses** (owner, 2026-12-08, in session, S0262 round 1; asked: "Undo, engine side (S0262). When a ledger file is unchanged since a change, or changed only by later Finzytrack changes, undo is exact and safe; tested hard. When the file was ALSO edited outside Finzytrack since (your editor, git), the design has a 'text fallback': it searches the file for the change's text. The red team showed it can then hit the wrong entry. Example: you already had an identical dinner entry, the agent added another, you deleted the agent's copy in your editor; Undo then deletes YOUR dinner. Which way?"; answered: "No fallback (Cheapest, Cleanest, Recommended)", offered as: "If the file changed outside Finzytrack since the change, Undo is refused: 'This file was changed outside Finzytrack since. Undo it by hand.' Removes the fallback code and its risks. Recommended: undo is for catching an agent's recent mistake, outside edits in between are uncommon, and a refusal never damages the books."). When the chain is broken (the file was edited outside Finzytrack since the change), the undo is refused (`changed_outside`; text: "This file was changed outside Finzytrack since. Undo it by hand."). So every planned undo is exact, and the `exact` field is gone (S0262).
- **One change at a time** (the owner's scope). `changes.propose_undo` takes `{change_id}` only. When a later change overlaps the one asked for, it refuses (`CHANGE_TOUCHED_LATER {later}`): "a later change edited these entries: undo it first". "Undo everything this agent did" is the window's loop, one undo per change, newest first (S-U2 D8). A trimmed change has no record and no Undo (S0244's verifier, V2).
- **Outcomes are stated truthfully, from the plan's counts and the save's outcome:**
  - "Undone. 40 transactions removed."
  - "Not undone: the file was edited outside the app."
  - "Not undone: …" with the registry's reason.
- **The intent row `data.undo` is amended** to these rules in S-W2.
- **"Undone", as built (S0261, W2a; S-U2 B.2 item 7, T2; after the scope change):** one pure rule, `app.changes.undone.undone_of`, used by `changes.list` (each change row's `undone`, `undone_by`, `undo_refused`, judged over the whole trail whatever the filters), `changes.get` (the same three, from one scan of the trail; `undone` null, with the status still answered, when the scan fails or when the change is missing from the scan and its status is neither `queued` nor `not_applied`) and W2c's refusals. Over the changes in the trail's order (place, then change id; never the clock): X is undone when an `applied` undo placed after it names it and no record may have undone that undo (none names it, no record by a newer Finzytrack follows it); else cannot tell (null) when an `unknown` or `pending` undo names it, or a record by a newer Finzytrack lies after it (its `undoes` is not read); else not undone. A `not_applied` undo is ignored. Records this build never writes (naming several changes, naming an undo, naming a change from a place not after it) make what they name "cannot tell". `undo_refused` is the first that holds of `not_applied`, `not_settled` (its own outcome `unknown`, `pending` or `queued`), `newer`, `an_undo`, `undone`, `cannot_tell`; null: Undo may be offered. A newer record's "cannot tell" differs from a cut-off undo's (`undone_by` names the newer record, whose row says `newer`) and lasts as long as X is kept. Property tests against a model of every world and of the ledger's entries (`backend/tests/changes/test_undone.py`). Stated limits: a set-aside undo (a disk fault or another program in the app folder, ADR-0062; S0240 V4-2's family and answer) is not seen, so what it undid reads not undone though its effect is gone; so W2b and W2c refuse an inverse whose removed text is already gone or whose inserted text is already there (BL-0451, BL-0452). An undo whose record is being written reads absent for that moment (W2d's memory answers `CHANGE_NOT_SETTLED` for it, T9, S0276). `changes.get` reads the whole trail with the list's scan, whose cost S0240 measured (about 1.3 s at 103 MB of records, 60 ms at 1000 one-entry changes) and S0244 estimated at about 3.3 s at the 256 MB bound; not measured again here.
- **The contract checks the inverse** like any other write. New errors are listed, since an undo can break an assertion too.
- **Bytes it protects:** the files of the undone change only.
- **Config targets** (rules, dashboards) **wait** for the first config-writing lane. Only the record shape is fixed now.
- **As built, the engine half (S0262, W2b, BL-0451; fix rounds 1-4):** the producer `ledger_engine.ledger.core.undo` (mutator `data.undo`, in the preview's `PRODUCERS`; the intent row amended). **One change per call, never an undo** (owner, 2026-12-07, in session, during S0262: "Undo once, no redo (Recommended)", offered as "Cheapest and Cleanest. Each change can be undone once, one change at a time; an undo itself can't be undone ...; 'Undo everything this agent did' becomes undoing them one by one, newest first."): the several-changes plan of this section is dropped. **No fallback** (item 3 above). Its request is `{change, later}`, each a record `{change_id, files: [{path, pre_sha, post_sha, splices}]}`: the change to undo and every applied change of the trail after it that names one of its files, oldest first (W2c builds it from the format-2 records); a later change and the undo of it that follows it directly in a file's chain may be left out together (their bytes cancel, the hashes still chain), which is how undoing newest first stays possible. Per file the hashes must chain from the change through every later record to the file now; any break is `changed_outside`, later records sent out of order or with one left out included (the records cannot tell them from an outside edit; a request built wrong is W2c's fault, for W2c's tests; S0262 round 2, V2-1). Each span is carried through the later changes by their length changes and must hold its recorded text, else `bad_request`; a later change that touches a span refuses `touched_later`, naming **every** such change (each span grows over the later splices that touch it). Put-backs that land on one place come back in the change's recorded order. **A tie is refused, every one** (S0262 round 2, the red team's RT2-1; fix rounds 3 and 4; ADR-0074 as amended, owner, 2026-12-08: "Refuse every tie (Cheapest, Recommended)"): a deleted text whose place a later change wrote text at (an insert at that very place, or a replaced range that starts or ends there) is tied, since that text may be an undo's put-back of a text that stood on either side of it, which only records before the change tell (file "X Y Z" and file "Y X Z", change 1 deleting X, change 2 Y, undo 1, then undo 2, send byte-identical requests), or an addition that never stood beside it; the undo is refused `order_unknown` (W2c's text: "Finzytrack cannot tell the order these entries stood in. Undo it by hand."), whatever the entries, two identical ones included (a refusal, never a wrong result). A later delete at the place writes no text and keeps the order known; a text the change added or replaced stands in its own text, so a later change at its ends has a known side. So every planned undo is the bytes exactly, in every file; no order-only difference is produced (Beancount sorts entries of one date and kind by line number across all files, so one would not stay inside a file). Example: the lunch, the file's last entry, deleted, then a dinner added at the end, its very place: undoing the delete is refused; undo the dinner first, then the delete. **A part of an entry** (a posting line, a token; S0262 round 3, V3-3, RT3-2): a span whose text now, or whose put-back in the result, does not begin and end at entry boundaries (Beancount's parser) goes back only into its own entry as it stood: every later change that wrote within the entries it reaches, either end included, is named `touched_later`. Since the hashes must chain, an inverse whose removed text is already gone, or whose put-back text is already there (a set-aside record the trail cannot see), is refused: the hashes do not chain (BL-0451's must-not-pass). The plan is `source_edit.Restore` edits (rule 6: a range holding exactly its recorded text gets the old text back, as recorded); the intent removes the entries the ranges touch and inserts those the put-back text touches, and the contract checks it like any plan. Protocol v5 answers `later` (a `touched_later` refusal's ids; empty otherwise); the sidecar's codec decodes it into `PreviewAnswer`, read from W2c on. `exact` is not answered: with no fallback every planned undo is exact, so it would always be true. Tests: `engine/tests/ledger/test_undo.py` (each edit kind, mapped, newest first one at a time, the order of put-backs on one place, every tie refused (each shape, in an included file too), a part of an entry held to its entry, a model of two files checked by exact bytes and a full load of the whole ledger, the outside-edit and chain refusals, the must-not-pass, a model, the D1 corpus saved and undone to the case's bytes), `test_preview_ops.py`. **The text goes back as it was** (S0262 round 4, the red team's RT4-2; owner, 2026-12-08, in session: "Exact text + visible error (Cheapest, Recommended)"; ADR-0074): undoing a delete after a later rename of its account puts the transaction back on the old name, and the preview lists the new error (an unknown account) as advice; the user fixes it by hand or undoes the rename first. Stated limits: the module's docstring (among them, round 4: two everyday flows that meet a tie, ADR-0074's "What a user meets"; a posting line put back where no entry is read refused by the contract without naming what to undo first, and the precondition that every recorded splice is its producer's whole edit range, both BL-0471).
- **As built, the propose (S0267, W2c, BL-0452):** `changes.propose_undo {change_id, reason?}` (`app.changes.undo`; a `propose`, `scope: ledger`, offered to agents as `changes_propose_undo`; an agent's propose takes the one AI preview slot, its apply stays `AGENT_APPLY_NOT_YET`). **One read of the trail** (`WorkspaceApplies.undo_scan`, the list's scan with this session's memory; BL-0464 settled for the propose): every change's status and, for the change and each later change naming its files, the recorded files with their splices; it fails closed as the list (`TRAIL_UNREADABLE`, `TRAIL_RECORDS_DAMAGED` until the damaged records are set aside, policy 2). **Refusals before planning**, the engine never asked: no record (never there, another workspace's, trimmed: policy 3) `CHANGE_NOT_FOUND`; W2a's `undo_refused`: `not_applied` → `CHANGE_NOT_APPLIED` ("Nothing to undo: this change was not saved."), `not_settled` and `cannot_tell` → `CHANGE_NOT_SETTLED {change_id}` ("Finzytrack cannot tell yet whether this change, or a change after it, was saved. Try again in a moment. If it keeps happening, undo the change by hand."; retryable, since a running save settles; a newer Finzytrack's record after it answers this too until BL-0465's own reason), `newer` → `CHANGE_RECORDED_BY_NEWER` ("Open it in the newer Finzytrack to undo it."), `an_undo` → `CHANGE_IS_AN_UNDO` ("An undo cannot be undone. To get the change back, apply it again."), `undone` → `CHANGE_ALREADY_UNDONE {undone_by}`; a later change to its files whose outcome is not known → `CHANGE_NOT_SETTLED` naming it (owner, 2026-12-08: "Refuse, try later (Cheapest, Recommended)"). **The request** (`app.changes.undo_request`, pure): per file of the change, the later `applied` changes naming it in the trail's order (`not_applied` left out); a change X and an applied undo Y naming exactly X, next to each other in that file's chain with hashes that cancel, leave that file's chain, repeatedly (nested pairs too), **file by file** (policy 5 (b)); `later` is what is left, each record with only its files still in a chain. A model property test holds every request to the hash chain and to an independent oracle's minimal chain. **The engine's refusals** (`engine_jobs.preview.refusal_of`): `touched_later` → `CHANGE_TOUCHED_LATER {later}` ("A later change edited these entries. Undo it first."), or `CHANGE_TOUCHED_LATER_UNDONE {later}` when a named change cannot itself be undone ("A later change edited these entries and was undone since. Undo this change by hand."; owner, 2026-12-08: "Honest refusal now (Cheapest, Recommended)"; BL-0467's dead end); `changed_outside` and `data.undo`'s `file_missing` → `CHANGE_CHANGED_OUTSIDE {path}`; `order_unknown` → `UNDO_ORDER_UNKNOWN {path}`; `data.undo`'s `bad_request` → `INTERNAL` (our request, never the caller's input); a `later` naming a change the request did not send → `INTERNAL` (round 1). "Undo it first." stays one fixed text when several changes are named (a registry text is per code). **Applying it** (round 1, V1): S0267 refused an undo's plan at the apply until W2d recorded `undoes`; S0276 lifted it (below). **The answer**: the `Proposal` ("Undo 1 change.", no record text) and `undoing` (id, when, who proposed and applied it, its summary as untrusted text); the plan's binding holds `undoes` and those facts, so the preview hash binds them. `entries` is the engine's list with each entry's `change` (protocol v6, S0268, merged; owner, 2026-12-08: "Engine lists every plan's entries (Cleanest)"; BL-0474): the transaction the undo takes out is `removed`, the one it puts back `added`; `app.ops.proposal.proposal_from` maps `change` for every propose, and refuses a `changed` entry as `INTERNAL` until `EntryOld` carries the trail's old values (BL-0473; no operation answered there plans one yet). Stated limits: the module's docstring (one whole-trail scan per propose; a set-aside change answers `CHANGE_NOT_SETTLED`; partial-line diffs until BL-0401's backend half). Tests: `backend/tests/changes/test_undo_request.py`, `test_propose_undo.py`, `test_propose_undo_real_engine.py`, `backend/tests/platform/test_preview_job.py`.
- **As built, the apply (S0276, W2d, BL-0453):** an undo's plan is applied by `changes.apply` like any plan (the confirm's checks, the acknowledgements included, the claim, the save job, the records); its pending record names the change it undoes (`undoes`, from the plan's binding, which the preview hash binds; `app.workspaces.records.pending_record`, so the propose's size measure and the apply's record are one record). W2a's rule then reads that change undone by it, `changes.list` and `changes.get` answer `undone: true, undone_by`, and `changes.propose_undo` of the undo answers `CHANGE_IS_AN_UNDO`, of the undone change `CHANGE_ALREADY_UNDONE {undone_by}`. **T9** (owner, 2026-12-09, policy 1 (a): "Refuse any undo for the few seconds another save is starting."): `changes.propose_undo` asks this session's memory, before its scan, for a save of the workspace queued or started with no pending record yet (`ChangeMemory.unrecorded`), and answers `CHANGE_NOT_SETTLED {change_id}` naming it, after W2a's refusals (which the records prove whatever that save is) and before the engine is asked; from its pending record on, a save is in the scan as `pending` and W2a refuses. **Racing saves** (policy 2 (a): "Keep the existing save check for racing saves."): a second plan of the same undo, or any plan made before another save landed, is refused by the save's own check (the published generation, `PREVIEW_STALE`; the gate's fingerprint, `LEDGER_EXTERNALLY_CHANGED`), never a double undo; the window then says the generic reason and offers Preview again, which says "Already undone." where it is. **A crash mid-undo** (policy 3 (a)): the undo's pending record alone reads its change "cannot tell" until the next open settles it from the save's journal entry (S0259): finished, the change is undone; undone by recovery, it may be undone again; else it stays "cannot tell". **The trim** (policy 5 (a), owner, 2026-12-09: "Accept it (Cheapest, Recommended)"): an undo is never trimmed while its change is kept (it is always placed after it); an undone change trimmed before its undo leaves the undo's row saying only "Undo 1 change.". **The outcome** is the save's (`applied`, `not_applied`, `unknown`, IMP-0078); the window's words for it ("Undone. …", "Not undone: …") are U2-10's, by S-U2 B.2 item 7's rule. Stated limits: a save job that failed after it started but before it took its plan (a bug of ours, no known path) stays `started` in the memory, so every undo of that workspace answers `CHANGE_NOT_SETTLED` until the next start. Tests: `backend/tests/workspaces/test_applies.py`, `test_records.py`, `test_settling.py`, `backend/tests/changes/test_propose_undo.py` (T9), `test_propose_undo_real_engine.py` (the dinner's exact bytes gone; the D8 loop back to the bytes before C; two plans of one undo), `backend/tests/platform/test_trail_trim.py`.
- **As built, the Undo preview's list (S0268, protocol v6, BL-0401's engine half):** an undo's plan holds removals and insertions only, so its preview's `entries` list the transaction it takes out as `removed` (booked as the baseline generation holds it) and the one it puts back as `added`: the undo of an added transaction is one Removed row, of a delete one Added row, of an edit a Removed and an Added row (owner, 2026-12-08, in session: "Removed + Added rows (Cheapest, Recommended)"); never a Changed row. W2c (S0267) maps `change` to the Undo preview's Removed and Added groups.

### 3.4 The reconciled-balance guard (T4)

- **The classifier** is pure, in `ops/guard.py`.
- **The rule:** a `NewError` of type `BalanceError` on a `balance` entry that **was in the baseline with no `BalanceError` of its own** is a broken reconciled balance. The baseline is the preview's published generation. An assertion that already failed before is not "broken by" this change.
- **What follows:**
  - it goes into `breaks_reconciled [{account, date, expected, actual, off_by, key}]`.
  - `expected` is the assertion's amount: the statement's balance, which the ledger matched before the change within the assertion's tolerance (Beancount's), because the assertion passed in the baseline.
  - `actual` is the balance after the change, taken from the `BalanceError`.
  - `off_by` is `actual − expected`, computed in `Decimal`.
  - D2 renders it as: "Checking on 2026-11-30: statement 4,210.00 (the ledger matched it); after this change 4,150.00, off by −60.00 EUR" (S0239 round 1, finance F2: "matched", since a passing assertion may differ from the ledger within its tolerance; when the numbers are withheld, below, "Checking on 2026-11-30: no longer matches the statement");
  - every such key is in `ack_required`, so `changes.apply` without it answers `ACK_REQUIRED`;
  - the trail flags the change;
  - the band and the bell show it when an agent applied the change (§6).
- **Stated limit, pads:** a `pad` before an assertion absorbs a change to the balance it pads. The assertion keeps passing, so the change is not flagged. The changed pad amount is visible in the diff and in `net_effect`.
- **Edits made outside the app** show up as load errors, as today.
- **As built (S0239, BL-0406):** the engine (protocol v4) gives each new error of a failed balance assertion its numbers, `balance: {expected, actual, commodity}`: the assertion's amount, and the balance Beancount computed (its `diff_amount` on the failing assertion of the candidate's load plus the amount, added exactly). `app.ops.guard.breaks_reconciled` lists such an error when the same assertion (date, account, amount as written, commodity) stands in the propose's pinned generation, the preview's baseline, and passed there (`m_balance_assertions.passed`), one row per assertion; `off_by` is `actual − expected` in `Decimal` with no rounding. The operation hands the guard to the preview (`app.workspaces` cannot import `app.ops`), which runs it before the plan is kept; a baseline that cannot be read refuses the propose (`MIRROR_UNAVAILABLE`), never an empty list. The list is in the plan's binding, the trail's pending record (`breaks_reconciled`, null for a plan not checked) and `changes.get`'s record. When Beancount's 28 digits may have rounded the numbers (the amount, Beancount's difference or the balance has 28 digits or more: `precision.may_be_rounded`; S0239 round 1, finance F1: a 60.00 payment against a 30-digit balance showed "off by -59.99"), the engine sends `actual: null` and the row is listed with `expected`, `actual` and `off_by` null, never rounded numbers; its error still needs acknowledging (BL-0408 is the finance check for such numbers). Stated limits beside the pad: a balance whose running sum passed 28 digits earlier and came back below them is Beancount's rounded one, and is shown (measured in S0239 round 2, finance F-R2-1: with cents, from running sums of about 1e26; with 18-decimal tokens, from about 1e10 units, errors about 1e-18; pinned by `test_a_running_sum_that_passed_28_digits_gives_beancounts_rounded_balance`; the full fix, a running-sum check, is BL-0408), and a user plugin that lowers the decimal context makes Beancount round below 28 digits unseen; two assertions alike but for an explicit tolerance are one here (passed before when either passed); an assertion that passed its amount but had another `BalanceError` of its own before (a currency its account does not declare) counts as reconciled; two failing copies of one assertion that disagree (a plugin's) carry no numbers and are not listed (their error still needs acknowledging); an assertion in a currency its account does not declare has two errors with the same numbers and is listed once. The band and the bell come with S-U2; the Activity row's flag is `changes.list`'s `breaks_reconciled` count (S0240, BL-0409).

---

## 4. The MCP server

### 4.1 Transport

There is **one implementation**: `app.mcp`, framework-free and built on `mcp-types` 2.3.0 (MIT; it needs only `pydantic` and `typing-extensions`; released 2026-10-02).

- **The full `mcp` 2.3.0 SDK is not used.** It pulls in opentelemetry, pyjwt, sse-starlette and uvicorn, and the handler is small: it speaks tools only, statelessly.
- **The route:** `app.api.mcp_route` mounts `POST /mcp` and hands the JSON body to `app.mcp.handle(body, caller) -> body`. Its responses are plain JSON, never SSE.

**Desktop clients (stdio).** The client starts `finzytrack-mcp`, a bridge of about 150 lines in the sidecar's tree, run as `python -m app.mcp.bridge` by the bundled interpreter.
- It reads JSON-RPC lines from stdin and POSTs each one to `http://127.0.0.1:<port>/mcp`, **concurrently**, one thread per request. A slow apply never blocks a read, ids are preserved, and responses may arrive out of order.
- It remembers `clientInfo` from `initialize` and sends it on every request as `X-FT-Client` (marked "as claimed", T6).
- **Built in S0248** (BL-0392; `app.mcp.bridge`, standard library only; it posts through the signed exchange, §4.2): requests (an `id` that is a text or an integer) are posted at most 16 at once (more wait on stdin); notifications are dropped, never posted; a line that is not JSON is -32700, one that is no request object -32600, a line over 1 MiB (the gate's body limit) -32600 "Request too large", each with id null, and the next line is read; an answer is written only when its `id` is the request's own, of the same type, else -32603 "Finzytrack did not answer this request. Try again."; stdin and stdout are binary (Windows writes `\n`); the bridge writes nothing to stderr (INV-23); at the end of stdin it waits for the requests in flight. The command Claude Desktop runs is `<this interpreter> -I -m app.mcp.bridge --app-local-data <the app folder>`, which the window's Settings shows as a ready config (§4.2). Stated limit: when Finzytrack was not running as Claude Desktop started, `initialize` and `tools/list` answered "not running", and Claude Desktop lists no tools until it starts the bridge again (restart Claude Desktop).

**Headless** uses the same `/mcp` over HTTP **(waits for M2 step 12, BL-0359)**. Path input is refused beyond loopback (ADR-0040).

**Built in S0232** (S-M's first part; the bridge is BL-0392): `app.mcp.server.McpServer` behind `POST /mcp` (`app.api.mcp_route`), stateless: `initialize` (the client's revision when `mcp-types` 2.3.0 negotiates it through this handshake, 2024-11-05 to 2025-11-25, else the newest of those; the 2026-07-28 revision's `server/discover` is "method not found", so a client falls back to `initialize`: stated limit), `ping`, `tools/list`, `tools/call`; a notification is answered 202 with no body; JSON-RPC batches are refused (removed from MCP in 2025-06-18). The message's parsing, the tool's lookup, the refusals' words and the answer's whole JSON run on the edge's anyio worker pool; the event loop only awaits (EP-25).

### 4.2 Finding and authenticating to the running app (T6, §10 B)

- **Discovery.** `app_local_data/mcp.json = {format: 1, port, token, pid, started_at}`, mode 0600 (`replace_app_file`), written once the port is bound and before the handshake, removed at the stop (built in S0232; it sits in the app folder itself, not in `run/`, since the app-file writer writes there only). A run that ended hard leaves it; the next start replaces it.
  - A stale `pid` or a refused connect gives the tool error "Finzytrack is not running. Open it and try again." (a JSON-RPC error -32000 with the same words for any request but `tools/call`).
  - The bridge never starts the app (ADR-0062).
  - **The signed exchange** (S0248 round 1; owner, 2026-12-06: "Signed exchange now (Recommended)"; `app.mcp.signing`): the agent token is never sent. On one connection to `POST /mcp`: the bridge's **hello** (a fresh nonce, its HMAC with the token, no body) is answered by the caller gate at once with a fresh **challenge** and a **proof** (an HMAC over both nonces); only to a peer whose proof holds does the bridge send the **call** (the body, `X-FT-Client`, an HMAC over both nonces and the body). The gate admits a call only when its challenge was issued for its nonce and is unused, checked and used up from the call's headers before any byte of its body is read (S0260, BL-0425: a caller without the token never makes the app read or hold a body, INV-10; a call is never replayed; no clock; at most 1024 challenges kept, the oldest dropped first), and then its signature over the body holds. The app streams the answer: a space every 5 s while the work runs, then the answer's bytes, a line break and an HMAC over both nonces and the answer. **A stranger on the port** sees the header names, the nonce and the hello's signature, nothing else; its proof fails, and the bridge answers "not running". An unproved peer, a refusal of the hello and an answer whose signature does not hold are "not running"; a refused or reset connect (the pid lives), a refused call, a proved app silent for 15 s (three missed heartbeats) and an answer with another id are "Finzytrack did not answer this request. Try again." The waits bound a silent peer, never the work: each read waits at most 15 s, and the hello phase as a whole (the connect, the hello, its answer and proof) ends by one deadline of the same 15 s, so a peer that drips its answer a byte at a time holds a bridge slot no longer than a silent one (S0260, BL-0425); after the proof only the per-read bound stays. The agent route takes only this form (no raw-token fallback); the window's shell token is unchanged. Stated limits (S0248's fresh round, F3): a program relaying between the bridge and the app is not reachable, since the run file names the app's own bound loopback port; a call the bridge gave up on ("did not answer, try again") may still run in the app to its end.
  - **As built (S0248):** the bridge reads the run file **for every request** (a quit is seen at once, a restart's new port and token are taken at the next request; a gate refusal after which the file names another port or token is posted once more). It trusts the file only when it is a regular file reached without a link, at most 4 KiB, format 1 with a `port` 1-65535, a token of the agent token's form and a `pid` over 0 naming a live process (POSIX `kill(pid, 0)`, so one this user may signal; Windows `OpenProcess` and `GetExitCodeProcess`, never `os.kill`, which ends a process there, and the pid's owner is not compared: the signed exchange answers a reused pid); on POSIX, owned by this user with no bit for group or others, in a folder owned by this user that group and others cannot write (another local user could otherwise plant a run file naming their own program and receive the user's questions). Anything else answers "not running". Stated limits: on Windows the file's owner and access are not checked (the app folder is in the user's profile, whose ACL keeps other users out; a link or reparse point at the name is refused); on POSIX the folders above the app folder are not checked.
- **The agent token.** It is made fresh at each launch and is separate from the shell token.
  - The caller gate admits it **only on `POST /mcp`**. Any other path with it is `CALLER_NOT_ALLOWED`.
  - It is **refused while agent access is off** with `AGENT_ACCESS_OFF`, a tool error that says how to turn access on. Built in S0232 as the dispatcher's caller policy, asked before the operation is even looked up (an unknown tool name included), so a refused agent learns nothing; `initialize` and `tools/list` still answer (the catalogue is public), so the client connects and its user is told what to do.
  - It is never logged and never in a URL (INV-23). The threat model is as stated in ADR-0040's "Not covered".
- **Agent access is off by default** (the owner's answer, §10 B). Settings gets an **"Allow AI agents"** switch, off by default.
  - It is an app-level file, `agents.json` in the app folder (`{"format": 1, "allowed": true | false}`), written with `replace_app_file`. S0232 built its read: once at the start, **off unless it says on** (no file, unreadable, a link, too large, not JSON, another format, `allowed` other than `true`); the writer and the switch are BL-0392.
  - Turning it on shows the one-time setup for Claude Desktop: the config snippet with the bridge command and a Copy button.
  - **Built in S0248** (BL-0392): `GET /api/app/agents` answers `{allowed, desktop_config}` (the config for this install: this interpreter, `-I -m app.mcp.bridge --app-local-data <the app folder>`, as JSON text, so a Windows path is escaped); `POST /api/app/agents` with `{"allowed": <a JSON boolean>}` writes the whole file (`app.platform.agent_access.AgentSwitch.turn`, under its lock, on a worker thread) and the switch in memory follows, so the next agent call sees it at once; a call already admitted finishes. A failed write answers `AGENT_SWITCH_NOT_SAVED` ("... AI agents are off for now.") and leaves agents **off** in both directions (fail closed: turning on keeps it off, turning off turns it off anyway; the file may then still say on at the next start). Only the window reaches the route (the gate admits the agent token on `POST /mcp` only). The window's section is on the placeholder Settings page (`frontend/src/app/settings/`): the box, and while it is on, three steps, the config in a focusable region and Copy; the Settings vertical's design pass may restyle or move it.
  - The per-workspace "Allow AI in this workspace" switch (ADR-0021) **waits** for the settings store, and then applies to agents too.
- **Bounded in flight** (T7): at most 4 agent calls run at once (a setting). More answer `BUSY` (retryable), with nothing started. Built in S0232 on the MCP server's own object (one per app; the dispatcher stays stateless, as made per request): only `tools/call` counts, the window never does, and a call whose client left keeps its slot until its run ends (round 1, V-F3: the run is a task of its own, shielded from the request's cancellation, and only its end frees the slot). An answer is encoded one at a time (a lock), since wrapping its texts is Python work (BL-0384).
- **At most one AI preview at a time** (S0236 round 1, security red team SR-F1): the engine runs one job at a time, so agents proposing in a loop kept the window's jobs waiting (four agents at 54k: the focus check about 18 s). An agent's or the assistant's propose takes the one AI preview slot (`app.workspaces.writes.WorkspacePreviews`) without waiting, and answers `BUSY` (retryable) at once while another AI preview is queued or running; the window's previews are not limited, and wait behind at most one AI preview.
- **An agent's query is capped at 1000 rows and 1 MiB** (S0232, `app.query.operations.AGENT_MAX_ROWS`, `AGENT_MAX_BYTES`, the runner's own memory count; the window keeps 10,000 rows and 64 MiB): an agent reads the answer as text in its context, four 10,000-row answers wrapped for agents at once held `/health` up to 160 ms, and wide cells made a 384 MB answer (round 1, RT-F2). `truncated: "rows"` or `"bytes"` says so; the instructions and `query.schema`'s notes say to aggregate in SQL. The other agent tools are bounded by their page size (1000 items) and the ledger's own texts (BL-0393). The answer's bytes are not bounded by the 1 MiB itself: the measured worst case is about 13 times it per call (control characters, counted once in memory, are written `\u0001` and escaped again in the text block), about 13 MB, at most 4 calls at once (round 2, F-R2-1).
- **`changes_get` pages a record's entries for agents** (S0240, closing S0238 round 3's SR3-1): an AI caller's answer holds at most 100 entries (`AGENT_MAX_ENTRIES`) and 1 MiB of them as JSON (`AGENT_MAX_ENTRY_BYTES`), from `entry_offset`, with `entries_total`, `entries_next` and `entries_truncated` (`entries` or `bytes`); an entry over the byte cap by itself is passed with nothing answered (the Activity page shows it); the window gets every entry from `entry_offset`; the built-in assistant is capped as an agent is. The 1 MiB counts the entries' JSON as the operation encodes it, not the bytes sent: text full of control characters, escaped again in the tool's text block, measured about 2.2 times it per call (S0240 round 1, RT-4). A record's splices are never answered. The rest of the record (accounts, net effect, files) is bounded by the ledger's own texts (BL-0393's class). `changes_list` (S0240) is bounded by its page (at most 1000 rows) and 20 net-effect lines per row. `changes_set_aside_damaged` (S0240 round 3; §3.2 "The way out"): the first stage tool (`readOnlyHint` false, `destructiveHint` true since round 4: it moves records out of the activity list; `idempotentHint` true), offered to agents: it takes no input but the workspace and moves only damaged change records (and an outcome whose own pending record is damaged), deleting nothing; the server's instructions ask the agent to tell the user and get their agreement first.
- **SQLite's shared memory** (stated limit, round 2, R2-L1): the agents' queries share the runner's process-wide SQLite heap (256 MiB, BL-0128's stated limit) with the window's reads; four agents running huge sorts at once can keep hitting it, so their queries answer `QUERY_REFUSED {too_large}` and a window read may answer `MIRROR_UNAVAILABLE {busy}` (try again; seen on 3 of 1554 reads). A per-agent share or a rate limit is BL-0395.
- **No `Origin`** (S0232 round 1): a `POST /mcp` that carries an `Origin` header is refused by the caller gate (`CALLER_NOT_ALLOWED`): MCP's HTTP transport asks a server to check it, our bridge sends none, and a browser always does.
- **A message no answer could carry** (round 1, RT-F3): a body nested past the parser's depth is -32700, one with a lone surrogate (`"\ud800"`) in any text is -32600, with nothing logged.
- **Workspace addressing** (ADR-0018):
  - every workspace tool takes `workspace` explicitly;
  - `workspaces_current` gives the open workspace's key;
  - the server's instructions say to call it first;
  - a key that is not open answers `WORKSPACE_NOT_OPEN {open_workspace}`.

### 4.3 Files

**By path, on desktop and loopback only.**
- The path must be absolute and name a regular file, with no link followed out of its folder, at most 50 MB.
- The extension must be in the importers' list.
- The file is read by the sidecar and **never echoed back raw**: only parsed fields or a reason are returned.
- Its hash goes into the trail.

**By upload (headless) (waits):** `files.upload` over multipart HTTP, returning `upload_id`. MCP base64 arguments are not used.

### 4.4 MCP features used: the lowest common denominator

**Used:**
- `initialize` with `instructions` (about 20 lines):
  - call `workspaces_current` first;
  - writes are propose, then `changes_apply`;
  - when the user asked for the change, apply it directly (propose, then `changes_apply`), then reply with the summary, the net effect and the change's Activity link;
  - ask the user first only when the proposal has warnings: `ack_required` (a broken reconciled balance, a new ledger error) must be acknowledged in `changes_apply` (owner, 2026-12-03, in session, on direct save: "Yes to the direct save with one comment. The same rule should also apply for an AI agent. I don't foresee myself reviewing every single edit proposed by an AI agent.");
  - figures come from tools.
- `tools/list` and `tools/call`, with `inputSchema`, `outputSchema`, `structuredContent` and a text block holding the same JSON.
- Tool annotations: `readOnlyHint` on query and propose, `destructiveHint` on `changes_apply` and on a stage (S0240 round 4: the set-aside moves records out of the activity list), and `idempotentHint`.
- Errors are tool results with `isError: true` and `{code, message, next_step, retryable, details}`. JSON-RPC errors are for protocol faults only.

**Not used:** resources, prompts, sampling, elicitation, roots, notifications, progress.

**Untrusted text** from the ledger or a file comes as `{"untrusted": "…"}`, and the instructions name it. Built in S0232 (`app.mcp.encoding`): which texts is read from the output's schema, never guessed: every field annotated `x-ft-type: UntrustedText`, and every text inside a field marked `x-ft-untrusted-cells` (`query.sql`'s `rows`, BL-0386). The tool's `outputSchema` declares each wrapped text as the object that wraps it, so the answer conforms to it. A shape the wrapping cannot follow (a union of structured kinds, a dictionary or tuple with a mark inside, a recursive model) refuses to build the tool. Commodity codes and unmapped root names are not marked (Beancount's restricted characters). A tool error carries the fields of the window's error envelope, `{code, message, data_safe, next_step, retryable, details, issues}`, in its text block only; **its details are marked too** (S0232 round 1, RT-F1): a detail that is not one of our closed words, a number or a value of ours the agent passes back (a workspace key, a cursor, an error key's digest, a mutator's name) is wrapped, such as SQLite's message (which can quote ledger text) or a ledger file's path, and then the message and next step are the registry's own, never the window's words composed from those details.

**An agent's proposal keeps the diff's context lines** (owner, 2026-12-04, asked by the orchestrator whether an agent's proposal may carry diff context lines, which can show ledger comments: "Keep context lines (Recommended)"): an agent gets the same hunks as the window, the 3 context lines around each change included, comments among them, every hunk wrapped as untrusted text (S0236 round 1's question; S0238 records it). No change to the diff's context.

**Rich review is Finzytrack's own UI** (ADR-0073), on the Activity page (§6). There is no "proposals waiting" bell entry (§10, question 3).

### 4.5 Freshness for agents

Before an agent's ledger-scope read, the MCP adapter runs `check_version` (joined, `CheckJoin`). This catches edits made in an editor. Propose re-checks freshness itself.

**As built (S0248, BL-0392):** before **every** agent ledger-scope query (`app.mcp.server.reads_ledger`: every `query` of scope `ledger` but `workspace.version` itself), the server runs `workspace.version` through the dispatcher (the caller policy, the gate, `CheckJoin`: a check in flight that has not started is joined), so a read sees every edit saved on disk before the call arrived; a refusal of the check (`LEDGER_CHANGING`, `WRITES_PAUSED`, the queue's) is the call's answer, nothing read. **Deviation from this section's first rule** ("when the last check is older than the previous MCP call", agent): it lets an edit through depending on how many calls the previous turn made (a turn of three calls checks on the first and third; the next turn's first call then skips, since a check began after the previous call began, and reads the ledger as it was before an edit saved between the turns. Worked case: calls at 1 s, 2 s and 3 s; the check runs at 1 s (no check yet) and 3 s (the last check, 1 s, is older than the previous call, 2 s), not at 2 s; the user saves an edit at 50 s; the call at 100 s skips the check, since the last check, 3 s, is not older than the previous call, 3 s, and reads the ledger as it was before the edit). **Measured cost** (`backend/scripts/measure_agent_freshness.py`, on the development Mac, load average about 7, 30 calls each, nothing changed on disk): the check alone 9.1 ms median at demo size and 11.6 ms at 54k; an agent's `ledger_errors` read with the check 10.2 ms and 12.1 ms; an agent's app read (no check) 0.6 ms. So the check costs an agent's read about 10-11 ms, nearly flat with the ledger's size (the engine's fresh shortcut), against seconds of the model's own time per call. **Measured again with the signed exchange** (S0248's fresh round; each agent call a hello and a call on a new connection, four HMACs; load average about 3.5, 30 calls each): the check alone 8.8 ms median at demo size and 10.3 ms at 54k; an agent's `ledger_errors` read 10.2 ms and 11.3 ms (p95 10.8 and 12.2); an agent's app read 0.95 ms and 0.89 ms, against 0.6 ms before: the exchange adds about 0.3 ms per call, the freshness check still about 10 ms per read. When the ledger did change, the read waits for the rebuild (as the window's focus check does).

---

## 5. Read-side conventions

**Paging** (`ops.paging`):
- **Input:** `{…flat filters, sort?, direction?, cursor?, limit? (1..1000, default 100)}`.
- **Output:** `Page[T] = {items, next_cursor, prev_cursor, total | null}` (`prev_cursor` since S0230).
- **Keyset order:** the sort keys, then a stable row id. An amount sort key travels as the ledger's decimal text and is compared cast in SQL (Money, below).
- **The cursor is opaque.** It carries `(op name, digest of the filters and sort, generation name, direction, the keys and id of its row)` (format 2, S0230). The generation is bound by its whole name `gen-N-<hex>`, so a number the floor reset between sessions is another generation. The direction is `next` (the rows after its row) or `prev` (the rows before it).
  - A cursor reused with other filters or another op answers `CURSOR_MISMATCH`.
  - A cursor from another generation answers `CURSOR_STALE` (retryable). Its details carry `restart_cursor`: the same row, filters and direction in the generation now, so a client reads on where it was. Rows added or removed since may be passed over or seen twice; starting again shows them all.
  - **Every cursor a list hands out stays within the decoder's cap** (`MAX_CURSOR_CHARS`, 4096). The codec does not check it on encoding, so a long text key could make a `next_cursor`, `prev_cursor` or `restart_cursor` that its own decoder refuses (S0230 verifier V3). **Built in S0231:** every key a list's cursor carries is bounded: the payee sort compares a payee's first 200 characters (that is the order, so the keyset stays exact), an account list's name its first 200 characters, an amount key is one posting's decimal text up to 64 characters (a longer one is carried as no key, and its row is found again in the same generation), and the row id is an integer. A list that would hand out a longer cursor fails as a bug of ours (`INTERNAL`). Tested with the longest keys each list can make (`test_the_longest_cursor_the_list_can_make_is_within_the_cap_and_reads_back`, `test_the_longest_name_keeps_the_cursor_within_the_cap_and_a_stale_one_restarts`).
- **A page holds whole rows of what the list lists.** `transactions.list` pages by transaction, never by posting, so no transaction is split across pages (SQ2).

**Filters** (S4's requirement SQ6, technical review T7; built in S0231, `app.mirror.listing`). **Every filter selects transactions**, as v0.3 did (S0218 fix round 1): a transaction is in the result when it, or any of its postings, matches, and the filters combine with AND. The **posting filters** (`account`, `account_contains`, `account_kind`, `currency`, `amount_min`, `amount_max`) are tested **on one posting together**: a transaction matches when one of its postings satisfies all of them (v0.3's `transaction_id IN (SELECT … FROM postings WHERE <all posting filters>)`). The result rows keep all their postings. Text matches ignore the case of ASCII letters (SQLite's `LIKE`; stated limit: `É` and `é` differ) and match anywhere, with `%` and `_` taken literally (`LIKE … ESCAPE`, bound parameters only).

| Op input | URL name (frontend) | Selects a transaction when |
|---|---|---|
| `date_from`, `date_to` (`CivilDate`, inclusive) | `dateFrom`, `dateTo` (`year`, `quarter` are URL-only: the frontend turns them into these dates; so is `period`, a preset's name, S0227) | its date is in the range |
| `text` | `search` | its payee, its narration, or any metadata value of it or of its postings (a posting's `memo` or `ofx_memo` among them; inventory 7.33) contains the text; never Beancount's location keys (`filename`, `lineno`) or its `__…` keys, and not its tags. A value is matched as the ledger writes it: an Amount as `10.50 USD`, a boolean as `TRUE` or `FALSE` (S0231 fix round 1, V1, V2); a plugin-made dict value as its JSON text |
| `payee_contains`, `narration_contains` | `payeeContains`, `narrationContains` | that field contains the text |
| `tags_contain`, `links_contain` | `tagsContain`, `linksContain` | one of its tags (links) contains the text. v0.3 matched the stored JSON text, so a text across two tags or with JSON punctuation matched there and does not here: the orchestrator's ruling (2026-12-03, S0231 verifier V4) keeps per-tag matching, since that difference is v0.3's storage showing through, not a meaning a user relies on (ADR-0072's parity is "without its review findings") |
| `tag`, `link` | `tag`, `link` | it carries that exact tag or link |
| `flag` | `flag` | its flag is exactly that character |
| `account`, `account_match: exact \| subtree` | `account`, `accountMatch` | a posting's account is that account (or below it: the name, then `:`) |
| `account_contains` | `accountContains` | a posting's account contains the text |
| `account_kind` | `accountType` | a posting's account has that canonical kind (the mirror's `account_kind`, ADR-0024: `Assets`, `Liabilities`, `Equity`, `Income`, `Expenses`, also under custom root names) |
| `currency` | `currency` | a posting's units commodity is exactly that (not a cost or price commodity) |
| `amount_min`, `amount_max` (absolute, `digits[.digits]`) | `amountGreaterThan`, `amountLessThan` | a posting's absolute units amount is above `amount_min` and below `amount_max` (strict, as v0.3's 7.18) |
| `docs: with \| without \| at_least \| at_most`, `docs_count` | `docs`, `docsCount` | its document count (its `document*` metadata keys) matches; `docs_count` goes with `at_least` and `at_most` only |
| `meta_key`, `meta_value` | `meta` (`key=value`) | it, or a posting, has that key, whatever its value's type (with that value, written as the ledger writes it and compared exactly: `10.50 USD`, `TRUE`); `meta_value` needs `meta_key` |
| `unbalanced: true` | `unbalanced` | Beancount reports it as not balancing: the mirror marks the transaction whose "Transaction does not balance" error Beancount's load reported (`transaction_unbalanced_json`, built in S0234, BL-0389); neither the sidecar nor the frontend recomputes it. `true` only: the contract types it `true | null` (`Literal[True]`, S0253, BL-0397), and `false` is refused (422) |

All of it is server-side SQL (L2-12, L8 B11). **A transaction is told apart** by the mirror's `transaction_ordinal`, its position in the load (S0234, BL-0388), never by its `transaction_id`: two transactions may share an id (BL-0059), and grouping by the id would merge them and sum one the filter did not select. Neither the content hash nor the metadata settles it: a `pad` with an `id:` that pads two currencies makes two padding transactions with the same id and the same metadata (S0231 fix round 1, red team F1), and a plugin can make two alike in id, content hash and metadata that differ in a leg (S0231's identity merged those; the totals oracle's `twins.beancount` holds the case).

**Sorting** (SQ5, D12; built in S0231): `sort: date | amount | payee` with `direction: asc | desc` (default `date`, `desc`: newest first, as v0.3's 1.6), on the server over the whole filter, keyset with a stable row id (a posting id of the transaction) as the tie-break in the same direction. The `amount` key of a transaction is the largest absolute units amount among its postings that satisfy the posting filters (all its postings when there are none), compared as numbers whatever the commodity (stated limit: 100 USD and 100 INR sort together). The `payee` key is the payee's first 200 characters, ASCII case ignored; no payee sorts as empty.

**Money (T3).** Amounts are TEXT in the mirror.
- **Filters and sort keys** use explicit `CAST(amount AS REAL)` in internal SQL.
  - Stated limit: values beyond about 15 significant digits may compare inexactly at a filter's bound. The values shown are never affected.
- **Sums and balances never use SQL `SUM` over TEXT.** Rows are read as text and summed in Python `Decimal`, per commodity.
- **`accounts.balances` and `reconcile.status` move to lane A's first reconcile slice** at full rigour, with the v0.3 oracle.
- On the wire: `Money` strings with their `commodity` (plain notation, branded `x-ft-type: Money` and checked at the frontend's edge since S0222, BL-0391), `CivilDate` for dates (branded since S0231), and `UntrustedText` for ledger text.

**How screens and agents read:**
1. **Typed query ops.**
   - Shared: `workspaces.current`, `ledger.errors`, `accounts.list`, `transactions.list`. Rows only; no arithmetic.
     - **`accounts.list`** (SQ1; S0231; parents S0243, BL-0421): every declared account (an `open`), `declared: true`, and every parent of one that no `open` names (every root, since Beancount refuses `open Expenses`, and e.g. `Expenses:Food` when only its children are opened), `declared: false` (owner, 2026-12-05, on S0241's F3: "Parents in the list (Recommended)"), in one name order, `{name, account_kind, declared, open_date | null, close_date | null}`, paged with `limit` up to 1000; `total` is not counted. A parent has no dates and is never marked open or closed, whatever its children are; its `account_kind` is the mirror's canonical kind (ADR-0024). It is for filters (`account_match: subtree`), never a posting's account: `transactions.add` refuses it (`ACCOUNT_UNKNOWN`, INV-15), and the MCP server's instructions tell agents so. The parent names come from the engine's account grammar at the mirror build (`ledger.grammar.account_parents`, EP-23) into the internal base table `m_account_parents` (no public or compatibility view; mirror README "Three layers"). The list has no filter input; paging covers parents and declared accounts alike (the row tie-break is unique across both).
     - **`transactions.list`** (SQ2; S0231): `Page[TransactionBlock]`, each `{id, content_hash, date, flag, payee, narration, tags, links, document_count, postings: [{account, account_kind, amount, commodity, cost_amount, cost_commodity, cost_date, cost_label, price_amount, price_commodity, memo}]}`; `total` = matching transactions. `id` is the mirror's `transaction_id` (stable for an unchanged entry; shared ids possible, BL-0059). **Since S0234:** each block also carries `key_digest` (SQ2, T8: `entry_keys.digest` of the entry's key **as parsed**, before booking, the digest protocol v3's `entries` carry; the engine computes it from its load's parse and the mirror stores it as `transaction_key_digest`; null for a transaction no parsed entry stands at, such as a `pad`'s padding transaction, or two at one place; two entries written alike share one, since the key leaves the place out) and `unbalanced` (D17: null when the transaction balances, else `[{commodity, residual, tolerance}]`, the commodities it is off in, with Beancount's residual and tolerance as `Money`: "off by 0.10 INR (tolerance 0.005)"; BL-0389).
   - **`transactions.totals`**, shared and new for D6 (defined in S0218 fix round 1, orchestrator's decision on the verifier's F1, so S-Q builds it before S4):
     - it takes the same filters as `transactions.list`, which select **transactions** (above);
     - it returns `{by_root: [{root, commodity, total}], account: [{commodity, total}] | null, transactions, unbalanced}` for the **whole** filter, never the loaded rows; `transactions` is how many transactions the filter selects, the same number as the list's `total` (SQ3), and `unbalanced` how many of them Beancount reports as not balancing (since S0234, BL-0389; checked against Beancount's own errors by the oracle below);
     - **`by_root`** sums every posting of the selected transactions per top-level account type (Assets, Liabilities, Equity, Income, Expenses, from the backend, ADR-0024) and commodity: v0.3's "Account Totals" (inventory 7.10). `root` is the mirror's canonical kind (`Vermoegen` under custom root names is `Assets`; a root the mirror could not map keeps its written name, after the five), listed in that order, commodities by code. The roots add up to zero per commodity **only when no posting carries a cost or a price**: Beancount balances a transaction by weight, not by units, so buying `10 VTI {100 USD}` with cash gives Assets +10 VTI and Assets −1000 USD (corrected in S0231: the earlier text said every balanced transaction adds up to zero). A posting without units (Beancount leaves one only on an error) is not summed;
     - **`account`** is present only when an `account` filter is set, and sums only the postings in that account (exact or subtree, per `account_match`). This is the drill-down headline: it equals the dashboard figure that was clicked. Example: a card payment of 100.00 split Groceries +70.00 and Household +30.00, filtered on Groceries: `account` is 70.00, while `by_root` shows Expenses +100.00 and Liabilities −100.00 (`verticals/A-transactions.md`, finance meaning);
     - the sums are done in `Decimal`, per commodity, over the pinned generation, exactly (a context that never rounds: `app.domain.money.exact_sum`), and written in plain notation (`app.domain.money.plain`, the sidecar's `number-format` home: never `0E-8`, a zero never `-0`). Beyond 28 significant digits our totals stay exact while bean-query's `SUM` rounds (Python's default context), so the oracle below cannot vouch for such sums; the unit test `test_exact_beyond_a_float_and_beyond_28_digits` does (S0231 red team F2);
     - it is **Full** weight (money), checked against Beancount's own sum (INV-02) through a BQL `SUM` over the same filter on the corpus: `corpora/vectors/totals/` (synthetic ledgers, each case an input and its BQL `WHERE` written by hand), `scripts/oracle/gen_totals_vectors.py` (bean-query, `totals.json`), `backend/tests/transactions/test_totals_oracle.py` (the product's engine publishes the mirror; built in S0231).
   - Lane A: `accounts.balances`, `reconcile.status`.
2. **`query.sql {sql, params}`** (POST) over the one `QueryRunner`, returning `{columns, rows, truncated}`, and **`query.schema`**, generated from `surface.toml`. Agents answer the owner's questions (daily task 3) from day one. `dsum` stays the user-SQL helper (ADR-0016).
   - Stated limit (S0247): SQLite's `printf` returns NULL, silently and without an error, for a text past the 250,000-character value limit (`QueryLimits.max_value_bytes`); this is SQLite's own behaviour, while others that build a text past it (`hex`, `replace`, checked) are refused as `too_large`.
3. **Freshness:** the screens' version tracker and focus check as built; the agents' per-call check (§4.5).

---

## 6. Shared UI parts still missing (gaps only), with the UX decisions D1-D10

Owner, 2026-12-03: "I am accepting all, but make sure that the review activity is easy and not cumbersome for the human user."

**The rule over every part below: easy, not cumbersome.**
- The net-effect strip and the entry table come first; the raw diff and the details open on demand.
- One key marks a whole change "Looks right", and one action marks a filtered batch.
- One acknowledgement covers all warnings.
- Nothing forces a click or a checkbox per row.
- Every number links somewhere useful, and every link comes back to where it started.

| Part | What | Uses |
|---|---|---|
| **Workspace routes** | `/w/:ws/<page>` (ADR-0018). Each feature exports `routes` from `features/<x>/index.ts`; `app/router.ts` concatenates them, one line each (the routing part of BL-0102). `/w/:ws/activity/:changeId` is a stable link (D9). | router, guard |
| **DataTable (D7)** | `DataTable.vue` + `useDataTable` over `@tanstack/vue-table` 9.3.1 and `@tanstack/vue-virtual` 3.13.52. **Key map:** one Tab stop; ↑/↓, PageUp/PageDown, Home/End; Space selects, Shift+↑/↓ extends; Enter opens; ⌘C copies the selected rows as TSV (`platform/clipboard.ts`); `/` focuses the filter. **Focus is restored by row id** after a dialog or a refetch, since the virtual table removes rows (S0224: a row that leaves gives focus to the row now at its place, else the last; `remapFocus` for a save that rewrote ids; `activeCell()` as a dialog's return target). "Showing X of Y". Row actions are visible buttons or a ⋯ menu, never hover-only (EP-31). Grouped rows: the group header is a row, not a stop of its own (built in S0249: `groupOf`, the header the first row of its run's first block, so it is measured with it and no block index changes; read as "Added, 3 transactions"). **Cards** (S0249; S-U2 D7): a row-mode table with `cards` draws one card per row while its own box is narrower than `cards.below`, the checkbox and ⋯ always shown, with the same keys. States from `QueryState` (its table mode, S0233: QueryState keeps the stale strip and the error, the DataTable draws skeleton rows, the empty message and the bar under its kept header). **The `?` list** reads one key registry (`components/app/keyGroups.ts`, S0233): the shell's groups and chords, and "This table" while a DataTable is mounted; a page key equal to a table key or a shell chord is refused (O4). **One component, two modes** (owner, 2026-12-03: "All recommended."): **row mode** for read-only tables, as above; **cell mode** for the transaction grid, where Enter edits a cell and ← → move between columns; every other key is shared (`verticals/A-transactions.md`, keyboard map). **Sorting** (S0237): a column's `sortKey` makes its header a stop that ↑ on the first row reaches; Enter or a press asks the page for the next sort (`onSort`), which the server applies (§5 SQ5). **Paging** (S0226): a paged list reads through `api/pages.ts`' `useCursorPages` (at most `maxListPages` pages held, both directions, `CURSOR_STALE` restarted inside the read, errors as state); the table asks for the next or previous page near an end, shows "Loading more…" or "Could not load more." with Try again at that end, and keeps the view when pages leave or return above it; the totals footer (`TotalsFooter.vue`) shows the server's whole-filter totals only when they are of the rows' generation. **Row actions:** no ⋯ column; a ⋯ button shows at the right edge of the focused, clicked, tapped or hovered row, and `.`, Shift+F10 and a right-click open the same menu (owner: "Yes to the ⋯ menu."). **Density:** a compact toggle on the transaction grid only, remembered per table (visual-language §10). | QueryState, Kbd |
| **Filters** | `FilterBar` + `useFilters(schema)`: the fields come from the op's flat input and stay in sync with the URL query, under CAP-TXN-DEEPLINK's parameter names. **Built in S0227** (`components/app/filters/`, `domain/filters.ts`, `domain/transactionFilters.ts`; A-transactions.md B.1.6, B.1.7 as built). | FormField, Popover |
| **Drill-down (D6)** | `useDrillLink(filters, from)`: any number becomes a link to the Transactions URL with typed filters. The target shows a chip, for example "From: Spending by category · Nov 2026 ×". The table footer shows `transactions.totals` for the **whole** filter (§5): `account` as the headline when an account is filtered, and `by_root`. Back returns focus to the clicked number, by an element id kept in the history state (S0224: `components/app/returnFocus.ts`). The Transactions page itself is lane A's; lane B's dashboards link into it. | router, FilterBar |
| **Number family (D4)** | `domain/money.ts`, `format.ts` (ADR-0023). **`MoneyText` keeps v0.3's colours: green for positive, red for negative, with the real minus sign `−`** (WCAG 1.4.1). Also `MoneyCell`, `QuantityText`, `PriceText`, `PercentText`, `DateText`. The compact form appears only in KPI tiles. | brands |
| **AccountCombobox** | Moved to shared (overflow: lane B needs it too). Built over `accounts.list`, keyboard-first; it never proposes a new name (INV-15). | `accounts.list` |
| **ChangeView (D2)**: one component for the proposal, the Activity detail and the Undo preview | **Net-effect strip** on top, per account and currency, for example "Assets:Bank:Checking −3,412.18 EUR · Expenses:Groceries +1,020.40 EUR · 38 other postings" (the largest few by size; the rest counted). Under it, a **DataTable of entries grouped Added / Changed / Removed** (date, payee, account, amount), drawn as the transaction grid's posting rows (one row per posting, the transaction's cells spanning them; owner, 2026-12-03: "All recommended."). A changed field shows the old value struck through over the new one, as v0.3's CAP-TXN-MODIFIED did; the old value is also exposed to screen readers as text, not only as a strike. **`breaks_reconciled`** sits above the table: "Checking on 2026-11-30: statement 4,210.00 (the ledger matched it); after this change 4,150.00, off by −60.00 EUR" (wording: §3.4). The **raw file diff is a second tab**: monospace, lines wrap, and at 400 px only its own panel scrolls sideways (overflow, EP-31). | DataTable, MoneyCell, PageTabs |
| **ProposalReview (D8)** | ChangeView in a DialogShell. It **opens focused on the change table**, not on its Save button, so a reflex Enter saves nothing. **⌘Enter saves; Esc cancels.** Warnings are acknowledged once: the button reads "Save with N warnings ⌘↵", for example "Save with 3 warnings ⌘↵" (one label for the window's dialog, S0218 fix round 1; `changes.apply` stays the operation's name; ADR-0067: integrity blocks, accounting advises). A blocking error disables Save and says why. A stale plan shows "The ledger changed since this preview. Preview again." A failed apply keeps the dialog open with "Not saved", the reason, and "Your ledger files are safe" when the server's `data_safe` says so. After an apply, focus returns to the opener, and the toast says "Saved. Undo". **In the window it opens only when needed** (direct save, ADR-0038 amendment of 2026-12-03; owner: "Yes to the direct save with one comment. The same rule should also apply for an AI agent. I don't foresee myself reviewing every single edit proposed by an AI agent."): ⌘S applies at once with "Saved N transactions. Undo" unless the change breaks a reconciled balance, adds a new ledger error, or touches rows not on screen; then this dialog opens. "Review…" opens it on request, and "Show changes" stays. | DialogShell, useToasts, error registry texts |
| **Undo (D5)** | The toast's Undo **acts at once only when nothing touched those entries since** (the exact or chain-mapped case, §3.3). Otherwise it opens ChangeView on the inverse plan; a later change that edited those entries refuses it ("undo it first"). Outcomes are stated as they are: "Undone. 40 transactions removed" or "Not undone: the file was edited outside the app". An undo is its own trail entry and cannot be undone (the owner's scope of 2026-12-07, §3.3). **⌘Z works only on the Activity page**, on the focused change (overflow). | ChangeView, `changes.propose_undo` |
| **Activity page (D1, D3, D10)** | `features/activity/`: a sidebar item with its own shortcut, ⌘7, the slot Query frees (ADR-0072 cut Query; Query leaves the sidebar in S-U1, the Activity item comes with S-U2; visual-language §5). `changes.list` in the DataTable: when, who (proposer → applier), why, net effect, status, a guard flag. Agents' changes carry **"Not reviewed"** (D1). **`R` = Looks right** on the focused change; **"Mark all reviewed"** applies to the filtered set (`changes.mark_reviewed`). Filters by account, date and client (D3). Enter opens ChangeView with Undo. Rows marked "Outside change, no Undo" are derived (§3.2). **"Undo everything this agent did since…"** is in the ⋯ menu of a client filter, and is one previewed change (§3.3). **Empty state:** "No changes yet. Changes you or an agent apply appear here, each with Undo." **Stale state:** the existing "Could not update… Showing what was read at 14:32" strip (S0203). **The band and bell** show only agent changes that broke a reconciled balance, with one link; "Not reviewed" stays a filter of this page, never a count in the band or bell (amends D10; owner, 2026-12-03: "Yes, this is okay."). **Nothing is shown from stale data**: a failed re-read hides it. | DataTable, ChangeView, band, bell |
| **"Show in Activity" (D3)** | A shared `useShowInActivity(content_hash)` action that any transaction or balance row can offer. It opens the change that wrote the entry, for example "Added by Claude Desktop, 2 Dec, request: 'import my November statement'", with Undo right there. Lane A puts it on the Transactions rows. | `changes.list {entry}` |

**How S-U1's parts are built** (the workspace routes, DataTable, the filters, the drill-down, the number family, AccountCombobox and the totals footer): `verticals/A-transactions.md` Part B, B.1 (S0219), with what S-U1 needs from S-Q (its SQ1-SQ5) and the slice plan.

**Waits:**
- for lane A: CommodityCombobox, FileDropZone, the import review table, the Transactions page (its design: `verticals/A-transactions.md`), and the transaction grid's compact density toggle (owner, 2026-12-03: "All recommended.");
- for lane B: ECharts and the viz registry;
- also waiting: SafeMarkdown.

---

## 7. Lane boundaries and mechanics

### 7.1 Ownership

| Lane | Backend | Engine | Frontend |
|---|---|---|---|
| **Shared** (one integrator) | `ops/`, `changes/`, `query/`, `api/`, `mcp/`, `main.py`, `platform/`, `workspaces/`, `mirror/` | `protocol/`, `ledger/` except `ledger/producers/` | `api/`, `app/`, `components/`, `domain/`, `platform/`, `features/activity/` |
| **A: import and reconciliation** | `importing/`, `transactions/`, `accounts/` | `ledger/producers/{txn_*,import_*,recon_*,account_*}.py` | `features/{import,transactions,accounts}/` |
| **B: dashboards** | `recipes/`, `content/` dashboards | none | `features/dashboards/` |
| **C: assistant** (later) | `ai/` | none | `features/assistant/` |

**What a lane may touch outside its own folders:**
- it may add a **new file** in a shared folder;
- it may change only the one-line **registration points**:
  - `main.py`'s registry tuple;
  - `ledger/producers/__init__.py`;
  - `app/router.ts`'s feature list;
  - the error registry, in the lane's own block.

Changing an existing shared file is a shared slice.

**Neighbours per mechanism** (PROCESS §3 step 2, T7). Each mechanism's brief and verifier check these; "bytes" is what a write path may change.

| Mechanism | Neighbours | Bytes it protects |
|---|---|---|
| Dispatcher | workspace gate, switch (re-ask), engine jobs queue, version tracker (`ledger_version`), error registry | none |
| PlanStore quotas | switch (drop), save job (`take`), MCP concurrency bound | none |
| `changes.apply` | `submit_confirm`, promotion guard, save job, recovery (INV-32), trail writer, history trim | the plan's files only (INV-01) |
| Trail writer | app folder identity, recovery, the history trim (the journal tag it reads), switch, bound/trim | `local/<key>/activity/` only |
| `data.undo` | trail chain, save, contract, guard | the undone change's files only |
| Guard | preview baseline generation, ack check, band and bell | none |
| `/mcp` and the bridge | caller gate, agent switch, run file, dispatcher, freshness check | `run/mcp.json` only |
| Dev launcher (S-L) | acceptance launcher, the owner's running app (ADR-0065), INV-24 | none (it starts processes) |

### 7.2 Shared records without collisions

- **ID ranges:**
  - slices: shared S0215–S0299, lane A S0300–, lane B S0400–, lane C S0500–;
  - backlog: shared BL-0380–BL-0499, A BL-0500–, B BL-0600–, C BL-0700–;
  - ADR and IMP numbers come only from the integrator.
- **Capability and intent rows** are edited only by the lane that owns them.
- **Generated files are never merged by hand**: `openapi.json`, `operations.json`, `frontend/src/api/generated/*`, `capabilities.md`, `intent-table.md`, `design/generated/*`. On a conflict, regenerate with the existing commands; `check_generated.py` proves the result.
- **Roadmap §1 and the shared rows' status** are edited only by the integrator.
- **Integration with no force-push:**
  1. A lane **merges** `next` into `lane/<x>`; it never rebases.
  2. It pushes `lane/<x>` after each landed slice, as a backup. That push is always a fast-forward, and it passes `check_push.py`, since the lane's HEAD is the pushed ref.
  3. The integrator, in the main checkout, runs `git merge --ff-only lane/<x>` on `next` and pushes `next`.
  4. Remote lane branches are never deleted by agents.
- **Load across lanes.** Agents run only the small tier. Heavy runs are scheduled by the integrator, one at a time across all lanes: mutants, the 54k tier, the full e2e suite.

### 7.3 Worktrees and the git hooks

- **The cause of the old breakage** was the Agent tool's `isolation: "worktree"`, which rewrote the shared `core.hooksPath`. Plain `git worktree add` does not.
  - The relative `.githooks` value resolves per worktree.
  - `extensions.worktreeConfig = true` is already set.
- **The owner runs, once per worktree, the main one included:** `git -C <wt> config --worktree core.hooksPath .githooks`. A later rewrite of the shared file then cannot switch the gates off. Agents cannot run this (the `core.hooksPath` rule in `.claude/hooks/guards.py`).
- **The one-time lane setup, as the owner ran it on 2026-12-03** for the first lane:
  1. `git -C ~/experiments/finzytrack worktree add ../finzytrack-shared-fe -b lane/shared-fe next`;
  2. `git -C <wt> config --worktree core.hooksPath .githooks`, for the new worktree and for the main checkout.
  
  A lane branch is pushed from inside its own worktree: `check_push.py` refuses a pushed ref that is not HEAD (§7.2).
- **Each worktree needs:** `uv sync --locked` in `backend/` and `engine/`, and `pnpm install` in `frontend/`.
- **Which hooks run:** those of the session's project folder (`$CLAUDE_PROJECT_DIR` in `.claude/settings.json`). Agents started from the main session run the main checkout's hooks wherever they work; a session opened in a lane worktree runs that worktree's copy.
- **Nothing confines an agent to its worktree** (corrected in S0218; the earlier sentence here was false, as S0217 found: `design/journal/S0217-lane-worktrees.md`). The guard hooks refuse, wherever the agent works: any use of the live data folder and writes into the legacy and release/0.2.x worktrees (each named), `git clean -x`, `--no-verify`, changes to `core.hooksPath`, writes to `.git/config` and to a worktree's `config.worktree`, writes to `corpora/MANIFEST.tsv` and force pushes (meta-tested inside a temp lane worktree: `scripts/tests/test_guards.py`, `InsideALane`). They do not refuse a write outside the checkout: Claude Code's OS sandbox did that until the owner switched it off (IMP-0085; PROCESS.md §11).
  - The owner's answer (2026-12-03, in session, to `design/inbox/answered/20261203-lane-worktrees-premise.md`): "option 2". So there is no allow-list of lane worktrees; the release/0.2.x worktree gets the legacy worktree's protection, and agent writes to a worktree's `config.worktree` are refused like `.git/config` (built in S0217).
  - The harness uses `--port 0` and `mkdtemp`.
- **Layout:** worktrees at sibling folders of the main checkout named `finzytrack-lane-a`, `finzytrack-lane-b` and `finzytrack-shared-fe`. Never `isolation: "worktree"`.
- **The chosen route:** agents started from the main session work in the lane folders, which the owner adds to that session with `/add-dir` (done on 2026-12-03: `/add-dir ~/experiments/finzytrack-shared-fe`). One implementer session opened in each worktree is the alternative; it runs that worktree's own hooks.

---

## 8. Final slice plan

**Review weights:**
- **Full:** verifier, red team, mutants. For ledger bytes and money.
- **Security:** Full plus a security red team.
- **Light:** tests, structure checks, one verifier round, and a fix round only for a High.

**Estimates** are ranges of agent working days per slice. Re-project at each exit (pace gates); they are not a schedule.

| # | Slice | Kind / weight | Rows | Depends on | Estimate | The owner can then |
|---|---|---|---|---|---|---|
| 1 | **S-L Dev launcher** | tooling / Light | new BL (dev launch) | none | 0.5–1 d | Run one command, `python3 scripts/dev_launch.py --workspace <folder>`. It refuses only the live data folder (INV-24). Git is never required: keeping the ledger under git is recommended, and the user decides (owner, 2026-12-03). It starts the sidecar the way `launcher.py` does and serves the frontend through Vite on loopback, with `server.allowedHosts` on (Vite's default) and a dev-only plugin that puts the token in the page as `__FT_SHELL__`. It proxies `/api`, `/health` and `/mcp` and opens the browser. Agents never start or stop it (ADR-0065). |
| 2 | **S-O Operations kernel** | backend / Light, plus the one architecture read for this layer | BL-0365, BL-0126 follow-up, ARCHITECTURE §2.2/§2.4 | none | 2–3 d | Nothing visible. `ledger.errors` and `workspace.version` run as operations, and `workspaces.current`, `query.schema` and `query.sql` exist. |
| 3 | **S-U1 UI foundations** | frontend / Light; one mock-up together with S-U2 (ADR-0071), showing D7's key map and the diff tab at 400 px; owner's picks | BL-0102 (routing part), CAP-UI-MONEY-FORMAT, CAP-TXN-DEEPLINK (the link half), D4, D6, D7; DataTable built to the transaction grid's requirements in `verticals/A-transactions.md` Part A (row and cell mode, the ledger grid, compact density, ⋯ on the row, the speed budget), the Transactions page staying lane A's; **Query leaves the sidebar** (visual-language §5; moved here from S-U2 on the owner's note of 2026-12-03, in session: "The shell opened. I'll note that it still has the Query sidebar item that we decided to remove.") | the mock-up; S-O; S-Q for AccountCombobox and the totals footer | 3–4 d | Workspace URLs. DataTable with the full key map, FilterBar, the drill-down link and chip, the number family and AccountCombobox, all shown in the gallery. Lanes A and B build their screens on them. |
| 4 | **S-Q List reads + totals** | backend / Light; **Full for `transactions.totals`** (money; Beancount's sum as the oracle) | CAP-TXN-QUERY (server half), CAP-ACCT-TREE (list half), D6's totals | S-O | 2–3 d | `accounts.list` and `transactions.list` with paging and filters, and exact totals for a whole filter: `transactions.totals` as defined in §5 (`by_root`, and `account` when an account is filtered), built here at Full weight before S-U1 (S0218 fix round 1). Both lanes build on them, and agents can ask "how much did I spend on X" with exact totals. S4's requirements SQ1-SQ7 and O1 are carried into §5. **Split in two** (S0231): the first part (S0231) builds the three operations with every filter, sort and cursor rule of §5 and the totals' Beancount oracle; the second part (S0234), consumers S4 and S-U2, adds each block's `key_digest` with the mirror's own transaction ordinal (BL-0388) and the `unbalanced` mark, filter, field and count (BL-0389). |
| 5 | **S-M MCP adapter** | backend + Settings section / Security | new rows CAP-MCP-SERVER and CAP-MCP-AGENT-SWITCH; CAP-AI-ANALYST (read path via SQL) | S-O | 3–4 d | Turn on "Allow AI agents", paste the snippet into Claude Desktop, and ask any question about the ledger (read-only). **Split in two** (S0232): the first part (S0232) builds the server (`POST /mcp`, the agent token and run file, the caller policy, the untrusted marks, the in-flight bound, BL-0384, BL-0386, BL-0387); the second (BL-0392) the stdio bridge, the Settings switch with the snippet, and the agents' freshness check (§4.5). |
| 6 | **S-W1a Protocol v3 + `txn.add`** | engine + backend / Full | new intent row `txn.add`; BL-0001 (its corpus part); protocol v3: splices, `net_effect`, `entries` with old values (D2, D3), and the account and date on `NewError` | S-O | 4–6 d | Nothing new for the owner. Proposals for one transaction work on test copies. **Split in two** (S0235): the first part (S0235, BL-0399) builds protocol v3 and the `txn.add` producer through the contract and the D1 corpus, decoded by the sidecar; the second (BL-0400, S0236) the operation `transactions.add`, its `Proposal` answer and MCP tool. Changed and removed `entries` are BL-0401. |
| 7 | **S-W1b Plan store, confirm extension, trail** | backend / Full | BL-0013, CAP-AI-PROPOSALS, INV-13 enforcement; D3 (the entries and accounts each change touched, `changes.list` filters, find by entry), D9 (the `link` in apply's answer; `--ui-origin`), the trail's size bound | S-W1a | 3–5 d | Agents can propose and apply on **test copies**, and each apply answers with a link to the change. Every change has a trail record that can be found by account, date, client or entry. **Split in two** (S0238): the first part (S0238) builds the plan's binding with `reason`, the per-caller quotas, `changes.apply` with the trail's pending and outcome records, the repeat apply and `changes.get`; the second (BL-0406) the reconciled-balance guard, `changes.list` and find by entry, the trail's bound, settling, outside changes, the `link` and `--ui-origin`, split again in S0239: the guard (S0239, BL-0406), `changes.list` with find by entry, outside changes and SR3-1's cap (BL-0409, S0240), the bound (BL-0410, S0244), settling (BL-0423, just before S-W2), the `link`, `--ui-origin` and `MCP_WAIT` (BL-0411, with S-U2). Agents' apply stays refused until S-U2 (T2). |
| 8 | **S-W2 Undo + promotion** | engine + backend / Full | CAP-DATA-UNDO, `data.undo` row amended, **the owner's one-line promotion** (decision C; the ADR-0014 rule was amended in S0215); D5 as narrowed by the owner on 2026-12-07 (§3.3 "Scope"): one change at a time, no redo, no sets; outcomes stated truthfully | S-W1b | 4–6 d | Undo any change, one at a time, through the agent. `txn.add` and `data.undo` are promoted together, and the window may apply on the real ledger. Agent applies on a real ledger still answer `AGENT_APPLY_NOT_YET` (T2). |
| 9 | **S-U2 ChangeView, ProposalReview, Undo, Activity** | frontend / Light | CAP-AI-PROPOSALS (UI), CAP-DATA-UNDO (UI); D1, D2, D3 ("Show in Activity"), D5, D8, D9 (the route), D10 (the Activity sidebar item with ⌘7, empty and stale states; Query left the sidebar in S-U1); ⌘Z on Activity; derived "Outside change" rows | S-U1, S-W1b; Undo after S-W2 | 4–6 d | Open an agent's link to see the change, read its net effect and entry table first, mark it reviewed with one key or a whole batch at once, and undo with a preview whenever later changes are involved. **The last line of this slice removes `AGENT_APPLY_NOT_YET`**, so agents may now apply on the real ledger. |

**S-W2's split (2026-12-07, before S0261; PROCESS.md §3: a slice is hours to two days, one mechanism each, and the trail family's fix-round history, S0238 3, S0240 5, S0244 1, S0254 2, S0256 1, S0259 1, keeps each mechanism out of a batch).** Row 8 is built as five slices, in this order:

| Part | Slice | Weight | Rows | Depends on | Estimate |
|---|---|---|---|---|---|
| W2a | The one pure "undone" rule (S-U2 B.2 item 7, T2) with its property test against a model of every way unknown outcomes could have gone, and `undone`, `undone_by`, `undo_refused` on `changes.list`'s rows and `changes.get` | backend / Full (an outcome a write reports: "undone", IMP-0078; verifier + data-safety red team, mutants) | BL-0450 | U2-1 (S0256) | 1 d |
| W2b | The engine's inverse producer `data.undo`: one change per call (owner, 2026-12-07: "Undo once, no redo"), per file mapped through the later records' splices when the hashes chain to the file now, else refused `changed_outside` (no fallback, owner, 2026-12-08); a later change's overlapping splice refused with its id; every tie (a later change wrote text where a deleted text goes back) refused `order_unknown` (ADR-0074 as amended); the intended change (removes, inserts, replaces) for the contract's check; the D1 corpus rows; the intent row `data.undo` amended to §3.3 | engine / Full (ledger bytes) | BL-0451 | none (engine only) | 1.5-2 d |
| W2c | `changes.propose_undo {change_id}` (one change; the owner's scope, §3.3): the refusals before planning by W2a's `undo_refused` (`CHANGE_NOT_SETTLED`, not applied, already undone, an undo, a newer record, not found), the engine request from the format-2 record, `CHANGE_TOUCHED_LATER {later}`, the `Proposal` with the change undone (who, when, summary), bound in the plan's preview hash; its MCP tool. **As built (S0267):** §3.3 "As built, the propose"; the engine's entries for removals are S0268, policy 4's `newer_after` BL-0465, the partial-line diff BL-0401 | backend / Full (a write path's plan) | BL-0452 | W2a, W2b | 1.5-2 d |
| W2d | Applying an undo through `changes.apply`: `undoes` written in the pending record from the plan's binding, an undo in flight known to the session's memory so a second undo of it answers `CHANGE_NOT_SETTLED` (T9), the outcome texts' rule for U2-10 ("Undone. N transactions removed.", "Not undone: …"; S-U2 B.2 item 7). Built by S0276 | backend / Full (a new write outcome) | BL-0453 | W2c | 1 d |
| W2e | Promotion: `PROMOTED` gains `txn.add` and `data.undo` on the owner's one line (§10 C, ADR-0014 as amended), quoted in its journal; INV-13's planned line, CAP-DATA-UNDO | backend / Full (the promotion guard) | BL-0454 | W2a-W2d landed; the owner's line, asked by the orchestrator | 0.25 d |

W2b may run before W2a (it touches only the engine); one writer at a time. Agents' apply stays `AGENT_APPLY_NOT_YET` after W2e (U2-11 lifts it).

**Parallelism (at most three writers):**
- **Phase 1:**
  - backend track: S-O, then S-Q, then S-M;
  - `shared-fe` worktree: S-L, then the mock-up, then S-U1 once the owner has picked and S-Q has landed.
- **Phase 2:**
  - backend track: S-W1a, S-W1b, S-W2;
  - `shared-fe` worktree: S-U2, starting once S-W1b lands;
  - **lane A** starts its read slices once S-Q, S-M and S-U1 have landed.
- **Phase 3:** the shared layer is done. Lane A continues and lane B starts. Lane B may start in phase 2 instead, while lane A waits on its design pass.

**When the shared layer is done, the owner can:**
- start v0.4 with one command on a copy of the ledger (under git if they choose);
- let Claude Desktop answer questions;
- add transactions through the agent with an explicit apply;
- open any change from the agent's link, or from "Show in Activity" on an entry;
- see who, why and the net effect first, and mark changes reviewed with one key or as a batch;
- undo them, with a preview whenever later changes are involved;
- be warned when a change breaks a reconciled balance.

**Lane A, first three slices** (order per ADR-0073: operations, then MCP, which is automatic, then UI; one design pass, a mock-up, before A's UI slices):
- **A1 `import.parse_file`**: CSV and XLS with the existing rule files, and OFX, plus `import.drafts` and the buckets (INV-14). Stage and query. Full on the amount-parsing core with the v0.3 oracle; Light elsewhere. About 4–6 d. The owner can then hand a statement to the agent and see it parsed.
- **A2 `accounts.balances`, `reconcile.status`, `reconcile.find_gaps`**: Full, money in `Decimal`, with the v0.3 oracle for balances (T3). About 4–6 d. The owner gets "why doesn't my balance match", answered through the agent (pain point 1).
- **A3 `import.propose_commit`**: mutator `import.commit`, with dedupe at commit (L4-02). Full. About 4–6 d. The owner can import through the agent, apply, review and undo.

Next comes `reconcile.propose_fix` (`recon.proceed`), then the import, reconcile and Transactions screens. The Transactions page is the drill-down target (D6): it shows the "From:" chip and the totals footer, and carries "Show in Activity" on its rows (D3).

**Lane B, first three slices** (one design pass, a mock-up, before B3; ADR-0072 amendment: port v0.3's dashboards, not invent):
- **B1 `dashboards.validate`**: `contracts/recipe.schema.json`, the one strict validator with located issues (ADR-0029), as a query op. Light. About 3–4 d.
- **B2 `recipes.run`**: the step DAG over the `QueryRunner` with `dsum` and the transforms the year and month reviews need. Full (money), with the v0.3 oracle on the seed dashboards. About 5–7 d.
- **B3 Year and month reviews**: ported as recipes, plus the Dashboards page with ECharts and the viz registry. Every figure is a drill-down link through `useDrillLink` (D6), and filters use AccountCombobox. Light. About 4–6 d. The owner sees their two main dashboards in v0.4, and agents can validate and run recipes.

---

## 9. Risks and remaining owner questions

**Settled since revision 1:**
- Q1 launch: the dev launcher (owner).
- Q2 trail: machine-local (decision C).
- Q3 agents: off until switched on (owner).
- Q4 clearance: promotion when the full-rigour slice lands (decision C).
- Q5 tool names: `area_verb`, agent-level.

**Open, cheapest option first:**

**Q6. "Looks right" key** (ADR-0071, INV-33).
- (a) **`R` on the focused row**, plus "Mark all reviewed" on the filtered set. It needs no new mechanism beyond the marker op.
- (b) Space, which clashes with row selection.
- Recommend (a). The mock-up confirms it.
- **Amended 2026-12-04** (owner: "Typing always edits; the shortcuts move to ⌥+letter everywhere on the grid"; S0237): the key is ⌥R, as every page letter shortcut on a table.

**Q8. Compact density toggle on tables** (UX overflow; ADR-0035). **Settled 2026-12-03:** (b), on the transaction grid only, remembered per table (owner: "All recommended."; §10 D).
- (a) **Not now.** The prop is reserved and the default density stays.
- (b) A toggle in the table header, remembered per table in scoped localStorage.
- This is the owner's call. Recommend (a) until a real screen feels crowded.

**Q7. Git** (ADR-0072 decision 3). Decided by the owner, 2026-12-03, in session: "DO NOT refuse a folder that isn't under git. While using git is a good idea and recommended, that's the user's decision. We are not forcing them to keep their ledgers under git." So nothing in the app or the launcher requires or checks for git. The user docs recommend it. The activity trail, Undo and the backups (INV-01) are the app's own safety net.

**Risks:**

| Risk | Handling |
|---|---|
| Protocol v3 changes the engine's preview answer | Full weight; the corpus reruns. The splices exist already, and `net_effect` is new money code under full rigour. |
| A record left without an outcome after a crash | Settled from the journal tag, then by hashes; `unknown` is shown, never guessed. |
| Undo after a broken sha chain | ~~Unique-text fallback; otherwise a clear refusal.~~ A clear refusal, `changed_outside` (owner, 2026-12-08: "No fallback"; §3.3 item 3). |
| Agents reading stale data | Per-call version check (§4.5), cost measured in S-M. |
| Lane collisions | Ownership (§7.1), ID ranges, regenerate-not-merge, one integrator, merges with no force-push. |
| Dev launcher token in a loopback page | Same-origin policy, Vite's host check and no CORS keep out web pages and DNS rebinding. Any program on the machine that can reach 127.0.0.1, other user accounts included, can load the page and read the token (S0216 round 1, F1): acceptable on a single-user machine and for dev use only; the packaged app (BL-0095) does not have this limit (owner, 2026-12-03: "For F1 (a) accept it as a stated limit. I'm the only one using my app"). |
| Synchronous query, propose and stage calls under client timeouts | Stated limit (§2.4). Apply is safe through `change_id`. |
| A drill-down total that differs from the dashboard's own figure | Both come from the same pinned generation with exact `Decimal` sums; lane B's tests assert that link totals equal the clicked figure on the seed dashboards. |
| The trail's size with large imports | 256 MB cap, about 1 KB per entry; a trimmed change loses its Undo, and the page says so (§3.2). |
| The change link opens a browser, not the packaged window | A stated limit until BL-0095 (§2.4). |

---

## 10. Reviews

### A. Technical review (tech-reviewer). Adopted unless noted

| Item | Change in this revision |
|---|---|
| **T1** (High, a) | Apply answers `{change_id, status}` from the trail; a retry never gets a blind "succeeded"; agents poll `changes.get` (§2.4). |
| **T2** | No agent apply on a real ledger until S-W2 and S-U2 have landed (`AGENT_APPLY_NOT_YET`, removed in S-U2). `txn.add` and `data.undo` are promoted together in S-W2 (§8). |
| **T3** | Money in `Decimal`, no SQL `SUM` over TEXT, explicit casts for filters and sorts. `accounts.balances` and `reconcile.status` move to lane A2 at full rigour with the v0.3 oracle (§5, §8). |
| **T4** | The guard counts only assertions that passed in the baseline. The pad case is a stated limit (§3.4). |
| **T5** | Spans are mapped through the splice chain, with a fallback to unique text (nearest copy; dropped by the owner in S0262, §3.3 item 3: an outside edit refuses). The refusal says "this file changed since". The `data.undo` row is amended in S-W2 (§3.3). |
| **T6** | The agent token is admitted only on `POST /mcp` and refused while access is off. The bridge sends `clientInfo` in `X-FT-Client`, marked "as claimed" (§4.1, §4.2). |
| **T7** | A neighbours table with "bytes it protects" (§7.1). Agent plan quota; the pending record is written in the job after `take` and the outcome at completion; agent calls in flight are bounded (§2.4, §4.2). |
| **T8** | The trail writer makes its folders, refuses links and syncs folders. A failed pending write refuses the apply. Settling uses the journal record first and hashes as a fallback. `undone_by` is derived (§3.2). |
| **T9** | S-W1 is split into S-W1a and S-W1b. S-R is dropped (the owner chose a dev launcher, S-L). Money reads and the Transactions page go to lane A. **Partial disagreement:** `transactions.list` stays in the shared S-Q, because it computes no money (text amounts and casts only) and lane B's drill-down needs it as much as lane A does. Only the Transactions *page* goes to lane A. |
| **T10** | The trail port is in `platform/`, the guard in `ops/`. `/mcp` is mounted in `app.api`, and `app.mcp` has no fastapi. ARCHITECTURE §2.2 and §2.4 are amended in S-O (§2.2). |

**Reviewer questions:**
1. **Sync or job id:** decided in §2.4. Query, propose and stage are synchronous, with a stated limit. Apply waits up to `MCP_WAIT` and then answers `change_id` with a status.
2. **Agents off by default:** per the owner (B).
3. **"Proposals waiting for review"** is dropped from the bell. D1's "Not reviewed" replaces it (§6).
4. **The trail records both proposer and applier** (§3.1).
5. **Exact versions:**
   - `mcp-types` 2.3.0, not the full `mcp` 2.3.0 SDK, which is rejected for its dependency weight;
   - `@tanstack/vue-table` 9.3.1 and `@tanstack/vue-virtual` 3.13.52.
   
   All are older than 14 days (EP-24). Their licences and lockfiles are checked in their slices.

**Overflow:**

| Item | Where it went |
|---|---|
| Cursor binding | adopted: `CURSOR_MISMATCH` (§5) |
| Declared codes for apply | adopted (§2.4) |
| `query.sql` as POST | adopted (§2.1, §2.3) |
| `reason` inside the hash | adopted (§2.4) |
| `change_id` unique across restarts | uuid7, plus exclusive create (§3.2) |
| Refusing undo of `pending` or `unknown` | adopted (§3.3) |
| A concurrent bridge | adopted (§4.1) |
| Unique tool names | the registry check (§2.1) |
| Lane branches pushed | adopted, with merges in place of rebases so no force-push is needed (§7.2) |
| Agents confined to their worktree | not true: nothing confines them since the sandbox went off (IMP-0085); corrected in S0218 (§7.3) |
| The load rule across lanes | adopted (§7.2) |
| Splice units | code points of decoded text (§1.1, §3.1) |

### B. The owner's answers, 2026-12-03, in session (verbatim)

- **UX proposals D1–D10:** "I am accepting all, but make sure that the review activity is easy and not cumbersome for the human user." Built into §6 under the owner's condition, easy and not cumbersome (table below).
- **Amount colours:** "Keep v0.3 colours". `MoneyText` keeps green and red by sign, with the real minus sign. The rest of D4's number family stays (§6).
- **Agent access:** "Off until switched on (Recommended)". The Settings switch "Allow AI agents" is off by default and shows the one-time Claude Desktop setup when turned on (ADR-0021; §4.2).
- **Launch:** "A dev launcher script (Recommended)". This is S-L, the first slice. S-R is out of the shared layer (§8).

### B1. Where each UX decision went (revision 3)

| UX | Where |
|---|---|
| D1 "Not reviewed" | §6 Activity; `changes.mark_reviewed`; "Looks right" (`R`, ⌥R since the owner's ⌥ rule of 2026-12-04, A-transactions.md keyboard map) and "Mark all reviewed"; replaces the bell's "proposals waiting" |
| D2 ChangeView | §6; protocol v3 `entries` and `net_effect` (§2.4); `breaks_reconciled` with before, after and off-by (§3.4); one component for proposal, Activity detail and Undo preview |
| D3 Show in Activity | trail records entries and accounts (§3.1); `changes.list` filters and find by entry (§3.2); `useShowInActivity` (§6) |
| D4 number family | §6, with v0.3's colours and the real minus sign |
| D5 Undo | §3.3: one change at a time, no redo (the owner's scope, 2026-12-07; sets and redo parked, BL-0455), truthful outcomes; §6: the toast acts at once only when nothing touched the entries since |
| D6 drill-down | `transactions.totals` at Full (§5); `useDrillLink`, the chip, focus return (§6) |
| D7 DataTable key map | §6; shown on the mock-up (S-U1) |
| D8 ProposalReview | §6: focus on the table, ⌘Enter / Esc, "Apply with 3 warnings" (relabelled "Save with N warnings ⌘↵" in S0218), stale plan, failed apply, focus return |
| D9 stable link | `/w/:ws/activity/:changeId`; `link` in apply's answer (§2.4) |
| D10 Activity in the sidebar | §6: ⌘7 (the slot Query frees; Query leaves in S-U1, §10 D), empty and stale states, a count never shown from stale data; visual-language §5 drops Query (in S-U1 since 2026-12-03) |

**UX overflow:**

| Item | Where it went |
|---|---|
| Density toggle | the owner's call (Q8); settled: the transaction grid only (§10 D) |
| Outside changes in the timeline | derived from breaks in the sha chain, with a stated limit (§3.2) |
| "Undo everything this agent did since…" | §3.3, S-W2 |
| ⌘Z | only on the Activity page (§6) |
| AccountCombobox | moved to shared, S-U1 |
| Diff tab at 400 px | §6, shown on the mock-up |
| Trail retention and size | 1000 changes / 256 MB (§3.2; the 365 days dropped by the owner, 2026-12-05, S0244) |

### C. Orchestrator decisions

- **The trail is machine-local**, in `local/<key>/activity/` (ADR-0017; §3.2).
- **A mutator is promoted for real ledgers when its full-rigour slice lands** (ADR-0072 decision 3), on the owner's one-line yes, quoted in that slice's journal (ADR-0014 amendment of 2026-12-03, made in S0215; owner: "One line from you (Recommended)"). That slice asks it: S-W2 for `txn.add` and `data.undo` (§8).

### D. The owner's answers of 2026-12-03 after revision 3 (in session, verbatim; S0218)

| Answer | Where it went |
|---|---|
| The transaction table's proposals D1-D19 and the orchestrator's additions: "All recommended."; the design: "Yes, you have my go-ahead on the table design." | `verticals/A-transactions.md` (Part A and its Reviews); the totals rule (§5); one DataTable with row mode and cell mode, ChangeView's grouped posting rows, the compact toggle on the transaction grid (§6; §9 Q8) |
| Direct save: "Yes to the direct save with one comment. The same rule should also apply for an AI agent. I don't foresee myself reviewing every single edit proposed by an AI agent." | §2.4 item 5; §4.4's instructions (agents apply directly when the user asked, reply after with the summary and the Activity link, and ask first only on warnings); §6 ProposalReview; ADR-0038 amendment of 2026-12-03; ADR-0073's note on it |
| The band and bell showing only agent changes that broke a reconciled balance, "Not reviewed" an Activity filter only: "Yes, this is okay." | §6 Activity page (amends D10); §3.4 |
| Row actions: "Yes to the ⋯ menu." | §6 DataTable |
| Query in the shell: "The shell opened. I'll note that it still has the Query sidebar item that we decided to remove." | §8 row 3: Query leaves the sidebar in S-U1 (roadmap S4), not S-U2; the Activity item stays with S-U2 (S9); visual-language §5 |
| Activity clearing: "Yes, add it." | §3.2; CAP-SET-ACTIVITY-CLEAR |
| Lane worktrees: "option 2" | §1.7 and §7.3 corrected; the guard change is S0217's (`design/inbox/answered/20261203-lane-worktrees-premise.md`) |
