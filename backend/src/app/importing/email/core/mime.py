"""One email's bytes to its headers and its own text: the one function every reader of an email uses (A-email-import
F-E5: the fetch, Read again, the rule editor, Show email and the AI; B.6 "MIME"; F-E18, F-E21; Q7).

`read_email(data)` answers every email: an `EmailDoc`, or `Unreadable` with a reason code that quotes nothing of the
email (B.6). Every text it gives is `UntrustedText` (INV-09, ADR-0033).

**The caps** (IMP-0146; owner, 2026-12-27: "Approve (Rec.)"), stated limits, each refused before anything else:
an email of more than `MAX_EMAIL_BYTES` (2 MiB) is `too_large`, checked before any parse (the fetch reads an email's
text parts only, B.6 "IMAP", so an alert is a few dozen KiB); one of more than `MAX_PARTS` (100) MIME entities, the
message itself counted, is `too_many_parts`, counted as the parser makes them, so a part bomb stops at its 101st part.
The part count also bounds the nesting, so no recursion of the parser (one level per entity, failing near 1,000) can
be reached.

**The parser** is the stdlib's with the `compat32` policy, which keeps each header as its raw text (journal S1512 D1:
on CPython 3.13.16, `policy.default`'s header parser spent 71 s and 900 MB on 0.9 MB of `Content-Type` parameters and
2.5 GB on 0.26 MB of encoded words, during the parse itself, before any check could run). The four headers read here
are decoded by this module: unfolded, raw bytes as UTF-8 (RFC 6532) or `undecodable`, RFC 2047 encoded words (Q and
B, adjacent words joined) in a charset Python knows or `unknown_charset`, then `plain_text`'s clean-up on one line.

**The body** (B.6, Q7): the parts are walked in order (a flat walk); a part marked `Content-Disposition: attachment`
and every `message/*` part (an attached email) are never read; the first `text/html` part is the body, else the first
`text/plain` part (v0.3's HTML-first order); an HTML body goes through `html_to_text`, a plain one through
`plain_text`. With no such part, the reason says why: `only_attached_email` when the email holds an attached email,
else `only_attachment` when it holds an attachment, else `no_text`; an empty text is `no_text` too (F-E17).

**Charsets** (F-E18): the body part's charset decodes it strictly: one Python does not know, one that is no text
encoding, and the escape codecs, `idna`, `punycode` and `undefined` are `unknown_charset`; bytes that do not decode
are `undecodable`. No charset (or an empty one) is UTF-8, and `us-ascii` is read as UTF-8, its superset (an 8-bit
alert mislabelled ASCII still reads). A transfer encoding is undone as the stdlib does it (lenient on damaged base64:
stated limit).

**The sender** is the one address of the one `From` field; with two fields, two addresses or none, there is no sender
(F-E20 matches a rule's sender exactly, so no rule matches)."""

from __future__ import annotations

import base64
import binascii
import codecs
import re
from dataclasses import dataclass
from email import policy
from email.feedparser import BytesFeedParser
from email.message import Message
from email.utils import getaddresses
from enum import StrEnum
from typing import cast

from app.domain.text import UntrustedText
from app.importing.email.core.html_text import html_to_text, plain_text

__all__ = ["MAX_EMAIL_BYTES", "MAX_PARTS", "EmailDoc", "Unreadable", "Why", "read_email"]

MAX_EMAIL_BYTES = 2 * 1024 * 1024
"""The size cap (IMP-0146): the bytes of one email handed to the reader."""
MAX_PARTS = 100
"""The part cap (IMP-0146): MIME entities in one email, the message itself counted."""


class Why(StrEnum):
    """Why an email could not be read: a code that quotes nothing of it (B.6)."""

    TOO_LARGE = "too_large"
    TOO_MANY_PARTS = "too_many_parts"
    MALFORMED = "malformed"
    NO_TEXT = "no_text"
    ONLY_ATTACHED_EMAIL = "only_attached_email"
    ONLY_ATTACHMENT = "only_attachment"
    UNKNOWN_CHARSET = "unknown_charset"
    UNDECODABLE = "undecodable"


@dataclass(frozen=True, slots=True)
class Unreadable:
    why: Why


@dataclass(frozen=True, slots=True)
class EmailDoc:
    """One email as read. `sender` is its one address (None without exactly one); `date` and `message_id` are the
    headers as written (None when missing); `text` is its own text; `from_html` says the text came from HTML."""

    sender: UntrustedText | None
    sender_name: UntrustedText
    subject: UntrustedText
    date: UntrustedText | None
    message_id: UntrustedText | None
    text: UntrustedText
    from_html: bool


class _Refused(Exception):
    def __init__(self, why: Why) -> None:
        super().__init__(why.value)
        self.why = why


class _Parts:
    """The parser's message factory, counting the entities it makes for one email."""

    def __init__(self) -> None:
        self.count = 0

    def __call__(self, policy: policy.Compat32 = policy.compat32) -> Message:
        self.count += 1
        if self.count > MAX_PARTS:
            raise _Refused(Why.TOO_MANY_PARTS)
        return Message(policy=policy)


def _parse(data: bytes) -> Message:
    parts = _Parts()
    parser = BytesFeedParser(_factory=parts, policy=policy.compat32)
    parts.count = 0  # the parser makes one message at its start to learn the factory's style
    parser.feed(data)
    return parser.close()


_NOT_READ = frozenset({"unicode-escape", "raw-unicode-escape", "punycode", "idna", "undefined", "mbcs", "oem"})


