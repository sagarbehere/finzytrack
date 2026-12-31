# The broad review of 2026-12-30

The first broad review under IMP-0150's cadence (PROCESS.md §4 item 4: every 60 slices landed on any branch, or at a milestone exit), run by orchestrator A right after S1069's lane merges, about 68 slices after G2's (`G2-broad-review.md`). Five reviewers in parallel, each blind to the others: A engine, B backend, C frontend, D tests and tooling, E agreement (the code read against the ADRs, specs, `IMPROVEMENTS.md` and backlog rows). Reviewed commit `bf6fd30d` (`next`, S1069 landed); lane heads newer than S1069's merge were out of scope. The orchestrator merged the five reports read-only, re-ran A-1's probe and spot-checked BL-1151, B-7, E-3, C-2 and A's Q1 at the same commit. The reports and the merge are in the owner's private archive (`review:broad-review-2026-12-30`, `merged.md`); this record keeps IDs, counts, themes, the plan, the owner's answers and each finding's disposition. Recorded by S1071.

## Counts

Counting rule as G2's: a finding with two classes counts under the more serious letter; overflow findings count; a merged finding takes its most severe source's severity and class.

| | High | Medium | Low | Total | (a) | (b) | (c) | (d) | (e) |
|---|---|---|---|---|---|---|---|---|---|
| A engine | 0 | 4 | 6 | 10 | 0 | 0 | 0 | 9 | 1 |
| B backend | 0 | 7 | 22 | 29 | 2 | 0 | 4 | 22 | 1 |
| C frontend | 0 | 5 | 9 | 14 | 0 | 0 | 1 | 11 | 2 |
| D tests and tooling (14 + 3 overflow) | 0 | 8 | 9 | 17 | 0 | 0 | 9 | 8 | 0 |
| E agreement | 0 | 3 | 11 | 14 | 0 | 0 | 3 | 6 | 5 |
| Raw total | 0 | 27 | 57 | 84 | 2 | 0 | 17 | 56 | 9 |
| **After merging (BR-1..BR-75)** | **0** | **26** | **49** | **75** | **2** | **0** | **15** | **49** | **9** |

9 source findings were folded into 8 merged ones (BR-1, BR-7, BR-8, BR-12, BR-23, BR-29, BR-30, BR-37). All five reports agree that the write contract (propose, `changes.apply`, `WorkspaceApplies.apply`: journal, backup, swap, read-back), the operations kernel as the one way in, money arithmetic (no float, exact sums, `negated()`), the "no sign or kind from an account's type or name" rule and the ADR record are sound, and that G2's done rows landed, except the partials named below (A-8, B-9, C-6, D-4, E-7). No finding is High; two are class (a) (BR-27, latent; BR-28, suspected), none (b).

## Themes (continuing G2's Θ1-Θ5)

| Theme | Findings | Rows | Size (agent days) | Lands before |
|---|---|---|---|---|
| Θ6 Engine: requests typed, one home per ledger concept | BR-9, BR-10, BR-37 (engine half), BR-38, BR-39, BR-40, BR-41 | Θ6a BL-1173 (with BL-1057), Θ6b BL-1174; BL-0620, BL-2004 widened; BR-41's `pads` half in S1070 | about 4.5 (4-5.5) | the next engine protocol step (TS5 by roadmap §5's order); the next `account_edit` slice; Import's `import.commit` (I7) |
| Θ7 Backend: one mechanism per session family and per cross-cutting reader | BR-11, BR-12, BR-15, BR-16, BR-42, BR-46, BR-48, BR-50, BR-51, BR-52, BR-54 | Θ7a BL-1175, Θ7b BL-1176, Θ7c BL-1177; BL-2516, BL-1151, BL-1133 widened; Import's halves for B | about 9 (8-11); A about 4.5, B about 2.5, BR-16 joint 2-3 | BL-1098 (Budgets drafts, a third family); I8 (`import.propose_commit`) and TS7 (BR-16); the email rules reader (BR-12) |
| Θ8 One definition per small concept | BR-17, BR-30, BR-37 (backend half), BR-43, BR-44, BR-45, BR-49, BR-53, BR-66 | BL-1038 and BL-1040 widened; the rest B's | about 3.5 (3-4.5); A about 2, B about 1.75 | BR-30 before BC14/BC15; BR-17's agreement test now |
| Θ9 The window draws what the server decides, round 2 | BR-18, BR-19, BR-20, BR-21, BR-22, BR-31, BR-55 to BR-60, BR-65 | Θ9a BL-1178 (OQ-1 C), Θ9b BL-1179, Θ9c BL-1180, Θ9d BL-1181; BL-1042, BL-1009, BL-1047 widened | about 10 (9-11.5) | Θ9a and Θ9b before the next draft slice after TS19a (TS19b, BL-1167); BR-19 before RC/UI4 and TS34; BR-21/BR-65 before the dashboards page reuses `PeriodControl`; BR-31 before K3a |
| Θ10 Tests and gates independent of the machine | BR-5, BR-23, BR-24, BR-25, BR-33, BR-34, BR-61, BR-62, BR-63 | Θ10a BL-1182 (OQ-3 C), Θ10b BL-1183 (OQ-2 C), BL-1184 to BL-1188; BL-1050, BL-1049, BL-1054 widened | about 8.5 (7-12) | BL-1182 before lane/investments' first merge into `next`; BR-5 with BR-22 (BL-1179) |

