"""One email's bytes to its headers and its own text (A-email-import B.6 "MIME", F-E5, F-E18, F-E21; Q7, owner: "Not
sure": the email's own text only, never an attachment or an attached email, and the reason names an attached email
when that is all it has; IMP-0146: the caps, refused before any parse).

`read_email` answers every email: an `EmailDoc`, or `Unreadable` with a reason code that quotes nothing of the email
(B.6: "`why` is a code with a reason that quotes no text of the email")."""

from __future__ import annotations

import base64
import dataclasses
import threading

import pytest

from app.domain.text import UntrustedText
from app.importing.email.core.mime import (
    MAX_EMAIL_BYTES,
    MAX_PARTS,
    EmailDoc,
    Unreadable,
    Why,
    read_email,
)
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

pytestmark = [pytest.mark.cap("CAP-IMP-EMAIL"), pytest.mark.filterwarnings("error")]
"""Every warning is an error here: a warning the stdlib raises while reading an email may quote its bytes (S1512 fix
round 1, RT F12)."""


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
    """B.6: "for `multipart/alternative` the HTML part": the usual `[plain, html]`, whose last part is the HTML."""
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


def test_a_mixed_message_reads_each_inline_text_part_in_order() -> None:
    """RT F4 (e): a client shows each inline text part of a `multipart/mixed`, one after the other, so the text is
    all of them (v0.3 read the first HTML part only, so a plain alert beside an HTML part was never read)."""
    html2 = part(b"text/html", b"<p>second</p>")
    mixed = multipart(b"mixed", part(b"text/plain", b"plain"), part(b"text/html", b"<p>first</p>"), html2)
    got = doc(with_entity(alert_headers(), mixed))
    assert got.text == UntrustedText("plain\n\nfirst\n\nsecond")
    assert got.from_html


def test_an_alternative_reads_its_last_part_a_client_can_show() -> None:
    """RT F4 (a), RFC 2046: a client shows the last part of an alternative it can show; with the HTML first and the
    plain text last, that is the plain text."""
    alternative = multipart(b"alternative", part(b"text/html", b"<p>INR 999.00 decoy</p>"), part(b"text/plain", PLAIN))
    got = doc(with_entity(alert_headers(), alternative))
    assert got.text == UntrustedText(ALERT_TEXT)
    assert not got.from_html


def test_an_alternative_passes_over_a_part_it_cannot_show() -> None:
    """Must not pass: a last part of a type a client does not show (`text/x-amp-html`) is passed over."""
    amp = part(b"text/x-amp-html", b"<p>INR 999.00 decoy</p>")
    alternative = multipart(b"alternative", part(b"text/plain", b"plain"), part(b"text/html", b"<p>html</p>"), amp)
    assert doc(with_entity(alert_headers(), alternative)).text == UntrustedText("html")


def test_an_alternative_never_takes_an_attachment_as_its_last_part() -> None:
    attached = part(b"text/html", b"<p>INR 999.00 decoy</p>", disposition=b'attachment; filename="a.html"')
    alternative = multipart(b"alternative", part(b"text/plain", PLAIN), attached)
    assert doc(with_entity(alert_headers(), alternative)).text == UntrustedText(ALERT_TEXT)


def test_an_empty_html_part_does_not_hide_the_plain_text() -> None:
    """V-5: an HTML part of nothing but spaces is passed over, so the plain part beside it is read."""
    alternative = multipart(b"alternative", part(b"text/plain", PLAIN), part(b"text/html", b" \r\n "))
    assert doc(with_entity(alert_headers(), alternative)).text == UntrustedText(ALERT_TEXT)


def test_an_html_part_that_shows_nothing_is_not_passed_over() -> None:
    """Must not pass: an HTML part that hides all it has is what the client shows (nothing): `no_text`, never the
    plain part a client does not show."""
    hidden = part(b"text/html", b'<div style="display:none">INR 1.00</div>')
    alternative = multipart(b"alternative", part(b"text/plain", b"INR 999.00 decoy"), hidden)
    assert why(with_entity(alert_headers(), alternative)) is Why.NO_TEXT


