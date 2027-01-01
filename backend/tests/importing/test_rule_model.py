"""A tabular rule: v0.3's rule format read unchanged, with `sign`, `columns.balance` and `balance_sign` added
(`app.importing.rules.model`; A-import B.2 "Rules", D2; inventory V 3.10; CAP-IMP-RULES-TABULAR "typo warnings
first"; F7: no currency default).

Every shipped v0.3 rule reads (characterised from the seed files, `tests/importing/statements.py`); every value the
format does not allow is refused with its key; every key it does not know is a warning, not a refusal.
"""

from __future__ import annotations

from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.importing.rules import model
from app.importing.rules.model import Columns, DebitCredit, DrCrValues, RuleInvalid, RuleRead, Sign, read_rule
from tests.importing import sheets, statements

pytestmark = pytest.mark.cap("CAP-IMP-RULES-TABULAR")


def read(data: dict[str, Any]) -> RuleRead:
    result = read_rule(data)
    assert isinstance(result, RuleRead), result
    return result


def refused(data: dict[str, Any]) -> RuleInvalid:
    result = read_rule(data)
    assert isinstance(result, RuleInvalid), result
    return result


def with_(base: dict[str, Any], **changes: Any) -> dict[str, Any]:
    out = dict(base)
    for key, value in changes.items():
        if value is ...:
            out.pop(key, None)
        else:
            out[key] = value
    return out


MINIMAL: dict[str, Any] = {"name": "Minimal", "columns": {"date": 1, "amount": 2}}


@pytest.mark.parametrize("file", sorted(statements.SEED_RULES))
def test_every_shipped_v03_rule_reads_without_warnings(file: str) -> None:
    """@characterization: v0.3's shipped seed rules and template (legacy HEAD 0b2f855d) read in v0.4 unchanged."""
    result = read(statements.SEED_RULES[file])
    assert result.warnings == ()


def test_a_v03_rule_reads_key_for_key() -> None:
    rule = read(statements.AXIS_NRE_RULE).rule
    assert rule.name == "Axis Bank NRE Savings"
    assert (rule.separator, rule.encoding, rule.skip_start, rule.skip_end) == (",", "utf-8", 19, 20)
    assert rule.date_format.text == "%d-%m-%Y"
    assert rule.decimal_mark == "."
    assert rule.columns == Columns(
        date=1, amount=DebitCredit(debit=4, credit=5), payee=3, narration=None, memo=2, balance=6
    )
    assert (rule.default_account, rule.default_currency) == ("Assets:Liquid:Savings:AxisBank:NRE", "INR")
    assert (rule.sign, rule.balance_sign) == (Sign.AS_WRITTEN, Sign.AS_WRITTEN)


def test_the_defaults_are_v03s_except_the_currency() -> None:
    """V 3.10's defaults; F7 and L4.M3: a rule without a currency has none (v0.3 assumed USD)."""
    rule = read(MINIMAL).rule
    assert (rule.separator, rule.encoding, rule.skip_start, rule.skip_end) == (",", "utf-8", 0, 0)
    assert (rule.date_format.text, rule.decimal_mark) == ("%Y-%m-%d", ".")
    assert (rule.default_account, rule.default_currency) == (None, None)
    assert (rule.sign, rule.balance_sign) == (Sign.AS_WRITTEN, Sign.AS_WRITTEN)
    assert rule.columns.amount == 2


@pytest.mark.parametrize(
    ("changes", "sign"),
    [
        ({"negate_amounts": True}, Sign.FLIP),
        ({"negate_amounts": False}, Sign.AS_WRITTEN),
        ({"sign": "flip"}, Sign.FLIP),
        ({"sign": "as_written"}, Sign.AS_WRITTEN),
        ({"sign": "flip", "negate_amounts": True}, Sign.FLIP),
        ({"sign": "as_written", "negate_amounts": False}, Sign.AS_WRITTEN),
    ],
)
def test_sign_and_negate_amounts_are_one_switch(changes: dict[str, Any], sign: Sign) -> None:
    assert read(with_(MINIMAL, **changes)).rule.sign is sign


