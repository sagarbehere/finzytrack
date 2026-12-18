# S1016: Mirror numbers: no float-sum advice, exact sums keep their scale, a plan's effect counts only the plan

## Brief
- **Goal:** the broad review's "mirror numbers" group (merged R-3, R-35, R-36, R-37; sources A-7, A-8, A-9, A-20):
  - **A-7 (R-3):** the mirror spec (`design/specs/mirror/README.md` "Exact numbers") and the query tool's notes
    (`app.query.operations.NOTES`, what `query.schema` answers to people and AI apps) advise summing amounts with
    `SUM(CAST(amount AS REAL))` and call REAL "approximate beyond about 15 significant digits". It is approximate at
    every size: `10.10 + 20.20 + 0.10 + 0.20` does not give `30.6` but a number ending in `...998`. SQLite has no exact decimal sum (checked:
    the bundled SQLite 3.53.1 has no `decimal_sum`; `dsum` is M7), so the advice becomes: exact totals come from the
    exact columns (`r_account_balances.balance`, `r_running_balances.units`) or the operations that add exactly
    (`accounts.balances`, `transactions.totals`); a REAL sum is approximate at every size and is rounded to the
    currency's decimals (`commodities.display_precision`) before it is shown.
  - **A-9 (R-36):** `rows.EXACT` (the mirror's 64-digit context) traps `Inexact` but not `Rounded` or `Clamped`, so a
    sum that needs more than 64 digits only for trailing zeros is cut to 64 digits silently: the value stays, the scale
    the ledger wrote is lost (INV-06). Trap both; each place that turns the trap into the build's `inexact` refusal (or
    the preview's sums) catches them too.
  - **A-20 (R-37), SUSPECTED in the review, CONFIRMED here** by `test_S1016_a_file_under_a_pattern_the_stamp_lacks_is_
    never_counted_as_the_plan_s_effect` on f7ad4e3c (`prepared`, `net_effect` `Assets:Broker -7`, `Assets:Pay 7` for a
    plan that only adds a metadata line): publish.md §11 "the stamp's globs": an `include` glob an outside edit added
    between a save and its rebuild is missing from that rebuild's stamp; a file that later appears under it leaves the
    generation fresh by its stamp; the candidate's load reads the file, the generation never did, so `net_effect` (and
    the new errors) count the file's postings as the plan's. Fix: the preview holds the files the candidate's load read
    within the generation's stamp; a load that read a file the stamp does not name answers
    `stale` `not_fresh` with the candidate's fingerprint as the rebuild's hint (it names the pattern, so the rebuild
    loads and its stamp closes the window), never a plan.
  - **A-8 (R-35): parked**, see Open questions: writing plain notation in the JSON columns breaks the INV-21 goldens.
