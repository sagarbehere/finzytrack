# S1504: lane/import merges `next` (2b06299b)

## Brief
- **Goal:** an integration merge of `origin/next` at 2b06299b into `lane/import` (base 30672be6; merge base 699a19aa;
  `next` 80 commits ahead, the lane 54), as a merge commit (no rebase, no force push), per shared-layer §7.2. `next`
  brings S1001-S1023: the MCP rig's served loop (S1001), the heavy gate's worker share (S1002), AI app keys K1c and K2
  (S1006, S1008: identity by key id, `PlanCaller.same`, the level table), the retired-terms change (S1009), the
  Transactions drafts and proposes (S1010-S1013), the broad review's records and Phase S closed (S1017), the engine's
  kernel package and import contracts in both packages (S1018), one booked decoder (S1019), the mirror's error
  entries table and its `EXPORT_VERSION` (S1022), `txn.add` over the builder (S1021), the Windows test fix, and the
  table anchor (S1023). Settle the two rows the merge owes: **BL-1007** (lane/import's four caller-identity sites)
  and **BL-1011** (the lane's `ALLOW` entries for the bare R4 term). Make the lane's code pass the new contracts
  (S1018: `slice-layers`, `cores-pure` over `app.importing.*`).
- **Vertical design:** none (a merge).
- **Implements:** shared-layer §7.2 (lane merges; generated files regenerated, never merged by hand; the three
  versioned records' order); S-K-ai-app-keys §10 (an AI app is its key, BL-1007); IMP-0133 (BL-1011).
- **Capabilities:** none changed.
- **Invariants touched:** INV-12 (layering, now checked by the contracts), INV-19 (generated files), INV-24.
- **Kind:** an integration of landed work; product code changes only at BL-1007's four sites. Weight: Light, with
  the full gate (pre-push full mode).
- **Risk class / lane:** Medium / full lane (the session store and the import's operations are on the staged-state
  path; BL-1007's sites decide who owns an import).
- **The three versioned shared records:** the lane changes none of them. `git diff 699a19aa 30672be6` over
  `contracts/mirror-ddl.sql`, `engine/src/ledger_engine/mirror/`, `engine/src/ledger_engine/protocol/`,
  `contracts/engine-protocol.schema.json` and `backend/src/app/platform/trail.py` is empty (the lane has no engine
  change at all). The mirror DDL, the checksums and the protocol schema come from `next` unchanged;
  `check_generated.py --all` proves them.
- **Acceptance tests:**
  - `backend/tests/architecture/test_caller_identity.py` (S1006; BL-1007's must-not-pass): fails on the merged tree
    until the four sites use `same` and the creation key the key id.
  - `backend/tests/importing/test_caller_rename.py` (new; BL-1007's "a rename test per site"): a create's retry after
    the key's rename answers its first import and makes no second one (`SessionStore.earlier`); a renamed key adds a
    file to its own import (`_room`) and lists its drafts (`import.drafts.list`); the creation turn is the key's,
    whatever its name (`_parse_queue`). Each fails on the merge with the lane's sites unfixed.
  - BL-1011: `scripts/tests/test_check_retired_terms.py` (`Allowlist.test_an_entry_needs_a_reason_and_a_known_term`,
    `BareR4AfterS1009.test_a_review_or_design_numbering_r4_passes`) and `check_retired_terms.py` over the tree.
  - Both packages' contract tests and `lint-imports`; the backend, engine and frontend suites; the meta-tests;
    `check_generated.py`; pyright on every platform; the full pre-push gate.
- **Expected doc impact:** backlog rows BL-0521, BL-1007, BL-1011, BL-1508; `IMPROVEMENTS.md` (S1502's proposal marked
  superseded); the ADR index rows ADR-0025..0027 (both sides' amendments). No spec change.
- **Neighbours:** BL-1007's sites share the session store's owner checks (`view`, `edits`, `answer_of` on `next`
  already use `same`) and the creation count (`count_key`, by key since S1006); the rename tests cover each way in.
- **Open questions:** none for the owner.

## Decisions
- **Conflicts and their resolution** (20 files; generated files regenerated, never merged by hand):
  - `backend/src/app/importing/operations.py` (imports): the lane's list, with `FAMILY` from
    `app.importing.session_family` (S1018 moved it out of `core/`).
  - `backend/src/app/ops/fields.py`: the lane moved `MAX_AMOUNT_DIGITS` to `app.domain.money` (S1503); `next` added
    `MAX_REASON` (S1021). Both kept.
  - `backend/src/app/platform/errors/{__init__,registry}.py`, `tests/api/test_error_registry.py`,
    `frontend/tests/unit/api/contract.test.ts`: both sides' codes (the lane's S1500 import codes, `next`'s S1008
    agent codes and S1012/S1013 draft and target codes).
  - `backend/src/app/platform/sessions.py`: `Step.body` keeps the lane's required keyword (S1500, V3-2: a stage that
    forgot its digest is refused) with `next`'s `grows` field after it; the lane's `earlier`/`full` beside `next`'s
    `read_edits`/`edits`/`last_edits`/`answer_of`.
  - `backend/tests/architecture/test_stage_request_id.py`: both sides' stage cases (`import.parse_file`, the two
    draft stages).
  - `backend/tests/importing/test_session_operations.py`: `next`'s imports, without `Step` from the store (the lane's
    `tests.platform.steps.Step` fills the body).
  - `backend/tests/mcp/test_encoder.py`, `test_tool_guidance.py`: both sides' tools (19 at the base, +2 lane, +7
    `next` = 28) and free-text detail fields (29 at the base, +10 lane, +11 `next` = 50); the lane's `~` end mark
    with `next`'s `default=dataclasses.asdict`.
  - `backend/tests/mcp/test_keys_gate.py`, `backend/tests/mcp/support.py`: **`next`'s files, the lane's dropped.**
    Both sides fixed one fault (the rig's per-call `asyncio.run` cancelling a key's use write): the lane in S1501 (a
    portal loop for the keys tests, BL-1508), `next` in S1001 (`tests.served_loop.run_as_served` for every agent
    call, with its own late-write test, and S1006's tests built on it). `next`'s fix covers every agent test and is
    the integrator's; the lane's late-write test duplicates S1001's
    (`test_a_uses_write_still_waiting_for_its_worker_when_the_answer_is_complete_is_made`). BL-1508 records it.
  - `scripts/check_retired_terms.py`: `next`'s (BL-1011: neither side's R4 entries; the roadmap's R4 entry went with
    S1009 too).
  - `design/backlog.md`: BL-0521 (the lane's done row, with `next`'s `[deep-nesting]` sighting added); the lane's rows
    BL-0535..BL-0539 and BL-0634 kept; `next`'s BL-1000..BL-1067 before the lane's BL-1500..BL-1512.
  - `design/decisions/README.md`: ADR-0025 from `next` (S1007's amendment), ADR-0026/0027 from the lane (S1502's).
  - `design/process/IMPROVEMENTS.md`: `next`'s IMP-0131..0138 (and the IMP-0130 amendment line, which belongs to
    the entry above it), then S1502's proposal, its status now "superseded by IMP-0133" (BL-1011).
  - `contracts/openapi.json`, `contracts/operations.json`, `frontend/src/api/generated/*`: regenerated by their
    generators (`export_openapi.py`, `export_operations.py`, `gen-api-types.mjs`, `gen-api-extras.mjs`);
    `check_generated.py --all` green.
- **BL-1007, the four sites (agent, the row's fix):** `sessions.py` `earlier` `not v.owner.same(owner)`;
  `operations.py` `_room` `not held.owner.same(owner)`, `_drafts` `not v.owner.same(viewer)`, and `_parse_queue`
  `creation_key(FAMILY.name, *count_key(caller.as_plan()))`, as `next`'s `transactions.drafts.stage` builds it (the
  window's turn by kind, an AI app's by key id). `full` already counted by `count_key`.
- **BL-1011:** `next`'s `ALLOW` list (none of the lane's four R4 entries); S1502's proposal marked superseded.
- **Contracts (S1018):** the lane's code under `app.importing.*` passes `slice-layers` and `cores-pure` with no change
  (`lint-imports`: 15 kept, 0 broken), so no exception or row is needed.
