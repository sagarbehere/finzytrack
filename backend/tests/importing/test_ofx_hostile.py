"""The OFX reader against hostile and damaged files (A-import slice I3, S0304; shared-layer §4.3, EP-13): each one is
refused with a named reason that quotes nothing of the file, or read right; never a transaction dropped, moved or
read from text the file did not put in its place. A structure-aware fuzz holds the buckets on mutated files.

ofxtools 1.0.1's own tokenizer skips what it does not match (lowercase tags, comments), accepts unclosed and
mismatched aggregates, merges two CDATA sections on one line and spends quadratic time on unclosed CDATA openers
(journal S0304, Characterisation); each test below pins the reader's check for one of those."""

from __future__ import annotations

import contextlib
import gc
import io
import re
import time
from collections.abc import Callable
from typing import override

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app.importing.adapters.ofx import HEAD, NOT_OFX, check_head, read_ofx
from app.importing.core.buckets import Line, Rejected, UnreadableFile, tally
from tests.importing.ofx_files import bank, body, card, header_v1, to_xml, trn, v1, v2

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


def _cost(read: Callable[[bytes], object], data: bytes) -> float:
    """Seconds per call of `read` on `data`: calls repeated until 0.1 s has passed, so even a small input's cost is
    measured, never cut off by a floor (verifier R2-2)."""
    calls, started = 0, time.perf_counter()
    while (elapsed := time.perf_counter() - started) < 0.1 or calls == 0:
        read(data)
        calls += 1
    return elapsed / calls


def _read(data: bytes) -> None:
    with contextlib.suppress(UnreadableFile):
        read_ofx(io.BytesIO(data))


_TAGS = re.compile(rb"<([^<>]{0,64})>([^<]*)")


def _reference(data: bytes) -> None:
    """A pass linear by construction and independent of the reader (verifier round 4, F1): every tag of `data` and
    the text after it, as a list of tuples, so it allocates per element as the reader's tree does."""
    [(match[1], match[2].strip()) for match in _TAGS.finditer(data)]


def _linear(make: Callable[[int], bytes], sizes: tuple[int, ...]) -> None:
    """For each size n, four times the input costs under eight times the time (linear gives about 4, quadratic 16):
    a ratio, never a fixed budget (owner, "no fixed time budgets"). The bound is widened by as much as a reference
    grew past four: a linear pass over the same bytes that shares no code with the reader (`_reference`), timed in
    the same moments, so load on the machine, and the memory a large input needs under parallel test workers, slow
    both alike, while a super-linear walk in the reader is still caught (relative hang detection; flakes at 1-minute
    loads of 19 and 51 and under eight workers, S0304 fix rounds 2 and 3; verifier round 4, F1); small and
    large are timed in turn, the best of three, and a failed comparison is measured again, up to six tries, failing
    only if every try fails. The first size is small enough that ofxtools' own super-linear patterns fail it in seconds
    (base `8250453e`); the last is large enough that the work, not the call, is what is timed.

    Every object alive before the measurement is frozen out of the garbage collector's reach for its length (S0338,
    BL-0521): late in a long test run a full collection walks everything the earlier tests left alive (about 165 ms
    each), and a large input's tree lives long enough to bring a full collection about every second call while a
    small one's mostly dies young, so the ratio rose to 9-11 with no change in the reader. The reader's own objects
    are still collected, so its cost is timed as in a fresh process."""
    gc.collect()
    gc.freeze()
    try:
        _measure(sizes, make)
    finally:
        gc.unfreeze()


