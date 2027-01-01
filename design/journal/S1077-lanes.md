# S1077: merge lane/import (8dd64640), lane/dashboards (880ececc) and lane/investments (21dc2770) into `next`

## Brief
- Policy question (PROCESS.md §3.1): none: an integration merge, no new mechanism and no write outcome; it infers
  nothing from data. No mechanism here has had fix rounds (S1072, the last lane merge, had one Light round).
- Goal: `next` (ff740788: S1070, S1073, S1075, S1076 since S1072) takes lane/import's S1529 (BR-27, a transfer's other
  half by the exact opposite amount; the check of a minus sign before `.amount`) and S1530 (its merge of `next`
  c8f75471); lane/dashboards' S2524-S2531, S2533 and S2534 (one broken card alone, the `ledger` step's sums, the price of
  a day in `app/domain/prices`, SQL balances, the step by payee, tag and metadata, rows by tag, and S2529's split of
  CI's Linux backend job into shards); lane/investments' S3008 (the price clients over an `Http` port, offered to nobody
  until P6) and S3009 (its merge of `next` 6dc10234). Each head is green on CI, every job, Windows included (COORDINATION.md,
  B's log of 2027-01-01; checked again here: `gh run view 53084735942`, `gh run view 53091292675` and `gh run view 53007994824`, all jobs `success`).
  lane/dashboards' a6687b4a (S2535) was still running in CI (11 of 35 jobs done) when this merge started, so 880ececc is
  merged, as the brief says.
- Vertical design: none.
- Implements: PROCESS.md §10.4 (weekly lane merge), §6.4-6.5, §9.3 (the reflection), §4.4 (the broad review count,
  IMP-0150); shared-layer §7.2 as amended by S1071 (each branch's own roadmap §1 row; `next`'s row is this merge's).
- Capabilities: none changed by the merge (each lane's rows come in as the lane wrote them).
- Invariants touched: INV-19 (generated files regenerated, never hand-merged); INV-22 through S1052's outcome rule;
  INV-06 (S1529's new `check_money_dates` rule meets `next`'s tree).
- Kind and weight: merge; Light.
- Write path: none changed by the merge.
- Dependencies added: none new. S3008 moves `httpx==0.28.1`, already pinned in the backend's dev group, to its runtime
  dependencies; `uv sync --locked` (backend, engine) and `pnpm install --frozen-lockfile` ran clean after each merge.
- Boards: none (no lane changed a screen; the one frontend edit is a comment).
- Acceptance tests: every side's suites and the full gate (GATES.md full mode) at the merge, with the whole Playwright
  suite.
- Inferences: none made by the merge.
- Expected doc impact: this journal; a reflection in `design/process/reflections/`; roadmap §1 `next`'s row and the
  "Since 2026-12-27" line.
- Neighbours: the places where the sides meet (Decisions).
- Open questions: none.

## Decisions
**Three merge commits, lane/import, then lane/dashboards, then lane/investments**, one per lane as in S1069 and S1072,
so each lane's resolutions stay readable and bisectable. The heads had merged different `next` commits, so each merge
has its own base: lane/import c8f75471 (S1530), lane/dashboards d94eee76 (S2531), lane/investments 6dc10234 (S3009).
Files changed on both sides, `comm` of `git diff --name-only <base> <side>` for the tree being merged into and the lane:
0 (import), 14 (dashboards), 7 (investments). Conflicts: 0, 1 and 4. Each is read below.

**Rules used for every merge.** Generated files: each path of `check_generated.GENERATORS` (28 paths, 31 once
lane/dashboards' vectors and catalog version came in) generated again, in order, twice; the second pass changed
nothing each time. `backlog.md`, `capabilities.toml`: union, a same-ID row taking the side that changed it from the
base. `roadmap.md` §1: each lane's row as its lane wrote it; `next`'s row by this slice.

**First merge: lane/import (`527976b7`).** No conflicts and no file changed on both sides since c8f75471 (`next` 35
files, the lane 8: `domain/match.py` and its test, `check_money_dates.py` and its test, INV-06's enforcement line, two
journals, the lane's roadmap row). Regeneration changed nothing.

**Second merge: lane/dashboards (`bf2b4b3a`).**
- `frontend/src/api/generated/openapi.ts` (conflict, generated): regenerated.
- `backend/src/app/platform/errors/registry.py`, `tests/api/test_error_registry.py`, `contract.test.ts` (merged by
  text, read): the lane (S2524) removes `PARAM_UNKNOWN` and `RUN_DEADLINE` from `ErrorCode` (a card's own error now);
  `next`'s `PAD_FILLS_UNKNOWN` (S1070) stays. No product code or test outside `tests/recipes` names the two removed
  codes (grep); `registry_problems(specs())` over the merged registry is empty. The closed `RecipeCode` list B named is
  S2535's, not in 880ececc.
- `.github/workflows/ci.yml`: not changed by `next` since d94eee76, so the lane's version comes in whole: S2529's
  `backend-tests` job in four shards (`importing`, `recipes`, `transactions`, `rest`, the `backend` job keeping format,
  lint, types, contracts and dependencies), and the Windows shards `recipes`, `recipes-run`, `recipes-contained`,
  `recipes-contained-named`, `api-callers` and `architecture` (S2524, S2525, S2529). `next`'s own Windows shards and the
  engine-windows job are in d94eee76 already, so they are unchanged; `scripts/tests/test_ci_workflows.py` (each test
  file in exactly one shard) runs in the meta-tests (gates).
- `openapi.json`, `operations.json`, `errors.gen.ts` (merged by text): regeneration found them equal.
- Merged by text, read: `ARCHITECTURE.md` (`next`'s S1070 `padding.py` and pad-pairing lines beside the lane's
  `measures/`, `domain/prices` built, `balances.own_figures`), `specs/mirror/README.md` (S1070's pad pairing),
  INV-06 (S1529's line), `accountsPage.test.ts` (the same day fix on both sides, S1075 and S2531), `backlog.md`,
  `capabilities.toml`, `roadmap.md`.

**Third merge: lane/investments (`9985b9d5`).**
- `backend/.importlinter` (conflict, the comment only): both notes kept, the lane's `prices` layer (S3008) and S2522's
  `measures`. The layers list merged by text: `app.builders | app.measures`, then `app.prices` under `app.workspaces`.
  `lint-imports`: 20 contracts kept, 0 broken.
- `design/ARCHITECTURE.md` (two conflicts): the `prices/` and `builders/` entries take the lane's text (S3008's
  built price clients; `builders/` built since S2006), with "planned" dropped from `domain/prices`, which S2527 built;
  rule 1's layer line has both `builders` | `measures` (S2522) and `prices` (S3008), each with its note.
- `design/backlog.md` (conflict): union. BL-2529..2545 from lane/dashboards; BL-3000 changed only by the lane (the
  owner's answer of 2026-12-31, S3008), `next`'s copy equal to the base's.
- `design/specs/roadmap.md` (conflict): lane/dashboards' row as at 880ececc, lane/investments' as at 21dc2770 (each
  checked equal to its lane's).
- Merged by text: `tests/architecture/test_contracts.py`, `capabilities.toml`, `I-investments.md`.
- `httpx` from the backend's dev to its runtime dependencies (S3008), the same pin; the lockfile check is clean.
- `app.prices` (the lane's clients) and `app.domain.prices` (lane/dashboards' look-up) are different modules; neither
  imports the other.

**All three merges**
- IDs: no BL ID twice in the merged backlog, no IMP ID twice (the highest on every pushed branch is IMP-0154; the
  brief's "up to IMP-0156" is not on any pushed branch, so nothing collides), no capability ID twice, no journal slice
  ID twice. No renumbering.
- `registry_problems(specs())` (S1052's rule) empty; `lint-imports` clean.
- **Also in this slice:** `TransactionsPage.vue`'s header comment said New transaction is TS19b; S1073 moved it to
  TS19c (BL-1191). Comment only (B's note of 2027-01-01).

**§4.4 broad review: not due.** The last one read `next` at `bf6fd30d` (2026-12-30). Lands since then, each counted once
at its own lands commit, on this tree: 35 (`next` S1067, S1070-S1073, S1075, S1076, S2006, S2008; lane/import
S1525-S1530; lane/dashboards S2519-S2531, S2533, S2534; lane/investments S3005-S3009), plus S2535 on lane/dashboards,
not in this merge: 36. With the 10 lane slices landed before that time but on no tree the review read (S1521-S1524,
S2518, S3000-S3004; S1072's count) 46. Either way below 60. With S1074, merged at the landing (below): 37, or 47.

**Landing: the merge of `next` at `523ec159`** (verifier round 1 read `109dc1e5` and passed with no findings). `next`
moved while the verifier read: S1074 lands (`5a9e93cc`, Θ9a: the draft's fold and save code, DataTable's `editing()`,
the draft fold vectors, `transactions.check_steps`, `TRANSACTION_NOT_READ` in the error registry) and the records of
2027-01-01 (`523ec159`: EP-33, BL-1201 reworded, BL-1203, roadmap's in-flight cell). Merge base `ff740788`; 13 files
changed on both sides, each read:
- Conflicts (2): roadmap §1's `next` row, written as the landed state (S1074 and S1077 built; in flight BL-1199 with
  BL-1201 and BL-1202; the lanes' heads as merged; `next`'s Next column kept as `523ec159` wrote it); lane/import's row
  kept as the lane wrote it (`next`'s copy was older). `openapi.ts` regenerated, not hand-merged.
- Auto-merged, read: the error registry, its test and `contract.test.ts` (`next`'s `TRANSACTION_NOT_READ` beside the
  lane's move of `PARAM_UNKNOWN` and `RUN_DEADLINE` to the recipes' issues, S2524); `containers.py` (`next`'s
  `check_plan` beside the lane's `QueryRunner(path, today=...)`); `check_generated.py` (`next`'s draft fold vectors and
  `steps.gen.ts` beside the lane's ledger step and prices vectors); `TransactionsPage.vue` (the TS19c comment beside
  S1074's `TableFocus`); backlog and capabilities (union, no ID twice); `openapi.json`, `operations.json`,
  `errors.gen.ts` (then regenerated: every `check_generated.GENERATORS` path in order; `check_generated --all` clean).
- `uv sync --locked` (engine, backend) and `pnpm install --frozen-lockfile` clean.
- The full gate and the whole Playwright suite at the lands commit: in the hand-off to the orchestrator.

**Reflection (PROCESS.md §9.3):** `design/process/reflections/2027-01-01-S1070-S3009.md`, from `retro_tally.py`.

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Checks added: none. Product code changed beyond the lanes' own: none (the conflicts were a generated file, an
  import-linter comment and documents; the one frontend edit is a comment).
- Population: `git merge` listed 0, 1 and 4 conflicts, and 2 at the landing's merge of `next`; the files changed on
  both sides since each merge's base, 0 + 14 + 7 + 13, each read above.
- Self-mutation: none (no check changed).
- The gates at the final head are reported in the hand-off to the orchestrator.

## Retro
- Build 120 min, fix 0 min, 1 verifier round (PASS, no findings), findings 0H/0M/0L; the landing's merge of `next` 20 min. Cheaper gate: three lanes in one merge, one full gate run.
