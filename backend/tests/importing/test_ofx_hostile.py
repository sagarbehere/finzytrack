"""The OFX reader against hostile and damaged files (A-import slice I3, S0304; shared-layer §4.3, EP-13): each one is
refused with a named reason that quotes nothing of the file, or read right; never a transaction dropped, moved or
read from text the file did not put in its place. A structure-aware fuzz holds the buckets on mutated files.

ofxtools 1.0.1's own tokenizer skips what it does not match (lowercase tags, comments), accepts unclosed and
mismatched aggregates, merges two CDATA sections on one line and spends quadratic time on unclosed CDATA openers
(journal S0304, Characterisation); each test below pins the reader's check for one of those."""

from __future__ import annotations

import io
import re
import time

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app.importing.adapters.ofx import read_ofx
from app.importing.core.buckets import Line, Rejected, UnreadableFile, tally
from tests.importing.ofx_files import bank, body, card, header_v1, trn, v1, v2

pytestmark = [pytest.mark.cap("CAP-IMP-OFX")]

MARK = "ZQXMARK"


def refused(data: bytes) -> str:
    with pytest.raises(UnreadableFile) as caught:
        read_ofx(io.BytesIO(data))
    assert MARK not in caught.value.message
    return caught.value.message


def good() -> bytes:
    return v1(bank(trn(name=MARK), trn("5.00", MARK)))


# --- structure the tokenizer of ofxtools lets through ------------------------------------------------------------


def test_a_truncated_file_is_refused() -> None:
    data = good()
    cut = data.index(b"5.00")
    refused(data[:cut])


def test_a_missing_end_of_file_is_refused() -> None:
    data = good()
    refused(data[: data.rindex(b"</OFX>")])


def test_a_mismatched_end_tag_is_refused() -> None:
    refused(good().replace(b"</BANKTRANLIST>", b"</STMTTRN>", 1))


def test_an_end_tag_with_nothing_open_is_refused() -> None:
    refused(good() + b"</OFX>")


def test_two_roots_are_refused() -> None:
    refused(good() + body(bank(trn())).encode())


@pytest.mark.parametrize(
    "extra",
    [f"<!-- {MARK} -->", "<memo>" + MARK, "<Memo>x", f"</STMTTRN>{MARK}<STMTTRN>", "<?pi x?>", "<>", "< >x"],
)
def test_markup_an_ofx_file_does_not_hold_is_refused(extra: str) -> None:
    refused(v1(bank(trn(extra=extra))))


def test_a_doctype_is_refused_and_no_entity_is_ever_expanded() -> None:
    data = v2(bank(trn(name="&big;")))
    head, rest = data.split(b"<OFX>", 1)
    refused(head + b'<!DOCTYPE OFX [<!ENTITY big "' + MARK.encode() * 1000 + b'">]>' + b"<OFX>" + rest)
    (line,) = read_ofx(io.BytesIO(data)).statements[0].outcomes
    assert isinstance(line, Line)
    assert line.payee.text == "&big;"


def test_an_aggregate_holding_text_is_refused() -> None:
    refused(v1(bank("<STMTTRN>" + MARK + trn()[len("<STMTTRN>") :])))


@pytest.mark.parametrize(
    "balance", ["<LEDGERBAL>1234.50</LEDGERBAL>", "<LEDGERBAL>1234.50<BALAMT>1<DTASOF>20260316</LEDGERBAL>"]
)
def test_a_part_written_as_a_value_is_refused(balance: str) -> None:
    refused(v1(bank(trn(), balance=balance)))


def test_a_transaction_outside_a_transaction_list_is_refused() -> None:
    hidden = v1(bank(trn())).replace(b"</SONRS>", trn(name=MARK).encode() + b"</SONRS>")
    refused(hidden)
    hidden = v1(bank(trn(), extra="<AVAILBAL><BALAMT>1<DTASOF>20260316" + trn() + "</AVAILBAL>"))
    refused(hidden)


# --- CDATA ---------------------------------------------------------------------------------------------------------


