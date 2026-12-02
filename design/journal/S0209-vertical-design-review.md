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

## Retro
