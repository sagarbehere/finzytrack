"""How an institution's accounts are kept (S3003; I-investments D3, B.2's `investments.layouts` table; [RR-T9],
[R10-T5], [R11-T14]; INV-15; `app.domain.investments.layouts`; owner, 2026-12-30, BL-3003, BL-3005, BL-3007).

Spec: the table's rows; "has held" is a posting on any date; cash is an account marked by `cash-position`; deposits and
I Bonds left out; rows 1-3 read accounts with a `folio`, rows 4-7 those without. Where the ledger does not clearly
show an arrangement: `unclear` ("Say it's unclear and ask you (recommended)"). Must-not-pass: one security with cash
read as one account for everything; an account said to hold the cash while money sits elsewhere; a merger or a switch
read as either; a change that moves one layout to another without the ledger stating it (every small institution is
tried).
"""

from __future__ import annotations

import itertools
from collections.abc import Collection, Iterable
from datetime import date

import pytest

from app.domain.investments.holdings import AccountFacts
from app.domain.investments.layouts import (
    KeptAccount,
    Kind,
    Layout,
    classify,
    kept_accounts,
    kind_of,
    over_kind,
)

pytestmark = [pytest.mark.cap("CAP-INV-BRING-IN"), pytest.mark.inv("INV-15")]

MARKS = {"USD": True, **dict.fromkeys(("VOO", "VTI", "BND", "FUNDA", "FUNDB", "SPAXX", "IBOND-2024-03"), False)}
P = "Assets:US:Harbor"


def acct(
    name: str,
    *held: str,
    currencies: tuple[str, ...] | None = None,
    institution: str | None = "Harbor",
    **facts: str,
) -> AccountFacts:
    meta = {k if k == "account_number" else k.replace("_", "-"): v for k, v in facts.items()}
    if institution is not None:
        meta["institution"] = institution
    return AccountFacts(name, date(2020, 1, 1), currencies, tuple(meta.items()), held)


def parents(accounts: Iterable[AccountFacts]) -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    for a in accounts:
        parts = a.name.split(":")
        for i in range(len(parts), 0, -1):
            out[":".join(parts[:i])] = ":".join(parts[: i - 1]) or None
    return out


def read(
    accounts: list[AccountFacts],
    exchanges: Collection[tuple[str, str, str]] = (),
    institution: str = "Harbor",
) -> tuple[Layout, str]:
    kept = kept_accounts(accounts, MARKS, ("USD",), parents(accounts), {"IBOND-2024-03"})
    by_account: dict[str, list[tuple[str, str]]] = {}
    for account, out, into in exchanges:
        by_account.setdefault(account, []).append((out, into))
    got = classify(kept.get(institution, ()), by_account)
    return got.layout, got.why


def folio(n: str, *held: str, number: str | None = None) -> AccountFacts:
    return acct(f"Assets:IN:MF:{n}", *held, folio=number or n)


ONE = acct(f"{P}:Brokerage", "VOO", "USD")
MANY = acct(f"{P}:Brokerage", "VOO", "VTI", "USD")
CASH = acct(f"{P}:Cash", "USD", cash_position="USD")
UNMARKED = acct(f"{P}:Cash", "USD")
ELSEWHERE = acct("Assets:Cash:Harbor", "USD", cash_position="USD")
VOO, VTI, BND = acct(f"{P}:VOO", "VOO"), acct(f"{P}:VTI", "VTI"), acct(f"{P}:BND", "BND")
IRA = acct(f"{P}:IRA", "BND", "VOO")
STOCKS = acct("Assets:Stocks:Harbor", "VOO", "VTI")