SPLIT_COLUMNS: dict[str, int] = {"date": 1, "amount_debit": 2, "amount_credit": 3}
INDICATOR_LAYOUT: dict[str, Any] = {
    "columns": {"date": 1, "amount": 2, "dr_cr": 3},
    "dr_cr_values": {"debit": "D", "credit": "C"},
}


@pytest.mark.parametrize(
    ("layout", "flip", "key"),
    [
        ({"columns": SPLIT_COLUMNS}, {"sign": "flip"}, "sign"),
        ({"columns": SPLIT_COLUMNS}, {"negate_amounts": True}, "negate_amounts"),
        ({"columns": SPLIT_COLUMNS}, {"sign": "flip", "negate_amounts": True}, "sign"),
        (INDICATOR_LAYOUT, {"sign": "flip"}, "sign"),
        (INDICATOR_LAYOUT, {"negate_amounts": True}, "negate_amounts"),
    ],
    ids=["split-sign", "split-negate", "split-both", "indicator-sign", "indicator-negate"],
)
def test_a_flip_is_refused_with_debit_and_credit_columns_or_an_indicator(
    layout: dict[str, Any], flip: dict[str, Any], key: str
) -> None:
    """Owner, 2026-12-13: "Rules should refuse split on flip ie Option B" (BL-0538, verifier V2-3): debit and credit
    columns, or a debit/credit column, already say which side each amount is on, so `sign: flip` (or v0.3's
    `negate_amounts: true`) with them is refused, naming the key that asks for the flip; never read silently."""
    bad = refused({"name": "r", **layout, **flip})
    assert bad.key == key
    assert "flip" in bad.why
    assert "debit" in bad.why


def test_a_migrated_v03_split_rule_with_negate_amounts_is_refused() -> None:
    """Owner, 2026-12-13 (Option B): a v0.3 rule with debit and credit columns and `negate_amounts: true` read every
    debit as money in (v0.3 negated after the split); v0.4 refuses it, loudly, until the user edits it."""
    bad = refused(with_(statements.AXIS_NRE_RULE, negate_amounts=True))
    assert bad.key == "negate_amounts"


@pytest.mark.parametrize(
    ("layout", "sign"),
    [
        ({"columns": SPLIT_COLUMNS}, {"sign": "as_written"}),
        ({"columns": SPLIT_COLUMNS}, {"negate_amounts": False}),
        (INDICATOR_LAYOUT, {"sign": "as_written", "negate_amounts": False}),
        ({"columns": {"date": 1, "amount": 2}}, {"sign": "flip"}),
        ({"columns": {"date": 1, "amount": 2}}, {"negate_amounts": True}),
    ],
    ids=["split-as-written", "split-no-negate", "indicator-as-written", "single-flip", "single-negate"],
)
def test_a_flip_on_one_amount_column_and_no_flip_on_the_others_read(
    layout: dict[str, Any], sign: dict[str, Any]
) -> None:
    """@regression-guard: the refusal is only of a flip with debit and credit columns or an indicator."""
    expected = Sign.FLIP if sign.get("sign") == "flip" or sign.get("negate_amounts") is True else Sign.AS_WRITTEN
    assert read({"name": "r", **layout, **sign}).rule.sign is expected


def test_the_balance_column_and_its_sign_are_read() -> None:
    rule = read(with_(MINIMAL, columns={"date": 1, "amount": 2, "balance": 4}, balance_sign="flip")).rule
    assert rule.columns.balance == 4
    assert rule.balance_sign is Sign.FLIP


