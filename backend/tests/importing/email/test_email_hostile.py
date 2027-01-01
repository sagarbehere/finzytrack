"""The email text core against hostile emails (A-email-import B.6 "Tests never reach a mail server": the hostile set;
F-E18: one bad email never loses another, and its failure is its own reason; IMP-0146: resource bounds under the
caps are a Light row, held here by ratio, never by seconds).

Every email is answered, an `EmailDoc` or `Unreadable`, never an exception; four times an input takes about four times
the steps, counted, never timed (S1533; `tests/importing/email/linear_time.py`). The time of the worst shapes at the
cap is measured in the journal (S1512, Hand-off), not asserted."""

from __future__ import annotations

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app.importing.email.core.html_text import html_to_text
from app.importing.email.core.mime import MAX_EMAIL_BYTES, EmailDoc, Unreadable, Why, read_email
from tests.counted_steps import SIZES, plain
from tests.importing.email import linear_time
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
from tests.importing.linear_time import LOOK_BACK, look_back

pytestmark = [pytest.mark.cap("CAP-IMP-EMAIL"), pytest.mark.filterwarnings("error")]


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


# --- linear time, by counted steps (Light row, IMP-0146; S1533, `linear_time`'s docstring) --------------------------


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_every_shape_costs_linear_time(shape: str) -> None:
    growth = linear_time.grows(shape)
    assert growth.verdict == "linear", growth


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_the_counted_copy_reads_as_the_reader_does(shape: str) -> None:
    data = SHAPES[shape](size(shape))
    _, read = linear_time.reader()
    assert plain(read(data)) == plain(read_email(data))


def test_the_larger_inputs_stay_under_the_size_cap() -> None:
    """Past it the reader refuses an email unread, and nothing would be counted."""
    assert all(len(SHAPES[shape](max(SIZES) * size(shape))) <= MAX_EMAIL_BYTES for shape in SHAPES)


@pytest.mark.parametrize("kind", sorted(LOOK_BACK))
@pytest.mark.parametrize("shape", ["html-attributes", "mixed-parts"])
def test_the_linear_time_guard_fails_a_quadratic_reader(shape: str, kind: str) -> None:
    """The must-not-pass (S1513, V-1): the reader with a pass that looks back over the input before it reads it, in
    Python and inside C, on the shape whose clock failed and on a long one."""
    edits = [
        look_back(kind, len(SHAPES[shape](size(shape))), "def read_email("),
        ("        message = _parse(data)\n", "        _look_back(data)\n        message = _parse(data)\n"),
    ]
    assert linear_time.grows(shape, {linear_time.MIME: edits}).verdict == "steeper"


HTML = "app.importing.email.core.html_text"
PLANTED = {
    # in Python
    "a search of the open elements": (
        "html-open-then-close",
        HTML,
        ("not self.open[-1].get(tag)", "not [e for e in self.stack if e.tag == tag]"),
    ),
    "a walk of every header at each header": (
        "header-bomb",
        linear_time.MIME,
        ("if key in wanted:", 'if message.get("none") or key in wanted:'),
    ),
    "a search of a tag's earlier attributes at each": (
        "html-attributes-closed",
        HTML,
        (
            '    return any(name == "hidden"',
            '    [1 for i, _ in enumerate(attrs) for _ in range(i)]\n    return any(name == "hidden"',
        ),
    ),
    # inside C
    "a pattern that backtracks": (
        "html-style-display-spaces",
        HTML,
        (r'r"display[ \t\n\r\f]*:"', 'r"display.*:"'),
    ),
    "a copy of the rest of a script": (
        "html-script-escapes",
        HTML,
        ("state.search(raw, at)", "state.search(raw[at:]) and state.search(raw, at)"),
    ),
    "a copy of the rest at each attribute, in the library": (
        "html-styles",
        "html.parser",
        ("m = attrfind_tolerant.match(rawdata, k)", "m = rawdata[k:] and attrfind_tolerant.match(rawdata, k)"),
    ),
    "a text grown by joining": (
        "html-cells",
        HTML,
        ("            self.out.append(data)\n", "            self.out[:] = [''.join(self.out) + data]\n"),
    ),
    "a list filled from its front": (
        "html-table-rows",
        HTML,
        ("self.stack.append(element)", "self.out.insert(0, '')\n        self.stack.append(element)"),
    ),
    "a paragraph joined at each of its lines": (
        "flowed-lines",
        linear_time.MIME,
        ("if paragraph and quotes != depth:", 'if "".join(paragraph) and quotes != depth:'),
    ),
}
"""Quadratic changes of each kind, where the shape's own steps lie."""


@pytest.mark.parametrize("change", sorted(PLANTED))
def test_a_quadratic_change_where_a_shapes_steps_lie_fails_the_guard(change: str) -> None:
    shape, module, edit = PLANTED[change]
    assert linear_time.grows(shape, {module: [edit]}).verdict == "steeper"
