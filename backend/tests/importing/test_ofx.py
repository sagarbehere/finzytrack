"""The OFX/QFX reader (A-import slice I3, S0304): statements, lines, signs, dates, currencies and the closing balance,
read from invented files (`tests/importing/ofx_files.py`)."""

from __future__ import annotations

import io
import logging
from collections.abc import Callable
from datetime import date, time
from decimal import Decimal
from pathlib import Path

import pytest

from app.importing.adapters.ofx import TEXT_LIMIT, ClosingBalance, OfxFile, OfxStatement, read_ofx
from app.importing.core.buckets import Line, Rejected, RowOutcome, UnreadableFile, tally
from tests.importing.ofx_files import bank, card, ledgerbal, trn, v1, v2

pytestmark = [pytest.mark.cap("CAP-IMP-OFX"), pytest.mark.closes("L4.M4")]

BOTH = pytest.mark.parametrize("make", [v1, v2], ids=["sgml", "xml"])


def read(data: bytes, *, flip: bool = False) -> OfxFile:
    return read_ofx(io.BytesIO(data), flip=flip)


def only(data: bytes, *, flip: bool = False) -> OfxStatement:
    statements = read(data, flip=flip).statements
    assert len(statements) == 1
    return statements[0]


def lines(statement: OfxStatement) -> list[Line]:
    return [o for o in statement.outcomes if isinstance(o, Line)]


def rejected(statement: OfxStatement) -> list[Rejected]:
    return [o for o in statement.outcomes if isinstance(o, Rejected)]


def one(statement: OfxStatement) -> RowOutcome:
    assert len(statement.outcomes) == 1
    return statement.outcomes[0]


def refusal(data: bytes) -> str:
    with pytest.raises(UnreadableFile) as caught:
        read(data)
    return caught.value.message


# --- lines ------------------------------------------------------------------------------------------------------


@BOTH
def test_a_bank_statement_reads_its_lines(make: Callable[..., bytes]) -> None:
    payroll = trn("2400.00", "PAYROLL INVENTED CO", "20260305", "F-0305-1", memo="MARCH", kind="CREDIT")
    s = only(make(bank(trn(), payroll)))
    first, second = lines(s)
    assert (first.row, first.date) == (1, date(2026, 3, 4))
    assert (first.amount, first.statement_amount) == (Decimal("-12.50"), Decimal("-12.50"))
    assert (first.payee.text, first.narration.text, first.memo.text) == ("CORNER BAKERY", "", "")
    assert first.reference is not None
    assert first.reference.text == "F-0304-1"
    assert first.balance is None
    assert (second.row, second.amount, second.memo.text) == (2, Decimal("2400.00"), "MARCH")
    assert s.currency == "EUR"
    assert s.account.card is False
    assert s.account.account_id is not None
    assert s.account.account_id.text == "CHK-0042"
    assert s.account.bank_id is not None
    assert s.account.bank_id.text == "BANK-01"
    assert (s.start, s.end) == (date(2026, 3, 1), date(2026, 3, 16))
    assert tally(s.outcomes).lines == 2


def test_the_written_scale_is_kept() -> None:
    amounts = [o.amount for o in lines(only(v1(bank(trn("-5"), trn("-5.5"), trn("-5.50"), trn("+7.25"), trn(".75")))))]
    assert [str(a) for a in amounts] == ["-5", "-5.5", "-5.50", "7.25", "0.75"]
    kwd = only(v1(bank(trn("-5.500"), curdef="KWD", balance=ledgerbal("1.000"))))
    assert [str(o.amount) for o in lines(kwd)] == ["-5.500"]


def test_a_comma_is_a_decimal_mark_as_ofx_says() -> None:
    s = only(v1(bank(trn("-12,50"), trn("1,23"), balance=ledgerbal("1234,50"))))
    assert [str(o.amount) for o in lines(s)] == ["-12.50", "1.23"]


def test_a_zero_is_never_negative() -> None:
    (line,) = lines(only(v1(bank(trn("-0.00"))), flip=True))
    assert str(line.amount) == "0.00"
    assert not line.amount.is_signed()
    (line,) = lines(only(v1(bank(trn("0.00"))), flip=True))
    assert str(line.amount) == "0.00"
    assert not line.amount.is_signed()


