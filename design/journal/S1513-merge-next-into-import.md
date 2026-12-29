# S1513: lane/import merges `next` (64f3fe24)

## Brief
- Policy question (PROCESS.md §3.1): none; a merge adds no mechanism and no write outcome. What a resolution infers that neither side states is listed under "Inferences" below.
- Goal: an integration merge of `origin/next` at 64f3fe24 into `lane/import` (f4d2a9be; merge base 2b06299b, S1504's; `next` 188 commits ahead, the lane 125), as a merge commit (no rebase, no force push), per shared-layer §7.2, both sides' behaviour kept. It brings the usable-core queue's row 1 (S1040): BL-1130's fix (S1037), Θ2 P1 part 1 (S1038), lane/accounts' AC1c with `last_line` (S0325), and with them one caller identity (S1035), `is_ai_caller` / `is_ai_app` (S1048), each save error's outcome (S1052), the process rewrite and its new gates (`check_fix_rounds.py`, IMP-0148).
- Vertical design: none (a merge).
- Implements: shared-layer §7.2, §2.1 (OQ-1 B's `writes="config"`), §2.8 (session format 2); S-K-ai-app-keys §10.
- Capabilities: none changed.
- Invariants touched: INV-12 (layering, `lint-imports`), INV-17 and INV-21 (the session file's formats), INV-19 (generated files), INV-22, INV-24.
- Kind and weight: product code, an integration of landed work, Light, as S1504. Product code changes only where the lane's code meets a rule of `next`.
- Write path (PROCESS.md §3.2): none (no ledger or engine code differs from `next`'s).
- Dependencies added: none (`next` changes no lockfile; the lane's stay).
- Boards: none.
- Acceptance tests: both sides' suites; `tests/architecture/test_caller_kind_reads.py`, `test_one_caller.py`, `test_caller_identity.py` over the lane's code; new: `test_s1513_*` in `tests/platform/test_session_store.py` (2) and `tests/importing/test_parse_tabular.py` (1).
- Expected doc impact: backlog BL-0521, BL-1502, new BL-1550; roadmap §1 and §5's lane/import lines; shared-layer §2.1 and §2.8; ARCHITECTURE's slice list and `Llm` row.
- Neighbours: the session store's reads and calls (S1035's codec met by S1500's `earlier` and `full` and S1510's `drafts`); the stage answer book (S1038's app stages, S1506's exempt stages).
- Open questions: none for the owner.

## Decisions
42 files conflicted. The code conflicts not in the table are both sides' additions side by side (imports, `__all__`, the slices' lines in `.importlinter`, `main.REGISTRY`, the mirror's reads, the lists of operations in tests).

| File | `next` wanted | The lane wanted | Kept | Held by |
|---|---|---|---|---|
| `ops/registry.py` (`REQUEST_ID_REUSED`) | an app stage need not declare it: it has no answer book (S1038) | a stage declared `answer_book=False` need not (S1506) | a stage declares it unless either holds | `tests/ops/test_registry.py` (`test_every_stage_declares…`, `test_s1038_a_config_scope_stage…`, `test_only_a_window_only_stage…`) |
| `ops/op.py`, `ai/operations.py`, `secrets/operations.py` | a window-only write with no plan declares `writes="config"` (OQ-1 B); shared-layer named `ai.provider.*` as a later one | eight such stages declaring nothing, so `x-ft-writes: none` | both fields on `Op`; the eight stages declare `config` | `test_s1038_every_config_write_of_the_product_is_window_only`, `test_every_ai_provider_operation_is_the_windows_alone` |
| `ops/fields.py` (`RerunRequestId`) | the same name, for app stages; its words say another body is not refused | the same name, for stages outside the book | one definition, `next`'s words, true of both | `test_an_app_stage_says_a_repeat_runs_again` |
| `ops/context.py`, `ops/dispatcher.py` | `OpContext.app`, the app's ports | `OpContext.ai_provider` | both | `tests/agents/`, `tests/ai/` |
| `importing/operations.py` | one `Caller` (S1035); a caller's kind read only through `is_ai_caller` or `is_ai_app` (S1048) | `PlanCaller`, `as_plan()`, `kind == "window"` at T15's two sites | the lane's code on `Caller`; both sites ask `not is_ai_caller` | the three caller scans; `test_s1513_the_assistant_gets_no_text_of_a_refused_file` |
| `platform/sessions.py` (merged by git with no conflict, read by hand) | session format 2, the owner as the codec's object; a later build's session is not there (S1035) | `earlier`, `full`, `drafts`, a required digest, the import's 64 MiB (S1500, S1510) | both; the three reads take `Caller` and meet formats 1, 2 and later | the two `test_s1513_…` store tests |
| `platform/staged.py` (docstring) | the owner is a `Caller`; the count "by claimed client" (older words) | the count by key id (S1504 F-2) | the lane's words on `Caller`: `count_key` goes by key on both sides | `tests/platform/test_staged.py` |
| `tests/importing/test_ofx_hostile.py` | each shape timed in a process of its own, in CPU time (S1031, S1043) | the same process with the heap frozen (S0338) | `next`'s: a fresh process has no grown heap; the lane's head and header tests kept | `test_the_linear_time_guard_fails_a_quadratic_pass` |
| `mirror/listing.py` | `import bisect` | `from bisect import bisect_right` | the module import | `tests/importing/test_parse_match.py` |
| `tests/mcp/test_encoder.py`, `test_tool_guidance.py` | 30 tools, 44 free-text details | 28 tools, 64 | 32 tools (26 at the base, +4, +2); 68 details (40, +4, +24) | the tests count the registry themselves |

- **Error outcomes (S1052):** none of the lane's 29 codes is one `changes.apply` declares, so none carries an outcome (S1052 round 1: "the outcome only on changes.apply's errors"); the registry refuses a missing one on an apply.
- **`check_fix_rounds.py`:** passes; the lane's journals with a second fix round are on its list of earlier ones.
- **Generated files** regenerated by their generators: `contracts/openapi.json`, `contracts/operations.json`, `frontend/src/api/generated/*`, `design/capabilities.md`.
- **Design documents:** merged sentence by sentence, both sides' facts kept; `next`'s text where it changed a rule (shared-layer §2.1's config writes, §2.8's formats). `design/backlog.md` holds every row of both sides (760) and BL-1550. IMP-0139 to IMP-0148 stand before S1502's superseded proposal.
- **Not done here:** BL-1154 (I8). BL-1502: `next`'s `last_line` is the latest line in the account or below it, the lane's `ledger_ends` the account's own, so swapping them would change an answer; noted in the row. BL-1550 (new): two readers of an `open`'s currencies and of `ofx-bank-id`, and the kinds named twice.
- **Privacy scan, one false positive:** a docstring line of this merge in `ops/op.py` read as a secret assignment; reworded, the rule untouched.

## Inferences (what a resolution assumes that neither side states)
1. `secrets.set` and `secrets.clear` are config writes. S1038 says "a window-only app or workspace config write with no plan"; it names the AI provider, not the secrets file.
2. `ai.provider.test` is a config write, since it records the model's caps in the settings file; the spec says only `ai.provider.*`.
3. An app stage may leave `answer_book` true (`agents.*`) or say false (`ai.provider.*`): both mean "no book" today. When L-workspaces WS1 builds the app's book, the first kind enters it and the second stays out.
4. Import's sessions written by the lane's earlier builds are format 1 as S1035 reads it: the lane changed what a source and a draft hold, never the snapshot's envelope or its owner.
5. S0338's frozen heap is not needed in a fresh process (S1031 did not measure the two together).

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Checks that accept, tag or refuse, each with its must-not-pass test:
  - A stage declares `REQUEST_ID_REUSED` unless it is an app stage or declared outside the book → `test_every_stage_declares_that_a_reused_request_id_is_refused`, `test_s1038_a_config_scope_stage_declares_request_id_reused_too`, `test_only_a_window_only_stage_of_its_own_is_kept_out_of_the_answer_book`.
  - T15: a refused file's first line and titles go to the window only → `test_s1513_the_assistant_gets_no_text_of_a_refused_file` (the assistant), `test_no_rule_fits_and_the_window_alone_gets_the_first_line` and `test_a_rule_without_a_column_count_answers_its_proposal` (an AI app).
  - The import's owner checks (BL-1007) on the one `Caller` → `tests/importing/test_caller_rename.py`, `tests/architecture/test_caller_identity.py`.
  - The session formats at Import's reads → the two `test_s1513_…` store tests.
- Self-mutation: 8 tried, 8 killed, at 91f503f5 (T15's two sites by `kind != "agent"`; the registry's rule without `answer_book`, without the app scope, and never asked; `earlier` with no owner check; `_room` by `!=`; `secrets.set` declaring no write).
- Population: conflicted files, git's unmerged list: 42 (15 backend sources, `.importlinter` among them; 11 backend tests; 2 scripts; 6 generated; 8 design documents). Files both sides changed that git merged alone were read by hand where they are code (`sessions.py`, `errors/registry.py`, `minor_units.py`, `jobs.py`, `api/callers.py`). Backlog rows: 713 on `next`, 653 on the lane, 760 in the union, all kept. Window-only writes with no plan in the registry: 13 (`agents.*` 5, `ai.provider.*` 6, `secrets.*` 2), all `config`.
- New regexes: none.
- This machine: the suites run under `umask 022` (about 50 tests assume it) and, once it was set up, with their temp folder on an ext4 RAM disk. Known failures of the kernel's creation times (two folders made at once get one time) are S2508's, brought in with the fix round.

## Verifier
- Round 1, head 8ae5066e: PASS WITH FINDINGS (0 High, 1 Medium, 3 Low). Attacks: 13 mutants (11 killed; the 2 survivors are V-2), format-1 import sessions through the real operations, the hostile emails' cost by size.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V-1 | Medium | c | `test_every_shape_costs_linear_time[html-attributes]` failed a linear reader (and `[html-style-sheet]` sometimes): it timed glibc giving freed memory back. Now each shape has a process of its own that keeps the memory it frees, in CPU time, under the unchanged bound; must-not-pass `test_the_linear_time_guard_fails_a_quadratic_reader`. |
| V-2 | Low | c | Nothing held the owner rules of `SessionStore.full` and `drafts`. `test_s1513_full_counts_the_keys_own_sessions_never_another_apps` and `test_s1513_drafts_are_read_by_their_owner_and_an_apps_by_the_window`. |
| V-3 | Low | d | shared-layer §2.8 named two stages outside the answer book, the code has eight. §2.8, §2.1's line on app stages and the architecture test's docstring now name them. |
| V-4 | Low | d | BL-0521's joined text lacked a full stop and the lane's rule. Both are back ("A sighting after S1504 reopens this row"). |

## Decisions, fix round 1
- S2508 cherry-picked from `lane/dashboards` (5bf671de, 3acf1e94), no conflict. No test of this lane needs the wait: `git grep` for `rmtree`, `rmdir(` and `rename(` in both packages' tests finds no line on this lane that S2508's tree lacks in a test that makes a real folder again; `tests/importing`, `tests/ai` and `tests/secrets` remove no folder, and the session store's fault tests put a file or a link in the folder's place. (agent)
- V-1: neither proposed form fits both shapes. Sizes above the step work for `html-attributes`, whose step is at a fixed size (the regular expression's block passes 32 MiB between 65,000 and 70,000 attributes); `html-style-sheet`'s moves with what the process freed before (4,900 page faults a call at the large size, none at the small, at 5,000 units as at 20,000). So the timing process tells glibc to keep freed memory (`keep_freed_memory`, `mallopt`), which removes the step for every shape. The bound, the reference and the sizes stay, but `mixed-parts` is timed at 400,000: at 20,000 its 99 parts' fixed cost hid the bytes' (1.8 times for four times the input). (agent)
- The rule's loop is now `linear_time.compare`, one copy for the OFX reader's guard and the email reader's; the OFX guard's sizes, bound and output are unchanged. (agent)

## Hand-off, fix round 1
- V-1's proof: the planted quadratic reader failed each of the 42 shapes in 3 of 3 processes (126 of 126; in a run before it 41 of 42, `html-comment-open` passing on one noisy try, the odds the OFX guard states). On the real reader, 10 runs in a row of both readers' timing tests under `-n auto`: 59 passed each, in 71 to 75 s. The two shapes' ratios in three runs: `html-attributes` 4.8-4.9 (bound 10.4-11.1), `html-style-sheet` 3.9-4.0 (bound 8.0-9.0).
- Self-mutation: 3 tried, 3 killed (`full` counting by caller kind; `drafts` with no owner check; `drafts` to its owner only).

## Retro
- Build about 85 min, fix about 45 min, 1 verifier round, findings 0H/1M/3L. Cheaper gate: a stage that writes a file but declares no write passes every gate of `next`; S1038's rule met the lane's eight only by reading. Process checks: pyright 1 catch / 0 false positive, privacy scan 0 catch / 1 false positive, ruff 4 catch / 0 false positive.
