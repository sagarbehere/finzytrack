"""The import keys (`app.domain.match`; A-import B.2 "The import key", T19: the `v1` forms are frozen; ADR-0026).

Spec: an OFX line's element is `v1:ofx:<FITID>`, a reference outside `[A-Za-z0-9._/-]` (or empty) written as the first
32 hex digits of SHA-256 over its UTF-8 bytes; any other line's is `v1:h:` and the first 16 hex digits of SHA-256 over
`v1|<date>|<amount>|<currency>|<description>|<ordinal>`: the amount plain with no exponent and no trailing zeros, the
description NFKC, casefolded, whitespace runs one space, trimmed, the ordinal counting the same four values earlier in
the same source from 0. No account goes in. The vectors below are computed from that text with `hashlib`, not with the
module, and frozen: a change to any of them is a `v2` (INV-21).
"""

from __future__ import annotations

import hashlib
from datetime import date
from decimal import Decimal, localcontext

import pytest

from app.domain.match import (
    KeyRow,
    amount_text,
    description_text,
    element_kind,
    elements,
    h_element,
    legacy_elements,
    line_keys,
    ref_element,
)

pytestmark = [pytest.mark.cap("CAP-IMP-DEDUPE"), pytest.mark.inv("INV-21")]

D = date(2026, 3, 4)


@pytest.mark.parametrize(
    ("amount", "text"),
    [
        ("-12.50", "-12.5"),
        ("2400.00", "2400"),
        ("2400", "2400"),
        ("1E+3", "1000"),
        ("0.00", "0"),
        ("-0.00", "0"),
        ("0.0100", "0.01"),
        ("-1234567890.123456789000", "-1234567890.123456789"),
    ],
)
def test_the_amount_is_plain_digits_without_trailing_zeros_or_exponent(amount: str, text: str) -> None:
    assert amount_text(Decimal(amount)) == text


def test_the_amount_text_keeps_every_digit_whatever_the_threads_context() -> None:
    # V-6: past 28 significant digits the default context rounded, and a thread's own context changed frozen keys
    a, b = "-1234567890123456789012345678.01", "-1234567890123456789012345678.02"
    assert (amount_text(Decimal(a)), amount_text(Decimal(b))) == (a, b)
    with localcontext() as ctx:
        ctx.prec = 3
        assert amount_text(Decimal("-1234.50")) == "-1234.5"
        assert h_element(D, Decimal("-12.50"), "EUR", "x", 0) == h_element(D, Decimal("-12.5"), "EUR", "x", 0)
    with localcontext() as ctx:
        ctx.prec = 3
        low = h_element(D, Decimal("-1234.50"), "EUR", "x", 0)
    assert low == h_element(D, Decimal("-1234.5"), "EUR", "x", 0)


@pytest.mark.parametrize(
    ("raw", "text"),
    [
        ("  CORNER   Bakery ", "corner bakery"),
        ("CORNER\tBAKERY\n", "corner bakery"),
        (
            "CAF\N{LATIN CAPITAL LETTER E WITH ACUTE} \N{LATIN SMALL LIGATURE FFI}",
            "caf\N{LATIN SMALL LETTER E WITH ACUTE} ffi",
        ),
        ("STRA\N{LATIN SMALL LETTER SHARP S}E", "strasse"),
        ("\N{FULLWIDTH LATIN CAPITAL LETTER A}\N{NO-BREAK SPACE}B", "a b"),
        ("", ""),
    ],
)
def test_the_description_is_nfkc_casefolded_with_whitespace_runs_as_one_space(raw: str, text: str) -> None:
    assert description_text(raw) == text


@pytest.mark.parametrize(
    ("day", "amount", "description", "ordinal", "hex16"),
    [
        (D, "-12.50", "CORNER BAKERY", 0, "f08f5ef00f6d5026"),  # privacy-scan: allow secret-entropy (a key vector)
        (D, "-12.5", "  corner   bakery", 0, "f08f5ef00f6d5026"),  # privacy-scan: allow secret-entropy (a key vector)
        (D, "-12.50", "CORNER BAKERY", 1, "39c2b6578818a9dc"),  # privacy-scan: allow secret-entropy (a key vector)
        (
            date(2026, 3, 5),
            "2400.00",
            "Payroll ACME",
            0,
            "f9ce72e435dd3fc6",  # privacy-scan: allow secret-entropy
        ),
        (date(2026, 3, 6), "-0.00", "", 0, "258276cf0179d180"),  # privacy-scan: allow secret-entropy (a key vector)
        (
            D,
            "-3.00",
            "CAF\N{LATIN CAPITAL LETTER E WITH ACUTE} \N{LATIN SMALL LIGATURE FFI}",
            0,
            "6ad5139887403e38",  # privacy-scan: allow secret-entropy
        ),
        (
            D,
            "-3",
            "STRA\N{LATIN SMALL LETTER SHARP S}E",
            0,
            "a2dfda50b958bdb4",  # privacy-scan: allow secret-entropy
        ),
    ],
)
def test_the_h_element_is_frozen(day: date, amount: str, description: str, ordinal: int, hex16: str) -> None:
    assert h_element(day, Decimal(amount), "EUR", description, ordinal) == f"v1:h:{hex16}"


