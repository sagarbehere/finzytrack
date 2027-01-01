"""The email reader's linear-time guard, by counted steps (S1533, EP-33): `tests.importing.linear_time`'s way, for
`read_email`. What the allocator and the kernel do with memory given back (S1513's V-1, which the clock took for the
reader's) is not counted: it is the machine's."""

from __future__ import annotations

from collections.abc import Callable
from functools import cache
from typing import Any

from tests.counted_steps import CountedCode, Growth
from tests.importing.email.messages import message
from tests.importing.linear_time import Edits

MIME = "app.importing.email.core.mime"
ROOTS = ("app.domain", "app.importing", "_markupbase", "base64", "email", "html", "quopri")
"""Every module in Python the reader runs; one it runs outside them fails the guard (`Uncounted`)."""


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
    "html-attributes-closed": lambda n: (
        html(1, b"<a ") + b"".join(b"b%05d=c " % i for i in range(n)) + b">a</a>"  # each its own name
    ),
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
"""Each shape by its size `n`, the number of its repeated units; `size` is the smaller `n` it is read at."""

_SIZE = 1_000
_SIZES = {
    "mixed-parts": 10_000,  # each of its 99 parts is n / 99 long
    "part-bomb": 10_000,  # refused at its 101st part, so the parser reads a part of the input only past some size
}


def size(shape: str) -> int:
    """The `n` of the shape's smaller input; the larger one is at most four times it."""
    return _SIZES.get(shape, _SIZE)


def reader(edits: Edits | None = None) -> tuple[CountedCode, Callable[[bytes], Any]]:
    """A counted copy of the reader, and its `read_email`."""
    counted = CountedCode(*ROOTS, edits=edits)
    return counted, counted.module(MIME).read_email


_as_it_is = cache(reader)


def grows(shape: str, edits: Edits | None = None) -> Growth:
    """The rule's reading of `shape` (`tests.counted_steps.Growth`)."""
    counted, read = reader(edits) if edits else _as_it_is()
    return counted.growth(read, SHAPES[shape], size(shape))