def _measure(sizes: tuple[int, ...], make: Callable[[int], bytes]) -> None:
    for n in sizes:
        small_data, large_data = make(n), make(4 * n)
        tries: list[tuple[float, float]] = []
        for _ in range(6):
            costs = {key: float("inf") for key in ("small", "large", "ref_small", "ref_large")}
            for _ in range(3):
                costs["small"] = min(costs["small"], _cost(_read, small_data))
                costs["ref_small"] = min(costs["ref_small"], _cost(_reference, small_data))
                costs["large"] = min(costs["large"], _cost(_read, large_data))
                costs["ref_large"] = min(costs["ref_large"], _cost(_reference, large_data))
            ratio = costs["large"] / costs["small"]
            allowed = 8 * max(1.0, costs["ref_large"] / costs["ref_small"] / 4)
            tries.append((round(ratio, 2), round(allowed, 2)))
            if ratio < allowed:
                break
        else:
            pytest.fail(f"size {n}: four times the input cost more than the bound on every try (ratio, bound): {tries}")


_BIG = 1_000_000
_SHAPES: dict[str, tuple[Callable[[int], bytes], tuple[int, ...]]] = {
    # ofxtools' header patterns, which the reader no longer runs (verifier F1, red team F1 and F2): cubic, quadratic.
    "xml-declaration-spaces": (lambda n: b"<?xml" + b" " * n + b"!\n", (100, _BIG)),
    "leading-tabs": (lambda n: b"\t" * n + b"y\n", (20_000, _BIG)),
    "v1-header-spaces": (lambda n: b"OFXHEADER:100" + b" " * n + b"x\n", (10_000, _BIG)),
    "lt-spaces": (lambda n: b"<" + b" " * n + b"x", (20_000, _BIG)),
    "xml-attribute-spaces": (lambda n: b'<?xml version="1.0"' + b" " * n + b"\n", (200, _BIG)),
    "ofx-declaration-spaces": (lambda n: b'<?xml version="1.0"?><?OFX' + b" " * n + b"?>", (200, _BIG)),
    # the tokenizer (ofxtools' own took 7.9 s on 176 KB of unclosed CDATA openers, Characterisation)
    "cdata-openers": (lambda n: header_v1().encode() + b"<OFX>" + b"<A><![CDATA[xxxxxxxxxx" * n + b"</OFX>", (20_000,)),
    "cdata-closed": (
        lambda n: v1(bank("".join(trn(name="<![CDATA[N]]>", memo="<![CDATA[M]]>").rstrip() for _ in range(n)))),
        (2_000,),
    ),
    # the walk (verifier R2-2)
    "plain-statement-v1": (lambda n: v1(bank(*(trn() for _ in range(n)))), (2_000,)),
    "plain-statement-v2": (lambda n: v2(bank(*(trn() for _ in range(n)))), (2_000,)),
    "many-statements": (lambda n: v1(bank(trn()) * n), (500,)),
    "rejected-rows": (lambda n: v1(bank(*(trn("NaN") for _ in range(n)))), (2_000,)),
    "deep-nesting": (lambda n: v1(bank(trn())).replace(b"</SONRS>", b"<X>" * n + b"</X>" * n + b"</SONRS>"), (20_000,)),
    "unclosed-aggregates": (lambda n: v1(bank(trn())).replace(b"</SONRS>", b"<X>" * n + b"</SONRS>"), (20_000,)),
}


_QUARANTINED: dict[str, str] = {
    # PROCESS.md §9 and IMP-0120: a flake fault outside the slice's code is quarantined with its backlog row, until
    # the lane's batch slice fixes it before the date; the other shapes keep the linear-time guard.
    "unclosed-aggregates": (
        "quarantined until 2026-12-20, BL-0521: fails in full suite runs (ratio about 10-11 against a bound of about "
        "8, S0307, S0320, S0321), passes run alone"
    ),
}


@pytest.mark.parametrize(
    "shape",
    [
        pytest.param(name, marks=pytest.mark.skip(reason=_QUARANTINED[name])) if name in _QUARANTINED else name
        for name in sorted(_SHAPES)
    ],
)
def test_every_pass_costs_linear_time(shape: str) -> None:
    make, sizes = _SHAPES[shape]
    _linear(make, sizes)


# --- the head: a file that is not OFX is refused from its first bytes (S1500 security red team RS-1) ---------------


