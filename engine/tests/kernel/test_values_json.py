"""The mirror's JSON writes a number in plain notation (S1024, broad review A-8, R-35; owner, 2026-12-19: "Option 2"
of `design/inbox/answered/20261218-mirror-json-decimal-spelling.md`): `values.json_value` writes a Decimal through
`values.number`, the notation the number columns use, with the scale the number has. A text value keeps its text."""

from __future__ import annotations

import json
from decimal import Decimal

import pytest
from beancount.core.amount import Amount
from beancount.parser import parser

from ledger_engine.kernel import values

pytestmark = pytest.mark.inv("INV-06")


@pytest.mark.parametrize(
    ("number", "text"),
    [
        ("1E-8", "0.00000001"),
        ("0.00000001", "0.00000001"),
        ("-5E-9", "-0.000000005"),
        ("0E-8", "0.00000000"),
        ("1E+2", "100"),
        ("10.50", "10.50"),
        ("10", "10"),
        ("-0", "-0"),
    ],
)
def test_a_decimal_is_written_plain_with_its_scale(number: str, text: str) -> None:
    assert values.json_value(Decimal(number)) == text
    assert values.json_value(Decimal(number)) == values.number(Decimal(number))


def test_plain_inside_every_container_and_a_text_kept_as_written() -> None:
    tiny = Decimal("1E-8")
    assert values.json_value({"rate": tiny}) == {"rate": "0.00000001"}
    assert values.json_value([tiny, "x"]) == ["0.00000001", "x"]
    assert values.json_value(Amount(tiny, "BTC")) == ["0.00000001", "BTC"]
    assert values.json_value({tiny}) == ["0.00000001"]
    assert values.json_value({"t": {"BTC": Decimal("5E-9")}}) == {"t": {"BTC": "0.000000005"}}
    # A text is never read as a number: the user's `"5E-9"` stays as written (must-not-pass).
    assert values.json_value("5E-9") == "5E-9"
    assert values.json_value({"code": "1E-8"}) == {"code": "1E-8"}


def test_a_parsed_metadata_number_is_found_by_its_plain_text() -> None:
    """Beancount's parser gives `rate: 0.00000001` as a Decimal whose `str` is `1E-8`; the metadata JSON holds the
    plain text the user can search for, and the parser's `__tolerances__` too."""
    text = '2024-01-01 * "x"\n  rate: 0.00000001\n  Assets:A  0.00000001 BTC\n  Assets:B\n'
    entries, errors, _ = parser.parse_string(text, "/L/main.bean")
    assert errors == []
    meta = entries[0].meta
    assert str(meta["rate"]) == "1E-8"  # why the old spelling missed the search
    written = values.meta_json({**meta, "__tolerances__": {"BTC": Decimal("5E-9")}})
    assert written is not None
    assert json.loads(written)["rate"] == "0.00000001"
    assert '"rate": "0.00000001"' in written
    assert '"__tolerances__": {"BTC": "0.000000005"}' in written