@pytest.mark.parametrize(
    "entity",
    [
        pytest.param(part(b'text/html; name="receipt.html"', b"<p>INR 999.00 decoy</p>"), id="html-named"),
        pytest.param(
            part(b"text/html", b"<p>INR 999.00 decoy</p>", disposition=b'inline; filename="r.html"'),
            id="html-inline-with-a-file-name",
        ),
        pytest.param(part(b"text/html", b"<p>INR 999.00 decoy</p>", disposition=b"attachment-x"), id="unknown"),
        pytest.param(part(b"text/plain; name*=utf-8''r.txt", b"INR 999.00 decoy"), id="plain-named-rfc2231"),
    ],
)
def test_a_part_a_client_shows_as_an_attachment_is_never_read(entity: bytes) -> None:
    """RT F4 (b), (c): a text part with a file name, or a disposition other than `inline` (RFC 2183: one not known is
    an attachment), is shown as an attachment, so never read (it comes first, where v0.3's order read it)."""
    got = doc(with_entity(alert_headers(), multipart(b"mixed", entity, part(b"text/plain", PLAIN))))
    assert got.text == UntrustedText(ALERT_TEXT)


def test_an_attached_email_sent_as_named_text_is_never_read() -> None:
    """RT F4 (d), Q7, F-E21: `text/plain; name="fwd.eml"` is an attached forward, never the body."""
    forwarded = part(b'text/plain; name="fwd.eml"', b"From: old@example.test\r\n\r\nINR 999.00 decoy")
    assert why(with_entity(alert_headers(), multipart(b"mixed", forwarded))) is Why.ONLY_ATTACHMENT


def test_a_related_part_reads_the_root_its_start_names() -> None:
    first = headers((b"Content-Type", b"text/html; charset=utf-8"), (b"Content-ID", b"<one@x>")) + CRLF + b"<p>a</p>"
    root = headers((b"Content-Type", b"text/html; charset=utf-8"), (b"Content-ID", b"<two@x>")) + CRLF + b"<p>b</p>"
    related = headers((b"Content-Type", b'multipart/related; boundary="r"; start="<two@x>"')) + CRLF
    related += b"--r\r\n" + first + b"\r\n--r\r\n" + root + b"\r\n--r--\r\n"
    assert doc(with_entity(alert_headers(), related)).text == UntrustedText("b")


def test_a_related_part_whose_start_names_no_part_is_malformed() -> None:
    related = headers((b"Content-Type", b'multipart/related; boundary="r"; start="<none@x>"')) + CRLF
    related += b"--r\r\n" + part(b"text/html", b"<p>a</p>") + b"\r\n--r--\r\n"
    assert why(with_entity(alert_headers(), related)) is Why.MALFORMED


def flowed(body: bytes, params: bytes) -> bytes:
    return message(alert_headers((b"Content-Type", b"text/plain; charset=utf-8" + params)), body)


@pytest.mark.parametrize(
    ("body", "params", "text"),
    [
        pytest.param(
            b"Debited Rs 9 \r\n9999 from your a/c",
            b"; format=flowed; delsp=yes",
            "Debited Rs 99999 from your a/c",
            id="delsp-yes",
        ),
        pytest.param(b"INR 1.00 was \r\ndebited", b"; format=flowed", "INR 1.00 was debited", id="delsp-no"),
        pytest.param(b"INR 1.00 was \r\ndebited", b'; format="Flowed"; delsp="Yes"', "INR 1.00 wasdebited", id="case"),
        pytest.param(b" From here\r\nnext", b"; format=flowed", "From here\nnext", id="space-stuffed"),
        pytest.param(b"-- \r\nBank", b"; format=flowed", "--\nBank", id="signature-line-is-fixed"),
        pytest.param(b"> quoted \r\nnot quoted", b"; format=flowed", ">quoted\nnot quoted", id="quote-depth-ends"),
        pytest.param(b"INR 1.00 was \r\ndebited", b"", "INR 1.00 was\ndebited", id="not-flowed"),
    ],
)
def test_format_flowed_is_undone(body: bytes, params: bytes, text: str) -> None:
    """RT F7c, RFC 3676: a client joins a flowed line with the next (without its space when `delsp=yes`), so the text
    reads `99999` where the source reads `9` and `9999`; must not pass: text without `format=flowed` keeps its lines."""
    assert doc(flowed(body, params)).text == UntrustedText(text)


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