class _Counted(io.BytesIO):
    """A file that counts the bytes read from it."""

    taken = 0

    @override
    def read(self, size: int | None = -1, /) -> bytes:
        out = super().read(size)
        self.taken += len(out)
        return out


@pytest.mark.parametrize(
    "data",
    [b"\0" * (4 * HEAD), b"PK\x03\x04" + b"x" * (4 * HEAD), b" " * (4 * HEAD), b"\xef\xbb\xbf" * (2 * HEAD)],
    ids=["zeros", "zip", "spaces", "boms"],
)
def test_a_file_that_is_not_ofx_is_refused_from_its_head(data: bytes) -> None:
    f = _Counted(data)
    with pytest.raises(UnreadableFile) as caught:
        check_head(f)
    assert caught.value.message == NOT_OFX
    assert f.taken <= HEAD  # never the whole file


@pytest.mark.parametrize(
    "make", [lambda: v1(bank(trn())), lambda: v2(bank(trn())), lambda: b"\xef\xbb\xbf" * 3 + v2(bank(trn()))]
)
def test_an_ofx_files_head_passes(make: Callable[[], bytes]) -> None:
    f = _Counted(make())
    check_head(f)
    assert f.taken <= HEAD


@pytest.mark.parametrize(
    "data",
    [
        b'<?xml version="1.0"?><?OFX OFXHEADER="200" VERSION="\xa020"?><OFX></OFX>',  # verifier V3-1's probe
        b'<?xml version="\xff"?><?OFX OFXHEADER="200" VERSION="220"?><OFX></OFX>',
        b"<?xml version='1.0'?><?OFX OFXHEADER='200' VERSION='220' SECURITY='\xc3\xa9'?><OFX></OFX>",
    ],
    ids=["ofx-attribute", "xml-attribute", "single-quoted"],
)
def test_a_header_with_a_byte_that_is_not_ascii_is_refused_never_a_crash(data: bytes) -> None:
    """Verifier V3-1 (INV-09): a header value outside ASCII is a file that is not OFX, for the head check and the reader
    alike, never an exception of another kind."""
    with pytest.raises(UnreadableFile) as caught:
        check_head(io.BytesIO(data))
    assert caught.value.message == NOT_OFX
    assert refused(data) == NOT_OFX


def test_a_header_that_does_not_end_within_the_head_is_refused_by_the_reader_too() -> None:
    """The head is a format bound (`HEAD`, far above any real header's few hundred bytes): the reader refuses what the
    head check refuses, so the two never disagree."""
    data = v1(bank(trn()))
    header = len(header_v1().rstrip())  # up to its last value's end
    fits = b" " * (HEAD - header - 1) + data
    check_head(io.BytesIO(fits))
    (statement,) = read_ofx(io.BytesIO(fits)).statements
    assert tally(statement.outcomes).lines == 1
    late = b" " * (HEAD - header) + data  # its last value ends at the head's end: it may go on
    with pytest.raises(UnreadableFile):
        check_head(io.BytesIO(late))
    assert refused(late) == NOT_OFX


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


def test_a_long_field_is_listed_whole_and_a_listed_ones_text_is_bounded() -> None:
    # S1500 security red team RS-3: a payee past `TEXT_LIMIT` is listed (it was read whole before, S0304), never cut
    long = "N" * 2_000_000
    a, b = read_ofx(io.BytesIO(v1(bank(trn(name=long), trn("NaN", name=long))))).statements[0].outcomes
    assert isinstance(a, Rejected)
    assert a.why == "ofx_field_long"
    assert isinstance(b, Rejected)
    for listed in (a, b):
        assert len(listed.raw_line.text) <= 131_072 + 20


def test_deep_nesting_is_read_without_recursion() -> None:
    deep = "<X>" * 200_000 + "</X>" * 200_000
    data = v1(bank(trn())).replace(b"</SONRS>", deep.encode() + b"</SONRS>")
    (statement,) = read_ofx(io.BytesIO(data)).statements
    assert tally(statement.outcomes).lines == 1


