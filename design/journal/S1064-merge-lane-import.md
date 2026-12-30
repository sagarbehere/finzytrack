# S1064: merge lane/import (eccb2e7c) into `next`

## Brief
- Policy question (PROCESS.md §3.1): none: an integration merge, no new mechanism and no write outcome.
- Goal: `next` takes lane/import's S1500-S1515 (the statement readers and the anchor check, the matcher S1510, the email
  reader S1512 and lane/import-email, the secrets store S1506, the `Llm` port and the AI provider's settings S1507-S1508,
  the categorizer's part 1 S1514, and S1515's part 1: the import session store in segments, its fold at the byte bound
  and its durability through a crash and a power loss, RT-1 to RT-3) beside `next`'s S1055-S1062 (the commodities list,
  S1057's `trail` scope and `afterWrite`, S1060's `CHANGE_TOO_LARGE`, S1061's engine-windows shards, lane/dashboards'
  S2500-S2515). The lane's CI at eccb2e7c is green (orchestrator B).
- Vertical design: none.
- Implements: PROCESS.md §10.4 (weekly lane merge), §6.4-6.5, §9.3 (the reflection). §4.4's broad review is not due:
  this is the second weekly lane merge since G2's broad review (S1062 the first).
- Capabilities: none changed by the merge.
- Invariants touched: INV-19 (generated files regenerated, never hand-merged); INV-22 through S1052's outcome rule, read
  below.
- Kind and weight: merge; Light.
- Write path: none (the lane's session store comes in unchanged: `next` did not change `platform/sessions.py` since the
  base).
- Dependencies added: none by the merge (the lane's lockfile changes merged without conflict; `next` changed neither
  lockfile since the base).
- Boards: none (the lane changed no screen; its only frontend files are generated).
- Acceptance tests: both sides' suites and the full gate (GATES.md full mode) at the merge.
- Inferences: none made by the merge.
- Expected doc impact: this journal; a reflection in `design/process/reflections/`.
- Neighbours: the places where the sides meet (Decisions).
- Open questions: none.

