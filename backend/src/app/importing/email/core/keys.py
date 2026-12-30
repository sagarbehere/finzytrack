"""The element of the import key that names one email, frozen (ADR-0026 amendment of 2026-12-17, item 1, with its
notes of 2026-12-27 giving the exact bytes and of 2026-12-28 giving the fallback its own kind; A-email-import B.4
`keys.py`, T6; INV-21: read forever, a change is a `v2`).

The first 32 lowercase hex digits of SHA-256, after a prefix that names the kind:
- with a Message-ID, `v1:email:` (an id the sender gave the email): over `mid:` and its value's bytes, unfolded
  (every CR and LF removed), spaces and tabs stripped from both ends, and one pair of enclosing angle brackets removed;
- with none, or one that is empty so read, `v1:emailh:` (a hash Finzytrack makes of the email's content, a guess at
  its identity, so never among the matcher's bank-given kinds; S1510's `match.BANK_KINDS`): over `raw:`, the `From`
  value, LF, the `Date:` value (each read as the Message-ID is, without the bracket rule; empty when missing), LF, and
  the lowercase hex SHA-256 of the raw body bytes. Never the extracted text, which a better reader may change.

The bytes are the message's own, read here without the `email` package, so no parser's version can move them: the
header block ends at the first empty line (a line of nothing but an optional CR); the body is every byte after that
line, as received; a line starting with a space or a tab continues the field above it; a field's name is the bytes
before its first colon, matched without regard to ASCII case (a space before the colon makes another name); a line
with no colon that continues nothing is skipped; the first field of a name counts.

A stored element is never recomputed (ADR-0026): the caller writes this once, from the bytes it fetched."""

from __future__ import annotations

import hashlib

__all__ = ["email_element", "email_element_of_message_id"]

_PREFIX = "v1:email:"
_FALLBACK_PREFIX = "v1:emailh:"
_WSP = b" \t"
_READ = frozenset({b"message-id", b"from", b"date"})


def _digest(data: bytes, prefix: str = _PREFIX) -> str:
    return prefix + hashlib.sha256(data).hexdigest()[:32]


def _value(raw: bytes) -> bytes:
    return raw.replace(b"\r", b"").replace(b"\n", b"").strip(_WSP)


def _message_id(raw: bytes) -> bytes:
    value = _value(raw)
    if len(value) >= 2 and value.startswith(b"<") and value.endswith(b">"):
        value = value[1:-1]
    return value


def email_element_of_message_id(message_id: bytes) -> str:
    """The element of a Message-ID as written (with or without its angle brackets), such as v0.3 kept it (BL-1530)."""
    return _digest(b"mid:" + _message_id(message_id))


def _split(data: bytes) -> tuple[dict[bytes, bytes], bytes]:
    """The first value of each field read (by its lower-cased name) in the header block, and the body's bytes."""
    fields: dict[bytes, list[bytes]] = {}
    current: bytes | None = None
    at = 0
    while at < len(data):
        end = data.find(b"\n", at)
        line_end = len(data) if end == -1 else end + 1
        line = data[at:line_end]
        at = line_end
        content = line.removesuffix(b"\n").removesuffix(b"\r")
        if not content:
            return _joined(fields), data[at:]
        if content[:1] in (b" ", b"\t"):
            if current is not None:
                fields[current].append(line)
            continue
        name, colon, value = line.partition(b":")
        if not colon:
            current = None
            continue
        key = name.lower()
        if key not in _READ or key in fields:
            current = None  # a field not read, or not the first of its name
            continue
        fields[key] = [value]
        current = key
    return _joined(fields), b""


def _joined(fields: dict[bytes, list[bytes]]) -> dict[bytes, bytes]:
    return {name: b"".join(lines) for name, lines in fields.items()}


def email_element(data: bytes) -> str:
    """The element of one email's bytes (the module's rules)."""
    fields, body = _split(data)
    message_id = fields.get(b"message-id")
    if message_id is not None and (mid := _message_id(message_id)):
        return _digest(b"mid:" + mid)
    sender, date = _value(fields.get(b"from", b"")), _value(fields.get(b"date", b""))
    content = b"raw:" + sender + b"\n" + date + b"\n" + hashlib.sha256(body).hexdigest().encode()
    return _digest(content, _FALLBACK_PREFIX)
