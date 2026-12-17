"""The AI app keys' store: one named key per AI app (BL-0518; `design/specs/verticals/S-K-ai-app-keys.md` §3, K1a;
ADR-0040 note of 2026-12-13; the owner, 2026-12-13: "As recommended for Q1 to Q5").

**The key** is `ftk_<id>_<secret>`: `id` 8 random bytes, `secret` 32 random bytes, each base64url without padding (11
and 43 characters). It is read only by `KEY_PATTERN` (base64url holds `_` and `-`, so a key is never split at `_`);
anything else is no key. The key is told once, in `Created`, and never kept: the file holds only its fingerprint,
`key_hash` (SHA-256 of `"ftk-1\\0" + id + "\\0" + secret`, hex). A plain SHA-256 is enough because the secret is 32
random bytes (slow hashes are for passwords people choose). Nothing here logs (INV-23).

**The file** `agent_keys.json` in the app folder (machine-local, never in a workspace), format 1, exactly:
`{"format": 1, "keys": [{"id", "name", "may": "read" | "change", "per_hour", "created_at", "last_used_on",
"last_seen_as", "revoked_at", "hash"}]}`, `hash` null once revoked. At most `MAX_KEYS` keys, revoked ones included,
and `MAX_BYTES` (INV-10). Read once, at the start (`AgentKeys.load`, from `app.main.build_user_container`); written
whole by `replace_app_file` (0600, synced, a rename), only under the store's lock. One store per app folder per process
(the composition root makes it; a second would share the temporary's name).

**Fails closed** (INV-22): what is not exactly format 1 is no list, and every key is refused:
- `KeysDamaged`: not UTF-8 JSON, a byte order mark, a member named twice in one object, not the shape above (any other
  field included: a newer build that adds one writes format 2), a doubled id or name, a value out of bounds, a link or
  anything but a regular file at the name, larger than `MAX_BYTES`;
- `KeysNewer`: an integer `format` above 1 (INV-17: never rewritten, never read as ours), a file larger than
  `MAX_BYTES` included when its first `MAX_BYTES` bytes hold a top-level `format` member above 1, wherever it stands
  among the members (`top_format`; S0323 round 1, V-7; round 2, V2-3: the encoder sorts members), so a newer list
  over our bound is told as newer, not damaged. Limit: a newer list whose members before `format` fill our bound is
  damaged here;
- `KeysUnreadable`: the system refused the read (a permission, an I/O error): it may pass at the next start;
- `KeysShared` (POSIX; S0323 round 1, red team RT-1): the file is not owned by the user running Finzytrack, or its group
  or others may write it (`app_folder.others_may_change`, judged on the open file), so another user account could have
  planted a fingerprint for a key it knows. Refused, never tightened: the start makes the user's app folder private
  (`app_folder.prepare`), since a folder's write bits decide only what may be added from now on, but a file's decide
  its bytes, which may already have been changed in a way no check can see (S0323 round 2, V2-1). Finzytrack makes
  the file 0600, so this meets only a file copied or restored by hand. Fixed by the user, then a restart.
In each, every change is refused (`Refused("damaged" | "newer" | "unreadable" | "shared")`) and the file is never
replaced.
"Start a new list…" for a damaged file is K3a's (BL-0550).

**Changes** (`create`, `change`, `revoke`, `remove`), each under the store's one lock: the new list is computed from
the published one, encoded, and written. **In memory first** (as `AgentSwitch.turn`): while a change of a key is
written, the key in force is the more restricted of the old and the new entry (revoked if either is, `read` if either
is, the lower limit), so the next check is held to a revoke or a lower level at once; a call already admitted finishes.
**The outcome follows the bytes** (as `app.workspaces.registry`): a replace that failed before its rename
(`replaced=False`) left the old file, so nothing changed on disk, and a change of an existing key then **blocks it in
memory until the app restarts** (`Blocked`: the design's "Not saved: … is blocked until Finzytrack restarts. It may
then connect again."), a rename included (one rule, as the switch's failed write leaves agents off in both
directions); a failed create or remove changed nothing (`NotSaved`). A replace that failed only at the folder's sync
(`replaced=True`) has the new file in place: the change is published and answered as made (whether it survives a power
loss is not known).

**The check** (`check`, wired into the caller gate by K1b): the key by the pattern only; the entry by its id; its
fingerprint against the stored one with `hmac.compare_digest`; an unknown, revoked or blocked id is compared against a
fixed dummy digest (kept; the id is not secret, so this claims nothing about timing). `check` and `keys` read the
published value without the lock and do no I/O (they run on the event loop from K1b on).

**Names:** 1 to `NAME_MOST` characters, printable (`str.isprintable`: no control or line-break character, no lone
surrogate), no space at either end, unique among every listed key, revoked ones included, compared in `name_fold`'s
form (NFKC, then case folded: `Café` typed in two ways is one name, and so are `Tallyfox` with a fullwidth `T` and
`TALLYFOX`; S0323 round 1, red team RT-5); display only: every check and change names a key by its id. Stated limit:
look-alikes from other scripts (a Cyrillic letter Te for a Latin `T`) are different names; names are typed only in
the window, by the user.

**Last used and "last seen as"** (S0331, K1b; design §3): each call the gate admitted with a valid key is noted in
memory (`note_use`, on the event loop, no I/O): the civil day now (INV-07) and the name the app claims (`X-FT-Client`,
at most `SEEN_MOST` printable ASCII characters, untrusted; kept from before when the call claims none). `state` and
every change's write show the uses laid over the list. The file is written for them only when a key's day differs from
the file's (`note_use` answers True at most once per key per day, and the caller runs `save_uses` on a worker it does
not wait for); `save_uses` writes under the store's lock from the published list, so it never undoes a change, and a
list that is not ours is never written. `note_use` and each publish, which keeps only the listed keys' uses (INV-10),
share one small lock held for a dict build, so a use noted while a write publishes is kept. A failed write changes
nothing and is not asked again that day (a change to the list that day still writes the uses); the call is never
failed by it. Stated: a crash or a stop at the moment of a day's first call (a stop cancels the write if no worker
has started it yet, S1001) loses that day's use with the memory that held it, and it is never written: the file keeps
the last day written, which can be several days back, until a call after the next start writes its own day. A failed
write leaves the file the same way until a later day's first call (or a change to the list).

Stated limits: a hand edit of the file while the app runs is not seen until the next start, and the next change
replaces it (as every app-level file).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import threading
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Final, Literal, cast

from app.domain.dates import civil_date
from app.platform.adapters.app_files import (
    NotAFileError,
    ReplaceFailedError,
    SharedFileError,
    read_app_file,
    replace_app_file,
)
from app.platform.adapters.app_folder import AppFolder
from app.platform.clock import Clock

__all__ = [
    "FORMAT",
    "ID_PATTERN",
    "KEYS_FILE",
    "KEY_ID_PATTERN",
    "KEY_PATTERN",
    "MAX_BYTES",
    "MAX_KEYS",
    "NAME_MOST",
    "PER_HOUR_DEFAULT",
    "PER_HOUR_MOST",
    "SEEN_MOST",
    "AgentKeys",
    "Blocked",
    "Created",
    "KeyEntry",
    "KeysDamaged",
    "KeysNewer",
    "KeysShared",
    "KeysState",
    "KeysUnreadable",
    "Made",
    "May",
    "NotSaved",
    "Outcome",
    "Refused",
    "decode_keys",
    "encode_keys",
    "key_hash",
    "name_fold",
    "parse_key",
    "read_keys",
    "valid_name",
]

type May = Literal["read", "change"]
type Use = tuple[str, str | None]
"""A key's use noted in memory: the civil day (ISO) and the name the app last claimed, if any."""
type Replace = Callable[[AppFolder, str, bytes], None]
type Random = Callable[[int], bytes]

