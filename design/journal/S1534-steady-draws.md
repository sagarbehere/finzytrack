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
- The model's `confirm` rule previews an insert when no plan is held, as `crash_during` does: its reach came down to 1 in one seed of 20 (agent, 2027-01-01). Fix round 1 counts a plan held before apart from that insert.
- **Three gaps in the sequence model, found by other draws, fixed in the model** (agent, 2027-01-01). To see what an edit of the class would do, the run was repeated with eight other seeds: two failed. They are on the base too (the same rules and disk) and only waited for an edit or a module that moved the draws. The engine is right in each **on a volume with the atomic swap**, which is all this model covers; on one without it the first sequence loses a synced edit (the verifier's F3; BL-1580):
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

## Verifier
- Round 1, head 7667889a: PASS WITH FINDINGS. The draws are steady under every order, hash seed, xdist and CI.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Medium | c | `power_loss` allowed the pre bytes for any edited file while the record was `.open`, so a save without its folder sync after the swap passed where the old model raised. Allowed now only where the swap was the job's last effect (`Ref.swapped`), and a synced edit gone from the name must lie at the save's temp or kept name at every later step (`inv_aside`) |
| F2 | Medium | c | An edit that writes exactly the unfinished save's post bytes was taken for the editor's and failed a right engine. Under an `.open` record it is the save's (`_same_bytes`; engine-jobs §6.4 "Limit (same bytes)") |
| F3 | Medium | a | On a volume without the swap a synced edit can vanish under `.resolved`. Older than this slice and the engine's: BL-1580, with the missing model of such a volume |
| F4 | Low | c | The `confirm` tally counted the rule's own fresh preview. `confirm:plan_held` counts a plan held before, and `REACHED` asks for it |
- Second look, head 3a961363: PASS WITH FINDINGS. F1, F2 and F4 closed; the engine is right in the fifth gap.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F5 | Medium | c | `keep()` called the engine outside `_faults`, so an undone swap stayed excused after Keep and `keep_no_folder_sync` passed. Every engine call is now noted (`_noted`), and the excuse ends with the `.open` record (`test_the_model_fails_a_keep_that_does_not_sync_the_folder`) |
| F6 | Low | c | `Ref.unsynced` took the disk's word for what was synced. It now lists the bytes before each unsynced edit, by the reference, and a save whose record is `.open` has synced them (`test_the_model_holds_the_save_to_the_edit_it_flushed`) |
| (none) | | c | Three faults of recovery his sequences caught and the suite did not: in the suite's walks now |

No third look (the orchestrator): the verifier's own sequences were run on the fix instead, below.

Options note: asked after the round and before the landing, 2027-01-02; the orchestrator had started this second round on the model without asking first, and told the owner so. The question: land S1534 as it is, or without the changes to the power-cut test? **A** (recommended): land it as it is; the power-cut test catches more than before, and it stops failing on correct behaviour. **B** (the simpler one, which removes them): land only the repeatable random tests and put the old power-cut test back; it wrongly fails on correct behaviour for some random examples. The owner, verbatim: "A".

## Decisions, fix round 1
- "The swap is still pending" is read from what the engine did, not from the fake's folder: under a missing sync the folder stays unsynced for ever, so its state would excuse the fault. A swap's next effect is its folder's sync (§6.1 step 8.3, §8.1 step 3), in the save and in recovery, so one effect later an undone swap is the engine's fault (agent, 2027-01-02).
- "Resolved" now asks the pre bytes of an edited file too (an edit in place stops the try, §8.1), and Keep's "done" a `.kept` record: the old model caught these two faults only through gap 2 (agent, 2027-01-02).
- `confirm` no longer confirms its own preview: with no plan it previews one and leaves it, so `rule:confirm` and `confirm:plan_held` count held plans only. Counted apart but confirmed at once, held plans came down to 1 in one seed of 24; now 29 is the lowest of 48 (agent, 2027-01-02).
- **A fifth gap, found by seed 12 of this round**: the save syncs a file's data before its journal, so an unsynced edit made before the save is durable from then on; the model still held the older bytes, and after a later unsynced edit it refused the save's own pre bytes. Round 0's loose rule hid it. `Ref.unsynced` is now read again at each edit (`test_a_save_flushes_an_unsynced_edit_it_builds_on`) (agent, 2027-01-02).
- The walk over a save's steps is in the suite: the bounded run of one set of draws caught a fault and the next missed it (`save_close_not_synced`, `save_landed_on_error`, `save_rollback_none_says_notsaved`) (agent, 2027-01-02).
- New rule `keep_an_edited_save`: a Keep that syncs nothing was missed by one run of other draws, and `keep:Done` came down to 7 (agent, 2027-01-02).

## Hand-off, fix round 1
- **The verifier's planted engine faults (25, and 4 of his second look), the old model beside the new** (corrected in fix round 2: F5's row was wrong). Old model: "run", the bounded run at its own draws; "sequences", his sequences (`exh2.py`), beyond what it alarms on for the clean engine. New model: which test of the suite catches it, none with a draw: "cuts" `test_a_save_cut_at_any_step_and_any_power_loss_hold_the_model`, "recovery's cuts" `test_a_recovery_cut_at_any_step_then_an_edit_and_any_power_loss_hold_the_model`, "after Keep" `test_any_power_loss_after_keep_holds_the_model` (426, 93 and 24 sequences, about 7 s in all).

  | Fault | What it does | Old model | New model |
  |---|---|---|---|
  | `save_no_swap_sync` | save: no folder sync after the swap | sequences | cuts |
  | `save_no_stage_sync` | save: no folder sync of the temp's name | sequences | cuts |
  | `save_no_ledger_sync` | save: no ledger folder sync at all | run, sequences | cuts |
  | `save_no_presync` | save: an edit it builds on not synced | sequences | `test_a_save_flushes_an_unsynced_edit_it_builds_on` |
  | `save_in_place` | save: writes in place, no swap | run, sequences | cuts |
  | `save_close_not_synced` | save: record's `.closed` name not synced | run | cuts |
  | `save_close_before_swap` | save: `.closed` and back before the swap | no | cuts |
  | `save_landed_on_error` | save: an error answered as landed | run | cuts |
  | `save_rollback_none_says_notsaved` | save: no rollback, "not saved" | run | cuts |
  | `outcome_false_unchanged` | save: a dead save's "unchanged" turned round | run | cuts |
  | `rec_edit_dropped` | recovery: the edit overwritten | run, sequences | cuts |
  | `rec_foreign_resolved` | recovery: resolved over an edited file | run, by gap 2 | cuts |
  | `rec_leaves_post` | recovery: post bytes left | run, sequences | cuts |
  | `rec_restage_partial` | recovery: partial pre bytes | run, sequences | cuts |
  | `rec_wrong_side` | recovery: the wrong side restored | run, sequences | cuts |
  | `rec_no_first_sync` | recovery: no folder sync first | sequences | recovery's cuts |
  | `rec_no_folder_sync` | recovery: no folder sync after its swap or at its end | sequences | cuts |
  | `rec_no_temp_check` | recovery: an edit at a temp name deleted | no | cuts |
  | `keep_no_sync` | Keep: syncs no file | run, sequences | after Keep |
  | `keep_no_folder_sync` | Keep: syncs no folder (F5; fix round 1 missed it) | sequences | after Keep |
  | `keep_says_done` | Keep: says done, record open | run, by gap 2; sequences | cuts |
  | `x_rec_swap_unsynced` | his own: recovery's swap not synced | sequences | recovery's cuts |
  | `x_rec_rename_unsynced` | his own: recovery's temp name not synced | sequences | recovery's cuts |
  | `x_rec_deletes_rtemp` | his own: an edit at the restore temp deleted | no | recovery's cuts |
  | `x_keep_drops_edit` | his own: Keep drops the edit | sequences | cuts |

  Caught by neither: `rec_no_flush`, `rec_post_stops`, `save_false_unchanged`, `save_open_not_synced` (the per-effect suites hold the save's and recovery's steps). So every fault the old model caught, the new one catches.