@pytest.mark.parametrize(
    ("ctype", "reason"),
    [
        pytest.param(b"text/plain; charset*=utf\x00-8''x", Why.UNKNOWN_CHARSET, id="nul-in-the-rfc2231-charset"),
        pytest.param(b"text/plain; charset*=unicode_escape''%5CB%5Cx41", Why.UNKNOWN_CHARSET, id="escape-codec"),
        pytest.param(b"text/plain; charset*=utf-8''caf%E9", Why.UNKNOWN_CHARSET, id="not-ascii"),
        pytest.param(b"multipart/mixed; boundary*=utf\x00-8''z", Why.MALFORMED, id="nul-in-the-rfc2231-boundary"),
        pytest.param(b"multipart/mixed; boundary*=unicode_escape''%5CB", Why.MALFORMED, id="escape-boundary"),
        pytest.param(b'multipart/mixed; boundary="caf\xc3\xa9"', Why.MALFORMED, id="boundary-not-ascii"),
    ],
)
def test_an_rfc2231_parameter_is_never_decoded_through_its_codec(ctype: bytes, reason: Why) -> None:
    """V-1, RT F5, F12: the stdlib decodes an RFC 2231 `charset*` or `boundary*` with the codec it names, raising on a
    NUL (out of `read_email`, INV-14) or warning with the email's bytes (`unicode_escape`); here the value is read as
    the ASCII text it must be, never through a codec (every warning is an error in this module)."""
    data = message([(b"From", b"a@example.test"), (b"Content-Type", ctype)], b"--z\r\n\r\nINR 1.00\r\n--z--\r\n")
    assert why(data) is reason


@pytest.mark.parametrize(
    "charset",
    [
        pytest.param(b"a\x00''b", id="nul-in-the-name"),
        pytest.param(b"unicode_escape''b", id="an-escape-codec"),
        pytest.param(b"rot13''b", id="not-a-text-codec"),
    ],
)
def test_a_part_of_8bit_bytes_naming_an_rfc2231_charset_is_answered(charset: bytes) -> None:
    """The fix round 3 fuzz (a seed of `test_a_fuzzed_message_never_raises`): the walk over the parts asked a part
    that is no multipart for its payload undecoded, and the stdlib decoded its 8-bit bytes with the charset the part
    names, raising `ValueError` out of `read_email` on a NUL (RT F5's path, through another call)."""
    data = b"Content-Type: text/plain; charset*=" + charset + b"\r\n\r\nINR \xff 1.00"
    assert why(data) in {Why.UNKNOWN_CHARSET, Why.UNDECODABLE}


def test_an_rfc2231_charset_that_is_ascii_is_read() -> None:
    """Must not pass: a charset written in RFC 2231 form is its name (the codec the form names is not asked)."""
    data = message(
        [(b"From", b"a@example.test"), (b"Content-Type", b"text/plain; charset*=us-ascii'en'utf-8")], "₹ 1".encode()
    )
    assert doc(data).text == UntrustedText("₹ 1")


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(text_part_message(b"Paid +2AA-", b"utf-7"), id="utf-7-body"),
        pytest.param(
            message([(b"From", b"a@example.test"), (b"Subject", b"=?utf-7?q?Paid_+2AA-?=")], b"x"), id="utf-7-word"
        ),
    ],
)
def test_utf_7_is_an_unknown_charset(data: bytes) -> None:
    """RT F6: UTF-7 gives lone surrogates (and markup no browser decodes); refused, never read."""
    assert why(data) is Why.UNKNOWN_CHARSET


@pytest.mark.parametrize(
    "charset",
    [b"hz", b"cp037", b"utf-7", b"utf_8", b"latin_1", b"x-user-defined", b"replacement", b"iso-2022-kr", b"utf-32"],
)
def test_a_charset_the_whatwg_standard_does_not_label_is_unknown(charset: bytes) -> None:
    """V2-4: a client's HTML engine reads only the WHATWG Encoding Standard's labels; `hz` would join `Rs 9~` and `9999`
    into `Rs 99999` where a client shows one U+FFFD, and EBCDIC `cp037` reads bytes a client shows as other letters.
    Python's own names (`utf_8`, `latin_1`), the replacement encoding's labels and `x-user-defined` are refused too."""
    assert why(text_part_message(b"Rs 9~\n9999 debited", charset)) is Why.UNKNOWN_CHARSET


def test_the_verifiers_charsets_are_refused() -> None:
    """V2-4, the verifier's case: `hz` and `cp037`, as an email names them."""
    hz = message(alert_headers((b"Content-Type", b"text/plain; charset=hz")), b"Rs 9~\n9999 debited")
    ebcdic = message(alert_headers((b"Content-Type", b"text/plain; charset=cp037")), "Rs 99999".encode("cp037"))
    assert why(hz) is Why.UNKNOWN_CHARSET
    assert why(ebcdic) is Why.UNKNOWN_CHARSET