# --- round 1: text before the header, status, envelope, known elements twice -------------------------------------


def test_a_statement_between_the_two_declarations_is_refused_never_dropped() -> None:
    hidden = to_xml(body(bank(trn("-1.00", "HIDDEN"), acct="CHK-0001")))
    seen = to_xml(body(bank(trn("-2.00", "SEEN"), acct="CHK-0002")))
    data = (
        '<?xml version="1.0" encoding="UTF-8"?>\r\n'
        + hidden
        + '<?OFX OFXHEADER="200" VERSION="220" SECURITY="NONE" OLDFILEUID="NONE" NEWFILEUID="NONE"?>\r\n'
        + seen
    ).encode()
    refused(data)


@pytest.mark.parametrize("before", [b"JUNK ", b"<!-- x -->", b"x\r\n"])
def test_text_before_the_header_is_refused(before: bytes) -> None:
    refused(before + v1(bank(trn())))
    data = v2(bank(trn()))
    cut = data.index(b"<?OFX")
    refused(data[:cut] + before + data[cut:])


@pytest.mark.parametrize(
    "declaration",
    [
        '<?OFX OFXHEADER="200" VERSION="220" SECURITY="NONE" OLDFILEUID="NONE" NEWFILEUID="NONE" FOO="1"?>',
        '<?OFX OFXHEADER="200" VERSION="220" VERSION="211" SECURITY="NONE"?>',
        '<?OFX OFXHEADER="200" SECURITY="NONE"?>',
        '<?OFX OFXHEADER="200" VERSION="999"?>',
    ],
    ids=["unknown-field", "field-twice", "no-version", "unknown-version"],
)
def test_an_ofx_declaration_ofxtools_would_not_take_is_refused(
    declaration: str,
) -> None:  # @regression-guard (pins the new header parse)
    data = v2(bank(trn()))
    start = data.index(b"<?OFX")
    end = data.index(b"?>", start) + 2
    refused(data[:start] + declaration.encode() + data[end:])


def test_blank_lines_before_the_header_are_read() -> None:  # @regression-guard (the new header parse keeps this)
    for data in (b"\r\n\r\n" + v1(bank(trn())), b"\n \n" + v2(bank(trn()))):
        assert read_ofx(io.BytesIO(data)).statements


@pytest.mark.parametrize("where", ["response", "signon"])
def test_a_status_of_error_refuses_the_file(where: str) -> None:
    data = v1(bank(trn()))
    if where == "response":
        data = data.replace(
            b"<TRNUID>1001<STATUS><CODE>0<SEVERITY>INFO", b"<TRNUID>1001<STATUS><CODE>2000<SEVERITY>ERROR"
        )
    else:
        data = data.replace(b"<SONRS><STATUS><CODE>0<SEVERITY>INFO", b"<SONRS><STATUS><CODE>15500<SEVERITY>ERROR")
    refused(data)


_ENVELOPE_FAULTS: list[Callable[[str], str]] = [
    lambda b: b.replace("<STMTRS>", "<FOO>1<STMTRS>"),
    lambda b: b.replace("</STMTRS>", "</STMTRS><STMTRS><CURDEF>EUR</STMTRS>"),
    lambda b: b.replace("<DTEND>", "<DTSTART>20260302<DTEND>"),
    lambda b: b.replace("<BANKACCTFROM>", "<CCACCTFROM><ACCTID>X</CCACCTFROM><BANKACCTFROM>"),
    lambda b: b.replace("<CURDEF>EUR", "<CURDEF>EUR<REWARDINFO><NAME>X</REWARDINFO>"),
    lambda b: b.replace("<ACCTID>CHK-0042", "<ACCTID>CHK-0042<ACCTID>CHK-0043"),
    lambda b: b.replace("<BANKID>BANK-01", "<BANKID>BANK-01<BANKID>BANK-02"),
    lambda b: b.replace("<BALAMT>1234.50", "<BALAMT>1234.50<BALAMT>999.00"),
    lambda b: b.replace("<DTASOF>", "<DTASOF>20260301<DTASOF>"),
    lambda b: re.sub(r"<BANKTRANLIST>.*</BANKTRANLIST>", "<BANKTRANLIST>x</BANKTRANLIST>", b, flags=re.S),
    lambda b: b.replace(
        "<BANKACCTFROM><BANKID>BANK-01<ACCTID>CHK-0042<ACCTTYPE>CHECKING</BANKACCTFROM>",
        "<BANKACCTFROM>x</BANKACCTFROM>",
    ),
]