## The triage and the plan (G2's option B: each theme lands before the first slice that builds on it)

Triage by PROCESS.md §4 item 4: integrity, security and wrong-number findings become slices at once, the rest rows.

1. **Slices at once (about 1.5 agent days):** i-1, BR-8 (the pad fills off the shared prepare path; one pad reader, with BR-41's `pads` half), on `next`: **S1070**, in flight. i-2, BR-27 (`transfer_halves` exact at 30 digits), on `lane/import` (B). Judged and not taken as slices at once: BL-1151 (BR-29; no data at risk, a resource bound reachable by an AI app, which IMP-0146 sends to the area's red team; still first among the rows, due before U4), BR-28 (class (a), suspected; every figure stays right).
2. **Overdue rows and cheap guards (about 7 agent days), on `next` before new feature slices, in this order:** BR-3 (BL-1028), BR-1 (BL-1169), BR-4 (BL-1024's part brought forward), BR-2 (BL-1170), BR-29 (BL-1151), BR-7 (BL-1053), BR-6 (BL-1171), BR-26 (this slice, S1071; its check BL-1172).
3. **The lane merges:** the ready lane heads can merge before BR-29 and BR-12 touch their files.
4. **Themes (about 35.5 agent days):** on `next` after item 2, Θ9's draft half (Θ9a, Θ9b with BR-5) before TS19b; Θ6 before the next protocol step; Θ7's store half and BR-16's vocabulary (joint with B) before I8 (`import.propose_commit`) and TS7; the rest by "Lands before". Θ10 by OQ-2 and OQ-3; Θ8 beside the slices that touch each concept.
5. **The records batch (BL-1189, about 2.5) and B's dashboards rows (about 1.5).** Lows that are backlog only stay there.

Totals: about 48 agent days (41.5-60): A's about 40, B's about 8 (6.5-9.5).

## The owner's answers (2026-12-31, in session)

- **The triage plan:** "Yes": fix now BR-8 on `next` (S1070) and BR-27 on `lane/import` (B); the overdue rows and guards, about 7 agent days; Θ6-Θ10 each before the first slice that builds on it; B's share about 8 agent days.
- **OQ-1 "C"**: the owner first asked "What's the chance that we keep finding endless edge cases for A?"; the orchestrator answered that the cases can be generated at random by the server and replayed by the window, with the refusals only on the server; the owner then answered "C". So: the fold (what a pending edit does to a row) stays in the window and in the server, kept equal by **step sequences the server's tests generate at random and the window's tests replay**; the refusals live only on the server: the posting editor asks the server when the user presses Enter. BL-1178 (Θ9a); A-transactions B.2.3 notes it.
- **OQ-2 "C":** a fair machine share in `heavy_gate` (a run gets the cores the other runs leave; the busy limit a share of the cores, about 0.85 per core) and a pre-push that skips a part's suites when nothing it depends on changed since this checkout's last green run (screen ← contract ← server ← engine), with a test that the dependency list is complete; CI still runs everything. A loosening of a gate: IMP-0152; BL-1183.
- **OQ-3 "C":** shared builders for the three most-built test worlds (workspace, write services, mirror) and a check that the helper count can only fall, about 1.5 agent days; the rest of BL-1049 stays later. BL-1182.
- **OQ-4 "A":** no change to the privacy scan; the journal template says to cite a CI run by its link (IMP-0153; `design/journal/README.md`).
- **OQ-5 "B":** each branch's session keeps its own roadmap §1 row current in its slice commit; orchestrator A keeps the heading, `next`'s row and "Next actions"; a check fails when a row is more than 5 landed slices behind. This amends shared-layer §7.2's "only the integrator edits §1" (IMP-0154; the check BL-1172).
- Settled without a question (merged.md §4, checked against the ADRs and the rubric): an `open`'s `document…` key stays allowed (ADR-0031; A's Q1); one edit vocabulary for Import and Transactions is the orchestrators' call with an ADR, J-D4 setting the direction (BR-16); each session family keeps its codes, declared on `Family` (BR-11); session formats no released build wrote are dropped before v0.4 ships (BR-48); the macOS CI jobs and the deep profiles in `ci.yml` are tightenings (BR-2, BR-4); the capability checks land before BL-1055's batch (BR-6).

