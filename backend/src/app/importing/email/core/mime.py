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
2.5 GB on 0.26 MB of encoded words, during the parse itself, before any check could run). An RFC 2231 parameter
(`charset*=`, `boundary*=`) is read as the ASCII text it must be, never through the codec it names (the stdlib would
decode it with any codec, raising or warning with the email's bytes). The four headers read are decoded by this
module: unfolded, raw bytes as UTF-8 (RFC 6532) or `undecodable`, RFC 2047 encoded words (Q and B; adjacent words of
one charset decoded together, so a character split between them reads) in a charset of `charsets` or
`unknown_charset`, then `plain_text`'s clean-up on one line. A part that names its `Content-Type`,
`Content-Disposition` or `Content-Transfer-Encoding` twice is `malformed` (which one a client takes is not known), and
so is a part whose header block has a line that is not a header (such as `Content-Type : text/html`, a space before
the colon: the parser would end the header block there and read the rest, markup and all, as plain text).

**The body** is the text a mail client shows (B.6, Q7; RFC 2046, RFC 2183, RFC 2387), found by a flat walk:
- never read: a `message/*` part (an attached email), a part whose `Content-Disposition` is not `inline` (an
  attachment, or a disposition this reader does not know, RFC 2183), and a text part with a file name (`name` or
  `filename`), which a client shows as an attachment;
- `multipart/alternative`: the last part a client can show (RFC 2046: text/plain, text/html or a multipart; an HTML
  part with nothing but spaces is passed over), so `[plain, html]` reads the HTML and `[html, plain]` the plain text;
- `multipart/related`: its root (the part `start` names, else the first);
- every other multipart (`mixed` and the subtypes this reader does not know, RFC 2046): each inline text part in
  order, their texts one after the other with an empty line between, as a client shows them;
- an HTML part goes through `html_to_text` (best effort, never refused for its markup), a plain one through
  `plain_text` (with `format=flowed` undone first, RFC 3676, `delsp` honoured); `from_html` says a part read was HTML.
With nothing to read, the reason says why: `only_attached_email` when the email holds an attached email, else
`only_attachment` when it holds an attachment, else `no_text`; an empty text is `no_text` too (F-E17).

**Charsets** (F-E18; S1512 fix round 2, V2-4): each part read is decoded strictly by the codec of its charset's WHATWG
label (`charsets.CODECS`, the labels a client's HTML engine reads: `iso-8859-1` is windows-1252, `utf-16` and
`unicode` UTF-16LE); a byte order mark decides the encoding, as the standard's decoder lets it; any other name (`utf-7`,
`hz`, `cp037`, Python's own `utf_8`, the replacement encoding's labels, `x-user-defined`) is `unknown_charset`; bytes
that do not decode are `undecodable`. No charset (or an empty one) and the ASCII labels are read as UTF-8, a departure
from the standard's windows-1252 that changes no ASCII character, so no digit. A transfer encoding is undone as the
stdlib does it (lenient on damaged base64: stated limit).

**Direction controls** (the owner, 2026-12-27, S1512 fix round 3: "Yes, A", "Flag, don't refuse"): every language and
every one of the twelve `DIRECTION_CONTROLS` is read; none refuses an email. A direction control can make a client show
digits in another order than they are written (`Rs \\u202e05.21` shows as `Rs 12.50`; `Rs 12\\u200f.50` as
`Rs 1250.`), so `EmailDoc.direction_near_digits` says one stood next to a digit in the sender's name, the subject or
the text (`near_digits`): a digit of any script on its line with no letter between them, on either side, and for the
nine that embed, override or isolate (whose reach runs to the end of the line) any digit after it on the line. EM2 and
EM4 turn it into the line's review flag ("This email may display the amount differently; check it with Show email",
BL-1544). Then the controls are removed from every text, so the rules, the AI and Show email read one text: the
characters in the order they are written, never reordered by the window's own display of the controls. Stated limit:
right-to-left letters alone are read and not flagged, though a client may show the numbers beside them in another
order (a minus sign on the other side).

