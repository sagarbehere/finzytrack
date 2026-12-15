# S0338: the OFX reader's linear-time test judges linearity robustly late in a long run (BL-0521, quarantine lifted)

## Brief
- Goal: `tests/importing/test_ofx_hostile.py::test_every_pass_costs_linear_time[unclosed-aggregates]` fails in full sequential backend runs (ratio about 10-11 against a bound of about 8; S0307, S0320, S0321) and passes run alone. Find what makes the reader's large pass slower than four times its small pass late in a long run, change the test so it judges linearity robustly (no fixed time budget, no wider constant), lift the quarantine (`_QUARANTINED`) before its date, 2026-12-20 (IMP-0123). What the test proves stays: every pass of the reader over a hostile OFX costs linear time, and a quadratic reader fails it.
- Batch (PROCESS.md §3, IMP-0120): the lane's only quarantined test is this one (`grep -rn quarantin backend/tests engine/tests frontend scripts/tests`: one hit; backlog: only BL-0521 is quarantined), so the batch is one row.
- Vertical design: none (a test of `design/specs/verticals/A-import.md` I3's reader; no design text changes).
- Implements: PROCESS.md §9 (flaky tests quarantined at most 7 days, IMP-0123; batched, IMP-0120); the owner's rule "no fixed time budgets" (relative hang detection).
- Capabilities: CAP-IMP-OFX (unchanged).
- Invariants touched: none (the test is not INV-tagged).
- Kind: test-only change (the reader is unchanged unless the cause lies in it). Weight Light, one verifier round.
- Risk class / lane: Low / light.
- The bytes it protects: none (a test).
- Which real setup needs this, and can a policy forbid the rest? Every full backend run (the gate); no policy applies to a test's timing.
- Has this mechanism or its family needed two or more fix rounds before? Yes: S0304 fix rounds 2 and 3 and verifier round 4 each widened or replaced the reference. So this slice finds the cause before changing the test, and does not add a fourth widening.
- Acceptance tests: the 14 shapes of `test_every_pass_costs_linear_time`, the quarantine lifted; must-not-pass: a quadratic reader (a mutant of `_tree` that does work proportional to the open depth on each start tag) fails the shape; evidence in at least two full sequential backend runs with load and free memory recorded.
- Expected doc impact: BL-0521 row (in-progress, then done at landing); the test's docstring; this journal.
- Neighbours: not applicable (a test; no product mechanism).
- Dependencies added: none.
- Open questions: none.

## Investigation
- Reproduced late in a long run (the backend suite in its sequential order up to `test_ofx_hostile.py`, 4,700 tests, base `c59f7c0a`, a scratch plugin timing the shape before it ran; 1-minute load 4.4, free memory 85%): the reader's 20 K → 80 K ratio was 9.3 and 9.7 with the collector on, 4.1 with it off, the reference 4.0 throughout. The profile showed no new reader work; the collector's callbacks showed full (generation 2) collections of about 165 ms each, 1-2 during the small input's timing and 3 during the large one's (679 K objects alive).
- Cause: CPython 3.13 runs a full collection once the objects promoted to the oldest generation since the last one pass a quarter of those already there, and a full collection walks every object alive, here those the earlier tests left behind. The reader holds an 80 K input's whole tree for about 30 ms, long enough for most of it to be promoted, so a full collection comes about every second large call; a 20 K tree mostly dies young. The extra cost is linear in the input but its share differs between the two sizes, and with a heap that costly to walk it lifted the ratio past 8 with no change in the reader. Not cycles: one read of each of the 14 shapes leaves no cyclic garbage (`gc.collect()` after a read returns 0). Run alone, the heap is small and full collections cheap, so the shape passed.
- Reproduced in a fresh process: a heap of 600 K lists of 150 references (a full collection 177 ms) gives ratio 9.9, and 4.1 with that heap frozen (`gc.freeze()`); 600 K lists of 40 references (60 ms) gives 6.2, frozen 4.2.
- On the base with the quarantine lifted (a `git archive` tree of `c59f7c0a`, `PYTHONPATH` into it, `app.__file__` in the tree; the same suite prefix, load 3.3, free 86%): `unclosed-aggregates` failed on all six tries (ratios 11-26, bound 8.0-8.2) and so did `deep-nesting` (9.8-10.1, bound 8.0), the same mechanism on the same deep tree. The prefix's other failures there are the archive's (no git history for the demo pins test, no engine venv for the real-engine tests).

## Decisions
- **Renumbered S0337 → S0338** (orchestrator, 2026-12-15): lane/accounts' UI1b took S0337 at the same moment and keeps it; this slice's journal, the BL-0521 row and the test docstring now say S0338. The pushed hand-off commit's message (4cdf3929) keeps S0337.
- **Freeze, not a wider bound or a fresh process** (agent): `_linear` collects, then `gc.freeze()`s every object alive before it for the measurement and `gc.unfreeze()`s after. What the test proves is unchanged: the reader's own objects are still collected (the collector's cost on them is linear and counted), the ratio bound stays 8 with its reference, and a quadratic reader still fails (mutants below). Rejected: a wider bound (a fourth widening, the owner's "no fixed time budgets" and S0304's history; it would also let a mildly super-linear reader through); timing in a fresh subprocess per shape (also removes the inherited heap, but adds 14 interpreter starts and the app's import to every run, and puts the timing out of the test's own frame for no gain over freezing); `gc.disable()` during timing (drops the collector's linear cost on the reader's own objects from what is measured, and would hide a reader that leaves cycles).
- **The other timing tests are not exposed the same way** (agent): `tests/domain/test_parse.py` times `parse_amount` on one string and `tests/platform/test_engine_client.py` feeds bytes; neither holds many collector-tracked objects across a timing, so a full collection's share does not differ between their sizes. No change there.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse, each with its must-not-pass test: `_linear` (four times the input under eight times the time, widened by the reference; now with the objects alive before it frozen) → refuses a super-linear reader; must-not-pass: the two quadratic reader mutants below fail `unclosed-aggregates` and `deep-nesting`; the 14 shapes pass run alone (26 s) and in the full runs below.
- Fails on the base: see Investigation (the base with the quarantine lifted fails `unclosed-aggregates` and `deep-nesting` late in the suite).
- Self-mutation (`scripts/mutants.py`, plan `bl0521/plan.toml` in the session scratchpad; command: the copy's `backend`, `PYTHONPATH=src:.`, checked that `app.__file__` lies in the copy, then `test_ofx_hostile.py -k 'linear and (unclosed or deep)'`): 2 tried, 2 killed (`_tree` copying its open-tag list on each start tag; `_tree` scanning it on each start tag). The scan mutant run alone on `unclosed-aggregates`: ratio 15.4-15.6 on every try against a bound of 8.0.
- Population: none claimed.
- Full sequential backend runs with the change (`pytest -q` in `backend`, no workers, the 14 shapes running, quarantine lifted): run 1 started 1-minute load 3.15, free memory 86%: 11,370 passed, 16 skipped, 11 xfailed, 15 min 22 s; run 2 started at load 8.46 (5-minute load 15.9, the other lane's suite running), free 86%, ended at 11.1, free 83%: 11,370 passed, 16 skipped (all platform skips: the Windows sidecar, Linux's sync, the Windows check), 11 xfailed, 16 min 7 s.

## Verifier round 1
Round 1 (`reviews/S0338-verifier-r1.md` in the private archive; head **4cdf3929**, range c59f7c0a..4cdf3929; **PASS WITH FINDINGS**, two Lows). Triage by the orchestrator; Light row, no fresh round:

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Low | d | Fixed (docs): the BL-0521 row says what was done (quarantine lifted, the shape runs again, cause and fix) and is marked done at landing; the slice ID in the test docstring and the row is S0338 |
| F2 | Low | c | Dropped: a deterministic guard for the freeze needs a heap of about 0.7 GB, which the memory rule forbids in a test; the late-run evidence (Investigation's base run, the verifier's attack 1) stands |

## Retro
- Build and fix minutes not tracked; 1 verifier round, findings 0H/0M/2L. Cheaper gate: a scratch plugin timing the flaky test inside the suite's own order, with the collector's callbacks on, found the cause in one run; it is the first step for any timing flake that passes alone. Process checks: none fired.

## Landing
- Lands after verifier round 1 (PASS WITH FINDINGS) with F1 fixed and F2 dropped; no product code changed. BL-0521 `done`; no quarantined test is left in the lane.
