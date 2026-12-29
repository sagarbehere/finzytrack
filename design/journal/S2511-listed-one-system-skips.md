# S2511: an enforcement test that needs one system may be skipped on the others, by exact name

## Brief
- Policy question (PROCESS.md §3.1): a loosening of a gate, put to the owner before coding and approved with its text (IMP-0149): "An enforcement test may be skipped at a push only if it is listed by its exact name with the one system it needs, and the push runs on another system. Every other skipped enforcement test fails the push."
- Goal: a full push from Linux passes when everything that can run there ran. At b3573d6b it was refused for three macOS-only firmlink tests (`test_oracle_copies.py` two, `test_dev_launch.py` one).
- Vertical design: none.
- Implements: IMP-0149; S0105 (BL-0078) otherwise unchanged.
- Capabilities: none.
- Invariants touched: the proof that enforcement tests ran (every `enforced` row); the three tests are INV-24's area.
- Kind and weight: tooling that guards real data; Light, with a fresh round after any fix (PROCESS.md §3.5).
- Write path: none.
- Dependencies added: none.
- Boards: none.
- Acceptance tests: `scripts/tests/test_check_invariants.py::EnforcementTestsRan`: `test_a_listed_test_may_be_skipped_only_on_another_system`, `test_the_real_list_is_the_three_the_owner_approved`.
- Inferences: none. The system is `sys.platform`, the test the exact name in the runner's report.
- Expected doc impact: GATES.md, IMPROVEMENTS.md, the hook's comment, the script's docstring.
- Neighbours: the checks that each defined test appears in the report, and that a file ran a test: unchanged. The static scan of switched-off tests: unchanged.
- Open questions: none.

## Decisions
- The list is code in `check_invariants.py`, not a mark in the test file, so a test cannot exempt itself (agent).
- Orchestrator A agreed that this lane makes the change; `next` takes it at the lane merge.

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Checks, each with its must-not-pass test: a listed test skipped on its own system; another test of the same file; another test beside a listed one; a longer name; the same name in another file → the first acceptance test. The list itself → the second, which also reads that each test is skipped by the firmlink condition alone.
- Self-mutation: not run (optional on tooling).
- Population: the three skips named by the push's own report.

## Verifier
- Round 1, head 48500157: PASS WITH FINDINGS (0 High, 0 Medium, 0 Low, 1 Info). Attacks: 7 (every other enforcement test skipped, 1,957 cases on each of three systems, none passed; near names; duplicates; a listed test absent or failing; this machine's own report; 5 mutants killed).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| I1 | Info | c | A backend or engine line would excuse two classes' tests of one name. No such line exists; the limit is stated beside the list. |

## Retro
- Build about 20 min, fix 2 min, 1 verifier round, findings 0H/0M/0L (1 Info). Cheaper gate: a full push from Linux when the Linux machine was planned. Process checks: privacy scan 0 catch / 1 false positive (a macOS folder name in a comment)