@pytest.mark.parametrize(
    "text",
    [
        "1,234.56",
        "1.234,56",
        "1 234",
        "NaN",
        "Infinity",
        "1E+3",
        "1e3",
        "1_000",
        "--5",
        "5-",
        "(5.00)",
        "$5.00",
        "5.00 EUR",
        "",
        "1" * 33,
        "١٢",
        "0x10",
        "5..0",
        "5,",
        "5.",
    ],
)
def test_an_amount_ofx_does_not_allow_is_listed(text: str) -> None:
    outcome = one(only(v1(bank(trn(text)), charset="NONE")))
    assert isinstance(outcome, Rejected)
    assert outcome.why in {"amount_empty", "ofx_amount"}
    assert text == "" or text not in outcome.message


def test_a_32_character_amount_reads() -> None:
    text = "-" + "1" * 28 + ".00"
    assert len(text) == 32
    (line,) = lines(only(v1(bank(trn(text)))))
    assert line.amount == Decimal(text)


def test_the_flip_turns_the_amount_and_keeps_the_files_sign() -> None:
    (line,) = lines(only(v1(cards=card(trn("42.50", "BOOKSHOP"))), flip=True))
    assert (line.amount, line.statement_amount) == (Decimal("-42.50"), Decimal("42.50"))


def test_the_date_is_the_civil_date_the_file_writes() -> None:
    posted = [
        "20260304",
        "20260304" + "220000",
        "20260304" + "220000[-5:EST]",
        "20260304" + "013000.000[+9:JST]",
        "20260304" + "120000[0]",
    ]
    got = [o.date for o in lines(only(v1(bank(*(trn(posted=p) for p in posted)))))]
    assert got == [date(2026, 3, 4)] * len(posted)


@pytest.mark.parametrize(
    ("posted", "why"),
    [
        ("2026-03-04", "ofx_date"),
        ("202603", "ofx_date"),
        ("20261304", "ofx_date"),
        ("20260230", "date_no_such_day"),
        ("04032026", "ofx_date"),
        ("20260304 12:00", "ofx_date"),
    ],
)
def test_a_date_ofx_does_not_allow_is_listed(posted: str, why: str) -> None:
    outcome = one(only(v1(bank(trn(posted=posted)))))
    assert isinstance(outcome, Rejected)
    assert outcome.why == why


def test_a_transaction_without_an_amount_or_a_date_is_listed() -> None:
    no_amount = "<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20260304<FITID>A<NAME>N</STMTTRN>"
    no_date = "<STMTTRN><TRNTYPE>DEBIT<TRNAMT>-1.00<FITID>B<NAME>N</STMTTRN>"
    a, b = only(v1(bank(no_amount, no_date))).outcomes
    assert isinstance(a, Rejected)
    assert a.why == "amount_empty"
    assert isinstance(b, Rejected)
    assert b.why == "date_empty"


def test_payee_memo_and_reference_follow_v03() -> None:
    payee = trn(name=None, extra="<PAYEE><NAME>LANDLORD INVENTED<ADDR1>1 MAIN ST<CITY>X<STATE>Y<POSTALCODE>1</PAYEE>")
    check = trn(name=None, fitid=None, extra="<CHECKNUM>0101")
    a, b = lines(only(v1(bank(payee, check))))
    assert (a.payee.text, a.memo.text) == ("LANDLORD INVENTED", "")
    assert (b.payee.text, b.memo.text, b.reference) == ("", "0101", None)


def _named(text: str) -> str:
    return trn(name=text)


def _memo(text: str) -> str:
    return trn(memo=text)


def _fitid(text: str) -> str:
    return trn(fitid=text)


def _payee_name(text: str) -> str:
    return trn(name=None, extra=f"<PAYEE><NAME>{text}<ADDR1>1 MAIN ST</PAYEE>")


def _checknum(text: str) -> str:
    return trn(name=None, fitid=None, extra=f"<CHECKNUM>{text}")


@pytest.mark.parametrize(
    ("field", "column"),
    [(_named, 5), (_memo, 6), (_fitid, 4), (_payee_name, 5), (_checknum, 4)],
    ids=["name", "memo", "fitid", "payee-name", "checknum"],
)
def test_a_text_field_longer_than_its_bound_is_listed_never_cut(field: Callable[[str], str], column: int) -> None:
    """S1500 security red team RS-3: a payee, memo or reference over `TEXT_LIMIT` characters (four times OFX's own
    longest text field, 255) is listed (`ofx_field_long`), so no text is cut and no answer carries megabytes of it."""
    assert TEXT_LIMIT == 1024
    (line,) = lines(only(v1(bank(field("N" * TEXT_LIMIT)))))  # at the bound: read whole
    assert "N" * TEXT_LIMIT in (line.payee.text, line.memo.text, line.reference.text if line.reference else "")
    outcome = one(only(v1(bank(field("N" * (TEXT_LIMIT + 1))))))
    assert isinstance(outcome, Rejected)
    assert (outcome.why, outcome.column) == ("ofx_field_long", column)
    assert "N" not in outcome.message


