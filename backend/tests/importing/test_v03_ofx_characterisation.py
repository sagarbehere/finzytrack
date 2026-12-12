"""@characterization: v0.3's OFX import against v0.4's OFX reader on the same files (A-import slice I3, S0304; inventory
V 2.2-2.10; F7).

`V03` is what v0.3 gave: `ofx-js` 0.2.0's `parse` (xml2js 0.6.2) with `useOfxParser.ts`'s `extractFileDetails`
and `ImportView.vue`'s `convertRawTransactionsToViewModels` (logic verbatim, TypeScript types removed) and
`utils/money.ts`'s `toMoney` (decimal.js 10.6.0), run under node 24.21 with the legacy worktree's modules (legacy HEAD
0b2f855d, read only) on the files below, decoded as the browser's `readAsText` does (UTF-8, whatever the file
states), 2026-12-12. v0.3 wrote amounts without their scale, so they are compared by value; it took dates from
DTPOSTED's first eight digits, as v0.4 does.

v0.4 gives the same date, amount, payee, memo and FITID for every line v0.3 read right. The differences, each a fix
named in A-import F7, D10 or the reader's docstring: v0.3 read only the first statement of a file
(`two-statements`); defaulted a missing CURDEF to USD (`no-curdef`); showed AVAILBAL (what may be spent) as the
balance when LEDGERBAL was missing (`availbal-only`; v0.4 shows none); made the period from the first and last
line's dates when DTSTART and DTEND were missing (`no-dtstart`; v0.4 states none: the lines do not say what the
statement covers); decoded every file as UTF-8, so a CHARSET 1252 file's `É` became U+FFFD (`charset-1252`); read a
line in another currency as the statement's (`foreign`); read `NaN` as an amount (`nan`); refused a file written
with a decimal comma (`comma`: decimal.js read neither `-12,50` nor `1234,50`); read a correction as a new line
(`correction`); showed a PAYEE aggregate as `[object Object]` (`payee-aggregate`); dropped the scale (`scale`: v0.4
lists `-5.500`, three decimals in EUR, by the minor-unit check); and had no sign flip (`card-positive`). Both refuse
a truncated file. Neither reads a lowercase tag's value (`<memo>`): v0.3 dropped it silently, v0.4 refuses the file.
"""

from __future__ import annotations

import io
from collections.abc import Callable
from decimal import Decimal

import pytest

from app.importing.adapters.ofx import ClosingBalance, OfxFile, read_ofx
from app.importing.core.buckets import Line, Rejected, UnreadableFile
from tests.importing.ofx_files import bank, card, ledgerbal, trn, v1, v2

pytestmark = [pytest.mark.cap("CAP-IMP-OFX")]

