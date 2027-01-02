"""The RuleStore's read half (ADR-0027 "one RuleStore"; A-import B.2 "Rules", B.7 I4b part 2 and I11; ADR-0017: rules
live in the workspace's `.finzytrack/rules/`; S1509, BL-1500): the workspace's tabular rules, read afresh on each call
(no cache: the folder is the truth, and a rule file the user edits is read at the next call).

**Which files**: the files directly in `.finzytrack/rules/` whose name ends in `.yaml` or `.yml` (in any case), in
file-name order. Sub-folders are not read (email rules live in `rules/email/`, A-email-import), nor anything that is
not a regular file: a link (even to a rule file: refuse first, a rule file of the workspace is a file of the workspace),
a folder, a FIFO. A file is opened without following a link and without waiting (`O_NOFOLLOW`, `O_NONBLOCK` where the
system has them) and read only when its open handle is a regular file, so a link or a FIFO put in its place after the
listing is not read. A folder that is missing (a new workspace) or cannot be listed holds no rules.

**Each file** is read whole and parsed as YAML 1.2 by `ruamel.yaml`'s safe loader in pure Python (B.6: the pinned
version, no C extension): one document, a mapping of keys, no key twice, no tag that builds an object (`!!python/...`
is refused by the safe loader). Anything else, and any failure of the loader (a deep nesting that exhausts its
recursion included), makes the file **unreadable**, with a reason that quotes nothing of the file (at most the line the
loader stopped at): a loader's own message quotes the text around the fault, and rule files may come from a synced or
shared folder, so they are untrusted (INV-09). **Anchors, aliases and merge keys** (`&name`, `*name`, `<<`) are refused
before anything is built from the file (S1537, V-1): merges of merges doubled the work at each level, 21 s for 682
bytes. A rule needs none, and none v0.3 shipped has one. The rule's reader takes only texts, numbers, booleans and
lists of texts, and refuses anything else by its key (`app.importing.rules.model.read_rule`).

**A rule's name** is its `name` key. Two files with one name are both marked `duplicate` and neither is used: which
one the user means cannot be told (a sync program's conflict copy is the common cause), so the choice answers that
name's refusal with what to do (`DUPLICATE`), never "no rule fits" (S1509 verifier F9).

**At most 64 KiB a file** (`MAX_RULE_BYTES`; S1509 RT-4): a rule is a few hundred bytes, and the pure-Python loader
costs about 4 s a megabyte on every call; a larger file is unusable (`too_large`), read no further than the bound and
one chunk.

Stated limits: a rules folder that is itself a link is followed (it is the way to the user's folder); a rule file
changed during the read is read as it stood when it was read, once per call.
"""

from __future__ import annotations

import codecs
import hashlib
import os
import stat
import sys
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Final, Literal, cast, override

from ruamel.yaml import YAML
from ruamel.yaml.composer import Composer

from app.importing.rules.model import RuleInvalid, RuleRead, read_rule, shown

__all__ = ["DUPLICATE", "MAX_RULE_BYTES", "RULES", "RuleFile", "Unusable", "read_bytes", "read_rules"]

RULES: Final = (".finzytrack", "rules")
"""The rules folder, inside the workspace folder (ADR-0017)."""
_MERGE: Final = "tag:yaml.org,2002:merge"
_SUFFIXES: Final = (".yaml", ".yml")
_CHUNK: Final = 1 << 16

type UnusableWhy = Literal["not_yaml", "shares_values", "not_one_rule", "unreadable", "too_large"]

MAX_RULE_BYTES: Final = 64 * 1024
"""The largest rule file read (S1509 RT-4): a rule is a few hundred bytes; the YAML loader costs about 4 s a MB, on
every call."""

_NOT_YAML: Final = "This rule file is not valid YAML"
_SHARES: Final = (
    "This rule file reuses values with YAML's &name, *name or <<, which Finzytrack does not read: write each value out"
)
_NOT_ONE_RULE: Final = "This rule file does not hold one rule (one mapping of keys)."
_UNREADABLE: Final = "This rule file could not be read."
_TOO_LARGE: Final = "This rule file is larger than 64 KiB, which no rule is."
DUPLICATE: Final = (
    "Two rule files have this name (one may be a copy a sync program made), so neither is used. Remove one of them."
)


@dataclass(frozen=True, slots=True)
class Unusable:
    """A rule file that gives no rule: `why` one word, `message` what to do, quoting nothing of the file."""

    why: UnusableWhy
    message: str


@dataclass(frozen=True, slots=True)
class RuleFile:
    """One rule file: its file name, the rule's `name` when it has one that is text, what reading it gave, and
    whether another file gives the same name (`duplicate`: neither is used, F9)."""

    file: str
    name: str | None
    read: RuleRead | RuleInvalid | Unusable
    duplicate: bool = False
    text: str | None = None
    """What the file holds, when it holds a mapping (S1537); None for an `Unusable` one, which may be anything."""
    sha256: str = ""
    """Of the bytes it was read from."""


