"""The email reader's linear-time guard, measured in a process of its own (S1512; S1513's verifier, V-1).

`python -m tests.importing.email.linear_time <shape> [--reader read|quadratic]` (cwd `backend/`) times one hostile
shape and prints one JSON line: `{"shape", "size", "linear": bool, "seen": [[ratio, its reference's, bound], ...]}`,
`seen` being every try. The test (`test_email_hostile.py::test_every_shape_costs_linear_time`) starts one such process
per shape.

The rule, its growth and its bound are the OFX reader's (`tests.importing.linear_time.compare`): four times the input
costs under eight times the CPU time, the bound widened only by as much as `_reference` grew past four.

**On glibc the process keeps the memory it frees (`keep_freed_memory`; V-1).** glibc gives a large block back to the
system when it is freed, and the next call then pays the kernel for the same pages again. Which blocks are large moves
with what the process freed before, up to 32 MiB, so a small input can be spared a cost that a large one pays at every
call, and the ratio measures the allocator. Measured on kernel 6.8, CPython 3.13: `html-attributes` costs 200-230 ns
an attribute up to 65,000 and 740-890 from 70,000 to 320,000 (the regular expression's own block passes 32 MiB there:
0.29 page faults an attribute against 0.01), 16 times for four times the input; `html-style-sheet` about 10 times
(4,900 page faults a call against 0-5). With the memory kept, both cost the same per unit at every size: the reader is
linear. Every other libc is left as it is (neither shape has failed there).

`--reader quadratic` is the guard's own must-not-pass: a pass whose cost grows with the square of the input's length
(`_quadratic`), which the rule must fail. As for the OFX reader (that module's docstring), one try under the bound is
enough to call a shape linear, so the guard catches a quadratic pass in most runs, not in every run."""

from __future__ import annotations

import argparse
import ctypes
import json
import platform
import re
import sys
import zlib
from collections.abc import Callable
from functools import partial

from app.importing.email.core.mime import MAX_EMAIL_BYTES, read_email
from tests import cpu_time
from tests.importing.email.messages import message
from tests.importing.linear_time import GROWTH, compare


def header_bomb(n: int) -> bytes:
    return message([(b"From", b"a@example.test"), *[(b"X-H", b"y")] * n], b"INR 1.00")


def encoded_words(n: int) -> bytes:
    return message([(b"From", b"a@example.test"), (b"Subject", b"=?utf-8?q?a?= " * n)], b"INR 1.00")


def folded_subject(n: int) -> bytes:
    return message([(b"From", b"a@example.test"), (b"Subject", b"a" + b"\r\n b" * n)], b"INR 1.00")


def from_list(n: int) -> bytes:
    return message([(b"From", b"a@example.test, " * n)], b"INR 1.00")


def from_comments(n: int) -> bytes:
    return message([(b"From", b"(a " * n + b"<a@example.test>")], b"INR 1.00")


def type_parameters(n: int) -> bytes:
    return message([(b"From", b"a@example.test"), (b"Content-Type", b"text/plain; " + b"a=b; " * n)], b"INR 1.00")


def boundary_parameters(n: int) -> bytes:
    ctype = b"multipart/mixed; " + b"a=b; " * n + b"boundary=z"
    body = b"--z\r\n\r\nINR 1.00\r\n--z--\r\n"
    return message([(b"From", b"a@example.test"), (b"Content-Type", ctype)], body)


def part_bomb(n: int) -> bytes:
    body = b"--z\r\n\r\nx\r\n" * n + b"--z--\r\n"
    return message([(b"Content-Type", b"multipart/mixed; boundary=z")], body)


def html(n: int, unit: bytes) -> bytes:
    return message([(b"Content-Type", b"text/html; charset=utf-8")], b"INR 1.00 " + unit * n)


def flowed_lines(n: int) -> bytes:
    ctype = b"text/plain; charset=utf-8; format=flowed; delsp=yes"
    return message([(b"From", b"a@example.test"), (b"Content-Type", ctype)], b"INR 1.00 " + b"a \r\n" * n)


