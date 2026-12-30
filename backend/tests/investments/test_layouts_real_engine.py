"""`Reader.layouts` over a mirror the real engine builds (S3003; I-investments D3, B.3's "The loaded plugins",
[RR-T15], [R11-T14], [R11-T15]; INV-02).

What only the real load can say: Beancount keeps the root file's `plugin` lines, name and configuration, in the option
the mirror stores, and neither keeps nor runs an included file's; a cash account opened with its currency list and
never used is there with its list; a merger's two postings stand in one transaction.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from app.mirror.files import MirrorUnavailable
from app.mirror.listing import HoldingsFacts
from app.mirror.reader import Reader
from tests.investments.lots_oracle_support import publishing

pytestmark = [
    pytest.mark.needs_process_control,  # the real engine, through an EngineClient the container holds
    pytest.mark.cap("CAP-INV-BRING-IN"),
    pytest.mark.inv("INV-02"),
]

MAIN = """\
option "operating_currency" "USD"
plugin "beancount.plugins.onecommodity" "Assets:Elsewhere:.*"
plugin "beancount.plugins.implicit_prices"
include "more.beancount"
2020-01-01 open Assets:Broker
  institution: "Harbor"
2020-01-01 open Assets:Broker:Cash USD
2020-01-01 open Assets:Broker:Securities
2020-01-01 open Equity:Opening
2024-01-02 * "buy"
  Assets:Broker:Securities  2 OLDCO {10.00 USD}
  Equity:Opening
2025-01-02 * "merger"
  Assets:Broker:Securities  -2 OLDCO {10.00 USD, 2024-01-02}
  Assets:Broker:Securities  1 NEWCO {20.00 USD, 2024-01-02}
2025-02-02 * "buy"
  Assets:Broker:Securities  1 VOO {30.00 USD}
  Equity:Opening
"""
INCLUDED = """\
plugin "beancount.plugins.nounused"
2020-01-01 open Assets:Never
"""


def test_what_the_layouts_read_takes_from_a_real_load(tmp_path: Path) -> None:
    books = tmp_path / "source"
    books.mkdir()
    (books / "main.beancount").write_text(MAIN, encoding="utf-8")
    (books / "more.beancount").write_text(INCLUDED, encoding="utf-8")
    securities = "Assets:Broker:Securities"

    def choose(facts: HoldingsFacts) -> tuple[list[str], list[str]]:
        return [securities], [securities]

    with publishing(books, "main.beancount", tmp_path) as path:
        reader = Reader(path)
        read = reader.layouts(date(2025, 1, 2), choose)
        assert not isinstance(read, MirrorUnavailable), read
        errors = reader.ledger_errors(10)
        assert not isinstance(errors, MirrorUnavailable), errors
    assert [(p.name, p.config) for p in read.plugins] == [
        ("beancount.plugins.onecommodity", "Assets:Elsewhere:.*"),
        ("beancount.plugins.implicit_prices", None),
    ]
    # the included file's `nounused` did not run: `Assets:Never` is unused and no error says so
    assert errors.total == 0
    cash = next(a for a in read.facts.accounts if a.name == "Assets:Broker:Cash")
    assert (cash.currencies, cash.held) == (("USD",), ())
    assert read.exchanges == ((securities, "OLDCO", "NEWCO"),)
    assert {p.commodity for p in read.postings} == {"OLDCO", "NEWCO"}  # the day cut leaves out VOO's purchase
