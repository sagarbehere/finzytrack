"""Each entry the load's errors are about is stored once (S1022, the S1021 red team's RT-1; the owner's "B" of
2026-12-19), and the views keep the rows of before (INV-21, ADR-0048; spec design/specs/mirror/README.md "Three
layers", surface.toml `ledger_errors`, `ledger_error_entries`).

Beancount attaches the whole entry to each error about it: one transaction of k postings, each in a commodity its
account's `open` does not allow, is k errors each carrying the k-posting entry. Before S1022 the mirror stored that
entry once per error (k times), so its bytes grew with k squared."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import cast

import pytest
from beancount.ops.validation import ValidationError

from ledger_engine.fs.this_os import for_this_os
from ledger_engine.ledger import beancount_port as port
from ledger_engine.ledger.core import entry_keys
from ledger_engine.ledger.overlay import Loaded, load
from ledger_engine.ledger.policy import DESKTOP
from ledger_engine.mirror.build import BuildFailed, tables, write
from ledger_engine.mirror.core import rows as row_builders
from ledger_engine.mirror.store import SqliteStore
from tests.ledger import parity
from tests.mirror import checksums

from .support import STAMP, TODAY, build_text, errors_before, rows

pytestmark = pytest.mark.inv("INV-21")

HEAD = 'option "operating_currency" "USD"\n2024-01-01 open Assets:Cash USD\n2024-01-01 open Expenses:Food USD\n'


def per_posting_errors(k: int) -> str:
    """One transaction of k postings in `ZZZ`, which `Expenses:Food`'s `open` does not allow: k errors, one entry."""
    legs = "".join("  Expenses:Food  1 ZZZ\n  Assets:Cash  -1 ZZZ\n" for _ in range(k // 2))
    return HEAD + '2024-02-03 * "split"\n' + legs


def test_s1022_each_distinct_entry_is_stored_once(tmp_path: Path) -> None:
    con = build_text(tmp_path, per_posting_errors(40))
    errors = rows(con, "SELECT id, entry_id FROM m_ledger_errors ORDER BY id")
    entries = rows(con, "SELECT id, entry_json FROM m_ledger_error_entries")
    assert len(errors) == 40  # one per posting in ZZZ
    assert len(entries) == 1
    assert {e for _, e in errors} == {entries[0][0]}
    assert json.loads(entries[0][1])[4] == "split"  # the transaction's narration, in Beancount's field order


def test_s1022_an_error_without_an_entry_has_no_entry_row(tmp_path: Path) -> None:
    con = build_text(tmp_path, HEAD + 'plugin "no.such.module"\n')
    assert rows(con, "SELECT entry_id FROM m_ledger_errors") == [(None,)]
    assert rows(con, "SELECT COUNT(*) FROM m_ledger_error_entries") == [(0,)]
    assert rows(con, "SELECT entry_json FROM ledger_errors") == [(None,)]


def test_s1022_equal_entries_of_two_objects_share_one_row() -> None:
    """D1: Beancount's own object is the first memo; a copy with the same JSON (a plugin's) shares its row."""
    entry = port.parse_string(b'2024-02-03 * "split"\n  Expenses:Food  1 ZZZ\n  Assets:Cash\n', "/l/m.bean")[0][0]
    copy = entry._replace(meta=dict(entry.meta))
    other = entry._replace(narration="other")
    made = row_builders.error_rows(
        [ValidationError(None, "a", entry), ValidationError(None, "b", copy), ValidationError(None, "c", other)]
    )
    assert [r[0] for r in made.entries] == [1, 2]
    assert [r[-1] for r in made.errors] == [1, 1, 2]


class FreshEntryError:
    """A plugin's own error class whose `entry` is made anew at each read (the S1022 red team's RT-A)."""

    def __init__(self, message: str, entry: port.Directive) -> None:
        self.source = None
        self.message = message
        self._entry = entry

    @property
    def entry(self) -> port.Directive:
        return self._entry._replace(meta=dict(self._entry.meta))


def test_s1022_an_entry_made_anew_at_each_read_keeps_its_own_row() -> None:
    """Round 1, RT-A: the memo by object holds each object it keys; when it did not, each fresh entry was freed after
    its row, the next one took its address, and 12 errors about 12 transactions got 2 rows (the preview's digests
    collapsed with them, hiding a new error from the acknowledgement)."""
    text = "".join(f'2024-02-{i + 1:02d} * "t{i}"\n  Expenses:Food  {i + 1} USD\n  Assets:Cash\n\n' for i in range(12))
    entries = port.parse_string(text.encode(), "/l/m.bean")[0]
    errors = cast("list[port.BeancountError]", [FreshEntryError(f"e{i}", e) for i, e in enumerate(entries)])
    made = row_builders.error_rows(errors)
    texts = dict(cast("list[tuple[int, str]]", made.entries))
    joined = [(r[0], r[1], r[2], r[3], None if r[5] is None else texts[cast("int", r[5])], r[4]) for r in made.errors]
    assert joined == errors_before(errors)
    assert len(made.entries) == 12
    digests = entry_keys.error_digests(made)
    assert len(set(digests)) == 12


def test_s1022_mirror_bytes_grow_linearly_with_errors_per_entry(tmp_path: Path) -> None:
    """k and 4k postings, each in error: the file grows at most 6 times (linear is about 4; quadratic storage grows
    16 times)."""
    sizes: list[int] = []
    for k in (200, 800):
        folder = tmp_path / str(k)
        con = build_text(folder, per_posting_errors(k))
        assert rows(con, "SELECT COUNT(*) FROM ledger_errors") == [(k,)]
        con.close()
        sizes.append((folder / "mirror.db").stat().st_size)
    assert sizes[1] < 6 * sizes[0], sizes


def built_file(loaded: Loaded, out: Path) -> sqlite3.Connection:
    made = tables(loaded.entries, loaded.reported, loaded.options, TODAY, STAMP, loaded.keys)
    assert not isinstance(made, BuildFailed), made
    out.write_bytes(b"")
    write(str(out), made)
    return sqlite3.connect(f"file:{out}?mode=ro", uri=True)


VIEW = "SELECT id, source_file, line_number, message, entry_json, error_type FROM r_ledger_errors"
LEGACY = "SELECT id, source_file, line_number, message, entry_json FROM ledger_errors"


def views_hold_the_rows_of_before(loaded: Loaded, out: Path) -> int:
    con = built_file(loaded, out)
    try:
        old = errors_before(list(loaded.reported))
        # No ORDER BY: the views' own order is the order of before (the load's), as a v0.2.2 query reads it.
        assert rows(con, VIEW) == old
        assert rows(con, "SELECT * FROM r_ledger_errors") == old
        assert rows(con, LEGACY) == [r[:5] for r in old]
        assert rows(con, "SELECT * FROM ledger_errors") == [r[:5] for r in old]
    finally:
        con.close()
    return len(old)


def test_s1022_the_views_give_the_rows_of_before(tmp_path: Path) -> None:
    """@regression-guard (the views read the rows of before on the base, where the base table held them): every corpus
    root of the checksum harness (the population of `checksums.roots`: parity, write, INV-21, the
    oracle's ledger, the v0.2.2 install's roots) and the RT-1 ledger: `r_ledger_errors` and the v0.2.2 view
    `ledger_errors` return exactly the rows the mirror wrote before S1022. The counts pin the population."""
    roots = checksums.roots(tmp_path / "corpus")
    loaded_roots = errors = with_entries = 0
    for r in roots:
        checksums.forget_copied_modules()
        with parity.fresh_plugins(r.folder), checksums.sorted_listing():
            loaded = load(str(r.root), {}, DESKTOP)
        if not isinstance(loaded, Loaded):
            continue
        loaded_roots += 1
        errors += views_hold_the_rows_of_before(loaded, tmp_path / f"{loaded_roots}.db")
        with_entries += sum(1 for e in loaded.reported if e.entry is not None)
    assert (len(roots), loaded_roots, errors) == (52, 46, 46)  # 6 refused roots; the snapshot's 46 error rows
    assert with_entries > 0, with_entries
    folder = tmp_path / "rt1"
    folder.mkdir()
    (folder / "main.beancount").write_text(per_posting_errors(60), encoding="utf-8")
    rt1 = load(str(folder / "main.beancount"), {}, DESKTOP)
    assert isinstance(rt1, Loaded), rt1
    assert views_hold_the_rows_of_before(rt1, tmp_path / "rt1.db") == 60


def baseline_errors(db: Path) -> row_builders.ErrorRows | None:
    with for_this_os().open_dir(str(db.parent)) as d:
        return SqliteStore().errors(d, db.name)


def test_s1022_a_generation_without_the_entries_table_is_no_baseline(tmp_path: Path) -> None:
    """The preview's baseline read (`SqliteStore.errors`): a generation whose errors name an entry its entries table
    does not hold, whose entry is NULL, or that has no entries table (a damaged file), is no baseline (None), never a
    fault."""
    con = build_text(tmp_path, per_posting_errors(4))
    con.close()
    path = tmp_path / "mirror.db"
    good = baseline_errors(path)
    assert good is not None
    assert (len(good.errors), len(good.entries)) == (4, 1)
    rw = sqlite3.connect(path)
    rw.execute("UPDATE m_ledger_error_entries SET entry_json = NULL")
    rw.commit()
    assert baseline_errors(path) is None  # an entry that is not text (round 1: was a JSONDecodeError fault later)
    rw.execute("DELETE FROM m_ledger_error_entries")
    rw.commit()
    assert baseline_errors(path) is None  # an entry named and not held
    rw.execute("DROP VIEW r_ledger_errors")
    rw.execute("DROP VIEW ledger_errors")
    rw.execute("DROP TABLE m_ledger_error_entries")
    rw.commit()
    rw.close()
    assert baseline_errors(path) is None
