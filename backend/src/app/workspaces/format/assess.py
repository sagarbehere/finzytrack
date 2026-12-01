"""The open's assessment of a workspace folder (ADR-0019 `assess_workspace`; ADR-0063 decision 1 step 2; INV-29,
INV-30; S0173). Pure: it judges what a read-only probe saw (`app.workspaces.probe`), so the open,
the boot and the switch's assessment of a target judge one way.

From what the probe saw, in this order:
1. the folder: not there (`folder_missing`, L10-13), not a folder, or not shown by the system (`unreadable`):
   `LEDGER_UNAVAILABLE`;
2. the manifest (`.finzytrack/workspace.json`): not there (`not_a_workspace`) or not readable: `LEDGER_UNAVAILABLE`;
   not a regular file, longer than `MAX_MANIFEST_BYTES`, or not a manifest this app can read: `WS_CONFIG_INVALID`;
   written for newer readers: `NEWER_WORKSPACE`, told apart before anything else is validated (EP-14, INV-17);
3. the ledger root the manifest names: not there (`ledger_missing`, L10.M-1), not a file, not shown, or not looked
   at: `LEDGER_UNAVAILABLE`; `external` (its path is only in the machine-local registry row, ADR-0017):
   `ledger_elsewhere` until the registry names it (BL-0102);
4. otherwise `Openable`, with the manifest.

**Never an auto-created ledger** (ADR-0019, INV-29): nothing here or in the probe writes; a missing file is a phase.
A probe answer that leaves out a look this order needs fails closed (unavailable, never openable). `RECOVERY_BLOCKED`
needs a recover-all report, so the caller combines it (`app.boot.core`; the switch's open, BL-0154); `UPGRADE_PENDING`
belongs to the open's later steps (M3, BL-0154); there is no `WARMING` (S0205, ADR-0015 amendment).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Literal

from app.workspaces.format.manifest import (
    External,
    InvalidReason,
    Manifest,
    ManifestInvalid,
    ManifestNewer,
    read_manifest,
)

MAX_MANIFEST_BYTES: Final = 64 * 1024
"""The most of a manifest the probe reads: a real one is under 200 bytes; a longer file is not a manifest
(`too-large`), and a bounded read keeps a huge or endless file from filling memory."""

type Seen = Literal["folder", "file", "missing", "other", "unreadable"]
"""What a look at one path saw, links followed: a folder, a regular file, nothing (no such entry, or a parent that is
not a folder), anything else (a FIFO, a device, a socket), or an error the system answered."""


@dataclass(frozen=True, slots=True)
class Look:
    seen: Seen
    errno: int | None = None


@dataclass(frozen=True, slots=True)
class WorkspaceProbe:
    """What the probe saw of a folder. `manifest` None: not looked at (the folder is not a folder); `manifest_bytes`:
    its first `MAX_MANIFEST_BYTES + 1` bytes when it is a file that could be read; `ledger`: the look at the root
    file the manifest names inside the folder, None when the manifest names none or was not read. `manifest_path` and
    `ledger_path` are the paths it looked at, in this system's form (the probe joins them: this package does no path
    arithmetic of the system's own, and a problem names exactly the path that was looked at); empty when not known."""

    folder: Look
    manifest: Look | None = None
    manifest_bytes: bytes | None = None
    ledger: Look | None = None
    manifest_path: str = ""
    ledger_path: str = ""


type UnavailableReason = Literal[
    "folder_missing",
    "not_a_folder",
    "not_a_workspace",
    "ledger_missing",
    "ledger_not_a_file",
    "ledger_elsewhere",
    "unreadable",
]
"""`app.platform.errors.LedgerUnavailableReason`, held equal by a test (this package stays free of the platform)."""

type ConfigInvalidReason = InvalidReason | Literal["not-a-file", "too-large"]


@dataclass(frozen=True, slots=True)
class Openable:
    """The folder may open (ADR-0019's `READY` up to the open's own steps), with its manifest."""

    manifest: Manifest


@dataclass(frozen=True, slots=True)
class LedgerUnavailable:
    """`LEDGER_UNAVAILABLE`: `path` is the folder, or the file concerned (the manifest or the ledger root)."""

    reason: UnavailableReason
    path: str
    errno: int | None = None


@dataclass(frozen=True, slots=True)
class ConfigInvalid:
    """`WS_CONFIG_INVALID`: the manifest at `path` cannot be read; `field` the top-level field at fault, if any."""

    reason: ConfigInvalidReason
    path: str
    field: str | None = None


@dataclass(frozen=True, slots=True)
class Newer:
    """`NEWER_WORKSPACE` (INV-17): written for readers of format `min_reader` or later."""

    format: int
    min_reader: int


type FolderAssessment = Openable | LedgerUnavailable | ConfigInvalid | Newer


def read_bounded(data: bytes) -> Manifest | ManifestNewer | ManifestInvalid | None:
    """The manifest in `data`, or None when `data` is longer than the bound (then it is not read at all)."""
    return None if len(data) > MAX_MANIFEST_BYTES else read_manifest(data)


def assess_workspace(folder: str, probe: WorkspaceProbe) -> FolderAssessment:
    match probe.folder.seen:
        case "missing":
            return LedgerUnavailable("folder_missing", folder)
        case "file" | "other":
            return LedgerUnavailable("not_a_folder", folder)
        case "unreadable":
            return LedgerUnavailable("unreadable", folder, probe.folder.errno)
        case "folder":
            pass
    manifest_at = probe.manifest_path or folder
    look = probe.manifest
    if look is None or look.seen == "missing":
        return LedgerUnavailable("not_a_workspace", folder)
    if look.seen == "unreadable":
        return LedgerUnavailable("unreadable", manifest_at, look.errno)
    if look.seen != "file":
        return ConfigInvalid("not-a-file", manifest_at)
    if probe.manifest_bytes is None:  # a file the probe did not read: fail closed
        return LedgerUnavailable("unreadable", manifest_at)
    read = read_bounded(probe.manifest_bytes)
    match read:
        case None:
            return ConfigInvalid("too-large", manifest_at)
        case ManifestNewer(format=fmt, min_reader=min_reader):
            return Newer(fmt, min_reader)
        case ManifestInvalid(field=field, reason=reason):
            return ConfigInvalid(reason, manifest_at, field)
        case Manifest():
            pass
    if isinstance(read.ledger, External):
        return LedgerUnavailable("ledger_elsewhere", folder)  # TODO(BL-0102): the registry row names its path
    root = probe.ledger_path or folder
    ledger = probe.ledger or Look("missing")  # a root the probe did not look at: fail closed
    match ledger.seen:
        case "file":
            return Openable(read)
        case "missing":
            return LedgerUnavailable("ledger_missing", root)
        case "unreadable":
            return LedgerUnavailable("unreadable", root, ledger.errno)
        case "folder" | "other":
            return LedgerUnavailable("ledger_not_a_file", root)