KEYS_FILE: Final = "agent_keys.json"
FORMAT: Final = 1
MAX_KEYS: Final = 50
MAX_BYTES: Final = 64 * 1024
NAME_MOST: Final = 40
SEEN_MOST: Final = 100
PER_HOUR_MOST: Final = 1000
PER_HOUR_DEFAULT: Final = 60  # the owner, 2026-12-13, Q3: "As recommended" (B, 60)
ID_BYTES: Final = 8
SECRET_BYTES: Final = 32
KEY_PATTERN: Final = re.compile(r"ftk_([A-Za-z0-9_-]{11})_([A-Za-z0-9_-]{43})")
"""A key, read only with `fullmatch` (the design's `^ftk_[A-Za-z0-9_-]{11}_[A-Za-z0-9_-]{43}$`)."""
KEY_ID_PATTERN: Final = r"^[A-Za-z0-9_-]{11}$"
"""A key's id as an input's pattern (S1006: `changes.list`'s `key`); `ID_PATTERN` reads it with `fullmatch`."""
ID_PATTERN: Final = re.compile(r"[A-Za-z0-9_-]{11}")
"""A key's id (not secret: it finds the entry), read only with `fullmatch` (the trail's callers too, S1006)."""
HASH_PATTERN: Final = re.compile(r"[0-9a-f]{64}")
OBJECT_START: Final = re.compile(rb"\A[ \t\n\r]*\{")
SIGNIFICANT: Final = re.compile(rb'["{}\[\]]')
STRING_REST: Final = re.compile(rb'(?:[^"\\]|\\.)*"', re.DOTALL)
FORMAT_VALUE: Final = re.compile(rb"[ \t\n\r]*:[ \t\n\r]*([0-9]{1,9})[ \t\n\r]*[,}]")
"""The top-level scan of a list over `MAX_BYTES` (`top_format`): JSON's whitespace only, a string's escapes skipped."""
FIELDS: Final = frozenset(
    {"id", "name", "may", "per_hour", "created_at", "last_used_on", "last_seen_as", "revoked_at", "hash"}
)
MAYS: Final = ("read", "change")
TIME_MOST: Final = 40
"""A stored instant or day (`created_at`, `revoked_at`, `last_used_on`) is our ISO text; longer is not ours."""
DUMMY: Final = "0" * 64
"""Compared against when the id names no key that may be checked; no secret hashes to it in practice."""