**The sender** is the one address of the one `From` field, as written: with two fields, two addresses or none, or an
address that is not written whole in the field (folded or split), holds no single `@`, or holds a space, a control or
any character that shows nothing, there is no sender (F-E20 matches a rule's sender exactly, so no rule matches; an
address is never cleaned into another one). The display name is cleaned like the subject."""

from __future__ import annotations

import base64
import binascii
import re
import unicodedata
from dataclasses import dataclass
from email import errors, policy
from email.feedparser import BytesFeedParser
from email.message import Message
from email.utils import getaddresses, unquote
from enum import StrEnum
from typing import cast, overload, override

from app.domain.text import UntrustedText
from app.importing.email.core.charsets import codec_of
from app.importing.email.core.html_text import DIRECTION_CONTROLS, INVISIBLE, html_to_text, plain_text

__all__ = ["MAX_EMAIL_BYTES", "MAX_PARTS", "EmailDoc", "Unreadable", "Why", "near_digits", "read_email"]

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
    headers as written (None when missing); `text` is its own text; `from_html` says a part read was HTML;
    `direction_near_digits` says a direction control stood next to a digit (the module's docstring), so the email may
    show an amount in another order than its text reads."""

    sender: UntrustedText | None
    sender_name: UntrustedText
    subject: UntrustedText
    date: UntrustedText | None
    message_id: UntrustedText | None
    text: UntrustedText
    from_html: bool
    direction_near_digits: bool


class _Refused(Exception):
    def __init__(self, why: Why) -> None:
        super().__init__(why.value)
        self.why = why


def _ascii_param(value: object, why: Why) -> str:
    """A parameter's value as its text: an RFC 2231 value's text part (never decoded through the codec it names);
    one that is not ASCII is refused with `why` (charset names, boundaries and Content-IDs are ASCII)."""
    text = cast("tuple[str, str, str]", value)[2] if isinstance(value, tuple) else cast("str", value)
    if not text.isascii():
        raise _Refused(why)
    return text


class _Message(Message):
    """The stdlib's message, but for its boundary, read without a codec (the parser asks for it)."""

    @overload
    def get_boundary(self, failobj: None = None) -> str | None: ...
    @overload
    def get_boundary[T](self, failobj: T) -> str | T: ...
    @override
    def get_boundary(self, failobj: object = None) -> object:
        value: object = self.get_param("boundary")
        if value is None:
            return failobj
        if isinstance(value, tuple):
            raise _Refused(Why.MALFORMED)  # a boundary in RFC 2231 form: no mailer writes one
        return unquote(
            _ascii_param(value, Why.MALFORMED)
        ).rstrip()  # as the stdlib reads it (RFC 2046: no space at its end)


class _Parts:
    """The parser's message factory, counting the entities it makes for one email."""

    def __init__(self) -> None:
        self.count = 0

    def __call__(self, policy: policy.Compat32 = policy.compat32) -> Message:
        self.count += 1
        if self.count > MAX_PARTS:
            raise _Refused(Why.TOO_MANY_PARTS)
        return _Message(policy=policy)


def _parse(data: bytes) -> Message:
    parts = _Parts()
    parser = BytesFeedParser(_factory=parts, policy=policy.compat32)
    parts.count = 0  # the parser makes one message at its start to learn the factory's style
    parser.feed(data)
    return parser.close()


_ASCII = frozenset({"us-ascii", "ascii", "ansi_x3.4-1968"})
"""ASCII's labels, read as UTF-8 (its superset; S1512 D6), where the WHATWG standard reads windows-1252: the two differ
only on bytes that are no ASCII character, so never on a digit."""
_BOMS = ((b"\xef\xbb\xbf", "utf_8"), (b"\xff\xfe", "utf_16_le"), (b"\xfe\xff", "utf_16_be"))
_REACHING = frozenset("\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")
"""The nine embeddings, overrides and isolates (and their ends): their reach runs to the end of the line."""
_CONTROL = re.compile("[" + DIRECTION_CONTROLS + "]")
_STRONG = frozenset({"L", "R", "AL"})
"""The bidirectional classes of letters, which end a mark's reach over the digits beside it."""