def test_entities_are_unescaped_as_ofxtools_does() -> None:
    (line,) = lines(only(v1(bank(trn(name="A&amp;B &lt;C&gt; D&nbsp;E &#65;")))))
    assert line.payee.text == "A&B <C> D E &#65;"


def test_an_empty_data_element_is_empty() -> None:
    sgml = "<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20260304<TRNAMT>-1.00<FITID>A<NAME>N<MEMO>\r\n</STMTTRN>"
    (line,) = lines(only(v1(bank(sgml))))
    assert line.memo.text == ""
    (line,) = lines(only(v2(bank(trn(extra="<MEMO></MEMO>")))))
    assert line.memo.text == ""


def test_a_correction_is_listed() -> None:
    outcome = one(only(v1(bank(trn(extra="<CORRECTFITID>F-0301-1<CORRECTACTION>DELETE")))))
    assert isinstance(outcome, Rejected)
    assert outcome.why == "ofx_correction"


def test_an_unknown_field_is_listed_never_dropped() -> None:
    outcome = one(only(v1(bank(trn(extra="<INTU.XXX>1")))))
    assert isinstance(outcome, Rejected)
    assert outcome.why == "ofx_unknown_field"
    outcome = one(only(v1(bank(trn(extra="<FOO><CURSYM>USD</FOO>")))))
    assert isinstance(outcome, Rejected)
    assert outcome.why == "ofx_unknown_field"


def test_a_field_stated_twice_is_listed() -> None:
    twice = "<CURRENCY><CURRATE>1<CURSYM>EUR</CURRENCY>" * 2
    for extra in ("<TRNAMT>-1.00", "<DTPOSTED>20260305", "<NAME>OTHER", twice):
        outcome = one(only(v1(bank(trn(extra=extra)))))
        assert isinstance(outcome, Rejected), extra
        assert outcome.why == "ofx_repeated_field", extra


def test_both_currency_aggregates_are_listed() -> None:
    both = "<CURRENCY><CURRATE>1<CURSYM>EUR</CURRENCY><ORIGCURRENCY><CURRATE>0.9<CURSYM>USD</ORIGCURRENCY>"
    outcome = one(only(v1(bank(trn(extra=both)))))
    assert isinstance(outcome, Rejected)
    assert outcome.why == "ofx_currency"


def test_an_aggregate_field_written_as_a_value_is_listed() -> None:
    outcome = one(only(v1(bank(trn(name=None, extra="<PAYEE>LANDLORD INVENTED")))))
    assert isinstance(outcome, Rejected)
    assert outcome.why == "ofx_field"


def test_a_transaction_written_as_a_value_is_listed() -> None:
    outcome = one(only(v1(bank("<STMTTRN>X</STMTTRN>"))))
    assert isinstance(outcome, Rejected)
    assert outcome.why == "amount_empty"


def test_a_date_with_anything_after_it_is_listed() -> None:
    outcome = one(only(v1(bank(trn(posted="<![CDATA[20260304\n]]>")))))
    assert isinstance(outcome, Rejected)
    assert outcome.why == "ofx_date"


def test_a_listed_lines_text_is_kept_for_the_window_and_its_reason_quotes_none_of_it() -> None:
    """Verifier R3-4 (i): the window shows a listed line as the file has it; the reason an agent gets quotes none."""
    outcome = one(only(v1(bank(trn("NaN", "SECRET SHOP", memo="SECRET MEMO")))))
    assert isinstance(outcome, Rejected)
    assert "<NAME>SECRET SHOP" in outcome.raw_line.text
    assert "<TRNAMT>NaN" in outcome.raw_line.text
    assert "SECRET" not in outcome.message
    assert "NaN" not in outcome.message