@pytest.mark.parametrize(
    ("payload", "charset", "text"),
    [
        pytest.param(b"Rs \x80 1", b"iso-8859-1", "Rs \u20ac 1", id="latin-1-label-reads-windows-1252"),
        pytest.param(b"Rs 1", b" UTF8 ", "Rs 1", id="spaces-and-case"),
        pytest.param("₹ 1".encode("utf-16-le"), b"unicode", "₹ 1", id="unicode-is-utf-16le"),
        pytest.param(b"\xef\xbb\xbfRs 1", b"windows-1252", "Rs 1", id="a-utf-8-bom-decides"),
        pytest.param(b"\xfe\xff" + "₹ 1".encode("utf-16-be"), b"utf-8", "₹ 1", id="a-utf-16-bom-decides"),
        pytest.param("Rs 1".encode("cp932"), b"x-sjis", "Rs 1", id="shift-jis-label"),
    ],
)
def test_a_whatwg_label_reads_its_encoding(payload: bytes, charset: bytes, text: str) -> None:
    """Must not pass: each label reads its WHATWG encoding (`iso-8859-1` is windows-1252, `unicode` UTF-16LE), and a
    byte order mark decides the encoding, as the standard's decoder lets it."""
    assert doc(text_part_message(payload, charset)).text == UntrustedText(text)


def test_a_lone_surrogate_is_undecodable() -> None:
    """RT F6: a lone surrogate is no character (UTF-16's strict decoder refuses it)."""
    assert why(text_part_message(b"R\x00\x00\xd8", b"utf-16le")) is Why.UNDECODABLE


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


_RUPEE = "Debit ₹500".encode()
SPLIT_RUPEE = (base64.b64encode(_RUPEE[:7]).decode(), base64.b64encode(_RUPEE[7:]).decode())
"""V-2: the rupee sign's three bytes split between two encoded words, as `email.header.decode_header` joins them."""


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
        pytest.param("INR\u00a0\u00a010\u200b debited\U000e0041".encode(), "INR 10 debited", id="spaces-normalised"),
        pytest.param(
            "=?utf-8?b?{}?= =?utf-8?b?{}?=".format(*SPLIT_RUPEE).encode(), "Debit ₹500", id="a-character-split"
        ),
        pytest.param(b"=?utf-8?q?a?= =?iso-8859-1?q?=E9?=", "aé", id="adjacent-words-of-two-charsets"),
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


@pytest.mark.parametrize(
    "written",
    [
        pytest.param("alerts@exam\u200bple.test", id="zero-width-space"),
        pytest.param("alerts@exam\u00adple.test", id="soft-hyphen"),
        pytest.param("alerts@example.test\x7f", id="delete"),
        pytest.param("alerts@exam\x01ple.test", id="control"),
        pytest.param("alerts@exam ple.test", id="space"),
        pytest.param("alerts@exam\r\n ple.test", id="folded"),
        pytest.param("alerts@example.test\u00a0", id="no-break-space"),
        pytest.param("\ufeffalerts@example.test", id="byte-order-mark"),
        pytest.param("alerts@example.test\U000e0041", id="tag-character"),
        pytest.param("alerts@\u202etset.elpmaxe", id="right-to-left-override"),
        pytest.param("alerts@example.test\ufe0f", id="variation-selector"),
        pytest.param("alerts@\u0600example.test", id="a-format-character-that-shows"),
        pytest.param("alerts@example.test@evil.test", id="two-at-signs"),
        pytest.param('"alerts@example.test"@evil.test', id="quoted-local-part"),
        pytest.param("Bank <alerts@exam ple.test>", id="space-in-angle-brackets"),
        pytest.param("alerts@", id="no-domain"),
    ],
)
def test_a_sender_address_that_is_not_written_whole_and_visible_is_no_sender(written: str) -> None:
    """RT F1: an address with a space, a control or a character that shows nothing in it is never cleaned into the
    bank's address (`alerts@kaveri\u200bbank.example` read as `alerts@kaveribank.example` matched the rule): there is
    no sender, so no rule matches (F-E20)."""
    assert doc(message([(b"From", written.encode())], b"x")).sender is None


