# S1020: the contract tests' plants write UTF-8 (backend-windows red since S1018)

## Brief
- Goal: make `backend-windows (rest)` green again. Since S1018 every plant into `app.boot.core` fails on Windows only (`test_planted_violation_breaks_its_contract[app.boot.core-…]`, `test_each_forbidden_entry_is_enforced[app.boot.core-…]`): lint-imports reports no contract at all. Diagnose with evidence; fix the contract if it is a real hole on Windows, else the test.
- Diagnosis (evidence below): the test's planting, not the contract. `kept()` reads the real `app/boot/core.py` as UTF-8 and `plant()` writes it back with `Path.write_text(text)` and no encoding, which is the locale's code page on Windows (cp1252). The boot core's docstrings carry `§` (U+00A7), which cp1252 writes as the single byte `0xA7`; the file is then not UTF-8, and grimp's reader (Rust) panics building the decode error (`PanicException … TypeError('function takes exactly 5 arguments (1 given)')`), so lint-imports exits 1 before checking any contract: an empty report, the Windows log's exact shape (its header and nothing else; the log also shows `§` as `�`, the same mismatch in pytest's own output). `app.boot.core` is the only module in `KEEP_TEXT`, the only plant that copies a real file's text, so the other contracts' plants (ASCII literals) pass there.
  - Reproduced on macOS: the plant written under `LC_ALL=en_US.ISO8859-1 PYTHONUTF8=0` gives an ISO-8859 file and lint-imports exits 1 with the panic and an empty report; the same plant written as UTF-8 reports "The boot core imports no I/O itself … BROKEN (1 ignored import)".
  - Windows emulated on macOS (`LC_ALL=en_US.ISO8859-1 PYTHONUTF8=0`, `-k boot`): the base's tests (a `git archive` of 6c80ba9d, `PYTHONPATH` at its `backend/src` and `backend`, `app.__file__` and `tests.__file__` in that tree) fail exactly the 15 boot-core plants the Windows log fails (2 + 13); with the fix all 20 selected pass.
  - Not a contract hole: the real tree is UTF-8 on every platform (git checks out the bytes), and grimp decodes UTF-8 whatever the locale; `test_contracts_hold_on_the_tree` and every other contract's plant pass on the same Windows run.
- Implements: ARCHITECTURE.md §2.4 rule 3 and its exception (BL-1064; S1018); EP-29 (the plants are the contract's must-not-pass tests).
- Capabilities: none (test infrastructure).
- Invariants touched: INV-12 (layering; its enforcement's tests run on Windows again).
- Kind: tooling (a guard test of the backend's import contracts, run by the pre-push hook and CI); Light, one verifier round.
- Risk class / lane: Low / light.
- Acceptance tests: `test_a_plant_keeps_the_text_in_utf8` (new, `backend/tests/architecture/test_contracts.py`): `plant()` and `kept()` run in a child with `-X warn_default_encoding -W error::EncodingWarning`, so a default (locale) encoding fails on every platform, not only where the locale is not UTF-8, and (verifier F-1) the child translates newlines as Windows does (the pure-Python `io` with `os.linesep` "\r\n"); the planted file's bytes must be the text's UTF-8 with `\n`. Fails on the base (EncodingWarning from `plant`'s `write_text`). The Windows run of the existing boot-core plants is the end check (the orchestrator starts CI).
- Expected doc impact: none (no doc names the helper).
- Neighbours: every helper in this file that writes or reads text (`plant`, `kept`); other architecture tests' `write_text` calls plant ASCII literals only (`test_async_edge.py`, `test_fixme_marker.py`), so they cannot hit this; noted, not changed.
- Open questions: none.

## Decisions
- Fix the test helper, not the contract: the contract holds on Windows (diagnosis above). (agent, 2026-12-19)
- No lint guard for the class: ruff's `unspecified-encoding` (PLW1514) is preview-only in the pinned ruff 0.17.0, and with preview on it does not flag `(pkg / name).write_text(text)` (the receiver's type is not inferred; checked on this file: "All checks passed"). The new test pins the helper instead. (agent, 2026-12-19)

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse, each with its must-not-pass test: no product check changes; `plant()` now writes UTF-8 with `\n` → `test_a_plant_keeps_the_text_in_utf8` (a default-encoding write fails it; a write without `newline="\n"` fails it, F-1).
- Self-mutation: tooling, optional; not run.
- Population: `KEEP_TEXT` is the one place a plant copies a real file's text (one module, `app.boot.core`).

## Verifier
- Round 1, head bd77d05e: PASS WITH FINDINGS.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F-1 | Medium | c | The new test failed on Windows: `write_text` without `newline=` writes `\r\n` there, so its byte comparison was false. Fixed: `plant()` writes with `newline="\n"`, and the test's child translates newlines as Windows does (red before the fix, `...import os\r\n`); the verifier's emulation now prints True. |

## Retro
- Build 40 min, fix 10 min, 1 verifier round, findings 0H/1M/0L. Cheaper gate: run a portability-sensitive test under the emulated Windows locale and line endings (Latin-1 locale, `_pyio` with `os.linesep` "\r\n") before hand-off. Process checks: none fired.
