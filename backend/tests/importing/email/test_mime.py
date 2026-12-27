"""One email's bytes to its headers and its own text (A-email-import B.6 "MIME", F-E5, F-E18, F-E21; Q7, owner: "Not
sure": the email's own text only, never an attachment or an attached email, and the reason names an attached email
when that is all it has; IMP-0146: the caps, refused before any parse).

`read_email` answers every email: an `EmailDoc`, or `Unreadable` with a reason code that quotes nothing of the email
(B.6: "`why` is a code with a reason that quotes no text of the email")."""

from __future__ import annotations

import dataclasses
import threading

import pytest

from app.domain.text import UntrustedText
from app.importing.email.core.mime import MAX_EMAIL_BYTES, MAX_PARTS, EmailDoc, Unreadable, Why, read_email
from tests.importing.email.messages import (
    ALERT_HTML_TEXT,
    ALERT_TEXT,
    CRLF,
    alert_alternative,
    alert_headers,
    alert_html,
    headers,
    message,
    multipart,
    part,
    with_entity,
)

pytestmark = [pytest.mark.cap("CAP-IMP-EMAIL")]


def doc(data: bytes) -> EmailDoc:
    got = read_email(data)
    assert isinstance(got, EmailDoc), got
    return got


def why(data: bytes) -> Why:
    got = read_email(data)
    assert isinstance(got, Unreadable), got
    return got.why


PLAIN = ALERT_TEXT.encode().replace(b"\n", CRLF)


# --- which part is the body ----------------------------------------------------------------------------------------


def test_an_alternative_reads_its_html_part() -> None:
    """B.6: "for `multipart/alternative` the HTML part" (v0.3's HTML-first order)."""
    got = doc(alert_alternative())
    assert got.text == UntrustedText(ALERT_HTML_TEXT)
    assert got.from_html


def test_a_plain_message_reads_its_text() -> None:
    got = doc(message(alert_headers((b"Content-Type", b"text/plain; charset=utf-8")), PLAIN))
    assert got.text == UntrustedText(ALERT_TEXT)
    assert not got.from_html


def test_a_message_with_no_content_type_is_plain_text() -> None:
    assert doc(message(alert_headers(), PLAIN)).text == UntrustedText(ALERT_TEXT)


def test_a_single_html_message_reads_its_html() -> None:
    got = doc(message(alert_headers((b"Content-Type", b"text/html; charset=utf-8")), alert_html().encode()))
    assert got.text == UntrustedText(ALERT_HTML_TEXT)


def test_a_mixed_message_reads_its_body_not_its_attachment() -> None:
    pdf = part(b"application/pdf", b"%PDF-1.4 invented", charset=None, disposition=b'attachment; filename="s.pdf"')
    got = doc(with_entity(alert_headers(), multipart(b"mixed", part(b"text/plain", PLAIN), pdf)))
    assert got.text == UntrustedText(ALERT_TEXT)


def test_an_html_attachment_is_never_the_body() -> None:
    """F-E21: an attachment is never read as the body, even an HTML one beside a plain body (v0.3 read it first)."""
    attached = part(b"text/html", b"<p>INR 999.00 decoy</p>", disposition=b'attachment; filename="a.html"')
    got = doc(with_entity(alert_headers(), multipart(b"mixed", part(b"text/plain", PLAIN), attached)))
    assert got.text == UntrustedText(ALERT_TEXT)
    assert "decoy" not in got.text.text


def test_a_forwarded_email_inside_is_never_the_body() -> None:
    """Q7, F-E21: an attached email (`message/rfc822`) is never read, though it holds an HTML alert."""
    inner = message(alert_headers((b"Content-Type", b"text/html; charset=utf-8")), b"<p>INR 999.00 decoy</p>")
    forwarded = headers((b"Content-Type", b"message/rfc822")) + CRLF + inner
    got = doc(with_entity(alert_headers(), multipart(b"mixed", part(b"text/plain", PLAIN), forwarded)))
    assert got.text == UntrustedText(ALERT_TEXT)


def test_an_email_whose_only_text_is_an_attached_email_says_so() -> None:
    inner = message(alert_headers((b"Content-Type", b"text/plain; charset=utf-8")), PLAIN)
    forwarded = headers((b"Content-Type", b"message/rfc822")) + CRLF + inner
    assert why(with_entity(alert_headers(), multipart(b"mixed", forwarded))) is Why.ONLY_ATTACHED_EMAIL