def test_a_leap_second_as_of_is_read() -> None:  # @regression-guard (verifier R3-4 ii)
    closing = only(v1(bank(balance=ledgerbal("1.00", "20261231" + "235960")))).closing
    assert isinstance(closing, ClosingBalance)
    assert closing.stated_time == time(23, 59, 59)


def test_two_currency_symbols_are_listed() -> None:  # @regression-guard (kills mutant M8 (verifier F5))
    outcome = one(only(v1(bank(trn(extra="<CURRENCY><CURRATE>1<CURSYM>EUR<CURSYM>USD</CURRENCY>")))))
    assert isinstance(outcome, Rejected)
    assert outcome.why == "ofx_currency"


def test_a_corrected_id_alone_is_a_correction() -> None:  # @regression-guard (kills M34 (verifier F5))
    outcome = one(only(v1(bank(trn(extra="<CORRECTFITID>F-0301-1")))))
    assert isinstance(outcome, Rejected)
    assert outcome.why == "ofx_correction"


def test_a_payee_name_stated_twice_is_listed() -> None:
    outcome = one(
        only(v1(bank(trn(name=None, extra="<PAYEE><NAME>A<NAME>B<ADDR1>X<CITY>Y<STATE>Z<POSTALCODE>1</PAYEE>"))))
    )
    assert isinstance(outcome, Rejected)
    assert outcome.why == "ofx_repeated_field"


# --- amounts against their currency's minor unit, one decimal mark per file (red team F4, N1, N2; verifier R2-3) ------


@pytest.mark.parametrize(
    ("currency", "amount", "balance"),
    [
        ("EUR", "1,500", "1234,50"),
        ("EUR", "1.500", "1234.50"),
        ("USD", "2,500", "3210.00"),
        ("JPY", "-1,500", "1000"),
        ("JPY", "12.5", "1000"),
        ("INR", "1.234", "5.00"),
        ("EUR", "-12.505", "1234.50"),
    ],
)
def test_an_amount_with_more_decimals_than_its_currency_posts_is_listed(
    currency: str, amount: str, balance: str
) -> None:
    s = only(v1(bank(trn("-3"), trn(amount), curdef=currency, balance=ledgerbal(balance))))
    a, b = s.outcomes
    assert isinstance(a, Line)
    assert isinstance(b, Rejected)
    assert b.why == "ofx_minor_unit"


@pytest.mark.parametrize(
    ("currency", "amount", "balance", "read"),
    [
        ("KWD", "1.500", "2.000", "1.500"),
        ("JPY", "1500.00", "1000", "1500.00"),
        ("JPY", "-1500", "1000", "-1500"),
        ("EUR", "-12,50", "1234,50", "-12.50"),
        ("CLF", "1.2345", "1", "1.2345"),
        ("XYZ", "1,500", "1,000", "1.500"),
    ],
    ids=["kwd-three", "jpy-zeros", "jpy-whole", "eur-comma", "clf-four", "unknown-currency-unchecked"],
)
def test_an_amount_within_its_currencys_minor_unit_reads(currency: str, amount: str, balance: str, read: str) -> None:
    (line,) = lines(only(v1(bank(trn(amount), curdef=currency, balance=ledgerbal(balance)))))
    assert str(line.amount) == read


@pytest.mark.parametrize(
    ("amounts", "balance"),
    [(("-12.50", "-40.00", "2,500"), "3,210"), (("-1,500", "2,000"), "12,345"), (("-12.50",), "3.210")],
    ids=["us-thousands", "all-thousands", "balance-three-decimals"],
)
def test_a_balance_with_more_decimals_than_its_currency_posts_refuses_the_file(
    amounts: tuple[str, ...], balance: str
) -> None:
    assert "decimals" in refusal(v1(bank(*(trn(a) for a in amounts), balance=ledgerbal(balance))))


def test_every_thousands_amount_is_listed_when_there_is_no_balance() -> None:
    s = only(v1(bank(trn("-1,500"), trn("-2,250"), balance="")))
    assert [o.why for o in s.outcomes if isinstance(o, Rejected)] == ["ofx_minor_unit", "ofx_minor_unit"]


def test_one_decimal_mark_per_file() -> None:
    both = v1(bank(trn("-12.50")) + bank(trn("-12,50"), acct="SAV-0007", balance=ledgerbal("12")))
    assert "decimal mark" in refusal(both)
    assert "decimal mark" in refusal(v1(bank(trn("-12.50"), trn("-3,25"), balance="")))
    assert "decimal mark" in refusal(v1(bank(trn("-12.50"), balance=ledgerbal("1234,50"))))
    split = v1(bank(trn("-12.50")) + bank(trn("1,500"), acct="SAV-0007", balance=ledgerbal("12")))
    second = read(split).statements[1]
    assert [o.why for o in second.outcomes if isinstance(o, Rejected)] == ["ofx_minor_unit"]


