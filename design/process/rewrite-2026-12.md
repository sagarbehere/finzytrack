# The process rewrite of 2026-12: the rule map and the approved drops (IMP-0134)

The attachment of IMP-0134 (owner, 2026-12-18: "I want C. ..."; "Yes, I approve the process rewrite answers from your previous message."). It is the plan for commit step P2 (BL-1022): every rule of the process documents as they stood, and where the rewrite puts it. P2's verifier checks every protected [P] row against the new text. The drafts it names (`new-PROCESS.md`, the proposed `design/process/PROCESS.md`; `new-GATES.md`, the proposed `design/process/GATES.md`; `dropped-for-owner.md`, §2 below) are in the owner's private archive (`review:process-rewrite-2026-12`) until P2 commits them. Pending the owner (asked 2026-12-19; S1017 verifier V-1): the map's merges of the 15-finding cap into "every reviewer reports every finding" and of the risk classes into the weight, and the seeded plants in the broad review (§2's last table); P2 keeps the rules of today for them until the owner answers. A history record: once P2 lands, this file is not updated.

**After P2 (S1047, 2026-12-28; IMP-0148):** to keep PROCESS.md under 20,000 bytes, rows P6.8 (the hang detector's numbers, now checked in GATES.md by `test_gate_timer`) and P11.6 (the crash dialog) moved to GATES.md, and P3.5.1 (§3.4 item 4), P8.10 (§8.5's slots), the template pointer of P3.2.2 (§3.2), the old-code pointer (§3.3) and the reflections path (§9.3) were shortened in wording; no rule dropped.

## 1. Rule map

Sources (branch `next` at 8d59d17b): `design/process/PROCESS.md` (71,171 B), root `CLAUDE.md`, `.claude/agents/implementer.md`, `.claude/agents/verifier.md`, `.claude/skills/slice/SKILL.md`. New homes: `new-PROCESS.md` (§n.m rule k), `new-GATES.md` (reference), and the named files.

Dispositions: **K** kept (reworded where noted); **M** merged into another rule; **G** moved to GATES.md (behaviour reference, not a rule); **R** moved to the named document (procedure or template); **H** history: a past event or a dated quote, moved to the ADR/IMP/journal that already holds it; **D** dropped, owner approval needed (`dropped-for-owner.md`); **N** new rule (B and the approved items).

Protected classes (data safety, write path, privacy INV-23/24, owner safety, guard hooks, bounded waits, load rule, heavy gate, integrity) are marked **[P]**. None is D.

### PROCESS.md

#### Preamble, §1, §2

| ID | Rule (short) | Disp. | Where |
|---|---|---|---|
| P0.1 | Owner owns PROCESS; agents propose; tightenings first, loosenings need owner | K | preamble; §9.4 |
| P0.2 | Founding proposal review:20, ADR-0001; change log is IMPROVEMENTS.md | H/K | preamble keeps "IMPROVEMENTS.md is the change log"; founding refs stay in ADR-0001 |
| P0.3 | Agent prompts link to sections instead of restating | K | preamble ("section numbers are stable"); agent files now follow it (see I/V rows) |
| P1.1 | Catch a defect in the change that introduces it | K | §1 |
| P1.2 | Owner writes invariants, answers high-stakes questions; agents decide; independent verifier | K | §1 |
| P1.3 | Tests comprehensive, executable; docs don't drift | K | §1, §7 |
| P1.4 | Process costs little per change; setup is one-time | M | §1 "full rigour only where..." |
| P1.5 | Non-goals: no exhaustive requirements, no traceability matrices | D | dropped-for-owner #1 |
| P2.1 | "Where things live" table | R | `design/README.md` (already holds the reading order; add the folder table there) |
| P2.2 | Knowledge lives in design/, never only in memory or chat | K | §2 |
| P2.3 | `review:<doc> §` is evidence, not instruction | K | §2 |

#### §3 intro and the brief

| ID | Rule | Disp. | Where |
|---|---|---|---|
| P3.0.1 | Slice = smallest verifiable change, hours to two days | K | §3 |
| P3.0.2 | Batch backlog rows of one lane and kind; never a loosening or a 2-round mechanism | K | §3.7.1 (widened by B, IMP-0135) |
| P3.0.3 | Merge a vertical's slices sharing code and weight, ≤ 2 days; Full never with Light | K | §3.7.2 |
| P3.0.4 | Lanes in parallel, separate checkouts, one writer each, within the load rule [P] | K | §10.3 |
| P3.0.5 | Standard way: operations → MCP → UI; vertical done when AI and manual paths work | K | §3.8.1 |
| P3.1 | Orient first | K | §3.2.1 |
| P3.2.1 | Slice ID assigned by orchestrator from branch ID block; rows take next free number | K | §3.2 |
| P3.2.2 | Brief fields (goal, ADRs, invariants, acceptance tests, doc impact, risk class and lane, open questions) | K/R | §3.2 + field list in `design/journal/README.md` (template gains a first "Policy question" field) |
| P3.2.3 | Rubric question goes to inbox before coding | K | §3.2.6 |
| P3.2.4 | Write-path brief states "the bytes it protects"; "none" → EP-30 question to owner [P] | K | §3.2.3 |
| P3.2.5 | Every mechanism brief answers "which real setup...policy?" and "two+ fix rounds before?"; rare setup or history → policy to owner before coding [P] | K, **moved first and widened** | §3.1 (now per mechanism and per outcome; inferred outcomes count; S1013 lesson) |
| P3.2.6 | At first (a) finding in rare setup, offer policy before first fix round | K | §3.1 |
| P3.2.7 | Neighbours: three headings, three lists, each with its test | K/R | §3.2.4; the three headings and lists stay in the journal template |
| P3.2.8 | Refuse first; accommodation only on user ask or owner's "common"; built ones stay | K | §3.1 |
| P3.2.9 | One design pass per vertical; screens shown once; no further mock-up rounds | K | §3.8.2 |
| P3.2.10 | Large GUI design outside a vertical codes nothing until owner reviewed it rendered; pick quoted | K | §3.8.5 |
| P3.2.11 | Every UI brief names its keyboard-only flow (INV-33) | K | §3.2.4 |
| P3.2.12 | Brief names each dependency; exact-pinned, ≥ 14 days, licence-checked, listed in hand-off | K | §3.2.5 |

