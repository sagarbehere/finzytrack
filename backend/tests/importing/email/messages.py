"""Invented emails for the email text core's tests (S1512, EM1; INV-23: every address, name, amount and reference here
is made up; the bank is "Example Bank", the domain `example.test`). The staged-file guard keeps statement-like files
out of the repository, so each test builds its message here as bytes, CRLF line ends as a mail server serves them.

`message(headers, body)` writes a header block and a body; `part(...)` and `multipart(...)` build MIME entities;
`alert_html()` is an alert as a bank's HTML mail lays it out (a table of label and value cells)."""

from __future__ import annotations

import base64

CRLF = b"\r\n"

ALERT_FROM = b"Example Bank Alerts <alerts@example.test>"
ALERT_SUBJECT = b"INR 1,234.50 was debited from your A/c no. XX1234"
ALERT_DATE = b"Sun, 13 Dec 2026 09:41:07 +0530"
ALERT_ID = b"<20261213094107.ABC123@mail.example.test>"


def headers(*pairs: tuple[bytes, bytes]) -> bytes:
    return b"".join(name + b": " + value + CRLF for name, value in pairs)


def alert_headers(*extra: tuple[bytes, bytes]) -> list[tuple[bytes, bytes]]:
    return [
        (b"From", ALERT_FROM),
        (b"To", b"someone@example.test"),
        (b"Subject", ALERT_SUBJECT),
        (b"Date", ALERT_DATE),
        (b"Message-ID", ALERT_ID),
        (b"MIME-Version", b"1.0"),
        *extra,
    ]


def message(head: list[tuple[bytes, bytes]], body: bytes) -> bytes:
    return headers(*head) + CRLF + body


def part(
    content_type: bytes,
    payload: bytes,
    *,
    charset: bytes | None = b"utf-8",
    encoding: bytes | None = None,
    disposition: bytes | None = None,
) -> bytes:
    """One MIME entity: its header lines, an empty line, its payload (encoded as `encoding` says)."""
    ctype = content_type + (b"; charset=" + charset if charset is not None else b"")
    head = [(b"Content-Type", ctype)]
    if encoding == b"base64":
        payload = base64.encodebytes(payload).replace(b"\n", CRLF)
    if encoding is not None:
        head.append((b"Content-Transfer-Encoding", encoding))
    if disposition is not None:
        head.append((b"Content-Disposition", disposition))
    return headers(*head) + CRLF + payload


def multipart(subtype: bytes, *parts: bytes, boundary: bytes = b"=_b1") -> bytes:
    """A multipart entity with its own Content-Type line and its parts."""
    body = b"".join(b"--" + boundary + CRLF + p + CRLF for p in parts) + b"--" + boundary + b"--" + CRLF
    return headers((b"Content-Type", b"multipart/" + subtype + b'; boundary="' + boundary + b'"')) + CRLF + body


def with_entity(head: list[tuple[bytes, bytes]], entity: bytes) -> bytes:
    """A message whose top-level entity is `entity` (its Content-Type lines join the message's header block)."""
    return headers(*head) + entity


ALERT_TEXT = (
    "Dear Customer,\n"
    "Amount Debited: INR 1,234.50\n"
    "Account Number: XX1234\n"
    "Date & Time: 13-12-26, 09:41:07 IST\n"
    "Transaction Info: UPI/P2M/REF00042/Example Store"
)


def alert_html(extra: str = "") -> str:
    return (
        "<!DOCTYPE html><html><head><title>Alert</title>"
        "<style>.x{color:red}</style></head><body>"
        "<table><tr><td>Dear Customer,</td></tr>"
        f"{extra}"
        "<tr><td>Amount Debited:</td><td>INR 1,234.50</td></tr>"
        "<tr><td>Account Number:</td><td>XX1234</td></tr>"
        "<tr><td>Date &amp; Time:</td><td>13-12-26, 09:41:07 IST</td></tr>"
        "<tr><td>Transaction Info:</td><td>UPI/P2M/REF00042/Example Store</td></tr>"
        "</table></body></html>"
    )


ALERT_HTML_TEXT = (
    "Dear Customer,\n\n"
    "Amount Debited: INR 1,234.50\n\n"
    "Account Number: XX1234\n\n"
    "Date & Time: 13-12-26, 09:41:07 IST\n\n"
    "Transaction Info: UPI/P2M/REF00042/Example Store"
)
"""What the alert's HTML shows a reader, as v0.3 laid it out: each table row a line with an empty line between rows
(v0.3 put a line end before and after each block), its cells separated by a space."""


def alert_alternative() -> bytes:
    """The usual shape: multipart/alternative with a plain part and an HTML part."""
    return with_entity(
        alert_headers(),
        multipart(
            b"alternative",
            part(b"text/plain", b"PLAIN VERSION\r\n" + ALERT_TEXT.encode().replace(b"\n", CRLF)),
            part(b"text/html", alert_html().encode(), encoding=b"base64"),
        ),
    )
