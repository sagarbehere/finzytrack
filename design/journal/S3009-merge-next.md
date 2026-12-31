# S3009: lane/investments merges `next` (6dc10234)

## Brief
- Policy question (PROCESS.md §3.1): none; a merge adds no mechanism and no write outcome.
- Goal: an integration merge of `origin/next` at 6dc10234 (S1072, green on CI: all three lanes at edfaf6c1, 451705ec and d63d3099, and `next`'s own slices) into the lane (d646214f, S3008's landing), as a merge commit, per shared-layer §7.2, both sides' behaviour kept.
- Vertical design: none (a merge). Implements: shared-layer §7.2.
- Capabilities: none changed by the merge. Invariants touched: INV-19 (generated files), INV-23.
- Kind and weight: an integration of landed work, Light, as S3006.
- Write path: none. Dependencies added: none by the merge's own choice. Boards: none.
- Acceptance tests: both sides' suites. Expected doc impact: the roadmap's lane/investments line. Open questions: none.

## Decisions
Three documents conflicted; no source, test or generated file did.

| File | Kept |
|---|---|
| `design/ARCHITECTURE.md` §layers | both new layers: `builders` (S2006) above `ops`, `prices` (S3008) between `workspaces` and `categorizer`, as the merged `.importlinter` has them |
| `design/backlog.md` | `next`'s BL-2526 and BL-2528, this lane's BL-3000 with the owner's answer |
| `design/specs/roadmap.md` | `next`'s §1, its history part as `next` wrote it; this lane's own row, with S3007 to S3009 |

## Inferences
None.

## Hand-off
- Run on the merged tree: `check_generated.py --all` (nothing stale), `lint-imports` (20 contracts kept), pyright on three platforms, the architecture and prices tests (1,093 passed), invariants, capabilities. The rest runs at the push.
- New regexes: none. Population: none claimed.

## Verifier
- Round 1 (Light), head 98d3f3ba: PASS WITH FINDINGS (0 High, 0 Medium, 1 Low). The merge done again (the same three conflicts, no other difference), 868 backlog rows, 342 backend test files each in one of 14 Windows shards, both sides' test definitions, the import contracts, the prices, http and main tests.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V1 | Low | d | ARCHITECTURE's module tree called `builders/` planned, though S2006 built it (the same on both sides). Mended. |

## Retro
- Build 15 min, fix 3 min, 1 verifier round, findings 0H/0M/1L. Cheaper gate: none; three documents conflicted. The merge commit took 42 s of the 30 s pre-commit budget.