def _decode(data: bytes, charset: str | None) -> str:
    name = "utf-8" if not charset or charset.lower() in {"us-ascii", "ascii"} else charset
    try:
        if codecs.lookup(name).name in _NOT_READ:
            raise _Refused(Why.UNKNOWN_CHARSET)
        return data.decode(name)  # a codec that is no text encoding raises LookupError here
    except UnicodeError:
        raise _Refused(Why.UNDECODABLE) from None
    except (LookupError, ValueError):  # an unknown name, or one Python cannot hold (a NUL in it)
        raise _Refused(Why.UNKNOWN_CHARSET) from None


_ENCODED_WORD = re.compile(r"=\?([^?\s]+)\?([QqBb])\?([^?\s]*)\?=")
_FOLD = re.compile(r"\r?\n")


def _raw(value: str) -> str:
    """A header's raw value (the parser keeps its bytes as surrogate escapes), unfolded, read as UTF-8."""
    try:
        return _FOLD.sub("", value).encode("ascii", "surrogateescape").decode("utf-8")
    except UnicodeError:
        raise _Refused(Why.UNDECODABLE) from None


def _word(match: re.Match[str]) -> str | None:
    """One encoded word's text, or None when its encoding is damaged (left as written, as RFC 2047 asks)."""
    charset, encoding, text = match.group(1).split("*", 1)[0], match.group(2).upper(), match.group(3)
    try:
        raw = text.encode("ascii")
        if encoding == "B":
            data = base64.b64decode(raw + b"=" * (-len(raw) % 4), validate=True)
        else:
            data = binascii.a2b_qp(raw, header=True)
    except (UnicodeError, binascii.Error, ValueError):
        return None
    return _decode(data, charset)


def _words(value: str) -> str:
    """RFC 2047 encoded words decoded; the space between two adjacent encoded words dropped."""
    out: list[str] = []
    at = 0
    last_was_word = False
    for match in _ENCODED_WORD.finditer(value):
        gap = value[at : match.start()]
        decoded = _word(match)
        if decoded is None:
            out.append(gap + match.group())
            last_was_word = False
        else:
            if not (last_was_word and not gap.strip()):
                out.append(gap)
            out.append(decoded)
            last_was_word = True
        at = match.end()
    out.append(value[at:])
    return "".join(out)


_SPACES = re.compile(r" +")


def _one_line(text: str) -> str:
    return _SPACES.sub(" ", plain_text(text).replace("\n", " "))


def _headers(message: Message) -> dict[str, list[str]]:
    wanted = {"from", "subject", "date", "message-id"}
    found: dict[str, list[str]] = {}
    for name, value in message.raw_items():
        key = name.lower()
        if key in wanted:
            found.setdefault(key, []).append(value)
    return found


def _sender(values: list[str]) -> tuple[UntrustedText | None, UntrustedText]:
    if len(values) != 1:
        return None, UntrustedText("")
    pairs = getaddresses([_raw(values[0])])
    if len(pairs) != 1 or "@" not in pairs[0][1]:
        return None, UntrustedText("")
    name, address = pairs[0]
    return UntrustedText(_one_line(address)), UntrustedText(_one_line(_words(name)))


def _first(found: dict[str, list[str]], name: str) -> UntrustedText | None:
    values = found.get(name)
    return None if not values else UntrustedText(_one_line(_raw(values[0])))


def _children(part: Message) -> list[Message]:
    payload: object = part.get_payload()
    if not isinstance(payload, list):
        return []
    items = cast("list[object]", payload)
    return [child for child in items if isinstance(child, Message)]


def _body(message: Message) -> tuple[Message, bool]:
    """The body part and whether it is HTML (the module's walk), or the reason there is none."""
    html: Message | None = None
    plain: Message | None = None
    attached_email = attachment = False
    stack = [message]
    while stack:
        part = stack.pop()
        if part.get_content_maintype() == "message":
            attached_email = True
            continue
        if part.get_content_disposition() == "attachment":
            attachment = True
            continue
        if part.is_multipart():
            stack.extend(reversed(_children(part)))
            continue
        match part.get_content_type():
            case "text/html" if html is None:
                html = part
            case "text/plain" if plain is None:
                plain = part
            case _:
                pass
    if html is not None:
        return html, True
    if plain is not None:
        return plain, False
    raise _Refused(Why.ONLY_ATTACHED_EMAIL if attached_email else Why.ONLY_ATTACHMENT if attachment else Why.NO_TEXT)


_UNNAMED = "\x00"


def _charset(part: Message) -> str | None:
    """The part's charset name; None when it names none (UTF-8 is read); a name that is not ASCII refuses."""
    if not part.get_param("charset"):
        return None
    name = part.get_content_charset(failobj=_UNNAMED)
    if name == _UNNAMED:
        raise _Refused(Why.UNKNOWN_CHARSET)
    return name


def _text(part: Message, from_html: bool) -> str:
    payload = part.get_payload(decode=True)
    if not isinstance(payload, bytes):
        raise _Refused(Why.MALFORMED)
    text = _decode(payload, _charset(part))
    return html_to_text(text) if from_html else plain_text(text)


def read_email(data: bytes) -> EmailDoc | Unreadable:
    """One email's headers and its own text, or the reason it could not be read (the module's docstring)."""
    if len(data) > MAX_EMAIL_BYTES:
        return Unreadable(Why.TOO_LARGE)
    try:
        message = _parse(data)
        found = _headers(message)
        sender, sender_name = _sender(found.get("from", []))
        subject = found.get("subject")
        part, from_html = _body(message)
        text = _text(part, from_html)
        if not text:
            return Unreadable(Why.NO_TEXT)
        return EmailDoc(
            sender=sender,
            sender_name=sender_name,
            subject=UntrustedText(_one_line(_words(_raw(subject[0]))) if subject else ""),
            date=_first(found, "date"),
            message_id=_first(found, "message-id"),
            text=UntrustedText(text),
            from_html=from_html,
        )
    except _Refused as refused:
        return Unreadable(refused.why)
