"""The OFX reader's linear-time guard, by counted steps (S1533, EP-33; BL-0521's clock is gone).

Each hostile shape is read at n, 2n and 4n by a counted copy of the reader
(`tests.counted_steps`: what is a step, what it cannot see, the rule). The count is the same on every machine and under
any load, so one reading decides, in the test's own process.

`grows(shape, edits)` also reads with a change planted in the copy's source, for the must-not-pass tests: `look_back`
makes any reader of bytes quadratic, in Python or inside C."""

from __future__ import annotations

import io
from collections.abc import Callable
from functools import cache
from typing import Any

from app.importing.adapters.ofxtools_parts import header_classes
from tests.counted_steps import CountedCode, Growth
from tests.importing.ofx_files import bank, header_v1, trn, v1, v2

type Edits = dict[str, list[tuple[str, str]]]

OFX = "app.importing.adapters.ofx"
ROOTS = ("app.domain", "app.importing", "ofxtools", "xml.sax.saxutils")
"""Every module in Python the reader runs; one it runs outside them fails the guard (`Uncounted`)."""

_IN_HEAD = 10_000  # four times it lies within the head, past which the reader looks at no header
SHAPES: dict[str, tuple[Callable[[int], bytes], int]] = {
    # the header: what ofxtools' own patterns, which the reader does not run, take cubic or quadratic steps on (S0304)
    "xml-declaration-spaces": (lambda n: b"<?xml" + b" " * n + b"!\n", _IN_HEAD),
    "leading-tabs": (lambda n: b"\t" * n + b"y\n", _IN_HEAD),
    "v1-header-spaces": (lambda n: b"OFXHEADER:100" + b" " * n + b"x\n", _IN_HEAD),
    "lt-spaces": (lambda n: b"<" + b" " * n + b"x", _IN_HEAD),
    "xml-attribute-spaces": (lambda n: b'<?xml version="1.0"' + b" " * n + b"\n", _IN_HEAD),
    "ofx-declaration-spaces": (lambda n: b'<?xml version="1.0"?><?OFX' + b" " * n + b"?>", _IN_HEAD),
    # the tokenizer
    "cdata-openers": (lambda n: header_v1().encode() + b"<OFX>" + b"<A><![CDATA[xxxxxxxxxx" * n + b"</OFX>", 5_000),
    "cdata-closed": (
        lambda n: v1(bank("".join(trn(name="<![CDATA[N]]>", memo="<![CDATA[M]]>").rstrip() for _ in range(n)))),
        200,
    ),
    # the walk
    "plain-statement-v1": (lambda n: v1(bank(*(trn() for _ in range(n)))), 200),
    "plain-statement-v2": (lambda n: v2(bank(*(trn() for _ in range(n)))), 200),
    "many-statements": (lambda n: v1(bank(trn()) * n), 100),
    "rejected-rows": (lambda n: v1(bank(*(trn("NaN") for _ in range(n)))), 200),
    "deep-nesting": (lambda n: v1(bank(trn())).replace(b"</SONRS>", b"<X>" * n + b"</X>" * n + b"</SONRS>"), 2_500),
    "unclosed-aggregates": (lambda n: v1(bank(trn())).replace(b"</SONRS>", b"<X>" * n + b"</SONRS>"), 2_500),
}
"""Each shape and the `n` of its smaller input: large enough that a quadratic pass shows."""

LOOKS = 32  # how often `look_back` looks back over the smaller input

LOOK_BACK = {
    "in Python": "        for _ in range(at):\n            pass\n",
    "inside C": "        data.count(b'<', 0, at)\n",
}


def look_back(kind: str, small: int, function: str) -> tuple[str, str]:
    """The edit that has `function`, a reader of `data: bytes`, go back over all before each of evenly spaced places,
    `LOOKS` of them in an input of `small` bytes."""
    body = f"    for at in range(0, len(data), {max(1, small // LOOKS)}):\n{LOOK_BACK[kind]}"
    return function, f"def _look_back(data):\n{body}\n\n{function}"


def reader(edits: Edits | None = None) -> tuple[CountedCode, Callable[[bytes], Any]]:
    """A counted copy of the reader, and a call of it that gives its refusal's words as its answer."""
    header_classes()  # the reader's first use loads ofxtools, which is no file's cost
    counted = CountedCode(*ROOTS, edits=edits)
    ofx = counted.module(OFX)

    def read(data: bytes) -> Any:
        try:
            return ofx.read_ofx(io.BytesIO(data))
        except ofx.UnreadableFile as refused:
            return refused.message

    return counted, read


_as_it_is = cache(reader)


def grows(shape: str, edits: Edits | None = None) -> Growth:
    """The rule's reading of `shape` (`tests.counted_steps.Growth`)."""
    counted, read = reader(edits) if edits else _as_it_is()
    return counted.growth(read, *SHAPES[shape])
