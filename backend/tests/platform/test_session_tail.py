"""The edit log read back to front (`app.platform.sessions._backwards`, `_tail_of`; S1510 fix round 5): every line
exactly as a split of the file gives it, last first, whatever the block size and line lengths, and in memory linear in
the bytes read (a 10 MB line read in 64 KiB blocks once took about 70 times its size: the remainder was copied again
at every block).
"""

from __future__ import annotations

import io
import subprocess
import sys
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.platform import sessions

BACKEND = Path(__file__).resolve().parents[2]


@settings(max_examples=300, deadline=None)
@given(
    st.lists(st.binary(max_size=40).map(lambda b: b.replace(b"\n", b"x")), min_size=1, max_size=12), st.integers(1, 9)
)
def test_the_lines_read_back_are_the_files_lines_last_first(lines: list[bytes], block: int) -> None:
    data = b"\n".join(lines) + b"\n"
    old = sessions.TAIL_BLOCK
    sessions.TAIL_BLOCK = block  # pyright: ignore[reportConstantRedefinition]
    try:
        got = list(sessions._backwards(io.BytesIO(data), len(data)))  # pyright: ignore[reportPrivateUsage]
    finally:
        sessions.TAIL_BLOCK = old  # pyright: ignore[reportConstantRedefinition]
    assert got == list(reversed(lines))


def test_nothing_before_the_start_is_no_line() -> None:
    assert list(sessions._backwards(io.BytesIO(b""), 0)) == []  # pyright: ignore[reportPrivateUsage]


CHILD = r"""
import io, json, resource, sys
from app.platform import sessions
line = json.dumps({"r": 2, "q": "x", "t": ["y" * 100] * 100_000}).encode()
data = json.dumps({"r": 1, "q": "x"}).encode() + b"\n" + line + b"\n"
before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
got = list(sessions._backwards(io.BytesIO(data), len(data)))
assert got[0] == line
print(len(line), before, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
"""


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX resource module")
def test_a_long_line_is_read_back_in_linear_memory() -> None:
    done = subprocess.run(  # noqa: S603 (this file's own child script)
        [sys.executable, "-c", CHILD], cwd=BACKEND, capture_output=True, text=True, timeout=120, check=True
    )
    size, before, after = (int(x) for x in done.stdout.split())
    scale = 1 if sys.platform == "darwin" else 1024  # ru_maxrss: bytes on macOS, KiB on Linux
    assert (after - before) * scale <= 4 * size, (size, before, after)