def read_rules(workspace: Path) -> tuple[RuleFile, ...]:
    """The tabular rules of the workspace folder `workspace` (module docstring), in file-name order."""
    folder = workspace.joinpath(*RULES)
    try:
        with os.scandir(folder) as entries:
            names = sorted(
                (e.name for e in entries if e.name.lower().endswith(_SUFFIXES) and e.is_file(follow_symlinks=False)),
                key=lambda n: (n.casefold(), n),
            )
    except OSError:
        return ()
    files = [_one(folder / n, n) for n in names]
    counts = Counter(f.name for f in files if f.name is not None)
    return tuple(replace(f, duplicate=True) if f.name is not None and counts[f.name] > 1 else f for f in files)


def _one(path: Path, file: str) -> RuleFile:
    data = _bytes(path)
    if data is None:
        return RuleFile(file, None, Unusable("unreadable", _UNREADABLE))
    return read_bytes(data, file)


def read_bytes(data: bytes, file: str) -> RuleFile:
    """The rule the bytes of `file` hold: a file's, a template's, or a text that is not saved (S1537)."""
    if len(data) > MAX_RULE_BYTES:
        return RuleFile(file, None, Unusable("too_large", _TOO_LARGE))
    loaded = _load(data)
    if isinstance(loaded, Unusable):
        return RuleFile(file, None, loaded)
    name = loaded.get("name")
    read = read_rule(loaded)
    return RuleFile(
        file,
        name if isinstance(name, str) and name.strip() and shown(name) == name else None,
        read,
        text=_text(data),
        sha256=hashlib.sha256(data).hexdigest(),
    )


def _text(data: bytes) -> str:
    """Bytes the YAML loader has read, as it read them: UTF-16 when they start with its mark, else UTF-8."""
    return data.decode("utf-16" if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)) else "utf-8-sig")


def _bytes(path: Path) -> bytes | None:
    """The file's bytes when it is a regular file reached without a link (module docstring); None otherwise."""
    try:
        # read only; no final link followed; a FIFO never holds the open (Windows has neither flag). The flags are
        # written in place: the write scan reads them (tests/integrity/test_workspace_open.py)
        fd = os.open(
            path,
            os.O_RDONLY | os.O_BINARY if sys.platform == "win32" else os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
        )
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None
        if sys.platform != "win32":
            os.set_blocking(fd, True)  # O_NONBLOCK only kept a FIFO from holding the open (as `file_read`)
        pieces: list[bytes] = []
        size = 0
        while size <= MAX_RULE_BYTES and (piece := os.read(fd, _CHUNK)):  # at most the bound and one chunk (RT-4)
            pieces.append(piece)
            size += len(piece)
        return b"".join(pieces)
    except OSError:
        return None
    finally:
        os.close(fd)


class _SharesValues(Exception):
    def __init__(self, line: int) -> None:
        super().__init__(line)
        self.line = line


class _PlainComposer(Composer):
    """Refuses a node that is named, points to another or merges one, as it is met: before anything is constructed."""

    @override
    def compose_node(self, parent: Any, index: Any) -> Any:
        event = cast("Any", self).parser.peek_event()
        if getattr(event, "anchor", None) is not None:  # an alias event holds the name it points to
            raise _SharesValues(event.start_mark.line)
        node = cast("Any", super()).compose_node(parent, index)
        if node.tag == _MERGE:
            raise _SharesValues(node.start_mark.line)
        return node


def _load(data: bytes) -> dict[str, object] | Unusable:
    """The one mapping the file holds (module docstring), or why it holds none."""
    yaml = YAML(typ="safe", pure=True)
    yaml.Composer = _PlainComposer
    try:
        documents: list[object] = list(yaml.load_all(data))  # pyright: ignore[reportUnknownMemberType]
    except _SharesValues as e:
        return Unusable("shares_values", f"{_SHARES} (line {e.line + 1}).")
    except RecursionError:
        return Unusable("not_yaml", _NOT_YAML + ".")
    except Exception as e:  # noqa: BLE001 (any failure of the loader: its message quotes the file, never passed on)
        mark = getattr(e, "problem_mark", None)
        line = getattr(mark, "line", None)
        where = f" (line {line + 1})." if isinstance(line, int) else "."
        return Unusable("not_yaml", _NOT_YAML + where)
    if len(documents) != 1 or not isinstance(documents[0], dict):
        return Unusable("not_one_rule", _NOT_ONE_RULE)
    mapping: dict[object, object] = documents[0]  # pyright: ignore[reportUnknownVariableType]
    if not all(isinstance(k, str) for k in mapping):
        return Unusable("not_one_rule", _NOT_ONE_RULE)
    return {str(k): v for k, v in mapping.items()}
