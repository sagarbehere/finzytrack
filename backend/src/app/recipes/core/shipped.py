"""The shipped content pack and its manifest (B-core B.10 "The shipped manifest", [TR-T20]; the pristine rule
[OWN-PRISTINE], [OWN-THEMES]; ADR-0019: content packs are read-only; S2505, BC4).

**The pack** is the dashboards and themes this build ships, each id at its current version, read-only. **The manifest**
is, for each dashboard and theme id ever shipped, every version of it: its number, the sha256 of its canonical text
(`app.recipes.core.canonical`) and the sha256 of each shipped file with that text. It answers two questions:
- **pristine** (`Pack.pristine`): a workspace file with a shipped id whose canonical text is that of any shipped version
  of its id is not an edit; it is served as the current shipped version and gets later shipped fixes at once. Only an
  id the pack ships now has a current version; an id only in the history (a 0.3 seed the pack does not ship again yet)
  is no shipped id.
- **a version** (`Pack.version_of`): a file without `origin` gets the version its canonical text matches, else 0.

**Where the versions come from** (`build`, run by `backend/scripts/gen_shipped_pack.py` into
`app.content.shipped_gen`): the 0.2.0-0.3.0 releases' seed files (committed in `backend/content/releases/`, frozen
from the release tags, S2507), which state no version (their themes state `version: 1`): each id's distinct canonical
texts in release order are numbered 1, 2, …; then the
pack's files, each stating its version (its `version` key and its file name `<id>.v<N>.json`): a pack text equal to a
historical one must carry that one's number, a new text a number above every earlier one of its id. Every pack file of
every v0.4 build stays in the pack's sources, so its hashes stay in the manifest.

Pure: texts and hashes in, the pack out.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, Literal, TypedDict, cast

from app.recipes.core.canonical import canonical

__all__ = [
    "KINDS",
    "FileData",
    "Kind",
    "ManifestData",
    "ManifestError",
    "Pack",
    "PackData",
    "PackFile",
    "Shipped",
    "Version",
    "VersionData",
    "build",
    "from_data",
    "sha256_hex",
    "to_data",
]

type Kind = Literal["dashboard", "theme"]
KINDS: Final[tuple[Kind, ...]] = ("dashboard", "theme")


class ManifestError(ValueError):
    """The pack's sources break the manifest's rules (the module's docstring): the build stops."""


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True, slots=True)
class Version:
    """One shipped version of an id: its number, its canonical text's sha256, and each shipped file's sha256."""

    version: int
    canonical: str
    files: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Shipped:
    """Every shipped version of one id, in order, and the version the pack ships now (None: only in the history)."""

    versions: tuple[Version, ...]
    current: int | None

    def version_of(self, canonical_sha: str) -> int | None:
        for one in self.versions:
            if one.canonical == canonical_sha:
                return one.version
        return None


@dataclass(frozen=True, slots=True)
class PackFile:
    """A file the pack ships now: its id, its version and its text."""

    id: str
    version: int
    text: str

    @property
    def sha256(self) -> str:
        return sha256_hex(self.text.encode("utf-8"))


@dataclass(frozen=True, slots=True)
class Pack:
    """The pack and its manifest (the module's docstring)."""

    manifest: Mapping[Kind, Mapping[str, Shipped]]
    files: Mapping[Kind, Mapping[str, PackFile]]

    def shipped(self, kind: Kind, id_: str) -> PackFile | None:
        """The file the pack ships now for `id_`, if any."""
        return self.files[kind].get(id_)

    def ids(self, kind: Kind) -> tuple[str, ...]:
        """The ids the pack ships now, in order."""
        return tuple(sorted(self.files[kind]))

    def pristine(self, kind: Kind, id_: str, data: bytes) -> bool:
        """Whether a workspace file `data` with the shipped id `id_` equals a shipped version of it (the owner's
        rule)."""
        text = canonical(data)
        return text is not None and self.pristine_sha(kind, id_, sha256_hex(text.encode("utf-8")))

    def pristine_sha(self, kind: Kind, id_: str, canonical_sha: str) -> bool:
        """`pristine` for a file whose canonical text's sha256 is `canonical_sha`."""
        entry = self.manifest[kind].get(id_)
        if entry is None or entry.current is None:
            return False
        return entry.version_of(canonical_sha) is not None

    def version_of(self, kind: Kind, id_: str, data: bytes) -> int:
        """The shipped version `data`'s canonical text matches for `id_`, else 0 (B.1 `origin`)."""
        entry = self.manifest[kind].get(id_)
        text = canonical(data)
        if entry is None or text is None:
            return 0
        found = entry.version_of(sha256_hex(text.encode("utf-8")))
        return 0 if found is None else found


