# S1534: Hypothesis draws that do not change with the modules imported

## Brief
- Policy question: the mechanism is one replaced function in Hypothesis, for the test runs only. (1) Setup that needs it: every derandomized run of the same test in another process (another test order, xdist worker, file selection, a module added to the product): CI, where Hypothesis derandomizes every test, and the two tests that ask for it. A policy cannot forbid these. (2) Its family: BL-0404 (S0236, two rounds) and S1014 each repaired one reach item; neither touched the cause. (3) Inferred: nothing.
- Supported setups: the pinned Hypothesis (6.168.4 in both packages) under pytest, with each package's `tests/conftest.py` loaded; macOS, Linux, Windows. A Hypothesis without the function stops the run with a message, so an upgrade meets it at once.
- Goal: BL-1028. The same test draws the same values whatever local modules the process imported.
- Vertical design: none.
- Implements: BL-1028 (the G2 broad review's R-10, the 2026-12-30 one's BR-3); EP-28, EP-33.
- Capabilities: none. Invariants touched: none in the product; the sequence model's reach check guards INV-01, INV-22 and INV-32 against vacuity.
- Kind and weight: tooling (tests), run at every push and in CI; Light.
- Write path: none. Dependencies added: none. Boards: none.
- Acceptance tests: `test_steady_draws.py` (engine and backend), `scripts/tests/test_steady_draws.py`.
- Expected doc impact: the sequence model's docstring, ARCHITECTURE.md §8.2 (Runs), the rows BL-1028 and BL-0404.
- Neighbours: the long profile and every test that is not derandomized lose the product's literals too (measured below).
- Open questions: none.

**The row checked against Hypothesis 6.168.4's source:**
- The function is still the place: `providers._get_local_constants`, called by `HypothesisProvider._local_constants`, gathers the literals of every `sys.modules` entry outside the standard library, `site-packages` and test folders. About 1 draw in 20 of an integer, float, text or bytes is a constant; half of those come from the local ones when any fits.
- No supported way: no setting, profile or environment variable turns it off. The public `backend=` setting with a provider of our own would do it, but Hypothesis runs any backend not named `hypothesis` through other paths, and the provider would override the same private property. The replaced function is the smaller one.
- The row understates the reach: only two tests say `derandomize=True`, but Hypothesis loads its `ci` profile (derandomized, no database) when it sees a CI run, so there every property test without its own setting depended on the modules imported.

**What "the same draws" promises:** one test, with the same source and settings, under the same versions of Hypothesis and Python, draws the same in every process, whatever was imported or ran before, whatever `PYTHONHASHSEED`.
**What it does not:**
- an edit of the test function or of the state machine's class gives other draws (the seed is a digest of the source); so does a new Hypothesis or Python;
- what the test or the product does with a draw decides the next one: a changed product, a strategy that reads a set's order, the clock, the disk or the platform changes the rest of the run;
- a test that is not derandomized has a random seed and replays `.hypothesis/`'s saved failures first; the clock picks no draw until a test failed (then it ends the search and the shrinking); before that it can only trip a health check or a deadline.