FILES: dict[str, Callable[[], bytes]] = {
    "bank-basic": lambda: v1(
        bank(
            trn(),
            trn("2400.00", "PAYROLL INVENTED CO", "20260305", "F-0305-1", memo="MARCH", kind="CREDIT"),
            trn("-80.00", None, "20260306", None, extra="<CHECKNUM>0101"),
        )
    ),
    "two-statements": lambda: v1(bank(trn()), card(trn("42.50", "BOOKSHOP"))),
    "card-positive": lambda: v1(
        cards=card(
            trn("42.50", "BOOKSHOP"),
            trn("-100.00", "PAYMENT THANK YOU"),
            balance=ledgerbal("142.50", "20260316"),
        )
    ),
    "no-curdef": lambda: v1(bank(trn(), curdef=None)),
    "charset-1252": lambda: v1(bank(trn(name="CAFÉ MÜNCHEN"))),
    "late-tz": lambda: v1(bank(trn(posted="20260304" + "220000[-5:EST]"))),
    "foreign": lambda: v1(bank(trn(extra="<CURRENCY><CURRATE>1.0821<CURSYM>USD</CURRENCY>"))),
    "comma": lambda: v1(bank(trn("-12,50"), balance=ledgerbal("1234,50"))),
    "availbal-only": lambda: v1(bank(trn(), balance="", extra="<AVAILBAL><BALAMT>1200.00<DTASOF>20260316</AVAILBAL>")),
    "no-dtstart": lambda: v1(
        bank(trn(posted="20260304"), trn("5.00", posted="20260309")).replace("<DTSTART>20260301<DTEND>20260316", "")
    ),
    "xml-v2": lambda: v2(bank(trn(), trn("5.00", "REFUND SHOP", memo="X"))),
    "nan": lambda: v1(bank(trn("NaN"))),
    "correction": lambda: v1(bank(trn(extra="<CORRECTFITID>F-0301-1<CORRECTACTION>DELETE"))),
    "lowercase-memo": lambda: v1(bank(trn(extra="<memo>LOWER"))),
    "payee-aggregate": lambda: v1(
        bank(
            trn(
                name=None,
                extra="<PAYEE><NAME>LANDLORD INVENTED<ADDR1>1 MAIN ST<CITY>X<STATE>Y<POSTALCODE>1</PAYEE>",
            )
        )
    ),
    "scale": lambda: v1(bank(trn("-5.500"), trn("+7.25"))),
    "truncated": lambda: v1(bank(trn(), trn("5.00")))[:-60],
}

# (date, amount, payee, memo, FITID) per line as v0.3 gave them; then its currency and balance; or its error.
type V03Line = tuple[str, str, str, str, str | None]
_BAKERY: V03Line = ("2026-03-04", "-12.5", "CORNER BAKERY", "", "F-0304-1")
V03: dict[str, tuple[str, str, list[V03Line]] | str] = {
    "bank-basic": (
        "EUR",
        "1234.5",
        [
            _BAKERY,
            ("2026-03-05", "2400", "PAYROLL INVENTED CO", "MARCH", "F-0305-1"),
            ("2026-03-06", "-80", "Unknown Payee", "0101", None),
        ],
    ),
    "two-statements": ("EUR", "1234.5", [_BAKERY]),
    "card-positive": (
        "EUR",
        "142.5",
        [
            ("2026-03-04", "42.5", "BOOKSHOP", "", "F-0304-1"),
            ("2026-03-04", "-100", "PAYMENT THANK YOU", "", "F-0304-1"),
        ],
    ),
    "no-curdef": ("USD", "1234.5", [_BAKERY]),
    "charset-1252": ("EUR", "1234.5", [("2026-03-04", "-12.5", "CAF� M�NCHEN", "", "F-0304-1")]),
    "late-tz": ("EUR", "1234.5", [_BAKERY]),
    "foreign": ("EUR", "1234.5", [_BAKERY]),
    "comma": "ERROR: [DecimalError] Invalid argument: 1234,50",
    "availbal-only": ("EUR", "1200", [_BAKERY]),
    "no-dtstart": ("EUR", "1234.5", [_BAKERY, ("2026-03-09", "5", "CORNER BAKERY", "", "F-0304-1")]),
    "xml-v2": ("EUR", "1234.5", [_BAKERY, ("2026-03-04", "5", "REFUND SHOP", "X", "F-0304-1")]),
    "nan": ("EUR", "1234.5", [("2026-03-04", "NaN", "CORNER BAKERY", "", "F-0304-1")]),
    "correction": ("EUR", "1234.5", [_BAKERY]),
    "lowercase-memo": ("EUR", "1234.5", [_BAKERY]),
    "payee-aggregate": ("EUR", "1234.5", [("2026-03-04", "-12.5", "[object Object]", "", "F-0304-1")]),
    "scale": (
        "EUR",
        "1234.5",
        [
            ("2026-03-04", "-5.5", "CORNER BAKERY", "", "F-0304-1"),
            ("2026-03-04", "7.25", "CORNER BAKERY", "", "F-0304-1"),
        ],
    ),
    "truncated": "ERROR: Unclosed root tag",
}