UNCLEAR: Layout = "unclear"
type State = tuple[tuple[str, tuple[str, ...], tuple[str, ...], str | None], ...]
"""A small institution: each account's parent, folios, securities held, and cash (marked, not marked, or None)."""
ROWS: dict[str, tuple[list[AccountFacts], Layout, str]] = {
    "1 one account, a list of folios": ([folio("L", "FUNDA", number="11 22")], "institution", "folios_in_one_account"),
    "1 before any purchase": ([folio("L", number="11 22")], "institution", "folios_in_one_account"),
    "1 not: another folio account beside it": (
        [folio("L", "FUNDA", number="11 22"), folio("33", "FUNDA")],
        UNCLEAR,
        "not_enough",
    ),
    "1 not: two accounts of several folios": (
        [folio("L", "FUNDA", number="11 22"), folio("M", "FUNDB", number="33 44")],
        UNCLEAR,
        "not_enough",
    ),
    "2 a folio's funds in an account each": (
        [folio("A", "FUNDA", number="11"), folio("B", "FUNDB", number="11"), folio("22", "FUNDA")],
        "holding",
        "folio_on_several_accounts",
    ),
    "2 not: one of them has held two funds": (
        [folio("A", "FUNDA", "FUNDB", number="11"), folio("B", "FUNDB", number="11")],
        UNCLEAR,
        "not_enough",
    ),
    "2 not: the same fund in both": (
        [folio("A", "FUNDA", number="11"), folio("B", "FUNDA", number="11")],
        UNCLEAR,
        "not_enough",
    ),
    "2 not: nothing bought yet": ([folio("A", number="11"), folio("B", number="11")], UNCLEAR, "not_enough"),
    "3 an account per folio": ([folio("11", "FUNDA", "FUNDB"), folio("22", "FUNDA")], "account", "account_per_folio"),
    "3 not: one folio": ([folio("11", "FUNDA", "FUNDB")], UNCLEAR, "not_enough"),
    "3 not: one fund in each": ([folio("11", "FUNDA"), folio("22", "FUNDB")], UNCLEAR, "not_enough"),
    "4 one per holding beside several in one": ([IRA, VOO, VTI, CASH], "mixed", "several_and_single"),
    "4 not: one single beside it": ([MANY, BND], UNCLEAR, "not_enough"),
    "5 securities and the marked cash": ([MANY, CASH], "account_and_cash", "securities_beside_cash"),
    "5 two securities accounts, one cash": ([MANY, IRA, CASH], "account_and_cash", "securities_beside_cash"),
    "5 not: the marked cash elsewhere": ([MANY, ELSEWHERE], UNCLEAR, "cash_elsewhere"),
    "5 not: beside one of two": ([MANY, STOCKS, CASH], UNCLEAR, "cash_elsewhere"),
    "5 not: one single too": ([MANY, BND, CASH], UNCLEAR, "not_enough"),
    "6 several in one account": ([MANY], "account", "several_securities"),
    "6 several in each": ([MANY, IRA], "account", "several_securities"),
    "6 a demat account": (
        [acct("Assets:IN:Demat", "VOO", "VTI", demat_account="1")],
        "account",
        "several_securities",
    ),
    "6 not: allowed two, held one": ([acct(ONE.name, "VOO", currencies=("VOO", "VTI"))], UNCLEAR, "not_enough"),
    "6 not: money that is not marked": ([MANY, UNMARKED], UNCLEAR, "cash_not_marked"),
    "6 not: an account opened for a security": ([MANY, acct(BND.name, currencies=("BND",))], UNCLEAR, "not_enough"),
    "7 one each under one parent": ([VOO, VTI, CASH], "holding", "one_security_each"),
    "7 money not marked says nothing of it": ([VOO, VTI, UNMARKED], "holding", "one_security_each"),
    "7 not: the same security in both": ([VOO, acct(f"{P}:Roth", "VOO")], UNCLEAR, "not_enough"),
    "7 an account elsewhere of one more": (
        [VOO, VTI, acct("Assets:Stocks:BND", "BND")],
        "holding",
        "one_security_each",
    ),
    "7 not: an unused account": ([VOO, VTI, acct(f"{P}:Main", currencies=("BND", "FUNDA"))], UNCLEAR, "not_enough"),
    "4 not: an unused account": ([IRA, VOO, VTI, acct(f"{P}:Main", currencies=("BND",))], UNCLEAR, "not_enough"),
    "2 not: an unused account": (
        [folio("A", "FUNDA", number="11"), folio("B", "FUNDB", number="11"), folio("22")],
        UNCLEAR,
        "not_enough",
    ),
    "7 not: no common parent": (
        [acct("Assets:Stocks:VOO", "VOO"), acct("Assets:Bonds:BND", "BND")],
        UNCLEAR,
        "not_enough",
    ),
    "8 dropped: one security with cash": ([ONE], UNCLEAR, "not_enough"),
    "9 one security, cash apart": ([VOO, CASH], UNCLEAR, "not_enough"),
    "9 one fund, one folio": ([folio("11", "FUNDA")], UNCLEAR, "not_enough"),
    "2 a fund house's cash account without a folio": (
        [folio("A", "FUNDA", number="11"), folio("B", "FUNDB", number="11"), acct("Assets:IN:MF:Cash", "USD")],
        "holding",
        "folio_on_several_accounts",
    ),
    "1 not: one folio written twice": ([folio("L", "FUNDA", number="11 11")], UNCLEAR, "not_enough"),
    "none: marked cash alone": ([CASH], "none", "no_accounts"),
}


