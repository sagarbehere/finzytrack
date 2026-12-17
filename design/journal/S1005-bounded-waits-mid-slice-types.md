# S1005: bounded waits and no leftovers; the frontend's types in the mid-slice push gate

## Brief
- Goal: two process fixes the owner asked for (2026-12-16/17, through the orchestrator).
  1. **Bounded waits and no leftovers.** At the last wind-down the orchestrator stopped 16 stuck processes: 11 agent wait loops of the shape `until grep -q <word> <file>; do sleep …; done`, one to two days old, whose word never came, and 3 orphaned S1000 mutant helpers with 2 children. Owner: "we should try not to end up with stuck loops and processes like this". A new IMP states the rule (a wait waits on a PID or a completion notice, always with a deadline; agents stop their own background work before handing back and say so; the orchestrator checks for leftovers at wind-down and records what it stopped); PROCESS.md §8 gets one bullet beside the load rule, and the implementer and verifier files one short line each.
  2. **The frontend's types in the mid-slice push gate.** S1500's landing push caught `ANCHOR_WRONG_CURRENCY` missing from `frontend/tests/unit/api/contract.test.ts`'s pinned error-code list, three fix rounds after fix round 2 added the code: the mid-slice gate (`.githooks/pre-push`, `Gate: mid-slice`, S0141) runs no package check, so `vue-tsc` first ran at landing, after review. This is the second escape of IMP-0053's class (S0088: a generated artifact crossing into the frontend, caught only by the full gate's `vue-tsc`); IMP-0053's fix was a checklist line, and it did not hold. Decide by measurement whether `vue-tsc` joins the mid-slice gate; if the change is small, make it with a test of which checks each mode runs (`scripts/tests/test_push_gate.py`, `HookModes`).
- Vertical design: none.
- Implements: PROCESS.md §6 (T0 pre-push, two modes), §8 (the load rule's neighbourhood), §9 (every escape becomes a gate; the freeze, IMP-0107: item 1 is the owner's own request and item 2 fixes a real escape, the two exceptions).
- Capabilities: none. Invariants touched: none (no guard of real data or privacy changes; the guards still run in both modes).
- Kind: tooling and gates (the pre-push hook, its mode message) plus process docs; Light, one verifier round (PROCESS.md §3 review budget). Run by every agent on every mid-slice push.
- Risk class / lane: Low / light.
- Acceptance tests: `scripts/tests/test_push_gate.py`: `HookModes.test_a_marked_push_runs_exactly_the_mid_slice_checks` with `vue-tsc` in the mid-slice list (red at the base: the base hook runs no `vue-tsc` in that mode); the docs mode still runs no `vue-tsc` (`test_a_docs_push_runs_exactly_the_docs_checks`, its list now written out); the full mode still runs every check once (`test_an_unmarked_push_runs_every_check`); the record step's list unchanged (`test_the_record_requires_exactly_what_each_mode_runs`). `test_hook_pins` with the new pin.
- Expected doc impact: `design/process/IMPROVEMENTS.md` (two IMPs), PROCESS.md §6 (the mid-slice list) and §8 (one bullet), `.claude/agents/implementer.md`, `.claude/agents/verifier.md`, `scripts/check_push.py`'s mid-slice message, the hook pin. No user docs, no capability row.
- Bytes it protects: none (a gate that catches a type error earlier; advisory to the push, it refuses nothing new that the landing gate would accept).
- Neighbours: (1) ways in: the pre-push hook only (`check_push.py --mode` picks the mode; the Stop hook runs no `vue-tsc`); (2) shared: the gate timer's per-label history (one label `vue-tsc`, one `run` line, used by mid-slice and full alike, so its usual time stays one series); the heavy-run slot (full and docs modes hold one; `vue-tsc` is not a heavy run per `heavy_gate.py`'s list, measured below, so it runs outside the slot in every mode); the green record's required list (`RECORD_NEEDS`, unchanged: full still runs `vue-tsc`); (3) silent: the docs mode runs no package check, `vue-tsc` included.
- Open questions: none.