def _decode(data: bytes, charset: str | None) -> str:
    """Bytes decoded strictly by a WHATWG label's codec (`charsets`); none or an ASCII label is UTF-8."""
    label = (charset or "").strip(" \t\n\f\r").lower()
    codec = "utf_8" if not label or label in _ASCII else codec_of(label)
    if codec is None:
        raise _Refused(Why.UNKNOWN_CHARSET)
    try:
        text = data.decode(codec)
    except UnicodeError:
        raise _Refused(Why.UNDECODABLE) from None
    return text


_ENCODED_WORD = re.compile(r"=\?([^?\s]+)\?([QqBb])\?([^?\s]*)\?=")
_FOLD = re.compile(r"\r?\n")


def _raw(value: str) -> str:
    """A header's raw value (the parser keeps its bytes as surrogate escapes), unfolded, read as UTF-8."""
    try:
        return _FOLD.sub("", value).encode("ascii", "surrogateescape").decode("utf-8")
    except UnicodeError:
        raise _Refused(Why.UNDECODABLE) from None


def _word(match: re.Match[str]) -> tuple[str, bytes] | None:
    """One encoded word's charset and bytes, or None when its encoding is damaged (left as written, RFC 2047)."""
    charset, encoding, text = match.group(1).split("*", 1)[0].lower(), match.group(2).upper(), match.group(3)
    try:
        raw = text.encode("ascii")
        if encoding == "B":
            return charset, base64.b64decode(raw + b"=" * (-len(raw) % 4), validate=True)
        return charset, binascii.a2b_qp(raw, header=True)
    except (UnicodeError, binascii.Error, ValueError):
        return None


def _words(value: str) -> str:
    """RFC 2047 encoded words decoded: the space between two adjacent words dropped, and the bytes of adjacent words
    of one charset decoded together (a character may be split between them)."""
    out: list[str] = []
    run: list[bytes] = []
    run_charset: str | None = None
    at = 0

    def flush() -> None:
        if run_charset is not None:
            out.append(_decode(b"".join(run), run_charset))
        run.clear()

    for match in _ENCODED_WORD.finditer(value):
        gap = value[at : match.start()]
        word = _word(match)
        adjacent = run_charset is not None and not gap.strip()
        if word is None:
            flush()
            run_charset = None
            out.append(gap + match.group())
        elif adjacent and word[0] == run_charset:
            run.append(word[1])
        else:
            flush()
            if not adjacent:
                out.append(gap)
            run_charset = word[0]
            run.append(word[1])
        at = match.end()
    flush()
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


def _shows(char: str) -> bool:
    """Whether a character of an address is one a reader sees: no space, control, format or unassigned character,
    nothing default-ignorable, no direction control."""
    return (
        unicodedata.category(char)[0] not in "CZ"
        and not char.isspace()
        and not INVISIBLE.match(char)
        and char not in DIRECTION_CONTROLS
    )


def _sender(values: list[str]) -> tuple[UntrustedText | None, UntrustedText]:
    if len(values) != 1:
        return None, UntrustedText("")
    raw = _raw(values[0])
    pairs = getaddresses([raw])
    if len(pairs) != 1:
        return None, UntrustedText("")
    name, address = pairs[0]
    if address.count("@") != 1 or address not in raw or not all(map(_shows, address)):
        return None, UntrustedText("")
    local, _, domain = address.partition("@")
    if not local or not domain:
        return None, UntrustedText("")
    return UntrustedText(address), UntrustedText(_one_line(_words(name)))


def _first(found: dict[str, list[str]], name: str) -> UntrustedText | None:
    """The first field of the name as written, on one line; None when there is none or it is empty."""
    values = found.get(name)
    text = _one_line(_raw(values[0])) if values else ""
    return UntrustedText(text) if text else None


def _children(part: Message) -> list[Message]:
    """A multipart's parts. A part that is not one is never asked for its payload undecoded: the stdlib then decodes
    8-bit bytes with the charset the part names, through any codec, raising on a NUL in an RFC 2231 name."""
    if not part.is_multipart():
        return []
    payload: object = part.get_payload()
    if not isinstance(payload, list):
        return []
    items = cast("list[object]", payload)
    return [child for child in items if isinstance(child, Message)]


