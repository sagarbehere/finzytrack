"""The publish's store on the real file system: SQLite's build of a generation and its `meta` read
(`ledger_engine.mirror.publish.Store`; `design/specs/mirror/publish.md` §2 "The build's own open", §4 step 3, §7; S0087,
BL-0113).

SQLite cannot open a file relative to a folder's descriptor, so this is the one step that opens by path: the path is
the folder's own (`DirHandle.path`, `F_GETPATH` of the job's descriptor) and the generation's name. The build first
creates the file exclusively through the descriptor, then opens it with the URI mode `rw`, which never creates a file:
if the path no longer leads to our folder, the open fails instead of writing elsewhere. After the build, the entry at
the name must still be the file the create made (device and inode). The `meta` read opens read-only (`mode=ro`) a
regular file in rollback mode and reads `m_meta` only. A hot journal beside it makes SQLite refuse the read (a
read-only connection may not roll it back), as for every reader (§6); a journal SQLite does not find hot (empty,
zeroed) is a finished transaction's, and the file is read (probed with SQLite 3.53 in S0087).
"""

from __future__ import annotations

import contextlib
import decimal
import json
import sqlite3
from collections.abc import Collection, Mapping
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Final

from ledger_engine.fs.port import DirHandle
from ledger_engine.kernel import booked as bk
from ledger_engine.ledger.beancount_port import ParseResult
from ledger_engine.mirror import build as _build
from ledger_engine.mirror import publish as pb
from ledger_engine.mirror.build import FILE_MODE, BuildFailed, Built, Stamp
from ledger_engine.mirror.core import rows, schema
from ledger_engine.mirror.core.rows import ParseKeys
from ledger_engine.tla import tla_action

HEADER: Final = b"SQLite format 3\x00"
HEADER_BYTES: Final = 100
ROLLBACK: Final = 1  # header bytes 18 and 19: 1 rollback journal, 2 WAL
MAX_META_ROWS: Final = 64
_POSTINGS: Final = next(t for t in schema.TABLES if t.name == "postings")


def _uri(d: DirHandle, name: str, mode: str) -> str:
    return f"{Path(d.path(), name).as_uri()}?mode={mode}"