Base: 71d8dfbd.

## Decisions
- `vue-tsc` measured before choosing: three runs at load about 1.5-2 on 14 cores, 4.5-4.8 s wall, 8.7 s CPU, 1.4 GB peak resident (`/usr/bin/time -l`); the gate timer's last five full runs 4.7-12.3 s. One process, not in `heavy_gate.py`'s list of heavy runs, so it was timed after `heavy_gate.py load` and runs in the hook outside the slot. (agent)
- `vue-tsc` runs on every mid-slice push, not only when the push touches `frontend/` or `contracts/`: a path rule for "what feeds the frontend's types" would be a new classifier with missed shapes (a base to diff from, generated files elsewhere) to save 5 s per push. Pushback on the brief's selection idea, recorded in IMP-0132. (agent)
- One `run "vue-tsc"` line for both modes, moved before the heavy part (`$mode != docs`), rather than a second line in the mid-slice branch: one label keeps one time history in the gate timer and the full mode's list unchanged (`RECORD_NEEDS` keeps `vue-tsc`). In the full mode it now runs before the slot is taken. (agent)
- The frontend's unit tests stay out of the mid-slice mode (about 55 s; no escape asks for them; the freeze, IMP-0107). (agent)
- IMP numbers 0131 and 0132 come from the integrator (`next`), per shared-layer §7.2; the newest IMP on every branch was 0130. (agent)

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Base 71d8dfbd. Red at the base: `HookModes.test_a_marked_push_runs_exactly_the_mid_slice_checks` (the base hook ran no `vue-tsc` in the mid-slice mode; the other 10 `HookModes` tests passed). Green after: `test_push_gate` and `test_hook_pins`, 104 tests.
- Checks changed, each with its must-not-pass test: the mid-slice mode now runs `vue-tsc` → `test_a_marked_push_runs_exactly_the_mid_slice_checks` (exact list); the docs mode must not run it → `test_a_docs_push_runs_exactly_the_docs_checks` (exact list, `vue-tsc` filtered out); the full mode runs it exactly once and the green record still needs it → `test_the_record_requires_exactly_what_each_mode_runs` (the verifier's mutant M3: `test_an_unmarked_push_runs_every_check` reads its list from the hook, so it misses a duplicate line).
- Self-mutation: optional on tooling and not run; the two loosenings (the condition dropped to `full` only, or widened to `docs`) each change an exact list one of the tests above compares.
- Population: none claimed.

## Verifier
(Report in the private review archive, `S1005-verifier-r1.md`.)
- Round 1, head b0ce5ef3: PASS WITH FINDINGS, one Low. Attacks: 9 (red at the base run as old code; mutants M1-M3 on the mode condition, all killed; a probe error code in the generated types fails `vue-tsc` in the contract test; the tree check; the full mode's order; every lane checkout has `vue-tsc`; odd mode outputs).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Low | d | PROCESS.md §6's docs-mode sentence said "the mid-slice set" though that set now holds `vue-tsc`, and `check_push.py`'s docstring said "both modes" of three: now "the mid-slice set but `vue-tsc`" and "the mid-slice and full modes". Docs only, no further round. |

Also from the report, no finding: the hand-off named the wrong test for "full runs it once" (M3 is caught by the record-list test), corrected above; stated limit: a checkout without the frontend's packages now fails a mid-slice push too (the full mode already needed them; every lane checkout has them).

**Rows at landing:** none (the slice filed and closed no backlog row).

## Retro
- Build 75 min, fix 10 min, 1 verifier round, findings 0H/0M/1L. Cheaper gate: none beyond this slice's own, which is the cheaper gate for S1500's escape. Process checks: push gate 0 catch / 0 false positive; generated 0 / 0; invariants 0 / 0.
- For the owner's batch: the agent harness's own guidance suggests unbounded `until grep` waits, the likely source of the stuck loops; IMP-0131 overrides it in our agent files, and the orchestrator's prompts should say the same.
