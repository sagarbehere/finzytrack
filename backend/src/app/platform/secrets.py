"""The secrets of one workspace: the file's format, the mailbox sign-in, and the resolver's port (A-email-import B.2
"Secrets", B.4, Q16, T12, T23, T38; ADR-0021 with its amendments of 2026-12-17 and 2026-12-19; S1506 D5, D6).

**What is kept.** Each workspace has one file in the app folder, `secrets/<key>.env` (the adapter,
`app.platform.adapters.secrets_file`), never in the workspace folder (INV-27, INV-30). It holds two kinds of entry:
- a **`${NAME}` secret**, found by its name (ADR-0021; an email rule's `imap_server.username` written as `${NAME}`,
  joint read L9). Nothing in the window sets one yet: a person may write it into the file;
- an **email password, by mailbox sign-in** (server, port, user name; owner, Q16: "Per mailbox sign-in
  (Recommended)"). A rule finds its password by its own sign-in, so rules that read one mailbox share it, and a password
  is only ever found for the sign-in it was typed for: a rule moved to another server finds none until one is typed
  for that server, and Undo of the move finds the old one again (T12). Nothing here drops or renames an entry when a
  rule changes; only `secrets.clear` (the window) and Forget's `remove_workspace` remove.

**The sign-in's normal form** (`sign_in`; D6): the server stripped, lower-cased and without one trailing dot (DNS names
are case-blind; a name still ending in a dot after it has an empty label and is refused, round 1 F-2: so the normal
form of a normal form is itself), 1 to `MAX_SERVER` printable characters with no space; the port 1 to 65535 (never a
bool); the user name exactly as typed, 1 to `MAX_USER` printable characters, never case-folded, so a mismatch reads
"needs its password" (fail safe). Anything else is no sign-in (None).

**The file's format** (format 1; D5): UTF-8 lines, each ending in LF. An optional first line `HEADER`
(`# finzytrack-secrets format <n>`): `n` above 1 is a newer format, never read as ours and never rewritten (INV-17); no
such line is format 1. Then, in any order, blank lines, `#` comment lines, and entries:
- `NAME="<value>"`: NAME `[A-Za-z_][A-Za-z0-9_]{0,63}`;
- `imap ["<server>",<port>,"<user>"]="<value>"`: the sign-in in normal form, as compact JSON.
Each value is one JSON string of 1 to `MAX_SECRET` characters with no control character and no lone surrogate. The
writer (`encode`) puts the header first, then the names, then the sign-ins, each sorted, every value with
`ensure_ascii`, so one set of entries has one byte form; comments are not kept by a rewrite. **Fail closed** (INV-22):
anything else, a name or a sign-in twice, more than `MAX_ENTRIES` entries or `MAX_BYTES` bytes is `Damaged`, and the
adapter then refuses every change and resolves nothing.

**The values** stay `Secret`s from the file to the one place that sends them (T23); `encode` is the one place here that
reveals them, to write the file. Nothing here logs.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, Literal, Protocol, cast

from app.domain.text import Secret

__all__ = [
    "HEADER",
    "MAX_BYTES",
    "MAX_ENTRIES",
    "MAX_SECRET",
    "MAX_SERVER",
    "MAX_USER",
    "Cleared",
    "Damaged",
    "Entries",
    "Listing",
    "Newer",
    "NotSaved",
    "NotSavedWhy",
    "Saved",
    "SecretResolver",
    "SignIn",
    "TooLarge",
    "Unavailable",
    "UnavailableWhy",
    "encode",
    "parse",
    "printable",
    "secret_problem",
    "sign_in",
    "valid_name",
]

FORMAT: Final = 1
HEADER: Final = b"# finzytrack-secrets format 1\n"
_HEADER_LINE: Final = re.compile(rb"# finzytrack-secrets format ([1-9][0-9]{0,8})\n")
_HEADER_START: Final = b"# finzytrack-secrets format "
MAX_BYTES: Final = 64 * 1024
MAX_ENTRIES: Final = 256
MAX_SECRET: Final = 1024
MAX_SERVER: Final = 253
MAX_USER: Final = 320
_NAME: Final = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")
_IMAP: Final = "imap "

type UnavailableWhy = Literal["damaged", "newer", "unreadable", "shared"]
type NotSavedWhy = Literal["damaged", "newer", "unreadable", "shared", "write_failed", "full", "removed"]


@dataclass(frozen=True, slots=True, order=True)
class SignIn:
    """A mailbox sign-in in normal form (the module's docstring); made only through `sign_in`."""

    server: str
    port: int
    user: str


def printable(text: str) -> bool:
    """No control character, no line or paragraph break of any kind but U+2028/U+2029 (which are text), no lone
    surrogate: what a secret, a server or a user name may hold."""
    return all(unicodedata.category(c) not in ("Cc", "Cs") for c in text)


def sign_in(server: str, port: int, user: str) -> SignIn | None:
    """The sign-in in normal form, or None when it is out of form (the module's docstring)."""
    host = server.strip()
    if host.endswith("."):
        host = host[:-1]
    host = host.lower()
    if host.endswith("."):  # S1506 round 1 (F-2, F-7): a second dot is an empty label, no host name; refused, so the
        return None  # normal form is a fixed point (it is its own normal form, and a stored key is found again)
    if not 1 <= len(host) <= MAX_SERVER or not printable(host) or any(c.isspace() for c in host):
        return None
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:  # pyright: ignore[reportUnnecessaryIsInstance]
        return None
    if not 1 <= len(user) <= MAX_USER or not printable(user) or user != user.strip():
        return None
    return SignIn(host, port, user)


def valid_name(name: str) -> bool:
    """A `${NAME}` secret's name (the module's docstring)."""
    return _NAME.fullmatch(name) is not None


def _valid_value(value: str) -> bool:
    return 1 <= len(value) <= MAX_SECRET and printable(value)


def secret_problem(secret: Secret) -> str | None:
    """Why `secret` cannot be kept (a rule's words, never the value), or None: 1 to `MAX_SECRET` characters, no control
    character or line break (an IMAP sign-in sends none, and the file keeps one line per entry)."""
    value = secret.reveal()
    if not 1 <= len(value) <= MAX_SECRET:
        return f"a secret has 1 to {MAX_SECRET} characters"
    if not printable(value):
        return "a secret has no control character or line break"
    return None


@dataclass(frozen=True, slots=True)
class Entries:
    """One workspace's entries: those of `names` by their `${NAME}`, those of `passwords` by their sign-in."""

    names: Mapping[str, Secret]
    passwords: Mapping[SignIn, Secret]


class TooLarge(ValueError):
    """`encode`: the entries pass the file's bound (`MAX_ENTRIES`, `MAX_BYTES`); the store answers `NotSaved("full")`
    (S1506 round 1, F-3)."""


@dataclass(frozen=True, slots=True)
class Damaged:
    """The file is not exactly format 1 (the module's docstring)."""


@dataclass(frozen=True, slots=True)
class Newer:
    """The file is of a newer format: never read as ours, never rewritten (INV-17)."""


def parse(data: bytes) -> Entries | Damaged | Newer:
    """The entries of the file's bytes (the module's docstring); `b""` (nothing there) is no entry."""
    header = _HEADER_LINE.match(data)
    if header is not None:
        if int(header.group(1)) > FORMAT:
            return Newer()
        body = data[header.end() :]
    elif data.startswith(_HEADER_START):
        return Damaged()  # a header out of form (`format 0`, `format x`, `format 01`)
    else:
        body = data
    if len(data) > MAX_BYTES or (body and not body.endswith(b"\n")):
        return Damaged()
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        return Damaged()
    names: dict[str, Secret] = {}
    passwords: dict[SignIn, Secret] = {}
    for line in text.split("\n")[:-1] if text else ():
        if line == "" or line.startswith("#"):
            if not printable(line):
                return Damaged()
            continue
        entry = _entry(line)
        if entry is None:
            return Damaged()
        key, value = entry
        held: dict[str, Secret] | dict[SignIn, Secret] = names if isinstance(key, str) else passwords
        if key in held or len(names) + len(passwords) >= MAX_ENTRIES:
            return Damaged()
        held[key] = value  # type: ignore[index]
    return Entries(names, passwords)


def _entry(line: str) -> tuple[str | SignIn, Secret] | None:
    if line.startswith(_IMAP):
        decoder = json.JSONDecoder(parse_float=Decimal)
        try:
            raw, end = decoder.raw_decode(line, len(_IMAP))
        except (ValueError, RecursionError):  # RecursionError: JSON nested past the interpreter's limit (round 1 RT-4)
            return None
        if not _is_sign_in(raw) or line[len(_IMAP) : end] != _compact(raw) or line[end : end + 1] != "=":
            return None
        server, port, user = raw
        key: str | SignIn | None = sign_in(server, port, user)
        if key is None or key != SignIn(server, port, user):  # only the normal form is written
            return None
        rest = line[end + 1 :]
    else:
        name, eq, rest = line.partition("=")
        if not eq or not valid_name(name):
            return None
        key = name
    value = _value(rest)
    return None if value is None else (key, Secret(value))


def _is_sign_in(raw: object) -> bool:
    if not isinstance(raw, list) or len(raw) != 3:  # pyright: ignore[reportUnknownArgumentType]
        return False
    server, port, user = cast("list[object]", raw)
    return isinstance(server, str) and type(port) is int and isinstance(user, str)


def _compact(raw: object) -> str:
    return json.dumps(raw, ensure_ascii=True, separators=(",", ":"))


def _value(text: str) -> str | None:
    """One whole JSON string, a valid value, or None."""
    if not text.startswith('"'):
        return None
    try:
        value, end = json.JSONDecoder(parse_float=Decimal).raw_decode(text)
    except ValueError:  # a value starts with `"`, so it is read as one string: it never nests (round 1, RT-4)
        return None
    if end != len(text) or not isinstance(value, str) or not _valid_value(value):
        return None
    return value


def encode(entries: Entries) -> bytes:
    """The file's one byte form of `entries` (the module's docstring); `ValueError` for what `parse` would refuse.
    The one place here that reveals a secret (T23)."""
    if len(entries.names) + len(entries.passwords) > MAX_ENTRIES:
        msg = "more entries than the file's bound"
        raise TooLarge(msg)
    lines: list[str] = []
    for name in sorted(entries.names):
        if not valid_name(name):
            msg = "a secret's name is out of form"
            raise ValueError(msg)
        lines.append(f"{name}={_encoded(entries.names[name])}")
    for key in sorted(entries.passwords):
        if sign_in(key.server, key.port, key.user) != key:
            msg = "a sign-in is not in normal form"
            raise ValueError(msg)
        lines.append(f"{_IMAP}{_compact([key.server, key.port, key.user])}={_encoded(entries.passwords[key])}")
    data = HEADER + "".join(f"{line}\n" for line in lines).encode("ascii")
    if len(data) > MAX_BYTES:
        msg = "more bytes than the file's bound"
        raise TooLarge(msg)
    return data


def _encoded(secret: Secret) -> str:
    value = secret.reveal()
    if not _valid_value(value):
        msg = "a secret's value is out of form"
        raise ValueError(msg)
    return json.dumps(value, ensure_ascii=True)


# --- what the store answers -------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Unavailable:
    """The file cannot be used: `damaged` (not exactly ours: its content, a link, not a regular file), `newer`,
    `unreadable` (the system refused the read), `shared` (POSIX: another account may change it). A rule that needs a
    secret is then disabled, never run with an empty value (ADR-0021)."""

    why: UnavailableWhy


@dataclass(frozen=True, slots=True)
class Saved:
    """The change is in the file (a failed folder sync after the rename included: whether it survives a power loss is
    not known, as `app_files`)."""


@dataclass(frozen=True, slots=True)
class Cleared:
    """The password is not in the file now; `was_there`: whether this call removed it."""

    was_there: bool


@dataclass(frozen=True, slots=True)
class NotSaved:
    """Nothing changed on disk: the file could not be used (`Unavailable`'s reasons), its replace failed before its
    rename (`write_failed`; the old bytes stand), the change would pass the file's bound (`full`, round 1 F-3), or the
    workspace's secrets were removed in this run (`removed`: Forget; round 1 RT-1, F-5)."""

    why: NotSavedWhy


@dataclass(frozen=True, slots=True)
class Listing:
    """What a workspace's file holds, never a value: its sign-ins and its names, each sorted."""

    sign_ins: tuple[SignIn, ...]
    names: tuple[str, ...]


class SecretResolver(Protocol):
    """One workspace's secrets, read per call (ARCHITECTURE.md §2.3 port table; ADR-0021: a rule sees only its
    workspace's scope). None: nothing kept for it; `Unavailable`: the file cannot be used."""

    def password(self, sign_in: SignIn, /) -> Secret | Unavailable | None: ...
    def named(self, name: str, /) -> Secret | Unavailable | None: ...