# --- currencies (D10) --------------------------------------------------------------------------------------------


def test_a_transaction_in_another_currency_is_listed_with_d10s_reason() -> None:
    outcome = one(only(v1(bank(trn(extra="<CURRENCY><CURRATE>1.0821<CURSYM>USD</CURRENCY>")))))
    assert isinstance(outcome, Rejected)
    assert outcome.why == "foreign_currency"
    assert outcome.message == (
        "In USD, not in this account's EUR: foreign-currency lines come later (with email import). "
        "Add it by hand with ⌥N."
    )


def test_a_transaction_in_the_statements_currency_reads() -> None:
    (line,) = lines(only(v1(bank(trn(extra="<CURRENCY><CURRATE>1<CURSYM>EUR</CURRENCY>")))))
    assert line.amount == Decimal("-12.50")


def test_an_original_currency_reads_in_the_statements_currency() -> None:
    (line,) = lines(only(v1(bank(trn(extra="<ORIGCURRENCY><CURRATE>0.92<CURSYM>USD</ORIGCURRENCY>")))))
    assert line.amount == Decimal("-12.50")


@pytest.mark.parametrize(
    "currency",
    [
        "<CURRENCY><CURRATE>1<CURSYM>usd</CURRENCY>",
        "<CURRENCY><CURRATE>1</CURRENCY>",
        "<CURRENCY>USD",
        "<ORIGCURRENCY><CURSYM>EURO</ORIGCURRENCY>",
    ],
)
def test_a_currency_that_is_no_code_is_listed(currency: str) -> None:
    outcome = one(only(v1(bank(trn(extra=currency)))))
    assert isinstance(outcome, Rejected)
    assert outcome.why == "ofx_currency"


def test_a_statement_without_a_currency_refuses_the_file() -> None:
    """OFX requires CURDEF; without it no amount can be checked against its currency (verifier R3-1): no default."""
    assert "currency" in refusal(v1(bank(trn(), curdef=None)))
    assert "currency" in refusal(v1(bank(trn("-1,500"), trn("-2,250"), curdef=None, balance="")))


@pytest.mark.parametrize("curdef", ["eur", "EURO", "E1R", ""])
def test_a_statement_currency_that_is_no_code_refuses_the_file(curdef: str) -> None:
    refusal(v1(bank(trn(), curdef=curdef)))


# --- statements ---------------------------------------------------------------------------------------------------


@BOTH
def test_every_statement_of_a_file_is_read_in_order(make: Callable[..., bytes]) -> None:
    data = make(
        bank(trn(), acct="CHK-0042") + bank(trn("5.00"), curdef="USD", acct="SAV-0007"),
        card(trn("42.50", "BOOKSHOP")),
    )
    a, b, c = read(data).statements
    ids = [s.account.account_id.text for s in (a, b, c) if s.account.account_id]
    assert ids == ["CHK-0042", "SAV-0007", "CARD-0007"]
    assert [s.currency for s in (a, b, c)] == ["EUR", "USD", "EUR"]
    assert [s.account.card for s in (a, b, c)] == [False, False, True]
    assert [len(lines(s)) for s in (a, b, c)] == [1, 1, 1]


def test_a_statement_with_no_transactions_reads_empty() -> None:
    s = only(v1(bank()))
    assert s.outcomes == ()


# --- the closing balance (D16) -----------------------------------------------------------------------------------


def test_the_closing_balance_is_as_of_the_last_fully_closed_day() -> None:
    s = only(v1(bank(trn(), balance=ledgerbal("1234.50", "20260316" + "091200[-5:EST]"))))
    assert s.closing == ClosingBalance(
        amount=Decimal("1234.50"),
        statement_amount=Decimal("1234.50"),
        as_of=date(2026, 3, 15),
        stated=date(2026, 3, 16),
        stated_time=time(9, 12),
        day_lines=0,
        day_sum=Decimal(0),
        after_lines=0,
        after_sum=Decimal(0),
    )


