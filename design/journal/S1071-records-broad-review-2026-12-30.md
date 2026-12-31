# S1071: Records: the broad review of 2026-12-30 and the owner's decisions of 2026-12-31

## Brief
- Policy question (PROCESS.md §3.1): none: a records slice; no mechanism is added or hardened and no write outcome is reported. The two mechanisms the owner chose (OQ-2's push selection, OQ-5's staleness check) are filed as rows, each with its own brief to come.
- Goal: record on `next`, as S1017 recorded G2's, the broad review of 2026-12-30 (`review:broad-review-2026-12-30`, `merged.md`, BR-1..BR-75) and the owner's answers of 2026-12-31: (1) `design/journal/BR-2026-12-30-broad-review.md` with the counts, themes Θ6-Θ10 and their sizes, the triage, the owner's answers, the list "For B" and every finding's disposition; (2) backlog rows on `next` for every finding not fixed and not held by an open row, and the open rows merged.md says to extend widened (B's lane rows only listed, for B to file); (3) rows for the owner's picks OQ-1, OQ-2, OQ-3 and OQ-5's check; OQ-4's line in the journal template now; (4) `IMPROVEMENTS.md` entries for OQ-2, OQ-4 and OQ-5 with the owner's words, and shared-layer §7.2 amended by OQ-5; (5) roadmap §1 (heading, `next`'s row, Next actions) to the current state, §1.1's 2026-12-18 snapshot restored to its text at S1017 (BR-26).
- Vertical design: none. One line of A-transactions B.2.3 (OQ-1's note; the false "generated" of TS17's As built corrected, BR-56).
- Implements: PROCESS.md §4 item 4 (IMP-0150), §5 item 5 (approvals recorded verbatim), §7 item 3; shared-layer §7.2 (ID blocks; amended here); ADR-0044, ADR-0060 (cited, not changed).
- Capabilities: none changed.
- Invariants touched: none changed. INV-19 (docs do not drift: roadmap §1, the spec lines), INV-23 (IDs, counts and commits only; CI runs cited as `gh run view <id>`).
- Kind and weight: records and docs, no code and no test change. Light; one verifier round.
- Write path: none.
- Dependencies added: none.
- Boards: none.
- Acceptance tests: the existing checks: `check_invariants.py` (the backlog's record rules, `moves with`, IDs once), `check_deferrals.py --range 60ff7490..HEAD` (BL-1151 and BL-2516 move off L-B with a new owner quote), `check_capabilities.py`, `check_generated.py`, `check_retired_terms.py`, the meta-tests, the privacy scan through the pre-push.
- Expected doc impact: `design/journal/BR-2026-12-30-broad-review.md` (new), this journal, `design/backlog.md`, `design/process/IMPROVEMENTS.md`, `design/journal/README.md`, `design/specs/shared-layer.md` §7.2, `design/specs/roadmap.md` §1 and §1.1, `design/specs/verticals/A-transactions.md` (two lines), `design/journal/PhaseS-exit.md` (one row, BR-4). No user docs.
- Neighbours: none (no mechanism).
- Open questions: none new.

## Decisions
- (owner, 2026-12-31, in session, as relayed by orchestrator A) the triage plan: "Yes"; OQ-1: "C", after asking "What's the chance that we keep finding endless edge cases for A?"; OQ-2: "C"; OQ-3: "C"; OQ-4: "A"; OQ-5: "B". Their content is quoted in `BR-2026-12-30-broad-review.md` and in IMP-0152 to IMP-0154.
- (agent) **IMP numbers IMP-0152 to IMP-0154, not IMP-0151:** IMP numbers come only from the integrator (shared-layer §7.2), but A told B on 2026-12-30 (COORDINATION.md) "B's next IMP is IMP-0151". No branch on origin holds IMP-0151 (`git log origin/lane/* -S"IMP-015"` finds only IMP-0150 mentions), but B may hold it unpushed, so it stays B's; B's next after it is IMP-0155.
- (agent) **BL numbers BL-1169 to BL-1189,** the next free in `next`'s block read from `next`'s backlog (BL-1168). **Collision risk:** S1070 runs in parallel from the same base in `next`'s block; a row it files would also read BL-1169 as free. The orchestrator settles it: S1070 takes from BL-1190, or the second to land renumbers (the backlog's renumbering rule).
- (agent) **Row granularity:** one row per theme fix slice (as S1017): Θ6a/b, Θ7a/b/c, Θ9a-d, Θ10a/b and one row per other Θ10 item; the records batch one row (BL-1189). Each sits on its first consumer's milestone (L-A for the Transactions and Import consumers, L-Settings for K3a's, Platform otherwise).
- (agent) **Dispositions folded differently from merged.md, same work:** BR-46 (one spawn policy) rides BL-1151 (the same files, `mirror/apart*`); BR-21 joins BR-65 in BL-1009 (the same period code, the same "before"); BR-61 and BR-73's counter share BL-1187 (both `retro_tally.py`); BR-47 (backlog only in merged.md) gets its docstring pass and report in BL-1189, since it was neither fixed nor held; BR-56's spec line is corrected here (it stated "generated" for a hand-written `SHAPES`: false today), the generation itself in BL-1178; BR-4's records half (`PhaseS-exit.md` still "Pending") is corrected here, its CI half widens BL-1024.
- (agent) **BL-1151 and BL-2516 re-filed from L-B to Platform** on `next`, citing the owner's triage "Yes" (`check_deferrals.py` needs a new owner quote for a move off a lane). BL-2516 is a `lane/dashboards` number; the port it names is `next`'s work (merged.md), so `next` re-files it and "For B" says so.
- (agent) **Roadmap §1, B's rows untouched** (OQ-5 B: each branch keeps its own row; B edits the same lines on its lanes, so an edit here would conflict at the merge). The State column's header now says the other rows are as their branch last wrote them, so they read as dated, not as current. Stale facts left for B: `lane/import`'s row stops at S1520 (S1524 and S1525 are on origin, S1526 and S1527 landed per COORDINATION.md) and `lane/investments`' row names S3001 in flight (S3001-S3007 landed). Listed in "For B". `lane/accounts`' row is A's and is updated.
- (agent) **U2's remaining list is longer than the brief's** (TS19b, TS20, LP1, BL-1050, BL-1135, BL-1136): TS5, BL-1013 and BL-0621 are also still unbuilt (S1040's queue items 13, 16 and 17; roadmap §5's U2 row; no journal since builds them), so `next`'s row names them. Θ6a (BL-1173) lands before TS5, the next engine protocol step.
- (agent) **§1.1:** S1040's §1 (as at its lands commit 694d03a9) becomes the snapshot "As written on 2026-12-27 (S1040)"; the 2026-12-18 snapshot is restored byte for byte to §1 at S1017's lands commit b9a10d74 (it had been edited by S1040's copy and by S1045, S1046 and later lane slices).
- (agent) **PROCESS.md unchanged:** OQ-2 changes §8 item 5 and GATES.md when BL-1183 lands (IMP-0152 says "in force when that slice lands"); OQ-4 and OQ-5 change the journal template and shared-layer §7.2 only. PROCESS.md stays at 20,207 bytes.
- (agent) **OQ-4's template line** names both forms the scan accepts (the run link and `gh run view <id>`, BL-1023); the owner's option said "by its link". Journals already use the `gh run view` form, so naming only the link would make them read as wrong.
- (agent) **No rows for:** BR-8 (S1070 in flight), BR-26 (fixed here; its check BL-1172), BR-32 (OQ-4, fixed here), BR-35 (in BL-1169), BR-64 (held by G2's open tooling rows), and every finding listed for B.
- (agent) **BR-73's false cadence texts** (`ENGINEERING.md`, ADR-0044, the `slice` skill) are left to BL-1189 as merged.md triages them (records batch), though they state a superseded rule; flagged to the orchestrator as the first item of that batch.

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Checks that accept, tag or refuse, each with its must-not-pass test: none added or changed (records only).
- Self-mutation: not applicable (no check changed).
- Population: (1) the merged findings: BR-1 to BR-75 from merged.md §5: 75 in, 75 dispositions in `BR-2026-12-30-broad-review.md`: slice now 2 (BR-8 S1070, BR-27 B), fixed here 2 (BR-26, BR-32) plus the records halves of BR-4 and BR-56, folded 1 (BR-35), held by open rows only 2 (BR-3 BL-1028, BR-64), on new rows BL-1169 to BL-1189 or widened rows (BL-0620, BL-1009, BL-1024, BL-1028, BL-1038, BL-1040, BL-1042, BL-1047, BL-1049, BL-1050, BL-1053, BL-1054, BL-1055, BL-1057, BL-1133, BL-1151, BL-2004, BL-2516), B's alone 14 (BR-13, BR-14, BR-27, BR-28, BR-36, BR-42, BR-43, BR-44, BR-45, BR-49, BR-54, BR-66, BR-67, BR-75), and B's parts of 12 more (BR-6, BR-7, BR-11, BR-15, BR-16, BR-30, BR-37, BR-47, BR-48, BR-65, BR-69, BR-74). (2) New rows: 21 (BL-1169 to BL-1189); widened rows: 18. (3) The §1.1 snapshots: both compared by `diff` with §1 at their lands commits (equal).
- New regexes: none.

## Verifier
- Round 1, head f6ecd52d: PASS WITH FINDINGS (0 High, 5 Low). All five fixed in the landing commit (docs only, no new round).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V-1 | Low | d | `PhaseS-exit.md` named the dispatching commit on `main` as `next`'s head: now `next` at `b9a10d74` (run-next-ci, dispatched from main), "the one milestone-exit CI run". |
| V-2 | Low | d | BL-1053's widening missed S2006's second copy of the declared-account check: it now names `accounts/check_edits.py` `_pad_rules`. |
| V-3 | Low | d | "For B" lacked BR-47's and BR-65's lane parts, and BL-1009 claimed an agreement nothing records: both added, "to agree with B", the brief's population line recounted. |
| V-4 | Low | d | OQ-1's random generation was attributed to the owner's words: the record, BL-1178 and A-transactions now say the orchestrator proposed it in answer to the owner's question, and the owner answered "C". |
| V-5 | Low | d | BL-1177 named I8 as `import.commit` (that is I7): now `import.propose_commit`, as in A-import's plan. |

## Retro
- Build 75 min, fix 15 min, 1 verifier round, findings 0H/0M/5L. Cheaper gate: reading each cited fact back against its source (the run's head, the plan's slice names) before hand-off would have caught V-1 and V-5. Process checks: check_deferrals 0 catch / 0 false positive.
