# S0209: a design and two reviews before each vertical's code; cost against reward at every reflection

## Brief
- Goal: apply the owner's two process decisions of 2026-12-02 (quoted in IMP-0102 and IMP-0103): (1) before any code of a feature vertical, a design file (Part A, what the user can do and how; Part B, how it is built) reviewed by a UX and finance reviewer and by a technical reviewer, the owner answering both; (2) every periodic reflection weighs each process step's cost against its reward and offers the owner to cut or lighten steps that do not pay.
- Implements: PROCESS.md §2, §3 ("Vertical design review"), §4 (role table), §9 (periodic reflection); roadmap §3.3; `design/specs/verticals/README.md`; `.claude/agents/design-reviewer.md`, `.claude/agents/tech-reviewer.md`; IMP-0102, IMP-0103.
- Capabilities: none (process). Invariants touched: none.
- Kind: docs and process (no code). Review row: docs only, one verifier round on facts and consistency.
- Risk class / lane: Low / light.
- Acceptance tests: none executable.
- Expected doc impact: the files above; no user docs, no generated docs, no ADR (routine process changes are IMP entries, PROCESS.md §9).
- Open questions: none.
- ID: S0209; the step-6 slice, drafted as S0209, becomes S0210.

## Decisions
- One design per vertical, not per slice, from M3 on (M2's remaining steps keep ADR-0071's mock-up rule); one round of each review; a second round only on the owner's words. (agent, from the shaping the owner accepted)
- The reviewers are read-only (no Edit, Write or agent tools) and blind to each other: the design reviewer never reads Part B. (agent)
- The cut offer's threshold: no catch over 10 or more slices where the step ran, or cost rising with no rise in catches. The safety core and data guards are never offered, as IMP-0073 already says for the guards. (agent)

## Verifier
- Round 1, head e42cd53d: PASS WITH FINDINGS. Attacks: 9 (quotes, baselines, contradictions, the verifier's inputs, frontmatter, blindness, loosening, light checks, cross-references).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Medium | c | Shorter vertical briefs would have narrowed the verifier, which did not read the design. The verifier and the §4 row now read the design the brief points into; briefs keep their required fields, written out or pointing to a named section; the journal template has a Vertical design line. |
| F2 | Low | d | Where the pick is quoted had two homes. From M3 on it is the design's Reviews section (PROCESS.md §3, roadmap §3.3, ADR-0071 amendment of 2026-12-02). |
| F3 | Low | c | "Read-only" was untrue (Bash and Artifact remain). Both agents now carry "write no file and publish nothing", and IMP-0102 says "no edit tools". |
| F4 | Low | c | The design reviewer was blind to Part B only by restraint. The orchestrator now gives it Part A as a scratch extract, and it does not open the design file. |
| F5 | Low | d | IMP-0103's journal-size baseline was misattributed to S0197-S0205. Corrected to S016x and S0200-S0205. |
| Q1 | - | d | Who writes the design: an implementer, as a docs-only step whose review is the two reviewers (PROCESS.md §3). |
| Q2 | - | d | M3 has little UI: the template asks for the mock-up only when a vertical adds or changes screens. |

Docs-only fixes, no further round (PROCESS.md §3 step 7).

## Retro
- Build 20 min, fix 10 min, 1 verifier round, findings 0H/1M/4L. Cheaper gate: reading the verifier's input list whenever a rule shortens what the brief carries would have caught F1. Process checks: none fired.