## Decisions
- As the row proposes: the function is replaced in both conftests, through `tests/steady_draws.py` (one file in both packages, as `temp_guard.py`). A missing function is a usage error at the start of every run (agent, 2027-01-01).
- For every property test, not only the derandomized ones: a test derandomized in CI then draws from the same pool as at home, and the measured loss is next to nothing (agent, 2027-01-01).
- The model's three reaches that rest on draws (`mirror_stale`, `ledger_changed`, `keep:Done`) get self-tests that draw nothing, not new rules: a new rule would change the run's mix, and they stay far from 0 over many seeds (below) (agent, 2027-01-01).
- The model's `confirm` rule previews an insert when no plan is held, as `crash_during` does: its reach came down to 1 in one seed of 20 (agent, 2027-01-01).
- **Three gaps in the sequence model, found by other draws, fixed in the model** (agent, 2027-01-01). To see what an edit of the class would do, the run was repeated with eight other seeds: two failed. They are on the base too (the same rules and disk) and only waited for an edit or a module that moved the draws. The engine is right in each:
  1. The engine dies right after a save's swap, before the folder's sync; the user edits the file; a power loss undoes the swap. The model did not allow the file's pre bytes. The save is unfinished, so they are right, and recover-all puts a synced edit into the kept copy (asserted).
  2. An unsynced edit of an unfinished save's file is lost by a power loss, which leaves the save's post bytes. The model still took them for the editor's; recover-all puts the pre bytes back, as it must.
  3. A tear cut an unsynced edit inside "Assets:Bank", and the model's token preview had no new account for "Assets:Ba" (a `KeyError` of the test).

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Base b0936352. There `test_this_run_draws_no_local_constants` fails (the function is Hypothesis's own).
- Checks, each with its must-not-pass test: the same draws under two module sets and two hash seeds → `test_hypothesis_alone_still_draws_from_the_imported_modules` (the same two processes without the replacement differ); the function exists → `test_a_hypothesis_without_the_function_stops_the_run`; the conftest installs it → `test_this_run_draws_no_local_constants`.
- **The sequence model's bounded run.** "Alone": the model's module; "more": every module of `ledger_engine` imported first. Counts of `mirror_stale` / `ledger_changed` / `keep:Done`:

  | run | alone | more |
  |---|---|---|
  | base | 46 / 126 / 37 | 60 / 59 / 36 |
  | the draws steady, the model as it was | 52 / 41 / 27 | 52 / 41 / 27 |
  | head | 71 / 74 / 26 | 71 / 74 / 26 |

  Now the two columns agree in all counters compared (these, five others and the six lowest of `REACHED`). At head 24 other seeds all pass; the lowest count of any item of `REACHED` is 7 (`keep:Done`), of `mirror_stale` 11. Before `confirm` previewed by itself, one seed in 20 reached that rule once.
- **What is lost.** One run of the property tests on the base, counting the drawn values that only a local module gave (the backend's run was cut near its end, before `test_email_hostile.py`'s two: by their source, one draws from a named alphabet, the other positions, byte values and named pieces):
  - engine: 0.7 % of the model's draws (91 of 13,729), 0.6 % of the producers' property (33 of 5,957), about 1 % of the fingerprint properties' (43 of 4,873), at most 9 in any other;
  - backend: 1.8 % of the trail's guard rows (70 of 3,912), 5 % of the log tail's (22 of 444), 2.5 % of one old-XLS test's (25 of 999), 0.8 % of the rule model's (27 of 3,262), at most 18 in any other; none in the supervision, queue, undo and match walks.
  - The pool is 1,322 literals of the engine and 5,886 of the backend, so a given literal came up about never; what came was noise ("lifespan", "lawngreen", 847).
- **Reach by name.** Only the sequence model counts its reach, and none of its items needs a literal. Of the tests that drew local values, those whose reader has magic words already name them (the rule model's keys and encodings, the OFX tokens and renames, the path's device names and alphabets); the rest are round trips of any value. So no test needed a literal added.
- Population: the tracked Python files that import Hypothesis (`git grep`): 8 in `engine/tests`, 27 in `backend/tests`, none elsewhere; each package's conftest covers all of its own.
- The model's own changes: `test_a_power_loss_may_undo_the_swap_under_an_outside_edit`, `test_recovery_undoes_a_save_whose_outside_edit_a_power_loss_lost`, `test_a_token_preview_passes_over_an_account_an_edit_s_tear_cut_short` (each fails on the model as it was). The model allows the pre bytes only while the record is `.open`.
- The backend's full suite had one red, this slice's own: `test_fixme_marker.py` copies what the conftest imports into a small run of its own, and `steady_draws.py` was not copied. Fixed there.
- Mutants: none (tooling). New regexes: none.

## Retro
- Build ~100 min, fix 0 min, 0 verifier rounds yet, findings 0H/0M/0L. Cheaper gate: running a derandomized model with a few other seeds when its class is edited; it found three model gaps in two minutes that one fixed walk hides until the next edit.
- For the owner: test runs now draw the same cases whatever else is loaded, so a red no longer appears because an unrelated file was added.