@pytest.mark.parametrize(
    ("changes", "key"),
    [
        ({"name": ...}, "name"),
        ({"name": "  "}, "name"),
        ({"name": 3}, "name"),
        ({"separator": ";;"}, "separator"),
        ({"separator": ""}, "separator"),
        ({"separator": '"'}, "separator"),
        ({"separator": "\n"}, "separator"),
        ({"separator": 1}, "separator"),
        ({"column_count": 1}, "column_count"),
        ({"column_count": "5"}, "column_count"),
        ({"column_count": True}, "column_count"),
        ({"column_count": None}, "column_count"),
        ({"separator": "3"}, "separator"),
        ({"separator": ".", "decimal_separator": ","}, "separator"),
        ({"separator": "'"}, "separator"),
        ({"separator": " "}, "separator"),
        ({"separator": ",", "decimal_separator": ","}, "separator"),
        ({"separator": ".", "decimal_separator": "."}, "separator"),
        ({"encoding": "no-such-encoding"}, "encoding"),
        ({"encoding": "base64"}, "encoding"),
        ({"encoding": None}, "encoding"),
        ({"skip_lines_start": -1}, "skip_lines_start"),
        ({"skip_lines_start": "7"}, "skip_lines_start"),
        ({"skip_lines_start": True}, "skip_lines_start"),
        ({"skip_lines_start": 1.5}, "skip_lines_start"),
        ({"skip_lines_end": -2}, "skip_lines_end"),
        ({"date_format": "%d/%m"}, "date_format"),
        ({"date_format": "%Y-%m-%d %I"}, "date_format"),
        ({"date_format": 20260101}, "date_format"),
        ({"decimal_separator": ";"}, "decimal_separator"),
        ({"decimal_separator": ""}, "decimal_separator"),
        ({"negate_amounts": "yes"}, "negate_amounts"),
        ({"negate_amounts": 1}, "negate_amounts"),
        ({"sign": "negative"}, "sign"),
        ({"sign": "flip", "negate_amounts": False}, "sign"),
        ({"sign": "as_written", "negate_amounts": True}, "sign"),
        ({"balance_sign": "minus"}, "balance_sign"),
        ({"default_account": 12}, "default_account"),
        ({"default_account": ""}, "default_account"),
        ({"default_currency": ["USD"]}, "default_currency"),
        ({"columns": ...}, "columns"),
        ({"columns": [1, 2]}, "columns"),
        ({"columns": {"amount": 2}}, "columns.date"),
        ({"columns": {"date": 0, "amount": 2}}, "columns.date"),
        ({"columns": {"date": "1", "amount": 2}}, "columns.date"),
        ({"columns": {"date": True, "amount": 2}}, "columns.date"),
        ({"columns": {"date": 1}}, "columns.amount"),
        ({"columns": {"date": 1, "amount_debit": 2}}, "columns.amount"),
        ({"columns": {"date": 1, "amount_credit": 2}}, "columns.amount"),
        ({"columns": {"date": 1, "amount": 2, "amount_debit": 3, "amount_credit": 4}}, "columns.amount"),
        ({"columns": {"date": 1, "amount": 2, "amount_debit": 3}}, "columns.amount"),
        ({"columns": {"date": 1, "amount": 1}}, "columns"),
        ({"columns": {"date": 1, "amount": 2, "balance": 2}}, "columns"),
        ({"columns": {"date": 1, "amount_debit": 2, "amount_credit": 2}}, "columns"),
        ({"columns": {"date": 1, "amount": 2, "balance": -1}}, "columns.balance"),
        ({"columns": {"date": 1, "amount": 2, "payee": 0}}, "columns.payee"),
    ],
)
def test_a_value_the_format_does_not_allow_makes_the_rule_invalid_naming_the_key(
    changes: dict[str, Any], key: str
) -> None:
    assert refused(with_(MINIMAL, **changes)).key == key


def test_text_columns_may_share_a_column() -> None:
    """v0.3 allowed it (the payee and the narration from one description column)."""
    rule = read(with_(MINIMAL, columns={"date": 1, "amount": 2, "payee": 3, "narration": 3})).rule
    assert (rule.columns.payee, rule.columns.narration) == (3, 3)