- **The AI app level table (S1008, `tests/mcp/test_levels.py`):** the lane's two new operations placed by the table's
  rule (design §5: a query needs "Read only", every other kind "Read and change"): `import.drafts.list` (query) in
  `QUERIES`, `import.parse_file` (stage, it makes an import) in `CHANGES`. A "Read only" key cannot start an import,
  as it cannot discard one.
- **BL-0521's quarantine, brought back by the lane's earlier merge (agent; found here):** S0338 lifted the
  `[unclosed-aggregates]` quarantine on the lane (6595e6fa), but the lane's merge of `next` at 71fdba7b took `next`'s
  quarantined form back, with its date 2026-12-20; the lane has carried the skip since, beside S0338's fix. The merge
  restores S0338's landed form (no `_QUARANTINED`; all 14 shapes run under the frozen heap).
- **What the merge broke beyond the conflicts (found by the full gate's pyright at the first hand-off commit):**
  `next`'s session store gained the outcome `TooLarge` (S1012, a family's byte bound); the lane's `_parsed` match did
  not name it. Import's family sets no byte bound, so it joins the unreachable `NotNow | Stale` case
  (`INTERNAL`, no cover), as `next`'s discard does. Two test-only type errors: the encoder test's two `draft` names
  (the lane's dict, `next`'s `DraftAnswer`; `next`'s is `held` now) and `@override` on the rename test's fake.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- **Checks that accept, tag or refuse, each with its must-not-pass test:**
  - The four owner checks of BL-1007 (who an import belongs to; product security: another caller's import is never
    told or touched) → `backend/tests/importing/test_caller_rename.py` (one test per site) and
    `backend/tests/architecture/test_caller_identity.py` (S1006's scan).
  - The AI app level of the two lane operations (`tests/mcp/test_levels.py`'s table) → the table's own test, which
    failed on the merge until they were placed (`test_the_level_table_pins_every_operation_offered_to_ai_apps`).
  - No check loosened. BL-1011 removes no term: the R4 entries go because `next` dropped the bare term (IMP-0133).
- **Self-mutation** (`scripts/mutants.py`, plan in the session scratchpad; each run in a copy, the command asserting
  that `app.__file__` lies in the copy's `backend/src`): 4 tried, 4 killed at hand-off; at landing 5 tried, 5 killed
  (the verifier's m7, `earlier` with no owner check, added): `earlier`, `_room` and `_drafts` back to
  `!=`, and the creation turn by name. A first run had `earlier` surviving: the create's own repeat lookup answers
  the retry anyway while the file is still there; the test now removes the file before the retry (the case `earlier`
  exists for, S1500), and the mutant is killed.
- **Population:** BL-1007's sites as S1006's scan reports them on lane/import (4: `sessions.py` `earlier`,
  `operations.py` `_room`, `_parse_queue`, `_drafts`), all fixed; the scan finds none on the merged tree. Conflicted
  files: 20 (git's unmerged list), each listed under Decisions. Agent-offered operations: 28 (19 at the base, +2
  lane, +7 `next`), each in the level table.

## Verifier
- Round 1, head 5f21e05a: PASS WITH FINDINGS. Settled in the landing commit (tests and docs only; no round 2).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F-1 | Medium | c | No test held `SessionStore.earlier`'s owner check against another caller (mutant m7, the check removed, passed every test). `test_a_request_id_of_another_caller_does_not_answer_its_import` (the verifier's repro, in `test_caller_rename.py`): the window reusing an AI app's create request id after the file is gone gets `FILE_UNREADABLE`, never the app's import; m7 killed. |
| F-2 | Low | d | `staged.py`'s docstring and A-import's I4 stated limit still said an AI caller's count goes by its claimed name; both now say by key id (`count_key`, S1006). |

## Retro
- Build about 2.5 h, fix 15 min, 1 verifier round, findings 0H/1M/1L. Cheaper gate: a lane merge should run pyright and
  a mutant per changed owner check (each way: renamed and other caller) before its hand-off commit. Process checks:
  pyright 1 catch (the unhandled `TooLarge`), the S1008 level table 1 catch, S1006's identity scan 1 catch.
