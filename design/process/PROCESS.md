# How Finzytrack is developed

Current rules; their reasons and the owner's words are in the cited ADR or IMP entry (`IMPROVEMENTS.md` is the change log). Section numbers are stable: code cites them. Tightenings are agent-approved, loosenings the owner's (§9.4). Under 20 KB: a new rule names the rule it replaces or the escape it fixes (IMP-0134).

## 1. Goals

Catch a defect in the change that introduces it. Agents decide, an independent agent verifies; the owner sets the invariants (`../INVARIANTS.md`) and answers high-stakes questions (§5). Docs and tests never drift (§7).

## 2. Where things live

`design/README.md`: folders, reading order, IDs. Project knowledge lives in `design/`, never only in memory or a chat. `review:<doc> §<n>` points into the owner's private archive: evidence, not instruction.

## 3. The slice loop

A slice is the smallest change delivering one verifiable behaviour, at most about two agent days (checklist: the `slice` skill).

### 3.1 The policy question first

**Before any mechanism is designed, the brief's first field answers:**
1. **Which real setup needs this mechanism, or proves this outcome, and can a policy forbid the rest?** Per mechanism and per reported outcome ("saved", "already saved", "unchanged"); an outcome inferred from bounded memory or a guess is a mechanism too (IMP-0065, EP-30).
2. **Has this mechanism or its family needed two or more fix rounds before?** Name the journals.
3. **What does a rule infer that the data does not state?** List each; act on stated facts only, flag the rest for the user (IMP-0148).

4. **Supported setups** (IMP-0157): the brief names the setups the slice supports (by default one GUI window per workspace, EP-34; a local sidecar that answers or stops); every reviewer prompt carries them, and a finding that needs a setup outside them is a stated limit or a row, never a High, unless it loses or falsifies ledger bytes in a supported setup.
5. **One mechanism per Full slice** (IMP-0158): a Full brief builds one mechanism (one write path, one stateful store, one guard); a second goes to its own slice. A stateful store or workflow is a statechart with a model-based test (EP-17) whose random sequences of user acts and server events (late, lost, refused answers) are checked against the brief's stated properties, before the red team runs.

When the setup is rare, the outcome inferred, an inference kept, or the family has that history, **the policy goes to the owner at the brief, before coding**, as an options note's first option (§5). At the first class (a) finding in a rare setup, offer the policy before any fix round (IMP-0071).

**Refuse first:** a setup that is neither the OS default nor one the OS promotes is refused before any effect, with a reason saying what to do; an accommodation (best-effort mode, retry, fallback, probe) only when a user asked or the owner names the setup common; built ones stay (IMP-0075). **One cap per input** (IMP-0146): every new input (a file the user picks, text from the window, a call from an AI app) gets one blunt cap in its first slice (a count, a size or a byte budget), refused before anything happens and stated as a limit.

### 3.2 Brief

The first section of `design/journal/<slice-id>.md` (template: `design/journal/README.md`). The orchestrator assigns the slice ID from the branch's ID block; rows the slice files take that block's next free number (IMP-0129).
1. Run `orient`; cite the ADRs, capability rows, invariants and specs.
2. Name the kind and weight (product code, or a tool: who runs it, how often): it picks §3.5's row.
3. A write-path brief names **the bytes it protects**; "none" means advisory, and "can a policy forbid it?" goes to the owner first (ADR-0068 D6).
4. A mechanism brief lists its **Neighbours**, each with its test (IMP-0100); a UI brief its keyboard-only flow (INV-33) and boards (§3.8).
5. Name each added dependency: exact-pinned, at least 14 days old, licence-checked, listed in the hand-off (IMP-0087).

### 3.3 Tests first

Acceptance and golden tests fail on the base commit (`@characterization`, `@regression-guard` exempt). Behaviour v0.3 has gets characterization tests against the legacy app first (`scripts/oracle/launch_legacy.py`, copies only). Run old code as old code (IMP-0128, agent files). Unknown UI shape: spike, then pin it.

### 3.4 Build

