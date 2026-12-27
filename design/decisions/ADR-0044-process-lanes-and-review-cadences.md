# ADR-0044: Process lanes and review cadences

This record decides how heavy the per-change process is, and how often the wider reviews run.

- **Status:** Accepted. **Amended 2026-12-18 (below): the three lanes retired; the broad review every fourth weekly lane merge; the reflection, UI tour and mutation cadences. Note of 2026-12-27 (ADR-0072 amendment, IMP-0146): every new input gets one blunt cap in its first slice; the per-slice security red team covers only the network, authentication, secrets and readers of untrusted content; a local input's resource bounds get a Light review and one security red team per area at hardening.**
- **Date:** 2026-10-24
- **Deciders:** owner
- **Area:** process

## Context

A risky change ran about 5–8 agent passes; lens reviews were planned monthly and at every milestone; a UI tour ran nightly; nothing measured the process's cost. Loosening approved rules needs the owner.

## Decision

(owner, 2026-10-24)
- **Three lanes**, picked by the slice's risk class:
  - **Full lane:** anything touching ledger writes; the full High ceremony.
  - **Specialist lane:** finance and security work. The finance or security red-team review runs **once per area**, not per change, unless the change alters what a number means or adds a new input.
  - **Light lane:** read-only screens and catalogue entries (dashboard widgets, recipe catalog rows, seed content): short brief, verifier on the diff, gates. Their user docs are written at milestone end.
- **Cadences:**
  - cross-cutting (whole-code) lens reviews at **G1, G2, after M8 and at M11 only**; no monthly round;
  - the UI tour **weekly and scripted** (the scripted part in T2, the exploratory part locally);
  - **mutation testing weekly and before each clearance**;
  - a whole-system review at M11 before release.
- **Owner-only ceilings:** the 30-second T0 budget and a ceiling on process cost per change (agent passes and wall time per slice) can be raised only by the owner. All other thresholds stay agent-approved with a one-line reason.
- Review findings are capped per run and triaged; integrity, security and wrong-number findings become slices at once.
- **Spot audits** by a fresh context with a different prompt and role, plus the seeded-defect catch rate, measure the verifiers (ADR-0045).

## Alternatives considered and rejected

- **Full ceremony for every change.** Rejected: too slow for read-only screens.
- **Monthly lens rounds and a nightly UI tour.** Rejected: cost without matching benefit.

## Consequences

- The reflection cycle reports process overhead per slice and the false-positive rate per check, and proposes consolidations when overhead rises.

## Amendment (2026-12-18): lanes retired, the broad review regularly, the cadences that ran

The broad review of 2026-12-18 (`design/journal/G2-broad-review.md`), the first cross-cutting review since G1, about 180 slices later, found 1 High, 3 more class (a) Mediums and growth themes whose fix grew with time (about 50 agent days). The owner: "We should have these kind of reviews regularly in our process." (2026-12-18, in session), and, on the process rewrite's questions, the drop list and the tightenings: "Yes, I approve the process rewrite answers from your previous message." (2026-12-18, in session); IMP-0134, IMP-0136, IMP-0137.
- **The three lanes** (full, specialist, light) are retired: ADR-0072 decision 5's weight table (Full or Light) routes every slice, and "lane" means a parallel branch since IMP-0116 and IMP-0120. Kept from the specialist lane: the finance and security red teams run once per area unless a change alters what a number means or adds an input. Light work's user docs follow IMP-0122 (one docs slice per vertical), not "at milestone end".
- **Cadences:**
  - the cross-cutting review is the **broad review** (one reviewer per area: engine, backend, frontend, tests and tooling, plus an agreement reviewer), **at every fourth weekly lane merge and at each milestone exit, whichever comes first**. This replaces "G1, G2, after M8 and at M11 only; no monthly round" (M8 and M11 are retired milestone names, S0275). The rejected alternative below ("monthly lens rounds: cost without matching benefit") is reopened on this evidence: at 24-78 landings a week, four weeks is about the gap that produced the 2026-12-18 list;
  - the **reflection** runs at each weekly lane merge and each milestone exit, from `scripts/retro_tally.py` (OQ-4 B, Q3 B; built by BL-1025);
  - the **UI tour**: its scripted half is the full acceptance suite in the nightly CI (ADR-0060 as amended 2026-12-18); the exploratory half, which never ran (0 journals), is dropped (drop 6 of `design/process/rewrite-2026-12.md`);
  - **mutation testing** runs nightly on the engine's write path and the backend's finance domain (mutmut; OQ-5 C), plus the per-slice loosening mutants (ADR-0057); the frontend's run (Stryker) and the release gate's floor come with the release hardening (BL-1024);
  - the **whole-system review before release** is the broad review at the release gate.
