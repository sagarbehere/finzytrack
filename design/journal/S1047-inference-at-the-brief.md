# S1047: every inference listed at the brief (IMP-0148); a CI flake's first sighting

## Brief
- Policy question (PROCESS.md §3.1): none. A records slice: it adds no mechanism and reports no write outcome. It tightens the brief itself, so its own inferences are listed for practice: none (it states the owner's words, journal facts and a CI run's log, each read, not inferred).
- Goal: (1) IMP-0148: the owner's lesson of 2026-12-27 (S1510, sixth round) as rules: every brief lists each place a rule infers something the data does not state and acts on stated facts first; a second fix round's options note offers simplifying or removing the mechanism; a new regex is timed at its input cap by ratio; a population oracle is written from the spec; the gates an implementer reports on a frontend change include `knip`. (2) A flake's first sighting on next's CI (BL-1150). (3) This journal.
- Vertical design: none.
- Implements: PROCESS.md §9.4 (tightenings are agent-approved), §9.5 (a flake named at first sighting), §9.6 (a process change is an IMP entry and the edit, in one commit).
- Capabilities: none.
- Invariants touched: none (INV-19: the rules live in `design/`).
- Kind and weight: docs and process records; Light (PROCESS.md §3.5: docs, verifier one round). The safety core keeps the verifier on every slice, so this slice hands off for one Light round; it does not land on its own.
- Write path: none.
- Dependencies added: none.
- Boards: none.
- Acceptance tests: none new; the meta-tests, `check_invariants.py`, `check_capabilities.py`, `check_generated.py --all` and the privacy scan over the range.
- Expected doc impact: `design/process/PROCESS.md` (§3.1 item 3, §3.4 item 2, §3.5 item 3, wording cuts for the 20,000-byte budget), `design/process/GATES.md` (knip named in the full mode; the hang detector's numbers and the crash-dialog note live only there), `design/process/IMPROVEMENTS.md` (IMP-0148), `design/journal/README.md` (the brief's first field; Hand-off: oracle, regexes), `.claude/skills/slice/SKILL.md`, `.claude/agents/implementer.md`, `design/backlog.md` (BL-1150).
- Neighbours: none (no mechanism).
- Open questions: none.

## Decisions
- **What "flag the rest for the owner" means** (agent): in the product, a rule that cannot act on a stated fact flags the line for the user's review (the owner is the user; S1510's "Show, don't pair", S1512's Q7 "Mark unverified"). Keeping an inference against the brief's list is what goes to the owner, as a policy question at the brief with the stated-facts option first. Sending every listed inference to the owner would turn each brief into a question; the list makes each one visible to the verifier instead.
- **Where the rules live** (agent): the brief template is `design/journal/README.md`, so the full wording of the inference field is there; PROCESS.md §3.1 gets the rule in one line, §3.4 item 2 the oracle and regex rules, §3.5 item 3 the simplify option. PROCESS.md was 19,966 bytes against its 20,000-byte budget (S1042), so the additions were paid for by wording only, no rule dropped: §6.3's hang-detector numbers point to GATES.md, which already states them; §11's crash-dialog note moved to GATES.md; §3.3's and §3.4 item 4's pointers shortened. PROCESS.md is 19,996 bytes.
- **The hang detector's numbers** (agent): `scripts/tests/test_gate_timer.py`'s regression guard (S0034 F2) checked that PROCESS.md states them; it failed on the hand-off commit 6fd3da3b once §6.3 pointed to GATES.md. It now reads GATES.md, which states the same text (`Limits.test_the_numbers_are_pinned_and_gates_md_says_them`); the numbers stay pinned in the code.
- **knip** (agent): the dispatch asked that briefs name the full pre-push list. One list in one place serves better than a copy in every brief, which drifts: GATES.md's full mode now names `knip`, and the implementer's gate list and the `slice` skill (step 5 and the orchestrator's "Gates green") point to it.
- **Facts checked before they went into IMP-0148** (agent): S1510's count is seven fix rounds and six verifier rounds (its journal's headings on `lane/import`), landed at 88d11769. S1512's is six verifier rounds, with the owner's Q4 after round 3 and Q6 after round 4; "five rounds of browser rules" is its retro's "rounds 1 to 5". S2503 is in review on `lane/dashboards` (9107fe87, not yet pushed), has no retro yet, and needed one fix round; the regex lesson is its V1 (High, 328 s at 500k), the oracle lesson its V2's fix. The dispatch's "S2503's retro" is therefore cited as V1.
- **BL-1150** (agent): the test is INV-13 and INV-01 tagged, so a second sighting is fixed, never quarantined (§9.5). The run is cited by its head and date, not its number: the privacy scan reads the 11-digit run ID as an account number (a false positive; worked around by leaving the ID out, PROCESS.md §8.3). Run checked with `gh`: attempt 1's `backend` job failed with `Conflict: WORKSPACE_NOT_READY` at `src/app/accounts/checks.py:418`, 1 failed and 13118 passed; attempt 2 passed every job.

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Checks that accept, tag or refuse: none added or changed.
- Self-mutation: not applicable (no check).
- Population: none claimed.

## Verifier

## Retro
