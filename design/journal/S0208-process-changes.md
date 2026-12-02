# S0208: the process changes from the reflection S0197-S0205

## Brief
- Goal: apply the eight proposals of `design/process/reflections/2026-12-02-S0197-S0205.md` (PROCESS.md §9). P4, P5 and P6 carry the owner's answers of 2026-12-02, recorded at the end of that file: P5 "1-min below 12, steady (Recommended)", P4 and P6 "Apply both (Recommended)". P1, P2, P3, P7 and P8 are tightenings or neutral rules, agent-approved and listed in the daily batch. The owner asked for the load rule in `.claude/agents/implementer.md`, `verifier.md` and the `slice` skill (2026-12-02, session prompt: "Put the load rule into .claude/agents/implementer.md, verifier.md and the slice skill.").
- ID: S0208, since S0207 is reserved for plan step 5 part 2 (BL-0331, roadmap §1); this slice lands first.
- Implements: PROCESS.md §3 step 2 (Neighbours), §3 step 4 (fix-round mutants), §5 (ADR lookup before an owner question), §8 (the load rule), §9 (uncounted mid-work runs; flakes); `.claude/agents/implementer.md` (load rule; gates from the committed HEAD, replacing IMP-0090's line), `.claude/agents/verifier.md` (load rule), the `slice` skill; `design/journal/README.md` (Neighbours line, short dispositions and retro). IMP-0093 to IMP-0100; IMP-0090 marked subsumed.
- Capabilities: none (process). Invariants touched: none.
- Kind: docs and process (no code). Review row: docs only, one verifier round on facts and consistency.
- Risk class / lane: Low / light.
- Acceptance tests: none executable; the load loop was run once by hand (load 3.39, `steady=2`, about 30 s).
- Expected doc impact: the files above, the reflection's "Applied" note; no user docs, no generated docs, no ADR (routine process changes are IMP entries, PROCESS.md §9).
- Open questions: none.

## Decisions
- The load rule's text lives once in PROCESS.md §8 and is repeated in the three prompts, as the owner asked; the wait is a shell loop of at most 9 min per call (the Bash tool's 10 min limit), rerun until `steady=2`. No script: a new file in `scripts/` would join the gates' meta-test surface for one line. (agent)
- P7 also names `check_generated.py`, which the orchestrator's standing rule lists ("pyright, meta-tests, check_generated included"). (agent)
- P5 adds S0206's retro point: check `ps` for stray test workers before a full suite and stop a run by its process group. (agent, a tightening)
- P2's private memory note now points at PROCESS.md §5. (agent)

## Verifier
- Round 1, head cfe1d540: PASS WITH FINDINGS. Attacks: 8 (each proposal against its text, P5 against the owner's answer, the loop with a fake `sysctl` under zsh and bash, the real loop, locale, guardrails, IMP entries, contradictions).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Low | d | The loop's "9 min per call" needs the Bash tool's 600000 ms timeout, else it goes to the background with no go signal. All four copies now say so. |
| F2 | Low | d | The retro length disagreed (template: one line plus one; PROCESS.md §9, the skill and the implementer: one line). All now say one line plus at most one for the daily batch; skill step 10 carries IMP-0093. |
| F3 | Low | d | IMP-0096 was missing from the implementer's Before hand-off, and the skill said "adds or hardens" for Neighbours. Both are fixed. |
| Q1 | - | d | The verifier cannot know when the orchestrator pushes, so that line was dropped from verifier.md and IMP-0097; the orchestrator keeps the rule. |
| Q2 | - | e | Under a comma-decimal locale the loop never passes, which fails safe. The owner's locale is en_US, so this was dropped. |

Docs-only fixes, no further round (PROCESS.md §3 step 7).

## Retro
- Build 25 min, fix 5 min, 1 verifier round, findings 0H/0M/3L. Cheaper gate: a grep for each changed rule's other statements ("one line", "adds or hardens") before the hand-off would have caught F2 and F3. Process checks: none fired.