def test_an_attached_email_marked_as_an_attachment_says_so_too() -> None:
    inner = message(alert_headers(), PLAIN)
    forwarded = headers((b"Content-Type", b"message/rfc822"), (b"Content-Disposition", b"attachment")) + CRLF + inner
    assert why(with_entity(alert_headers(), multipart(b"mixed", forwarded))) is Why.ONLY_ATTACHED_EMAIL


def test_an_email_whose_only_text_is_an_attachment_says_so() -> None:
    attached = part(b"text/plain", PLAIN, disposition=b'attachment; filename="alert.txt"')
    assert why(with_entity(alert_headers(), multipart(b"mixed", attached))) is Why.ONLY_ATTACHMENT


def test_an_email_with_no_text_says_so() -> None:
    image = part(b"image/png", b"invented", charset=None, encoding=b"base64")
    assert why(with_entity(alert_headers(), multipart(b"mixed", image))) is Why.NO_TEXT


def test_an_email_whose_html_shows_nothing_has_no_text() -> None:
    """F-E17: an empty text is a reason, never a silent drop."""
    html = b'<div style="display:none">INR 1.00</div><!-- x --><p> &nbsp; </p>'
    assert why(message(alert_headers((b"Content-Type", b"text/html")), html)) is Why.NO_TEXT


def test_an_inline_html_part_inside_related_is_the_body() -> None:
    related = multipart(
        b"related",
        part(b"text/html", alert_html().encode()),
        part(b"image/png", b"invented", charset=None, encoding=b"base64"),
        boundary=b"=_r",
    )
    alternative = multipart(b"alternative", part(b"text/plain", b"PLAIN VERSION"), related)
    assert doc(with_entity(alert_headers(), alternative)).text == UntrustedText(ALERT_HTML_TEXT)


def test_the_first_html_part_is_the_body() -> None:
    html2 = part(b"text/html", b"<p>second</p>")
    mixed = multipart(b"mixed", part(b"text/plain", b"plain"), part(b"text/html", b"<p>first</p>"), html2)
    assert doc(with_entity(alert_headers(), mixed)).text == UntrustedText("first")


# --- charsets and transfer encodings (F-E18) -----------------------------------------------------------------------


def text_part_message(payload: bytes, charset: bytes | None, encoding: bytes | None = None) -> bytes:
    return with_entity(alert_headers(), part(b"text/plain", payload, charset=charset, encoding=encoding))


@pytest.mark.parametrize(
    ("payload", "charset", "text"),
    [
        pytest.param("Café 1,00 €".encode(), b"utf-8", "Café 1,00 €", id="utf-8"),
        pytest.param("Café".encode("latin-1"), b"iso-8859-1", "Café", id="latin-1"),
        pytest.param("Café 1,00 €".encode("cp1252"), b"windows-1252", "Café 1,00 €", id="windows-1252"),
        pytest.param("Café".encode(), None, "Café", id="no-charset-is-utf-8"),
        pytest.param("Café".encode(), b"us-ascii", "Café", id="us-ascii-read-as-utf-8"),
        pytest.param("Café".encode(), b'"UTF-8"', "Café", id="quoted-upper-case"),
        pytest.param("₹ 10".encode("utf-16"), b"utf-16", "₹ 10", id="utf-16"),
    ],
)
def test_a_known_charset_is_decoded(payload: bytes, charset: bytes | None, text: str) -> None:
    assert doc(text_part_message(payload, charset)).text == UntrustedText(text)


def test_base64_and_quoted_printable_are_decoded() -> None:
    assert doc(text_part_message("Café".encode(), b"utf-8", b"base64")).text == UntrustedText("Café")
    qp = b"Caf=C3=A9 =E2=82=B9 1,234.50=\r\n continued"
    assert doc(text_part_message(qp, b"utf-8", b"quoted-printable")).text == UntrustedText("Café ₹ 1,234.50 continued")


@pytest.mark.parametrize(
    "charset",
    [
        pytest.param(b"x-invented-charset", id="unknown"),
        pytest.param(b"rot13", id="rot13-not-text"),
        pytest.param(b"base64_codec", id="base64-not-text"),
        pytest.param(b"zlib_codec", id="zlib-not-text"),
        pytest.param(b"unicode_escape", id="unicode-escape"),
        pytest.param(b"raw_unicode_escape", id="raw-unicode-escape"),
        pytest.param(b"punycode", id="punycode"),
        pytest.param(b"idna", id="idna"),
        pytest.param(b"undefined", id="undefined"),
    ],
)
def test_a_codec_that_is_not_text_is_an_unknown_charset(charset: bytes) -> None:
    assert why(text_part_message(b"INR 1.00", charset)) is Why.UNKNOWN_CHARSET