def test_the_as_of_time_is_kept_as_the_file_writes_it() -> None:
    """Verifier R2-1: a date-only DTASOF (midnight in OFX's reading, or the bank's end of day) and one with a time are
    told apart, so the page can say which."""
    timed = only(v1(bank(balance=ledgerbal("1.00", "20260316" + "235959[-5:EST]")))).closing
    dated = only(v1(bank(balance=ledgerbal("1.00", "20260316")))).closing
    assert isinstance(timed, ClosingBalance)
    assert isinstance(dated, ClosingBalance)
    assert (timed.stated_time, dated.stated_time) == (time(23, 59, 59), None)
    assert timed != dated


def at(day: str, clock: str) -> str:
    """An OFX date written as a day and its time (two pieces, so no run of digits reads as an account number)."""
    return day + clock


@pytest.mark.parametrize(
    ("as_of", "end", "posted", "zones", "differ"),
    [
        # DTASOF states a zone, the line none (a date only): not proven one zone (verifier V3-3)
        (at("20260316", "091200[-5:EST]"), "20260317", "20260315", {"-05:00"}, True),
        # a time with no zone beside a zoned DTASOF: not proven either (V3-3)
        (at("20260316", "091200[-5:EST]"), "20260317", at("20260315", "220000"), {"-05:00"}, True),
        (
            at("20260316", "020000.000[+0:UTC]"),
            at("20260317", "000000[-5:EST]"),
            at("20260315", "220000.000[-5:EST]"),
            {"+00:00", "-05:00"},
            True,
        ),
        # one offset, named or not, `-0` included (V3-4: every date here is one OFX allows)
        (
            at("20260316", "020000[0:GMT]"),
            at("20260317", "000000[-0]"),
            at("20260315", "220000[+0]"),
            {"+00:00"},
            False,
        ),
        (
            at("20260316", "120000[5.45:NPT]"),
            "20260317",
            at("20260315", "120000[-3.30]"),
            {"+05:45", "-03:30"},
            True,
        ),
        ("20260316", "20260317", "20260315", set[str](), False),  # no zone anywhere: the file's own
        # the mirror (verifier V4-1): DTASOF states none, the line one
        (at("20260316", "000000"), "20260317", at("20260315", "220000[-5:EST]"), {"-05:00"}, True),
        ("20260316", "20260317", at("20260315", "220000[-5:EST]"), {"-05:00"}, True),
        # DTEND states none beside zoned DTASOF and lines: not every date states the zone (the owner's one rule, V4-1)
        (at("20260316", "091200[-5:EST]"), "20260317", at("20260315", "220000[-5:EST]"), {"-05:00"}, True),
        # every date in one zone: proven
        (
            at("20260316", "091200[-5:EST]"),
            at("20260317", "000000[-5:EST]"),
            at("20260315", "220000[-5:EST]"),
            {"-05:00"},
            False,
        ),
        (
            at("20260316", "091200[-5:EST]"),
            at("20260317", "000000[+0:UTC]"),
            at("20260315", "220000[-5:EST]"),
            {"-05:00", "+00:00"},
            True,
        ),  # DTEND's own zone
    ],
)
def test_the_zones_the_closings_dates_state_are_kept(
    as_of: str, end: str, posted: str, zones: set[str], differ: bool
) -> None:
    """S1500 finance red team RF-2, verifier V3-3 and V4-1: the offsets that DTASOF, DTEND and the lines' DTPOSTED
    state, and whether they fail to prove one zone; the owner's one rule (2026-12-16: "Only when they agree
    (Recommended)"): proven only when every date states the same zone or none states one (the dates themselves are
    never moved through UTC)."""
    s = only(v1(bank(trn(posted=posted), end=end, balance=ledgerbal("1.00", as_of))))
    assert (s.zones, s.zones_differ) == (frozenset(zones), differ)
    (line,) = lines(s)
    assert line.date == date(int(posted[:4]), int(posted[4:6]), int(posted[6:8]))


def test_a_statement_without_dtend_whose_zoned_dates_agree_proves_one_zone() -> None:
    # verifier V5-3: with no DTEND, DTASOF and the lines alone decide; they agree
    data = v1(
        bank(trn(posted=at("20260315", "220000[-5:EST]")), balance=ledgerbal("1.00", at("20260316", "091200[-5:EST]")))
    )
    data = data.replace(b"<DTEND>20260316", b"")
    s = only(data)
    assert s.end is None
    assert (s.zones, s.zones_differ) == (frozenset({"-05:00"}), False)