@pytest.mark.parametrize("row", ROWS)
def test_each_row_of_the_table(row: str) -> None:
    accounts, layout, why = ROWS[row]
    assert read(accounts) == (layout, why)
    assert read(accounts[::-1]) == (layout, why)  # never the order the accounts come in


# the design's listed changes ([R10-T5], [R11-T14]), with the owner's answers: before, after
CHANGES: dict[str, tuple[list[AccountFacts], list[AccountFacts], tuple[Layout, Layout]]] = {
    "a second security in the broker's account": ([ONE], [MANY], (UNCLEAR, "account")),
    "a dividend in a holding's account": ([VOO, VTI], [acct(VOO.name, "VOO", "USD"), VTI], ("holding", "holding")),
    "a second security in a holding's account": ([VOO, VTI], [IRA, VTI], ("holding", UNCLEAR)),
    "a folio added to the only account": (
        [folio("11", "FUNDA")],
        [folio("11", "FUNDA", number="11 22")],
        (UNCLEAR, "institution"),
    ),
    "a second fund in the account of all folios": (
        [folio("L", "FUNDA", number="11 22")],
        [folio("L", "FUNDA", "FUNDB", number="11 22")],
        ("institution", "institution"),
    ),
    "the first cash in the marked cash account": (
        [MANY, acct(CASH.name, currencies=("USD",), cash_position="USD")],
        [MANY, CASH],
        ("account_and_cash", "account_and_cash"),
    ),
    "a sweep fund bought in the marked cash account": (
        [MANY, acct(CASH.name, "USD", cash_position="USD SPAXX")],
        [MANY, acct(CASH.name, "USD", "SPAXX", cash_position="USD SPAXX")],
        ("account_and_cash", "account_and_cash"),
    ),
    "the cash account marked": ([MANY, UNMARKED], [MANY, CASH], (UNCLEAR, "account_and_cash")),
}


@pytest.mark.parametrize("change", CHANGES)
def test_the_listed_changes(change: str) -> None:
    before, after, want = CHANGES[change]
    assert (read(before)[0], read(after)[0]) == want


def test_every_one_step_change_of_a_small_institution() -> None:
    """Every institution of up to three accounts under two parents, with up to three securities, two folios and
    cash marked or not, and every one-step change (an account opened; in one of them a security more, a cash
    account included, a folio more, or its cash marked): the only moves from one layout to another are the two the
    ledger states."""
    codes = ("A", "B", "C")
    shapes: list[tuple[tuple[str, ...], tuple[str, ...], str | None]] = [
        *(((), held, None) for held in (("A",), ("B",), ("A", "B"))),
        ((), (), "marked"),
        ((), (), "not_marked"),
        ((), (), None),  # opened for a security, unused
        *((f, held, None) for f in (("1",), ("2",), ("1", "2")) for held in ((), ("A",), ("B",), ("A", "B"))),
        (("1",), (), "marked"),
        (("1",), (), "not_marked"),
    ]
    every = [(parent, *shape) for parent in "XY" for shape in shapes]

    def layout(state: State) -> tuple[Layout, str]:
        kept = [
            KeptAccount(f"{p}:{i}", p, f, held, "marked" if cash == "marked" else "not_marked" if cash else None)
            for i, (p, f, held, cash) in enumerate(state)
        ]
        got = classify(kept, {})
        return got.layout, got.why

    def steps(state: State) -> Iterable[State]:
        yield from ((*state, new) for new in every)
        for i, (p, f, held, cash) in enumerate(state):
            others = (state[:i], state[i + 1 :])
            changed = [(p, f, tuple(sorted({*held, c})), None) for c in codes]
            changed += [(p, tuple(sorted({*f, n})), held, cash) for n in ("1", "2")]
            changed += [(p, f, held, "marked")] if cash == "not_marked" else []
            yield from ((*others[0], c, *others[1]) for c in changed)

    moves: set[tuple[str, str]] = set()
    for n in (1, 2, 3):
        for state in itertools.combinations_with_replacement(every, n):
            before, _ = layout(state)
            if before != UNCLEAR:
                moves |= {(before, after) for s in steps(state) if (after := layout(s)[0]) not in (before, UNCLEAR)}
    assert moves == {
        ("account", "account_and_cash"),  # a cash account you marked now stands beside the securities
        ("holding", "mixed"),  # an account that has held several now stands beside one account per holding
    }


