"""The email text core against hostile emails (A-email-import B.6 "Tests never reach a mail server": the hostile set;
F-E18: one bad email never loses another, and its failure is its own reason; IMP-0146: resource bounds under the
caps are a Light row, held here by ratio, never by seconds).

Every email is answered, an `EmailDoc` or `Unreadable`, never an exception; four times an input costs about four times
the time (a ratio against a linear reference pass, as `tests/importing/test_ofx_hostile.py` measures it, S0304 and
S0338: best of three, retried, the collector frozen). The cost of the worst shapes at the cap is measured in the
journal (S1512, Hand-off), not asserted."""

from __future__ import annotations

import gc
import re
import time
from collections.abc import Callable

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app.importing.email.core.html_text import html_to_text
from app.importing.email.core.mime import MAX_EMAIL_BYTES, EmailDoc, Unreadable, Why, read_email
from tests.importing.email.messages import (
    CRLF,
    alert_alternative,
    alert_headers,
    headers,
    message,
    multipart,
    with_entity,
)

pytestmark = [pytest.mark.cap("CAP-IMP-EMAIL"), pytest.mark.filterwarnings("error")]


def answered(data: bytes) -> EmailDoc | Unreadable:
    got = read_email(data)
    assert isinstance(got, EmailDoc | Unreadable)
    return got


# --- the shapes of B.6's hostile set, each answered ------------------------------------------------------------------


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
"""Each shape at its size `n` (repeated units, under the cap at four times the size)."""


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_each_hostile_shape_is_answered(shape: str) -> None:
    data = SHAPES[shape](50_000)
    assert len(data) <= MAX_EMAIL_BYTES
    answered(data)


def test_the_part_bomb_is_refused_by_the_cap() -> None:
    assert read_email(part_bomb(100_000)) == Unreadable(Why.TOO_MANY_PARTS)


def test_deeply_nested_html_does_not_recurse() -> None:
    assert html_to_text("<div>" * 200_000 + "INR 1.00" + "</div>" * 200_000) == "INR 1.00"


def test_a_huge_single_line_is_read() -> None:
    got = read_email(html(1_500_000, b"a"))
    assert isinstance(got, EmailDoc)
    assert len(got.text) == len("INR 1.00 ") + 1_500_000


def test_an_alert_inside_an_attached_email_is_not_read() -> None:
    inner = message(alert_headers((b"Content-Type", b"text/plain")), b"INR 999.00")
    forwarded = headers((b"Content-Type", b"message/rfc822")) + CRLF + inner
    assert read_email(with_entity(alert_headers(), multipart(b"mixed", forwarded))) == Unreadable(
        Why.ONLY_ATTACHED_EMAIL
    )


def test_a_header_line_with_no_end_is_answered() -> None:
    answered(b"Subject: " + b"a" * 1_000_000)


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(b"", id="empty"),
        pytest.param(b"\r\n", id="only-an-empty-line"),
        pytest.param(b"\x00\x01\x02", id="binary"),
        pytest.param(b"Content-Type: multipart/mixed\r\n\r\nno boundary", id="multipart-without-boundary"),
        pytest.param(b"Content-Type: multipart/mixed; boundary=z\r\n\r\n--z\r\nunterminated", id="unterminated"),
        pytest.param(b"Content-Type: text/plain; charset=\r\n\r\nx", id="empty-charset"),
        pytest.param(b'Content-Type: text/plain; charset="\xff"\r\n\r\nx', id="binary-charset"),
        pytest.param(b"Content-Type: message/rfc822\r\n\r\n", id="empty-attached-email"),
        pytest.param(b"Content-Type: text/plain\r\nContent-Transfer-Encoding: base64\r\n\r\n!!!", id="bad-base64"),
        pytest.param(b"From: =?utf-8?b?" + b"A" * 1000 + b"?=\r\n\r\nx", id="long-encoded-name"),
        pytest.param(b"From: <\xff@example.test>\r\n\r\nx", id="binary-address"),
        pytest.param(b"Content-Type: multipart/digest; boundary=z\r\n\r\n--z\r\n\r\nx\r\n--z--", id="digest"),
    ],
)
def test_a_damaged_email_is_answered(data: bytes) -> None:
    answered(data)


@settings(max_examples=300, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(st.data())
def test_a_fuzzed_message_never_raises(data: st.DataObject) -> None:
    """F-E18 (the fuzz's property): a message with bytes cut, doubled or replaced anywhere is answered, never raised."""
    raw = bytearray(alert_alternative())
    for _ in range(data.draw(st.integers(1, 8))):
        at = data.draw(st.integers(0, len(raw)))
        match data.draw(st.sampled_from(["cut", "insert", "replace"])):
            case "cut":
                del raw[at : at + data.draw(st.integers(1, 64))]
            case "insert":
                raw[at:at] = data.draw(
                    st.sampled_from([b"\r\n", b"--=_b1\r\n", b"=?x?q?a?=", b"<div hidden>", b"\xff", b"\x00", b":"])
                )
            case _:
                raw[at : at + 1] = bytes([data.draw(st.integers(0, 255))])
    answered(bytes(raw))


@settings(max_examples=200, deadline=None)
@given(st.text(alphabet=st.sampled_from(list("<>/=\"' &;#!?-abdivhspty:0\n\u00a0\u200b")), max_size=300))
def test_any_html_is_read_as_text(text: str) -> None:
    """The HTML walk's property: any text is read, never refused or raised (the owner's Q4 of fix round 3); the text
    has no empty first or last line."""
    out = html_to_text(text)
    assert out == out.strip()


# --- linear time (Light row, IMP-0146) -------------------------------------------------------------------------------


def _cost(read: Callable[[bytes], object], data: bytes) -> float:
    calls, started = 0, time.perf_counter()
    while (elapsed := time.perf_counter() - started) < 0.1 or calls == 0:
        read(data)
        calls += 1
    return elapsed / calls


_LINES = re.compile(rb"[^\r\n]*")


def _reference(data: bytes) -> None:
    """A pass linear by construction that shares no code with the reader: every line and every byte value counted."""
    [(m.start(), m.group().count(b"<")) for m in _LINES.finditer(data)]
    data.decode("latin-1").split()


def _measure(make: Callable[[int], bytes], n: int) -> None:
    small, large = make(n), make(4 * n)
    assert len(large) <= MAX_EMAIL_BYTES
    tries: list[tuple[float, float]] = []
    for _ in range(6):
        costs = dict.fromkeys(("small", "large", "ref_small", "ref_large"), float("inf"))
        for _ in range(3):
            costs["small"] = min(costs["small"], _cost(read_email, small))
            costs["ref_small"] = min(costs["ref_small"], _cost(_reference, small))
            costs["large"] = min(costs["large"], _cost(read_email, large))
            costs["ref_large"] = min(costs["ref_large"], _cost(_reference, large))
        ratio = costs["large"] / costs["small"]
        allowed = 8 * max(1.0, costs["ref_large"] / costs["ref_small"] / 4)
        tries.append((round(ratio, 2), round(allowed, 2)))
        if ratio < allowed:
            return
    pytest.fail(f"four times the input cost more than the bound on every try (ratio, bound): {tries}")


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_every_shape_costs_linear_time(shape: str) -> None:
    gc.collect()
    gc.freeze()
    try:
        _measure(SHAPES[shape], 20_000)
    finally:
        gc.unfreeze()
