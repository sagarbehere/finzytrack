# S1014: the write sequence model's `confirm_beside_unfinished` reach no longer rests on the draws

## Brief
- Goal: fix `next`'s engine-windows CI red since TS3 (S1010): `engine/tests/ledger/test_write_sequence_model.py::test_the_sequence_model_holds_and_reaches_every_rule` fails with "not reached over the run: ['confirm_beside_unfinished:reached', 'confirm:Refused:unfinished_save']" (the CI runs on `next` at 27699109 and 2227ee85; `rule:confirm_beside_unfinished` fired 481 times, reached 0). The rule cuts plan B's save at `round(at * LENGTH["confirm"])` and reaches its case only when the cut lands after B's journal is `.open` and before the first file swap. The bounded profile is derandomized, but its draws depend on the set of local modules imported (BL-0404, the module docstring's "Run sizes"); TS3 added modules, which moved Windows' draws off that window. The model runs on MemFS: not a platform behaviour and not a product defect (TS3 changed no writer or journal code).
- Vertical design: none.
- Implements: ARCHITECTURE.md §8.2 (the sequence model; its Rules line names `confirm_beside_unfinished`), BL-0404's rule that the reach of a rare rule never rests on the draws.
- Capabilities: none (test-only).
- Invariants touched: none in product code. The check guards INV-01/INV-22 coverage only through vacuity: that the save gate's `.open` refusal (`unfinished_save`) is exercised by the bounded run.
- Kind: test code (the engine's sequence model), run at every full push, in T1 and CI. Weight: Light (tooling, gates, measurement).
- Risk class / lane: Low (test-only) / full lane's test.
- Acceptance tests: a new self-test `test_confirm_beside_unfinished_always_reaches_its_case`, in several prior states (booted; after a landed save and rebuild; after two; after a purge and open; after recover-all of an `.open` journal), asserts that B's cut leaves B's journal `.open` with every ledger file at its pre bytes, and that A's confirm is then refused `unfinished_save`; it fails on the base (the rule takes a drawn `at`). The bounded run's tally of `confirm_beside_unfinished:reached` recorded before and after, and with two module sets.
- Expected doc impact: the module docstring's BL-0404 paragraph (which names the targeted rules), the rule's docstring, ARCHITECTURE.md §8.2's Rules line if its wording depends on the draw; BL-0404's row gets a line.
- Neighbours: `crash_recover` cuts a save at the fixed `OPEN_JOURNAL_STEP` (25) too; checked below for the same fault.
- Open questions: none for the owner.

**Finding at the brief (diagnosis checked, fix changed):** the orchestrator's cause holds; its proposed fix does not. A probe on the base (`probe_window.py` in the session scratchpad; it replays the rule by hand for each cut k = 0..36) gives the steps at which the cut reaches the case: k = 21..27 from a freshly booted ledger, but k = 17..23 after any landed save (after one or two saves with a rebuild, and after a purge and open), since the journal folder already exists and the save makes it no more. `OPEN_JOURNAL_STEP` = 25 is inside the first window only, so cutting B's save at it would reach the case only before the run's first save in each example: less often than today's draw, not "never by the draws". The cut therefore follows the event, not a step count: the fault fires at the first step at which an `.open` journal exists (the rule's precondition is that none was open, so it is B's).

## Decisions
- Cut B's save at the first step once its journal is `.open` (a fault form of the model's `_tick`), not at the fixed `OPEN_JOURNAL_STEP` the orchestrator proposed: the fixed step lies outside the window after any landed save (probe above). The `at` parameter is dropped (agent, 2026-12-18).
- The bounded run with the new cut failed on an older model defect, found because removing the rule's `at` draw changed the run's draws: recover-all dies at its last step (after its rename to `.resolved`, before its journal-folder sync), the user then edits the save's file without a sync, and the next recover-all settles the save as resolved and asks every file of the save to be durable, the editor's later unsynced bytes included ("s1-j1 resolved, but /L/tx.bean's data is not durable"). The same calls fail on the base tree (`PYTHONPATH` at a `git archive` of 4ea36c11; `ledger_engine.__file__` in that tree), so it is not S1014's change; the engine is right (`.resolved` promised the pre bytes durable before the edit; the editor's write is the editor's to sync). Fixed in the model, test-only: `Pending.edited_after` holds the files an outside edit changed after the record left `.open`; `_settle` does not ask those to be durable and keeps their unsynced bytes for a power loss; a power loss that takes the record back to `.open` clears the set. Self-test `test_an_edit_after_a_died_recovery_resolved_the_record_is_the_editor_s_to_sync` (fails on the base model with that message) (agent, 2026-12-18).
- The next bounded runs showed the same luck in two more reach items: `crash:open` came down to 1 (the run alone) and `crash:rebuild` to 0 (with `tests/ledger` collected: "not reached over the run: ['crash:rebuild']"); on the base they were 30/2 and 30/41 (alone/`tests/ledger`). Both were drawn only by `crash_during` over `LENGTH`, while a fresh open takes 2 steps and most rebuilds few. Two targeted rules as BL-0404's: `crash_loading_open` (the cache emptied, then a death within `OPEN_LOAD_STEPS` = 15) and `crash_loading_rebuild` (an insert saved, then a death within `REBUILD_LOAD_STEPS` = 21 of the rebuild after it), both in `REACHED`, both lengths held by `test_each_job_s_steps_fit_its_crash_range` and every step by `test_a_crash_drawn_by_the_loading_rules_always_lands_inside_its_job` in four prior states. The other reach items stay drawn: on every run here they were at least 14 (agent, 2026-12-18; test-only, the same mechanism BL-0404 chose).

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Base 4ea36c11. Tallies of the bounded run (`-p no:randomly`, `-k reaches_every_rule`; "alone" collects only the model's module, "ledger" collects `tests/ledger`, "all" collects `tests`):

  | run | `rule:confirm_beside_unfinished` | `confirm_beside_unfinished:reached` (= `unfinished_save`) | `crash:open` | `crash:rebuild` | result |
  |---|---|---|---|---|---|
  | base, alone | 521 | 33 | 30 | 30 | pass |
  | base, ledger | 356 | 21 | 41 | 2 | pass |
  | CI engine-windows after S1010 | 481 | 0 | | | fail |
  | event cut only, alone | 447 | 116 | 1 | 18 | pass |
  | event cut only, ledger | 464 | 111 | 17 | 0 | fail (`crash:rebuild`) |
  | head, alone | 590 | 51 | 318 | 70 | pass |
  | head, ledger | 227 | 58 | 326 | 58 | pass |
  | head, all | 227 | 58 | 326 | 58 | pass |

  The reach of the three items no longer rests on the draws: each call of a rule that gets as far as its cut reaches its case (the self-tests below, in five or four prior states, every step). How often the run gets that far still depends on the draws (a rule returns early when a preview is stale); it was at least 51 in every run here.
- Checks that accept, tag or refuse, each with its must-not-pass test:
  - the event cut (`ONCE_JOURNAL_OPEN` in `_tick`) → `test_confirm_beside_unfinished_always_reaches_its_case` (fails on the base: the rule takes a drawn `at`; with the cut at the proposed fixed `OPEN_JOURNAL_STEP` it fails after a landed save, mutant `fixed-step-25-as-proposed`);
  - `crash_loading_open`, `crash_loading_rebuild` → `test_a_crash_drawn_by_the_loading_rules_always_lands_inside_its_job` and the two new lengths in `test_each_job_s_steps_fit_its_crash_range`;
  - `_settle`'s durability check skipping `edited_after` → `test_an_edit_after_a_died_recovery_resolved_the_record_is_the_editor_s_to_sync` (fails on the base model: "s1-j1 resolved, but /L/tx.bean's data is not durable", run with `PYTHONPATH` at a `git archive` of the base and `ledger_engine.__file__` in it); its must-not-pass half: an edit while the record is `.open` is not marked (the record's promise still covers it).
- Self-mutation (test-only; optional on tooling, run anyway since the model guards the write path's coverage): plan in the session scratchpad, run by `scripts/mutants.py` through the heavy gate on the self-tests (`-k 'not reaches_every_rule and not newest_16'`, `PYTHONPATH` at each copy's `engine/src`, checked in the command): `fixed-step-25-as-proposed`, `event-cut-never-fires`, `open-without-purge`, `rebuild-without-a-save` (the rebuild's cut drawn past its length), `edited-after-ignored`, `edited-after-marks-every-edit`: 6 tried, 6 killed, 0 survived.
- Population: the reach items of `REACHED` drawn only by `crash_during` (an inventory of the tally over the runs above): `crash:confirm` (at least 136), `crash:open` and `crash:rebuild` (now targeted); the refusals `mirror_stale` (at least 7, from `confirm_on_a_newer_generation`'s `put_back` draw) and `ledger_changed` (at least 104), `keep:Done` (at least 14) stay drawn. Not changed here: `mirror_stale` at 7 in the alone run is the lowest; if it ever falls to 0, the same pattern applies.

## Verifier
- Round 1, head 27840c92: PASS WITH FINDINGS (two Low, class c). Fixed here, test-only, so no round 2 (PROCESS.md §3 step 7).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Low | c | `_settle` skipped durability for `edited_after` files, so a `.resolved` recovery that skipped its flush went unseen when an unsynced edit followed (the base model caught it). Fixed: `_mark_edited_after` checks the record's promise (a `.closed`, `.resolved` or `.kept` record's file durable) before it marks the edit as the editor's; must-not-pass `test_an_edit_cannot_hide_a_resolved_record_s_unflushed_file` (the verifier's repro, with and without the edit) |
| F2 | Low | c | `power_loss`'s `edited_after.clear()` had no test (the verifier's mutant m5 survived). Fixed: `test_a_power_loss_that_undoes_the_resolve_puts_the_edit_back_under_the_record` |

- Fix-round mutants on the changed lines (plan in the session scratchpad, heavy gate, each copy's `engine/src` on `PYTHONPATH`): `F1-drop-the-promise-check`, `F1-check-only-closed`, `m5-power-loss-keeps-edited-after`: 3 tried, 3 killed. Bounded run after the fix: alone and with `tests/ledger` collected both pass; `confirm_beside_unfinished:reached` 89 and 96, `crash:open` 563 and 429, `crash:rebuild` 104 and 159; the lowest drawn item is `keep:Done` at 7 (alone).

## Retro
- Build ~150 min, fix ~25 min, 1 verifier round, findings 0H/0M/2L. Cheaper gate: a self-test per targeted rule run over several prior states would have shown at the brief that a fixed cut step misses after a landed save, without the bounded run's draws. Process checks: Stop-hook privacy scan fired once (CI run IDs read as account numbers; cited by commit instead, no harm either way: counted as a false positive).
- For the owner: the Windows CI red was a test that depended on random draws, not a product bug; three reach items now stop depending on them, and a model gap that could hide an unflushed recovery is closed.