def test_a_key_the_format_does_not_know_is_a_warning_and_the_rule_still_reads() -> None:
    """CAP-IMP-RULES-TABULAR: typo warnings first."""
    result = read(with_(MINIMAL, negate_amount=True, columns={"date": 1, "amount": 2, "payees": 3}))
    assert [w.key for w in result.warnings] == ["negate_amount", "columns.payees"]
    assert result.rule.sign is Sign.AS_WRITTEN  # the typo is not read
    assert result.rule.columns.payee is None


def test_balance_sign_without_a_balance_column_is_a_warning() -> None:
    result = read(with_(MINIMAL, balance_sign="flip"))
    assert [w.key for w in result.warnings] == ["balance_sign"]


def test_a_known_key_raises_no_warning() -> None:
    full = with_(
        MINIMAL,
        separator=";",
        encoding="latin-1",
        skip_lines_start=1,
        skip_lines_end=1,
        date_format="%d.%m.%Y",
        decimal_separator=",",
        default_account="Assets:Bank",
        default_currency="EUR",
        negate_amounts=True,
        sign="flip",
        balance_sign="flip",
        columns={"date": 1, "amount": 2, "payee": 3, "narration": 4, "memo": 5, "balance": 6},
    )
    result = read(full)
    assert result.warnings == ()
    assert result.rule.encoding == "iso8859-1"


def test_a_tab_separator_reads() -> None:
    """A tab is not written inside numbers, so it stays a separator (round 2, F-V2-04's rule)."""
    assert read(with_(MINIMAL, separator="\t")).rule.separator == "\t"


def test_the_column_count_is_the_rules_own_and_no_rule_states_it_by_default() -> None:
    """Round 4 (owner, 2026-12-10: "B: Rule states its columns (Recommended)"): `column_count` is read as given, at
    least the rule's rightmost mapped column; v0.3's rules state none, so they read no lines until it is confirmed."""
    assert read(MINIMAL).rule.column_count is None
    assert read(with_(MINIMAL, column_count=2)).rule.column_count == 2
    assert read(with_(MINIMAL, column_count=9)).rule.column_count == 9
    assert read(with_(statements.TEMPLATE_RULE, column_count=...)).rule.column_count is None  # v0.3's own key set


INDICATOR: dict[str, Any] = {
    "name": "Indicator",
    "columns": {"date": 1, "amount": 2, "dr_cr": 3},
    "dr_cr_values": {"debit": "Debit", "credit": "Credit"},
}


def test_an_indicator_column_and_its_values_are_read_trimmed_and_case_folded() -> None:
    """BL-0502 (owner, 2026-12-10: "Rule states it (Recommended)"): the rule names the column and the texts that mean
    debit and credit, each a text or a list; they are compared trimmed and in any case."""
    rule = read(INDICATOR).rule
    assert rule.columns.dr_cr == 3
    assert rule.columns.highest == 3
    assert rule.dr_cr_values == DrCrValues(frozenset({"debit"}), frozenset({"credit"}))
    listed = read(with_(INDICATOR, dr_cr_values={"debit": [" DR ", "D"], "credit": ["Cr.", "c"]})).rule
    assert listed.dr_cr_values == DrCrValues(frozenset({"dr", "d"}), frozenset({"cr.", "c"}))
    assert read(INDICATOR).warnings == ()


@pytest.mark.parametrize("file", sorted(statements.SEED_RULES))
def test_v03_rules_name_no_indicator_column(file: str) -> None:
    """Copied v0.3 rules keep reading unchanged: no indicator column, so a single amount column is read as
    written."""
    rule = read(statements.SEED_RULES[file]).rule
    assert (rule.columns.dr_cr, rule.dr_cr_values) == (None, None)


