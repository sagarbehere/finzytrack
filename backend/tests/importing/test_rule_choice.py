"""Which rule reads a file (`app.importing.rules.choice`; A-import Flow 1 step 2, IC1; S1509, BL-1500).

Spec: the rule the caller names, else the one usable rule whose `match` fits the file: its `file_name` patterns on the
file's own name in any case, its `header` texts in one of its own header lines (in any case, runs of spaces as one);
both stated, both must fit; a rule with no `match` never fits by itself; none fits, several fit (sorted names; never
a guess), a name no file gives, an invalid rule named."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import pytest

from app.importing.rules.choice import (
    Chosen,
    HeaderLines,
    NamedInvalid,
    NamedUnknown,
    NoneFits,
    SeveralFit,
    choose,
    fits,
)
from app.importing.rules.model import RuleInvalid, RuleRead, TabularRule, read_rule
from app.importing.rules.store import DUPLICATE, RuleFile, Unusable

pytestmark = pytest.mark.cap("CAP-IMP-RULES-TABULAR")


def rule(name: str, **more: Any) -> TabularRule:
    read = read_rule({"name": name, "columns": {"date": 1, "amount": 2}, **more})
    assert isinstance(read, RuleRead), read
    return read.rule


def file_of(r: TabularRule) -> RuleFile:
    return RuleFile(f"{r.name}.yaml", r.name, RuleRead(r, ()))


def no_header(_rule: TabularRule) -> Sequence[str] | None:
    pytest.fail("no header line is read for a rule without match.header")


def lines(*text: str) -> HeaderLines:
    def read(_rule: TabularRule) -> Sequence[str]:
        return list(text)

    return read


@pytest.mark.parametrize(
    ("pattern", "name", "fit"),
    [
        ("hdfc_*.csv", "HDFC_march.CSV", True),
        ("HDFC_*.csv", "hdfc_march.csv", True),
        ("hdfc_*.csv", "hdfc_march.xls", False),
        ("statement_??.csv", "statement_03.csv", True),
        ("statement_??.csv", "statement_3.csv", False),
        ("[ab]*.xlsx", "Acct.xlsx", True),
        ("*.csv", "march.csv.txt", False),
    ],
)
def test_a_file_name_pattern_fits_the_files_own_name_in_any_case(pattern: str, name: str, fit: bool) -> None:
    assert fits(rule("R", match={"file_name": pattern}), name, no_header) is fit


def test_a_list_of_patterns_fits_when_one_does() -> None:
    r = rule("R", match={"file_name": ["*.xls", "acct_*.csv"]})
    assert fits(r, "acct_1.csv", no_header)
    assert not fits(r, "other.csv", no_header)


def test_a_header_text_fits_inside_one_header_line_in_any_case_and_spacing() -> None:
    r = rule("R", skip_lines_start=3, match={"header": "Account  Statement for"})
    assert fits(r, "x.csv", lines("Bank Ltd", "ACCOUNT STATEMENT\tFOR 0042", "Date,Amount"))
    assert not fits(r, "x.csv", lines("Bank Ltd", "Account Statement", "for 0042"))  # never across two lines


def test_a_rule_that_cannot_read_its_header_lines_does_not_fit() -> None:
    r = rule("R", skip_lines_start=1, match={"header": "Statement"})
    assert not fits(r, "x.csv", lambda _rule: None)


def test_both_keys_must_fit_when_both_are_given() -> None:
    r = rule("R", skip_lines_start=1, match={"file_name": "*.csv", "header": "Statement"})
    assert fits(r, "a.csv", lines("Statement"))
    assert not fits(r, "a.xls", lines("Statement"))
    assert not fits(r, "a.csv", lines("Other"))


def test_header_lines_are_read_only_when_the_name_already_fits() -> None:
    r = rule("R", skip_lines_start=1, match={"file_name": "*.csv", "header": "Statement"})
    assert not fits(r, "a.xls", no_header)


def test_a_rule_without_match_never_fits_by_itself() -> None:
    assert not fits(rule("R"), "anything.csv", no_header)


def test_the_one_rule_that_fits_is_chosen() -> None:
    a, b = rule("A", match={"file_name": "a*.csv"}), rule("B", match={"file_name": "b*.csv"})
    assert choose([file_of(a), file_of(b)], name="b1.csv", header_lines=no_header, wanted=None) == Chosen(b)


def test_none_fits() -> None:
    a = rule("A", match={"file_name": "a*.csv"})
    assert choose([file_of(a), file_of(rule("Plain"))], name="z.csv", header_lines=no_header, wanted=None) == NoneFits()


def test_several_fit_names_them_sorted_and_picks_none() -> None:
    files = [file_of(rule(n, match={"file_name": "*.csv"})) for n in ("Zed", "Alpha", "Mid")]
    assert choose(files, name="x.csv", header_lines=no_header, wanted=None) == SeveralFit(("Alpha", "Mid", "Zed"))


def test_an_unusable_or_invalid_file_never_fits() -> None:
    files = [
        RuleFile("bad.yaml", "Bad", RuleInvalid("columns.date", "The rule needs the date column.")),
        RuleFile("x.yaml", None, Unusable("not_yaml", "This rule file is not valid YAML.")),
        *[RuleFile(f, "Dup", RuleRead(rule("Dup", match={"file_name": "*.xls"}), ()), duplicate=True) for f in "ab"],
        file_of(rule("Good", match={"file_name": "*.csv"})),
    ]
    chosen = choose(files, name="x.csv", header_lines=no_header, wanted=None)
    assert isinstance(chosen, Chosen)
    assert chosen.rule.name == "Good"


def test_the_rule_named_is_used_whatever_its_match() -> None:
    a = rule("A", match={"file_name": "a*.csv"})
    assert choose([file_of(a)], name="zzz.xls", header_lines=no_header, wanted="A") == Chosen(a)


def test_a_name_no_file_gives_is_unknown() -> None:
    assert choose([file_of(rule("A"))], name="x.csv", header_lines=no_header, wanted="B") == NamedUnknown("B")


def test_an_invalid_or_duplicate_rule_named_is_invalid_with_its_key() -> None:
    files = [
        RuleFile("bad.yaml", "Bad", RuleInvalid("columns.date", "The rule needs the date column.")),
        *[RuleFile(f, "Dup", RuleRead(rule("Dup"), ()), duplicate=True) for f in ("a.yaml", "b.yaml")],
    ]
    assert choose(files, name="x.csv", header_lines=no_header, wanted="Bad") == NamedInvalid(
        "Bad", "columns.date", "The rule needs the date column."
    )
    assert choose(files, name="x.csv", header_lines=no_header, wanted="Dup") == NamedInvalid("Dup", "name", DUPLICATE)


def test_a_name_two_files_give_that_fits_is_named_never_none_fits() -> None:
    """S1509 verifier F9: a sync program's conflict copy of the one rule that fits."""
    copies = [
        RuleFile(f, "Bank", RuleRead(rule("Bank", match={"file_name": "bank*.csv"}), ()), duplicate=True)
        for f in ("bank.yaml", "bank copy.yaml")
    ]
    plain = rule("Other", match={"file_name": "*.csv"})
    other = file_of(plain)
    assert choose(copies, name="bank1.csv", header_lines=no_header, wanted=None) == NamedInvalid(
        "Bank", "name", DUPLICATE
    )
    assert choose([*copies, other], name="bank1.csv", header_lines=no_header, wanted=None) == NamedInvalid(
        "Bank", "name", DUPLICATE
    )
    assert choose([*copies, other], name="z.csv", header_lines=no_header, wanted=None) == Chosen(plain)
