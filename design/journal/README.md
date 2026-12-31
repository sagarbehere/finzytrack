# Slice journal

One file per slice: `<slice-id>.md`, where the slice ID is `S<nnnn>-<short-slug>` (e.g. `S0007-intent-table`). The commit messages of the slice carry its ID. Lookup order for "how did this change?": capability map → ADR → journal → `git log`.

Cite a CI run by its link (`github.com/<owner>/<repo>/actions/runs/<id>`) or as `gh run view <id>`, never by its bare number in prose: the privacy scan reads 11 digits as an account number (IMP-0153).

Template:

```
# S<nnnn>: <title>

## Brief
- Policy question (PROCESS.md §3.1; a brief that adds or hardens a mechanism, or reports a write outcome): per mechanism and per outcome ("saved", "already saved", "unchanged"), which real setup needs it and can a policy forbid the rest; an outcome inferred from bounded memory or a guess counts as a mechanism; has it or its family needed two or more fix rounds before (journal IDs)? Each place a rule infers something the data does not state (identity from content, what a browser shows, which line is a copy, which object a place belongs to), and what it acts on instead: stated facts only, the rest flagged for the user; keeping an inference goes to the owner as a policy question (IMP-0148). Or "none" with the reason
- Goal:
- Vertical design: <none | design/specs/verticals/<file>, sections this slice builds> (IMP-0102; the fields below stay, written out or pointing to a named section)
- Implements: ADR-…, spec …
- Capabilities: CAP-…
- Invariants touched: INV-…
- Kind and weight: product code (shipped) | a tool (who runs it, how often); Full | Light: picks the review row (PROCESS.md §3.5)
- Write path (PROCESS.md §3.2): the bytes it protects, or "none"
- Dependencies added: <none | package and exact version>
- Boards (a slice that builds or changes a screen; PROCESS.md §3.8): <the mock-up boards it implements>; keyboard-only flow (INV-33)
- Acceptance tests: <IDs, new or existing>
- Expected doc impact: <user docs, generated docs, ADRs>
- Neighbours (a brief that adds or changes a mechanism; PROCESS.md §3.2, IMP-0100): after an internal error / stale or racing / keyboard only: (1) every way in, (2) everything it shares (same text on other screens, the pool or loop each wait holds and whether a stop or switch waits for it, the scopes around it), (3) what must stay silent; each with its test
- Open questions: <none | inbox file>

## Decisions
- <decision> (agent | owner: "<verbatim quote>", date)

## Hand-off (PROCESS.md §3.4; ADR-0057)
(The verifier reads only the Brief, so this section does not steer its attacks; it is the implementer's own record.)
- Checks that accept, tag or refuse, each with its must-not-pass test: <check → test>
- Self-mutation (checks guarding ledger data, finance, real-data privacy or product security; optional on tooling): <survivors → test added, or why equivalent>
- Population (if the slice claims to cover a whole set): <inventory used, built by behaviour; counts in / out; the oracle written from the spec, never copied from the code (IMP-0148)>
- New regexes: <each timed at its input cap, by ratio against a plain input, in this slice (IMP-0148)>

## Verifier
(Summarise the report; do not transcribe it. One table row per finding; class (a) bytes or a false outcome, (b) a wrong number, (c) a gap in our own checks or tests, (d) docs or wording, (e) other (PROCESS.md §3.5; IMP-0069). A process change is described once, in `IMPROVEMENTS.md`, and the journal points to its IMP entry. ADR-0058. A disposition cell is at most two sentences: what was wrong, and the fix with its test name, or the row or reason; mechanism detail goes in the commit message, the docstring or the spec. Mutant runs: counts and survivors only (IMP-0098).)
- Round <n>, head <sha>: <verdict>. Attacks: <count and a few words>.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| <F1> | <High/Medium/Low> | <a-e> | <one line: what, and the fix, backlog ID or reason> |

## Decisions, fix round <n> / ## Hand-off, fix round <n>
(The heading form `scripts/check_fix_rounds.py` reads. Before the first section of fix round 2 or later, record the owner's options note, one option simplifying or removing the mechanism: `Options note: <inbox path or quote>`, or the question and answer quoted; `Options note: not needed: <reason>` only when the round fixes another mechanism (PROCESS.md §3.5 item 3; IMP-0148).)

## Golden changes
- <file>: <why the old expectation was wrong>; verifier verdict: …; finding ID: …

## Retro
(The template's line, plus at most one line for the owner's daily batch; IMP-0098. Counts come from runs on a committed tree, IMP-0093; a flake is named with its load at first sighting, IMP-0095. `scripts/retro_tally.py` reads this line: give each check both numbers, and the findings as one total; S1028, IMP-0141.)
- Build <n> min, fix <n> min, <n> verifier rounds, findings <n>H/<n>M/<n>L. Cheaper gate: <one sentence>. Process checks: <check> <n> catch / <n> false positive, for each one that fired (PROCESS.md §9; IMP-0073)
```
