# S1017: Records: the owner's decisions of 2026-12-18 (process rewrite P1), the broad review's rows, Phase S closed, roadmap §1, flakes

## Brief
- **Goal:** one records slice, docs only, carrying the owner's decisions of 2026-12-18 into `design/`:
  1. **Process rewrite, commit step P1 only** (the rewrite's plan P1-P9 lives in the owner's private archive,
     `review:process-rewrite-2026-12` README): `IMPROVEMENTS.md` entries IMP-0134 (the rewrite, with the rule map as
     `design/process/rewrite-2026-12.md`), IMP-0135 (batching small items; the weekly lane merge), IMP-0136 (the broad
     review, regularly), IMP-0137 (nightly CI with the deep write-path profiles and a nightly mutation run), IMP-0138
     (the docs diet); the amendments of ADR-0060 (the nightly is scheduled), ADR-0044 (lanes in the old sense retired,
     cadences: broad review, reflection, UI tour, mutation) and ADR-0072 decision 5 (the freeze ends, replaced by the
     20 KB rulebook budget and "a new rule names the rule it replaces or the escape it fixes"); the three owner quotes
     that live only in PROCESS.md copied into IMP-0102, IMP-0122 and IMP-0123. PROCESS.md's freeze bullet (§9) says the
     freeze ended. P2-P9 (the rulebook itself, the privacy-gate loosenings, the nightly workflow, the retro tally, the
     diet, the size guard) are not done here; each gets a backlog row.
  2. **The broad review of 2026-12-18 as a record** (G2's cross-cutting review; reviews are recorded in journals by
     convention, as G1's in S0165 and `G1-evidence.md`): `design/journal/G2-broad-review.md` with the counts, the
     themes, the triage plan (the owner's pause option B) and every merged finding's disposition; backlog rows for
     every finding not fixed or in flight (fixed or in flight: S1013 E-1/B-1 parts, S1015 C-1/C-5/C-15/C-16, S1016
     A-7/A-9/A-20, S2003 E-2 on `lane/accounts`, S1503 E-6/B-8 on `lane/import`; A-8 waits in the inbox).
  3. **Phase S closed** (owner OQ-3 A): the 18 open rows due by `S` moved to their lane or Platform, each citing the
     owner's words; the four `S` capability rows likewise; the exit record `design/journal/PhaseS-exit.md` (like
     `M1b-exit.md`) with a placeholder for the full manual CI run, which the orchestrator starts.
  4. **Roadmap §1** rewritten as the current state (per phase and lane, queues, next actions), history below (R-27).
  5. **Flakes:** BL-0521 gains the OFX linear-time `[deep-nesting]` sighting; new rows for `measure_health.py`'s count
     file read empty and `e2ePorts.test.ts`'s "[BL-0481] two runs at once", batched with next's flakes.
- **Vertical design:** none.
- **Implements:** the owner's decisions of 2026-12-18 (quoted under Decisions); ADR-0060, ADR-0044, ADR-0072 (amended
  here); roadmap §3.2 (exit gates); backlog conventions (shared-layer §7.2 ID block, `check_deferrals.py` citations).
- **Capabilities:** CAP-MCP-KEYS, CAP-MCP-UNDO-RECENT, CAP-ACT-PAGE, CAP-ACT-SHOW-IN (milestone `S` moved; status
  unchanged).
- **Invariants touched:** none changed. INV-19 (docs do not drift: the roadmap's §1, PROCESS.md §9's freeze line),
  INV-23 (no private data: finding IDs, commits and counts only; no CI run numbers).
- **Kind:** records and docs (no code, no test change). Light; one verifier round (PROCESS.md §3 review budget, docs).
- **Risk class / lane:** Low / light.
- **Policy question (which real setup needs this; two or more fix rounds before?):** none; no mechanism is added or
  hardened.
- **Acceptance tests:** the existing checks: `FT_MILESTONE_EXIT=S python3 scripts/check_invariants.py` passes
  (it failed on the base 7423ad35 with 18 rows); `check_deferrals.py --range 7423ad35..HEAD` passes (every moved row
  cites a new owner quote); `check_invariants.py`, `check_capabilities.py`, `check_generated.py`, the meta-tests and
  `check_retired_terms.py` green.
- **Expected doc impact:** `design/process/IMPROVEMENTS.md`, `design/process/PROCESS.md` (§9 freeze bullet only),
  `design/process/rewrite-2026-12.md` (new), ADR-0044, ADR-0060, ADR-0072, `design/backlog.md`,
  `design/capabilities.toml` (+ regenerated `capabilities.md`), `design/specs/roadmap.md` §1, the two new journal
  records. No user docs.
- **Open questions:** none new. A-8 (R-35) stays in `design/inbox/20261218-mirror-json-decimal-spelling.md`.

## Decisions
- (owner, 2026-12-18, in session) "Yes to all", answering "Do you pick A for TS6, B for the pause, and my
  recommendation on each of OQ-1 to OQ-6?": TS6 option A (recorded in S1013), the pause option B (the plan in
  `G2-broad-review.md`), OQ-1 B, OQ-2 B, OQ-3 A, OQ-4 B, OQ-5 C, OQ-6 B.
- (owner, 2026-12-18, in session) "We should have these kind of reviews regularly in our process." (IMP-0136).
- (owner, 2026-12-18, in session) "I want C. I don't see a need to honor the freeze just for the sake of honoring it.
  We see a clear room for improvement, we have evidence-based improvement suggestions, we should make the
  improvements." (the process rewrite, IMP-0134).
