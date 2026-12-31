# S2520: `dashboards.run` for AI apps (B-core BC6c)

## Brief
- Policy question: may an AI app run a dashboard, one saved or one it wrote itself, and what may that cost or carry? The design answers it (B.7 "For AI callers", "Agent limits", "Cancellation"; the owner's answers it quotes), so nothing new goes to the owner.
  1. **What runs** is what the window runs, by the same check, the same gate and the same process (S2512, S2514). An AI app can already run its own SQL (`query.sql`), so this opens no new data and no write.
  2. **How many**: `query.sql` and `dashboards.run` share one agent slot; a second call is `BUSY`, nothing started. Counted by a name both state on `Op`, held until the run has really ended.
  3. **How much**: at most 1,000 rows and 1 MiB an answer (T6). The run itself is the window's, so a card is `ok`, `empty` or `error` for an AI app exactly when it is for the person; only the answer is shortened, after it, and each part that is shortened says so.
  4. **Who left** (left open by S2517): B.7 "Cancellation" decides it: "an MCP call dropped" sets the run's one stop "once the edge knows it", and the slot "stays taken until the run has actually stopped". The call itself stays shielded, so a write whose AI app left still runs to its end.
  5. **Family history**: the run had three fix rounds (S2514), all on what a statement costs. That mechanism is used unchanged.
- **Every place a rule could infer something, and what it acts on instead**:

| # | What could be guessed | What it acts on instead |
|---|---|---|
| 1 | Which operations are heavy together | The name each states (`agent_heap_group`); the registry refuses a group whose members state different bounds |
| 2 | That an AI app gave up because it is slow or silent, or sent `notifications/cancelled` to the bridge (which drops it) | Only that the answer's stream has ended before the answer: nobody can get it any more |
| 3 | That a figure is out of date because time passed or a file may have changed | `STALE` only when the published mirror's `ledger_version` is no longer the one the run read. When that cannot be read, nothing is said of it |
| 4 | That a ledger error touches a card's figures | `LEDGER_ERRORS` says how many errors the ledger has, on the dashboard, never on a card |
| 5 | That a card whose rows did not fit is empty or wrong | It stays `ok`, with `truncated` and `ROWS_CAPPED` naming how many rows are there, 0 included |
| 6 | Which cards matter when not all rows fit | None: the room is shared evenly, what a small card leaves goes to the larger ones |
| 7 | Whether a text in an answer is ours | Only fields that state it (`UntrustedText`, `x-ft-untrusted-cells`) are read; a test walks every tool's schema and answer for one that states neither |

- Goal: an AI app gets a dashboard's figures, or exactly why there are none, without more memory, rows or trust than its own SQL has.
- Vertical design: `B-dashboards-core.md` B.2 ("For AI callers" is in B.7), B.3 (issues), B.7, B.11, B.15 (BC6c), B.15a (T5, T6, F6, F14), risk 11.
- Implements: ADR-0016, ADR-0029, ADR-0038, ADR-0073; shared-layer §2.1, §4.2, §4.4, §4.6. BL-0631, BL-2521.
- Capabilities: CAP-DASH-RUN stays `partial`; CAP-MCP-SERVER stays `built`.
- Invariants touched: INV-06, INV-09, INV-10, INV-11, INV-22, INV-23.
- Kind and weight: product code (shipped); Full, Security (an AI app's SQL documents are a new input), not batched: verifier, security red team, mutants on the bound, the caps and the marks.
- Write path: none. Dependencies added: none. Boards: none (no screen).
- **The shared layer** (claimed for this slice; the Mac's session uses the same files): one optional field on `Op`, the count by it, and `left` handed from the MCP route to the dispatcher that has it since S2517.
- Acceptance tests: `backend/tests/recipes/test_run_agents.py` (T6, F6, BL-2521), `backend/tests/mcp/test_dashboard_tools.py` (T5, F14: every dashboard tool with hostile names), `backend/tests/ops/test_registry.py` (the group), `backend/tests/api/test_mcp_route.py` (counted by group; the AI app that leaves; a write that runs on).
- Expected doc impact: B.3, B.7, B.11, B.15, BC16's row; shared-layer §2.1, §4.2; capabilities; backlog; roadmap; the contracts. User docs: none (BC22).
- Not here: `query.sql` in its own process (BL-1151); the memo (BC9); pivots (BC8, which flattens them for an AI app); `label_parts` (BC12c); **`steps` tables counted in `QueryLimits`**: SQL over a step is refused until BC16, so there is no such table to count, and BC16's row takes that half of T6.
- Neighbours: (1) ways in: `id`, `document`, `widgets`, `check_only`; the bridge and the route. (2) Shares: the agents' four slots and the one encoder; the workspace's two run places, of which AI apps take at most one, so the window always keeps one. (3) Silent: nothing an AI app sends is logged; a run whose AI app left is no failure.
- Open questions: none.

## Decisions
- **The answer is cut after the run, not the run** (agent). `query.sql` caps the rows SQLite reads for an AI app. A dashboard cannot: a function after a step of 1,001 rows would then be an error for the AI app and a figure for the person (S2514: nothing is worked out from a part). So `RunLimits` is the window's and `AgentLimits` is the answer's.
- **"1,000 rows and 1 MiB an answer" is read as written** (agent): for all cards together, not for each. The bytes are the JSON as the AI app reads it, marks included, which is stricter than `query.sql`'s count (memory; about 13 times as much could be sent).
- **Even shares** (agent): in the cards' order, the first large one would have left the rest nothing. (Replaced in fix round 1: turns.)
- **A card whose rows do not fit is `ok` with none of them** (agent), where the window's run makes it an error for its 64 MiB: at 1 MiB this is ordinary, and "error" would tell the AI app that a chart the person sees is broken.
- **`issues_total` for the dashboard's own issues** (agent), in the window's answer too: their list is cut for an AI app, and nothing else could say so.
- **What a client that left does to its run: the design decided it** (B.7 "Cancellation"), so it did not go to the owner. The fact used is the end of the response, not a second reader of the connection beside Starlette's own; it holds also when the client left before the stream began.
- **`STALE` compares ledger versions, not generations** (agent): a rebuild of the same ledger changes no figure.
- **`BUSY`'s words stay** (agent; Part A 1 has a sentence for this case): the code is also the four slots' and the preview's, and its general sentence is true of all three.
- **`RECIPE_INVALID` names `dashboards_validate` in `see`** (B.11).
- **The slots of an AI app's `query.sql` stay needed**: it runs in the sidecar's own SQLite heap until BL-1151. A run has had its own process since S2514, so sharing the slot now bounds processor and memory, not that heap.

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Checks that accept, tag, cut or refuse, each with its must-not-pass test (`A` is `tests/recipes/test_run_agents.py`, `D` is `tests/mcp/test_dashboard_tools.py`):
  - One slot for the group, held until the run ended → `A::test_an_ai_apps_query_and_run_share_one_slot` (five pairs, `check_only` too; another tool and the window go on), `test_ai_apps_never_hold_both_places_of_the_window`; `test_mcp_route.py::test_s2520_the_end_of_one_of_several_runs_frees_one_slot`.
  - The registry's refusals of a group → `test_registry.py::test_s2520_operations_of_one_group_state_one_bound`, `test_s2520_the_products_one_group_is_the_two_that_run_sql`.
  - The run's deadline for an AI app (F6) → `A::test_an_ai_apps_run_ends_at_the_runs_deadline_and_gives_its_slot_back`. One process at a time (T6) → `A::test_a_run_has_one_process_for_its_sql_and_one_for_its_check`.
  - 1,000 rows and 1 MiB, and what is cut says so (T6) → `A::test_at_most_a_thousand_rows_and_it_says_so`, `test_the_rows_are_the_answers_not_a_cards_and_shared_evenly`, `test_a_card_the_window_cut_says_how_many_rows_the_ai_app_has`, `test_a_short_card_the_run_itself_cut_still_says_so`, `test_an_answer_is_at_most_a_mebibyte_and_says_what_is_missing` (6 shapes), `test_a_row_too_large_for_the_answer_is_said_and_never_empty_or_an_error`, `test_long_option_lists_are_cut_and_say_so`, `test_what_cannot_be_cut_is_refused_when_it_leaves_no_room`, `test_the_dashboards_own_issues_are_counted_when_they_are_cut`; no cut where no row is sent → `test_check_only_is_never_short_of_rows_it_does_not_send`.
  - Marks (T5, F14) → `D::test_no_hostile_text_stands_outside_a_wrapper` (each tool), `test_every_text_a_dashboard_tool_declares_is_wrapped_or_named_as_ours`, `test_a_refused_recipe_gives_its_issues_as_code_template_and_marked_args`; `test_encoder.py::test_S2520_the_bare_fields_of_a_record_are_exactly_an_issues_own_words`.
  - The AI app that left → `A::test_a_run_whose_ai_app_left_ends_its_statement_and_holds_its_slot_until_it_has`; `test_client_left.py::test_S2520_a_write_whose_AI_app_left_is_completed`, `test_S2520_an_AI_app_that_waits_is_never_taken_for_one_that_left`.
  - `LEDGER_ERRORS`, `STALE` (BL-2521) → `A::test_an_ai_app_is_told_that_the_ledger_has_errors`, `test_an_ai_app_is_told_that_the_ledger_changed_during_its_run` (a rebuild of the same ledger says nothing).
- Tests first, on the brief's commit (29d3abbf, whose code is 2d3ee94c's): 39 failed, 124 passed in the five files. The 124 are the older tests, those that hold what was right, and the four hostile-name cases of the older dashboard tools. One of the 39 (`dashboards_validate` with text that is not JSON) failed for the test's own mistake, not for a leak.
- Self-mutation (`scripts/mutants.py`, the unmutated code first): 54 loosening mutants on the slot, the registry, the client that left, the caps, the ledger's state and the marks. 51 killed at first. The three survivors (a slot count above one, the options' bytes beside the rows', a short frame the run had cut) each got a test and are killed (run again, 3 of 3).
- Population: every `dashboards_*` and `dashboard_themes_*` tool offered to AI apps, by name from the registry: 6 in, 0 out. Its oracle for the declared texts is a list of the fields that are ours, written by hand (`D::OURS`); the catalog is left out of that half, since every text of it is ours, and is in the other half.
- New regexes: `registry.GROUP` (one word, on our own declarations; no input reaches it).
- Contracts: `dashboards.run` offered to agents, its `issues_total`, the codes `LEDGER_ERRORS` and `STALE`, words.
- Deviations: `steps` tables counted in `QueryLimits` is BC16's now; `BUSY` keeps its general sentence.
- The async-edge review list (`tests/architecture/test_async_edge.py`): `StreamingResponse` in the MCP route is now `_Answer`, whose two calls on the loop are an in-memory flag and Starlette's own constructor.
- **Untested here**: Windows and macOS (nothing is skipped there); a real AI app (Claude Desktop), by hand.
- **Stated limits**: a cancel an AI app only announces does not reach the run (BL-2526); a parameter list's read asks no stop (BL-2524); an AI app's run takes one of the workspace's two run places for at most 60 s.

## Verifier
- Round 1, head 77366bd1: PASS WITH FINDINGS (0 High, 2 Medium, 2 Low). Mutants: 36, 34 killed, two equivalent. The recipes, mirror, workspaces and platform suites at that head: 6,862 passed, 14 skipped.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V1 | Medium | a | `check_only` did not tell an AI app what the run itself had cut. It says what the window is told: `test_check_only_says_what_the_run_itself_cut`. |
| V2 | Medium | e | Cards were ordered by rows, so one of few wide rows kept only its even share of the bytes. The room is given in turns: `test_a_row_is_left_out_only_when_the_answer_is_near_a_cap` (6 shapes), `test_a_short_option_list_leaves_its_room_to_a_long_one`. |
| V3 | Low | a | Long issues could refuse a run. They have a part of their own, and a card may keep its count alone: `test_issues_are_counted_and_never_a_reason_to_refuse`. |
| V4 | Low | d | The size refusal spoke of a mistake in the recipe. It is `ANSWER_TOO_LARGE` now and asks for fewer `widgets`: `test_what_cannot_be_cut_is_refused_when_it_leaves_no_room`. |

- Round 2, fresh, head `ae04b165`: PASS WITH FINDINGS (0 High, 0 Medium, 4 Low); round 1's findings are closed. Attacks: 440 random documents (the window's answers equal to the base, the AI app's right). Mutants: 33, 26 killed. The workspaces and platform suites at that head: 5,022 passed, 13 skipped. R2-2 to R2-4 are closed with tests and words; R2-1 is fix round 2.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| R2-1 | Low | a | `STALE` could be left off an AI app's list, and was then only counted: it took its turn after the first issue of every card. The ledger's notices are taken first now (fix round 2, the owner's choice): `test_the_ledgers_notices_are_listed_whatever_the_cards_say`. |
| R2-2 | Low | c | No test held a cut card's other issues: `test_a_card_that_is_cut_keeps_its_other_issues`. |
| R2-3 | Low | d | Fewer cards cannot help when the parameters' values alone fill half of the MiB. Stated as a limit in B.7; the message stays. |
| R2-4 | Low | c | No test held the exact room of cards on one step, nor that its rows are written once: `test_cards_of_one_step_share_its_written_rows_and_fill_the_room_exactly`. |

- Round 3, fresh, head `3de9b7fa` (fix round 2 alone): PASS, no finding. 600 random outputs against its own model: both notices always listed, every cap held; answers without a notice byte-equal to `75423b1f`; 5 mutants, all killed.

## Security red team
- Run 1, head 77366bd1: PASS WITH FINDINGS (0 High, 2 Medium, 2 Low). Attacks: 55 statements at the gate, 10,902 fuzzed documents, 25 rounds of leaving clients.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| RT-1 | Medium | a | V1. |
| RT-2 | Medium | e | A recipe of 5.5 KB took the sidecar to 1.5 GB: every frame was written as text before the room was looked at. Written only until the room is used now: `test_run_bounds.py::test_no_cell_is_written_that_the_answer_has_no_room_for`. |
| RT-3 | Low | e | A place repeated a key of any length. One `pointer` for both edges cuts each part to 100 characters: `test_the_place_of_a_wrong_input_is_short`. |
| RT-4 | Low | c | An `id` can spell a sentence. Stated as a limit in B.7 and in `test_dashboard_tools.py`. |

- Remark: B.7's "Agent limits" points to BC16 for the `steps` tables.

## Decisions, fix round 1
- **Turns, not shares** (agent): one row more for each card whose next row fits. It needs no order of the cards and no second pass, and it uses up a cap before it leaves a row out, whichever of the two is met.
- **`ANSWER_TOO_LARGE` is a code of its own** (agent), since `RECIPE_INVALID`'s sentence, its next step and its `see` all speak of a mistake to correct.
- **RT-2 stayed contained** (agent): only `_Answer._rows` changed, so no lower cap for AI apps was needed. The room only shrinks from card to card, so a later card of the same frame never needs a row the earlier one did not write. The answers for what fits are the same: the older tests of the caps are unchanged.
- **Measured** (agent; Linux, Python 3.13, the peak resident memory of the test process, about 97 MB before the run):

| Recipe | Before | Now |
|---|---|---|
| The red team's (16 columns of `(x+i)*1.2345678901234e-300`, 10,000 rows, 23 sorts), the window | 1,497 MB | 357 MB (58.6 MB answered, the same bytes) |
| The same, an AI app | 1,497 MB | 205 MB |
| The same, two at once, the window | not measured | 488 MB |
| 60 sorts of 54 short numbers, the window / an AI app | 529 / 447 MB | 530 / 448 MB |

  S2514's 1,136 MB (a full SQLite heap, `printf` and the widest row, two runs) was not measured again; its widest row alone took 631 MB, two at once 712 MB.
- **A stated limit**: short numbers cost more as Python texts than as JSON, so the last row of the table stays; the memory of the frames (64 MiB) bounds it.

## Hand-off, fix round 1
- Tests first, on 77366bd1's code: 10 failed, 55 passed in `test_run_agents.py` and `test_run_bounds.py`. One case, a row that never fits, first failed for the test's own SQL, and was rewritten after the fix.
- Checks with their must-not-pass tests: the tables above.
- Self-mutation, on the changed lines, the unmutated code first: 30 mutants, 27 killed at first. The three survivors (the issues' bytes beside the rows', all the room for the option lists, the issues of a card that was cut) got stronger tests and are killed (run again, 3 of 3).
- The async-edge review list names `app.domain.errors.pointer` where it named the two copies it replaces.
- Contracts: the error `ANSWER_TOO_LARGE`; words of `CardOut`. New regexes, population: none.
- Rows filed: none.

## The owner's choice on R2-1
- Options note: the owner was asked, with a simplify option (2026-12-31). Asked: "BC6c: an AI app might not be told that the ledger changed while its dashboard was running. The first fixes introduced this. It takes a ledger with errors, a change at that very moment, and about 167 or more cards with deliberately awkward text. The answer still says that a second notice was left out, but not which one. A. Always list the notices about the ledger first (recommended): a small change with a test and a short review. B. Leave it: land now, with this recorded as a known limit. It's very unlikely in real use. C. Simplify: give the dashboard's own notices a fixed share of the answer again, as before the fixes. This also closes the gap, but undoes part of the fairer sharing." Answer: "A,A,A" (three questions were asked together; the second A is this one's).

## Decisions, fix round 2
- **Only the two notices of the ledger go first** (the owner's A): known by their codes, which nothing but `_of_the_ledger` gives, and at most one of each. Their bytes come out of the issues' own quarter, so no cap moves; every other issue takes its turn as before. The window's answer is not touched.

## Hand-off, fix round 2
- Test first, on 75423b1f's code: `test_the_ledgers_notices_are_listed_whatever_the_cards_say` (the verifier's 199 cards) failed with `["LEDGER_ERRORS"]`. It also holds the issues' quarter and the MiB; `test_the_ledgers_notices_are_paid_from_the_issues_part` holds both to the byte at 80 budgets.
- Self-mutation, on the changed lines, the unmutated code first: 8 mutants, 6 killed at first. One survivor (the dashboard's other issues dropped) got a stronger test and is killed. The other is equivalent: with `STALE` left among the other issues it is the first of them once `LEDGER_ERRORS` is taken out, so it has the very first turn and the same place in the list.
- Contracts, new regexes, population: none. Rows filed: none.

## Retro
- Build 60 min, fix 55 min, 3 verifier rounds, 1 red team, findings 0H/4M/10L. Cheaper gate: a random comparison of the AI app's answer with the window's, `check_only` too, in the slice's own tests would have found V1 and V2. Process checks: check_fix_rounds 1 catch / 0 false positive (a heading before the options note)