def test_every_lines_zone_counts() -> None:
    # V3-4: the second line's zone, not only the first's
    first, second = trn(posted=at("20260315", "100000[-5:EST]")), trn(posted=at("20260315", "110000[+0:UTC]"))
    end = at("20260317", "000000[-5:EST]")
    s = only(v1(bank(first, second, end=end, balance=ledgerbal("1.00", at("20260316", "091200[-5:EST]")))))
    assert (s.zones, s.zones_differ) == (frozenset({"-05:00", "+00:00"}), True)


def test_a_date_only_as_of_is_still_the_day_before() -> None:
    s = only(v1(bank(balance=ledgerbal("1.00", "20260316"))))
    assert isinstance(s.closing, ClosingBalance)
    assert s.closing.as_of == date(2026, 3, 15)


def test_the_closing_balance_takes_the_flip_and_keeps_the_files_sign() -> None:
    s = only(v1(cards=card(trn("42.50"), balance=ledgerbal("142.50", "20260316"))), flip=True)
    assert isinstance(s.closing, ClosingBalance)
    assert (s.closing.amount, s.closing.statement_amount) == (Decimal("-142.50"), Decimal("142.50"))


def test_lines_of_the_as_of_day_and_lines_after_it_are_counted_apart() -> None:
    """A ledger balance taken at DTASOF holds the lines of that day so far; a line dated after that day cannot be in
    it (red team F3)."""
    s = only(
        v1(
            bank(
                trn("-4.50", posted="20260316"),
                trn("-1.00", posted="20260315"),
                trn("-2.00", posted="20260317"),
                balance=ledgerbal("1000.00", "20260316" + "091200"),
            )
        ),
        flip=False,
    )
    assert isinstance(s.closing, ClosingBalance)
    assert (s.closing.day_lines, s.closing.day_sum) == (1, Decimal("-4.50"))
    assert (s.closing.after_lines, s.closing.after_sum) == (1, Decimal("-2.00"))


def test_a_listed_line_is_not_counted_and_the_counts_take_the_flip() -> None:
    s = only(
        v1(
            cards=card(
                trn("42.50", posted="20260316"), trn("NaN", posted="20260316"), balance=ledgerbal("142.50", "20260316")
            )
        ),
        flip=True,
    )
    assert isinstance(s.closing, ClosingBalance)
    assert (s.closing.day_lines, s.closing.day_sum) == (1, Decimal("-42.50"))


def test_an_as_of_on_the_first_day_there_is_is_unreadable() -> None:  # @regression-guard (kills M15 (verifier F5))
    closing = only(v1(bank(trn(), balance=ledgerbal("1.00", "00010101")))).closing
    assert closing is not None
    assert not isinstance(closing, ClosingBalance)
    assert closing.why == "ofx_date"


def test_no_closing_balance_is_none_and_an_unreadable_one_says_why() -> None:
    assert only(v1(bank(trn(), balance=""))).closing is None
    closing = only(v1(bank(trn(), balance=ledgerbal("1,234.50")))).closing
    assert closing is not None
    assert not isinstance(closing, ClosingBalance)
    assert closing.why == "ofx_amount"
    closing = only(v1(bank(trn(), balance=ledgerbal(as_of="2026-03-16")))).closing
    assert closing is not None
    assert not isinstance(closing, ClosingBalance)
    assert closing.why == "ofx_date"


# --- charsets ------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("charset", ["1252", "ISO-8859-1", "NONE"])
def test_the_charset_the_file_states_is_honoured(charset: str) -> None:
    (line,) = lines(only(v1(bank(trn(name="CAFÉ MÜNCHEN")), charset=charset)))
    assert line.payee.text == "CAFÉ MÜNCHEN"


def test_bytes_that_do_not_fit_the_stated_charset_refuse_the_file() -> None:
    message = refusal(v1(bank(trn(name="CAFÉ")), charset="NONE", codec="cp1252"))
    assert "CAF" not in message


@pytest.mark.parametrize("charset", ["8859-1", "UTF-16", "X", "UTF-8", "ISO-8859-15"])
def test_a_charset_ofxtools_does_not_know_refuses_the_file_naming_the_character_set(charset: str) -> None:
    assert "character set" in refusal(v1(bank(trn()), charset=charset, codec="ascii"))


