# S2519: lane/dashboards merges `next` (2fa20054)

## Brief
- Policy question (PROCESS.md §3.1): none; a merge adds no mechanism and no write outcome.
- Goal: an integration merge of `origin/next` at 2fa20054 into the lane (135c6c5f), as a merge commit, per shared-layer §7.2, both sides' behaviour kept. It brings lane/import at e3b3eb2c by way of S1069 (its import sessions, drafts and `import.stage_rows`), S1069's own changes to this lane's tests (a shorter chain on macOS, a longer wait for an orphaned child), and the broad review's new cadence (IMP-0150).
- Vertical design: none (a merge). Implements: shared-layer §7.2.
- Capabilities: none changed by the merge. Invariants touched: INV-19 (generated files).
- Kind and weight: an integration of landed work, Light, as S2518.
- Write path: none. Dependencies added: none by the merge's own choice. Boards: none.
- Acceptance tests: both sides' suites.
- Expected doc impact: the roadmap's lane/dashboards line.
- Open questions: none.

## Decisions
- One file conflicted, `design/specs/roadmap.md`, the lane's own line: `next`'s text (it says S1069 merged S2517) with S2518 and this slice added. The generated files, written again from the merged tree, are what git had merged. (agent)

## Inferences
None.