- **Vertical design:** none (engine kernel and the query surface's notes).
- **Implements:** ADR-0015 and publish.md §8, §11 (freshness, the stamp's globs window), ADR-0016 (QueryRunner;
  `dsum` in M7), ADR-0023 (money is text; float only at display), INV-06; the preview of engine-jobs §7 and
  ADR-0008/ADR-0067 (new errors listed against the baseline), protocol v3's `net_effect` (S0235).
- **Capabilities:** CAP-QUERY-SURFACE (notes), CAP-MIRROR-* build (exact numbers), the write preview's effect
  (S0235/S0268 rows; checked at the docs step).
- **Invariants touched:** INV-06 (exact money: the scale kept or the build refused), INV-22 (fail closed: a preview
  that cannot tell its baseline answers stale), INV-05 (the mirror a rebuildable cache: a stale generation is rebuilt).
- **Kind:** product code (shipped). Weights: A-9 and A-20 **Full**, "hardening an existing write path / a gate's
  input" and "code that computes money" (exact sums; the preview's effect, a write outcome's numbers): verifier, the
  data-safety red team when the verifier reports an (a), mutants. A-7 is Light (notes and spec text; no number is
  computed) inside the same slice.
- **Risk class / lane:** High / full lane (ledger-write preview, finance numbers).
- **The bytes it protects:** no ledger byte is written by these checks; the outcomes they keep truthful are the
  preview's `net_effect` and new errors ("what this change does to your balances") and the mirror's exact numbers
  with the ledger's own scale.
- **Which real setup needs this, and can a policy forbid the rest?** A-20: a ledger with a glob `include` whose
  folder a sync tool fills (bank exports dropped into `imports/*.beancount`) and an outside edit that adds the
  pattern while a save's rebuild is queued: rare but plain; no policy can forbid editing one's ledger outside
  Finzytrack. A-9: a ledger whose sums pass 64 digits with trailing zeros: very rare; the refusal is the existing
  `inexact` one (no new mechanism, no new outcome). A-7: every user and AI query that adds amounts.
- **Has this mechanism or its family needed two or more fix rounds before?** The stamp/freshness family: S0087 (red
  team F2, F4-F6), S0088 (round 1 V1-V3, BL-0212), S0118 (round 1 RT-F1): yes, so this slice adds no new freshness
  rule: it reuses the existing `stale`/`not_fresh` answer and its hint path, and checks only ledger files
  (never `document` files, which a plan may legitimately read first, `test_a_file_only_the_plan_reads_changed_after_
  the_load_is_moved`, nor modules). Owner policy option for the orchestrator: "state A-20 as a limit in `effect.py`"
  (the review's other fix); I judge the check cleaner and cheap (the preview already holds both sets), and it changes
  no decision of the owner's (2026-11-08's accepted window is about the save's gate and the screens; this is the
  preview's own answer). The exact context: S0098 round 2 (R2-F2, lot merges): one fix round.
- **Acceptance tests (tests first; must fail on f7ad4e3c):**
  - A-20: `engine/tests/test_preview_ops.py::test_S1016_a_file_under_a_pattern_the_stamp_lacks_is_never_counted_as_
    the_plan_s_effect` (must not pass: `prepared` with the outside file's postings in `net_effect`; must answer
    `stale` `not_fresh` with a hint naming the pattern, and after the rebuild from that hint the preview prepares with
    an empty `net_effect`).
  - A-9: `engine/tests/mirror/test_build.py` / `test_rows`-level tests: a balance, a running balance, a usage volume,
    a book value and a lot merge that need more than 64 digits only for trailing zeros refuse `inexact` naming their
    column (must not pass: a row whose text lost the ledger's scale, or a raw `decimal.Rounded` escaping); the preview's
    `effect.add_to` raises rather than cut the scale; the near miss at 64 digits still builds.
  - A-7: `backend/tests/query/test_query_ops.py`: the notes state the worked example and SQLite's float sum of it
    is not `30.6` and ends in `...998` (so the notes' example stays true); no note advises a REAL sum without "approximate at
    every size" and the exact alternatives; must not pass on the base's notes. `scripts/check_retired_terms.py`: the
    retired advice ("aggregate with `SUM(CAST(...`", "approximate beyond about 15 significant digits") refused in the
    current-state documents, with its must-not-pass in `scripts/tests/test_check_retired_terms.py`.
- **Expected doc impact:** mirror README "Exact numbers" (the traps, the sum advice), publish.md §11 "the stamp's
  globs" (the preview's check), the preview's docstring and `engine/CLAUDE.md`'s preview line, `effect.py`'s docstring,
  the query notes; no ADR (no decision changes); user docs: the docs repo's v0.4 branch still carries v0.3's
  dashboard-recipe and quick-start SQL with `SUM(CAST(amount AS REAL))`; those pages are the dashboards vertical's
  docs slice (B-dashboards-core moves seeds to `dsum`), so a backlog row names them rather than this slice editing them.
- **Neighbours** (the preview's new answer):
  - after an internal error: the check runs only on a `Prepared` result; a fault in it is inside the preview job,
    which fails closed (engine.internal), never a plan.
  - stale or racing: (1) ways in: every producer's preview (txn.add, txn.batch, data.undo, the test producer); a file
    under the pattern appearing during the job (the re-check's `moved` comes first, unchanged); a plan that reads a
    `document` file the stamp lacks (must stay `prepared`: `test_a_file_only_the_plan_reads_changed_after_the_load_is_
    moved` and a new case). (2) shared: the sidecar's handling of `stale`/`not_fresh` with a hint (queues a rebuild
    with it, then plans again: `backend/tests/workspaces/test_writes.py`'s existing not-fresh path, unchanged); the
    rebuild's `within(hint, stamp)` that makes the hint load. (3) silent: every preview whose load reads only what the
    stamp names (the whole existing preview suite stays green).
  - keyboard only: none (no UI).
- **Open questions:** A-8 → `design/inbox/20261218-mirror-json-decimal-spelling.md` (rubric 4: the fix loosens
  INV-21's golden comparison; the A-8 part is parked, the rest goes on).

## Decisions
- A-8 is not built here: plain notation in `json_value` fails `engine/tests/mirror/test_inv21.py` (the `source-account`
  golden holds v0.2.2's `"__tolerances__": {"BTC": "5E-9"}`, byte-equal by INV-21's enforcement), checked by a
  temporary edit on f7ad4e3c, reverted. The merge's "INV-21 untouched" missed the goldens; escalated (agent,
  2026-12-18).
- A-20's fix is a preview answer that already exists (`stale` `not_fresh` + hint), not a new outcome; the hint is the
  candidate's fingerprint, since only it names the pattern the stamp lacks (the stamp as hint would make the rebuild
  answer `fresh` and loop). Checked: files only (a file read under a pattern is one of them; a pattern that matched nothing adds no posting or error), never `document` files or modules (agent).
- A-7's notes name the exact operations in both spellings (`accounts.balances`, and the AI tool `accounts_balances`):
  `query.schema` answers people and AI apps alike, and MCP tool names are the operation names with `_` (agent).
- The worked float example is told in words ("does not give 30.6 but a number ending in ...998"), never as its full
  digits: the full float text holds a 15-digit run the privacy scan reads as a card number (orchestrator, 2026-12-18).
- BL-1019 (filed): the docs repo's `v0.4` branch's quick start and dashboard-recipe reference still teach `SUM(CAST(
  amount AS REAL))`; they are the dashboards vertical's docs slice (B-dashboards-core's seed rewrite to `dsum`), not
  this slice's (PROCESS.md §3 step 6: only a safety or behaviour note this slice changes is edited here).

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse, each with its must-not-pass test:
  - `rows.EXACT` traps `Rounded` and `Clamped`; `rows.ROUNDING` turns each into the build's `InexactError` at the five
    aggregate sites → `engine/tests/mirror/test_build.py::test_S1016_*` (a balance, a running balance, a usage volume,
    a book value, a lot merge, the whole build, the context's traps; each must not pass with a row cut to 64 digits or
    a raw `decimal.Rounded`).
  - The preview's step 6 (`preview._read_beyond`): a prepared plan whose load read a ledger file the stamp does not
    name is `stale` `not_fresh` with the plan's fingerprint as the hint → `engine/tests/test_preview_ops.py::test_S1016_
    a_file_under_a_pattern_the_stamp_lacks_is_never_counted_as_the_plan_s_effect` (must not pass: `prepared` with the
    outside file's postings in `net_effect`; a hint that does not name the pattern); what must stay silent:
    `test_S1016_a_document_file_only_the_plan_reads_still_prepares` and the whole existing preview suite.
  - The query notes (`NOTES`) → `backend/tests/query/test_query_ops.py::test_S1016_the_notes_say_a_real_sum_is_
    approximate_at_every_size_and_name_the_exact_totals`; the retired advice in the documents →
    `scripts/check_retired_terms.py` terms "float sum as the way to total", "REAL approximate only past 15 digits",
    each with its must-not-pass line in `scripts/tests/test_check_retired_terms.py` and two passing lines (a REAL sum
    named as approximate, the v0.3 inventory's description).
- Self-mutation (`scripts/mutants.py`, plan in the session scratchpad; each run in a fresh copy with
  `PYTHONPATH=<copy>/engine/src`, the command first checking that `ledger_engine` imports from the copy; tests
  `tests/mirror/test_build.py`, `test_running_balances.py`, `tests/test_preview_ops.py`): 8 tried, 8 killed, 0
  survived: `Rounded` trap removed, `Clamped` trap removed, `ROUNDING` reduced to `Inexact` and to `Inexact, Clamped`,
  step 6 never firing, step 6 comparing the wrong way, its hint the stamp, its hint none. The A-7 text checks guard no
  data and got none (optional on tooling and docs).
- Tests fail on the base: the engine's S1016 tests ran on f7ad4e3c's engine source before any source edit (8 failed
  for the stated reasons: "DID NOT RAISE InexactError", a `Built` where `BuildFailed` was due, `prepared` where
  `stale` was due); the backend's A-7 test ran in a `git archive` tree of f7ad4e3c with `PYTHONPATH=<tree>/backend/src`
  (`app.__file__` in the tree) and failed on the old note; the retired-terms check refused the base's README line.
- Population: none claimed.

## Verifier
- Round 1, head db980dc7: PASS WITH FINDINGS (no class (a); no red team needed, orchestrator). Landed with the items
  below settled in the landing commit (tests and docs only, no round 2).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V-1 | Low | d | The docs repo's `reference/querying-data.md` (v0.4) also teaches REAL sums; added to BL-1019 beside the quick start and the dashboard-recipe reference. |
| Q (capability rows) | — | d | The rows the brief names now say what S1016 built: CAP-DATA-MIRROR (A-9, A-8 pending), CAP-DATA-WRITE-GATE (A-20's step 6), CAP-QUERY-SURFACE (A-7); `gen_capabilities.py` regenerated (the index carries no notes, so `capabilities.md` is unchanged). |
| Test gap | — | c | The brief's 64-digit near miss: `test_S1016_a_sum_of_exactly_64_digits_keeps_its_scale_and_65_refuses` (64 digits keep scale 5 in `account_balances` and `running_balances`; 65 refuse). |

A-8 stays parked in `design/inbox/20261218-mirror-json-decimal-spelling.md` until the owner answers.

## Retro
- Build about 2.5 h (much of it waiting on the load rule), fix 15 min, 1 verifier round, findings 0H/0M/1L plus two
  orchestrator asks. Cheaper gate: a review finding that cites a format INV-21's goldens hold should be checked
  against those goldens before the merge calls it an implementation choice (A-8). Process checks: privacy scan 1
  catch (a long float tail read as a card number) / 0 false positive kept.