@dataclass(frozen=True, slots=True)
class KeyEntry:
    """One AI app's key as the list keeps it: never the key itself, only its fingerprint (`hash`, None once revoked)."""

    id: str
    name: str
    may: May
    per_hour: int
    created_at: str
    last_used_on: str | None
    last_seen_as: str | None
    revoked_at: str | None
    hash: str | None = field(repr=False)  # not a secret, but kept out of every text (S0323 round 1, RT-3)

    @property
    def revoked(self) -> bool:
        return self.revoked_at is not None


@dataclass(frozen=True, slots=True)
class KeysDamaged:
    """The file is there but is not a list of ours (the module's docstring); `why` is for tests and the log's code."""

    why: str


@dataclass(frozen=True, slots=True)
class KeysNewer:
    """A newer Finzytrack's list (INV-17): never rewritten."""

    format: int


@dataclass(frozen=True, slots=True)
class KeysUnreadable:
    """The system refused the read; it may pass at the next start."""

    errno: int | None


@dataclass(frozen=True, slots=True)
class KeysShared:
    """POSIX: another user account may change the file (not the user's own, or its group or others may write it)."""


type KeysState = tuple[KeyEntry, ...] | KeysDamaged | KeysNewer | KeysUnreadable | KeysShared
type RefusedWhy = Literal[
    "damaged", "newer", "unreadable", "shared", "full", "name_invalid", "name_taken", "per_hour", "unknown", "revoked",
    "not_revoked",
]  # fmt: skip