def test_cdata_is_read_as_its_text() -> None:
    (line,) = read_ofx(io.BytesIO(v2(bank(trn(name="<![CDATA[A<B & C]]>"))))).statements[0].outcomes
    assert isinstance(line, Line)
    assert line.payee.text == "A<B & C"


def test_two_cdata_on_one_line_never_swallow_what_lies_between() -> None:
    sgml = (
        "<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20260304<TRNAMT>-1.00<FITID>A<NAME><![CDATA[X]]>"
        "<CURRENCY><CURRATE>1<CURSYM>USD</CURRENCY><MEMO><![CDATA[Y]]></STMTTRN>"
    )
    (outcome,) = read_ofx(io.BytesIO(v1(bank(sgml)))).statements[0].outcomes
    assert isinstance(outcome, Rejected)
    assert outcome.why == "foreign_currency"


def test_cdata_across_lines_is_read() -> None:
    (line,) = read_ofx(io.BytesIO(v2(bank(trn(name="<![CDATA[A\r\nB]]>"))))).statements[0].outcomes
    assert isinstance(line, Line)
    assert line.payee.text == "A\r\nB"


@pytest.mark.parametrize("name", ["<![CDATA[A", "<![CDATA[A<![CDATA[B]]>", "<![CDATA[A]]>B"])
def test_an_unclosed_or_nested_cdata_is_refused(name: str) -> None:
    refused(v1(bank(trn(name=name))))


def test_unclosed_cdata_openers_cost_linear_time() -> None:
    """ofxtools' own tokenizer took 7.9 s on 176 KB of these (quadratic; Characterisation); this file is twice that."""
    data = header_v1().encode() + b"<OFX>" + b"<A><![CDATA[xxxxxxxxxx" * 16_000 + b"</OFX>"
    started = time.perf_counter()
    refused(data)
    assert time.perf_counter() - started < 5


def test_closed_cdata_on_one_long_line_costs_linear_time() -> None:
    many = "".join(trn(name="<![CDATA[N]]>", memo="<![CDATA[M]]>").rstrip() for _ in range(20_000))
    started = time.perf_counter()
    (statement,) = read_ofx(io.BytesIO(v1(bank(many)))).statements
    assert time.perf_counter() - started < 10
    assert tally(statement.outcomes).lines == 20_000


# --- what a reader of bank statements refuses first --------------------------------------------------------------


def test_an_investment_statement_is_refused() -> None:
    inv = (
        "<INVSTMTMSGSRSV1><INVSTMTTRNRS><TRNUID>1<STATUS><CODE>0<SEVERITY>INFO</STATUS>"
        "</INVSTMTTRNRS></INVSTMTMSGSRSV1>"
    )
    assert "investment" in refused(v1(bank(trn()), more=inv))


def test_pending_lines_are_refused() -> None:
    assert "pending" in refused(v1(bank(trn(), extra="<BANKTRANLISTP><DTASOF>20260316</BANKTRANLISTP>")))


def test_a_statement_the_bank_could_not_make_is_refused() -> None:
    failed = "<STMTTRNRS><TRNUID>1<STATUS><CODE>2000<SEVERITY>ERROR</STATUS></STMTTRNRS>"
    refused(v1(failed + bank(trn())))


def test_a_statement_part_stated_twice_is_refused() -> None:
    refused(v1(bank(trn(), extra="<CURDEF>USD")))
    refused(v1(bank(trn(), extra="<BANKTRANLIST></BANKTRANLIST>")))


@pytest.mark.parametrize("more", ["<SIGNUPMSGSRSV1></SIGNUPMSGSRSV1>", "<FOO>1"])
def test_another_message_set_is_refused(more: str) -> None:
    refused(v1(bank(trn()), more=more))


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"\n\n\n",
        b"Date,Amount\n2026-03-04,-12.50\n",
        b"PK\x03\x04" + b"\x00" * 64,
        b"\xff\xfe\x00<\x00O",
        header_v1().encode(),
        header_v1().encode() + b"<OFX></OFX>",
        b"<OFX></OFX>",
    ],
    ids=["empty", "blank", "csv", "zip", "utf16", "header-only", "no-statement", "no-header"],
)
def test_a_file_that_is_no_ofx_statement_is_refused(data: bytes) -> None:
    refused(data)


