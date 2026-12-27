# S2002: S2001's agent balance-check test keeps the file's line ending (Windows CI)

## Brief
- **Goal:** make the manual CI run on `lane/accounts` green again. The manual run on de5ccaa6 (S2001 landed) failed on backend-windows (rest): `tests/mcp/test_agent_applies_real_engine.py::test_s2001_an_agent_records_a_balance_check_on_the_real_ledger` expected the added lines `b"\n2026-12-02 balance Assets:Pocket  100.00 USD\n"` and got the same text ended by `\r\n`.
- **Diagnosis (agreed by the evidence, not an owner-reported bug):** the test's expectation is wrong, the product is right. The rig boots on the demo copy whose root file `main.beancount` git checks out with CRLF on the Windows runner (no `-text` attribute for the demo; S0247 found the same, `newline_of` in `tests/ops/test_operations_real_engine.py`); the rig appends its own LF lines (`OURS`) to it. The engine's insert keeps the file's own ending, read from its first line (`engine/src/ledger_engine/ledger/core/source_edit.py:310`, `newline = "\r\n" if lines and lines[0].endswith("\r\n") else "\n"`), the rule S0247 and the engine's own CRLF tests (`engine/tests/ledger/test_source_edit.py`, the D1 corpus case `crlf`) pin. So on a CRLF root the check is written with CRLF: right. The other byte-exact real-engine tests already derive the ending with `newline_of` (`tests/changes/test_apply_real_engine.py`, `tests/accounts/test_propose_check_real_engine.py`); S2001's new test was the only one that hard-coded LF (checked: the only `b"...\n"` byte expectation in S2001's test diff). The insert lands after the file's final newline, so S2000's no-final-newline handling is not involved.
- **Fix (test only):** the test runs on a rig whose root file has one line ending throughout, LF and CRLF as two params (`rig_newline`, same on every OS), and its expected bytes take the ending from the file (`newline_of`). The CRLF param reproduces the Windows failure on macOS on the base.
- **Vertical design:** none (a CI fix of S2001's test). No screen: the board check does not apply.
- **Implements:** S2001's acceptance test as intended; engine newline rule (ADR-0009 splicing, S0247).
- **Capabilities:** CAP-RECON-MCP (its test only).
- **Invariants touched:** none changed (the test carries INV-13/22/23 marks by module, unchanged).
- **Kind:** test-only change of shipped product code's test. **Weight:** Light (PROCESS.md §3 table; risk class Low: "test-only changes": verifier on the diff).
- **Risk class / lane:** Low / light.
- **The bytes it protects:** none (no write path changes).
- **Mechanism questions:** no mechanism added or hardened.
- **Acceptance tests:** `test_s2001_an_agent_records_a_balance_check_on_the_real_ledger[lf]` and `[crlf]`; the `[crlf]` case with S2001's assertion fails on the base de5ccaa6 (below).
- **Neighbours:** none (no mechanism).
- **Expected doc impact:** this journal only.
- **Open questions:** none.
- **Not this slice's:** the same run's repo-checks failure (`test_git_isolation:TheHookClearsGitsEnvironment`, git's `maintenance.lock`) is the known flake BL-1509 on `lane/import`.

## Decisions
- **D1 (agent):** fix the test, not the product: the product writes CRLF lines into a CRLF file, which is the engine's rule. Rejected: write the fixture as LF on every OS only (cheapest, but it would hide the Windows shape from the macOS run); the two params keep both shapes on every OS.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse: none added or changed (test only). The test's must-not-pass: a product that wrote LF lines into a CRLF file fails `[crlf]` (expected ending taken from the file).
- Base failure (IMP-0128): a `git archive` of de5ccaa6 in the session scratchpad, the new fixture with S2001's old assertion, `PYTHONPATH=<tree>/backend/src:<tree>/engine/src`, `app.__file__` in the tree: `[crlf]` FAILED with `assert b'\r\n2026-12...00.00 USD\r\n' == b'\n2026-12-0... 100.00 USD\n'` (the CI's error), `[lf]` passed. With the new assertion in the checkout: the module's 9 tests passed.
- Self-mutation: not applicable (no check guarding data; test only).
- Population: S2001's test diff searched for byte expectations ending in a bare `\n`: one, this test.
- Gates at 5115fc86 (the hand-off): meta-tests (1253), `check_invariants`, `check_capabilities`, `check_generated`, pyright on Darwin, Linux and Windows for `backend/`, the backend suite (12216 passed, 17 skipped, 11 xfailed): green.

## Verifier
- Round 1, head 5115fc86: PASS WITH FINDINGS. Attacks: 7 (the diagnosis against `source_edit.py:310` and the engine's CRLF tests; the engine mutant "always LF" fails `[crlf]` in a tree with its own engine venv; S2001's other tests checked for the same shape, none; `[lf]` on Windows; a mixed-ending root).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Low | c | Nothing tied the fixture's param to the root's bytes, so a `with_newline` that ignored it made `[crlf]` a second LF run. Fixed (test only, no new round): the `Rig` carries the param and the test asserts `nl == rig.newline`; the verifier's mutant (`with_newline` returns `data`) now fails `[crlf]` (`assert b'\n' == b'\r\n'`), `app.__file__` in the mutant tree. |

## Retro
- Build 25 min, fix 5 min, 1 verifier round, findings 0H/0M/1L. Cheaper gate: a byte-exact real-engine test that hard-codes `\n` against checked-out demo bytes could be refused by a small test-lint rule (use `newline_of`), but one sighting since S0247 does not pay for it yet. Process checks: privacy scan 0 catch / 1 false positive (a CI run ID read as an account number).