@pytest.mark.parametrize(
    ("changes", "key"),
    [
        ({"columns": {"date": 1, "amount_debit": 2, "amount_credit": 4, "dr_cr": 3}}, "columns.dr_cr"),
        ({"columns": {"date": 1, "amount": 2, "dr_cr": 2}}, "columns.dr_cr"),
        ({"columns": {"date": 1, "amount": 2, "dr_cr": 1}}, "columns.dr_cr"),
        ({"columns": {"date": 1, "amount": 2, "balance": 3, "dr_cr": 3}}, "columns.dr_cr"),
        ({"columns": {"date": 1, "amount": 2, "payee": 3, "dr_cr": 3}}, "columns.dr_cr"),
        ({"columns": {"date": 1, "amount": 2, "narration": 3, "dr_cr": 3}}, "columns.dr_cr"),
        ({"columns": {"date": 1, "amount": 2, "memo": 3, "dr_cr": 3}}, "columns.dr_cr"),
        ({"columns": {"date": 1, "amount": 2, "dr_cr": 0}}, "columns.dr_cr"),
        ({"columns": {"date": 1, "amount": 2, "dr_cr": "3"}}, "columns.dr_cr"),
        ({"dr_cr_values": ...}, "dr_cr_values"),
        ({"columns": {"date": 1, "amount": 2}}, "dr_cr_values"),
        ({"dr_cr_values": "Debit"}, "dr_cr_values"),
        ({"dr_cr_values": {"debit": "D"}}, "dr_cr_values"),
        ({"dr_cr_values": {"debit": "D", "credit": "C", "other": "X"}}, "dr_cr_values"),
        ({"dr_cr_values": {"debit": "D", "credit": "d"}}, "dr_cr_values"),
        ({"dr_cr_values": {"debit": ["D", "Dr"], "credit": ["C", " DR "]}}, "dr_cr_values"),
        ({"dr_cr_values": {"debit": "", "credit": "C"}}, "dr_cr_values.debit"),
        ({"dr_cr_values": {"debit": "  ", "credit": "C"}}, "dr_cr_values.debit"),
        ({"dr_cr_values": {"debit": [], "credit": "C"}}, "dr_cr_values.debit"),
        ({"dr_cr_values": {"debit": ["D", ""], "credit": "C"}}, "dr_cr_values.debit"),
        ({"dr_cr_values": {"debit": 1, "credit": "C"}}, "dr_cr_values.debit"),
        ({"dr_cr_values": {"debit": ["D", 2], "credit": "C"}}, "dr_cr_values.debit"),
        ({"dr_cr_values": {"debit": None, "credit": "C"}}, "dr_cr_values.debit"),
        ({"dr_cr_values": {"debit": "D", "credit": None}}, "dr_cr_values.credit"),
        ({"dr_cr_values": {"debit": "D", "credit": []}}, "dr_cr_values.credit"),
        ({"column_count": 2}, "column_count"),
    ],
)
def test_an_indicator_the_rule_cannot_use_makes_it_invalid_naming_the_key(changes: dict[str, Any], key: str) -> None:
    """BL-0502: the indicator goes with one amount column, in a column the rule reads for nothing else and within
    `column_count`; its values are both stated, none empty, and no text means both (case ignored)."""
    assert refused(with_(INDICATOR, **changes)).key == key


# --- the sheet (A-import slice I2; S0296; inventory V 3.10: "XLS adds sheet_index or sheet_name") ------------------


@pytest.mark.cap("CAP-IMP-XLS")
@pytest.mark.parametrize("name", sorted(sheets.XLS_SEED_RULES))
def test_every_shipped_v03_xls_rule_reads_without_warnings(name: str) -> None:
    """@characterization: v0.3's shipped XLS seed rules (legacy HEAD 0b2f855d) read in v0.4 unchanged."""
    result = read(sheets.XLS_SEED_RULES[name])
    assert result.warnings == ()


@pytest.mark.cap("CAP-IMP-XLS")
def test_the_sheet_is_the_first_unless_the_rule_names_one_or_its_index() -> None:
    assert read(MINIMAL).rule.sheet == 0
    assert read(with_(MINIMAL, sheet_index=2)).rule.sheet == 2
    assert read(sheets.AXIS_NRO_RULE).rule.sheet == "Statement"
    assert read(sheets.AXIS_NRE_RULE).rule.sheet == 0
    assert read(with_(MINIMAL, sheet_index=1, sheet_name=None)).rule.sheet == 1  # YAML's null: not given (v0.3)


