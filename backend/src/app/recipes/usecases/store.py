"""The dashboards store's reads: which dashboards a workspace has, and what each one serves (B-core B.10, B.3 "Which
stages run where" and "Two files with one id", B.11 `dashboards.list` and `get`; ADR-0019; S2505, BC4).

**The dashboards** are this build's shipped ones (`app.recipes.core.shipped`, read-only) and the workspace's files: each
`.json` file directly in `.finzytrack/dashboards/`, read through the folder port (`Folder`; its adapter
`app.recipes.adapters.folder` reads only regular files, at most `MAX_FILES` of them and `MAX_RECIPE_BYTES` each). Every
call reads the folder afresh: the folder is the truth, and a file edited by hand is read at the next call.

**Bounded in memory** (S2505 verifier F1): the folder is read one file at a time. Of each file only its `Facts` are kept
(its name, hashes, id, origin, format, title, description and its parameters as a link target); its bytes and its
parsed value are let go before the next file is read. A file that is checked or served is read again; one whose bytes
changed since (another program wrote it during the call) is listed as not shown (`changed`), never served from facts
that are not its bytes'. So a call holds at most one file's bytes and parse at a time, plus the
checks: the cached ones, and for its length those by which files of one id were chosen (`_kept`).

**Which dashboard a file is** is its own `id` (a valid id of at most `MAX_ID` characters), never its file name. A file
whose `id` cannot be read (it does not parse, has none, has one too long, or was not read) is listed by its file name
with no id and is never opened by id.

**Two files with one id**: the undamaged one opens, one the checker finds no error in (the owner, 2026-12-31, BL-2532;
S2525); of several, and when all are damaged, the names decide (his [OWN-Q2], [TR-T24]): the file named `<id>.json`, by
that exact name, else by that name with its case folded (on a folder that ignores case, the system opens `Travel.json`
for `travel.json`; F5); when none is, the first by file name (case folded, then the name). Every other one is listed as
not shown, naming the file that opens (`duplicate_of`). The files of one id are checked in that order until one is
fine, and only once that id, a list, or a link to it asks; the only file of an id is served, damaged or not. A file of
a newer format, one that changed during the call and one our own code fails on cannot be shown, no more than one whose
frame has an error: of the damaged files these come last (the owner, 2026-12-31, BL-2533; S2528), and the names decide
among those that can be shown, and among those that cannot. A pristine one is served as the shipped text, so it never
does. A file without an error whose check did not end (`Checked.settled`), or with a statement that needs too much
memory (`Checked.never_runs`), comes after a fine one and before a damaged one, and is served with that same check; one
whose SQL reads another step counts as fine. Stated limit: a check that did not end is not kept, so an id with many
files of slow SQL costs each of them at each call (within `app.recipes.operations.CHECKS_S`), and which of two such
files opens may change while other checks hold every place.

A file that is not shown carries its reason as a code with its words (`NotShown`); its status is `errors` and its
counts include that one error, so the two always agree (F7).

**Shipped, edited or yours**: a file whose id the pack ships now is that dashboard's edited copy and is served instead
of the shipped one, unless it is **pristine** (its canonical text equals any shipped version of its id, the owner's
rule): then the current shipped version is served, the entry is `shipped`, its `sha256` is the file's own and
`shipped_sha256` the shipped text's (F6), and the file stays as it is (it is never written or removed here). A file
with any other id is `yours`. **An edited copy's version** is its `origin.version` when its `origin.id` is its own id,
else 0 (B.1: "the version the shipped manifest finds for its bytes, else 0": a file whose bytes the manifest finds is
pristine, so an edited copy without `origin` is always 0, F9); one older than the shipped version is marked
`newer_shipped`.

**The check** is the one checker's (`app.recipes.usecases.check`; stages 1-4 and 6, scope `config`: no mirror, no
ledger), read through the open workspace's bounded cache (`app.workspaces.recipe_cache`), keyed by the bytes' sha256
and the catalog's version, which is generated (`catalog.version_gen`): working it out costs as much as a small check. A
check whose answer depends on the machine's load (a statement left unchecked for its time, or a check stopped before it:
`Checked.settled` false) is answered but never kept; a statement that needs too much memory needs it at every check. A
file of a newer format is listed `newer` and never read further (INV-17); a format 2 file is listed with the checker's
interim error until the upgrader reads it (BL-2500).

**One file never hides another** (S2524; the owner, 2026-12-31): an exception nobody expected while one file, or one
shipped dashboard, is read or checked is logged and lists that one as not shown (`failed`), and the others go on; for
the one dashboard a caller asked for it is the call's own error.

**Links to other dashboards** (`targets`): each listed dashboard's parameters, read from its facts (its parsed bytes),
never by the checker (F4) but to choose between files of one id, for each `validate` (and later each run), never kept
in the cache.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from functools import partial
from typing import Final, Literal, Protocol, cast, override

from app.mirror.apart import SqlChildren
from app.recipes.catalog import version_gen
from app.recipes.core.canonical import canonical
from app.recipes.core.dashboard_links import Target, target_of
from app.recipes.core.issues import cut
from app.recipes.core.shipped import Pack, sha256_hex
from app.recipes.usecases.check import MAX_RECIPE_BYTES, Checked, FormatNewer, check_text
from app.recipes.usecases.contained import Contained

__all__ = [
    "DAMAGED",
    "DASHBOARDS",
    "FINE",
    "HIDDEN",
    "MAX_DESCRIPTION",
    "MAX_FILES",
    "MAX_ID",
    "Cache",
    "Entry",
    "Facts",
    "Folder",
    "FolderEntry",
    "NotShipped",
    "NotShown",
    "Reading",
    "Served",
    "Source",
    "Status",
    "Stopped",
    "Store",
    "TooManyFiles",
    "Unknown",
    "Unreadable",
    "display_name",
    "entry_failed",
    "facts_of",
    "not_shown_words",
    "opens",
    "parsed",
    "why_unreadable",
]

DASHBOARDS: Final = (".finzytrack", "dashboards")
"""The workspace's dashboards folder, inside the workspace folder (B.10; ADR-0017)."""
MAX_FILES: Final = 256
"""The most `.json` files the folder may hold (IMP-0146): 0.3 shipped 12 dashboards; more is refused as a whole."""
MAX_ID: Final = 128
"""The longest id read from a file: a longer one is no id here (the file is listed by its name, `ID_TOO_LONG`)."""
MAX_DESCRIPTION: Final = 500
"""The most characters of a description an entry repeats (a title: the issues' `cut`, 120)."""
_ID: Final = re.compile(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?")
"""B.1's id (`app.recipes.format.v3.ID_PATTERN`), matched only on a text of at most `MAX_ID` characters."""

type Unreadable = Literal["too_large", "not_a_file", "unreadable", "not_utf8", "bad_name", "changed", "failed"]
type Source = Literal["shipped", "edited", "yours"]
type Status = Literal["ok", "warnings", "errors", "newer"]
type NotShownCode = Literal["DUPLICATE_ID", "ID_TOO_LONG", "NO_ID", "FILE_UNREADABLE"]


class TooManyFiles(Exception):
    """The dashboards folder holds more than `MAX_FILES` `.json` files."""


class Stopped(Exception):
    """The call was told to stop."""


class Unknown(Exception):
    """No dashboard of the workspace has that id."""


class NotShipped(Exception):
    """The shipped version of an id the pack does not ship was asked for."""


@dataclass(frozen=True, slots=True)
class FolderEntry:
    """One `.json` entry of the folder: its name, and whether it is a regular file (judged without following a link)."""

    name: str
    regular: bool


class Folder(Protocol):
    """The folder port: the folder's `.json` entries in file-name order (`TooManyFiles` past `MAX_FILES`), and one
    file's bytes, or why it cannot be read."""

    def names(self) -> tuple[FolderEntry, ...]: ...

    def read(self, name: str) -> bytes | Unreadable: ...


class Cache(Protocol):
    def get(self, key: tuple[str, str]) -> object | None: ...

    def put(self, key: tuple[str, str], value: object, weight: int) -> None: ...


def why_unreadable(why: Unreadable, too_large: str | None = None) -> str:
    match why:
        case "too_large":
            return too_large or f"it is larger than {MAX_RECIPE_BYTES // 1024} KiB, more than any dashboard needs"
        case "not_a_file":
            return "it is not a regular file (a link, a folder or a pipe)"
        case "unreadable":
            return "the system refused to read it"
        case "not_utf8":
            return "it is not UTF-8 text"
        case "bad_name":
            return "its name is not valid text"
        case "changed":
            return "it changed while Finzytrack read it"
        case "failed":
            return "something went wrong inside Finzytrack while it read it"


@dataclass(frozen=True, slots=True)
class NotShown:
    """Why a file is not shown: a code, and its words as a template with values (the window composes the sentence; an
    AI gets the values wrapped)."""

    code: NotShownCode
    args: tuple[tuple[str, str], ...]

    @property
    def template(self) -> str:
        return not_shown_words(self.code)[0]

    @property
    def next_step(self) -> str:
        return not_shown_words(self.code)[1]


def not_shown_words(code: NotShownCode) -> tuple[str, str]:
    """A not-shown code's template and next step (B.3's sentence for `DUPLICATE_ID`)."""
    match code:
        case "DUPLICATE_ID":
            return '"{file}" also says its id is "{id}"; it is not shown.', "Rename its id to show it."
        case "ID_TOO_LONG":
            return f"This file's id is longer than {MAX_ID} characters, so it is not shown.", "Give it a shorter id."
        case "NO_ID":
            return (
                "This file has no id Finzytrack can read, so it is not shown.",
                'Give it an "id" of lower-case letters, digits and hyphens, and correct the mistakes it lists.',
            )
        case "FILE_UNREADABLE":
            return "This file could not be read: {why}.", "Correct or move the file, then read the dashboards again."


def display_name(name: str) -> str:
    """A file name as text an answer can carry: a name that is not valid UTF-8 (a Linux file name of other bytes comes
    as surrogate escapes) has each such byte replaced by U+FFFD."""
    return name.encode("utf-8", "surrogateescape").decode("utf-8", "replace")


@dataclass(frozen=True, slots=True)
class Facts:
    """What the store keeps of one file between reading it and serving it (the module's docstring)."""

    name: str
    sha256: str
    canonical_sha256: str | None
    id: str | None
    long_id: bool
    origin: tuple[str, int] | None
    format: int | None
    title: str | None
    description: str | None
    target: Target


@dataclass(frozen=True, slots=True)
class Reading:
    """One file's check, a value of the cache (None for a newer format)."""

    sha256: str
    checked: Checked | None

    @property
    def counts(self) -> tuple[int, int, int]:
        return (0, 0, 0) if self.checked is None else self.checked.counts


@dataclass(frozen=True, slots=True)
class Entry:
    """One line of `dashboards.list` (B.11)."""

    id: str | None
    source: Source | None
    """None for a file that is not shown (`not_shown` says why)."""
    path: str | None
    """The workspace file's name, in `.finzytrack/dashboards/`: the file read, or a shipped entry's pristine file."""
    title: str | None
    description: str | None
    origin: tuple[str, int] | None
    version: int | None
    newer_shipped: int | None
    format: int | None
    status: Status
    counts: tuple[int, int, int]
    sha256: str | None
    """The workspace file's own sha256 when there is a file (a pristine one's too); else the shipped text's."""
    shipped_sha256: str | None = None
    """A shipped entry's shipped text's sha256."""
    duplicate_of: str | None = None
    unreadable: Unreadable | None = None
    not_shown: NotShown | None = None


@dataclass(frozen=True, slots=True)
class Served:
    """What `dashboards.get` serves for an id: the text, its reading and its entry."""

    text: str
    reading: Reading
    entry: Entry


def _field(value: object, key: str) -> object:
    return cast("dict[str, object]", value).get(key) if isinstance(value, dict) else None


def _valid_id(found: object) -> str | None:
    return found if isinstance(found, str) and len(found) <= MAX_ID and _ID.fullmatch(found) else None


def _origin(value: object) -> tuple[str, int] | None:
    origin = _field(value, "origin")
    oid, version = _valid_id(_field(origin, "id")), _field(origin, "version")
    ok_version = isinstance(version, int) and not isinstance(version, bool) and version >= 0
    return (oid, cast("int", version)) if oid is not None and ok_version else None


def _text_of(value: object, key: str, limit: int) -> str | None:
    found = _field(value, key)
    # half a character pair (`\ud800` in the JSON) is text no answer can carry (S2524)
    return cut(found, limit).encode("utf-8", "replace").decode("utf-8") if isinstance(found, str) else None


def _format(value: object) -> int | None:
    found = _field(value, "schemaVersion")
    return found if isinstance(found, int) and not isinstance(found, bool) else None


def parsed(text: str) -> object:
    """A dashboard's text parsed for its id, titles and parameters alone, or None when it is not JSON. A number nobody
    can hold (an exponent past a Decimal's, S2514 RT2-M1; more digits than Python reads) is null: it may stand in one
    card, and the checker says so there (S2524)."""

    def number(kind: Callable[[str], object], said: str) -> object:
        try:
            return kind(said)
        except (ValueError, ArithmeticError):
            return None

    try:  # never money (INV-06)
        return json.loads(text, parse_float=partial(number, Decimal), parse_int=partial(number, int))
    except (ValueError, RecursionError):
        return None


def facts_of(name: str, data: bytes, title: str = "title") -> Facts | Unreadable:
    """A file's facts from its bytes (`not_utf8` when they are not UTF-8); its bytes and parse are let go after. `title`
    is the key its title stands under."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return "not_utf8"
    value = parsed(text)
    found = _field(value, "id")
    shape = canonical(data)
    return Facts(
        name,
        sha256_hex(data),
        None if shape is None else sha256_hex(shape.encode("utf-8")),
        _valid_id(found),
        isinstance(found, str) and len(found) > MAX_ID,
        _origin(value),
        _format(value),
        _text_of(value, title, 120),
        _text_of(value, "description", MAX_DESCRIPTION),
        target_of(value),
    )


FINE: Final = 0
UNSURE: Final = 1
DAMAGED: Final = 2
"""It has an error and can still be shown: a run answers its other cards."""
HIDDEN: Final = 3
"""Nobody can show it."""


def opens(fid: str, group: Sequence[Facts], judge: Callable[[Facts], int]) -> Facts:
    """Which of the files with the id `fid`, in file-name order, opens (the module's docstring): the first that is
    `FINE`, else the first `UNSURE`, else the first `DAMAGED`, else the first; `judge` is asked in the names' order
    until one is fine, and never of the only file."""
    if len(group) == 1:
        return group[0]
    ranked = sorted(group, key=lambda f: (f.name != f"{fid}.json", f.name.casefold() != f"{fid}.json"))
    best, found = ranked[0], HIDDEN
    for facts in ranked:
        judged = judge(facts)
        if judged < found:
            best, found = facts, judged
        if judged == FINE:
            break
    return best


def _status(counts: tuple[int, int, int], checked: bool = True) -> Status:
    if not checked:
        return "newer"
    errors, warnings, _ = counts
    return "errors" if errors else "warnings" if warnings else "ok"


class Store:
    """One call's view of the dashboards (the module's docstring): the pack, the folder, the workspace's cache and the
    SQL-check children."""

    def __init__(
        self,
        pack: Pack,
        folder: Folder,
        cache: Cache,
        children: SqlChildren | None,
        contained: Contained | None = None,
    ) -> None:
        self.contained = Contained() if contained is None else contained
        self.pack = pack
        self.folder = folder
        self.cache = cache
        self.children = children
        self._groups: dict[str, list[Facts]] = {}
        """The files of each id, in file-name order."""
        self._winners: dict[str, Facts] = {}
        """The file that opens for each id asked for so far (`_winner`)."""
        self._kept: dict[str, tuple[int, Reading]] = {}
        """What the file that opens was judged and the check it was judged by, served with it: a second check could end
        otherwise (`Checked.settled`)."""
        self._others: list[Entry] = []
        self._no_id: list[Facts] = []
        """Files read whose id could not be read: checked only when listed (`entries`), never for a get."""
        self._shipped_facts: dict[str, Facts] = {}
        self._sort()

    def _sort(self) -> None:
        for entry in sorted(self.folder.names(), key=lambda e: (e.name.casefold(), e.name)):
            shown = display_name(entry.name)
            if shown != entry.name:
                self._others.append(_unreadable(shown, "bad_name"))
                continue
            if not entry.regular:
                self._others.append(_unreadable(entry.name, "not_a_file"))
                continue
            found = self.contained.run("file", (), partial(self._facts, entry.name), _failed)
            if isinstance(found, str):
                self._others.append(_unreadable(entry.name, found))
                continue
            if found.id is None:
                self._no_id.append(found)
                continue
            self._groups.setdefault(found.id, []).append(found)

    def _winner(self, fid: str) -> Facts:
        """The file that opens for `fid`, an id some file has."""
        if fid not in self._winners:

            def judge(facts: Facts) -> int:
                judged, reading = self.contained.run("file", (), partial(self._judged, fid, facts), _cannot_judge)
                if reading is not None and (fid not in self._kept or judged < self._kept[fid][0]):
                    self._kept[fid] = judged, reading
                return judged

            self._winners[fid] = opens(fid, self._groups[fid], judge)
        return self._winners[fid]

    def _judged(self, fid: str, facts: Facts) -> tuple[int, Reading | None]:
        if self.pack.shipped("dashboard", fid) is not None and self._pristine(fid, facts):
            return FINE, None
        data = self._bytes(facts)
        reading = None if data is None else self.reading(data)
        if reading is None or (checked := reading.checked) is None or checked.document is None or checked.frame_errors:
            return HIDDEN, None
        if checked.counts[0]:
            return DAMAGED, reading
        return FINE if checked.settled and not checked.never_runs else UNSURE, reading

    def _facts(self, name: str) -> Facts | Unreadable:
        data = self.folder.read(name)  # let go on return: one file's bytes at a time (F1)
        return data if isinstance(data, str) else facts_of(name, data)

    def _bytes(self, facts: Facts) -> bytes | None:
        """The file read again, or None when it changed since its facts were read (the module's docstring)."""
        data = self.folder.read(facts.name)
        return data if isinstance(data, bytes) and sha256_hex(data) == facts.sha256 else None

    def reading(self, data: bytes, text: str | None = None) -> Reading:
        """The check of `data`, through the cache (the module's docstring)."""
        sha = sha256_hex(data)
        key = (sha, version_gen.sha256)
        found = self.cache.get(key)
        if isinstance(found, Reading):
            return found
        text = data.decode("utf-8") if text is None else text
        try:
            checked: Checked | None = check_text(text, self.children, contained=self.contained)
        except FormatNewer:
            checked = None
        made = Reading(sha, checked)
        if checked is None or checked.settled:
            self.cache.put(key, made, len(data) + (0 if checked is None else checked.kept_bytes))
        return made

    def _pack_facts(self, fid: str) -> Facts:
        found = self._shipped_facts.get(fid)
        if found is None:
            shipped = self.pack.shipped("dashboard", fid)
            if shipped is None:  # pragma: no cover (the callers ask only for a shipped id)
                raise NotShipped(fid)
            made = facts_of(f"{fid}.json", shipped.text.encode("utf-8"))
            if isinstance(made, str):  # pragma: no cover (the build holds every pack file to UTF-8 JSON)
                raise NotShipped(fid)
            found = self._shipped_facts[fid] = made
        return found

    def _shipped(self, fid: str, pristine: Facts | None) -> Served:
        shipped = self.pack.shipped("dashboard", fid)
        if shipped is None:  # pragma: no cover (the callers ask only for a shipped id)
            raise NotShipped(fid)
        facts = self._pack_facts(fid)
        reading = self.reading(shipped.text.encode("utf-8"), shipped.text)
        counts = reading.counts
        entry = Entry(
            fid,
            "shipped",
            None if pristine is None else pristine.name,
            facts.title,
            facts.description,
            None,
            shipped.version,
            None,
            facts.format,
            _status(counts, reading.checked is not None),
            counts,
            facts.sha256 if pristine is None else pristine.sha256,
            shipped_sha256=facts.sha256,
        )
        return Served(shipped.text, reading, entry)

    def _pristine(self, fid: str, facts: Facts) -> bool:
        return facts.canonical_sha256 is not None and self.pack.pristine_sha("dashboard", fid, facts.canonical_sha256)

    def _workspace(self, fid: str) -> Served | Entry:
        """A winner served, or its not-shown entry when it changed during the call."""
        facts = self._winner(fid)
        shipped = self.pack.shipped("dashboard", fid)
        if shipped is not None and self._pristine(fid, facts):
            return self._shipped(fid, facts)
        data = self._bytes(facts)
        if data is None:
            return _unreadable(facts.name, "changed", fid)
        reading = self._kept[fid][1] if fid in self._kept else self.reading(data)
        version: int | None = None
        newer: int | None = None
        source: Source = "yours"
        if shipped is not None:
            source = "edited"
            version = facts.origin[1] if facts.origin is not None and facts.origin[0] == fid else 0
            newer = shipped.version if version < shipped.version else None
        counts = reading.counts
        entry = Entry(
            fid,
            source,
            facts.name,
            facts.title,
            facts.description,
            facts.origin,
            version,
            newer,
            facts.format,
            _status(counts, reading.checked is not None),
            counts,
            facts.sha256,
        )
        return Served(data.decode("utf-8"), reading, entry)

    def ids(self) -> tuple[str, ...]:
        """Every id the workspace lists, in order."""
        return tuple(sorted(set(self.pack.ids("dashboard")) | set(self._groups)))

    def served(self, fid: str, *, shipped_only: bool = False) -> Served:
        """What `dashboards.get {id}` serves: the shipped version with `shipped_only`; `Unknown`, `NotShipped`."""
        if shipped_only:
            if self.pack.shipped("dashboard", fid) is None:
                raise NotShipped(fid)
            winner = self._winner(fid) if fid in self._groups else None
            return self._shipped(fid, winner if winner is not None and self._pristine(fid, winner) else None)
        if fid in self._groups:
            found = self._workspace(fid)
            if isinstance(found, Served):
                return found
            raise Unknown(fid)
        if self.pack.shipped("dashboard", fid) is not None:
            return self._shipped(fid, None)
        raise Unknown(fid)

    def entries(self, stopped: Callable[[], bool] = lambda: False) -> tuple[Entry, ...]:
        """`dashboards.list`'s lines: every id in order, then the files that are not shown, in file-name order. Raises
        `Stopped` before the next dashboard once `stopped` says so."""
        shown: list[Entry] = []
        others = list(self._others)
        for fid in self.ids():
            if stopped():
                raise Stopped
            path = self._winner(fid).name if fid in self._groups else None
            others.extend(_duplicate(f, fid, path or "") for f in self._groups.get(fid, ()) if f.name != path)
            work = partial(self._shipped, fid, None) if path is None else partial(self._workspace, fid)
            found = self.contained.run("file", (), work, partial(entry_failed, path, fid))
            if isinstance(found, Served):
                shown.append(found.entry)
            else:
                others.append(found)
        for facts in self._no_id:
            if stopped():
                raise Stopped
            work = partial(self._without_id, facts)
            others.append(self.contained.run("file", (), work, partial(entry_failed, facts.name, None)))
        return (*shown, *sorted(others, key=lambda e: ((e.path or "").casefold(), e.path or "")))

    def _without_id(self, facts: Facts) -> Entry:
        data = self._bytes(facts)
        if data is None:
            return _unreadable(facts.name, "changed")
        errors, warnings, notes = self.reading(data).counts
        code: NotShownCode = "ID_TOO_LONG" if facts.long_id else "NO_ID"
        return Entry(
            None,
            None,
            facts.name,
            facts.title,
            facts.description,
            None,
            None,
            None,
            facts.format,
            "errors",
            (errors + 1, warnings, notes),  # not shown: one error more, whatever its check says (F7)
            facts.sha256,
            not_shown=NotShown(code, ()),
        )

    def targets(self, own: Mapping[str, Target] | None = None) -> Mapping[str, Target]:
        """Each listed dashboard as a link target: its served version's parameters, from its facts (no check, F4, but
        to choose between files of one id), worked out when a link names it; `own`, the caller's, comes before."""

        def make(fid: str) -> Target:
            return self.contained.run("file", (), partial(self._target, fid), lambda: Target(None))

        return _Targets(frozenset(self.ids()), own or {}, make)

    def _target(self, fid: str) -> Target:
        facts = self._winner(fid) if fid in self._groups else None
        if facts is None or (self.pack.shipped("dashboard", fid) is not None and self._pristine(fid, facts)):
            return self._pack_facts(fid).target
        return facts.target


class _Targets(Mapping[str, Target]):
    """`Store.targets`: a target is worked out when a link asks for it, and once."""

    def __init__(self, ids: frozenset[str], found: Mapping[str, Target], make: Callable[[str], Target]) -> None:
        self._ids = ids | found.keys()
        self._found = dict(found)
        self._make = make

    @override
    def __getitem__(self, fid: str) -> Target:
        if fid not in self._found:
            if fid not in self._ids:
                raise KeyError(fid)
            self._found[fid] = self._make(fid)
        return self._found[fid]

    @override
    def __iter__(self) -> Iterator[str]:
        return iter(sorted(self._ids))

    @override
    def __len__(self) -> int:
        return len(self._ids)


def _cannot_judge() -> tuple[int, Reading | None]:
    return HIDDEN, None


def _failed() -> Unreadable:
    return "failed"


def entry_failed(path: str | None, fid: str | None) -> Entry:
    """A dashboard our own code failed on: it is not shown."""
    return _unreadable(path, "failed", fid)


def _unreadable(name: str | None, why: Unreadable, fid: str | None = None) -> Entry:
    """A file that is not shown because it was not read (or changed while it was)."""
    return Entry(
        fid,
        None,
        name,
        None,
        None,
        None,
        None,
        None,
        None,
        "errors",
        (1, 0, 0),
        None,
        unreadable=why,
        not_shown=NotShown("FILE_UNREADABLE", (("why", why_unreadable(why)),)),
    )


def _duplicate(facts: Facts, fid: str, winner: str) -> Entry:
    """A file that is not shown because another file has its id (B.3's words)."""
    return Entry(
        fid,
        None,
        facts.name,
        facts.title,
        facts.description,
        None,
        None,
        None,
        facts.format,
        "errors",
        (1, 0, 0),
        facts.sha256,
        duplicate_of=winner,
        not_shown=NotShown("DUPLICATE_ID", (("file", facts.name), ("id", fid))),
    )