- Unchanged: the owner-only ceilings, the triage (integrity, security and wrong-number findings become slices at once), the cap on findings per review run (the owner, 2026-10-26: a standing rule for all reviewers; design reviews excepted by IMP-0102's amendment of 2026-12-09), the spot audits and the seeded-defect catch rate.
- **Pending the owner (asked 2026-12-19), not decided here:** three changes the rewrite's draft proposed under "merged with a change of meaning", which were not put to the owner on 2026-12-18: (1) every reviewer reports every finding, with no cap on any review; (2) the risk classes High, Medium and Low merged into the Full and Light weight (the verifier's attack counts mapped from the weight); (3) seeded-defect plants in the broad review at G2 and before the release. Each stays as today until the owner answers.
- **In force with P2 (BL-1022), when PROCESS.md is rewritten:** the broad review's cadence, the retirement of the three lanes, and the reflection's and the UI tour's cadences; until then PROCESS.md's text binds. The nightly mutation run is in force when the nightly first runs (BL-1024).
- **2026-12-27** (ADR-0072 amendment of 2026-12-27, item 2; IMP-0146; the owner approved the text: "Approve (Rec.)"): "the security red team … for changes that add a new input" now reads: every new input (a file the user picks, text from the window, a call from an AI app) gets one blunt cap in its first slice, refused before anything happens and stated as a limit; the per-slice security red team covers only the network, authentication, secrets and readers of untrusted content (injection, escapes, paths, data leaving the machine); the resource bounds of a local input get a Light review (the verifier checks the cap holds; anything more is a stated limit and a row for that area's one security red team at hardening, a High only if it could lose or corrupt data). Full rigour is unchanged for anything that writes the ledger or computes money.
- **The pending changes answered** (owner, 2026-12-19, in session, recorded verbatim in the owner's private archive and here by S1042): (1) no cap on findings for any reviewer, "Drop it" (it replaces the cap kept under "Unchanged" above); (2) the weight as the only risk classification, "Weight only" (the verifier's attack minimums: Full at least 5, Light product code at least 3). (3), the seeded plants in the broad review, is still pending: the spot audits and plants stay at G2, after M8 and at M11. PROCESS.md as rewritten by P2 (BL-1022, S1042) carries (1), (2) and the cadences above.
- **2026-12-27, the answers of 2026-12-19 confirmed with their text** (S1042): the question put, verbatim: "On 2026-12-19 you answered two process questions: "Drop it", about the cap of 15 findings per review, and "Weight only", about merging the risk classes into just Full and Light. Those answers live only in my private notes, and the original question text wasn't kept. The new rulebook says a rule binds only once your approval of its exact text is quoted. So I need you to confirm two things: reviewers report every finding, with no cap of 15; and slices are weighed only as Full or Light. [question 1, on import matches, omitted] Do you confirm those two December 19 answers as written above?"; the owner's answer: "2. Yes". (1) and (2) above bind as written; PROCESS.md §4.2 and §4.5 carry them.

## References

review:F §2 item 6 (a)–(d); review:20 §3, §4a–§4c, §6a, §10a; ADR-0001, ADR-0045.