- Planted in the suite: the two missing folder syncs, the edit deleted at a temp name, resolved over an edited file, Keep's false "done" (`test_the_model_fails_...`), each beside its clean walk or Keep test.
- Must-not-pass of F2's rule: an edit of any other bytes stays the editor's (`test_the_model_fails_a_recovery_that_resolves_over_an_edited_file`, `test_keep_on_an_edited_unfinished_save_always_settles_it`).
- A recovery cut at each of its steps, then an edit, every power loss and a second recovery (1,744 sequences, a script of this round): the clean engine holds.
- 48 other seeds of the bounded run pass on the clean engine; the lowest counts of any item of `REACHED` are `mirror_stale` 14, `rule:crash_loading_rebuild` 18 and, for plans held, 29.
- Limit: the model covers volumes with the swap only (BL-1580).

## Decisions, fix round 2
- Every engine call that may act on the disk is noted, not only Keep (agent, 2027-01-02). Looked at, every call of `ledger_engine` in the model: the preview, the save, the rebuild, the open and recover-all (the listing and each `recover_journal`) run in `_faults`, which notes them; Keep and §6.6's `save.outcome` ran outside and are noted now; `read_published` and the decoding of stamps and records only read; the rollback runs inside the save. Restore and undo are no rules of this model.
- The excuse for an undone swap also ends when the record leaves `.open`: `.closed`, `.resolved` and `.kept` each promise the files durable (agent, 2027-01-02).

## Hand-off, fix round 2
- **Proof in place of a third look:** the verifier's `exh2.py` (3,355 sequences) on f86a3acb's model, all 29 faults, beside his records of the old model, compared as his `cmp.py` does. The clean engine: no alarm. `keep_no_folder_sync`: 42 old, 42 new. `save_no_presync`: 257 new. Of the 29, two have old alarms in `cmp.py` and none new: `save_close_before_swap` and `save_open_not_synced`. Neither is a catch: these faults add three effects or take one away, so the old model's alarms on the clean engine (its gaps) move to other step numbers. The old model on the clean engine with its cuts moved by as many steps gives the same alarms: for `save_open_not_synced` exactly, for `save_close_before_swap` all but 6, which are the clean engine's at the unmoved number. So no fault the old model caught is missing.
- F6's probe (`pre1.py`) with the save's first sync taken out: the model alarms in all 6 states it was silent in.
- 24 other seeds and the run's own draws pass on the clean engine.

## Retro
- Build ~100 min, fix ~240 min, 2 verifier rounds, findings 0H/4M/2L. Cheaper gate: running a derandomized model with a few other seeds when its class is edited; it found three model gaps in two minutes that one fixed walk hides until the next edit; and planted engine faults run on the old and the new model before the first hand-off, which would have shown F1 and F5.
- For the owner: test runs now draw the same cases whatever else is loaded, so a red no longer appears because an unrelated file was added.