def test_a_charset_name_that_is_not_ascii_is_an_unknown_charset() -> None:
    data = with_entity(alert_headers(), headers((b"Content-Type", b'text/plain; charset="caf\xe9"')) + CRLF + b"x")
    assert why(data) is Why.UNKNOWN_CHARSET


def test_a_part_that_does_not_decode_is_undecodable() -> None:
    assert why(text_part_message(b"INR \xff\xfe 1.00", b"utf-8")) is Why.UNDECODABLE


def test_the_charset_of_the_chosen_part_decides() -> None:
    """The plain part's charset is unknown, but the body is the HTML part: read."""
    alternative = multipart(
        b"alternative",
        part(b"text/plain", b"plain", charset=b"x-invented-charset"),
        part(b"text/html", alert_html().encode()),
    )
    assert doc(with_entity(alert_headers(), alternative)).text == UntrustedText(ALERT_HTML_TEXT)


# --- headers ---------------------------------------------------------------------------------------------------


def test_the_headers_are_read_as_written() -> None:
    got = doc(alert_alternative())
    assert got.sender == UntrustedText("alerts@example.test")
    assert got.sender_name == UntrustedText("Example Bank Alerts")
    assert got.subject == UntrustedText("INR 1,234.50 was debited from your A/c no. XX1234")
    assert got.date == UntrustedText("Sun, 13 Dec 2026 09:41:07 +0530")
    assert got.message_id == UntrustedText("<20261213094107.ABC123@mail.example.test>")


def test_every_text_out_of_an_email_is_untrusted() -> None:
    """INV-09, B.6: every text field is `UntrustedText`, never a plain `str`."""
    got = doc(alert_alternative())
    for f in dataclasses.fields(got):
        value = getattr(got, f.name)
        assert isinstance(value, UntrustedText | bool | None), f.name


def subject_of(raw: bytes) -> UntrustedText:
    return doc(message([(b"From", b"a@example.test"), (b"Subject", raw)], b"x")).subject


@pytest.mark.parametrize(
    ("raw", "text"),
    [
        pytest.param(b"=?utf-8?q?Caf=C3=A9_debited?=", "Café debited", id="q"),
        pytest.param(b"=?UTF-8?B?Q2Fmw6k=?=", "Café", id="b"),
        pytest.param(b"=?iso-8859-1?q?Caf=E9?= now", "Café now", id="latin-1-then-text"),
        pytest.param(b"=?utf-8?q?Caf?= =?utf-8?q?=C3=A9?=", "Café", id="adjacent-words-joined"),
        pytest.param(b"=?utf-8?q?a?=\r\n =?utf-8?q?b?=", "ab", id="folded-adjacent-words"),
        pytest.param(b"INR 10\r\n debited", "INR 10 debited", id="folded"),
        pytest.param("Café ₹".encode(), "Café ₹", id="raw-utf-8"),
        pytest.param(b"=?utf-8*en?q?Hi?=", "Hi", id="rfc2231-language"),
        pytest.param(b"=?utf-8?q?not closed", "=?utf-8?q?not closed", id="not-an-encoded-word"),
        pytest.param(b"=?utf-8?b?###?=", "=?utf-8?b?###?=", id="bad-base64-left-as-written"),
        pytest.param("INR\u00a0\u00a010\u200b debited\u202e".encode(), "INR 10 debited", id="spaces-normalised"),
    ],
)
def test_a_subject_is_decoded(raw: bytes, text: str) -> None:
    assert subject_of(raw) == UntrustedText(text)


def test_a_subject_in_an_unknown_charset_is_unreadable() -> None:
    data = message([(b"From", b"a@example.test"), (b"Subject", b"=?x-invented?q?a?=")], b"x")
    assert why(data) is Why.UNKNOWN_CHARSET


def test_a_raw_subject_that_is_not_utf_8_is_undecodable() -> None:
    data = message([(b"From", b"a@example.test"), (b"Subject", b"Caf\xe9")], b"x")
    assert why(data) is Why.UNDECODABLE


