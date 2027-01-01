# S1530: lane/import merges `next` (c8f75471)

## Brief
- Policy question (PROCESS.md §3.1): none; a merge adds no mechanism and no write outcome.
- Goal: an integration merge of `next` at c8f75471 into the lane (a97c0fd6; merge base 6dc10234), as a merge commit, per shared-layer §7.2, both sides' behaviour kept. It brings S1073 (the single add by the server's writer, `changes.save_guard`, the Date cell) and S1075 (the Accounts page test's fixed day: without it every full push is refused since 2027-01-01). S1531 builds on `next`'s newest operations.
- Vertical design: none (a merge). Implements: shared-layer §7.2.
- Capabilities: none changed by the merge itself. Invariants touched: INV-19 (generated files).
- Kind and weight: an integration of landed work, Light, as S1525.
- Write path: none of its own. Dependencies added: none; both sides' locks are the same. Boards: none.
- Acceptance tests: both sides' suites.
- Expected doc impact: the roadmap's lane/import line.
- Open questions: none.

## Decisions
One file conflicted; no product source did.

| File | Kept |
|---|---|
| `design/specs/roadmap.md` §1, the rows of `next` and `lane/import` | `next`'s row as `next` wrote it; the lane's row as the lane wrote it (S1529), with this merge added |

- No other file was changed by both sides. But for the roadmap and this journal, the merged tree is c8f75471 plus S1529's own patch, line for line (the two diffs compared).
- Generated files: no conflict; written again from the merged tree, they are what git had merged (`check_generated.py --all`).
- **What merges cleanly and could still be wrong, looked for and not found:** S1529 adds no operation, error or tool, so the registries' lists and the tool counts are `next`'s. S1529's new rule (no minus sign before `.amount` in `app/domain` and `app/importing`) finds nothing in the merged tree. No backlog number stands twice.
- **What S1073 changed that Import reads or shares:**
  - Import's code calls none of it: from `app.workspaces` it takes the container, its queues and the opened ledger, and nothing from `app.transactions` or `app.changes`. `WorkspaceContainer` gains a method, `save_guard`; nothing Import uses changed.
  - `changes.save_guard` is the window's only, and is one more registered operation for S1531's rule to cover. It gives `{test_copy, promoted}`, the facts I8's promotion line needs.
  - I10 takes the shared widgets as they now are: `SaveBar`'s optional `notice` line, the `date` cell editor, `DateField`'s focus back in the box after a pick. The open Date editor draws over the sticky header (BL-1196, `next`'s).

## Inferences
None.

## Hand-off
- The gates run on the merge commit, which holds this journal; their results are in the report to the orchestrator.
- New regexes: none. Population: none claimed.

## Verifier
- Round 1 (Light), head 2fbe71ff: PASS, no findings. Attacks: 6 (each side's patch compared with the merged tree, the roadmap's rows, the backlog's numbers, the generated files, what S1073 and S1529 assume of each other, two mutants, both killed). 1,523 backend tests chosen for those questions; the whole suites are the hand-off's and the push's.
- Told to orchestrator A: a comment on `next`, `TransactionsPage.vue` "Not yet: New transaction (TS19b)", where S1073 moved that to TS19c (BL-1191).

## Retro
- Build 31 min, fix 0 min, 1 verifier round, findings 0H/0M/0L. Cheaper gate: none.