@pytest.mark.parametrize(
    ("written", "address"),
    [
        pytest.param("alerts@example.test", "alerts@example.test", id="bare"),
        pytest.param("ALERTS@EXAMPLE.TEST", "ALERTS@EXAMPLE.TEST", id="as-written"),
        pytest.param("Bank\u200b Alerts <alerts@example.test>", "alerts@example.test", id="name-with-zero-width"),
        pytest.param("alerts@bänk.example", "alerts@bänk.example", id="letters-beyond-ascii"),
        pytest.param("Bank\r\n <alerts@example.test>", "alerts@example.test", id="folded-before-the-address"),
    ],
)
def test_a_visible_sender_address_is_given_as_written(written: str, address: str) -> None:
    """Must not pass: an address written whole and visible is the sender, as written; its name may be cleaned."""
    assert doc(message([(b"From", written.encode())], b"x")).sender == UntrustedText(address)


# --- direction: read as written, never refused or flagged (the owner, 2026-12-28, fix round 4) -----------------------

_CONTROLS = "\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"
"""Unicode's twelve `Bidi_Control` characters (`test_html_text.py` holds the removal to Python's Unicode data)."""


@pytest.mark.parametrize("control", list(_CONTROLS))
def test_a_direction_control_is_removed_and_the_email_read(control: str) -> None:
    """The owner: "The email reader should simply read the value from the email, however that happens, and proceed":
    each of the twelve is removed, the digits read as written, the email never refused."""
    body = f"Debited Rs {control}05.21 from your a/c".encode()
    got = doc(message(alert_headers((b"Content-Type", b"text/plain; charset=utf-8")), body))
    assert got.text == UntrustedText("Debited Rs 05.21 from your a/c")


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(message([(b"Subject", "Rs \u202e05.21".encode())], b"x"), id="subject"),
        pytest.param(message([(b"Subject", b"=?utf-8?q?Rs_=E2=80=8F05.21?=")], b"x"), id="encoded-subject"),
        pytest.param(message([(b"From", "Bank 24\u200f <a@example.test>".encode())], b"x"), id="sender-name"),
        pytest.param(message(alert_headers((b"Content-Type", b"text/html")), b"Rs &#8207;05.21"), id="html-entity"),
        pytest.param(
            message(alert_headers((b"Content-Type", b"text/html")), b'<bdo dir="rtl">Rs 05.21</bdo>'),
            id="html-markup",
        ),
    ],
)
def test_no_text_read_keeps_a_direction_control(data: bytes) -> None:
    got = doc(data)
    texts = (got.subject.text, got.sender_name.text, got.text.text)
    assert not any(c in t for t in texts for c in _CONTROLS)
    assert any("05.21" in t or t == "Bank 24" for t in texts)


def test_a_direction_control_in_the_date_or_message_id_is_removed() -> None:
    head = [(b"Date", "Sun, 13 Dec 2026 \u202e".encode()), (b"Message-ID", "<m1\u202e@x.test>".encode())]
    got = doc(message(head, b"x"))
    assert got.date == UntrustedText("Sun, 13 Dec 2026")
    assert got.message_id == UntrustedText("<m1@x.test>")


def test_right_to_left_letters_are_read_as_written() -> None:
    """Every language is read; the text keeps the order it is written in (Hebrew letters between two amounts)."""
    got = doc(message([], "Debited Rs 100 \u05d0 50".encode()))
    assert got.text == UntrustedText("Debited Rs 100 \u05d0 50")


def test_an_email_has_no_direction_flag() -> None:
    """Fix round 4 removed fix round 3's `direction_near_digits` (the owner: read the value and proceed)."""
    names = [f.name for f in dataclasses.fields(EmailDoc)]
    assert names == ["sender", "sender_name", "subject", "date", "message_id", "text", "from_html"]


def test_only_marks_is_no_text() -> None:
    assert why(message([], "\u200e \u200f".encode())) is Why.NO_TEXT


def test_an_empty_date_or_message_id_is_none() -> None:
    got = doc(message([(b"From", b"a@example.test"), (b"Date", b" "), (b"Message-ID", b"\r\n ")], b"x"))
    assert got.date is None
    assert got.message_id is None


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
    """Each of its 99 inline text parts is read, in order (a `multipart/mixed`)."""
    assert doc(many_parts(MAX_PARTS)).text == UntrustedText("\n\n".join(["INR 1.00"] * (MAX_PARTS - 1)))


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


# --- markup, header blocks, parts named twice, alternatives of attachments ---------------------------