def _attachment(part: Message) -> bool:
    """A part a client shows as an attachment: a disposition other than `inline` (RFC 2183: one this reader does not
    know is an attachment), or a text part with a file name."""
    disposition = part.get_content_disposition()
    if disposition is not None and disposition != "inline":
        return True
    named = part.get_param("name") is not None or part.get_param("filename", header="content-disposition") is not None
    return part.get_content_maintype() != "multipart" and named


def _payload(part: Message) -> bytes:
    payload = part.get_payload(decode=True)
    if not isinstance(payload, bytes):
        raise _Refused(Why.MALFORMED)
    return payload


def _shown(part: Message) -> bool:
    """Whether a part of an alternative is one a client can show (RFC 2046), an HTML part of nothing but spaces not."""
    if part.get_content_maintype() == "message" or _attachment(part):
        return False
    match part.get_content_type():
        case "text/plain":
            return True
        case "text/html":
            return bool(_payload(part).strip())
        case _:
            return part.get_content_maintype() == "multipart"


def _root(part: Message, children: list[Message]) -> Message | None:
    """A `multipart/related` part's root: the child whose `Content-ID` its `start` names, else its first."""
    start = part.get_param("start")
    if start is None:
        return children[0] if children else None
    wanted = _ascii_param(start, Why.MALFORMED).strip().strip("<>")
    for child in children:
        if (child.get("content-id") or "").strip().strip("<>") == wanted:
            return child
    raise _Refused(Why.MALFORMED)


_SINGLE = ("content-type", "content-disposition", "content-transfer-encoding")


def _each_part_sound(message: Message) -> None:
    """Every part names its type, disposition and transfer encoding at most once, and its header block holds only
    header lines: else which header a client takes, or where its body starts, is not known here (`malformed`, refuse
    first)."""
    stack = [message]
    while stack:
        part = stack.pop()
        if any(len(part.get_all(name) or []) > 1 for name in _SINGLE) or any(
            isinstance(defect, errors.MissingHeaderBodySeparatorDefect) for defect in part.defects
        ):
            raise _Refused(Why.MALFORMED)
        stack.extend(_children(part))


def _body(message: Message) -> list[Message]:
    """The parts read, in order (the module's walk), or the reason there are none."""
    read: list[Message] = []
    attached_email = attachment = False
    stack = [message]
    while stack:
        part = stack.pop()
        if part.get_content_maintype() == "message":
            attached_email = True
            continue
        if _attachment(part):
            attachment = True
            continue
        if part.is_multipart():
            children = _children(part)
            match part.get_content_subtype():
                case "alternative":
                    shown = [child for child in children if _shown(child)]
                    stack.extend(shown[-1:])
                    attached_email |= any(c.get_content_maintype() == "message" for c in children)
                    attachment |= any(_attachment(c) for c in children)
                case "related":
                    stack.extend([root] if (root := _root(part, children)) is not None else [])
                case _:
                    stack.extend(reversed(children))
            continue
        if part.get_content_type() in {"text/html", "text/plain"}:
            read.append(part)
    if read:
        return read
    raise _Refused(Why.ONLY_ATTACHED_EMAIL if attached_email else Why.ONLY_ATTACHMENT if attachment else Why.NO_TEXT)


def _charset(part: Message) -> str | None:
    """The part's charset name; None when it names none (UTF-8 is read); a name that is not ASCII refuses."""
    value: object = part.get_param("charset")
    if value is None:
        return None
    return _ascii_param(value, Why.UNKNOWN_CHARSET) or None


def _flag(part: Message, name: str) -> str:
    value: object = part.get_param(name)
    return "" if value is None else _ascii_param(value, Why.MALFORMED).lower()


