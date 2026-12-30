"""Why a backend test skips on Windows (S0127, BL-0260), written as the engine's `tests/windows_pending.py`. Since
S0131 (BL-0290) the `backend-windows` CI job runs the whole suite with `pytest -rs`, so each skip prints its reason,
which names one of: a POSIX-only rule (process groups, signals, `flock`, descriptors, `ps`, permission bits, `resource`)
and the Windows tests of the same rule (`tests/platform/test_engine_windows.py`, S0129; `test_pin_windows.py`, S0130);
or the open row that will turn the test on (BL-0296). The engine's write path runs on Windows since S0150 (BL-0087).
`test_engine_client.py` skips whole for the first reason, and its OS-agnostic tests live in
`test_engine_client_spawn.py`, which runs on Windows too (S0129 round 1). These lines also keep the Windows type check
(`scripts/pyright_platforms.py`) at 0 errors.
"""

from __future__ import annotations

from typing import Final

POSIX_SUPERVISION: Final = "POSIX groups, signals, flock, descriptors; Windows: test_engine_windows.py (S0129)"
WINDOWS_ONLY: Final = "the sidecar on Windows (S0129): these tests run on the Windows runner"
NO_SIGTERM: Final = (
    "Windows has no SIGTERM: `terminate()` ends the sidecar at once, with no graceful close; its stop there is BL-0296"
)
LINK_FORM: Final = (
    "the mirror's link form (macOS, Linux); Windows' pointer form: tests/mirror/test_pin_windows.py (S0130)"
)
NO_RUSAGE: Final = (
    "peak RSS through `resource`, POSIX only; the query's caps themselves are tested by the other query tests"
)
NO_RUSAGE_RECIPE: Final = (
    "peak RSS through `resource`, POSIX only; the recipe checker's count limits and answer caps are tested by "
    "the other recipe tests"
)
CASE_FOLDED_ARGUMENTS: Final = (
    "on Windows the argument check compares paths without case, so it refuses `BOOKS` before the boot (exit 2, nothing "
    "written); the boot's own check by identity is the case macOS tests"
)
NO_DESCRIPTOR_LIMIT: Final = (
    "a soft limit of open files (`resource`, POSIX; macOS gives GUI apps 256): Windows has no such limit for sockets; "
    "the cap on waiting connections itself runs there (test_main.py's BL-0449 test of 192 connections, test_serve.py)"
)
NO_FIFO: Final = "Windows has no FIFO in a folder (`os.mkfifo`)"
NO_MODE_BITS: Final = "POSIX permission bits: on Windows `chmod` sets only the read-only attribute"
SHELL_STAND_IN: Final = "the stand-in engine is a shell script"
RESOLVED_CASE: Final = (
    "Windows' `resolve` gives an existing folder its own spelling, so `BUILD/` there is the ignored `build/` itself"
)
TRAIL_POSIX: Final = (
    "the activity trail's POSIX form (descriptors, `FileCalls`); its Windows form runs on the Windows runner in "
    "tests/platform/test_trail_windows.py and over a model of its calls in test_trail_windows_fake.py (S0246)"
)
TRAIL_WINDOWS_MODEL: Final = (
    "the model of the trail's Windows calls is built of POSIX calls; on Windows the real calls run in "
    "tests/platform/test_trail_windows.py (S0246)"
)
TRIM_RACE_WINDOWS_MODEL: Final = (
    "the model of the trail's Windows calls is built of POSIX calls; on Windows the trim's race runs over the real "
    "calls in tests/platform/test_trim_race.py (S0298)"
)
NO_RUSAGE_MATCH: Final = (
    "peak RSS through `resource`, POSIX only; the matcher's bounds (`MAX_PAIRS`, the crowded line) are tested by "
    "tests/domain/test_match.py on every platform (S1510)"
)