## Decisions
Merge base 64f3fe24 (S1513's merge of `next` into the lane); the lane 152 commits ahead, `next` 106. `git merge`
stopped on 22 files; 53 more files both sides changed merged by text (75 in all, `comm` of both sides' changed files
since the base), each read below or shown equal to one side.

**Conflicts and their resolutions**
- `backend/.importlinter`: the edge's slice line holds both sides' slices (`app.commodities`, `app.recipes`; `app.secrets`,
  `app.ai`); the pure-core contract both (`app.importing.email.core`, `app.recipes.core`, beside the lane's
  `app.categorizer.core`). The other contracts already named all of them; the lane's `llm-in-one-adapter` contract
  came in whole.
- `backend/tests/architecture/test_contracts.py` (T9's planted line): the merged `.importlinter` line, so the plant still
  finds it.
- `backend/src/app/ops/op.py`, `backend/src/app/ops/registry.py`: the one meeting of mechanisms. The lane's `Op.answer_book`
  (S1506) and `next`'s `declared_writes="trail"` (S1057) are independent fields; both are kept. The registry's checks:
  the lane's answer-book rule, then `next`'s declared-write chain (a write declared on a non-stage, `config` on an
  AI-callable stage, `trail` on an app-scope stage). `next`'s refusal text for a non-stage says "a {kind} write", which
  for `config` is the lane's words. The docstring counts seven fields and names `trail`, `app.ai` and `app.secrets`.
- `backend/src/app/main.py` (imports, `UserContainer`), `backend/src/app/workspaces/containers.py` (`recipe_cache` and
  `secret_store`, `secrets()`), `backend/src/app/mirror/reader.py` (`choices` and the lane's five readers),
  `backend/tests/api/support.py` (`sql_children` and `ai`): both sides' additions.
- `backend/tests/mcp/test_tool_guidance.py`, `backend/tests/mcp/test_encoder.py` (the counts of tools): 30 at the base,
  `next` 36 (+6: `commodities_list`, five dashboards tools), the lane 32 (+2: `import_parse_file`,
  `import_drafts_list`), so 38; each comment names both sides' additions. The window-only list (the lane's
  `secrets_*`, `ai_provider_*`) merged by text.
- `design/backlog.md`: the union (the lane's 46 BL-15xx rows before `next`'s 21 BL-25xx, `next`'s BL-1155..BL-1163 before
  the lane's BL-1560, BL-1561); no ID appears twice.
- `design/process/IMPROVEMENTS.md`: the lane's "Proposed (S1502)" entry, already marked superseded by IMP-0133, kept after
  IMP-0149.
- `design/specs/shared-layer.md` §2.1: the lane's paragraph on window-only config writes (the `ai.provider.*` and
  `secrets.*` stages, the answer-book exemption) with `next`'s `writes` and `scope` lines (`trail`, `afterWrite`).
- `design/journal/S2508-*.md`, `S2511-*.md` (add/add): the lane carried lane/dashboards' hand-offs of S2508 and S2511
  (fcfdca90); `next` has their landed journals, which are taken. Every code and test file of the two slices is equal on
  both sides.
- `contracts/openapi.json`, `design/capabilities.md`, `frontend/src/api/generated/{openapi.ts, keys.gen.ts,
  errors.gen.ts, decode.gen.ts, limits.gen.ts}` (generated): the lane's side taken, then every path of
  `check_generated.GENERATORS` generated again in order (twice, the second a no-op); these seven were rewritten,
  `contracts/operations.json` already matched. `check_generated.py --all` is clean.

**Merged by text, read for meaning**
- `backend/src/app/platform/errors/registry.py` (S1052's rule: every code `changes.apply` declares has an outcome, and
  only those): the lane's 29 codes (the import readers', `IMPORT_TOO_LARGE`, the secrets' and the AI provider's) keep
  `outcome=None`; the lane changed nothing under `app/changes` or `app/transactions`, and `changes.apply` declares none
  of them (read from the merged registry: no code with an outcome outside `changes.apply`'s).
- S1060's rule (every `propose` declares `CHANGE_TOO_LARGE`): the lane adds no `propose` operation (the merged registry's
  proposes are `transactions.add`, `.propose_changes`, `.propose_edit`, `.propose_delete`, `reconcile.propose_check`,
  all declaring it, and `changes.propose_undo` with `UNDO_TOO_LARGE`), so nothing was declared in the merge.
- `backend/src/app/platform/sessions.py`: `next` did not change it since the base, so the merge holds the lane's
  version (S1515's RT-1 to RT-3). `next`'s caller, the Transactions drafts, runs in the backend suite with the lane's
  `test_session_store_power.py`.
- `ops/dispatcher.py`, `api/container.py`, `mcp/jobs.py`, `mirror/listing.py`, `platform/state_registry.py`,
  `windows_pending.py`, `INVARIANTS.md`, `ARCHITECTURE.md`, `capabilities.toml`, `conventions.md`, `roadmap.md`,
  `A-transactions.md`, `concept_counters.py`, `test_push_gate.py`, `test_operations.py`, `test_levels.py`,
  `test_registry.py`, `test_error_registry.py`, `contract.test.ts`: both sides' additions, in different places.
- S2508's and S2511's files (`clock_tick.py`, `node_id_guard.py` in both packages, `check_invariants.py`, the platform
  and engine tests they touched): equal to `next`'s after the merge. `engine-jobs.md` and `GATES.md` hold `next`'s
  later lines (S2508's V2, S1061's shards).
- `.github/workflows/ci.yml`: the lane did not change it. `next`'s seven backend-windows shards and S1061's three
  engine-windows shards stay. The lane's new test folders run in one shard each: `tests/importing` and
  `tests/platform` in `mcp-importing` (named), `tests/ai`, `tests/categorizer`, `tests/secrets`, `tests/domain` in
  `rest` (no `--ignore` names them). `scripts/tests/test_ci_workflows.py` checks each file runs once.
- S1057's rules: the lane changed no frontend source outside `src/api/generated`, so no window caller of a declared
  write and no hand refresh came in; nothing to fix. The shell: the lane did not touch it.

**Reflection (PROCESS.md §9.3):** `design/process/reflections/2026-12-30-S1061-S1515.md`, from `retro_tally.py`.

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Checks added: none. Population: `git merge` listed 22 conflicts; `comm` of both sides' changed files since 64f3fe24
  listed 75 files changed on both sides, each read above.
- The gates at the final head are reported in the hand-off to the orchestrator.

## Retro
- Build about 60 min, fix 0 min, 0 verifier rounds, findings 0H/0M/0L. Cheaper gate: the lane's carry of another lane's hand-offs (S2508, S2511) cost two add/add conflicts; a lane takes another lane's shared fix only once it has landed on `next`. Process checks: none fired