def mixed_parts(n: int) -> bytes:
    """99 inline text parts (the cap), each `n / 99` long: every one is read."""
    parts = [b"--z\r\nContent-Type: text/plain\r\n\r\n" + b"a" * (n // 99) + b"\r\n"] * 99
    return message([(b"Content-Type", b"multipart/mixed; boundary=z")], b"".join(parts) + b"--z--\r\n")


SHAPES: dict[str, Callable[[int], bytes]] = {
    "header-bomb": header_bomb,
    "encoded-words": encoded_words,
    "folded-subject": folded_subject,
    "from-list": from_list,
    "from-comments": from_comments,
    "type-parameters": type_parameters,
    "boundary-parameters": boundary_parameters,
    "part-bomb": part_bomb,
    "html-one-line": lambda n: html(n, b"a"),
    "html-nested-divs": lambda n: html(n, b"<div>"),
    "html-nested-hidden": lambda n: html(n, b"<div hidden>"),
    "html-unopened-end-tags": lambda n: html(n, b"</span>"),
    "html-open-then-close": lambda n: html(n // 2, b"<b>") + b"</i>" * (n // 2),
    "html-lt": lambda n: html(n, b"<"),
    "html-attributes": lambda n: html(1, b"<a ") + b"b=c " * n,
    "html-styles": lambda n: html(n, b'<i style="a:b;a:b;a:b">'),
    "html-entities": lambda n: html(n, b"&amp;"),
    "html-comment-open": lambda n: html(1, b"<!--") + b"a" * n,
    "html-cells": lambda n: html(n, b"<td>a"),
    "html-script-escapes": lambda n: html(1, b"<script>") + b"<!--><!-- --><script " * n,
    "html-script-double-escapes": lambda n: html(1, b"<script><!--") + b"<script></script>" * n + b"-->",
    "html-script-unended": lambda n: html(1, b"<script>") + b"<!--<script>-->" * n,
    "html-nested-templates": lambda n: html(n // 2, b"<template><div>") + b"</div></template>" * (n // 2),
    "html-template-outer-ends": lambda n: html(1, b"<div><template>") + b"</div>" * n,
    "html-self-closed-raw-text": lambda n: html(n, b"<title/>a</title>"),
    "html-ignored-end-tags": lambda n: html(1, b"<span><div>") + b"</span>" * n,
    "html-deep-then-ignored": lambda n: html(1, b"<span><div>") + b"<i>" * (n // 2) + b"</span>" * (n // 2),
    "html-lingering": lambda n: html(n, b"<div><b hidden></div>"),
    "html-foreign": lambda n: html(n, b"<svg><g></g></svg>a"),
    "html-foreign-nested": lambda n: html(1, b"<svg>" * n + b"<![CDATA[x]]>" + b"</svg>" * n + b"a"),
    "html-style-display-colons": lambda n: html(1, b'<i style="') + b"display:" * n + b'">a</i>',
    "html-style-display-spaces": lambda n: html(1, b'<i style="') + b"display " * n + b'">a</i>',
    "html-style-many-declarations": lambda n: html(1, b'<i style="') + b"display:block;" * n + b'">a</i>',
    "html-style-escapes": lambda n: html(1, b'<i style="') + b"\\64 " * n + b'">a</i>',
    "flowed-lines": flowed_lines,
    "mixed-parts": mixed_parts,
    "html-style-sheet": lambda n: html(1, b"<style>") + b".a{color:red;padding:0}" * n + b"</style>x",
    "html-inline-styles": lambda n: html(n, b"<b style=color:#333>a</b>"),
    "html-table-rows": lambda n: html(1, b"<table>") + b"<tr><td>a</td></tr>" * n + b"</table>",
    "html-unknown-element-late": lambda n: html(n, b"<p>a</p>") + b"<bdo>x</bdo>",
    "direction-controls": lambda n: message(
        [(b"Content-Type", b"text/plain; charset=utf-8")], "\u200fab ".encode() * n
    ),
    "split-words": lambda n: message([(b"From", b"a@example.test"), (b"Subject", b"=?utf-8?b?4oK5?= " * n)], b"x"),
}
"""Each shape by its size `n`, the number of its repeated units; `size` is the `n` it is timed at."""

_SIZE = 20_000
_SIZES = {
    "mixed-parts": 400_000,  # its 99 parts' own cost, the same at every size, hides the bytes' cost below this
}


def size(shape: str) -> int:
    """The `n` of the shape's small input; the large one is `GROWTH` times it."""
    return _SIZES.get(shape, _SIZE)


_LINES = re.compile(rb"[^\r\n]*")


def _reference(data: bytes) -> None:
    """A pass linear by construction that shares no code with the reader: every line and every byte value counted."""
    [(m.start(), m.group().count(b"<")) for m in _LINES.finditer(data)]
    data.decode("latin-1").split()


def _quadratic(step: int, data: bytes) -> None:
    """The must-not-pass reader: at every `step`th byte, a look back over everything before it."""
    view = memoryview(data)
    for at in range(0, len(data), step):
        zlib.crc32(view[:at])


READERS = ("read", "quadratic")

_M_TRIM_THRESHOLD, _M_MMAP_MAX = -1, -4  # <malloc.h>


def keep_freed_memory() -> None:
    """On glibc, for the rest of this process: no block is mapped on its own and no freed memory goes back to the system
    (module docstring). A change of this process, so only `main` calls it, never a test process."""
    if platform.libc_ver()[0] != "glibc":
        return
    libc = ctypes.CDLL(None)
    for option, value in ((_M_MMAP_MAX, 0), (_M_TRIM_THRESHOLD, 2**31 - 1)):
        if libc.mallopt(option, value) != 1:
            msg = f"mallopt({option}, {value}) was refused"
            raise RuntimeError(msg)


def measure(shape: str, reader: str = "read") -> dict[str, object]:
    """The rule (module docstring) for `shape`, judged by `reader`."""
    n = size(shape)
    small, large = SHAPES[shape](n), SHAPES[shape](GROWTH * n)
    assert len(large) <= MAX_EMAIL_BYTES
    # the quadratic's step is one for both sizes: 64 looks back over the small input, four times as many over the large
    read: Callable[[bytes], object] = read_email if reader == "read" else partial(_quadratic, len(small) // 64)
    linear, seen = compare(read, _reference, small, large, cpu_time.window(cpu_time.tick()))
    return {"shape": shape, "size": n, "linear": linear, "seen": seen}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="time one hostile email shape in this process (S1513)")
    ap.add_argument("shape", choices=sorted(SHAPES))
    ap.add_argument("--reader", choices=READERS, default="read")
    args = ap.parse_args(argv)
    keep_freed_memory()
    sys.stdout.write(json.dumps(measure(args.shape, args.reader)) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