# Where v0.4 differs: the file's name, and what v0.4 does instead (module docstring).
DIFFERENT: dict[str, str] = {
    "two-statements": "reads both statements",
    "card-positive": "same amounts unflipped; the flip turns them (test_ofx)",
    "no-curdef": "no currency",
    "charset-1252": "reads É and Ü",
    "foreign": "lists the line (D10)",
    "comma": "reads -12.50",
    "nan": "lists the line",
    "correction": "lists the line",
    "lowercase-memo": "refuses the file",
    "payee-aggregate": "reads the PAYEE's NAME",
    "scale": "lists -5.500 (three decimals in EUR, which posts two) and reads +7.25",
    "availbal-only": "no closing balance: AVAILBAL (what may be spent) is not LEDGERBAL",
    "no-dtstart": "no period: v0.3 made it from the first and last line (2026-03-04 to 2026-03-09)",
    "truncated": "refuses the file",
}


def _read(name: str) -> OfxFile | None:
    try:
        return read_ofx(io.BytesIO(FILES[name]()))
    except UnreadableFile:
        return None


def _v04_lines(result: OfxFile) -> list[V03Line]:
    out: list[V03Line] = []
    for o in result.statements[0].outcomes:
        assert isinstance(o, Line)
        reference = o.reference.text if o.reference else None
        amount = format(o.amount.normalize(), "f")
        out.append((o.date.isoformat(), amount, o.payee.text or "Unknown Payee", o.memo.text, reference))
    return out


@pytest.mark.parametrize("name", sorted(set(FILES) - set(DIFFERENT)))
def test_v04_reads_what_v03_read_right(name: str) -> None:
    v03 = V03[name]
    assert not isinstance(v03, str)
    result = _read(name)
    assert result is not None
    assert len(result.statements) == 1
    currency, balance, lines = v03
    assert result.statements[0].currency == currency
    closing = result.statements[0].closing
    assert isinstance(closing, ClosingBalance)
    assert format(closing.statement_amount.normalize(), "f") == balance
    assert _v04_lines(result) == lines


def test_each_difference_is_as_listed() -> None:
    assert set(DIFFERENT) <= set(FILES)
    assert set(V03) == set(FILES)
    two = _read("two-statements")
    assert two is not None
    assert len(two.statements) == 2
    card_file = _read("card-positive")
    assert card_file is not None
    amounts = [o.amount for o in card_file.statements[0].outcomes if isinstance(o, Line)]
    assert amounts == [Decimal("42.50"), Decimal("-100.00")]
    no_curdef = _read("no-curdef")
    assert no_curdef is not None
    assert no_curdef.statements[0].currency is None
    for name, payee in (("charset-1252", "CAFÉ MÜNCHEN"), ("payee-aggregate", "LANDLORD INVENTED")):
        result = _read(name)
        assert result is not None
        assert [o.payee.text for o in result.statements[0].outcomes if isinstance(o, Line)] == [payee]
    for name, why in (("foreign", "foreign_currency"), ("nan", "ofx_amount"), ("correction", "ofx_correction")):
        result = _read(name)
        assert result is not None
        assert [o.why for o in result.statements[0].outcomes if isinstance(o, Rejected)] == [why]
    for name, amounts in (("comma", ["-12.50"]), ("scale", ["7.25"])):
        result = _read(name)
        assert result is not None
        assert [str(o.amount) for o in result.statements[0].outcomes if isinstance(o, Line)] == amounts
    availbal = _read("availbal-only")
    assert availbal is not None
    assert availbal.statements[0].closing is None
    no_period = _read("no-dtstart")
    assert no_period is not None
    assert (no_period.statements[0].start, no_period.statements[0].end) == (None, None)
    assert _read("lowercase-memo") is None
    assert _read("truncated") is None