def _read(data: bytes, what: str) -> tuple[str, dict[str, object]]:
    text = canonical(data)
    if text is None:
        msg = f"{what}: not one JSON object of unique keys"
        raise ManifestError(msg)
    value = json.loads(data, parse_float=Decimal)  # only its id and version are read (INV-06)
    if not isinstance(value, dict):
        msg = f"{what}: not a JSON object"
        raise ManifestError(msg)
    return sha256_hex(text.encode("utf-8")), cast("dict[str, object]", value)


def build(history: Iterable[tuple[Kind, str, bytes]], pack: Iterable[tuple[Kind, str, int, bytes]]) -> Pack:
    """The pack from the 0.2.0-0.3.0 files in release order (`kind`, file id, bytes) and the pack's files (`kind`, id
    and version from the file name, bytes), by the module's rules; `ManifestError` names the first broken one."""
    versions: dict[tuple[Kind, str], list[tuple[int, str, list[str]]]] = {}
    for kind, id_, data in history:
        sha, value = _read(data, f"{kind} {id_} (0.2/0.3)")
        if value.get("id") != id_:
            msg = f"{kind} {id_} (0.2/0.3): its id is {value.get('id')!r}"
            raise ManifestError(msg)
        found = versions.setdefault((kind, id_), [])
        for _, known, shas in found:
            if known == sha:
                if sha256_hex(data) not in shas:
                    shas.append(sha256_hex(data))
                break
        else:
            found.append((len(found) + 1, sha, [sha256_hex(data)]))
    history_top = {key: len(found) for key, found in versions.items()}
    current: dict[tuple[Kind, str], PackFile] = {}
    for kind, id_, number, data in sorted(pack, key=lambda one: (one[0], one[1], one[2])):
        what = f"{kind} {id_} version {number}"
        sha, value = _read(data, what)
        if value.get("id") != id_ or value.get("version") != number:
            msg = f"{what}: the file says id {value.get('id')!r} and version {value.get('version')!r}"
            raise ManifestError(msg)
        found = versions.setdefault((kind, id_), [])
        same = next((n for n, known, _ in found if known == sha), None)
        if same is not None and same != number:
            msg = f"{what}: its text is version {same}'s"
            raise ManifestError(msg)
        if same is None:
            if any(n == number for n, _, _ in found) or number <= history_top.get((kind, id_), 0):
                msg = f"{what}: a new text needs a version above every earlier one of its id"
                raise ManifestError(msg)
            found.append((number, sha, [sha256_hex(data)]))
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:  # pragma: no cover (canonical() read it as UTF-8 already)
            raise ManifestError(what) from None
        if (kind, id_) not in current or current[(kind, id_)].version < number:
            current[(kind, id_)] = PackFile(id_, number, text)
    manifest: dict[Kind, dict[str, Shipped]] = {k: {} for k in KINDS}
    for (kind, id_), found in sorted(versions.items()):
        now = current.get((kind, id_))
        ordered = tuple(Version(n, sha, tuple(files)) for n, sha, files in sorted(found))
        manifest[kind][id_] = Shipped(ordered, None if now is None else now.version)
    files: dict[Kind, dict[str, PackFile]] = {k: {} for k in KINDS}
    for (kind, id_), one in sorted(current.items()):
        files[kind][id_] = one
    return Pack(manifest, files)


class FileData(TypedDict):
    """A shipped file's hash, as the generated module writes it (`"sha256": …`, a hash pin to the privacy scan)."""

    sha256: str


class VersionData(TypedDict):
    """A version as the generated module writes it: its number, its canonical text's hash and its files'."""

    version: int
    sha256: str
    files: tuple[FileData, ...]


type ManifestData = dict[str, dict[str, tuple[int | None, tuple[VersionData, ...]]]]
type PackData = dict[str, dict[str, tuple[int, str]]]


def to_data(pack: Pack) -> tuple[ManifestData, PackData]:
    """The pack as plain literals, for the generated module."""
    manifest: ManifestData = {
        kind: {
            id_: (
                entry.current,
                tuple(
                    VersionData(version=v.version, sha256=v.canonical, files=tuple(FileData(sha256=f) for f in v.files))
                    for v in entry.versions
                ),
            )
            for id_, entry in pack.manifest[kind].items()
        }
        for kind in KINDS
    }
    files: PackData = {kind: {id_: (f.version, f.text) for id_, f in pack.files[kind].items()} for kind in KINDS}
    return manifest, files


def from_data(manifest: ManifestData, files: PackData) -> Pack:
    """The pack from the generated module's literals."""
    return Pack(
        {
            kind: {
                id_: Shipped(
                    tuple(Version(v["version"], v["sha256"], tuple(f["sha256"] for f in v["files"])) for v in versions),
                    current,
                )
                for id_, (current, versions) in manifest.get(kind, {}).items()
            }
            for kind in KINDS
        },
        {
            kind: {id_: PackFile(id_, version, text) for id_, (version, text) in files.get(kind, {}).items()}
            for kind in KINDS
        },
    )
