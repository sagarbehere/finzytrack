# S0247: the manual CI run green again, and CI after each landing

## Brief
- Goal: make `.github/workflows/ci.yml` green on `next` again (backend-windows, backend on Linux, engine-windows, frontend), find each root cause and say whether it is a test-rig or a product defect on Windows; fix the escape that let the run go red unseen for a week (PROCESS.md §9, "every escape becomes a gate").
- Vertical design: none.
- Implements: ADR-0060 (amended 2026-12-06), PROCESS.md §3 step 7 and §6 (IMP-0111); BL-0424.
- Capabilities: none changed.
- Invariants touched: none changed. INV-tagged tests changed, each to run truly on Windows, none weakened, skipped or quarantined: `tests/workspaces/test_applies.py` and `tests/changes/test_apply_real_engine.py` (INV-13, INV-01), `e2e/shell.spec.ts:205` (INV-33, strengthened).
- Kind: tests and process docs only; no product file changes. Each fix is a test-rig fix: **Light (tooling, one verifier round)**. If CI shows a product defect on Windows, its fix gets its own weight here before it is made (a read-path fix Light, a write-path fix Full).
- Risk class / lane: Low / light.
- Escape: `backend-windows` last passed in the run on 33449ba9 (2026-11-29). CI runs only by hand (ADR-0060) and every gate runs on the owner's Mac, so S0228 to S0246 never ran on Windows or Linux. The run of 2026-12-06 on c8515a00: backend-windows 314 failed, backend 1, engine-windows 1, frontend 1.
- Root causes (from the tracebacks and the code; the failure log is in the orchestrator's scratchpad):
  1. **Test rig (most of the ~300):** five rigs published the mirror by `symlink_to` a `current.db` link and swapped it by `rename` (`tests/transactions/support.py`, `tests/api/test_ledger_errors_route.py`, `tests/api/test_version_route.py`, `tests/ops/test_dispatcher.py`, `tests/query/test_query_ops.py`). On Windows the product's `pin` reads only the pointer file `current.txt` (S0130, publish.md §7; `test_pin_windows.py` pins it), so every read was `not_published` → `MIRROR_UNAVAILABLE {gone}`; the swap's `rename` over an existing name is `WinError 183` on Windows. Every test built on these rigs (transactions, accounts, changes, query, version, MCP tools) failed before reaching its subject. Not a product defect: the product on Windows publishes and reads the pointer form.
  2. **Test rig:** `tests/platform/test_rebuild_job.py`'s stamps `FP`, `FP2` named the POSIX root `/L/main.bean` while the target's root is `host(...)` (`C:\L\main.bean` on Windows), so the focus check saw two different files and asked the fake engine to identify them (unscripted: `INTERNAL`); all of `test_check_job.py`.
  3. **Test rig:** `chmod(0)` takes nothing away on Windows (it sets only the read-only attribute), and `FileCalls` hooks only the trail's POSIX form (Windows runs `WinCalls`, S0246): `test_applies.py` (rt1, rt1b, the list, r1, f2) and `test_apply_real_engine.py` rt1 saw no fault and answered `applied`.
  4. **Test rig:** the demo ledger is checked out with CRLF on the Windows runner (git's conversion), and the engine keeps a file's own line ending (`source_edit.py`), so the dinner is written with `\r\n`; two real-engine tests asserted `\n`.
  5. **Test rig:** `test_main.py` S0232 compared the run file's pid with the started process; on Windows a venv's `python.exe` is a launcher whose child serves, and the product records the serving process (`os.getpid()`), which is right.
  6. **Test rig:** `test_gates.py` read source files in the locale's encoding (cp1252 on Windows); `UnicodeDecodeError`.
  7. **Test rig (engine-windows):** `engine/tests/test_open_ops.py` asserted the macOS answer `drives == []`; every Windows drive is `best_effort` by design (`handles.DriveKind`, S0212). The orchestrator's note named `test_windows_cloud.py:301`; that line is a warning, the failure is `test_open_ops.py:223`.
  8. **Test rig (backend on Linux):** `test_encoder.py::test_RT2` built cells of exactly 250 000 characters, the value limit. SQLite's `printf` answers NULL, silently and without an error, for a text that does not fit the limit (checked here: 250 001 gives NULL); where the edge falls is SQLite's own, so on the Linux runner the cells came back small and no cap was hit. The test now uses 249 000 (still 16 MB a row against the 1 MiB cap) and its assertion prints the row count and widths. Stated as a hypothesis until the next run: the Linux interpreter's SQLite could not be run here.
  9. **Flake (frontend), first sighting:** `e2e/shell.spec.ts:205` pressed Tab five times right after a reload and Enter without checking focus; once in CI the Enter landed elsewhere (272 kept). 30 of 30 passed locally on the old test (load 1.6). Named here (PROCESS.md §9); the test now waits for the shell (the Accounts link, `settled`) and asserts the edge is focused before Enter, so a second sighting says where focus went.
- Acceptance tests: the failing tests of the run of 2026-12-06 on c8515a00 green on the Windows and Linux runners; locally (macOS) every touched test still passes. Tests-first: the changed tests failed on the base on Windows (the run is the evidence); on macOS they pass before and after (the rigs' macOS form is unchanged).
- Expected doc impact: IMPROVEMENTS.md IMP-0111, PROCESS.md §3 step 7 and §6, ADR-0060 amendment, backlog BL-0424, backend/CLAUDE.md (the helpers).
- Neighbours: no product mechanism added; the helpers `tests.mirror.support.publish`/`unpublish` and `tests.platform.trail_faults` are used by every rig that needed them (inventory below).
- Which real setup needs this, and can a policy forbid the rest? Windows and Linux are supported OSes; nothing to forbid. Family history: the Windows rigs were last fixed in S0131 and S0186 (each one round).
- Open questions: none for the owner.

## Decisions
- The rigs publish in this OS's form through one helper instead of skipping on Windows: the tests behind them are of operations, not of the link form, and run on Windows now (agent).
- An unreadable folder or record on Windows is one held open sharing nothing (another program holding it), not an ACL deny: the trail's folder open asks `FILE_LIST_DIRECTORY` and its record open `GENERIC_READ`, both refused with a sharing violation (`EBUSY`, a passing error), and no privilege or ACL state of the runner can bypass it (agent).
- The pid check accepts the started process or its children on Windows only; on POSIX it stays exact (agent).
- The prevention is a process rule, no check script (the orchestrator's instruction; PROCESS.md §9 freeze exception for a real escape, IMP-0107).

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse: none added or changed in product code. The test helpers: `unreadable` and `trail_with` are must-not-pass-tested by the tests that use them (if either did nothing, rt1, rt1b, the list, r1 and f2 would see `applied` or no listing and fail); `publish` by every rig test (no current entry → `MIRROR_UNAVAILABLE`); `serving_pids` by S0232's test (an unrelated pid fails).
- Self-mutation: not run (tooling, optional; no guard of real data or privacy touched).
- Population: the rigs found by `grep -rn 'current\.db' backend/tests` (5 rigs fixed; `tests/mirror/test_files.py` keeps its link-form skip, LINK_FORM, with the pointer form in `test_pin_windows.py`) and `grep -rn 'chmod\|FileCalls(' backend/tests/workspaces backend/tests/changes backend/tests/transactions` (6 call sites fixed; `test_trail_files.py` is POSIX-form only by design, TRAIL_POSIX). Failures in the run of 2026-12-06 on c8515a00's backend-windows log: 194 failure sections read (122 `MIRROR_UNAVAILABLE {gone}`, 3 `WinError 183`, 69 others, each traced to causes 1-6); 287 `FAILED` lines (the summary's 314 counts parametrized ids the log cut). The 3 `test_trail_windows.py` failures were fixed by S0246's round 2 (468a10c3).

## Verifier

## Retro