def test_cash_is_the_marked_account_and_nothing_else() -> None:
    # a bank's own account says so by its type: no question about its money
    assert read([MANY, acct(f"{P}:Checking", "USD", account_type=" Checking ")])[0] == "account"
    assert read([MANY, acct(f"{P}:Savings", "USD", account_type="savings")])[0] == "account"
    # a bank id names a bank account, not whose money it is
    assert read([MANY, acct(f"{P}:Bank", "USD", account_number="1")]) == (UNCLEAR, "cash_not_marked")
    # the mark decides, whatever else the account says, and before its first posting
    assert read([MANY, acct(f"{P}:Bank", "USD", account_number="1", cash_position="USD")])[0] == "account_and_cash"
    assert read([MANY, acct(f"{P}:New", cash_position="USD")])[0] == "account_and_cash"
    assert read([MANY, acct(f"{P}:C", "USD", account_type="checking", cash_position="USD")])[0] == "account_and_cash"
    # an `open` that says nothing at all (a parent's, holding only the institution) is no money account
    assert read([MANY, acct(P)])[0] == "account"
    # a mark for money it neither holds nor allows says nothing of what it holds; nor does a value that is no code
    assert read([MANY, acct(f"{P}:Cash", "USD", cash_position="EUR")]) == (UNCLEAR, "cash_not_marked")
    assert read([MANY, acct(f"{P}:Cash", "USD", cash_position="FALSE")]) == (UNCLEAR, "cash_not_marked")
    assert read([MANY, acct(f"{P}:Cash", "USD", "SPAXX", cash_position="USD SPAXX")])[0] == "account_and_cash"
    # an empty mark names nothing
    assert read([MANY, acct(f"{P}:Cash", "USD", cash_position=" ")]) == (UNCLEAR, "cash_not_marked")


def test_a_sweep_fund_is_cash_only_where_the_account_says_so() -> None:
    held = ("USD", "SPAXX")
    # no `cash-position`: SPAXX is a security like any other, never cash for being a money-market fund
    assert read([VOO, acct(f"{P}:Cash", *held)]) == ("holding", "one_security_each")
    assert read([VOO, acct(f"{P}:Cash", *held, cash_position="SPAXX")]) == (UNCLEAR, "not_enough")
    # named on a one-account broker, that fund is its cash and the account has held one security
    assert read([acct(P, "VOO", "SPAXX", cash_position="SPAXX")]) == (UNCLEAR, "not_enough")
    assert read([acct(P, "VOO", "VTI", "SPAXX", cash_position="SPAXX")])[0] == "account"


def test_deposits_and_i_bonds_are_left_out() -> None:
    cd = acct(f"{P}:CD", "USD", account_type="cd")
    assert read([cd]) == ("none", "no_accounts")
    assert read([VOO, acct(f"{P}:CD-VTI", "VTI", account_type="cd")]) == (UNCLEAR, "not_enough")
    # nor does the cash account beside them make a broker (verifier V2)
    assert read([cd, CASH]) == ("none", "no_accounts")
    assert read([acct(f"{P}:CD-VTI", "VTI", account_type="cd"), CASH]) == ("none", "no_accounts")
    issue = acct("Assets:US:Harbor:IBond", "IBOND-2024-03", "USD")
    assert read([issue, CASH]) == ("none", "no_accounts")
    assert read([acct(issue.name, currencies=("IBOND-2024-03",)), CASH]) == ("none", "no_accounts")
    assert read([issue]) == ("none", "no_accounts")
    assert read([MANY, issue])[0] == "account"
    assert read([MANY, acct(issue.name, currencies=("IBOND-2024-03",))])[0] == "account"
    # an I Bond beside a security in one account is not counted there either
    assert read([acct(P, "VOO", "IBOND-2024-03")]) == (UNCLEAR, "not_enough")


def test_an_account_that_only_carries_a_folio_says_nothing_of_cash() -> None:
    accounts = [folio("11")]
    ((kept,),) = kept_accounts(accounts, MARKS, ("USD",), parents(accounts), ()).values()
    assert (kept.folios, kept.securities, kept.cash) == (("11",), (), None)


def test_a_bank_is_no_broker() -> None:
    # money accounts alone, none marked: nothing to read
    assert read([UNMARKED, acct(f"{P}:Checking", "USD", account_number="1")]) == ("none", "no_accounts")


