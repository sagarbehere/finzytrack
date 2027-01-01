"""An account's `open` is read one way by every read of the mirror (`app.mirror.opens`; BL-1550, BR-43, S1532)."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from datetime import date
from pathlib import Path

import pytest

from app.mirror.files import MirrorUnavailable, NotAMirrorError
from app.mirror.opens import ids_of_set, open_currencies
from app.mirror.reader import Reader
from tests.transactions.support import write_mirror

CHECKING = "Assets:Checking"

NO_LIST = [None, "", "EUR", '"EUR"', "null", '{"EUR": 1}', "[1]", '["EUR", null]', "[", 5]
"""What the mirror never writes there: three of these were "any currency" to the import's read of an account."""

READS: dict[str, Callable[[Reader], object]] = {
    "an import's account": lambda r: r.anchor_facts(CHECKING),
    "the categorizer's accounts": lambda r: r.past_categories(),
    "a balance check": lambda r: r.check_facts(CHECKING, ["EUR"], "2026-01-01"),
    "the holdings": lambda r: r.holdings(date(2026, 1, 1), lambda _: ()),
}


@pytest.mark.parametrize("value", NO_LIST)
def test_a_value_that_is_no_list_of_codes_is_refused_never_any_currency(value: object) -> None:
    with pytest.raises(NotAMirrorError):
        open_currencies(value)


@pytest.mark.parametrize(
    ("value", "codes"), [("[]", None), ('["EUR"]', ("EUR",)), ('["USD", "EUR", "VTI"]', ("USD", "EUR", "VTI"))]
)
def test_the_codes_come_in_written_order_and_none_is_any(value: str, codes: tuple[str, ...] | None) -> None:
    assert open_currencies(value) == codes


def _reader(tmp: Path, currencies: object, ids: str | None = None) -> Reader:
    path = tmp / "m.db"
    write_mirror(path, [], accounts=[(CHECKING, "Assets", "2020-01-01", None)])
    con = sqlite3.connect(path)
    meta = None if ids is None else json.dumps({"ofx-bank-id": ids})
    con.execute("UPDATE m_accounts SET currencies_json = ?, metadata_json = ?", (currencies, meta))
    con.commit()
    con.close()
    return Reader(str(path))


@pytest.mark.parametrize("value", NO_LIST)
@pytest.mark.parametrize("read", READS.values(), ids=list(READS))
def test_every_read_refuses_what_is_no_list(tmp_path: Path, read: Callable[[Reader], object], value: object) -> None:
    assert isinstance(read(_reader(tmp_path, value)), MirrorUnavailable)


@pytest.mark.parametrize("read", READS.values(), ids=list(READS))
def test_every_read_takes_an_empty_list(tmp_path: Path, read: Callable[[Reader], object]) -> None:
    assert not isinstance(read(_reader(tmp_path, "[]")), MirrorUnavailable)


@pytest.mark.parametrize("written", ["AB12 CD34", "AB12  CD34", "AB12\tCD34", "\nAB12\nCD34 "])
def test_an_ids_set_is_parted_by_any_white_space(tmp_path: Path, written: str) -> None:
    """The Accounts page and the engine's edit parted a tab; the import's detection did not, so it told a file's
    account as unknown, or found one holder where two accounts hold the id."""
    assert ids_of_set(written) == ("AB12", "CD34")
    reader = _reader(tmp_path, "[]", written)
    assert [reader.accounts_holding_ofx_id(i) for i in ("AB12", "CD34")] == [(CHECKING,), (CHECKING,)]
    assert [reader.accounts_holding_ofx_id(i) for i in ("", "AB1", written)] == [(), (), ()]