## For B (rows B files on its lanes; shared-layer §7.2, PROCESS.md §4 item 4)

- **BR-27 (i-2, slice now):** `domain/match.transfer_halves` uses unary minus, which rounds at 28 digits: `negated(line_a.amount)`, a 30-digit test, an AST rule in `check_money_dates.py` refusing unary minus on `.amount` in `app/domain` and `app/importing`, a `stopped` hook for the O(n²) loop. `lane/import`. S.
- **BR-7, Import's copy (BL-1053 widened on `next`):** `import.drafts.update` checks declared accounts by `reader.anchor_facts` per account (`importing/operations.py`); call `require_declared`. `lane/import`. S.
- **BR-11, Import's half (Θ7a, BL-1175 on `next`):** Import's mapping of the session `Outcome` union onto the declared `Family` codes, once BL-1175's `Family` lands. `lane/import`.
- **BR-15, Import's sites (Θ7b, BL-1176):** the seven `MIRROR_UNAVAILABLE {busy}` mappings in Import onto the one `Stopped`. `lane/import`.
- **BR-16, Import's fold (Θ7c, BL-1177, joint):** Import's `edits.py` onto the shared action and scope vocabulary, before I8 adds actions. `lane/import`.
- **BR-37, Import's fields:** Import's account-name, commodity, reason and date fields onto `ops/fields.py`'s types (BL-1040 widened). `lane/import`.
- **BR-42 (Θ7):** Import's second cursor codec (`urlsafe_b64decode` drops bad characters): `ops.paging` takes any generation token. `lane/import`. S.
- **BR-48, Import's half (Θ7a):** read only the current session format before v0.4 ships; older ones read as damaged. `lane/import`. S.
- **BR-54 (Θ7):** `importing/operations.py` (1,773 lines) split per operation group, shared models in `importing/wire.py`, after BR-11, BR-15 and BR-42. `lane/import`. M.
- **BR-43 (Θ8):** an `open`'s `currencies_json` has three readers: extend BL-1550 to `mirror/past.py`. `lane/import`. S.
- **BR-49 (Θ8):** the `h:` key's description follows two rules: one function in `domain/match` from the reader's stated mapping, with a vector test. `lane/import`. S-M.
- **BR-66 (Θ8):** debit/credit marker words differ between `domain/parse.py` and `sheet_rows.py`: one list in `domain/parse.py`. `lane/import`. S.
- **BR-67:** `importing/core/statement.py` persists `"agent"` for a balance an AI app stated: use the caller kind's vocabulary and add a `check_retired_terms.py` entry, **before I8 writes it anywhere durable**. `lane/import`. S.
- **BR-13:** the dashboards' check cache key (`catalog().version`, about 21.6 ms) costs as much as a small check: a generated catalog-version constant (stopgap: once per `Store`), with a call-count test. `lane/dashboards`. S-M.
- **BR-14:** a statement refused for memory is never cached: split `too_costly` into memory (settled, cached) and time (not); give `list` a whole-call bound and `stops_when_left`. `lane/dashboards`. S-M.
- **BR-28:** `sortBy` and `where` compare money across currencies by size alone: state it in the catalog entry (or refuse a mixed-currency comparison, that slice's brief to choose). `lane/dashboards`. S.
- **BR-30, the catalog half (Θ8):** reopen BL-2506's guard: the catalog's `Date` accepts `2026-02-30`; validate it by the one date rule (`domain/dates.py`), must-not-pass `2026-02-30`, before BC14/BC15 use dates. `lane/dashboards`. S. (The `day_before` half is A's, BL-1040.)
- **BR-36:** `dashboards.run` ends on "client left" only from the window's route: name it in BC6c's row (an abandoned agent run ends at its deadline, or MCP cancellation sets `left`). `lane/dashboards` (S2520 may already cover it). S.
- **BR-44, BR-45 (Θ8):** "plain decimal text" defined twice in `recipes/core/frames.py` (`is_amount`, `MAX_AMOUNT = 128`): `PLAIN_NOTATION` and the one digit cap; registry messages hard-code "60 seconds", "two dashboards", "64 MB", and the SQL child builds its own `QueryLimits()`: numbers from details, the parent's limits passed in argv. `lane/dashboards`. S and S-M.
- **BR-69, BR-74, BR-75 (records):** B-core's "pool (default 4)" line; a `Literal` on `RecipeProblem.code` (the sub-code rule itself is A's, BL-1189); B-core's operation table gives two output shapes for `dashboards.run`. `lane/dashboards`. S.
- **BR-47:** Import's modules with no product caller (the categorizer, the email core, `pair`/`transfer_halves`, the OFX flip) name their consuming row in their docstrings, in BL-1189's pass. `lane/import`. S.
- **BR-65:** the recipe `PRESETS` onto BL-1009's one period resolver, to agree with A. `lane/dashboards`. S.
- **BR-6:** B's capability rows for the import and dashboards operations (21 served operations in no row; `planned` rows naming served operations), so BL-1171's check can leave warning-only. Both lanes.
- **BR-26 / OQ-5 B:** B keeps its own roadmap §1 rows current in its slice commits (`lane/import`, `lane/dashboards`, `lane/investments`); on `next` at S1071 `lane/import`'s row stops at S1520 and `lane/investments`' row names S3001 in flight; S1071 left both untouched.
- **BR-1:** BL-1169 touches `tests/mirror/` and `tests/recipes/` (B's lane code, now on `next`): A claims them in COORDINATION.md first.
- **BR-12:** BL-2516 is re-filed to Platform on `next`; the port is A's; the rules and dashboards readers move onto it with B's agreement (claimed in COORDINATION.md), or B moves them on its lanes.

## Every finding's disposition

| ID | Sev | Class | Finding (short) | Disposition |
|---|---|---|---|---|
| BR-1 | M | c | Machine-dependent tests: no CPU-time guard; wall-clock and absolute bounds; SQL-child tests tuned to one SQLite | BL-1169 (now, ii), with BR-35 |
| BR-2 | M | c | No macOS job in CI | BL-1170 (now, ii; a tightening) |
| BR-3 | M | c | G2's BL-1028 still open after 12 days | Held: BL-1028, overdue, first of (ii) |
| BR-4 | M | c | The deep write-path profiles have not run in CI since 2026-11-28; Phase S's record still "Pending" | BL-1024 widened (the profiles and the meta-test now); `PhaseS-exit.md` corrected here (S1071) |
| BR-5 | M | c | The window's save flow tested against an invented sidecar that re-codes the server's rules | BL-1050 widened (Θ10), with BL-1179 |
| BR-6 | M | c | Capability rows and shared-layer's operation lists drift; G2's checks never built | BL-1171 (now, ii), split from BL-1055; B's rows: For B |
| BR-7 | M | c | INV-15's declared-account check still copied; Import has a third way; `propose_undo` states no exemption | Held: BL-1053, overdue, widened; Import's copy: For B |
| BR-8 | M | d | The pad fills run in every preview and fault on a check with `lineno:`; two pad readers | Slice now i-1: S1070 (in flight on `next`) |
| BR-9 | M | d | Mutator request shapes outside the generated protocol schema | BL-1173 (Θ6a), with BL-1057 |
| BR-10 | M | d | `account_edit` built typed metadata values a second time | BL-0620 widened (Θ6) |
| BR-11 | M | d | Session families map outcomes by hand; one store `FORMAT` for all families; the window's reach decided at call sites | BL-1175 (Θ7a); Import's mapping: For B |
| BR-12 | M | d | "Read a bounded regular file without following a link" six times; `.finzytrack` in four modules | Held: BL-2516, widened and re-filed to Platform (Θ7) |
| BR-13 | M | d | The dashboards' check cache key costs as much as a check | For B (`lane/dashboards`) |
| BR-14 | M | d | A statement refused for memory is never cached | For B (`lane/dashboards`) |
| BR-15 | M | d | Five `Stopped` types mapped by hand | BL-1176 (Θ7b); Import's sites: For B |
| BR-16 | M | d | Two edit languages for a staged draft's lines | BL-1177 (Θ7c, joint, an ADR); Import's fold: For B |
| BR-17 | M | d | Three ISO 4217 lists; BL-1038's interim test missing | Held: BL-1038, widened (the agreement test now; Θ8) |
| BR-18 | M | d | The draft's view re-implements the server's fold and refusals | BL-1178 (Θ9a, OQ-1 C) |
| BR-19 | M | d | `lane/accounts` copied the reconciled-gap sign flip; the check's day from two sources | Held: BL-1042, widened (Θ9) |
| BR-20 | M | d | The posting editor holds Beancount's and the engine's refusal rules | BL-1178 (Θ9a, OQ-1 C: server-only) |
| BR-21 | M | d | The period URL field parsed three ways | BL-1009 widened (Θ9) |
| BR-22 | M | d | One save, two hand-built outcome mechanisms joined by a watcher | BL-1179 (Θ9b) |
| BR-23 | M | d | Test worlds doubled since G2; BL-1054's third copy | BL-1182 (Θ10a, OQ-3 C); BL-1049 and BL-1054 widened |
| BR-24 | M | d | The pre-push gate's cost doubled; a fixed third of the cores; no per-package selection | BL-1183 (Θ10b, OQ-2 C) |
| BR-25 | M | d | CI shards hand-sized | BL-1184 (Θ10) |
| BR-26 | M | e | Roadmap §1 stale again; its ownership rule out of practice | Fixed here (S1071): §1 rewritten, §1.1's 2026-12-18 snapshot restored, shared-layer §7.2 amended (OQ-5 B); the check BL-1172 |
| BR-27 | L | a | `transfer_halves` rounds at 28 digits (latent) | Slice now i-2: For B (`lane/import`) |
| BR-28 | L | a | `sortBy`/`where` compare money across currencies by size (suspected) | For B (`lane/dashboards`), a stated limit |
| BR-29 | L | c | `query.sql` still prepares and runs user SQL in the sidecar | Held: BL-1151, widened, re-filed to Platform, first among rows, due before U4 |
| BR-30 | L | c | The catalog's `Date` accepts `2026-02-30`; `day_before` three times | `day_before`: BL-1040 widened (Θ8); the catalog half: For B (BL-2506) |
| BR-31 | L | c | `afterWrite`'s app-scope `config` branch refreshes nothing | BL-1181 (Θ9d, before K3a) |
| BR-32 | L | c | The privacy scan false-alarms on CI run numbers in prose | OQ-4 A: the journal template line here (S1071); IMP-0153 |
| BR-33 | L | c | 29 fixed `waitForTimeout`s in e2e | BL-1185 (Θ10) |
| BR-34 | L | c | Durable writers tested for power loss three ways | BL-1186 (Θ10) |
| BR-35 | L | c | The `mallopt` workaround only in the email harness | BL-1169 (folds into BR-1) |
| BR-36 | L | c | `dashboards.run` ends on "client left" only from the window | For B (BC6c's row) |
| BR-37 | L | d | Account-name, commodity, reason and date shapes and bounds disagree | Engine half: BL-2004 widened (Θ6); backend half: BL-1040 widened (Θ8); Import's fields: For B |
| BR-38 | L | d | A failed check's difference crosses the protocol as two numbers | BL-1173 (Θ6a) |
| BR-39 | L | d | `kernel.grammar.balance_assertion` is test-only and subtracts in the ambient context | BL-1174 (Θ6b) |
| BR-40 | L | d | "A plain number's Decimal" read in five places though BL-1034 is done | BL-1174 (Θ6b), or BL-1034's text amended there |
| BR-41 | L | d | Two `Place`s in `pads.py`; `history._TAG` copies `journal._TAG` | `pads`: S1070 (i-1); `history._TAG`: BL-1174 (Θ6b) |
| BR-42 | L | d | Import's second cursor codec | For B (Θ7) |
| BR-43 | L | d | An `open`'s `currencies_json` has three readers | For B (BL-1550, Θ8) |
| BR-44 | L | d | "Plain decimal text" defined twice in recipes | For B (Θ8) |
| BR-45 | L | d | Registry messages hard-code limits; the SQL child builds its own limits | For B (Θ8) |
| BR-46 | L | d | Two spawn policies for child processes | BL-1151 widened (Θ7, the same files) |
| BR-47 | L | d | About 2,000 lines of product code with no product caller | BL-1189 (each module names its consuming row; the report); BL-1039 holds the submitters; Import's modules: For B |
| BR-48 | L | d | Compatibility code for session formats no released build wrote | BL-1175 (Θ7a); Import's half: For B |
| BR-49 | L | d | The `h:` key's description follows two rules | For B (Θ8) |
| BR-50 | L | d | Trusted details listed per code in the MCP adapter | BL-1176 (Θ7b) |
| BR-51 | L | d | `ai_provider.json` and the secrets files read with their own damage policies | BL-1133 widened |
| BR-52 | L | d | The `stage` kind means three things | BL-1176 (Θ7b) |
| BR-53 | L | d | `CallerKind` and `KINDS` spell the kinds twice | BL-1040 widened (Θ8) |
| BR-54 | L | d | `importing/operations.py` is 1,773 lines | For B (Θ7) |
| BR-55 | L | d | "Read every page in one generation" written five times | BL-1180 (Θ9c) |
| BR-56 | L | d | A hand-written schema validator for the draft's steps; the spec says "generated" | BL-1178 (Θ9a); the spec's "generated" corrected here (S1071) |
| BR-57 | L | d | The same user-facing sentences in several files | BL-1180 (Θ9c) |
| BR-58 | L | d | ⌥U pages in the window to find the next unbalanced row | BL-1180 (Θ9c) |
| BR-59 | L | d | `modality.ts` where `:focus-visible` suffices; amount tokens now mean diff and danger | BL-1180 (Θ9c) |
| BR-60 | L | d | `SCRIPT_EXEMPT` holds `AccountsPage.vue` with no row | BL-1047 widened (Θ9) |
| BR-61 | L | d | Fix share 62% of build; 20 of 97 retros unparsed | BL-1187 (Θ10) |
| BR-62 | L | d | 12 wait helpers and 33 module `DEADLINE`s, no one knob | BL-1188 (Θ10) |
| BR-63 | L | d | `heavy_gate`'s `MAX_LOAD = 12` is absolute | BL-1183 (OQ-2 C) |
| BR-64 | L | d | G2's still-open tooling rows unchanged | Held: BL-1029, BL-1032, BL-1056, BL-1060, BL-1026, BL-1027, BL-1030 |
| BR-65 | L | d | Two period-preset vocabularies, no shared resolver | BL-1009 widened (Θ9); B's presets: For B |
| BR-66 | L | d | Debit/credit marker words differ | For B (Θ8) |
| BR-67 | L | d | `statement.py` persists `"agent"` | For B (before I8) |
| BR-68 | L | e | `engine/CLAUDE.md` says protocol v5; `engine-jobs.md` omits v7; stale docstrings | BL-1189 (records batch) |
| BR-69 | L | e | Stale docstrings; B-core's "pool (default 4)" | BL-1189; B-core's line: For B |
| BR-70 | L | e | ARCHITECTURE §3.1's frontend tree out of date | BL-1189 |
| BR-71 | L | e | 329 comment lines narrate fix rounds and verifier IDs | BL-1189 (as files are touched; BL-1179's files first) |
| BR-72 | L | e | BL-1033's done row says "neither on the other" | BL-1189 |
| BR-73 | L | e | The review cadence written in four places; IMP-0136 not marked superseded | BL-1189 (the texts); BL-1187 (the counter) |
| BR-74 | L | e | Recipe sub-codes with their own English; no sub-code rule | BL-1189 (the rule); the `Literal`: For B |
| BR-75 | L | e | B-core's table gives two output shapes for `dashboards.run` | For B (`lane/dashboards`) |