def test_an_institution_is_only_the_stated_fact() -> None:
    # a parent's fact is inherited; an account with none is in no institution, whatever its name says
    parent = acct(P)
    under = [acct(f"{P}:VOO", "VOO", institution=None), acct(f"{P}:VTI", "VTI", institution=None)]
    assert read([parent, *under]) == ("holding", "one_security_each")
    assert kept_accounts(under, MARKS, ("USD",), parents(under), ()) == {}
    # two institutions under one parent are two
    two = [acct(f"{P}:VOO", "VOO"), acct(f"{P}:VTI", "VTI", institution="Teak")]
    assert read(two)[0] == read(two, institution="Teak")[0] == UNCLEAR


def test_one_transaction_that_exchanges_two_securities_is_unclear() -> None:
    """A merger, a switch between two funds, and a sale and a purchase written together have one shape, and no fact
    says which (owner, 2026-12-30, BL-3005: "Say it's unclear and ask (recommended)")."""
    merged = acct(VOO.name, "VOO", "BND")
    swap = [(VOO.name, "VOO", "BND")]
    assert read([merged, VTI], swap) == (UNCLEAR, "exchanged")
    assert read([merged], swap) == (UNCLEAR, "exchanged")
    # two holdings without that transaction: it has held several, a stated fact
    assert read([merged]) == ("account", "several_securities")
    # a third security no exchange explains: it has held several, however the exchange is read
    third = acct(VOO.name, "VOO", "BND", "FUNDA")
    assert read([third], swap) == ("account", "several_securities")
    # a chain of exchanges may be one holding all along; another account's exchange says nothing of this one
    assert read([third], [*swap, (VOO.name, "BND", "FUNDA")]) == (UNCLEAR, "exchanged")
    assert read([merged], [(VTI.name, "VOO", "BND")]) == ("account", "several_securities")
    # one account in doubt leaves the institution in doubt, whatever the others hold
    assert read([merged, IRA], swap) == (UNCLEAR, "exchanged")
    # a sweep fund named as cash is no holding exchanged
    sweep = acct(P, "VOO", "VTI", "SPAXX", cash_position="SPAXX")
    assert read([sweep], [(P, "SPAXX", "VOO"), (P, "SPAXX", "VTI")]) == ("account", "several_securities")


def test_a_switch_in_a_folio_is_not_two_funds() -> None:
    a, b = folio("11", "FUNDA", "FUNDB"), folio("22", "FUNDA")
    swap = [(a.name, "FUNDA", "FUNDB")]
    assert read([a, b], swap) == (UNCLEAR, "exchanged")
    # row 1 reads the folios alone
    assert read([folio("11", "FUNDA", "FUNDB", number="11 22")], swap)[0] == "institution"
    # another folio's account that held two funds for certain still decides
    assert read([a, folio("22", "FUNDA", "FUNDB")], swap) == ("account", "account_per_folio")


def test_folios_on_some_accounts_only_say_neither_kind() -> None:
    some = [MANY, folio("11", "FUNDA")]
    kept = kept_accounts(some, MARKS, ("USD",), parents(some), ())["Harbor"]
    assert kind_of(kept) is None
    assert read(some) == (UNCLEAR, "folio_on_some")
    # a money account with no folio does not make a fund house a broker
    fund_house = [folio("11", "FUNDA"), acct("Assets:IN:MF:Cash", "USD")]
    kinds: list[tuple[list[AccountFacts], Kind | None]] = [([MANY, CASH], "broker"), (fund_house, "fund_house")]
    for accounts, kind in kinds:
        assert kind_of(kept_accounts(accounts, MARKS, ("USD",), parents(accounts), ())["Harbor"]) == kind


@pytest.mark.parametrize(
    ("layouts", "want"),
    [
        ([], ("none", "no_accounts")),
        (["unclear", "unclear"], ("unclear", "all_unclear")),
        (["account", "unclear", "account"], ("account", "all_one_way")),
        (["account", "holding"], ("mixed", "several_ways")),
        (["account", "account_and_cash"], ("mixed", "several_ways")),
        (["mixed", "account"], ("mixed", "several_ways")),
        (["mixed"], ("mixed", "several_ways")),
    ],
)
def test_across_a_kind(layouts: list[Layout], want: tuple[str, str]) -> None:
    got = over_kind(layouts)
    assert (got.layout, got.why) == want