def _unflow(text: str, delsp: bool) -> str:
    """RFC 3676 `format=flowed` undone: a line ending in a space joins the next line of its quote depth (its space
    removed when `delsp=yes`), space-stuffing removed; the signature line `-- ` stays fixed."""
    out: list[str] = []
    paragraph: list[str] = []
    depth: int | None = None
    for line in text.split("\n"):
        quotes = len(line) - len(line.lstrip(">"))
        content = line[quotes:].removeprefix(" ")
        flowed = content.endswith(" ") and content != "-- "
        if paragraph and quotes != depth:
            out.append(">" * (depth or 0) + "".join(paragraph))
            paragraph = []
        depth = quotes
        paragraph.append(content[:-1] if flowed and delsp else content)
        if not flowed:
            out.append(">" * quotes + "".join(paragraph))
            paragraph = []
    if paragraph:
        out.append(">" * (depth or 0) + "".join(paragraph))
    return "\n".join(out)


def _body_text(payload: bytes, charset: str | None) -> str:
    """A part's bytes as text: a byte order mark decides its encoding, as a client's decoder lets it (WHATWG)."""
    for bom, codec in _BOMS:
        if payload.startswith(bom):
            try:
                return payload[len(bom) :].decode(codec)
            except UnicodeError:
                raise _Refused(Why.UNDECODABLE) from None
    return _decode(payload, charset)


def _text(part: Message) -> str:
    text = _body_text(_payload(part), _charset(part))
    if part.get_content_type() == "text/html":
        return html_to_text(text)
    if _flag(part, "format") == "flowed":
        text = _unflow(text.replace("\r\n", "\n"), _flag(part, "delsp") == "yes")
    return plain_text(text)


def read_email(data: bytes) -> EmailDoc | Unreadable:
    """One email's headers and its own text, or the reason it could not be read (the module's docstring)."""
    if len(data) > MAX_EMAIL_BYTES:
        return Unreadable(Why.TOO_LARGE)
    try:
        message = _parse(data)
        found = _headers(message)
        sender, sender_name = _sender(found.get("from", []))
        subject = found.get("subject")
        _each_part_sound(message)
        parts = _body(message)
        text = "\n\n".join(t for t in (_text(part) for part in parts) if t)
        if not text:
            return Unreadable(Why.NO_TEXT)
        subject_text = _one_line(_words(_raw(subject[0]))) if subject else ""
        doc = EmailDoc(
            sender=sender,
            sender_name=_unmarked(sender_name.text) or UntrustedText(""),
            subject=_unmarked(subject_text) or UntrustedText(""),
            date=_unmarked_field(_first(found, "date")),
            message_id=_unmarked_field(_first(found, "message-id")),
            text=_unmarked(text, one_line=False) or UntrustedText(""),
            from_html=any(part.get_content_type() == "text/html" for part in parts),
            direction_near_digits=any(near_digits(t) for t in (sender_name.text, subject_text, text)),
        )
    except _Refused as refused:
        return Unreadable(refused.why)
    return doc if doc.text.text else Unreadable(Why.NO_TEXT)


def near_digits(text: str) -> bool:
    """Whether a direction control stands next to a digit in a text (the module's docstring): a digit of any script
    (Unicode's `Nd`) on its line with no letter (a character of a strong direction) between them, on either side;
    for an embedding, override or isolate, any digit after it on the line. One pass, linear."""
    if not _CONTROL.search(text):
        return False
    for line in text.split("\n"):
        digit_before = control_before = reaching = False
        for char in line:
            if char in DIRECTION_CONTROLS:
                if digit_before:
                    return True
                control_before = True
                reaching = reaching or char in _REACHING
            elif char.isdecimal():
                if control_before or reaching:
                    return True
                digit_before = True
            elif unicodedata.bidirectional(char) in _STRONG:
                digit_before = control_before = False
    return False


def _unmarked(text: str, *, one_line: bool = True) -> UntrustedText | None:
    """A text without its direction controls, cleaned again; None when nothing is left."""
    if _CONTROL.search(text):
        text = plain_text(_CONTROL.sub("", text))
        text = _one_line(text) if one_line else text
    return UntrustedText(text) if text else None


def _unmarked_field(field: UntrustedText | None) -> UntrustedText | None:
    return None if field is None else _unmarked(field.text)
