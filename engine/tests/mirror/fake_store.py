"""The publish's store over the in-memory file system (`tests/fakes/memfs.py`), for the crash, power-loss and I/O-error
sweeps of `design/specs/mirror/publish.md` §9 (S0087, BL-0113).

SQLite cannot run over the fake, so the build is reduced to the effects SQLite makes on its own file, in the order it
makes them (the model does the same, `formal/tla/mirror-publish/MAPPING.md` §3): the exclusive create through the
folder's handle (the real store's `DirHandle.create`, data synced, entry not), the rollback journal made beside it, the
database's bytes written into the file without a sync (SQLite's own syncs do not reach the disk on macOS, §4 step 5),
the journal removed at the commit. `meta` refuses what a reader refuses: a file with its journal beside it (a hot
journal), and bytes whose header or stamp is not whole (torn, cut, empty). Like the real store (`mirror.store.meta`
reads only SQLite's header and the `m_meta` table), it reads only the header and the stamp: a file is `MAGIC`, the
stamp as one line of JSON, then `BODY` (the tables), and a file torn after its stamp (its body cut off or zeroed, a
shape `MemFS.tears` gives a power loss) is accepted as the build stamped it (S0165, G1 L3-F3). So the §9 sweeps hold
only by the publish's order (the generation's data durable before `current.db` names it), never by a detection the
real store lacks.
"""

from __future__ import annotations

import contextlib
import json
from collections.abc import Collection
from datetime import date
from decimal import Decimal

from ledger_engine.fs.port import DirHandle
from ledger_engine.ledger.beancount_port import ParseResult
from ledger_engine.ledger.core import targets
from ledger_engine.ledger.core.effect import Booked
from ledger_engine.ledger.core.ledger_set import Fingerprint, digest, encode
from ledger_engine.mirror import publish as pb
from ledger_engine.mirror.build import BuildFailed, Built, Stamp
from ledger_engine.mirror.core import schema
from ledger_engine.mirror.core.rows import ParseKeys
from tests.fakes.memfs import MemDir, MemFS

MAGIC = b"FAKE MIRROR v1\n"
BODY = b"the tables' rows\n" * 128
"""Longer than the header and stamp, so `MemFS.tears`' cut shape (the first half) keeps them whole."""


def _file(facts: dict[str, str]) -> bytes:
    return MAGIC + json.dumps(facts, sort_keys=True).encode() + b"\n" + BODY


class FakeStore:
    def __init__(self, *, complete: bool = True) -> None:
        self.complete = complete

    def build(
        self, d: DirHandle, name: str, result: ParseResult, today: date, stamp: Stamp, *, keys: ParseKeys
    ) -> Built | BuildFailed | pb.Replaced:
        del result, keys
        assert isinstance(d, MemDir)
        facts = {
            "surface_version": str(schema.SURFACE_VERSION),
            "ledger_version": stamp.ledger_version,
            "fingerprint": stamp.fingerprint,
            "export_version": schema.EXPORT_VERSION,
            "built_at": stamp.built_at,
            "build_complete": "1" if self.complete else "0",
            "engine_build": stamp.engine_build,
            "as_of": today.isoformat(),
            "published_by": stamp.published_by,
        }
        journal = f"{name}-journal"
        made = d.create(name, b"", 0o600)
        try:
            d.create(journal, b"hot journal", 0o600)
            d.write_in(name, _file(facts))
            d.remove(journal)  # the commit
        except OSError:
            for leftover in (name, journal):
                with contextlib.suppress(OSError):
                    d.remove(leftover)
            raise
        st = d.stat(name)
        if st is None or st.identity != made:
            return pb.Replaced()
        return Built(name, {}, self.complete)

    def meta(self, d: DirHandle, name: str) -> pb.Meta | None:
        try:
            if d.stat(f"{name}-journal") is not None:
                return None
            data = d.read(name)
        except OSError:
            return None
        if data is None or not data.startswith(MAGIC):
            return None
        stamp, newline, _ = data[len(MAGIC) :].partition(b"\n")  # the body is never read, as in the real store
        if not newline:
            return None
        try:
            facts = json.loads(stamp)
        except ValueError:
            return None
        if not isinstance(facts, dict):
            return None
        return pb.meta_of({str(k): v for k, v in facts.items()})  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]

    def errors(self, d: DirHandle, name: str) -> list[pb.Row] | None:
        """No error rows in a fake mirror; None where `meta` refuses the file (S0118 round 1)."""
        return [] if self.meta(d, name) is not None else None

    def sums(self, d: DirHandle, name: str) -> dict[tuple[str, str], Decimal] | None:
        """No postings rows in a fake mirror (its body is never read): no balance; None where `meta` refuses the
        file. A preview over the fake then counts every balance of the candidate as a change (S0235)."""
        return {} if self.meta(d, name) is not None else None

    def booked(self, d: DirHandle, name: str, digests: Collection[str]) -> dict[str, tuple[Booked, ...]] | None:
        """No postings rows in a fake mirror: nothing booked; None where `meta` refuses the file (S0268). A preview
        over the fake that removes or changes an entry then lists its parsed values with no hash."""
        return {} if self.meta(d, name) is not None else None

    def referenced(
        self, d: DirHandle, name: str, refs: Collection[targets.Ref]
    ) -> dict[targets.Ref, tuple[targets.Found, ...]] | None:
        """No postings rows in a fake mirror: no reference names a transaction; None where `meta` refuses the file
        (S0330)."""
        return {} if self.meta(d, name) is not None else None


def outside_publish(fs: MemFS, fp: Fingerprint, key: str, cache: str = "/cache") -> None:
    """A published generation stamped with `fp`, put in place durably and with no effect counted (as an earlier job
    left it), so a save's gate over the fake reads a fresh mirror (publish.md §7) without moving the save's
    effects."""
    folder = f"{cache}/workspaces/{key}/mirror"
    fs.outside_mkdirs(folder)
    name = f"gen-1-{'0' * 16}.db"
    facts = {
        "ledger_version": f"1/{digest(fp)}",
        "fingerprint": encode(fp).decode("ascii"),
        "export_version": schema.EXPORT_VERSION,
        "engine_build": "b",
        "as_of": "2026-11-08",
        "build_complete": "1",
        "published_by": "rebuild",
    }
    fs.outside_write(f"{folder}/{name}", _file(facts), mode=0o600)
    fs.outside_symlink(f"{folder}/{pb.CURRENT}", name)