@dataclass(frozen=True, slots=True)
class Created:
    """A new key: `key` is told this once and kept nowhere."""

    entry: KeyEntry
    key: str = field(repr=False)  # never in a text: a repr, an f-string, an assertion's diff (S0323 round 1, RT-3)


@dataclass(frozen=True, slots=True)
class Made:
    """A change written: the entry as the list holds it now (None after a remove)."""

    entry: KeyEntry | None


@dataclass(frozen=True, slots=True)
class Refused:
    """Nothing written, nothing changed."""

    why: RefusedWhy


@dataclass(frozen=True, slots=True)
class NotSaved:
    """A create or remove whose write failed before its rename: nothing changed."""

    errno: int | None


@dataclass(frozen=True, slots=True)
class Blocked:
    """A change of a key whose write failed before its rename: the file still holds the old entry, and the key is
    refused in memory until the app restarts (it may then connect again)."""

    entry: KeyEntry
    errno: int | None


type Outcome = Created | Made | Refused | NotSaved | Blocked


def key_hash(key_id: str, secret: str) -> str:
    """The fingerprint the list keeps of a key (the module's docstring)."""
    return hashlib.sha256(b"ftk-1\0" + key_id.encode("ascii") + b"\0" + secret.encode("ascii")).hexdigest()


def parse_key(text: str) -> tuple[str, str] | None:
    """`(id, secret)` of a key, by the pattern only; None for anything else."""
    m = KEY_PATTERN.fullmatch(text)
    return None if m is None else (m.group(1), m.group(2))


def name_fold(name: str) -> str:
    """The form in which two names are the same name (the module's docstring): NFKC, case folded, NFKC again, so the
    form is closed (case folding may leave a sequence NFKC composes otherwise: U+0390 against U+03AA U+0301; S0323
    round 2, V2-4; Unicode's NFKC_Casefold idea)."""
    return unicodedata.normalize("NFKC", unicodedata.normalize("NFKC", name).casefold())


def valid_name(name: str) -> bool:
    """1 to `NAME_MOST` printable characters, no space at either end (the module's docstring)."""
    return 0 < len(name) <= NAME_MOST and name.isprintable() and name == name.strip()


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _time(value: object) -> bool:
    return value is None or (type(value) is str and 0 < len(value) <= TIME_MOST and value.isprintable())


def _seen(value: object) -> bool:
    return value is None or (
        type(value) is str and 0 < len(value) <= SEEN_MOST and value.isascii() and value.isprintable()
    )


def _entry(raw: object) -> KeyEntry | str:
    """One entry of format 1, or why it is not one."""
    if not isinstance(raw, dict):
        return "an entry is not an object"
    item = cast("dict[str, object]", raw)
    if frozenset(item) != FIELDS:
        return "an entry's fields"
    key_id, name, may, per_hour = item["id"], item["name"], item["may"], item["per_hour"]
    revoked_at, digest = item["revoked_at"], item["hash"]
    if type(key_id) is not str or ID_PATTERN.fullmatch(key_id) is None:
        return "an id"
    if type(name) is not str or not valid_name(name):
        return "a name"
    if may not in MAYS:
        return "a level"
    if type(per_hour) is not int or not 1 <= per_hour <= PER_HOUR_MOST:
        return "a limit"
    if not (_time(item["created_at"]) and item["created_at"] is not None) or not _time(revoked_at):
        return "a time"
    if not _time(item["last_used_on"]) or not _seen(item["last_seen_as"]):
        return "a last use"
    if revoked_at is None:
        if type(digest) is not str or HASH_PATTERN.fullmatch(digest) is None:
            return "a hash"
    elif digest is not None:
        return "a revoked key's hash"
    return KeyEntry(
        key_id,
        name,
        may,
        per_hour,
        cast("str", item["created_at"]),
        cast("str | None", item["last_used_on"]),
        cast("str | None", item["last_seen_as"]),
        cast("str | None", revoked_at),
        digest,
    )


class _DoubledMemberError(ValueError):
    pass