#### §3 steps 3-7, done

| ID | Rule | Disp. | Where |
|---|---|---|---|
| P3.3.1 | Tests first, see them fail | K | §3.3 |
| P3.3.2 | Characterization tests against legacy app first, copies only [P] | K | §3.3 |
| P3.3.3 | New tests must fail on base; T1 check parked (BL-0034); `@characterization`/`@regression-guard` exempt | K/G | §3.3; parked-check note in GATES "parked" |
| P3.3.4 | Unknown UI shape: spike, then pin | K | §3.3 |
| P3.4.1 | Hand-off section: every check with its must-not-pass test (EP-29) | K | §3.4.2 |
| P3.4.2 | Loosening mutants on safety checks; survivor → test or reason; fix round only changed lines [P] | K | §3.4.2 |
| P3.4.3 | Population claims name inventory by behaviour, counts in/out | K | §3.4.2 |
| P3.5.1 | Verifier started by orchestrator, never implementer (definition + guard_agent.py) [P] | K | §3.4.4, §3.5 |
| P3.6.1 | Docs in the same change: generated regenerated, user safety note on docs `v0.4`, ADRs, capability row | K/M | §7.1, §7.2, §7.5; capability row in the slice skill |
| P3.7.1 | Commit on next, no PRs, land when gates green and no unresolved High | K | §3.6.3, §10.1 |
| P3.7.2 | Finding disposition round 1 (High fixed; Medium fixed or row; Low fixed or reason) | K | §3.5.2 |
| P3.7.3 | Low (c)/(d) never a row; tests/docs-only fix needs no new round; options notes for (a)/(b) and policy | K | §3.5.2; options-note scope merged into §5.3 |
| P3.7.4 | Tooling/docs: missed shape outside stop rule → stated limit | K | §3.5.4 |
| P3.7.5 | Before a second fix round, simplify (EP-30) | K | §3.5.3 |
| P3.7.6 | "Hand-off, then lands" commits | K | §3.6.1 |
| P3.7.7 | Slice ID in message; `Gate: mid-slice` trailer on non-landing commits, pushed when made; landing runs full gate | K | §3.6.2 |
| P3.7.8 | Journal records verifier head SHA (landed commit or parent) | K | §3.6.3 |
| P3.7.9 | **CI after each landing and integration merge**, red fixed before next landing | **D (replaced by N-CI)** | dropped-for-owner #2 (owner chose B) → §6.4-6.6 |
| P3.7.10 | Only Linux/Windows-only, costly, non-safety test may be fixme with row; INV/integrity/data-safety/write-path never deferred [P] | K | §6.6 |
| P3.7.11 | Orchestrator starts runs, never implementer | K | §6.5 |
| P3.DoD | Definition of done | K | §3.6.4 |

#### §3 Vertical design review, mock-up, board check