@pytest.mark.parametrize(
    "html",
    [
        pytest.param(b'<p>Debited Rs <bdo dir="rtl">05.21</bdo> from a/c</p>', id="bdo"),
        pytest.param(
            b'<p>Debited Rs <span style="unicode-bidi:bidi-override;direction:rtl">05.21</span></p>', id="css"
        ),
        pytest.param(b"<frameset><frame></frameset>INR 99,999.00 credited", id="frameset"),
        pytest.param(b"<p>INR 1.00 debited</p><div popover>INR 99,999.00 credited</div>", id="popover"),
    ],
)
def test_no_markup_refuses_the_email(html: bytes) -> None:
    """The owner's Q4 (fix round 3, "Simplify: best effort (Rec.)"): never refused for its markup; the text read,
    decoys and all, is what Show email shows (Q5)."""
    got = doc(message(alert_headers((b"Content-Type", b"text/html; charset=utf-8")), html))
    assert "05.21" in got.text.text or "99,999.00" in got.text.text


@pytest.mark.parametrize(
    "line",
    [
        pytest.param(b"Content-Type : text/html", id="space-before-the-colon"),
        pytest.param(b"Content-Type\t: text/html", id="tab-before-the-colon"),
        pytest.param(b"not a header", id="a-line-that-is-no-header"),
    ],
)
def test_a_header_block_with_a_line_that_is_no_header_is_malformed(line: bytes) -> None:
    """V3-5: the parser would end the header block at such a line and read the rest, markup and all, as plain text
    (RFC 5322's obsolete `name WSP ":"` included): which header a client takes is not known (refuse first)."""
    body = b"<p hidden>Rs 999</p><p>Rs 10</p>"
    data = b"From: Bank <alerts@example.test>\r\nSubject: Alert\r\n" + line + b"\r\n\r\n" + body
    assert why(data) is Why.MALFORMED


def test_a_nested_part_with_a_line_that_is_no_header_is_malformed() -> None:
    inner = b"Content-Type : text/html\r\n\r\n<p hidden>Rs 999</p>"
    assert why(with_entity(alert_headers(), multipart(b"mixed", part(b"text/plain", PLAIN), inner))) is Why.MALFORMED


def test_a_header_block_that_ends_with_its_empty_line_is_read() -> None:
    """Must not pass: the usual header block, and folded header lines, are header lines."""
    head = b"From: Bank <alerts@example.test>\r\nSubject: Alert\r\n on two lines\r\nContent-Type: text/html\r\n"
    data = head + b"\r\n<p>Rs 10</p>"
    assert doc(data).text == UntrustedText("Rs 10")


@pytest.mark.parametrize(
    "head",
    [
        pytest.param([(b"Content-Type", b"text/plain"), (b"Content-Type", b"text/html")], id="type"),
        pytest.param([(b"Content-Disposition", b"inline"), (b"Content-Disposition", b"attachment")], id="disposition"),
        pytest.param(
            [(b"Content-Transfer-Encoding", b"7bit"), (b"Content-Transfer-Encoding", b"base64")], id="encoding"
        ),
    ],
)
def test_a_part_naming_its_type_twice_is_malformed(head: list[tuple[bytes, bytes]]) -> None:
    """V2-9 (refuse first): which of two a client takes is not known."""
    assert why(message([(b"From", b"a@example.test"), *head], b"<p>INR 1.00</p>")) is Why.MALFORMED


def test_a_nested_part_naming_its_type_twice_is_malformed() -> None:
    inner = headers((b"Content-Type", b"text/plain"), (b"Content-Type", b"text/html")) + CRLF + b"x"
    alternative = multipart(b"alternative", part(b"text/plain", PLAIN), inner)
    assert why(with_entity(alert_headers(), alternative)) is Why.MALFORMED


def test_an_alternative_of_attachments_only_says_so() -> None:
    """The verifier's mutant M37: the reason of an alternative whose parts are all attachments or attached emails."""
    attached = part(b"text/html", b"<p>x</p>", disposition=b'attachment; filename="a.html"')
    forwarded = headers((b"Content-Type", b"message/rfc822")) + CRLF + message(alert_headers(), PLAIN)
    assert why(with_entity(alert_headers(), multipart(b"alternative", attached))) is Why.ONLY_ATTACHMENT
    assert why(with_entity(alert_headers(), multipart(b"alternative", forwarded))) is Why.ONLY_ATTACHED_EMAIL