class SqliteStore:
    @tla_action("P_Create", "P_Commit", model="mirror-publish")
    def build(
        self, d: DirHandle, name: str, result: ParseResult, today: date, stamp: Stamp, *, keys: ParseKeys
    ) -> Built | BuildFailed | pb.Replaced:
        entries, errors, options = result
        made = _build.tables(entries, errors, options, today, stamp, keys)
        if isinstance(made, BuildFailed):
            return made  # before any file exists
        identity = d.create(name, b"", FILE_MODE)
        try:
            _build.write(str(Path(d.path(), name)), made)
        except BaseException:
            for leftover in (name, f"{name}-journal"):
                with contextlib.suppress(OSError):
                    d.remove(leftover)
            raise
        st = d.stat(name)
        if st is None or st.identity != identity:
            return pb.Replaced()
        return Built(name, _build.counts(made), rows.COMPLETE)

    def meta(self, d: DirHandle, name: str) -> pb.Meta | None:
        try:
            head = d.read(name, limit=HEADER_BYTES)  # a regular file only, never through a link
        except OSError:
            return None
        if head is None or len(head) < HEADER_BYTES or not head.startswith(HEADER):
            return None
        if head[18] != ROLLBACK or head[19] != ROLLBACK:
            return None  # WAL mode: SQLite would make files beside it even read-only
        try:
            con = sqlite3.connect(_uri(d, name, "ro"), uri=True)
            try:
                con.execute("PRAGMA query_only = 1")
                found = con.execute(f"SELECT key, value FROM m_meta LIMIT {MAX_META_ROWS + 1}").fetchall()  # noqa: S608
            finally:
                con.close()
        except sqlite3.Error:
            return None
        facts: dict[str, object] = {}
        for key, value in found:
            if not isinstance(key, str) or key in facts:
                return None
            facts[key] = value
        if len(found) > MAX_META_ROWS:
            return None
        return pb.meta_of(facts)

    def errors(self, d: DirHandle, name: str) -> rows.ErrorRows | None:
        """The generation's `ledger_errors` rows in their order and the entries they name, each once
        (`ledger_error_entries`; `pb.BaselineStore`, the preview's baseline, S0116, S1022), read on one read-only
        connection as `meta` is; None when it cannot be read, an error names an entry the file does not hold, or an
        entry is not text (a damaged file is no baseline, never a fault in the keys)."""
        if self.meta(d, name) is None:  # the same checks of the file first: a regular file, rollback mode, whole
            return None
        errors, entries = schema.BY_NAME["ledger_errors"], schema.BY_NAME["ledger_error_entries"]
        try:
            con = sqlite3.connect(_uri(d, name, "ro"), uri=True)
            try:
                con.execute("PRAGMA query_only = 1")
                # S608: the names are constants of the schema; columns in `rows.error_rows`' order.
                found = con.execute(
                    f"SELECT {', '.join(c.name for c in errors.base_columns)} FROM {errors.base} ORDER BY id"  # noqa: S608
                ).fetchall()
                held = con.execute(
                    f"SELECT {', '.join(c.name for c in entries.base_columns)} FROM {entries.base} ORDER BY id"  # noqa: S608
                ).fetchall()
            finally:
                con.close()
        except sqlite3.Error:
            return None
        out = rows.ErrorRows([tuple(r) for r in found], [tuple(r) for r in held])
        ids = {r[0] for r in out.entries}
        if len(ids) != len(out.entries) or any(r[-1] is not None and r[-1] not in ids for r in out.errors):
            return None
        if any(not isinstance(r[1], str) for r in out.entries):  # a NULL or non-text entry: no baseline, never a fault
            return None
        return out

    def sums(self, d: DirHandle, name: str) -> dict[tuple[str, str], Decimal] | None:
        """The generation's balance per account and commodity, summed over its `postings` rows' amounts in the exact
        context (`pb.BaselineStore`, the preview's `net_effect`, S0235; `kernel.booked.sums_of_rows`), opened
        read-only as `meta` is; None when it cannot be read or a sum would round."""
        if self.meta(d, name) is None:
            return None
        try:
            con = sqlite3.connect(_uri(d, name, "ro"), uri=True)
            try:
                con.execute("PRAGMA query_only = 1")
                return bk.sums_of_rows(con.execute(bk.sums_sql(_POSTINGS.base)))
            finally:
                con.close()
        except (sqlite3.Error, TypeError, decimal.DecimalException):
            return None

    def _decoded(self, d: DirHandle, name: str, sql: str, wanted: Collection[str]) -> tuple[bk.BookedTxn, ...] | None:
        """The rows `sql` selects (one parameter: `wanted` as a JSON array), decoded (`kernel.booked.decode`), opened
        read-only as `meta` is, in one statement; None when the file cannot be read or a row has another shape. The
        table has no index (BL-0122): each statement scans `postings`."""
        if self.meta(d, name) is None:
            return None
        try:
            con = sqlite3.connect(_uri(d, name, "ro"), uri=True)
            try:
                con.execute("PRAGMA query_only = 1")
                return bk.decode(con.execute(sql, (json.dumps(sorted(wanted)),)))
            finally:
                con.close()
        except (sqlite3.Error, ValueError):  # `bk.Unreadable` is a `ValueError`
            return None

    def booked(self, d: DirHandle, name: str, digests: Collection[str]) -> dict[str, tuple[bk.BookedTxn, ...]] | None:
        """The generation's booked transactions whose `transaction_key_digest` is one of `digests` (`pb.BaselineStore`,
        the preview's removed and changed entries, S0268; `kernel.booked.by_digest`), in the load's order; None when
        it cannot be read or a row has another shape."""
        found = self._decoded(d, name, bk.by_digests_sql(_POSTINGS.base), digests)
        return None if found is None else bk.by_digest(found)

    def referenced(
        self, d: DirHandle, name: str, refs: Collection[bk.Ref]
    ) -> Mapping[bk.Ref, tuple[bk.BookedTxn, ...]] | None:
        """The generation's transactions each reference names, with every other one standing at the written places
        they name (`pb.BaselineStore`; S0330, the preview's resolver, `kernel.booked.referenced`), read in one
        statement (one snapshot of the file); None when it cannot be read or a row has another shape."""
        found = self._decoded(d, name, bk.by_references_sql(_POSTINGS.base), {r.content_hash for r in refs})
        return None if found is None else bk.referenced(found, refs)