@pytest.mark.parametrize(
    "mutate",
    _ENVELOPE_FAULTS,
    ids=[
        "unknown-in-response",
        "two-statements-in-one-response",
        "dtstart-twice",
        "card-account-in-bank",
        "card-part-in-bank",
        "acctid-twice",
        "bankid-twice",
        "balamt-twice",
        "dtasof-twice",
        "tranlist-as-value",
        "account-as-value",
    ],
)
def test_an_envelope_fault_refuses_the_file(mutate: Callable[[str], str]) -> None:
    """@regression-guard: the first five ids and the last two kill M28, M19, M12, M33, the part lists, M7 and M25
    (verifier F5); the four "twice" ids are verifier F4 and fail on 8250453e."""
    text = mutate(bank(trn()))
    assert text != bank(trn())
    refused(v1(text))


def test_a_bank_part_in_a_card_statement_is_refused() -> None:  # @regression-guard (kills M33 (verifier F5))
    refused(v1(cards=card(trn()).replace("<CURDEF>EUR", "<CURDEF>EUR<INTRATE>5")))
    refused(v1(cards=card(trn()).replace("<CCACCTFROM>", "<BANKACCTFROM><ACCTID>X</BANKACCTFROM><CCACCTFROM>")))


@pytest.mark.parametrize(
    "replace",
    [
        ("<CREDITCARDMSGSRSV1>\r\n", "<CREDITCARDMSGSRSV1>x</CREDITCARDMSGSRSV1><CREDITCARDMSGSRSV1>\r\n"),
    ],
    ids=["message-set-as-value"],
)
def test_a_part_holding_a_value_is_refused(
    replace: tuple[str, str],
) -> None:  # @regression-guard (kills M23 (verifier F5))
    data = v1(bank(trn()), card(trn()))
    assert replace[0].encode() in data
    refused(data.replace(replace[0].encode(), replace[1].encode(), 1))


def test_a_statement_holding_a_value_is_refused() -> None:  # @regression-guard (kills M27 (verifier F5))
    text = re.sub(r"<CCSTMTRS>.*</CCSTMTRS>", "<CCSTMTRS>x</CCSTMTRS>", card(trn()), flags=re.S)
    refused(v1(bank(trn()), text))


# --- round 2: header layouts, statuses, fields twice --------------------------------------------------------------


def _v2_head(xml: str, ofx: str) -> bytes:
    data = v2(bank(trn()))
    return (xml + "\r\n" + ofx).encode() + data[data.index(b"?>", data.index(b"<?OFX")) + 2 :]


@pytest.mark.parametrize(
    "data",
    [
        _v2_head(
            '<?xml version="1.0"\r\n encoding="UTF-8"?>', '<?OFX OFXHEADER="200"\r\n VERSION="220" SECURITY="NONE"?>'
        ),
        _v2_head('<?xml version = "1.0"?>', '<?OFX OFXHEADER = "200" VERSION = "220"?>'),
        _v2_head("<?xml version='1.0'?>", "<?OFX OFXHEADER='200' VERSION='220' SECURITY='NONE'?>"),
        b"\xef\xbb\xbf" * 2 + v2(bank(trn())),
        header_v1().replace("COMPRESSION:NONE\r\n", "").encode() + body(bank(trn())).encode(),
        header_v1().replace(":", ": ").encode() + body(bank(trn())).encode(),
    ],
    ids=["line-breaks", "spaces-around-equals", "single-quotes", "two-boms", "no-compression", "space-after-colon"],
)
def test_a_header_layout_ofxtools_read_is_read(data: bytes) -> None:  # @regression-guard for the last two (R2-5)
    (statement,) = read_ofx(io.BytesIO(data)).statements
    assert tally(statement.outcomes).lines == 1


