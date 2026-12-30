# S1069: merge lane/import (e3b3eb2c) and lane/dashboards (db3535ea) into `next`

## Brief
- Policy question (PROCESS.md §3.1): none: an integration merge, no new mechanism and no write outcome.
- Goal: `next` (c269a20f: S1065-S1068, S2007) takes lane/import's S1516-S1520 (`import.drafts.update` and
  `.totals`, decisions on flagged lines, `import.stage_rows`, the currency and Balance column checks, session
  formats 4 and 5; S1519 its merge of `next`) and lane/dashboards' S2514, S2516, S2517 (`dashboards.run` in a child
  process, its merge of `next`, a run that ends when its client left). Both lane heads are green on CI (orchestrator
  B's CI runs at e3b3eb2c and db3535ea).
- Vertical design: none.
- Implements: PROCESS.md §10.4 (weekly lane merge), §6.4-6.5, §9.3 (the reflection), §4.4 (the broad review check).
- Capabilities: none changed by the merge (each lane's rows come in as the lane wrote them).
- Invariants touched: INV-19 (generated files regenerated, never hand-merged); INV-22 through S1052's outcome rule,
  read below.
- Kind and weight: merge; Light.
- Write path: none changed by the merge. One meeting read below: `next`'s S1066 settle and the lane's session formats.
- Dependencies added: none (no lockfile, `pyproject.toml` or `package.json` changed on either lane since the base;
  `uv sync --locked` in `backend/` and `engine/` and `pnpm install --frozen-lockfile` in `frontend/` ran clean).
- Boards: none (neither lane changed a screen; their frontend files are generated, plus `contract.test.ts`).
- Acceptance tests: every side's suites and the full gate (GATES.md full mode) at the merge, with the whole
  Playwright suite.
- Inferences: none made by the merge.
- Expected doc impact: this journal; a reflection in `design/process/reflections/`.
- Neighbours: the places where the sides meet (Decisions).
- Open questions: none.

## Decisions
Merge base of all three heads 20d9d93e (S1063; each lane merged `next` there: S1519, S2516). Since it, `next` 15
commits and 90 files, lane/import 33 and 65, lane/dashboards 39 and 93. **Two merge commits, lane/import first**,
not one octopus: an octopus stops on any conflict and records no per-lane resolution, and the sides conflict in the
same generated files and counts; one commit per lane keeps each lane's resolutions readable and bisectable.
Conflicts: 3 in the first merge, 5 in the second (8 in all). Files changed on both sides (`comm` of the changed-file
lists since the base): `next` and lane/import 12, `next` and lane/dashboards 11, the two lanes 18; each is read below.

**First merge: lane/import (3920269f)**
- `design/specs/shared-layer.md` §2.1 (conflict): `next`'s new bullet (S1066: a proposed draft is settled from this
  run's proof only) above the lane's longer session-format bullet (S1516's rule "a new kind of edit raises the
  format", formats 4 and 5); `next` had not changed the format bullet.
- `contracts/openapi.json`, `frontend/src/api/generated/openapi.ts` (conflicts, generated): the lane's side taken,
  then every path of `check_generated.GENERATORS` generated again in order (the second pass a no-op); these two were
  rewritten, `operations.json` and `keys.gen.ts` (merged by text) already matched.
- Merged by text, read: `tests/architecture/test_operations.py`, `tests/ops/test_registry.py`, `tests/mcp/test_tools.py`
  (both sides' operation names); `tests/architecture/test_stage_request_id.py` (the lane's `_update` and `_stage_rows`
  cases beside `next`'s `_draft_settle`; all three lists hold the five stages); `tests/mcp/test_tool_guidance.py`
  (41 offered tools: `next`'s settle is the window's alone, so it adds no tool; the hidden list holds it); `backlog.md`
  (the lane's BL-1553..1557, BL-1562..1566; no ID twice); `capabilities.toml` (the lane's notes only).
- **The meeting of S1066 and the session formats.** S1066 added two events to `app.transactions.drafts.CHART`
  (`reopened`: proposed to open; `settled`: open to open) and did not change `app.platform.sessions`; the lane raised
  the session format to 5 with the rule that an edit an earlier build does not know raises it. A settle writes no new
  edit kind: a session line carries its resulting state (`"st"`), and the reader (`_applied`) reads that state and the
  plan id, never the event's name. A build before S1066 reads a reopened draft as `open`, which is what it is. No
  format question, nothing changed.
- S1052's rule (every code `changes.apply` declares has an outcome): the lane's new codes (`SOURCE_COMPLETE`,
  `SIGN_CONTRADICTS_BALANCE`, `CURRENCY_UNKNOWN`, `SESSION_STALE`, `IMPORT_LINE_UNKNOWN`,
  `SEVERAL_CATEGORIES`) keep `outcome=None`; `changes.apply`
  declares none of them, and `registry_problems(REGISTRY.ops)` over the merged registry is empty.
- **BL-2517** (the brief's point): both lanes mark it done with `S2505` as evidence, but the fix is `next`'s S1056
  (0d246dea: "BL-1158 (and lane/dashboards' BL-2517)"); the evidence cell now reads "`S2505`; done in `S1056`".

**Second merge: lane/dashboards (50e97366)**
- `backend/tests/mcp/test_encoder.py` (conflict, the wrapped details' count): 68 at the base, lane/import +3
  (S1516's `IMPORT_LINE_UNKNOWN` and `SEVERAL_CATEGORIES`, S1520's `CURRENCY_UNKNOWN`), lane/dashboards +1 (S2514's
  `RECIPE_INVALID`), so 72; the comment names each.
- `backend/tests/mcp/test_tool_guidance.py` (conflict, the window-only tools): `next`'s `transactions_drafts_settle`
  first and the lane's `dashboards_run` last, in the registry's order; the lane's comment line kept.
- `design/backlog.md` (conflict, BL-2517): the first merge's evidence cell kept. Union otherwise; no ID twice.
- `contracts/openapi.json`, `frontend/src/api/generated/openapi.ts` (conflicts, generated): as in the first merge;
  the other generated files (`operations.json`, `errors.gen.ts`, `decode.gen.ts`, `keys.gen.ts`,
  `dashboard-catalog.json`, `capabilities.md`) already matched. `check_generated.py --all` is clean.
- Merged by text, read: `platform/errors/{__init__,registry}.py` and `tests/api/test_error_registry.py` (the lane's
  five `dashboards.run` codes beside lane/import's; S1052: reads, no outcome, `changes.apply` declares none),
  `contract.test.ts` (the union of codes), `test_operations.py`, `test_registry.py`, `ARCHITECTURE.md` (the
  `mirror/apart*.py` lines, `RunPlaces` in the state table), `capabilities.toml` (CAP-DASH-RUN, -PARTIAL-RUN,
  ENGINE-SQLITE to partial), `roadmap.md` (each lane's own row), `shared-layer.md` (§2.2's `stops_when_left` and
  `left()` beside §2.1's S1066 and format bullets).
- **S2517's `Op.stops_when_left`**: only `dashboards.run` declares it (read from the merged registry), the registry
  refuses it on any kind but a query and on a joined operation, and the dispatcher hands `left` only to a query that
  declares it. No operation from lane/import or `next`'s S1066 sets it.
- S2514's `app.mirror.apart`, the NOT_READERS line in `scripts/tests/test_push_gate.py`: the lane's alone, merged
  unchanged (neither `next` nor lane/import touched them since the base).

**Both merges**
- S1063's rule (no test module imports another): the merged tree's meta-test passes (gates below); the lanes' new
  helpers sit in `*_support.py` (`stage_rows_support.py`, `session_segments_support.py`, `apart_support.py`,
  `run_support.py`, `encoder_support.py`, `served_support.py`).
- S1068's per-open read list (`frontend/tests/unit/fixtures/openReads.ts`, `e2e/loadErrors.ts`): neither lane changed
  frontend source (only `src/api/generated` and `contract.test.ts`), so no shell read came in.
- `.github/workflows/ci.yml`: neither lane changed it; not touched (orchestrator B holds the importing shard's
  re-split). **The importing shard is over 40 min**: on lane/import's CI run at e3b3eb2c (S1065's eleven shards, the
  lane's tests) `backend-windows (importing)` took 41.8 min, the next slowest 24.2; lane/dashboards adds nothing to it
  (its tests run in `mcp-recipes`, 22.6 min on lane/dashboards' run at db3535ea). For B's re-split.

**Fixed in the merge: three of lane/dashboards' S2514 tests fail on this Mac.** The backend suite at 0130137f stopped
on `tests/mirror/test_apart.py::test_no_child_outlives_a_sidecar_that_was_killed[preparing]` and
`tests/mirror/test_prepare_apart.py::test_a_statement_the_checks_end_cuts_is_not_called_costly`; at f8797ff7, after a
first fix, on `test_apart.py::test_a_child_is_ended_when_the_workspace_closes_or_the_app_quits[preparing-the app
quits]`. Not the merge's: the first fails as well on lane/dashboards' own tree at db3535ea, run as old code (`git
archive` of db3535ea, `PYTHONPATH` set, `app.__file__` in that tree; 2 of 2 runs). The cause, measured: the tests'
24-link CTE chain was to keep a child preparing for "minutes", but here (SQLite 3.53.1) it fills the 1 GiB heap and is
`too_costly` in 0.86 to 1.08 s (child start included), before the tests' 1.0 s and 1.5 s marks. CI runs no macOS job,
so the lane's green CI could not see it. A 20-link chain stays within that heap and prepares for 13.5 s here (then
a `Mistake`; 19 links 7.6 s, 21 links fill the heap in 0.9 s). Test-only, the mechanism untouched: `SLOW_PREPARE` is
the 20-link chain (used by the three "at work" tests), and the check-time test prepares `chain(20)` with its 1.0 s
check time unchanged. A first fix (thirty statements for the sidecar, a 0.5 s check time) is replaced: it left the
third test leaning on the heap's time. `test_apart.py` and `test_prepare_apart.py` whole: 61 passed, 2 runs of 2.
**For B:** a test of `mirror/apart` that needs a child at work should not lean on the heap's time.

**§4.4 broad review:** due. G2's broad review was followed by S1062 (lane/dashboards) and S1064 (lane/import);
this slice holds the third and fourth weekly lane merges. The orchestrator starts it (one reviewer per area and an
agreement reviewer).

**Reflection (PROCESS.md §9.3):** `design/process/reflections/2026-12-30-S1063-S2517.md`, from `retro_tally.py`.

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Checks added: none; the lane's slow-prepare tests changed (Decisions, "Fixed in the merge"): the sidecar test fails if
  the orphaned child is not gone within 5 s of its sidecar's kill (it ends in mid-statement, well before the 20-link
  chain's own 13.5 s: fix round 1, V1), the close test if a stopped child is not gone, and the check-time test if a
  statement the check's time cuts is called `too_costly`. Population: `git merge` listed 3 then 5 conflicts; `comm` of the three sides' changed files
  since 20d9d93e listed 12 + 11 + 18 pairs, each read above.
- The gates at the final head are reported in the hand-off to the orchestrator.

## Verifier round 1 (head 503e186e): PASS WITH FINDINGS (0 High)
- V1 Medium (c), fixed: since 5debb80e the sidecar test (`test_no_child_outlives_a_sidecar_that_was_killed[preparing]`)
  waited `SOON` (30 s) for the orphaned child, longer than the 20-link chain's own 13.5 s, so a child that finished its
  statement before it ended (the verifier's mutant in `apart_child._serve`: a graceful end, a sentinel and a join, in
  place of `os._exit` mid-statement) passed in 15.5 s. The wait is now `ENDS_AT_ONCE` (5 s). Proof, on copies of the
  verifier's trees with the new test, each run as its own code (`app.__file__` in that tree): base 2 passed; the
  mutant 2 failed (both parameters; `running` also, its never-ending step).
- V2 Low (d), fixed: `roadmap.md`'s lane/dashboards row listed S2517 as in flight; it landed (bec09c50) and is in this
  merge: now landed, in flight none.

## Retro
- Build about 90 min, fix 45 min (the lane's macOS-red tests, then V1), 1 verifier round, findings 0H/1M/1L. Cheaper gate: two lanes merged together cost one gate run instead of two; it works when both merged the same `next` (here both at 20d9d93e). Process checks: privacy scan 0 catch / 1 false positive (two CI run ids read as account numbers in this journal; the ids taken out); backend suite 2 catch / 0 false positive (the lane's timing tests red on macOS, which CI does not run; the second after my first fix)
