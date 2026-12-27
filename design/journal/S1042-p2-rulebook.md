# S1042: the process rewrite's P2, the rulebook (BL-1022)

## Brief
- Policy question (PROCESS.md §3.1): none: no mechanism and no reported outcome is added; this slice rewrites rules the owner approved (IMP-0134 to IMP-0138, IMP-0146).
- Goal: BL-1022. `design/process/PROCESS.md` replaced by the drafted rulebook (`review:process-rewrite-2026-12/new-PROCESS.md`, at most 20 KB, §1-§11 kept); `design/process/GATES.md` added (from `new-GATES.md`, corrected to what the gates run today) and listed in `check_retired_terms.FIXED_FILES` and its test's `EXPECTED_FIXED`; `design/README.md`'s folder table; the journal template (the policy question first, the old risk-class and lane field out); the verticals README's review procedure; the slice skill (the ID step, the heavy-gate load rule, an orchestrator checklist); the implementer and verifier files trimmed. Carries IMP-0146's approved text (D12; S1040 journal, "The PROCESS.md changes", b1-b4) and the orchestrator's lessons of 2026-12-26/27 (IMP-0147).
- Vertical design: none.
- Implements: IMP-0134 (with `design/process/rewrite-2026-12.md`, the rule map), IMP-0135, IMP-0136, IMP-0137, IMP-0138, IMP-0146; ADR-0044's and ADR-0072's amendments of 2026-12-18 and 2026-12-27; ADR-0060's amendment (nightly, in force when it runs).
- Capabilities: none.
- Invariants touched: none changed. INV-19 (docs that cannot drift), INV-23 (nothing private), INV-24 (its rules restated, not changed).
- Kind and weight: process and docs (no product code); Light, one verifier round on facts and consistency, plus every protected [P] row of the rule map checked against the new text (BL-1022).
- Write path: none.
- Dependencies added: none.
- Boards: none (no screen).
- Acceptance tests: none new. The phrases the gates read are kept: `test_gate_timer` (the hang detector's two phrases), `test_check_deferrals` (`moves with <ID> (IMP-0070)`), `gen_capabilities` ("Project memory"), the "Privacy gate" label (`privacy_scan.py`, `check_staged.py`); `test_check_retired_terms` with GATES.md in `EXPECTED_FIXED`; `test_claude_hooks` (the implementer's `disallowedTools` frontmatter, the session message's pointer).
- Expected doc impact: the files of the goal; `design/process/IMPROVEMENTS.md` (IMP-0134 and IMP-0136 status, IMP-0147 new); ADR-0044 (a dated note: the owner's answers of 2026-12-19); `rewrite-2026-12.md` (the same answers, one line); root `CLAUDE.md` (rule map P8.14); roadmap's "Process now" and §3.2; `design/glossary.md`; the reviewer agents' pointers and the `escalate` skill; `.claude/hooks/guards.py`'s stated limits (docstring only); backlog BL-1022 `in-progress`. No user docs.
- Neighbours: none (no mechanism).
- Open questions: none. The two merges the owner answered on 2026-12-19 were confirmed with their text on 2026-12-27 (Decisions).

## Decisions
- Agent: the draft of 2026-12-18 predates eight changes and is corrected to today, not committed as drafted: three heavy slots and the watchdog (IMP-0145); the frontend types in the mid-slice set (IMP-0132); the Linux-WebKit `fixme` form (IMP-0144); the retro line's countable forms and the reflections folder (IMP-0141); the review minutes (IMP-0143, orchestrator checklist); the nightly is not running yet (BL-1024 open), so §6.4 keeps the per-landing run until it does (IMP-0137 says so); the privacy-gate narrowing and the byte pins' removal are not built (BL-1023 open), so GATES.md states the whole-tree pass on every push and the byte pins as today's behaviour; the workflow parse still runs on every push (BL-1074 open).
- Owner, 2026-12-19, in session (recorded verbatim in the owner's private archive, `broad-review/owner-decisions.md`, "Pending items answered"; the repo still said "pending"): on the findings cap, "Drop it"; on one classification, "Weight only". The question's own text is not recorded; the archive restates the answers as the rewrite's "Becomes" column (`rewrite-2026-12.md` §2, last table): every reviewer reports every finding, ranked; the weight decides, the verifier's attack minimums carried over (Full at least 5, Light product code at least 3). Applied in §4.2, §4.5 and the verifier's file; the verifier keeps its Overflow line only for a prompt that caps. The new §5.5 asks that an owner's rule bind once the approval of its exact text is quoted, so the orchestrator put the text to the owner. **Confirmed by the owner on 2026-12-27, in session** (S1042), the question put, verbatim: "On 2026-12-19 you answered two process questions: "Drop it", about the cap of 15 findings per review, and "Weight only", about merging the risk classes into just Full and Light. Those answers live only in my private notes, and the original question text wasn't kept. The new rulebook says a rule binds only once your approval of its exact text is quoted. So I need you to confirm two things: reviewers report every finding, with no cap of 15; and slices are weighed only as Full or Light. [question 1, on import matches, omitted] Do you confirm those two December 19 answers as written above?"; the owner's answer: "2. Yes". §4.2, §4.5 and the verifier's file stand as applied. The seeded plants in the broad review stay pending: §4.4 keeps today's spot audits and plants at G2, after M8 and at M11, apart from the broad review.
- Agent: IMP-0146's four points enter in the approved words (S1040 journal b1-b4), placed in the rulebook's §3.1 (b1), the §3.5 table (b2), the safety-core item §3.5.5 (b3) and §4.3 (b4). The rulebook's table has three columns, so b2's two rows are condensed to them with the approved clauses whole; b4 names "§3.5's security surfaces", whose list (with the parenthetical) is the table's; b1's last clause (a link to §3.5 and §4, not one of the four points) is left out.
- Agent: the orchestrator's lessons of 2026-12-26/27 (one line each, slice skill) are tightenings, agent-approved (§9.4), recorded as IMP-0147; with them the orchestrator's wind-down list (rule map P8.11), the CI trigger check, the weekly merge, the reflection and the review minutes (IMP-0143).
- Agent, the 20 KB budget: the corrected draft with IMP-0146's text came to 22.3 KB; it was cut to 19,966 bytes by wording, not by rules: the rubric line of §3.2 joined §5.4, "full rigour only where..." moved from §1 to §3.5's intro, §6.2 points to §3.6 for the mid-slice mark, the structure checks are named by ADR-0072 d5, the heavy gate's mechanics left to GATES.md and the agent files, and most bold item labels went. Every [P] row stays (Hand-off).
- Agent: also changed, as current-state documents the rewrite made stale: `design/glossary.md` ("Lane"), roadmap §3.2 (the old lanes and lens reviews), the design and technical reviewers' pointers (to §3.8 and the verticals README), the `escalate` skill (rule map P5.6's "keep ADR-nnnn" and capability-cut clause, which no longer sits in a long §5 paragraph).
- Agent, a self-check of the non-protected rows after the hand-off commit: three kept rows had lost a clause in the cuts and are back: P3.7.3 (options notes are for (a)/(b) findings and policy questions, §5.3), P3.2.9 (no further mock-up rounds, verticals README step 7), N-P2 (the run-id allowance, GATES' "Approved, not built yet").

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Base: `694d03a9` (`next`'s head at dispatch).
- Checks that accept, tag or refuse, each with its must-not-pass test: `check_retired_terms.FIXED_FILES` gains `design/process/GATES.md` → `test_check_retired_terms` (its `EXPECTED_FIXED` lists it, so GATES.md left out of the scan, or the list changed on one side only, fails). No other check changed; `guards.py` changed in its docstring only (the stated limits that rule-map rows P8.15, P11.3 and P11.5 said were there and were not: `sh -c`/`eval` and interpreter code, heredoc parsing, `(cd`, a lone `&`, BL-0155).
- Self-mutation: none; the retired-terms scan guards no ledger data, finance result, real-data privacy or product security (optional on tooling).
- Phrases the gates read, kept: `test_gate_timer` (both hang-detector phrases, §6.3), `test_check_deferrals` (`moves with <ID> (IMP-0070)`, §5.7), "Project memory" (§7.6, `gen_capabilities.py`'s header), "Privacy gate" (§8.3, cited by `privacy_scan.py` and `check_staged.py`), the implementer's `disallowedTools` frontmatter (`test_claude_hooks`).
- Size: `design/process/PROCESS.md` 19,966 bytes (the 20 KB budget read as 20,000 bytes; the draft of 2026-12-18 was 18,730 before the corrections and IMP-0146's text). The agent files and the skill keep their load-bearing command lines; their diet targets are P6-P9's (BL-1026, BL-1027).
- Population: the protected rows. Inventory: every row of `design/process/rewrite-2026-12.md` §1 whose Rule cell carries `[P]` (`grep -c '^| .*\[P\]'`): **52 rows in** (PROCESS.md 42, root `CLAUDE.md` 2, implementer 4, verifier 3, skill 1). **52 kept, 0 dropped.** Where each is now:

| Row | Where in the new text |
|---|---|
| P3.0.4 | §10.3 |
| P3.2.4 | §3.2.3 |
| P3.2.5 | §3.1 (per mechanism and per outcome) |
| P3.3.2 | §3.3 |
| P3.4.2 | §3.4.2 |
| P3.5.1 | §3.4.4, §3.5 intro; skill step 7; implementer's hand-off paragraph |
| P3.7.10 | §6.6 (and §9.5 for quarantine) |
| P3.V13 | §3.8.3; GATES, the staged-file guard; verticals README step 6 |
| P3.B14 | §3.5.5 (the list by reference to ADR-0072 d5) |
| P3.B15 | §3.5.5, with IMP-0146's "no write path is built happy-path-first" |
| P4.4 | §4.3 (a red team's High is class (a), §3.5.1) |
| P4.10 | §10.3 (`core.hooksPath` in a new checkout); skill "Checkouts" |
| P4.18 | §8.1 |
| P6.2 | GATES "T0 pre-push and the Stop hook" |
| P6.3 | GATES: today's whole-tree pass on every push; the approved narrowing under "Approved, not built yet" (BL-1023) |
| P6.7 | GATES "Heavy slot"; §8.5 |
| P6.9 | GATES "Hang detector" |
| P6.13 | §8.1; GATES "T-local" |
| P6.15 | §6.1 |
| P6.16 | §6.7 |
| P8.4 | §8.3; GATES, the privacy scan |
| P8.5 | §8.3; GATES, the staged-file guard |
| P8.6 | §8.3 |
| P8.7 | §8.3 |
| P8.9 | §8.5; implementer, verifier, skill |
| P8.10 | §8.5 (core, three slots); the 30-minute and `ps` clauses in implementer, verifier and skill step 5 |
| P8.11 | §8.6; the orchestrator's wind-down in the skill |
| P8.12 | §8.1 |
| P8.13 | §11 (deny rules, guards); `guards.py` docstring (release worktree, `config.worktree`) |
| P8.14 | §8.1; root `CLAUDE.md` (maintenance only in a session the owner opens there) |
| P8.16 | §8.2 |
| P8.17 | §8.1 |
| P8.19 | §8.1; GATES "T-local" (`FT_LOCAL_TIER_DIR`) |
| P9.2 | §9.4 |
| P9.6 | §9.3 |
| P9.14 | §9.5 |
| P10.3 | §10.2; GATES "Before any check" |
| P10.4 | §10.1 |
| P10.5 | §10.5 |
| P11.3 | §11; `guards.py` docstring (added: `sh -c`/`eval`, heredocs, `(cd`, lone `&`) |
| P11.4 | §11 |
| P11.5 | `guards.py` docstring (remove-section, ancestor folders; BL-0155 added) |
| C3 | root `CLAUDE.md` (unchanged); §6.1 |
| C5 | root `CLAUDE.md` (the 0.2 note added); §8, §10 |
| I1 | implementer frontmatter, unchanged |
| I8 | implementer, unchanged |
| I10 | implementer "The load rule" |
| I11 | implementer "Bounded waits" |
| V14 | verifier "The load rule" |
| V15 | verifier "Bounded waits" |
| V16 | verifier, unchanged |
| K7 | skill step 5 (`heavy_gate.py load` and `run`; the `sysctl` loop gone) |

- The other rows: the rule map's K, M, G, R and N rows followed as mapped, with the corrections to today listed under Decisions; drops 1-8 stay dropped. Not as drafted: §6.4 (the nightly is not running, so the per-landing run stays until BL-1024), §4.4 (the spot audits and seeded plants stay apart from the broad review, pending), GATES' OQ-6 lines (not built; stated as approved, not built).
- A guard refusal on the way: two Bash heredocs whose text names the agent CLI (writing this section and the implementer file) were refused by `guard_agent`; that approach stopped, and both files were written with the Write and Edit tools (file edits, which run no CLI). A false positive on a command's data, recorded for the next reflection.

## Verifier
- Round 1, head `75f20256`: PASS WITH FINDINGS (no High). Every protected [P] row checked against the new text.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Medium | d | GATES.md said `ci.yml` runs macOS; it runs Linux and Windows only. Fixed: T1's line names the runners, macOS only in the packaged build and the owner's T0 gate. |
| F2 | Medium | d | The glossary's "Risk class" contradicted the weight-only rule. Fixed: the entry is now "Weight" (Full or Light; the old classes retired; High/Medium/Low stay finding severities). |
| F3 | Low | d | "security" dropped from the approved "that area's one security red team at hardening". Fixed in §3.5's Light row and §4.3. |
| F4 | Low | d | Stale pointers into renumbered sections. Fixed on `next`'s files: `check_invariants.py`, `retro_tally.py`, `test_retro_tally.py` (comments and docstrings), `conventions.md`, roadmap (three), `shared-layer.md`, `A-transactions.md`, `S-U2-changes-activity.md`, `tech-reviewer.md`. Left to their lanes (the lane owns the file): `A-accounts.md` (`lane/accounts`), `I-investments.md` (`lane/investments`), `A-import.md` (`lane/import`), `B-dashboards-core.md` (`lane/dashboards`); each cites `§3 step 2`/`step 3` or `§3 "Vertical design review"`, now §3.2, §3.3 and §3.8. |
| F5 | Low | d | §6.7 lost "or deferring past its guarantee" and the escalation clause (P6.16). Restored. |
| F6 | Low | d | §4.3's red-team High lost its words (P4.4). Restored in full. |
| F7 | Low | d | §3.5.3 lost the Low (c)/(d) exception of IMP-0075. Restored. |
| F8 | Low | d | ENGINEERING.md still named area and lens reviews and the weekly drift auditor. Fixed: the broad review (§4.4), the automated checks in every full push, recurring deviations at the reflection. |
| Q1 | — | — | The confirmation quote's "..." replaced with "[question 1, on import matches, omitted]" in ADR-0044, IMP-0134, IMP-0136 and this journal. |

The restored words were paid for by wording cuts (the old-code command left to the agent files, the WebKit `fixme` form moved to GATES.md, the capability check's detail to GATES.md); PROCESS.md is 19,966 bytes.

## Landing
- BL-1022 done. Lanes merge `next` at once after this lands (PROCESS.md §10.4: a change of these rules).

## Retro
- Build 150 min, fix 35 min, 1 verifier round, findings 0H/2M/6L. Cheaper gate: a script that diffs each protected rule-map row's key words against the new text would have caught F3, F5, F6 and F7 before the hand-off. Process checks: retired terms 0 catch / 0 false positive; invariants 0 catch / 0 false positive; generated 0 catch / 0 false positive; guard_agent 0 catch / 2 false positive.
- For the owner: the rulebook (PROCESS.md, now under 20 KB) and GATES.md replace the 71 KB process file; your 2026-12-27 review rule is in it.