def test_a_utf8_bom_before_an_ofx2_file_is_read() -> None:
    (line,) = lines(only(b"\xef\xbb\xbf" + v2(bank(trn()))))
    assert line.amount == Decimal("-12.50")


# --- the reader's manners ----------------------------------------------------------------------------------------


def test_two_reads_of_one_file_agree() -> None:
    data = io.BytesIO(v1(bank(trn(), trn("1.00"))))
    assert read_ofx(data) == read_ofx(data)


def test_nothing_of_the_file_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG):
        read(v1(bank(trn(name="LOGGED SHOP", memo="LOGGED MEMO"))))
        with pytest.raises(UnreadableFile):
            read(v1(bank(trn(name="LOGGED SHOP")), charset="NONE", codec="cp1252") + b"\xc9")
    assert not [r for r in caplog.records if "LOGGED" in r.getMessage()]


def test_importing_the_reader_opens_no_connection() -> None:  # @regression-guard (verifier F9, red team F8)
    """ofxtools' package `__init__` imports its network client (`ofxtools.Client`: urllib, http.client, ssl); the
    reader loads only its header and types modules, on first use, never the client (S1501), and a fresh interpreter
    importing the reader and loading those parts raises no socket or URL audit event."""
    import subprocess
    import sys

    code = (
        "import sys\n"
        "events = []\n"
        "sys.addaudithook(lambda e, a: events.append(e) if e.startswith(('socket.', 'urllib.')) else None)\n"
        "import app.importing.adapters.ofx\n"
        "from app.importing.adapters.ofxtools_parts import date_pattern, header_classes\n"
        "header_classes(), date_pattern()\n"  # the parts load on first use (S1501, verifier F3)
        "assert 'ofxtools.Client' not in sys.modules\n"
        "print(events)\n"
    )
    out = subprocess.run(  # noqa: S603 (fixed argv: this interpreter and a constant)
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert out.stdout.strip() == "[]"


def test_reading_opens_no_connection_and_no_file(monkeypatch: pytest.MonkeyPatch) -> None:
    """The reader never reaches the network, and opens no file of its own (ofxtools' client and `config` are not even
    loaded, S1501)."""
    import builtins
    import socket
    import urllib.request  # noqa: TID251 (refused below, never used)

    def refuse(*_: object, **__: object) -> object:
        """The reader reached outside the file it was given."""
        raise AssertionError(refuse.__doc__)

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(urllib.request, "urlopen", refuse)  # noqa: TID251 (the ban's own reason)
    monkeypatch.setattr(builtins, "open", refuse)
    (line,) = lines(only(v1(bank(trn()))))
    assert line.amount == Decimal("-12.50")


def test_the_app_imports_and_reads_ofx_with_no_home_folder(tmp_path: Path) -> None:
    """S1501 (the CI run on 22295f3f): ofxtools' package `__init__` imports its client, whose `config` asks for the home
    folder at import (`Path.home()`, which raises on Windows when `USERPROFILE` is not set). A fresh interpreter with
    no home folder (the variables removed, and `Path.home()` raising as Windows does) imports the whole app, reads an
    OFX file, and has loaded neither the client nor its config."""
    import os
    import subprocess
    import sys

    statement = tmp_path / "march.ofx"
    statement.write_bytes(v1(bank(trn())))
    code = (
        "import pathlib, sys\n"
        "def no_home(cls):\n"
        "    raise RuntimeError('Could not determine home directory.')\n"
        "pathlib.Path.home = classmethod(no_home)\n"
        "import app.main\n"
        "from app.importing.adapters.ofxtools_parts import date_pattern\n"
        "assert date_pattern().match('20260305')\n"  # either part may be the first one asked for
        "from app.importing.adapters.ofx import read_ofx\n"
        "with open(sys.argv[1], 'rb') as f:\n"
        "    (statement,) = read_ofx(f).statements\n"
        "assert 'ofxtools.Client' not in sys.modules, 'client'\n"
        "assert 'ofxtools.config' not in sys.modules, 'config'\n"
        "print(len(statement.outcomes))\n"
    )
    homeless = {k: v for k, v in os.environ.items() if k not in {"HOME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH"}}
    out = subprocess.run(  # noqa: S603 (fixed argv: this interpreter, a constant and a file of the test)
        [sys.executable, "-c", code, str(statement)], capture_output=True, text=True, env=homeless, check=False
    )
    assert (out.returncode, out.stdout.strip()) == (0, "1"), out.stderr