@pytest.mark.cap("CAP-IMP-XLS")
def test_a_sheet_name_wins_over_an_index_as_in_v03_with_a_warning() -> None:
    result = read(with_(MINIMAL, sheet_index=1, sheet_name="Statement"))
    assert result.rule.sheet == "Statement"
    assert [w.key for w in result.warnings] == ["sheet_index"]


@pytest.mark.cap("CAP-IMP-XLS")
@pytest.mark.parametrize(
    ("changes", "key"),
    [
        ({"sheet_index": -1}, "sheet_index"),
        ({"sheet_index": "0"}, "sheet_index"),
        ({"sheet_index": True}, "sheet_index"),
        ({"sheet_index": 1.0}, "sheet_index"),
        ({"sheet_name": ""}, "sheet_name"),
        ({"sheet_name": "   "}, "sheet_name"),
        ({"sheet_name": 3}, "sheet_name"),
    ],
)
def test_a_sheet_the_rule_cannot_name_makes_it_invalid_naming_the_key(changes: dict[str, Any], key: str) -> None:
    assert refused(with_(MINIMAL, **changes)).key == key


@pytest.mark.cap("CAP-IMP-XLS")
def test_a_decimal_comma_rule_without_a_separator_loads_and_a_stated_comma_separator_is_refused() -> None:
    """S0296 fix round 2, R2-7: a v0.3 XLS rule has no separator and a sheet's cells are typed, so it loads unchanged;
    the CSV reader refuses it (`csv_rows.open_csv`), the only place the default `,` would split its amounts."""
    assert read(with_(MINIMAL, decimal_separator=",")).warnings == ()
    assert refused(with_(MINIMAL, decimal_separator=",", separator=",")).key == "separator"
    assert read(with_(MINIMAL, decimal_separator=",", separator=";")).warnings == ()


# --- which files a rule fits: `match` (A-import IC1, Flow 1 step 2; S1509, BL-1500) -----------------------------------


def test_a_rule_without_match_fits_no_file_by_itself() -> None:
    assert read(MINIMAL).rule.match is None


def test_match_takes_a_file_name_pattern_or_a_list_folded_for_any_case() -> None:
    one = read(with_(MINIMAL, match={"file_name": "HDFC_*.CSV"})).rule.match
    assert one is not None
    assert (one.file_names, one.headers) == (frozenset({"hdfc_*.csv"}), frozenset())
    many = read(with_(MINIMAL, match={"file_name": ["a*.csv", " b?.xls "]})).rule.match
    assert many is not None
    assert many.file_names == frozenset({"a*.csv", "b?.xls"})


def test_match_header_is_folded_with_each_run_of_spaces_as_one() -> None:
    rule = read(with_(MINIMAL, skip_lines_start=2, match={"header": ["Account  Statement", "Txn\tDate"]})).rule
    assert rule.match is not None
    assert rule.match.headers == frozenset({"account statement", "txn date"})


def test_match_header_needs_the_rules_header_lines() -> None:
    bad = refused(with_(MINIMAL, match={"header": "Account Statement"}))
    assert bad.key == "match.header"
    assert "skip_lines_start" in bad.why


@pytest.mark.parametrize(
    ("value", "key"),
    [
        ("*.csv", "match"),
        ({}, "match"),
        ({"filename": "*.csv"}, "match"),
        ({"file_name": ""}, "match.file_name"),
        ({"file_name": []}, "match.file_name"),
        ({"file_name": [1]}, "match.file_name"),
        ({"file_name": "*.csv", "header": None}, "match.header"),
    ],
)
def test_a_match_the_format_does_not_allow_is_refused_with_its_key(value: Any, key: str) -> None:
    assert refused(with_(MINIMAL, skip_lines_start=1, match=value)).key == key


