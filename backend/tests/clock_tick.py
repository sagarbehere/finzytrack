"""A folder made again after the kernel's clock moved on (S2508; the engine's tests hold the same helper, since the two
packages share no code).

Linux may stamp a new folder's creation time from a clock that moves once a tick (1 to 10 ms by the kernel's build).
Measured on kernel 6.8 at 1000 Hz, ext4: a folder removed and made again within one tick got the same inode number and
the same creation time in 385 of 400 tries, and in none once 1 ms had passed. A test that replaces a folder waits here
first, so it checks the identity rule and not the kernel's clock."""

from __future__ import annotations

import os
import sys
import tempfile


def wait_past_a_tick() -> None:
    """Return once the clock Linux stamps files from has moved on: a scratch file touched again gets another time. A
    folder made after this has a later creation time than one made before it. Elsewhere nothing to wait for: macOS
    never reuses the inode number, and Windows' identity is the file ID."""
    if sys.platform != "linux":
        return
    with tempfile.TemporaryFile() as probe:
        fd = probe.fileno()
        start = os.fstat(fd).st_ctime_ns
        while os.fstat(fd).st_ctime_ns == start:
            os.utime(fd)