| ID | Rule | Disp. | Where |
|---|---|---|---|
| P3.V1 | Design before any vertical code, docs-only, no separate verifier round | K/R | §3.8.2; detail → `design/specs/verticals/README.md` |
| P3.V2 | Part A content (jobs, screens, states, keyboard map, mock-up with yellow margin notes, no internal IDs, common path first, finance meaning with example) | R | verticals README (template already lists most; add margin-note and no-ID lines) |
| P3.V3 | Part B content (data, write paths with bytes, Neighbours, deps, slice plan, risks) | R | verticals README (already there) |
| P3.V4 | Design + technical reviewers, parallel, blind; every finding ranked, no cap | K | §3.8.2, §4.5 |
| P3.V5 | Owner's answers quoted in design's Reviews section; each brief cites it | K/R | §3.8.2; verticals README |
| P3.V6 | Design reviewer gets Part A as a scratch extract | R | verticals README; design-reviewer.md already says it |
| P3.V7 | Slice briefs point into the design but keep their own required fields | K | §3.8 (via §3.2 and journal template) |
| P3.V8 | One round each; a second only on owner's words | K | verticals README; §3.8.2 says "reviewed ... once" by reference |
| P3.V9 | Technical re-read of what changed before the design is committed | K | §3.8.2 |
| P3.V10 | Joint review against neighbours; seams only; no cap; picks to conventions.md | K/R | §3.8.2; detail → verticals README |
| P3.V11 | Accepted mock-up committed beside design, HTML only, demo data, never without it | K | §3.8.3 |
| P3.V12 | Screen slice names its boards | K | §3.2.4, §3.8.4 |
| P3.V13 | STATEMENT_SNIFF_EXEMPT by exact path after by-eye check, journal record, never folder/pattern, privacy scan still runs [P] | K | §3.8.3 (short), GATES (privacy section) |
| P3.V14 | Board check: implementer opens boards, verifier renders and compares; what counts as a finding and class | K/R | §3.8.4; the finding list stays in verifier.md (it is the verifier's checklist) |

#### §3 Review budget, models, risk classes

| ID | Rule | Disp. | Where |
|---|---|---|---|
| P3.B1 | One table decides reviews, weighted by what the code does | K | §3.5 table |
| P3.B2 | Finding classes (a)-(e) | K | §3.5.1 |
| P3.B3 | Outcome exact, cause best effort; generic cause text; wrong cause fixed or dropped, never a further round | K | §3.5.1 (short); IMP-0078 holds the detail |
| P3.B4 | Best-effort write mode is told to the user | M | §3.1 "refuse first" + IMP-0078 (a best-effort mode exists only as an accommodation) |
| P3.B5 | Table rows Full ×4, Light ×4 | K | §3.5 table (Light rows merged into one; their differences in items 4) |
| P3.B6 | Brief names kind and weight in one line | K | §3.2.2 |
| P3.B7 | First High outside product code → offer "accept as stated limit" | K | §3.5.4 |
| P3.B8 | Mixed-kind slice takes each part's row | K | §3.5.5 |
| P3.B9 | Fresh round on Full after any product fix | K | §3.5 table |
| P3.B10 | Light: tests, structure checks, one round; stop rule (1)-(3) | K | §3.5.4 |
| P3.B11 | One architecture read per vertical replaces area review every 5-8 slices | M | §4.4 (broad review) + tech-reviewer's design review |
| P3.B12 | Weight by the table strictly; re-weight a vertical's plan before its first slice | K | §3.5 intro |
| P3.B13 | Light slices verified in batches of ≤ 5 | K | §3.7.3 |
| P3.B14 | Structure checks strict on every weight [P] | K | §3.5.5 |
| P3.B15 | Safety core unchanged [P] | K | §3.5.5 |
| P3.F1 | Formal models check durability only; design → code after simplification, review, small tier, fidelity review; long runs beside the slice | K | §3.9 |
| P3.R1 | Risk-class table High/Medium/Low with ceremony per class | M | weight (Full/Light) in §3.5; verifier's attack minimums keep High/Medium wording in verifier.md, mapped Full→High, Light product→Medium, rest→Low |
| P3.R2 | Verifier may raise class, never lower | K | §4.2 |
| P3.R3 | "UI smoke session if UI touched" | **D** | dropped-for-owner #3 |
| P3.R4 | Lanes 2026-10-24: full / specialist / light lane | **D** | dropped-for-owner #4 (word now means parallel branches; replaced by weight) |
| P3.R5 | Specialist red team once per area unless meaning changes or new input | K | §4.3 |
| P3.R6 | Light lane user docs at milestone end | M | §7.5 (docs per vertical, IMP-0122, already superseded it) |
| P3.C1 | Ceilings only the owner raises: 30 s T0, per-change process cost | K | §6.7; rubric keeps them |

#### §4 Agents and reviews

| ID | Rule | Disp. | Where |
|---|---|---|---|
| P4.1 | All agent runs local; CI deterministic only; no paid CI AI | K | §4.1 |
| P4.2 | Role table (implementer, design reviewer, tech reviewer, verifier: what each sees) | R | each agent's own definition file (already states it); §4.2 keeps the verifier's "never the implementer's reasoning" |
| P4.3 | Verifier tries to break; reviews tests against spec; executable evidence; High disagreement → owner | K | §4.2 |
| P4.4 | Red team cadences; High definition for red teams (bytes, false "saved/undone/unchanged") [P] | K | §4.3; High definition = class (a) in §3.5.1 |
| P4.5 | Finance red team once per area; security once per area and new input; UX before parity | K | §4.3 |
| P4.6 | Architecture read per vertical; area review before parity | M | §4.4 broad review; tech review per vertical |
| P4.7 | Drift auditor weekly | **D** | dropped-for-owner #5 |
| P4.8 | Seeded-defect plants at G1, G2, after M8, M11 (≥ 20, ≥ 4 classes, half in product code at G1) | K, reworded | §4.4 "at a gate (G2, release)" — old milestone names M8/M11 retired since S0275 |
| P4.9 | No red team attacks the gates | K | §4.3 |
| P4.10 | One implementer on the product critical path; design/model work beside it; worktrees allowed, check core.hooksPath | M | §10.3 (lanes in parallel, IMP-0120, superseded "one implementer"); hooksPath check kept [P] |
| P4.11 | Review altitudes (1)-(4) | M | §4.2 (slice), §3.8 (vertical), §4.4 (broad, replaces lens and whole-system reviews) |
| P4.12 | Cap rule: at most 15 ranked; never drops a High; Overflow list | K, reworded | §4.5 (default is now "every finding", owner 2026-12-09; a prompt may cap) |
| P4.13 | Lens reviews at G1, G2, after M8, M11; whole-system at M11 | M | §4.4 broad review at each milestone exit |
| P4.14 | Spot audits by fresh context at gates, with seeded-defect catch rate | M | §4.4 (the agreement reviewer and seeded plants at a gate) |
| P4.15 | Altitude 2-4 findings triaged: integrity/security/wrong-number → slices at once | K | §4.4 |
| P4.16 | UI testing: Playwright Chromium + WebKit backbone | G | GATES T1; ENGINEERING keeps test design |
| P4.17 | Exploratory agent sessions with charters → Playwright tests | **D** | dropped-for-owner #6 |
| P4.18 | Sessions use isolated backend, demo workspace, LLM stub, never owner's browser profile or real ledgers [P] | K | §8.1 |
| P4.19 | Packaged macOS UI cannot be driven: smoke test, sidecar, API, WebKit, dogfooding | G | GATES (T2 packaged) / ARCHITECTURE §5 |

#### §5 What reaches the owner

| ID | Rule | Disp. | Where |
|---|---|---|---|
| P5.1 | Rubric is one file, included by reference | K | §5.1 |
| P5.2 | Escalation file with options, plain recommendation, `blocks:` | K | §5.3 |
| P5.3 | Mark Cheapest, Cleanest, one Recommended by judgement with one-line why | K | §5.3 (also user CLAUDE.md) |
| P5.4 | Cheapest first; recommended mechanism's review history | K | §5.3 |
| P5.5 | Never recommend a new slice for a forbiddable setup without offering the policy | K | §5.3, §3.1 |
| P5.6 | Orient before any question; "keep ADR-nnnn" first; other options name the amendment and every capability cut | K | §5.2 (capability-cut clause → escalate skill) |
| P5.7 | Blocked slice parks; continue | K | §5.4 |
| P5.8 | Rubric questions at once; confirmations batched daily | K | §5.4 |
| P5.9 | Verifier judges whether an ADR covers a change | K | verifier.md (unchanged) |
| P5.10 | Milestone moves by rule, exact citation form, row stays open; parking etc. need a decision | K | §5.7 (exact form kept: `test_check_deferrals` reads it) |
| P5.11 | Approvals in session, recorded verbatim with date and commit; missing quote is a verifier finding | K | §5.5 |
| P5.12 | Owner-reported bugs: diagnosis first | K | §5.6 |

#### §6 Gates

| ID | Rule | Disp. | Where |
|---|---|---|---|
| P6.1 | T0 pre-commit contents, ≤ 30 s | K/G | §6.2; contents in GATES |
| P6.2 | T0 pre-push contents (push gate, git env cleared, staged/privacy over range, deferrals, meta-tests, invariants, capability, generated, write corpus, workflows parse, oracle tests, format/lint/types/tests, xdist, run proof) [P] | G | GATES "Full" |
| P6.3 | Whole-tree privacy and staged scan on every push [P] | K, **narrowed (N-OQ6-1)** | GATES: full mode and when scanners/lists changed; range scan on every push unchanged |
| P6.4 | Each git hook pinned byte for byte with its shape rules | **D (owner approved OQ-6 B)** | shape rules kept (GATES); byte copies dropped — dropped-for-owner #7 (already approved; listed for the record) |
| P6.5 | Two modes, mid-slice set; whole-tree checks run at next full push | G | GATES modes |
| P6.6 | Docs mode, green record, PACKAGE_READS, ROOT_DOCS, base never remote tip | G | GATES modes |
| P6.7 | Full and docs modes hold a heavy slot [P] | G | GATES heavy slot; rule in §8.5 |
| P6.8 | Hang detector 8×/5/60 s/3; size-dependent; report times; slowness never fails | K | §6.3 (exact phrase kept for `test_gate_timer`), details GATES |
| P6.9 | Stop hook backstop 1500 s < 1800 s; fails when hooksPath wrong; cached on passed tree [P] | G | GATES |
| P6.10 | T1 contents | G | GATES |
| P6.11 | T1 started by hand before release, on demand, after each landing | **replaced** | §6.4-6.5 (N-CI) |
| P6.12 | T2 contents; weekly mutation testing and UI tour before promotions | M | GATES T2 (mutation now nightly, OQ-5; UI tour → see #6) |
| P6.13 | T-local on copies outside the repo; counts only [P] | K/G | §8.1; GATES T-local |
| P6.14 | Gates arrive with the code; built/not built/parked lists | G | GATES "Built, not built, parked" |
| P6.15 | Install hooks once per clone [P] | K | §6.1 |
| P6.16 | Safety outranks every number [P] | K | §6.7 |
| P6.17 | Escalate a user-facing absolute miss with numbers | M | rubric ("a broken user-facing absolute" is always the owner's) |
| P6.18 | Thresholds catch accidents (> 20% regressions); hang detector relative | K | §6.7, §6.3 |
| P6.19 | No per-test timeouts; kept hang guards; stated limit | G | GATES |
| P6.20 | Only absolutes: 1 s / 5 s per write (ADR-0008) | K | §6.7 (by ADR reference) |
| P6.21 | Raising a threshold is agent-approved with a reason, except owner ceilings | K | §6.7 |
| P6.22 | Size thresholds report only; structural checks fail CI; no transitional allowlist | K | §6.7 |

#### §7 Docs

| ID | Rule | Disp. | Where |
|---|---|---|---|
| P7.0 | Generate it, test it, or keep it to the why | K | §7.1 |
| P7.1 | Generated references; CI regenerates and fails on diff | K | §7.1 |
| P7.2 | Tested user-doc examples; screenshots from Playwright | K, marked not built | §7.1; GATES "not built" |
| P7.3 | Symbol references checked | K, marked not built | §7.1; GATES "not built" |
| P7.4 | Doc impact in brief; diagram updated with its flow; diagram never adds | K | §7.2 |
| P7.5 | ADRs append-only | K | §7.4 |
| P7.6 | User docs per vertical; docs-structure pass first; safety note in its slice | K | §7.5 |
| P7.7 | Project memory lookup order; tags; capability check refuses built without real tagged test | K | §7.6 (label "Project memory" kept: generated capabilities.md header cites it) |
| N-7a | Current-state docs state the current state; CLAUDE.md is pointers | N | §7.3 (docs diet, IMP-0138) |

#### §8 Tests, goldens, privacy, machine

| ID | Rule | Disp. | Where |
|---|---|---|---|
| P8.1 | Oracles before opinions | K | §8.4 |
| P8.2 | Pyramid; mutation testing weekly | M | ENGINEERING (test design); mutation → nightly (§6.4) |
| P8.3 | Changing expected output: justification, side-by-side verdict, finding ID | K | §8.4 (finding-ID clause → verifier.md, which already checks the justification) |
| P8.4 | Privacy scan scope [P] | K/G | §8.3; scope in GATES |
| P8.5 | Staged-file guard scope; MANIFEST only by owner; guards refuse agent writes [P] | K/G | §8.3; GATES |
| P8.6 | Real exports only anonymized and owner-reviewed [P] | M | §8.3 (own clause) + rubric |
| P8.7 | Scan rules frozen; each FP workaround a journal line [P] | K, reworded | §8.3 "a scan rule changes only with the owner"; the run-id allowance is the owner's change (OQ-6 (3)) |
| P8.8 | Security repros stay private until fixed; neutral regression test on next | K | §8.7 |
| P8.9 | Load rule: load < 12 and free memory ≥ 30%, two readings [P] | K | §8.5 |
| P8.10 | Heavy runs through heavy_gate.py; two slots; `-n auto`; guard refuses bare heavy command; background long runs; `--max-wait 540`; rerun if started outside rule; tell orchestrator past 30 min; check `ps` for strays [P] | K, shortened | §8.5 (core); mechanics in `heavy_gate.py --help` and implementer.md's one-liner — **the "30 min → tell the orchestrator" and "check ps for stray workers" clauses go to implementer.md and verifier.md** |
| P8.11 | Bounded waits, no leftovers; orchestrator lists and stops its own processes at wind-down and records them in the handover [P] | K | §8.6 (orchestrator wind-down clause → slice skill / orchestrator checklist) |
| P8.12 | INV-24: never read live data, never write legacy or 0.2.x worktree, never `git clean -x/-X` [P] | K | §8.1 |
| P8.13 | settings.json and guard hooks refuse those acts; 0.2 worktree and config.worktree guarded [P] | K/R | §11 (pointer to guards.py); stated in guards.py |
| P8.14 | Agents from the main session never write in the 0.2 worktree; maintenance in an owner-opened session [P] | K | §8.1 (the "never write" covers it); the owner-opened-session note → CLAUDE.md root |
| P8.15 | Heredoc parsing limits | R | guards.py stated limits (already there) |
| P8.16 | Owner's running app: never stop/start/call; ask [P] | K | §8.2 |
| P8.17 | Tests on copies, isolated dirs, ports; test git reaches only its own repo [P] | K | §8.1 |
| P8.18 | Lane branch merges next at/after S0229 before its next push | H | satisfied by every lane since; history (journal S0229) |
| P8.19 | Real-ledger copies only in T-local, env-var folder, counts and IDs only [P] | K | §8.1 |

#### §9 Reflection

| ID | Rule | Disp. | Where |
|---|---|---|---|
| P9.1 | Every escape becomes a gate; same class must not escape twice | K | §9.1 |
| P9.2 | Gates' self-defence frozen; new check script only after a real escape; enforcement due to an invariant is not self-defence [P] | K | §9.4 |
| P9.3 | Retro line per slice + daily-batch line; check catch/FP counts; committed-tree counts | K | §9.2 |
| P9.4 | Periodic reflection about every 5 slices and at milestone boundaries, metrics list | **replaced** | §9.3 at each weekly lane merge and milestone exit, via `retro_tally.py` (OQ-4 B) |
| P9.5 | At G1 each check lists catches and FPs since M1a | H | done at G1 (journal S0165, reflection 2026-12-02) |
| P9.6 | Cost against reward table each reflection; cut offers; data guards and safety core never offered [P] | K | §9.3 |
| P9.7 | No new process rules until 2027-01-14 | **D** | dropped-for-owner #8 (owner's option C words; see options) |
| P9.8 | Guardrails: tightening agent-approved; loosening owner; invariants owner; reverting is loosening | K | §9.4 |
| P9.9 | Preventive gates judged by seeded-defect catch rate | M | §4.4 (seeded plants at gates) |
| P9.10 | Check scripts have meta-tests | M | GATES (meta-tests run in full mode); ENGINEERING |
| P9.11 | Flaky quarantine ≤ 7 days with row; nothing enforces date; lane batch slice does | K | §9.5 |
| P9.12 | Pass-on-rerun named at first sighting with load; second sighting is a fault | K | §9.5 |
| P9.13 | Fault outside slice code quarantined, fixed in one lane batch slice before 7 days | K | §9.5 |
| P9.14 | INV-tagged and integrity-core tests never quarantined [P] | K | §9.5 |
| P9.15 | Records: IMP entry + edit here in one change; invariant/rubric changes and pilot result are ADRs | K | §9.6 (pilot result is history, ADR-0057) |

#### §10 Branches, releases

| ID | Rule | Disp. | Where |
|---|---|---|---|
| P10.1 | next holds v0.4 from an empty tree; main legacy; tag legacy-final; read-only legacy worktree is the oracle (copies) | K/H | §10.1; "from an empty tree" and the tag are history (ADR-0045) |
| P10.2 | Commits direct, agents push; no PRs, no agent account, no CODEOWNERS | K | §10.1, §3.6.3 |
| P10.3 | Temporary first-push gate (`finzytrack.allowPush`, only owner sets) [P] | K, reworded | §10.2 (it is a standing per-clone switch, still in `.githooks/pre-push`) |
| P10.4 | Guard refuses force, delete, tag, mirror and main pushes [P] | K | §10.1 + guards.py |
| P10.5 | Clearing writes: test copies until promoted; one-line yes quoted; owner's use clears; git never a product rule; write-safety core unchanged [P] | K | §10.5 ("git never required" stays in ADR-0072's amendment) |
| P10.6 | G1 uses measurable criteria | H | G1 passed 2026-11-28 (ADR on G1) |
| P10.7 | Release = merge next to main when ADR-0043 gate holds; docs from `v0.4` | K | §10.6 |
| N-10a | Weekly lane merge, at-once merges for shared test fixes and kernel changes | N | §10.4 (B; R-26/D-13 additions are agent tightenings, flagged in README) |

#### §11 Limits

| ID | Rule | Disp. | Where |
|---|---|---|---|
| P11.1 | Agents checking agents share blind spots | K | §11 |
| P11.2 | Setup cost front-loaded; flaky e2e main threat | H | history (true in October; no rule) |
| P11.3 | Guards are a safety net; parser limits (sh -c, eval, heredoc, `(cd`, lone `&`) [P] | K/R | §11 + guards.py stated limits (already listed there) |
| P11.4 | OS sandbox off; what stays (deny rules, guards, INV-24) [P] | K | §11 |
| P11.5 | `git config --remove-section core` and deleting a parent folder not refused; BL-0155 parked [P] | R | guards.py stated limits (lines 33-66 already hold them) |
| P11.6 | macOS crash dialog from the parser test; owner clicks OK | K | §11 |

#### New rules (N)

| ID | Rule | Source | Where |
|---|---|---|---|
| N-CI1 | CI nightly on next and lanes with new commits, deep profiles and mutation run included | B, OQ-5 C | §6.4 |
| N-CI2 | Full run before each lane merge, at milestone exits, before release, and at once on named triggers | B | §6.5 |
| N-CI3 | Red run = next session's first item; no merge or exit on red | B | §6.6 |
| N-B1 | Batch small low-risk items into one slice | B | §3.7.1 |
| N-B2 | Weekly lane merge | B | §10.4 |
| N-B3 | Docs diet: current-state docs state current state | B | §7.3 |
| N-R1 | Reflection at each weekly lane merge and milestone exit via retro_tally.py | OQ-4 B | §9.3 |
| N-R2 | Broad review every 4 weeks and at each milestone exit | owner, 2026-12-18 | §4.4 |
| N-P1 | Whole-tree privacy pass only in full mode or when scanners changed | OQ-6 B (1) | GATES |
| N-P2 | GitHub run ids not read as account numbers | OQ-6 B (3) | GATES |
| N-S1 | Size budget for PROCESS.md (20 KB) and one-in-one-out | rewrite | preamble (owner question 3) |

### Root CLAUDE.md

| ID | Rule | Disp. | Where |
|---|---|---|---|
| C1 | Pointers: README, PROCESS, INVARIANTS, ENGINEERING, ARCHITECTURE, roadmap, capabilities, decisions | K | unchanged |
| C2 | Work in slices with `slice`; begin with `orient`; owner questions via `escalate` | K | unchanged |
| C3 | Install hooks once per clone; never skip them [P] | K | unchanged; §6.1 |
| C4 | Scripts in three places by reach | K | unchanged |
| C5 | Never: live data; running app; legacy and 0.2 worktree; `git clean -x/-X`; real data/secrets/home paths; force-push, delete remote, push main [P] | K | unchanged; §8, §10 |
| C6 | Agents push next after each landed slice | K | unchanged ("next or the lane branch") |
| C7 | Owner-reported bugs: diagnosis first | K | unchanged |

### implementer.md

| ID | Rule | Disp. | Where |
|---|---|---|---|
| I1 | disallowedTools: Agent, Task, SendMessage [P] | K | frontmatter unchanged (`test_claude_hooks` reads it) |
| I2 | Read PROCESS first, §3 before each slice | K | unchanged |
| I3 | Start with orient; brief; inbox on rubric hit | K | unchanged; add "the policy question first (§3.1)" |
| I4 | INVARIANTS always, ENGINEERING by default | K | unchanged |
| I5 | Use the given slice ID; rows from branch block | K | unchanged |
| I6 | Tests first, fail on base | K | pointer |
| I7 | Run old code as old code (PYTHONPATH, record import path) | K | shortened to pointer + the one command (§3.3) |
| I8 | Never: live data, legacy worktree, running app, `git clean -x`, skip hooks; legacy only through launch_legacy.py [P] | K | unchanged |
| I9 | INV-23 nothing private | K | unchanged |
| I10 | Load rule and heavy gate paragraph (2.1 KB, duplicated in three files) [P] | K, **shortened** | 3 lines: the rule, `heavy_gate.py run`/`load`, rerun if outside, 30 min → tell orchestrator, check `ps` for strays |
| I11 | Bounded waits, no leftovers [P] | K | 2 lines, pointer to §8.6 |
| I12 | Build screens to boards (with owner quotes) | K, quotes removed | 2 lines, pointer to §3.8.4 |
| I13 | TODO cites backlog; decisions logged; docs same slice | K | unchanged |
| I14 | Commit and push mechanics: hand-off/lands, `Gate: mid-slice` trailer shape (no blank line before attribution), stage by path, no `git add -A`, no stash, no force-push or main | K | unchanged (the trailer-shape detail is implementer-specific and load-bearing) |
| I15 | Working style (critical, no appeasement, verify edits, report faithfully, plain finance) | K | unchanged |
| I16 | When the design is wrong: stop, evidence, superseding ADR | K | unchanged (drop "review:20 §5a" pointer: history) |
| I17 | High disagreement → owner | K | unchanged |
| I18 | Hand-off section contents | K | pointer to §3.4.2 |
| I19 | Gates reported from committed HEAD, check list | K | unchanged (the command list is load-bearing) |
| I20 | Never start the verifier; report the range; retro | K | unchanged |

### verifier.md

| ID | Rule | Disp. | Where |
|---|---|---|---|
| V1 | Sees diff, brief, vertical design, INVARIANTS, ENGINEERING, cited ADRs, neighbourhood; never implementer reasoning | K | unchanged |
| V2 | Break the change; zoom-out questions | K | unchanged |
| V3 | Findings executable; repro | K | unchanged |
| V4 | Run old code as old code | K | shortened like I7 |
| V5 | Cite INV/EP/ADR/CAP/SPEC/BUG | K | unchanged |
| V6 | Severity H/M/L; may raise risk class | K | add the weight mapping (Full→High, Light product→Medium, else Low) |
| V7 | Classes (a)-(e) | K | unchanged |
| V8 | Tests against spec (EP-29) | K | unchanged |
| V9 | Doc check folded in | K | unchanged |
| V10 | Board check (finding list and classes) | K | quotes removed; finding list stays here |
| V11 | Golden changes judged side by side | K | unchanged |
| V12 | ADR coverage judged; rubric hit → "needs owner" | K | unchanged |
| V13 | Disputed High goes to owner | K | unchanged |
| V14 | Load rule paragraph [P] | K, shortened | as I10 |
| V15 | Bounded waits [P] | K | as I11 |
| V16 | Never live data, never running app, never push [P] | K | unchanged |
| V17 | Rigorous and blunt | K | unchanged |
| V18 | Report format incl. Overflow and Board check | K | Overflow wording follows §4.5 |

### slice SKILL.md

| ID | Rule | Disp. | Where |
|---|---|---|---|
| K1 | "ID: next free S<nnnn> (look at journal/)" | **fix (stale)** | contradicts IMP-0129: "the orchestrator assigns the ID from the branch's block" |
| K2 | Batching | K | pointer §3.7 |
| K3 | Orient | K | unchanged |
| K4 | Brief: risk class, lane, review row, two questions, Neighbours, vertical design first | K | "the policy question first (§3.1)"; drop "lane" (old sense) |
| K5 | Tests first; base SHA recorded | K | unchanged |
| K6 | Gates list incl. frontend gates when contracts change | K | unchanged |
| K7 | Load rule with a hand-written sysctl loop and no free-memory check [P] | **fix (stale)** | contradicts IMP-0113/IMP-0130: replace with `heavy_gate.py load --max-wait 540` and `heavy_gate.py run` |
| K8 | Hand-off section | K | pointer §3.4.2 |
| K9 | Verify; finding dispositions; options note order | K | pointer §3.5 |
| K10 | Docs: regenerate, capability row, ADRs, user docs "(light lane: at milestone end)" | K | drop the stale light-lane clause (IMP-0122) |
| K11 | Retired-terms `--source` run when adding terms | K | unchanged |
| K12 | Land: commit, push | K | add "lane branch" |
| K13 | Retro line | K | unchanged |
| N-K1 | Orchestrator's landing checklist: CI trigger check (§6.5), weekly merge day (§10.4), reflection at merge (§9.3), wind-down process list (P8.11) | N | new short "Orchestrator" section in the skill |

### Count (computed from the rows above)

| Source (old rules) | Kept (reworded, or moved to GATES / a named doc) | Merged (incl. 2 replaced by a new rule) | Dropped, owner approval | History | Stale, fixed | New |
|---|---|---|---|---|---|---|
| PROCESS.md (195) | 164 | 18 | 8 | 5 | – | 13 |
| root CLAUDE.md (7) | 7 | – | – | – | – | – |
| implementer.md (20) | 20 | – | – | – | – | – |
| verifier.md (18) | 18 | – | – | – | – | – |
| slice SKILL.md (13) | 11 | – | – | – | 2 | 1 |
| **All (253)** | **220** | **18** | **8** | **5** | **2** | **14** |

No protected [P] rule is dropped. Two [P] rules change in substance, both on the owner's own decisions of 2026-12-18: P6.3 (whole-tree privacy pass narrowed, OQ-6 B) and P6.4 (byte pins dropped, shape rules kept, OQ-6 B). P3.7.9 (CI after every landing) is replaced by N-CI1..3 (option B); its integrity clause (P3.7.10) is kept word for word in meaning.

## 2. The rules dropped, approved by the owner (2026-12-18)


| # | Rule today | Why drop | Evidence | ADR touched |
|---|---|---|---|---|
| 1 | §1 non-goals ("no exhaustive upfront requirements; no heavyweight traceability matrices") | A non-goal is not a rule; nothing reads or applies it. | – | none |
| 2 | §3 step 7: CI on every landed slice and integration merge, a red fixed before the next landing (IMP-0111) | **Your option B.** Replaced by nightly CI plus a run before each lane merge, at milestone exits and on named risky landings (§6.4-6.6). Kept unchanged: the red is fixed before any other landing on that branch, and safety, INV-tagged and write-path tests are never deferred. What changes: a Windows or Linux break is found up to a day later, not within the hour. | CI is 29-45 min a run; 11 of the last 29 runs were red, every opened red a harness or portability problem, none a product defect (D-17); 24-78 landings a week. | ADR-0060 amendment (its decision 1 says "no workflow runs ... on a schedule") |
| 3 | §3 risk table: "UI smoke session if UI is touched" (High and Medium rows) | Never practised; the Playwright flows and the board check (IMP-0127) do the job. | 0 of 350 journals mention a smoke session. | none (PROCESS only) |
| 4 | §3: the full, specialist and light **lanes** of 2026-10-24 | The weight table (ADR-0072 d5) now routes every slice; "lane" means a parallel branch since IMP-0116/IMP-0120, so the old word confuses briefs (the journal template still asks "full / specialist / light"). Kept: the specialist red team's "once per area unless a number's meaning or a new input changes" (§4.3). | Template field vs IMP-0120 usage; S1013's brief writes "High / full", a value nothing reads. | ADR-0044 decision 1 (amendment) |
| 5 | §4: the drift auditor, weekly | Never run. Its job is covered by the generated-docs check, the retired-terms check and the broad review's agreement reviewer (§4.4). | 0 journals; no agent definition exists. | ADR-0045 lists it among local agents (descriptive; no change needed) |
| 6 | §4: exploratory agent UI sessions with charters (and the exploratory half of the weekly UI tour) | Never run. Kept: the isolation rule for any agent UI session (isolated backend, demo workspace, LLM stub, never your browser profile or real ledgers, §8.1); the scripted half becomes T2's full acceptance suite (planned). | 0 journals. | ADR-0044 "UI tour weekly" (amendment) |
| 7 | §6: each git hook pinned byte for byte (`scripts/tests/hook_pins/*.pinned`) | **Your OQ-6 B, already approved today; listed for the record.** The shape rules (every check wrapped in `run`, no `|| true`, no early `exit`) stay. | D-11: every hook edit is made twice; review sees the diff anyway. | none |
| 8 | §9: "No new process rules until 2027-01-14" (IMP-0107) | See question Q1 in `options.md`. Your words today: "I don't see a need to honor the freeze just for the sake of honoring it." Proposed replacement: a standing size budget and one-in-one-out rule for PROCESS.md (preamble). | The freeze blocked the CLAUDE.md size guard (D-6) and the reflection's revival (D-4) though the evidence asked for both. | ADR-0072 d5 (amendment) |

### Narrowed by your decisions of 2026-12-18 (approved; listed so nothing changes silently)

- **Whole-tree privacy and staged-file pass** (§6): from every push to full pushes and any push after the scanners or their lists changed. The range scan over everything a push adds still runs on every push (OQ-6 B (1)).
- **Privacy scan:** digits in a GitHub run URL or after `gh run view` are no longer read as an account number (OQ-6 B (3)).
- **Reflection:** from "about every 5 slices" to each weekly lane merge and each milestone exit, from `scripts/retro_tally.py` (OQ-4 B; the exact point is question Q3).
- **Mutation testing:** from "weekly" (never built) to a nightly mutmut run on the engine write path and backend finance domain; Stryker and the floor at M11 (OQ-5 C).

### Merged with a change of meaning worth a look

(S1017 verifier V-1: the owner's "Yes, I approve the process rewrite answers" of 2026-12-18 covered Q1-Q5, drops 1-8 and the two tightenings; this table was not shown. Only the rows marked approved are.)

(S1042, P2: the owner answered two rows on 2026-12-19, in session: the cap, "Drop it"; the risk classes, "Weight only" (IMPROVEMENTS.md IMP-0134 and IMP-0136, ADR-0044). The seeded plants are still pending; P2 keeps today's spot audits and plants, PROCESS.md §4.4.)

| Rule today | Becomes | Change |
|---|---|---|
| Lens reviews at G1, G2, after M8, M11; whole-system review at M11; spot audits at gates (ADR-0044) | The broad review (§4.4), with seeded plants at G2 and the release | Cadence: question Q2, approved (Q2 B). **The seeded plants: pending the owner (asked 2026-12-19).** M8/M11 are retired milestone names (S0275). |
| Cap: at most 15 ranked findings per review run, Overflow for the rest | Every reviewer reports every finding, ranked; a prompt may cap, Overflow for the rest | Your 2026-12-09 "no cap" words, extended from design reviews to all reviews (they are already practised that way: today's broad review reported 80). **Not approved: this row was not put to the owner on 2026-12-18; pending the owner (asked 2026-12-19). Until then the rule today stands.** |
| Risk classes High/Medium/Low with their own ceremony table | Weight (Full/Light) decides; the verifier keeps High ≥ 5 / Medium ≥ 3 attacks, mapped Full→High, Light product→Medium, rest→Low | One classification instead of three (class, old lane, weight). **Not approved: this row was not put to the owner on 2026-12-18; pending the owner (asked 2026-12-19). Until then the rule today stands.** |
| "One implementer on the product critical path" | Lanes in parallel, one writer per checkout (IMP-0120) | Already superseded in practice since 2026-12-12. |

### Retired as history (5): past events, kept in their ADR or journal

- The founding proposal and ADR-0001 pointer (preamble).
- "A lane branch merges `next` at or after S0229 before its next push" (every lane has since).
- "At G1, each process check lists its catches and false positives since M1a" (done at G1).
- "G1 uses measurable criteria" (G1 passed 2026-11-28).
- "The setup cost is front-loaded; flaky end-to-end tests are the main threat to speed" (an October observation).


Owner, 2026-12-18, in session: "Yes, I approve the process rewrite answers from your previous message." (drops 1-8 approved, with Q1-Q5 and both tightenings; `IMPROVEMENTS.md` IMP-0134).