def test_an_unknown_match_key_beside_a_known_one_is_a_warning() -> None:
    result = read(with_(MINIMAL, match={"file_name": "*.csv", "filename": "x"}))
    assert [w.key for w in result.warnings] == ["match.filename"]
    assert result.rule.match is not None


@pytest.mark.parametrize("encoding", ["undefined", "\0", "\ud800", "nope", "rot_13"])
def test_an_encoding_python_cannot_read_text_in_is_refused_never_raised(encoding: str) -> None:
    """S1509 security red team RT-1: `undefined` refuses every text (UnicodeError), a NUL is a ValueError and a lone
    surrogate a UnicodeEncodeError; each escaped `read_rule`, so one rule file failed every tabular import."""
    assert refused(with_(MINIMAL, encoding=encoding)).key == "encoding"


BROKEN = "x\ud800"
"""A text with half of a surrogate pair, which a rule file's escape can carry."""
SUB_KEYS = [
    ("dr_cr_values", {"debit": BROKEN, "credit": "C"}, "dr_cr_values.debit"),
    ("dr_cr_values", {"debit": "D", "credit": ["C", BROKEN]}, "dr_cr_values.credit"),
    ("match", {"file_name": BROKEN}, "match.file_name"),
    ("match", {"file_name": ["a", BROKEN]}, "match.file_name"),
    ("match", {"header": BROKEN}, "match.header"),
    ("match", {"header": ["a", BROKEN]}, "match.header"),
]


RULE_KEYS = sorted(model._KEYS)  # pyright: ignore[reportPrivateUsage]


@pytest.mark.parametrize(("key", "value", "named"), [*((k, BROKEN, k) for k in RULE_KEYS), *SUB_KEYS])
def test_a_text_utf_8_cannot_write_is_refused_by_its_key(key: str, value: Any, named: str) -> None:
    """BL-1565: such a `default_account` reached SQLite and answered INTERNAL. Every key of a rule is tried, the
    model's own set, so a key added later is too."""
    layout = {"columns": {"date": 1, "amount": 2, "dr_cr": 3}} if key == "dr_cr_values" else {}
    bad = refused(
        with_(MINIMAL, skip_lines_start=1, **layout, **{key: value})
        if key != "skip_lines_start"
        else with_(MINIMAL, skip_lines_start=value)
    )
    assert bad.key == named
    bad.why.encode()


@pytest.mark.parametrize(
    "more",
    [
        {"notes": BROKEN},
        {BROKEN: 1},
        {"columns": {"date": 1, "amount": 2, "zz": BROKEN}},
        {"columns": {"date": 1, "amount": 2, BROKEN: 3}},
        {"match": {"file_name": "a", "note": BROKEN}},
        {"match": {"file_name": "a", BROKEN: "b"}},
    ],
)
def test_what_no_key_reads_refuses_nothing(more: dict[str, Any]) -> None:
    """S1532 V-1: a rule that read statements before still reads; the warning about the key can be written."""
    (warning,) = read(with_(MINIMAL, **more)).warnings
    f"{warning.key}{warning.message}".encode()


@pytest.mark.parametrize("value", [BROKEN, {BROKEN * 9: BROKEN}, {"k" * 9: 1}, [BROKEN]])
@pytest.mark.parametrize("key", [*RULE_KEYS, "k\ud800" * 9])
def test_a_refusal_names_the_place_by_our_own_keys(key: str, value: Any) -> None:
    """S1532 V-2: `RULE_INVALID` told a key of the file, of any length, to an AI app too."""
    result = read_rule(with_(MINIMAL, **{key: value}))
    if isinstance(result, RuleInvalid):
        ours = {*RULE_KEYS, "date", "amount", "debit", "credit", "file_name", "header"}
        assert set(result.key.split(".")) <= ours
        f"{result.key}{result.why}".encode()


def test_a_character_past_the_first_plane_reads_as_written() -> None:
    account = "Assets:\U0001f600\u00e9"
    assert read(with_(MINIMAL, default_account=account)).rule.default_account == account