def test_an_encoded_display_name_is_decoded() -> None:
    got = doc(message([(b"From", b"=?utf-8?q?Caf=C3=A9_Bank?= <alerts@example.test>")], b"x"))
    assert got.sender == UntrustedText("alerts@example.test")
    assert got.sender_name == UntrustedText("Café Bank")


def test_a_bare_address_has_no_name() -> None:
    got = doc(message([(b"From", b"alerts@example.test")], b"x"))
    assert got.sender == UntrustedText("alerts@example.test")
    assert got.sender_name == UntrustedText("")


@pytest.mark.parametrize(
    "head",
    [
        pytest.param([(b"From", b"a@example.test, b@example.test")], id="two-addresses"),
        pytest.param([(b"From", b"a@example.test"), (b"From", b"b@example.test")], id="two-from-headers"),
        pytest.param([(b"Subject", b"s")], id="no-from"),
        pytest.param([(b"From", b"no address here")], id="no-address"),
    ],
)
def test_an_email_without_exactly_one_sender_has_none(head: list[tuple[bytes, bytes]]) -> None:
    """F-E20 (EM2 matches the sender exactly): with no single sender, no rule's sender can match."""
    assert doc(message(head, b"x")).sender is None


def test_an_email_without_a_date_or_message_id_has_none() -> None:
    got = doc(message([(b"From", b"a@example.test")], b"x"))
    assert got.date is None
    assert got.message_id is None
    assert got.subject == UntrustedText("")


# --- the caps (IMP-0146; stated limits) ---------------------------------------------------------------------------


def padded(size: int) -> bytes:
    head = message(alert_headers((b"Content-Type", b"text/plain")), b"INR 1.00 ")
    return head + b"a" * (size - len(head))


def test_an_email_at_the_size_cap_is_read() -> None:
    data = padded(MAX_EMAIL_BYTES)
    assert len(data) == MAX_EMAIL_BYTES
    assert doc(data).text.text.startswith("INR 1.00")


def test_an_email_over_the_size_cap_is_refused() -> None:
    assert why(padded(MAX_EMAIL_BYTES + 1)) is Why.TOO_LARGE


def many_parts(count: int) -> bytes:
    """A message of `count` MIME entities in all: the multipart itself and `count - 1` text parts."""
    parts = [part(b"text/plain", b"INR 1.00")] * (count - 1)
    return with_entity(alert_headers(), multipart(b"mixed", *parts))


def test_an_email_at_the_part_cap_is_read() -> None:
    assert doc(many_parts(MAX_PARTS)).text == UntrustedText("INR 1.00")


def test_an_email_over_the_part_cap_is_refused() -> None:
    assert why(many_parts(MAX_PARTS + 1)) is Why.TOO_MANY_PARTS


def nested(depth: int) -> bytes:
    """`depth` multiparts, each the one part of the one above, a text part at the bottom."""
    entity = part(b"text/plain", b"INR 1.00")
    for level in range(depth):
        entity = multipart(b"mixed", entity, boundary=b"=_n%d" % level)
    return with_entity(alert_headers(), entity)


def test_a_nest_under_the_part_cap_is_read() -> None:
    assert doc(nested(MAX_PARTS - 1)).text == UntrustedText("INR 1.00")


@pytest.mark.parametrize("depth", [MAX_PARTS, 2_000])
def test_a_deep_nest_is_refused_by_the_part_cap(depth: int) -> None:
    assert why(nested(depth)) is Why.TOO_MANY_PARTS


def test_the_part_count_is_per_email() -> None:
    """Two emails at the cap, one after the other and two at once, are each read: the count starts again."""
    data = many_parts(MAX_PARTS)
    assert isinstance(read_email(data), EmailDoc)
    assert isinstance(read_email(data), EmailDoc)
    results: list[object] = []
    threads = [threading.Thread(target=lambda: results.append(read_email(data))) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    assert len(results) == 4
    assert all(isinstance(r, EmailDoc) for r in results)


# --- the reasons quote nothing --------------------------------------------------------------------------------


def test_no_reason_quotes_the_email() -> None:
    """B.6: `why` is a code; `Unreadable` holds nothing else, so no text of the email can ride on a refusal."""
    assert [f.name for f in dataclasses.fields(Unreadable)] == ["why"]
    assert {w.value for w in Why} == {
        "too_large",
        "too_many_parts",
        "malformed",
        "no_text",
        "only_attached_email",
        "only_attachment",
        "unknown_charset",
        "undecodable",
    }