- (owner, 2026-12-18, in session) "Yes, I approve the process rewrite answers from your previous message.": Q1 the
  freeze ends now, replaced by a 20 KB rulebook budget and "a new rule names the rule it replaces or the escape it
  fixes"; Q2 B (a broad review at every fourth weekly lane merge and at each milestone exit, whichever comes first);
  Q3 B (one reflection at each weekly lane merge); Q4 A (the owner adds the nightly's `schedule:` on `main`); Q5 no
  HISTORY.md; drops 1-8 approved; both tightenings approved (a lane merges `next` at once for a shared test fix or a
  kernel change it builds on; a full CI run at once after a risky landing).
- (agent) **Where the review record lives:** reviews are recorded in journals (G1's in S0165 and `G1-evidence.md`), so `design/journal/G2-broad-review.md`, not a new `design/reviews/` folder.
- (agent) **Row granularity:** one row per theme fix slice (Θ1 K1-K3, Θ2 P1-P5/6, Θ3 W1-W5, Θ4 F1-F3, Θ5 T1-T2), so each carries its own "lands before" and milestone; K4 (R-19), R-31 and R-68 widen the rows that already hold them (BL-0493, BL-1006, BL-0638); R-40 is its own row on L-A (BL-1062, verifier V-2); the five backend Lows R-52 to R-56 share one row (one lane, one kind). Each theme row sits on the milestone of its first consumer (L-A for the TS and lane A consumers, L-Settings for S-K's, Platform otherwise).
- (agent) **No row for R-72 and R-80:** the triage says "no change" for both (R-72 is ADR-0060's accepted cost, which the nightly moves off each landing; R-80 has nothing quarantined on `next`). The reasons are in `G2-broad-review.md`.
- (agent) **A missing row found:** the docs-structure pass and the first docs slice of IMP-0122 had no backlog row; CAP-ACT-PAGE's only remaining part is its user doc. Filed BL-1061 (Platform) and named on the capability row.
- (agent) **The four `S` capability rows moved** with the backlog rows (§3.2 asks the phase's release-blocking rows built); CAP-ACT-PAGE's note "What remains: Undo (U2-10)" was stale since S0280 and now names the doc.
- (agent) **The pace gate's calendar projection is not made here:** the inputs (agent days per slice and per calendar day across lanes) are not in the records until the retro tally (BL-1025) reads the journals; the exit record gives the landings and the designed agent days, and recommends re-projecting at the first weekly merge after BL-1025. Flagged for the orchestrator: OQ-3 A said "run the re-projection".
- (agent) **PROCESS.md changed in one bullet only** (§9: the freeze has ended): leaving the freeze bullet would state a rule the owner ended. Every other rule change waits for P2 (BL-1022); ADR-0060's nightly is in force only when the nightly first runs, so §3 step 7's per-landing CI stays true meanwhile.
- (agent) **ADR-0044's drop of the exploratory UI tour and the old lanes** follows the approved drops 4 and 6 (`rewrite-2026-12.md` §2); the specialist lane's "red teams once per area" is kept in the amendment's text.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse, each with its must-not-pass test: none added or changed (records only).
- Self-mutation: not applicable (no check changed).
- Population: (1) the 18 rows due by `S`: from `FT_MILESTONE_EXIT=S python3 scripts/check_invariants.py` on the base 7423ad35 (18 refusals); 18 moved, 0 left (the run passes). (2) The `S` capability rows: `grep 'milestone = "S"' design/capabilities.toml` on the base: 5; 4 moved, 1 built (CAP-DATA-UNDO) stays. (3) The broad review's merged findings: R-1 to R-80 from the merged report: 80 in, 80 dispositions in `G2-broad-review.md` (fixed or in flight 8: R-1, R-2, R-3, R-27, R-33, R-34, R-36, R-37, plus R-4 and R-5 in part; inbox 1: R-35; no row with a reason 2: R-72, R-80; the rest on new rows BL-1022 to BL-1062 or widened rows BL-0493, BL-0638, BL-1006). New rows: 43 (BL-1020 to BL-1062).

## Verifier
- Round 1, head aed38cda: PASS WITH FINDINGS. Settled in the landing commit (records only, no round 2, as the orchestrator directed).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V-1 | Medium | d | ADR-0044's amendment and IMP-0136 stated rules in force while PROCESS.md still binds: both now say "in force with P2 (BL-1022), when PROCESS.md is rewritten". Two merges the owner never saw (no cap for any reviewer; risk classes into the weight) and the seeded plants that ride the same row are removed from both and marked "pending the owner (asked 2026-12-19)" there, in IMP-0134 and in `rewrite-2026-12.md`. |
| V-2 | Low | d | R-40's text had landed in L3-08's Area cell (that table's columns differ): removed; L3-08 points to the new row BL-1062 on L-A with TS33. |
| V-3 | Low | d | R-38 and R-39 were triage "slices at once": BL-1051 on L-A, done in the next backend slice on `next` (orchestrator); BL-1052 on L-A with Θ3, with its reason. |
| V-4 | Low | d | CAP-MCP-KEYS, CAP-MCP-UNDO-RECENT and CAP-ACT-SHOW-IN name the move and the owner's words in their notes. |
| V-5 | — | — | The pace gate's re-projection deferral stays as stated; the orchestrator has put it to the owner. |

## Retro
- Build about 90 min, fix about 20 min, 1 verifier round, findings 0H/1M/3L. Cheaper gate: an approval checklist naming exactly which tables the owner saw would have kept two unapproved merges out of the records (V-1). Process checks: check_deferrals 0 catch / 0 false positive; guard_bash 1 catch / 0 false positive (a `cp` onto the generated `capabilities.md` refused; the generator rerun instead).