_VALUES = st.recursive(
    st.none() | st.booleans() | st.integers() | st.floats() | st.text(max_size=12),
    lambda inner: st.lists(inner, max_size=3) | st.dictionaries(st.text(max_size=8), inner, max_size=3),
    max_leaves=8,
)
_KEYS = [
    "name", "separator", "encoding", "skip_lines_start", "skip_lines_end", "date_format", "decimal_separator",
    "columns", "default_account", "default_currency", "negate_amounts", "sign", "balance_sign", "column_count",
    "dr_cr_values", "sheet_index", "sheet_name", "match",
]  # fmt: skip


_ENCODINGS = st.sampled_from(["undefined", "\0", "\ud800", "utf-8", "rot_13"]) | st.text(
    alphabet=st.characters(exclude_categories=()), max_size=8
)  # surrogates and NULs included (S1509 verifier round 2, F-5: the property must be able to find RT-1)


@given(
    st.dictionaries(st.sampled_from(_KEYS), _VALUES | _ENCODINGS, max_size=6),
    st.dictionaries(st.sampled_from(["date", "amount", "amount_debit", "payee", "balance", "dr_cr"]), _VALUES),
)
@settings(max_examples=400, deadline=None)
def test_any_value_of_any_key_reads_or_is_refused_never_raised(more: dict[str, Any], columns: dict[str, Any]) -> None:
    """S1509 RT-1: a rule file's mapping is untrusted, so `read_rule` answers a rule or a refusal for every value (an
    encoding Python refuses among them: fix round 1's own mutant, `except LookupError` alone, fails this)."""
    base: dict[str, Any] = {**MINIMAL, "columns": {"date": 1, "amount": 2, **columns}, "skip_lines_start": 1}
    assert isinstance(read_rule({**base, **more}), RuleRead | RuleInvalid)


def test_match_bounds_its_texts() -> None:
    """S1509 RT-3: at most 16 texts of at most 256 characters each, so a rule's choice costs a bounded time."""
    assert read(with_(MINIMAL, skip_lines_start=1, match={"header": ["h"] * 16})).rule.match is not None
    assert refused(with_(MINIMAL, skip_lines_start=1, match={"header": [f"h{i}" for i in range(17)]})).key == (
        "match.header"
    )
    assert refused(with_(MINIMAL, match={"file_name": "x" * 257})).key == "match.file_name"


# --- the matcher's keys (A-import B.2 "Matching", I5; JA-16, JB-18; S1510) --------------------------------------------


@pytest.mark.cap("CAP-IMP-DEDUPE")
def test_the_matchers_keys_default_to_three_days_and_eighty_percent() -> None:
    rule = read(MINIMAL).rule
    assert (rule.thresholds.window_days, rule.thresholds.payee_alike) == (3, 80)
    assert read(MINIMAL).warnings == ()


@pytest.mark.cap("CAP-IMP-DEDUPE")
@pytest.mark.parametrize(("window", "alike"), [(0, 0), (7, 91), (30, 100)])
def test_the_matchers_keys_are_read(window: int, alike: int) -> None:
    result = read(with_(MINIMAL, match_window_days=window, payee_alike=alike))
    assert (result.rule.thresholds.window_days, result.rule.thresholds.payee_alike) == (window, alike)
    assert result.warnings == ()


@pytest.mark.cap("CAP-IMP-DEDUPE")
@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("match_window_days", -1),
        ("match_window_days", 31),
        ("match_window_days", "3"),
        ("match_window_days", 3.0),
        ("match_window_days", True),
        ("match_window_days", None),
        ("payee_alike", -1),
        ("payee_alike", 101),
        ("payee_alike", 0.8),
        ("payee_alike", False),
    ],
)
def test_a_matcher_key_out_of_range_or_not_a_whole_number_is_refused(key: str, value: object) -> None:
    bad = refused(with_(MINIMAL, **{key: value}))
    assert bad.key == key
    assert "whole number" in bad.why
