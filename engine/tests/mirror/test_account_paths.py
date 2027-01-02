"""What an account is called below its root: `path_below_root` and `path_segments_json` of `m_accounts` and
`m_account_parents` (S2539, BC12c; `design/specs/mirror/README.md` "Account paths"; joint read M10). Beancount's own
`account.sans_root` and `account.split` are the oracle (INV-02). Synthetic ledgers only (INV-23)."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from beancount.core import account as beancount_account

from ledger_engine.kernel import grammar
from ledger_engine.ledger import overlay
from ledger_engine.ledger.policy import DESKTOP
from ledger_engine.mirror.core import rows as row_builders
from ledger_engine.mirror.core import schema
from tests.ledger import parity
from tests.mirror import checksums

from .support import STAMP, TODAY, build_text, rows

pytestmark = [pytest.mark.inv("INV-02"), pytest.mark.inv("INV-05")]

PATHS = "SELECT name, path_below_root, path_segments_json FROM {} ORDER BY name"


def paths(con: sqlite3.Connection, table: str = "m_accounts") -> dict[str, tuple[str | None, Any]]:
    """Each name's path and segments, the JSON read."""
    found = rows(con, PATHS.format(table))
    return {name: (path, None if parts is None else json.loads(parts)) for name, path, parts in found}


def test_an_account_has_its_path_below_the_root_and_its_segments(tmp_path: Path) -> None:
    """M10: `Insurance:Health`, never the last segment alone and never the whole name."""
    con = build_text(tmp_path, "2020-01-01 open Expenses:Insurance:Health\n2020-01-01 open Income:Salary\n")
    assert paths(con) == {
        "Expenses:Insurance:Health": ("Insurance:Health", ["Insurance", "Health"]),
        "Income:Salary": ("Salary", ["Salary"]),
    }


def test_a_renamed_root_gives_the_same_path(tmp_path: Path) -> None:
    text = 'option "name_expenses" "Ausgaben"\n2020-01-01 open Ausgaben:Insurance:Health\n'
    con = build_text(tmp_path, text)
    assert paths(con) == {"Ausgaben:Insurance:Health": ("Insurance:Health", ["Insurance", "Health"])}
    assert rows(con, "SELECT account_kind FROM m_accounts") == [("Expenses",)]


def test_a_parent_nobody_opened_has_its_path_and_a_root_has_none(tmp_path: Path) -> None:
    con = build_text(tmp_path, "2020-01-01 open Expenses:Food:Dining:Lunch\n")
    assert paths(con, "m_account_parents") == {
        "Expenses": (None, None),
        "Expenses:Food": ("Food", ["Food"]),
        "Expenses:Food:Dining": ("Food:Dining", ["Food", "Dining"]),
    }


def test_segments_keep_every_character_of_any_script(tmp_path: Path) -> None:
    """The last one is an error of Beancount's, which keeps the account; so does the mirror."""
    names = ["Assets:Café:Bäckerei-2", "Assets:Банк:Счёт", "Assets:现金:日本"]
    con = build_text(tmp_path, "".join(f"2020-01-01 open {name}\n" for name in names))
    assert paths(con) == {
        "Assets:Café:Bäckerei-2": ("Café:Bäckerei-2", ["Café", "Bäckerei-2"]),
        "Assets:Банк:Счёт": ("Банк:Счёт", ["Банк", "Счёт"]),
        "Assets:现金:日本": ("现金:日本", ["现金", "日本"]),
    }


PLUGIN = '''"""Test plugin (S2539): opens names Beancount's parser refuses."""
import datetime

from beancount.core import data

__plugins__ = ["odd"]


def odd(entries, options_map):
    day = datetime.date(2020, 1, 1)
    names = ["Expenses", "Assets:", "Assets::Bank", ":Bank", ""]
    return entries + [data.Open(data.new_metadata("<s2539>", 0), day, n, None, None) for n in names], []
'''


def test_a_root_alone_and_a_name_with_an_empty_part_have_neither(tmp_path: Path) -> None:
    """Null, never an empty text or an empty list: nothing can be said."""
    text = 'option "insert_pythonpath" "TRUE"\nplugin "s2539_odd"\n2020-01-01 open Assets:Cash\n'
    con = build_text(tmp_path, text, files={"s2539_odd.py": PLUGIN})
    found = paths(con)
    assert found.pop("Assets:Cash") == ("Cash", ["Cash"])
    assert found == dict.fromkeys(["Expenses", "Assets:", "Assets::Bank", ":Bank", ""], (None, None))


def test_an_account_only_posted_to_is_in_neither_table(tmp_path: Path) -> None:
    """Beancount's error (no `open`): the mirror has no row that could say it."""
    con = build_text(
        tmp_path,
        "2020-01-01 open Assets:Bank\n"
        '2021-01-02 * "nobody opened it"\n  Expenses:Travel:Train  5.00 USD\n  Assets:Bank\n',
    )
    assert set(paths(con)) | set(paths(con, "m_account_parents")) == {"Assets:Bank", "Assets"}


def test_the_columns_are_in_no_view(tmp_path: Path) -> None:
    con = build_text(tmp_path, "2020-01-01 open Assets:Bank\n")
    for view in ("r_accounts", "accounts"):
        names = {row[1] for row in rows(con, f"PRAGMA table_info({view})")}
        assert names, view
        assert not names & {"path_below_root", "path_segments_json"}, view


def test_every_account_and_parent_of_every_corpus_ledger_is_beancounts(tmp_path: Path) -> None:
    compared = roots = 0
    for r in checksums.roots(tmp_path):
        checksums.forget_copied_modules()
        with parity.fresh_plugins(r.folder):
            loaded = overlay.load(str(r.root), {}, DESKTOP)
        if not isinstance(loaded, overlay.Loaded):
            continue
        made = row_builders.table_rows(loaded.entries, loaded.reported, loaded.options, TODAY, STAMP, loaded.keys)
        for table in ("accounts", "account_parents"):
            names = [c.name for c in schema.BY_NAME[table].columns]
            for row in made[table]:
                got = dict(zip(names, row, strict=True))
                name = str(got["name"])
                parts = beancount_account.split(name)[1:]
                want = (beancount_account.sans_root(name), parts) if parts else (None, None)
                text = got["path_segments_json"]
                assert (got["path_below_root"], None if text is None else json.loads(str(text))) == want, (r.case, row)
                compared += bool(parts)
                roots += not parts
    assert compared >= 250, compared
    assert roots >= 100, roots


@pytest.mark.parametrize("name", ["Assets:Bank", "Ausgaben:Café:Bäckerei", "Assets:2024:Q1"])
def test_the_grammar_gives_beancounts_path(name: str) -> None:
    found = grammar.below_root(name)
    assert found is not None
    assert found.path == beancount_account.sans_root(name)
    assert list(found.segments) == beancount_account.split(name)[1:]