def test_a_1x_value_on_the_line_after_its_name_is_refused() -> None:
    """OFX 1.x writes each header element as `NAME:value` on its own line (IR14 i)."""
    refused(header_v1().replace("OFXHEADER:", "OFXHEADER:\r\n").encode() + body(bank(trn())).encode())


@pytest.mark.parametrize("severity", ["error", "Error"])
def test_a_status_of_error_in_any_case_refuses_the_file(severity: str) -> None:
    refused(v1(bank(trn())).replace(b"<SEVERITY>INFO", b"<SEVERITY>" + severity.encode(), 1))


def test_a_second_sign_on_response_is_refused_saying_so() -> None:
    second = b"<SONRS><STATUS><CODE>0<SEVERITY>INFO</STATUS><DTSERVER>20260316<LANGUAGE>ENG</SONRS>"
    assert "sign-on" in refused(v1(bank(trn())).replace(b"</SIGNONMSGSRSV1>", second + b"</SIGNONMSGSRSV1>"))


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("<ACCTTYPE>CHECKING", "<ACCTTYPE>CHECKING<ACCTTYPE>SAVINGS"),
        ("<ACCTID>CHK-0042", "<ACCTID>CHK-0042<ACCTID>CHK-0043"),
        ("<BALAMT>1234.50", "<BALAMT>1234.50<BALAMT>999.00"),
        ("<CURDEF>EUR", "<CURDEF>EUR<CURDEF>EUR"),
    ],
    ids=["accttype", "acctid", "balamt", "curdef"],
)
def test_a_field_stated_twice_is_refused_saying_so(old: str, new: str) -> None:
    assert "twice" in refused(v1(bank(trn()).replace(old, new)))


# --- the fuzz ------------------------------------------------------------------------------------------------------

_TOKEN = re.compile(r"(<[^<>]*>)")
_V2_HEAD = (
    '<?xml version="1.0" encoding="UTF-8" standalone="no"?>\r\n'
    '<?OFX OFXHEADER="200" VERSION="220" SECURITY="NONE" OLDFILEUID="NONE" NEWFILEUID="NONE"?>\r\n'
)
_RENAMES = ["<STMTTRN>", "</STMTTRN>", "<CURRENCY>", "<TRNAMT>", "<OFX>", "</OFX>"]
_AMOUNTS = st.sampled_from(["-12.50", "5", "0.00", "+1.5", "1,25", "NaN", "1E3", "", "1,234.00", "-0.00"])
_NAMES = st.text(st.characters(codec="cp1252", exclude_characters="<>&\r\n"), max_size=8)


@st.composite
def _files(draw: st.DrawFn) -> bytes:
    trns = [
        trn(draw(_AMOUNTS), draw(_NAMES), draw(st.sampled_from(["20260304", "20260230", "2026030"])), f"F-{n}")
        for n in range(draw(st.integers(0, 4)))
    ]
    xml = draw(st.booleans())
    text = body(bank(*trns), card(*trns[:2]))
    head = _V2_HEAD if xml else header_v1()
    # the header's lines (or declarations) are tokens too (verifier F6), so the fuzz reaches the header parse
    tokens = [t for t in re.split(r"(\r\n|<[^<>]*>)", head) if t]
    tokens += [t for t in _TOKEN.split(to_xml(text) if xml else text) if t]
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
    return "".join(tokens).encode("utf-8" if xml else "cp1252")


@settings(max_examples=600, deadline=None, suppress_health_check=[HealthCheck.too_slow])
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
