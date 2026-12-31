# S1522: Import's tests keep one app per test

## Brief
- **Policy question:** none: test code only, no mechanism of the product and no outcome reported.
- **Goal:** Import's tests take a fraction of their time, most of all on the Windows runners (42 of the import group's 60 minutes), and prove what they proved.
- **Vertical design:** none.
- **Implements:** S1521's hand-off ("Seen while building").
- **Capabilities:** none. **Invariants touched:** none.
- **Kind and weight:** a tool (the tests; every CI run and agent); Light, verifier.
- **Write path:** none. **Dependencies added:** none.
- **Not here:** `backend/tests/transactions/support.py` (BL-1568: the other orchestrator's); product code; tests changed in what they assert.
- **Acceptance tests:** `backend/tests/importing/test_one_app_per_test.py`. *Must not pass:* an app built at every call; one kept past its test, passed or failed; one shared by two rigs; a restart that gives the same app. Beside them: the same test IDs and outcomes before and after, and Import's mutants still killed.
- **Neighbours:** the rigs that derive from `SessionRig` elsewhere (the Transactions draft's; `tests/architecture/test_stage_request_id.py`), and the child processes of `test_match_cost.py`: unchanged, an app per call. What a call leaves running at its end (`tests.served_loop`) is still waited for by `backend/tests/conftest.py`.
- **Expected doc impact:** none but the backlog.
- **Open questions:** none.

## Decisions
- **A rig keeps two apps, not one** (agent): the window's and its AI apps', built as before (the second without the hand routes).
- **What an app holds from call to call was read, not assumed** (agent): the routes and tools (built once, never changed), `McpServer`'s count of running agent calls, and the set of key-use writes under way. The container, with the workspace's queues, the kept answers and the session store, is the rig's; the callers' challenges are the test module's (`tests.api.support`). Both outlived the app before this slice too, so an app built per call never was a restart of anything else.
- **The context is opened by the folder's `conftest.py`** (agent), not by the rig itself: it closes the apps of a failed test too, and leaves the rigs of other folders as they were.
- **"Closed" means let go, and refused afterwards** (agent): an app is served in these tests, as in the product, without a lifespan, and opens nothing of its own.

## Tests that mean an app started again
Asked for by name (`SessionRig.restart_app`). Found by reading every test of the folder that rewrites a file of the import, patches a stored format or the code an earlier build ran, replaces the container's workspace, or speaks of a restart, a retry, or another build (searched for by those words and calls), against the list of what an app holds. None would answer otherwise without it today.

| Test | Why |
|---|---|
| `test_drafts_totals.py`: `test_the_opening_of_a_file_read_by_an_earlier_build` | the import's file as an earlier build left it, then this build |
| `test_stage_rows.py`: `test_a_repeat_of_a_file_an_earlier_build_read_is_answered` | the same |
| `test_import_currency.py`: the tests that use `staged_only` | the same |

Read and left as they are: the older-build tests of `test_drafts_decide.py` and `test_drafts_update.py` (they ask the store, no app); the damaged sessions of `test_session_operations.py` (the damage comes before the first call, or while the app runs); its two tests of a workspace opened again (they call the dispatcher over a new `WorkspaceContainer`); a stop in the middle of a read (the container's open ends, the app goes on); the renamed AI app of `test_caller_rename.py` (the user renames it while the app runs); retries after a lost answer (the same app answers).

## Hand-off
Built: `KeptApps` and `one_app_per_test` (`backend/tests/importing/session_support.py`), opened by `backend/tests/importing/conftest.py`; `SessionRig.restart_app`, `http` and `post_text` (for the two tests that built an app to send a body as written); S1521's own `OneApp` is gone.

- **Checks and their must-not-pass tests** (`test_one_app_per_test.py`): an app per call, `test_a_rig_builds_one_app_for_the_window_and_one_for_its_ai_apps`; an app of another rig, or the same after a restart, `test_a_restart_and_another_rig_each_get_an_app_of_their_own`; an app kept past its test, a failed one too, `test_an_app_is_closed_when_its_test_ends_and_when_it_fails`; a folder whose fixture is gone, `test_the_folders_fixture_has_opened_this_test`.
- **Before and after** (`tests/importing`, serial, 17174eed and e0a64265, by test ID from the two JUnit files): the same 2,964 IDs, all passed in both, none gone, none skipped; 4 new, this slice's.
- **Times** (serial, this machine, other agents' runs beside it, so the CPU seconds are the ones to compare):

  | File | Tests | CPU before, s | CPU after, s |
  |---|---|---|---|
  | `test_stage_rows.py` | 155 | 168 | 85 |
  | `test_drafts_decide.py` | 58 | 206 | 30 |
  | `test_drafts_update.py` | 60 | 105 | 42 |
  | `test_drafts_totals.py` | 18 | 41 | 19 |
  | `test_session_operations.py` | 20 | 25 | 20 |
  | the five | 311 | 545 | 196 |
  | the folder (user CPU, child processes included) | 2,964 | 1,179 | 860 |

  The folder's clock time was 22 min 10 s before and 17 min 17 s after. On Windows it is not measured: the next CI run says.
- **What is left:** each test still builds its app once (0.36 s): in the five files over half of what remains. An app per process, its container asked for per test, would take that too; it is a further step, since a test would then share an app with others.
- **Mutants of the earlier slices, rerun with these tests:** every mutant of S1516 to S1521 on `app/importing` whose text is still in the code, 136, on e0a64265 (S1515's are of the store, whose tests this slice does not touch): 133 killed. The 3 survivors are not this slice's: the store asked with the revision just read (equivalent, S1517); the order of `needs` as stored (equivalent since S1517: `shown_status` puts `review` last); and who made a decision, dropped when a file opens it again (`by-lost`), which survives on 17174eed too: nothing reads the maker of an opened decision.
- **New regexes:** none. **Population:** none claimed.

## Verifier
- Round 1, head bd1fa72a: PASS, no findings.

## Retro
- 1 verifier round, no fix round, findings 0H/0M/0L. Cheaper gate: a look at the slowest tests' profile when the Windows import group first grew; the app built at every call was there since S0307.

## Landing
- Verified head: bd1fa72a (PASS, no findings). Landed with S1521 and S1523 as one stack.