def test_the_h_element_is_the_specs_text_hashed() -> None:
    text = "v1|2026-03-04|-12.5|EUR|corner bakery|0"
    assert h_element(D, Decimal("-12.50"), "EUR", "Corner Bakery", 0) == (
        "v1:h:" + hashlib.sha256(text.encode()).hexdigest()[:16]
    )


@pytest.mark.parametrize(
    ("change", "value"),
    [("day", date(2026, 3, 5)), ("amount", Decimal("12.50")), ("currency", "USD"), ("description", "Bakery")],
)
def test_each_hashed_value_changes_the_key(change: str, value: object) -> None:
    base: dict[str, object] = {"day": D, "amount": Decimal("-12.50"), "currency": "EUR", "description": "Corner Bakery"}
    other = {**base, change: value}
    assert h_element(**base, ordinal=0) != h_element(**other, ordinal=0)  # pyright: ignore[reportArgumentType]


@pytest.mark.parametrize(
    ("ref", "element"),
    [
        ("F-1", "v1:ofx:F-1"),
        ("20260304.ABC_9/x", "v1:ofx:20260304.ABC_9/x"),
        ("F 1", "v1:ofx:89f125c95a00512d422fda9039b246c8"),
        ("\N{LATIN CAPITAL LETTER A WITH DIAERESIS}/1", "v1:ofx:a190b074c70ec22834325042041dd9d7"),
        ("", "v1:ofx:e3b0c44298fc1c149afbf4c8996fb924"),
        ("abc:def", "v1:ofx:" + hashlib.sha256(b"abc:def").hexdigest()[:32]),
        ("a~dup2", "v1:ofx:" + hashlib.sha256(b"a~dup2").hexdigest()[:32]),
    ],
)
def test_a_reference_is_kept_inside_its_characters_and_hashed_outside(ref: str, element: str) -> None:
    assert ref_element("ofx", ref) == element


def test_the_ordinal_counts_identical_rows_of_one_source_in_file_order() -> None:
    rows = [
        KeyRow(D, Decimal("-3.00"), "EUR", "COFFEE"),
        KeyRow(D, Decimal("-3.00"), "EUR", "coffee "),  # the same four values once normalised
        KeyRow(D, Decimal("-3.50"), "EUR", "COFFEE"),
        KeyRow(D, Decimal("-3"), "EUR", "Coffee"),
    ]
    keys = line_keys(rows)
    assert keys[0] == (h_element(D, Decimal("-3"), "EUR", "coffee", 0),)
    assert keys[1] == (h_element(D, Decimal("-3"), "EUR", "coffee", 1),)
    assert keys[2] == (h_element(D, Decimal("-3.5"), "EUR", "coffee", 0),)
    assert keys[3] == (h_element(D, Decimal("-3"), "EUR", "coffee", 2),)
    assert len({k[0] for k in keys}) == 4


def test_an_ofx_line_takes_its_id_and_counts_in_no_ordinal() -> None:
    rows = [
        KeyRow(D, Decimal("-3.00"), "EUR", "COFFEE", ofx="F-1"),
        KeyRow(D, Decimal("-3.00"), "EUR", "COFFEE"),
    ]
    assert line_keys(rows) == [("v1:ofx:F-1",), (h_element(D, Decimal("-3"), "EUR", "coffee", 0),)]


