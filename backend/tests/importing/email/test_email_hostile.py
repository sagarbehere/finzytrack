"""The email text core against hostile emails (A-email-import B.6 "Tests never reach a mail server": the hostile set;
F-E18: one bad email never loses another, and its failure is its own reason; IMP-0146: resource bounds under the
caps are a Light row, held here by ratio, never by seconds).

Every email is answered, an `EmailDoc` or `Unreadable`, never an exception; four times an input costs about four times
the time: a ratio of CPU times against a linear reference pass, each shape in a process of its own, as
`tests/importing/test_ofx_hostile.py` measures it, that process keeping the memory it frees, so the allocator's own
steps are not taken for the reader's (S1513; `tests/importing/email/linear_time.py`). The cost of the worst shapes at
the cap is measured in the journal (S1512, Hand-off), not asserted."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app.importing.email.core.html_text import html_to_text
from app.importing.email.core.mime import MAX_EMAIL_BYTES, EmailDoc, Unreadable, Why, read_email
from tests.importing.email.linear_time import SHAPES, html, part_bomb, size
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

BACKEND = Path(__file__).resolve().parents[3]


def answered(data: bytes) -> EmailDoc | Unreadable:
    got = read_email(data)
    assert isinstance(got, EmailDoc | Unreadable)
    return got


# --- the shapes of B.6's hostile set, each answered ------------------------------------------------------------------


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


def _measured(shape: str, reader: str = "read") -> dict[str, Any]:
    """`tests.importing.email.linear_time`'s rule for `shape`, timed in a process of its own, never in this one: its
    allocator is set for the timing, and what an allocator does depends on what its process did before."""
    done = subprocess.run(  # noqa: S603 (this interpreter, our own module, a shape from SHAPES)
        [sys.executable, "-m", "tests.importing.email.linear_time", shape, "--reader", reader],
        cwd=BACKEND,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_every_shape_costs_linear_time(shape: str) -> None:
    out = _measured(shape)
    if not out["linear"]:
        pytest.fail(
            f"size {out['size']}: four times the input cost more than the bound on every try "
            f"(ratio, the reference's ratio, bound): {out['seen']}"
        )


def test_the_linear_time_guard_fails_a_quadratic_reader() -> None:
    """The must-not-pass (S1513, V-1), on the shape V-1 failed: a pass that looks back over the whole input
    is failed by the rule in at least two of up to three processes (the odds and the owner's answer:
    `test_ofx_hostile.py::test_the_linear_time_guard_fails_a_quadratic_pass`)."""
    outs: list[dict[str, Any]] = []
    while len(outs) < 3 and sum(not out["linear"] for out in outs) < 2:
        outs.append(_measured("html-attributes", "quadratic"))
    assert sum(not out["linear"] for out in outs) >= 2, json.dumps(outs)


def test_each_shapes_size_is_the_stated_one() -> None:
    """The rule's growth and bound are pinned by `test_ofx_hostile.py`, the sizes here: a size too small times what a
    call costs whatever its input, and passes a quadratic reader."""
    larger = {shape: size(shape) for shape in SHAPES if size(shape) != 20_000}
    assert larger == {"mixed-parts": 400_000}