1. Follow `ENGINEERING.md`; record a deviation with its reason.
2. Write the journal's **Hand-off section** (ADR-0057): each accepting, tagging or refusing check with its must-not-pass test (EP-29); loosening mutants (`scripts/mutants.py`) on each check guarding ledger data, finance, real-data privacy or security (optional on tooling), each survivor a test or an "equivalent" reason, in a fix round only on changed lines (IMP-0096); a population claim's inventory, built by behaviour, with counts in and out; its oracle from the spec, not the code; a new regex timed at its cap by ratio (IMP-0148).
3. Report gates from the committed, clean HEAD as `<check> green at <sha>` (IMP-0099).
4. The implementer never starts an agent (hook `guard_agent.py` refuses it).

### 3.5 Verify: the review budget

The orchestrator starts the verifier (range, slice ID, brief only). Full rigour only for bytes, money or security: weight by the table strictly (a screen showing amounts the engine computes is Light); re-weight a vertical's plan before its first slice (ADR-0072 d5, IMP-0120).

| Weight | Kind | Reviews |
|---|---|---|
| Full | New write path or outcome; hardening one (its red team then only on an (a) finding) | verifier + data-safety red team; mutants |
| Full | Computes money: a new finance meaning or input | verifier + finance red team; mutants |
| Full | Security surface: network, authentication, secrets, a reader of untrusted content (injection, escapes, paths, data leaving the machine) | verifier + security red team; mutants |
| Light | Resource bounds of a local input (slow or memory-hungry shapes past or under its cap; IMP-0146) | verifier, one round: the cap holds; more is a stated limit and a row for that area's one security red team at hardening; High only if it could lose or corrupt data |
| Light | Other product code; one-off tools; tooling and gates; docs | verifier, one round |

A Full row gets a fresh round after any product-code fix that answers a High or a Medium; a round whose findings were all Low lands on the implementer's must-not-pass tests and gates, with no confirming round (IMP-0157); a Light one none, but tooling that changed a guard of real data or privacy does.

1. Classes (IMP-0069): (a) bytes or a false outcome, (b) a wrong number, (c) a gap in our checks, (d) docs or wording, (e) other. The outcome is exact, its cause best effort: a refusal's reason is (d), one generic honest text unless the owner asks more (IMP-0078).
2. Round 1: fix every High; a Medium is fixed or gets a row; a Low is fixed or dropped with a reason, never a row when (c)/(d); a test- or docs-only fix needs no new round (IMP-0075).
3. Full fresh round: fix only High and (a)/(b); the rest become rows, but Low (c)/(d) is fixed in tests or docs or dropped with a reason. Simplify before a second fix round (EP-30); one on the same mechanism needs the owner's options note offering to simplify or remove it, journalled before it (ADR-0068 D6; `check_fix_rounds.py`).
4. Light: a fix round only for a High or a false outcome; on tooling and docs that is a shape the check promises to refuse, a false statement, or a finding in a guard of real data or privacy; other missed shapes are stated limits (IMP-0066). A one-off tool's High is only harm to the owner's files or ledger content leaving the machine (IMP-0079). At the first High outside product code, offer "accept as a stated limit" first.
5. A slice with parts of several kinds takes each part's row. Structure checks stay strict at every weight (ADR-0072 d5). The safety core never lightens: the verifier on every slice, red teams and fresh rounds on Full rows, mutants on safety checks, the High exceptions of INV-01, INV-22, INV-32. **No write path is built happy-path-first** (IMP-0146): full rigour stays unchanged for anything that writes the ledger or computes money.

### 3.6 Land

