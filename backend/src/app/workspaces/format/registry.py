"""The workspace registry's format, `workspaces.json` in the app-local-data folder (ADR-0017, ADR-0019, EP-14, INV-17;
S0182, BL-0337). Pure: it reads and makes bytes and new registries, never a file (the holder that reads and writes the
file is `app.workspaces.registry`).

Format 1:

    {"format": 1, "min_reader": 1, "workspaces": [
        {"key": "<16 lower-case hex digits>", "folder": "<absolute path>", "folder_key": "<its path key>",
         "lineage_id": "<uuid>", "ledger": "<absolute path>" | null, "last_opened": "<ISO 8601 with offset>",
         "pinned": false, "name": "<text>" | null}]}

- The registry is **machine-local** (ADR-0017): it never travels with a workspace folder, so absolute paths are
  allowed here and only here (the folder holds none, INV-27).
- `key` is the registry key: what the API's `{ws}` names and what `local/<key>/` and the mirror's
  `workspaces/<key>/` folders are named after. It is never the lineage id (ADR-0017: confusing them is the costly
  mistake), so it has another shape: 16 lower-case hex digits (one spelling on every file system), random
  (`app.workspaces.registry.new_workspace_key`), never reused by this app for another folder.
- `folder` is the workspace folder's canonical spelling (to open it and show it); `folder_key` its `path_key`
  (engine-jobs §6.2: "the identity of ... registry deduplication"). One folder is one row (ADR-0017: "a ledger root
  belongs to at most one workspace per machine"): two rows with one `folder_key`, or one `key`, are a damaged file.
  Both come from the caller (the open), which canonicalises the path; this module only compares them.
- `lineage_id` is the manifest's id as last seen by an open (the journals' match by lineage, engine-jobs §6.5);
  `ledger` the external ledger root's absolute path when the manifest says `external` (ADR-0017), else null.
- `last_opened`: when an open of this workspace last reached READY (INV-29; an app before S0205 also recorded one
  that reached WARMING), an instant.
- `pinned` and `name` are the switcher's (CAP-WS-REGISTRY; set by BL-0342); read and kept unchanged here.
- `format` and `min_reader` as the manifest's (EP-14): a reader that understands `FORMAT` reads any file whose
  `min_reader` is at most `FORMAT`, ignoring fields it does not know; **a newer file is never written by it**
  (INV-17: `Registry.writable` is False and `encode_registry` refuses it), since a rewrite would drop the fields it
  does not know. So a later field bumps `format`. **A format-1 file with a field format 1 does not have** (at the
  top level or in a row: a hand edit, or a later app that broke that rule) is read too, so its keys resolve, but is
  not writable either (`Registry.unknown_fields`; S0182 round 1, red team RT-F1): a rewrite would drop that field.
- **Limit (the cause of a refusal):** the size and UTF-8 checks come before the newer check, so a newer file over
  `MAX_REGISTRY_BYTES`, or one that is not UTF-8, is `RegistryInvalid` (damaged), not `RegistryNewer`. It is refused
  either way; only the cause a later screen names may be the wrong one (S0182 round 1, verifier V-F3; IMP-0078).

`read_registry` tells a newer file apart before it validates anything else: `RegistryNewer` (its `min_reader` above
`FORMAT`: nothing is read) or a `Registry` whose `format` is above `FORMAT` (read, not writable). Anything else that is
not a format-1 registry is `RegistryInvalid` with a reason (ADR-0019's `APP_CONFIG_INVALID`;
the boot's screen since S0183).
The JSON Schema in `contracts/workspace-registry.schema.json` is generated from `RegistryV1` (EP-16).
"""

from __future__ import annotations

import json
import ntpath
import posixpath
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Final, Literal, NewType

from pydantic import AfterValidator, BaseModel, Field, ValidationError

from app.workspaces.format.manifest import UUID_PATTERN, LineageId

FORMAT: Final = 1
"""The newest registry format this app understands, and the one it writes."""

REGISTRY_FILE: Final = "workspaces.json"
"""The registry's name in the app-local-data folder (ARCHITECTURE.md §2.5, §6)."""

MAX_REGISTRY_BYTES: Final = 1 << 20
"""The largest registry read (and so written): 1 MiB, some thousands of workspaces. A larger file is damaged."""

KEY_PATTERN: Final = r"^[0-9a-f]{16}$"

WorkspaceKey = NewType("WorkspaceKey", str)
"""A workspace's key in this instance's registry (ARCHITECTURE.md §2.6; not its lineage id, ADR-0017)."""


@dataclass(frozen=True, slots=True)
class Row:
    key: WorkspaceKey
    folder: str
    folder_key: str
    lineage_id: LineageId
    ledger: str | None
    last_opened: datetime
    pinned: bool = False
    name: str | None = None