# --- size: no limit, bounded work ----------------------------------------------------------------------------------


def test_a_long_field_is_read_whole_and_a_listed_ones_text_is_bounded() -> None:
    long = "N" * 2_000_000
    a, b = read_ofx(io.BytesIO(v1(bank(trn(name=long), trn("NaN", name=long))))).statements[0].outcomes
    assert isinstance(a, Line)
    assert a.payee.text == long
    assert isinstance(b, Rejected)
    assert len(b.raw_line.text) <= 131_072 + 20


def test_deep_nesting_is_read_without_recursion() -> None:
    deep = "<X>" * 200_000 + "</X>" * 200_000
    data = v1(bank(trn())).replace(b"</SONRS>", deep.encode() + b"</SONRS>")
    (statement,) = read_ofx(io.BytesIO(data)).statements
    assert tally(statement.outcomes).lines == 1


# --- the fuzz ------------------------------------------------------------------------------------------------------

_TOKEN = re.compile(r"(<[^<>]*>)")
_RENAMES = ["<STMTTRN>", "</STMTTRN>", "<CURRENCY>", "<TRNAMT>", "<OFX>", "</OFX>"]
_AMOUNTS = st.sampled_from(["-12.50", "5", "0.00", "+1.5", "1,25", "NaN", "1E3", "", "1,234.00", "-0.00"])
_NAMES = st.text(st.characters(codec="cp1252", exclude_characters="<>&\r\n"), max_size=8)


@st.composite
def _files(draw: st.DrawFn) -> bytes:
    trns = [
        trn(draw(_AMOUNTS), draw(_NAMES), draw(st.sampled_from(["20260304", "20260230", "2026030"])), f"F-{n}")
        for n in range(draw(st.integers(0, 4)))
    ]
    text = body(bank(*trns), card(*trns[:2]))
    tokens = [t for t in _TOKEN.split(text) if t]
    for _ in range(draw(st.integers(0, 3))):
        if not tokens:
            break
        i = draw(st.integers(0, len(tokens) - 1))
        match draw(st.sampled_from(["drop", "double", "swap", "cut", "lower", "rename", "junk"])):
            case "drop":
                del tokens[i]
            case "double":
                tokens.insert(i, tokens[i])
            case "swap" if i + 1 < len(tokens):
                tokens[i], tokens[i + 1] = tokens[i + 1], tokens[i]
            case "cut":
                tokens = tokens[:i]
            case "lower":
                tokens[i] = tokens[i].lower()
            case "rename" if tokens[i].startswith("<"):
                tokens[i] = draw(st.sampled_from(_RENAMES))
            case _:
                tokens.insert(i, draw(st.sampled_from(["x", " ", "<![CDATA[", "]]>", "&amp;"])))
    return (header_v1() + "".join(tokens)).encode("cp1252")


@settings(max_examples=400, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(_files(), st.booleans())
def test_every_transaction_is_in_one_bucket_or_the_file_is_refused(data: bytes, flip: bool) -> None:
    try:
        result = read_ofx(io.BytesIO(data), flip=flip)
    except UnreadableFile:
        return
    outcomes = 0
    for statement in result.statements:
        buckets = tally(statement.outcomes)
        assert buckets.rows == buckets.lines + len(buckets.not_transactions) + len(buckets.rejected)
        outcomes += buckets.rows
        for outcome in statement.outcomes:
            if isinstance(outcome, Line):
                assert outcome.amount == (-outcome.statement_amount if flip else outcome.statement_amount)
    assert outcomes == re.sub(rb"<!\[CDATA\[.*?\]\]>", b"", data, flags=re.DOTALL).count(b"<STMTTRN>")