1. Commit on the branch with the slice ID. The hand-off commit says "hand-off", rows `in-progress`; the commit after the verifier's PASS marks them done and says "lands".
2. Commits before the landing, and those landing no slice, carry the trailer `Gate: mid-slice` and are pushed when made; the landing commit never does (IMP-0081).
3. Land when every gate is green and no High is open; the journal records the verifier's head SHA. The landing's full gate runs as the pre-push hook at the lands commit (`.githooks/pre-push` with the push's refs, through `heavy_gate.py`), so its green record lets the push skip a second full run; verifiers rerun only the tests their attacks need (IMP-0157). On `next` (IMP-0159): the lands commit is pushed to its slice or merge branch from its own checkout, `ci.yml` runs there, and `next` moves to that same commit only when every job is green. Push after each landing without asking (ADR-0045).
4. Done: gates green, verifier signed off, each touched invariant has a test that fails if it breaks, deviations recorded, docs updated, every TODO cites a row.

### 3.7 Batching

1. Batch small low-risk items of one lane into one slice of up to a day (docs, records, test-only changes, Light tooling, Low findings). Never batch a loosening, a Full item, or a mechanism with two fix rounds behind it (IMP-0072, IMP-0135).
2. A vertical's slices that share code and weight merge into one of up to two days; Full never merges with Light.
3. Up to five Light product slices of one vertical are built in sequence, each with tests, gates, journal and hand-off, then verified in one round and landed together, before a Full slice starts in that checkout (IMP-0120).

### 3.8 Verticals and screens

1. Operations, then MCP, then the human UI, with the manual screens needed anyway; a vertical is done when the AI and the manual path both work (ADR-0073, IMP-0105).
2. One design pass per vertical before its code (ADR-0072 d4, IMP-0102): Parts A (the user's) and B (the build's), reviewed once, blind, by the design and technical reviewers, every finding ranked, the owner's picks quoted; then the joint review against neighbours and a re-read of the changes (IMP-0118, IMP-0124). Procedure: `design/specs/verticals/README.md`.
3. The accepted mock-up is committed beside its design, never without it (IMP-0122); a mock-up file the statement sniff refuses is exempted only by exact path after a by-eye check recorded in the journal, never by folder or pattern; the privacy scan still runs (IMP-0127).
4. Board check: a screen slice names its boards; the implementer builds to them; the verifier compares what the screen offers and how it is organised, not pixels; the design text wins over a board (IMP-0127).
5. A large GUI design outside a vertical codes nothing until the owner reviewed it rendered, the pick quoted (ADR-0071).

### 3.9 Formal models

Durability only (EP-19). A modelled design goes to code after a simplification pass, one review, the small tier and one fidelity review; later findings become tests or rows unless High data-safety; long runs go beside the slice (IMP-0045).

## 4. Reviews

1. Agents run locally in Claude Code; CI runs only deterministic gates.
2. Verifier: fresh context, never the implementer's reasoning; tries to break the change (at least 5 attacks on Full, 3 on Light product code); reviews each new test against the spec (EP-29); gives repros. Executable evidence beats argument; a disputed High goes to the owner. It may raise the weight, the only risk class, never lower it (IMP-0136).
3. Red teams per §3.5, scoped to the new part, a second run only after a High fix; a red team's High is ledger bytes lost, torn or overwritten, ours or another program's, or a false "saved", "undone" or "unchanged" (IMP-0049, IMP-0067). The finance red team also once per area; the security red team once per area and, per slice, only for changes touching §3.5's security surfaces; a local input's resource bounds get that area's one security red team at hardening (IMP-0146); the UX red team before a vertical's parity. No red team attacks the gates.
4. Broad review every 60 slices landed (each counted once, at its own lands commit, on any branch) or at a milestone exit, whichever first; orchestrator A runs it on `next` right after a lane merge and checks the count at each lane merge; a finding in a lane's area goes to that lane's backlog. One reviewer per area and an agreement reviewer; integrity, security and wrong-number findings become slices at once, the rest rows (IMP-0136, IMP-0150). Spot audits by a fresh context, with seeded-defect plants (≥ 20 in ≥ 4 classes), run at G2, after M8 and at M11 (ADR-0044).
5. Every reviewer reports every finding, ranked; a High is never dropped (IMP-0136).

## 5. Owner questions

1. `escalation-rubric.md` alone decides what is the owner's.
2. Run `orient` first; when an ADR decides it, the first option is "keep ADR-nnnn"; any other names the amendment and every capability it cuts (IMP-0094).
3. An escalation is `design/inbox/<id>.md`: options, a plain recommendation, a `blocks:` line. Mark **Cheapest**, **Cleanest** and one **Recommended** by judgement, with one line why (IMP-0114); cheapest first, with the recommended mechanism's review history; for a forbiddable setup the policy first (IMP-0071). Options notes are for (a)/(b) findings and policy questions (IMP-0075). The verifier judges whether an ADR covers a change.
4. A rubric question goes to the inbox before coding and its slice parks; other confirmations in a daily batch.
5. Approvals are given in session and recorded with the owner's words verbatim, the date and the commit; an owner's rule binds once the approval of its exact text is quoted.
6. Owner-reported bugs: diagnosis (cause, evidence, fix), agreement, edit.
7. A backlog row may move to its first consumer's milestone by citing exactly `moves with <ID> (IMP-0070)`; parking, deferring or removing a row needs a decision.

## 6. Gates and CI

What each tier runs, its modes and limits: `GATES.md`.
1. Install the hooks once per clone (`git config core.hooksPath .githooks`). Never skip or route around a hook or guard: a refusal stops that approach and is reported.
2. T0 runs on each commit (≤ 30 s) and push; a `Gate: mid-slice` HEAD gets the light set (§3.6).
3. Only a hang detector stops a check (GATES.md); slowness never does.
4. CI runs nightly on `next` and each lane with new commits, with deep write-path profiles and mutants (IMP-0137); until it runs (BL-1024), the orchestrator starts `ci.yml` on each landing and integration merge (IMP-0111).
5. The orchestrator also starts a full run before each lane merge, milestone exit and release, and at once after a landing that changes a workflow, packaging, the shell or sidecar build, a lockfile or OS-specific code, or fixes a CI red. Implementers never start runs.
6. **A red run is the next session's first item on that branch**, fixed before any other landing there. Only a costly non-safety test failing only on Linux or Windows may become a `fixme` with a row (ADR-0061; WebKit on Linux: IMP-0144, GATES.md). Safety, INV-tagged, integrity-core and write-path tests are never deferred. No merge or milestone exit on red.
7. Safety outranks every number: no target is met by weakening, skipping, sampling or deferring past its guarantee a safety check; an agent that cannot meet a user-facing absolute escalates with the measured numbers. Thresholds catch regressions against a baseline; the owner sets the absolutes (ADR-0008) and ceilings (30 s T0, per-change cost); raising another threshold is agent-approved with a reason. Structural checks fail CI, size thresholds report; no transitional allowlist.

## 7. Docs that cannot drift

1. **Generate it, test it, or keep it to the "why"** (INV-19): generated references are checked for diffs; user-doc snippets run in tests; specs cite code as `` `module.symbol` `` (the last two not built, GATES.md).
2. Each brief lists its doc impact; the verifier compares it with the diff. A changed flow updates its diagram in the same commit; a diagram never adds to the text (IMP-0047).
3. **Current-state documents state the current state;** slice IDs, rounds and dated quotes go in journals, ADRs and `IMPROVEMENTS.md`. A `CLAUDE.md` holds pointers and working rules (IMP-0138).
4. ADRs are append-only; a new decision supersedes explicitly.
5. User docs (`finzytrack-docs`, branch `v0.4`): one Light docs slice per vertical; a safety or behaviour note changes in the slice that changes it (IMP-0122).
6. **Project memory:** capability map ("did we do X?"), ADRs ("why?"), the journal ("when and how?"), then `git log`. A `built` row needs a real tagged test (GATES.md).

## 8. Real data, privacy and the machine

1. **INV-24:** never read the owner's live data folder, never write into the legacy or release/0.2.x worktree, never run `git clean -x/-X`. Real-ledger copies run only in T-local, outside the repo, printing counts and IDs only. Tests and agent UI sessions use copies, isolated dirs and ports, a demo workspace, the LLM stub and their own git, never the owner's browser profile or real ledgers.
2. The owner's running app: never stop, start or call it; ask the owner when it is in the way (ADR-0065).
3. **Privacy gate (INV-23):** nothing private enters the repo. The privacy scan and staged-file guard run on every commit and push. Only the owner adds `corpora/MANIFEST.tsv` rows (the guards refuse agent writes); real exports enter only anonymized, after the owner's review. A scan rule changes only with the owner; each false-positive workaround is a journal line.
4. Oracles before opinions: Beancount, `bean-query`, the legacy app on copies, hand-checked fixtures. A changed expected output needs a journal reason and the verifier's side-by-side verdict.
5. **Load rule:** start a test run or push only when the 1-minute load is below 0.85 per core (11.9 on 14 cores) and free memory at least 30%, read twice 30 s apart. Heavy runs only through `scripts/heavy_gate.py run -- <cmd>` (`-n auto`, three slots; a run gets at most half the cores, less what other runs and other work hold; the total at most the cores), other runs after `heavy_gate.py load --max-wait 540`. A run started outside the rule is rerun, never reported (IMP-0113, IMP-0145, IMP-0152).
6. Bounded waits (IMP-0131): wait on a PID or a completion notice, with a deadline; never a log-grep loop or a self-matching `pgrep`. Stop all you started before handing back, and say so.
7. Security repros against a released version stay private until a fix ships; `next` gets a neutral regression test.

## 9. Reflection and changing the process

1. Every escape becomes a gate: name the gate that should have caught it; the fix carries the prevention; a class never escapes twice.
2. A retro line per slice, plus at most one for the owner's daily batch, in the journal template's countable forms: each check that fired with its catches and false positives, counted on a committed tree (IMP-0073, IMP-0093, IMP-0098, IMP-0141).
3. Reflection at each weekly lane merge and milestone exit: `scripts/retro_tally.py`, then a cost-against-reward row per step, in `reflections/`. A step with no catch in its last 10 runs, or cost rising without catches, is offered to the owner to cut, cheapest first; never the data guards or the safety core (IMP-0103).
4. Guardrails: tightenings are agent-approved and logged; loosening, reverting a gate, narrowing the verifier, or changing an invariant or the rubric is the owner's. No hardening against deliberate bypass; a new check script only after a real escape or for an invariant's due enforcement (IMP-0045, IMP-0055).
5. Flaky tests: name a pass-on-rerun at first sighting, with the load; a second sighting is fixed or quarantined with a row, as is a fault outside the slice's code. A quarantine lasts at most 7 days; a lane's are fixed in one batch slice before the oldest runs out; INV-tagged and integrity-core tests are never quarantined (IMP-0095, IMP-0123).
6. A process change is an `IMPROVEMENTS.md` entry and the edit here, in one commit; invariant and rubric changes are ADRs.

## 10. Branches, lanes and releases

1. `next` holds v0.4; `main`, the legacy line, is pushed only by the owner. No pull requests; the guard hook refuses force, delete, tag, mirror and `main` pushes.
2. A clone pushes only after the owner sets `finzytrack.allowPush`; agents never set it.
3. Lanes run in parallel in separate checkouts, one writer each, within the load rule; check `core.hooksPath` in a new checkout (IMP-0120).
4. Weekly lane merge: each lane merges `next` in, verifies its pending batch, gets a green run (§6.5) and lands into `next`; in between it merges `next` at once for a shared test fix, a kernel change it builds on, or a change of these rules (IMP-0135).
5. Clearing writes: a mutator runs on test copies until the owner's quoted one-line yes promotes it; the owner's use then clears it; the write-safety core and its tests stay (ADR-0072 d3).
6. Release: merge `next` into `main` when ADR-0043's release gate holds.

## 11. Limits

Agents checking agents share blind spots; executable checks, the Beancount oracle, seeded defects and the owner's use reduce them. The guard hooks are a safety net, not a sandbox (the OS sandbox is off, IMP-0085): a command built to slip past them meets only INV-24 and `.claude/settings.json`'s deny rules; their gaps are stated in `.claude/hooks/guards.py`.
