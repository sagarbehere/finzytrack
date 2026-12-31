"""The institution resolver (S3001; I-investments §1, B.2a's atom "The institution of an account": "the `institution`
fact on its own `open`, else on the nearest account above it that has one"; "no fallback, never a name"; oracle "a
fixture tree (inherited, own, none)"; carried [JR2-T22]: one resolver for Holdings and the dashboards' dimension, its
must-not-pass "a dashboard grouping by institution that differs from Holdings' sections (an inherited fact missed)").
"""

from __future__ import annotations

import pytest

from app.domain.institution import Institution, institution_of

pytestmark = [pytest.mark.cap("CAP-INV-INSTITUTION"), pytest.mark.inv("INV-15")]

FACTS = {
    "Assets:US:Harbor": "Harbor",  # the brokerage parent (board 1)
    "Assets:US:Harbor:IRA": " Harbor IRA ",  # a closer fact overrides the parent's; spaces around trimmed
    "Assets:Cash:Teak": "Teak Investing",  # a tree by kind: the fact on each account (board 2)
    "Assets:Stocks:AAPL": "Teak Investing",
    "Assets:IN:Kaveri:FD-2027-03": "Kaveri",
    "Assets:IN:Saffron": "   ",  # an empty fact names nothing
    "Assets:IN": "India Broker",
}


NAMES = [
    "Assets",
    "Assets:US",
    "Assets:US:Harbor",
    "Assets:US:Harbor:VOO",
    "Assets:US:Harbor:VOO:Lot1",
    "Assets:US:Harbor:IRA",
    "Assets:US:Harbor:IRA:VTI",
    "Assets:US:Harbo",
    "Assets:US:TreasuryDirect",
    "Assets:Cash",
    "Assets:Cash:Teak",
    "Assets:Stocks",
    "Assets:Stocks:VOO",
    "Assets:Stocks:AAPL",
    "Assets:IN",
    "Assets:IN:Saffron",
    "Assets:IN:Saffron:Cash",
    "Assets:A",
]
# The tree as the mirror gives it (`app.mirror.listing._parents`, the build's grammar); here written out for the test.
PARENT: dict[str, str | None] = {n: (n.rsplit(":", 1)[0] if ":" in n else None) for n in NAMES}
PARENT["Assets:US:Harbo"] = "Assets:US"


@pytest.mark.parametrize(
    ("account", "expected"),
    [
        ("Assets:US:Harbor", Institution("Harbor", "Assets:US:Harbor")),  # its own
        ("Assets:US:Harbor:VOO", Institution("Harbor", "Assets:US:Harbor")),  # inherited from the parent
        ("Assets:US:Harbor:VOO:Lot1", Institution("Harbor", "Assets:US:Harbor")),  # from two levels up
        ("Assets:US:Harbor:IRA:VTI", Institution("Harbor IRA", "Assets:US:Harbor:IRA")),  # the nearest wins
        ("Assets:Cash:Teak", Institution("Teak Investing", "Assets:Cash:Teak")),
        ("Assets:Stocks:VOO", None),  # a sibling's fact is not inherited
        ("Assets:US:TreasuryDirect", None),  # none: never its own segment
        ("Assets:IN:Saffron:Cash", Institution("India Broker", "Assets:IN")),  # an empty fact is passed over
        ("Assets", None),
    ],
)
def test_the_fact_on_the_account_or_the_nearest_above_it(account: str, expected: Institution | None) -> None:
    assert institution_of(account, FACTS, PARENT) == expected


def test_a_name_is_never_read_from_the_account_tree() -> None:
    # must-not-pass: a section named by a segment ("Harbor") when no fact says so
    assert institution_of("Assets:US:Harbor:VOO", {}, PARENT) is None
    assert (
        institution_of("Assets:US:Harbor:VOO", {"Assets:US:Harbo": "Harbor"}, PARENT) is None
    )  # a prefix is no parent


def test_an_account_the_tree_does_not_place_is_its_own_root() -> None:
    assert institution_of("Assets:Elsewhere:X", {"Assets:Elsewhere": "E"}, {}) is None


def test_case_is_kept() -> None:
    assert institution_of("Assets:A", {"Assets:A": "harbor"}, PARENT) == Institution("harbor", "Assets:A")