def _members(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """One JSON object: a member named twice is not ours (Python would keep the last; S0323 round 1, red team RT-6)."""
    out = dict(pairs)
    if len(out) != len(pairs):
        raise _DoubledMemberError
    return out


def top_format(head: bytes) -> int | None:
    """The integer value of the top-level `format` member found in `head`, the start of a JSON object (a list too
    large to be parsed: only its first bytes are read), or None. Wherever the member stands among the object's members
    (S0323 round 2, V2-3: the encoder sorts them, so a later format's member named before "format" comes first), as
    long as it lies within `head`; a member inside a nested value is not the list's format. A string is skipped whole,
    escapes included, so a `"format"` inside a value is never taken for the member."""
    if OBJECT_START.match(head) is None:
        return None
    depth, at = 0, 0
    while (hit := SIGNIFICANT.search(head, at)) is not None:
        mark = hit.group()
        if mark == b'"':
            rest = STRING_REST.match(head, hit.end())
            if rest is None:  # cut off inside a string
                return None
            at = rest.end()
            if depth == 1 and head[hit.end() : at - 1] == b"format":
                value = FORMAT_VALUE.match(head, at)
                if value is not None:
                    return int(value.group(1))
            continue
        depth += 1 if mark in (b"{", b"[") else -1
        if depth <= 0:  # the object closed
            return None
        at = hit.end()
    return None


def decode_keys(data: bytes) -> tuple[KeyEntry, ...] | KeysDamaged | KeysNewer:
    """What the file's bytes hold (the module's docstring): read only."""
    if len(data) > MAX_BYTES:
        fmt = top_format(data[: MAX_BYTES + 1])
        return KeysNewer(fmt) if fmt is not None and fmt > FORMAT else KeysDamaged("too large")
    try:
        parsed: object = json.loads(data.decode("utf-8"), parse_float=Decimal, object_pairs_hook=_members)
    except (UnicodeDecodeError, ValueError, RecursionError):  # `_DoubledMemberError` is a `ValueError`
        return KeysDamaged("not JSON")
    if not isinstance(parsed, dict):
        return KeysDamaged("not an object")
    top = cast("dict[str, object]", parsed)
    fmt = top.get("format")
    if type(fmt) is int and fmt > FORMAT:
        return KeysNewer(fmt)
    if type(fmt) is not int or fmt != FORMAT or set(top) != {"format", "keys"}:
        return KeysDamaged("not format 1")
    raw = top["keys"]
    if not isinstance(raw, list):
        return KeysDamaged("no list")
    items = cast("list[object]", raw)
    if len(items) > MAX_KEYS:
        return KeysDamaged("too many keys")
    entries: list[KeyEntry] = []
    for item in items:
        entry = _entry(item)
        if isinstance(entry, str):
            return KeysDamaged(entry)
        entries.append(entry)
    if len({e.id for e in entries}) != len(entries):
        return KeysDamaged("a doubled id")
    if len({name_fold(e.name) for e in entries}) != len(entries):
        return KeysDamaged("a doubled name")
    return tuple(entries)


def encode_keys(entries: tuple[KeyEntry, ...]) -> bytes:
    """The file's bytes for `entries` (UTF-8 JSON, keys sorted: one text per list)."""
    rows = [
        {
            "id": e.id,
            "name": e.name,
            "may": e.may,
            "per_hour": e.per_hour,
            "created_at": e.created_at,
            "last_used_on": e.last_used_on,
            "last_seen_as": e.last_seen_as,
            "revoked_at": e.revoked_at,
            "hash": e.hash,
        }
        for e in entries
    ]
    return json.dumps({"format": FORMAT, "keys": rows}, ensure_ascii=False, sort_keys=True).encode("utf-8")


def read_keys(app: AppFolder) -> KeysState:
    """What `agent_keys.json` holds now: read only, never written. No file is the empty list."""
    try:
        data = read_app_file(app, KEYS_FILE, MAX_BYTES + 1, private=True)
    except NotAFileError:
        return KeysDamaged("not a file")
    except SharedFileError:
        return KeysShared()
    except OSError as e:
        return KeysUnreadable(e.errno)
    return () if data is None else decode_keys(data)


def _used(entry: KeyEntry, use: Use) -> KeyEntry:
    """`entry` with a use noted in memory laid over it (the name it claimed kept when the use claims none)."""
    day, seen = use
    return replace(entry, last_used_on=day, last_seen_as=entry.last_seen_as if seen is None else seen)


def _listed(entries: tuple[KeyEntry, ...], key_id: str) -> KeyEntry | None:
    return next((e for e in entries if e.id == key_id), None)


def _restricted(old: KeyEntry, new: KeyEntry) -> KeyEntry:
    """The more restricted of two versions of one key: what is in force while the change is written."""
    return replace(
        old,
        may="read" if "read" in (old.may, new.may) else "change",
        per_hour=min(old.per_hour, new.per_hour),
        revoked_at=old.revoked_at or new.revoked_at,
        hash=None if old.revoked or new.revoked else old.hash,
    )


class AgentKeys:
    """The AI app keys of this app (the module's docstring)."""

    __slots__ = (
        "_app",
        "_asked",
        "_blocked",
        "_clock",
        "_entries",
        "_lock",
        "_noted",
        "_random",
        "_replace",
        "_state",
        "_uses",
    )

    def __init__(
        self,
        app: AppFolder,
        state: KeysState,
        clock: Clock,
        replace: Replace = replace_app_file,
        random: Random = secrets.token_bytes,
    ) -> None:
        self._app = app
        self._state = state
        self._entries: Mapping[str, KeyEntry] = {e.id: e for e in state} if isinstance(state, tuple) else {}
        self._blocked: frozenset[str] = frozenset()
        self._uses: Mapping[str, Use] = {}  # S0331: the uses noted since the start, by key id (listed ids only)
        self._asked: Mapping[str, str] = {}  # S0331: the day a write of each key's use was last asked for
        self._clock = clock
        self._replace = replace
        self._random = random
        self._lock = threading.Lock()
        # S0331 round 1 (V-2): `_uses` and `_asked` are read and replaced under this lock, by `note_use` (the loop) and
        # `_publish` (a worker), so a use noted while a write publishes is never lost; held only for a dict build
        self._noted = threading.Lock()

    @classmethod
    def load(
        cls, app: AppFolder, clock: Clock, replace: Replace = replace_app_file, random: Random = secrets.token_bytes
    ) -> AgentKeys:
        """The keys as `agent_keys.json` holds them at the start (reading writes nothing)."""
        return cls(app, read_keys(app), clock, replace, random)

    def state(self) -> KeysState:
        """The list as read at the start or last written, with the uses noted since laid over it, or why there is
        none; in memory, no wait. An entry held to a restricted version while a change is written shows its last
        written version here."""
        state = self._state
        return self._overlaid(state) if isinstance(state, tuple) else state

    def blocked(self, key_id: str) -> bool:
        """Whether the key is refused until the app restarts (a failed write of a change to it)."""
        return key_id in self._blocked

    def check(self, text: str) -> KeyEntry | None:
        """The key's entry when `text` is a key the list admits now (not revoked, not blocked), else None; in
        memory, no wait."""
        parsed = parse_key(text)
        if parsed is None:
            return None
        key_id, secret = parsed
        entry = self._entries.get(key_id)
        usable = entry is not None and entry.hash is not None and key_id not in self._blocked
        stored = entry.hash if usable and entry is not None and entry.hash is not None else DUMMY
        same = hmac.compare_digest(key_hash(key_id, secret), stored)
        return entry if same and usable else None

    def in_force(self, key_id: str) -> KeyEntry | None:
        """The key's entry in force when the list admits the key `key_id` now (S1006, BL-0552: the dispatcher's check
        again, after the MCP route's `check`; S1008, K2: its level and its limit): listed, its fingerprint kept (not
        revoked), not blocked; else None. In memory, no wait. While a change of the key is written, the entry is the
        more restricted of the old and the new (the module's docstring). Reads the entries first, then the blocked
        set, as `check` does: a failed write restricts the entry, blocks the key, then puts the entry back
        (`_write`), so an entry read before the block is the restricted one or the one before the change."""
        entry = self._entries.get(key_id)
        return entry if entry is not None and entry.hash is not None and key_id not in self._blocked else None

    def admits(self, key_id: str) -> bool:
        """Whether the list admits the key `key_id` now (`in_force`)."""
        return self.in_force(key_id) is not None

    def note_use(self, key_id: str, seen_as: str | None) -> bool:
        """Note that a call the gate admitted used the key `key_id` (which `check` admitted), now, as the app that
        claims the name `seen_as` (the module's docstring); in memory, no wait (the event loop). True when the file
        should be written for it now: the caller runs `save_uses` on a worker and does not wait for it."""
        state = self._state
        written = next((e for e in state if e.id == key_id), None) if isinstance(state, tuple) else None
        if written is None:  # a key the list does not hold (removed since its check): nothing to note
            return False
        day = civil_date(self._clock.now()).isoformat()
        claimed = seen_as if seen_as is not None and _seen(seen_as) else None
        with self._noted:
            prior = self._uses.get(key_id)
            if claimed is None and prior is not None:
                claimed = prior[1]
            self._uses = {**self._uses, key_id: (day, claimed)}  # replaced whole: a worker may be reading the old map
            if written.last_used_on == day or self._asked.get(key_id) == day:
                return False
            self._asked = {**self._asked, key_id: day}
            return True

    # --- changes (blocking file calls: run them on a worker thread) ---

    def save_uses(self) -> bool:
        """Write the uses noted in memory into the file (a worker thread): True when the file holds them now. A list
        that is not ours is never written; a failed write changes nothing (the module's docstring)."""
        with self._lock:
            entries = self._writable()
            if isinstance(entries, Refused):
                return False
            if entries == self._state:
                return True
            try:
                self._replace(self._app, KEYS_FILE, encode_keys(entries))
            except ReplaceFailedError as e:
                if not e.replaced:
                    return False
            self._publish(entries)
            return True

    def create(self, name: str, may: May, per_hour: int = PER_HOUR_DEFAULT) -> Outcome:
        """A new key named `name`; the key is in `Created` only."""
        with self._lock:
            entries = self._writable()
            if isinstance(entries, Refused):
                return entries
            if len(entries) >= MAX_KEYS:
                return Refused("full")
            refused = self._refusal(entries, None, name, per_hour)
            if refused is not None:
                return refused
            taken = {e.id for e in entries}
            key_id = _b64(self._random(ID_BYTES))
            while key_id in taken:
                key_id = _b64(self._random(ID_BYTES))
            fresh = _b64(self._random(SECRET_BYTES))
            entry = KeyEntry(
                key_id, name, may, per_hour, self._clock.now().isoformat(), None, None, None, key_hash(key_id, fresh)
            )
            try:
                self._replace(self._app, KEYS_FILE, encode_keys((*entries, entry)))
            except ReplaceFailedError as e:
                if not e.replaced:
                    return NotSaved(e.errno)
            self._publish((*entries, entry))
            return Created(entry, f"ftk_{key_id}_{fresh}")

    def change(
        self, key_id: str, *, name: str | None = None, may: May | None = None, per_hour: int | None = None
    ) -> Outcome:
        """Rename the key, or change its level or its limit (any of the three)."""
        with self._lock:
            entries = self._writable()
            if isinstance(entries, Refused):
                return entries
            old = _listed(entries, key_id)
            if old is None:
                return Refused("unknown")
            if old.revoked:
                return Refused("revoked")
            new = replace(
                old,
                name=old.name if name is None else name,
                may=old.may if may is None else may,
                per_hour=old.per_hour if per_hour is None else per_hour,
            )
            refused = self._refusal(entries, key_id, new.name, new.per_hour)
            if refused is not None:
                return refused
            if new == old:  # nothing to change (an empty body included): nothing written (S0323 round 1, V-5)
                return Made(old)
            return self._write(entries, old, new)

    def revoke(self, key_id: str) -> Outcome:
        """Revoke the key: refused from now on; its fingerprint is forgotten, so a revoke is final."""
        with self._lock:
            entries = self._writable()
            if isinstance(entries, Refused):
                return entries
            old = _listed(entries, key_id)
            if old is None:
                return Refused("unknown")
            if old.revoked:
                return Refused("revoked")
            return self._write(entries, old, replace(old, revoked_at=self._clock.now().isoformat(), hash=None))

    def remove(self, key_id: str) -> Outcome:
        """Forget a revoked key (an active one is revoked first)."""
        with self._lock:
            entries = self._writable()
            if isinstance(entries, Refused):
                return entries
            old = _listed(entries, key_id)
            if old is None:
                return Refused("unknown")
            if not old.revoked:
                return Refused("not_revoked")
            kept = tuple(e for e in entries if e.id != key_id)
            try:
                self._replace(self._app, KEYS_FILE, encode_keys(kept))
            except ReplaceFailedError as e:
                if not e.replaced:
                    return NotSaved(e.errno)
            self._publish(kept)
            self._blocked = self._blocked - {key_id}  # the blocked set holds only listed ids (S0323 round 1, V-6)
            return Made(None)

    # --- inside the lock ---

    def _overlaid(self, entries: tuple[KeyEntry, ...]) -> tuple[KeyEntry, ...]:
        """`entries` with the uses noted in memory laid over them."""
        uses = self._uses
        return tuple(_used(e, uses[e.id]) if e.id in uses else e for e in entries) if uses else entries

    def _writable(self) -> tuple[KeyEntry, ...] | Refused:
        """The list a change starts from: the published list with the uses laid over it (S0331), or why none."""
        match self._state:
            case tuple() as entries:
                return self._overlaid(entries)
            case KeysDamaged():
                return Refused("damaged")
            case KeysNewer():
                return Refused("newer")
            case KeysUnreadable():
                return Refused("unreadable")
            case KeysShared():
                return Refused("shared")

    @staticmethod
    def _refusal(entries: tuple[KeyEntry, ...], own: str | None, name: str, per_hour: int) -> Refused | None:
        if not valid_name(name):
            return Refused("name_invalid")
        folded = name_fold(name)
        if any(name_fold(e.name) == folded and e.id != own for e in entries):
            return Refused("name_taken")
        if type(per_hour) is not int or not 1 <= per_hour <= PER_HOUR_MOST:
            return Refused("per_hour")
        return None

    def _write(self, entries: tuple[KeyEntry, ...], old: KeyEntry, new: KeyEntry) -> Outcome:
        """Write `new` in place of `old`: in memory first, the outcome as the bytes (the module's docstring)."""
        written = tuple(new if e.id == old.id else e for e in entries)
        self._entries = {**self._entries, old.id: _restricted(old, new)}  # held to the restricted version at once
        try:
            self._replace(self._app, KEYS_FILE, encode_keys(written))
        except ReplaceFailedError as e:
            if not e.replaced:
                self._blocked = self._blocked | {old.id}
                self._entries = {e.id: e for e in entries}
                return Blocked(old, e.errno)
        self._publish(written)
        return Made(new)

    def _publish(self, entries: tuple[KeyEntry, ...]) -> None:
        self._entries = {e.id: e for e in entries}
        self._state = entries
        # S0331: the uses are kept for listed keys only (INV-10: at most the list's ids); a removed key's go
        listed = self._entries
        with self._noted:
            self._uses = {k: v for k, v in self._uses.items() if k in listed}
            self._asked = {k: v for k, v in self._asked.items() if k in listed}