@dataclass(frozen=True, slots=True)
class Registry:
    """A registry this app could read: its format and its rows, in the file's order."""

    format: int
    min_reader: int
    rows: tuple[Row, ...]
    unknown_fields: bool = False
    """The file holds a field this app does not know (at the top level or in a row), which a rewrite would drop."""

    @property
    def writable(self) -> bool:
        """Only a registry of this app's own format, holding no field this app does not know, is ever written
        (INV-17)."""
        return self.format == FORMAT and self.min_reader == FORMAT and not self.unknown_fields


def empty_registry() -> Registry:
    """The registry when no file is there (a first start)."""
    return Registry(FORMAT, FORMAT, ())


@dataclass(frozen=True, slots=True)
class RegistryNewer:
    """Written by a newer app for newer readers: nothing in it is read, and it is never written (INV-17)."""

    format: int
    min_reader: int


type InvalidReason = Literal[
    "not-utf8",
    "not-json",
    "duplicate-key",
    "not-an-object",
    "invalid",
    "duplicate-workspace",
    "too-large",
    "not-a-file",
]


@dataclass(frozen=True, slots=True)
class RegistryInvalid:
    """Not a registry this app can read: refused, never replaced (`APP_CONFIG_INVALID`, ADR-0019). `field` names the
    top-level field when there is one; `not-a-file` (something other than a regular file at its name) is the
    holder's."""

    field: str | None
    reason: InvalidReason


type RegistryRead = Registry | RegistryNewer | RegistryInvalid


@dataclass(frozen=True, slots=True)
class Place:
    """What an open knows of a workspace it opened, for its row."""

    folder: str
    folder_key: str
    lineage_id: LineageId
    ledger: str | None


# ---- the wire model (the source of the JSON Schema; EP-16) ---------------------------------------------------------


def _absolute(text: str) -> str:
    if "\x00" in text or not (posixpath.isabs(text) or (ntpath.isabs(text) and ntpath.splitdrive(text)[0])):
        msg = "an absolute path"
        raise ValueError(msg)
    return text


def _instant(text: str) -> str:
    when = datetime.fromisoformat(text)  # a ValueError for anything else
    if when.tzinfo is None or when.utcoffset() is None:
        msg = "an instant with a UTC offset"
        raise ValueError(msg)
    return text


class RowV1(BaseModel, extra="ignore", frozen=True, strict=True):
    key: Annotated[str, Field(pattern=KEY_PATTERN, description="The registry key: 16 lower-case hex digits.")]
    folder: Annotated[str, AfterValidator(_absolute), Field(description="The workspace folder's canonical path.")]
    folder_key: Annotated[str, Field(min_length=1, description="The folder's path key: one folder, one row.")]
    lineage_id: Annotated[str, Field(pattern=UUID_PATTERN, description="The manifest's lineage id last seen.")]
    ledger: Annotated[
        str | None,
        AfterValidator(lambda v: v if v is None else _absolute(v)),
        Field(description="The external ledger root's absolute path, or null when the ledger is in the folder."),
    ]
    last_opened: Annotated[
        str, AfterValidator(_instant), Field(description="When an open of the workspace was last recorded (ISO 8601).")
    ]
    pinned: Annotated[bool, Field(default=False, description="Pinned in the switcher.")] = False
    name: Annotated[str | None, Field(default=None, description="The user's name for it, or null.")] = None


class RegistryV1(BaseModel, extra="ignore", frozen=True, strict=True, title="Finzytrack workspace registry"):
    """`workspaces.json` in the app-local-data folder, format 1. Machine-local: it never travels. Unknown fields are
    ignored, so a later format a reader may still read (its `min_reader` at most 1) can add fields."""

    format: Annotated[int, Field(ge=1, description="The format this file is written in.")]
    min_reader: Annotated[int, Field(ge=1, description="The oldest format a reader must understand to read it.")]
    workspaces: Annotated[list[RowV1], Field(description="The known workspaces, one per folder.")]


# ---- reading -------------------------------------------------------------------------------------------------------


class _DuplicateKeyError(ValueError):
    pass


class _ConstantError(ValueError):
    pass


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [k for k, _ in pairs]
    if len(set(keys)) != len(keys):
        raise _DuplicateKeyError
    return dict(pairs)


def _no_constant(_name: str) -> Any:
    raise _ConstantError  # NaN, Infinity, -Infinity: not JSON


def _row(wire: RowV1) -> Row:
    return Row(
        key=WorkspaceKey(wire.key),
        folder=wire.folder,
        folder_key=wire.folder_key,
        lineage_id=LineageId(wire.lineage_id),
        ledger=wire.ledger,
        last_opened=datetime.fromisoformat(wire.last_opened),
        pinned=wire.pinned,
        name=wire.name,
    )