def test_an_id_a_file_repeats_is_numbered_so_each_line_has_its_own() -> None:
    # V-1: a bank that reuses a FITID inside one file: the first line keeps the id, the second is `~dup2`, the third
    # `~dup3` when nothing holds them (ADR-0026's suffix); another source counts again from the first
    hashed = "v1:ofx:" + hashlib.sha256(b"F 1").hexdigest()[:32]
    rows = [
        KeyRow(D, Decimal("-1.00"), "EUR", "A", ofx="X"),
        KeyRow(D, Decimal("-300.00"), "EUR", "B", ofx="X"),
        KeyRow(D, Decimal("-1.00"), "EUR", "C", ofx="F 1"),
        KeyRow(D, Decimal("-2.00"), "EUR", "D", ofx="X"),
        KeyRow(D, Decimal("-2.00"), "EUR", "E", ofx="F 1"),
    ]
    assert [k[0] for k in line_keys(rows)] == [
        "v1:ofx:X",
        "v1:ofx:X~dup2",
        hashed,
        "v1:ofx:X~dup3",
        hashed + "~dup2",
    ]
    assert [k[0] for k in line_keys(rows[1:2])] == ["v1:ofx:X"]


def test_a_dup_number_skips_what_the_ledger_or_the_import_holds() -> None:
    # R2-1 (ADR-0026 amendment of 2026-12-17, item 2): "n is the lowest number of 2 or more that no element with that
    # base holds in the ledger or in the import"; the first line keeps the plain id, whatever holds it
    rows = [KeyRow(D, Decimal("-3.00"), "EUR", "COFFEE", ofx="0") for _ in range(4)]
    held = frozenset({"v1:ofx:0", "v1:ofx:0~dup2", "v1:ofx:0~dup4", "v1:ofx:0~dup9", "v1:ofx:7~dup3"})
    assert [k[0] for k in line_keys(rows, held)] == ["v1:ofx:0", "v1:ofx:0~dup3", "v1:ofx:0~dup5", "v1:ofx:0~dup6"]
    hashed = "v1:ofx:" + hashlib.sha256(b"F 1").hexdigest()[:32]
    two = [KeyRow(D, Decimal("-1.00"), "EUR", "A", ofx="F 1"), KeyRow(D, Decimal("-1.00"), "EUR", "B", ofx="F 1")]
    assert [k[0] for k in line_keys(two, frozenset({hashed + "~dup2"}))] == [hashed, hashed + "~dup3"]


def test_a_bank_reference_follows_the_lines_own_element_never_first() -> None:
    rows = [KeyRow(D, Decimal("-500.00"), "INR", "RENT", references=(("upi", "REF-TEST-1"),))]
    assert line_keys(rows) == [(h_element(D, Decimal("-500"), "INR", "rent", 0), "v1:upi:REF-TEST-1")]


def test_no_account_goes_into_the_key() -> None:
    # L4.M8: KeyRow has no account at all; two rules reading one bank's file differently in other columns agree
    assert "account" not in KeyRow.__dataclass_fields__


def test_a_ledger_value_is_a_set_of_elements_compared_with_their_suffix() -> None:
    assert elements("v1:ofx:F-1  v1:upi:63\tv1:h:abc~dup2") == frozenset({"v1:ofx:F-1", "v1:upi:63", "v1:h:abc~dup2"})
    assert "v1:h:abc" not in elements("v1:h:abc~dup2")
    assert elements(None) == frozenset()
    assert elements(Decimal(5)) == frozenset()
    assert elements("") == frozenset()


@pytest.mark.parametrize(
    ("element", "kind"),
    [
        ("v1:ofx:F-1", "ofx"),
        ("v1:ofx:F-1~dup2", "ofx"),
        ("v2:h:abc", "h"),
        ("v1:cas:1234:INF:2026-03-04:purchase:1.5:100", "cas"),
        ("ofx:F-1", None),
        ("v1::x", None),
        ("vx:ofx:F-1", None),
        ("plain", None),
    ],
)
def test_an_elements_kind(element: str, kind: str | None) -> None:
    assert element_kind(element) == kind


@pytest.mark.parametrize(
    ("meta", "out"),
    [
        ({"ofx_id": "FIT-A003"}, ("v1:ofx:FIT-A003",)),
        ({"external_id": "FIT-A001", "external_id_type": "OFX"}, ("v1:ofx:FIT-A001",)),
        ({"external_id": "REF-TEST-1", "external_id_type": " upi "}, ("v1:upi:REF-TEST-1",)),
        ({"external_id": "x@example.com", "external_id_type": "EMAIL_MESSAGE_ID"}, ()),
        ({"external_id": "FIT-A001"}, ()),
        ({"external_id": 12345, "external_id_type": "OFX"}, ()),
        ({"content_hash": "f08f5ef00f6d5026"}, ()),  # backlog I5: the legacy content hash is never read
        ({}, ()),
    ],
)
def test_the_legacy_exact_keys_are_read_as_elements(meta: dict[str, object], out: tuple[str, ...]) -> None:
    assert legacy_elements(meta) == out
