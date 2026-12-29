# S1057: one contract-driven refresh after a write (BL-1043, Θ3 W3)

## Brief
- Policy question (PROCESS.md §3.1):
  1. **Which real setup needs it; can a policy forbid the rest?** Every write in the window needs its screens refreshed: Save and Undo (and TS18/TS19's grid saves through `useProposal`), Mark as reviewed, Set aside damaged records, the AI apps' switch and keys, the workspace open; later the assistant chat's "change" messages (BL-1139, D9). None can be forbidden. No outcome is reported by this mechanism: it tells nothing "saved", "already saved" or "unchanged"; the outcome stays `applyOutcome`'s (INV-22).
  2. **Family history:** the Activity marks' refresh rules needed three fix rounds (`S0257-mark-reviewed-ui.md`, the second and third on the owner's options notes: "Small fix round (Recommended)", "One last small fix (Recommended)", 2026-12-07); the first-page rule of the Activity list was S0252 and S0255; the version ask after a save S0280 (no fix round of its own). The family therefore goes to the owner at the brief, before coding.
  3. **Inferences a rule would make (IMP-0148), and the stated fact used instead:**
     - I1 *Whether a call changed anything*, inferred from the HTTP method or the route's name (POST = write). Stated instead: the operation's own `x-ft-writes` declaration in the contract, and for a ledger save the outcome rule (`applyOutcome`: Saved or Cannot tell may have written; a held save's once-a-second re-send is not a new write).
     - I2 *Which reads a write made stale*, inferred from path names (`changes.*` = the log). Stated instead: each read's declared scope (option 2 adds `trail` as a declared read and write scope); never a name match.
     - I3 *Whether the new generation is published when the save answers*: not inferred; the save publishes nothing (ADR-0068 D1), so the window asks `workspace.version` (the waited-for check), whose answer moves the version tracker.
     - I4 *Which workspace*: the path's `{ws}` the write named, never the window's current one (ADR-0018, INV-28).
  Facts checked in code before asking (`applies.py` step 5, `engine_jobs/save.py` `Saved.published`, `changes/operations.py` `_apply`'s `ctx.read()`, `useProposal.checkVersion`, `useMarkReviewed.readAgain`, `ActivityPage.vue` set-aside's `pages.query.refetch()`, `useActivityAlerts.ts`): BL-1043's "the apply answer carries `meta.ledger_version`" already holds for the version pinned *before* the save; the new one needs the save to wait for the rebuild (an absolute at risk). Set-aside does not re-read the alert band (a gap, fixed in options 1 and 2).
- Goal: one place that refreshes the screens after a write, by what the write declares, called at the outcome the flow knows; the chat's "change" messages use the same place (BL-1139).
- Vertical design: none (shared frontend data layer); S-U2 B.4 ("A mark or a set-aside (no ledger change) invalidates the activity keys itself") and A-transactions B.1.3 are the screens' rules it must keep.
- Implements: ADR-0037 ("Invalidate once per own write"; the 2026-12-02 amendment's unbuilt per-write half), ADR-0038 (`x-ft-writes`); BL-1043, BL-0366 (rewritten in this slice), BL-1139's refresh half.
- Capabilities: none listed for the refresh itself (a gap: the row is to be decided with the option; CAP-DATA-EXTERNAL-EDIT is the neighbour for outside edits).
- Invariants touched: INV-28 (workspace-scoped keys), INV-10 (cache bound), INV-12 (logic out of views), INV-22 (no outcome told here).
- Kind and weight: product code, **Light** (§3.5 "Other product code"): it changes when a screen re-reads after a write, not what a write writes or reports. Option 3 would make it **Full** (it changes the save's answer and its latency).
- Write path (PROCESS.md §3.2): none; no ledger or trail byte is written by this slice.
- Dependencies added: none.
- Boards: none (no screen's layout changes); keyboard-only flow unchanged.
- Acceptance tests: per the option picked (a declaration-coverage test: every write the contract declares has its refresh; the lint refusing `invalidateQueries`/`refetchQueries` outside `src/api` and `src/app`; the band re-read after set-aside; the mark's existing S0257 tests unchanged).
- Expected doc impact: ARCHITECTURE.md §3.2, §4.1; frontend/CLAUDE.md's data-layer line; ADR-0037 amendment (option 2: the `trail` scope; ADR-0038's `x-ft-writes` values); shared-layer §2.2 `writes`; BL-0366 rewritten; S-U2 B.4's "As built".
- Neighbours: the version tracker (`app/ledgerVersions.ts`: the first-page pause, the late-answer re-ask), the paging adapter (`api/pages.ts`), the focus check and ⌘R, the switch's and quit's fenced reads (`useSwitch`, `useQuit`), the undo chain (`useUndo`), the alert band (`useActivityAlerts`); each keeps its existing tests, listed at hand-off.
- Open questions: `design/inbox/20261229-one-refresh-after-a-write.md` (options 1-3; recommended 2). **Parked** until the owner answers.

## Decisions
- Parked at the brief (agent, 2026-12-29): PROCESS.md §3.1 sends the policy to the owner when the family needed two or more fix rounds (S0257: three). No code written; the base commit is 12f47d57.