def read_registry(data: bytes) -> RegistryRead:
    if len(data) > MAX_REGISTRY_BYTES:
        return RegistryInvalid(None, "too-large")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return RegistryInvalid(None, "not-utf8")
    try:
        raw: object = json.loads(
            text, object_pairs_hook=_no_duplicates, parse_constant=_no_constant, parse_float=Decimal
        )
    except _DuplicateKeyError:
        return RegistryInvalid(None, "duplicate-key")
    except (ValueError, RecursionError):
        return RegistryInvalid(None, "not-json")
    if not isinstance(raw, dict):
        return RegistryInvalid(None, "not-an-object")
    obj: dict[str, Any] = raw  # pyright: ignore[reportUnknownVariableType] (JSON's own types)
    fmt, min_reader = obj.get("format"), obj.get("min_reader")
    if type(fmt) is not int or fmt < 1:  # a bool is not a format
        return RegistryInvalid("format", "invalid")
    if type(min_reader) is not int or not 1 <= min_reader <= fmt:
        return RegistryInvalid("min_reader", "invalid")
    if min_reader > FORMAT:
        return RegistryNewer(fmt, min_reader)
    try:
        wire = RegistryV1.model_validate(obj)
    except ValidationError as e:
        return RegistryInvalid(str(e.errors()[0]["loc"][0]), "invalid")
    rows = tuple(_row(r) for r in wire.workspaces)
    if len({r.key for r in rows}) != len(rows) or len({r.folder_key for r in rows}) != len(rows):
        return RegistryInvalid("workspaces", "duplicate-workspace")
    unknown = set(obj) - set(RegistryV1.model_fields) or any(
        set(r) - set(RowV1.model_fields)
        for r in obj["workspaces"]  # validated as a list of objects above
    )
    return Registry(wire.format, wire.min_reader, rows, unknown_fields=bool(unknown))


# ---- writing -------------------------------------------------------------------------------------------------------


def encode_registry(registry: Registry) -> bytes:
    """The registry's bytes in format `FORMAT` (UTF-8 JSON, one trailing newline); `read_registry` reads them back to
    an equal `Registry`. Only a registry of this app's own format is written (INV-17: never a newer one); a row the
    schema refuses raises before any byte is made."""
    if not registry.writable:
        msg = "only this app's own format is written"
        raise ValueError(msg)
    wire = {
        "format": FORMAT,
        "min_reader": FORMAT,
        "workspaces": [
            {
                "key": r.key,
                "folder": r.folder,
                "folder_key": r.folder_key,
                "lineage_id": r.lineage_id,
                "ledger": r.ledger,
                "last_opened": r.last_opened.isoformat(),
                "pinned": r.pinned,
                "name": r.name,
            }
            for r in registry.rows
        ],
    }
    RegistryV1.model_validate(wire)  # the schema's own check: a bad row never reaches a disk
    return (json.dumps(wire, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


# ---- the operations ------------------------------------------------------------------------------------------------


def find(registry: Registry, key: str) -> Row | None:
    return next((r for r in registry.rows if r.key == key), None)


def find_folder(registry: Registry, folder_key: str) -> Row | None:
    """The row of the folder whose `path_key` is `folder_key` (one folder, one row)."""
    return next((r for r in registry.rows if r.folder_key == folder_key), None)


def record_opened(
    registry: Registry, place: Place, at: datetime, new_key: WorkspaceKey
) -> tuple[Registry, WorkspaceKey]:
    """The registry after an open of `place` reached READY at `at` (INV-29: the caller's check), and the
    workspace's key: the known row of that folder (by `folder_key`) keeps its key, its pin and its name and takes the
    rest from `place`; a new folder gets a row with `new_key`, which must not be taken."""
    if at.tzinfo is None or at.utcoffset() is None:
        msg = "last_opened must be an instant"
        raise ValueError(msg)
    known = find_folder(registry, place.folder_key)
    if known is not None:
        updated = replace(known, folder=place.folder, lineage_id=place.lineage_id, ledger=place.ledger, last_opened=at)
        return replace(registry, rows=tuple(updated if r is known else r for r in registry.rows)), known.key
    if find(registry, new_key) is not None:
        msg = f"the key {new_key} is already taken"
        raise ValueError(msg)
    row = Row(new_key, place.folder, place.folder_key, place.lineage_id, place.ledger, at)
    return replace(registry, rows=(*registry.rows, row)), new_key


def forget(registry: Registry, key: str) -> Registry:
    """The registry without the row of `key` (ADR-0063 decision 2: the row only; the caller keeps the journals)."""
    return replace(registry, rows=tuple(r for r in registry.rows if r.key != key))


def recent(registry: Registry) -> tuple[Row, ...]:
    """The rows, the last opened first."""
    return tuple(sorted(registry.rows, key=lambda r: r.last_opened, reverse=True))
