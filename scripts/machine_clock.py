"""One clock that every process on this machine reads alike (S1033 fix round 2, V2-1).

The heavy-run gate's monitor writes pause spans that another process, the pre-push hook's check timer, reads, maybe
under another Python. `time.monotonic()` is not that clock: Apple's /usr/bin/python3 (3.9) starts it near zero in
every process. This reads the kernel's clock directly: `CLOCK_UPTIME_RAW` on macOS (seconds since boot, not counting
sleep, as `time.monotonic()` in Homebrew's Python) and `CLOCK_MONOTONIC` on Linux (seconds since boot). Both are the
same in every process and interpreter on the machine. Elsewhere (Windows, where no gate runs) `time.monotonic()`.

Usage: python3 scripts/machine_clock.py   (prints the clock, for a hand check across interpreters)
"""

from __future__ import annotations

import sys
import time

_CLOCK = getattr(time, "CLOCK_UPTIME_RAW", None) if sys.platform == "darwin" else getattr(time, "CLOCK_MONOTONIC", None)


def now() -> float:
    """Seconds on the machine-wide clock."""
    return time.clock_gettime(_CLOCK) if _CLOCK is not None else time.monotonic()


if __name__ == "__main__":
    print(repr(now()))
