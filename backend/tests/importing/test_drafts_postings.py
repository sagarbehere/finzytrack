"""Edits of a line's postings with `import.drafts.update` (`app.importing.edits`, `app.importing.core.session`,
`app.importing.operations`; A-import B.2, B-J11; A-transactions B.2.3's step table; S1526, I6 part P6), over the HTTP
edge, with a real session store and a synthetic mirror (INV-23).

Spec (S1515's brief, E12 and E13; S1526's): `postings` changes, adds and removes a line's postings besides its own,
which has the index 0. Every index and `at` is a place at the revision the caller read, for the whole call. An added
posting states its own account, amount and currency, or is told as missing them. No amount is worked out from another.
A line keeps one posting besides its own. All or nothing.

Must not pass: the statement's own posting edited or removed; an index read after an earlier removal in the same call;
one named twice, or one that is not there; an amount, currency or account nobody stated; the rest balanced.
"""

from __future__ import annotations

import itertools
from pathlib import Path
from typing import Any

import pytest

from app.importing.core.session import fold_draft
from tests.api.support import body
from tests.importing.drafts_support import CHECKING, FOOD, Import
from tests.importing.parse_file_support import ACCOUNTS, LEDGER, META
from tests.importing.session_support import SessionRig

pytestmark = [pytest.mark.op("import.drafts.update"), pytest.mark.cap("CAP-IMP-REVIEW")]

CARD = "Liabilities:Card"


@pytest.fixture
def imp(tmp_path: Path) -> Import:
    return Import(SessionRig(tmp_path, LEDGER, ACCOUNTS, META), tmp_path)


def posting(account: str | None, amount: str | None, currency: str | None = "EUR") -> dict[str, Any]:
    return {"account": account, "amount": amount, "currency": currency}


def edit(imp: Import, *postings: Any, **more: Any) -> Any:
    return imp.ok(edits=[{"draft_id": imp.ids[0], "postings": list(postings), **more}])


def split(imp: Import) -> None:
    """The bakery's 12.50 over three postings."""
    edit(
        imp,
        {"index": 1, "set": {"account": FOOD, "amount": "8.00"}},
        {"add": posting(CARD, "4.00")},
        {"add": posting("Equity:Opening", "0.50")},
    )


def test_a_line_is_split_and_put_together_again(imp: Import) -> None:
    before = imp.lines()
    data = edit(imp, {"index": 1, "set": {"account": FOOD, "amount": "8.00"}}, {"add": posting(None, "4.50")})
    assert data["lines"] == [{"draft_id": imp.ids[0], "needs": ["category"]}]
    line = imp.lines()[0]
    assert line["other"] == [posting(FOOD, "8.00"), posting(None, "4.50")]
    assert (line["anchor"], imp.lines()[1:]) == (before[0]["anchor"], before[1:])
    assert edit(imp, {"index": 2, "set": {"account": CARD}})["lines"][0]["needs"] == []
    edit(imp, {"remove": 2}, {"index": 1, "set": {"amount": "12.50"}, "clear": ["account"]})  # ⌘Z of all of it
    assert imp.lines() == before


def test_nothing_is_balanced_or_filled_in(imp: Import) -> None:
    edit(imp, {"index": 1, "set": {"account": FOOD, "amount": "8.00"}})
    assert imp.lines()[0]["other"] == [posting(FOOD, "8.00")]  # 4.50 short: the save's to refuse (I8)
    assert edit(imp, {"add": {"account": CARD}})["lines"][0]["needs"] == ["details"]
    assert imp.lines()[0]["other"][1] == posting(CARD, None, None)
    assert edit(imp, {"index": 2, "set": {"amount": "4.50"}})["lines"][0]["needs"] == ["details"]  # no currency yet
    assert edit(imp, {"index": 2, "set": {"currency": "EUR"}})["lines"][0]["needs"] == []
    assert edit(imp, {"index": 2, "clear": ["amount"]})["lines"][0]["needs"] == ["details"]


def test_every_index_is_the_one_the_caller_read(imp: Import) -> None:
    split(imp)
    a, b, c = imp.lines()[0]["other"]
    edit(imp, {"remove": 1}, {"index": 2, "set": {"amount": "9.99"}}, {"add": a, "at": 3})
    assert imp.lines()[0]["other"] == [{**b, "amount": "9.99"}, a, c]
    # the same edits in any order are the same change
    edits = [{"remove": 1}, {"index": 2, "set": {"amount": "9.99"}}, {"add": a, "at": 3}]
    line: dict[str, Any] = {"source_id": "s", "other": [a, b, c], "status": {"needs": []}}
    for order in itertools.permutations(edits):
        assert fold_draft(line, {"postings": list(order)})["other"] == [{**b, "amount": "9.99"}, a, c]


def test_an_added_posting_goes_where_it_says_or_last(imp: Import) -> None:
    split(imp)
    a, b, c = imp.lines()[0]["other"]
    one, two = posting(FOOD, "1.00"), posting(FOOD, "2.00")
    edit(imp, {"add": one, "at": 1}, {"add": two}, {"add": two, "at": 1}, {"add": one, "at": 4})
    assert imp.lines()[0]["other"] == [one, two, a, b, c, two, one]


def test_a_removed_posting_comes_back_where_it_was(imp: Import) -> None:
    split(imp)
    held = imp.lines()
    for at, gone in enumerate(held[0]["other"], 1):
        edit(imp, {"remove": at})
        assert gone not in imp.lines()[0]["other"]
        edit(imp, {"add": gone, "at": at})
        assert imp.lines() == held


SHAPES: list[Any] = [
    [],
    [{"index": 0, "set": {"amount": "1.00"}}],  # the statement's own
    [{"remove": 0}],
    [{"add": {"amount": "1.00"}, "at": 0}],
    [{"index": -1, "set": {"amount": "1.00"}}],
    [{"index": 1}],
    [{"index": 1, "set": {}}],
    [{"index": 1, "set": {"account": None}}],
    [{"set": {"amount": "1.00"}}],
    [{"index": 1, "remove": 1}],
    [{"index": 1, "set": {"amount": "1.00"}, "add": {}}],
    [{"index": 1, "set": {"amount": "1.00"}, "at": 1}],
    [{"index": 1, "set": {"amount": "1.00"}, "clear": ["amount"]}],
    [{"at": 1}],
    [{"index": 1, "set": {"amount": "1.00"}}, {"index": 1, "set": {"account": FOOD}}],
    [{"index": 1, "set": {"amount": "1.00"}}, {"remove": 1}],
    [{"remove": 1}, {"remove": 1}],
    *([{"index": n, "set": {"amount": "1.00"}}] for n in (True, "1", 1.0)),
    *([{"add": {}, "at": n}] for n in (True, "1", 1.0)),
    [{"index": 1, "set": {"amount": "1,00"}}],
    [{"index": 1, "set": {"amount": 1.0}}],
    [{"index": 1, "set": {"price": "1.00"}}],
    [{"index": 1, "set": {"account": "A" * 1025}}],
    [{"index": 1, "set": {"currency": "E" * 25}}],
]


def test_an_edit_of_another_shape_is_refused(imp: Import) -> None:
    for postings in SHAPES:
        code, _ = imp.refused(edits=[{"draft_id": imp.ids[0], "postings": postings}])
        assert code == "VALIDATION_FAILED", postings


def test_the_category_is_given_one_way(imp: Import) -> None:
    postings = [{"index": 1, "set": {"account": FOOD}}]
    for change in ({"set": {"account": CARD}}, {"clear": ["account"]}):
        code, _ = imp.refused(edits=[{"draft_id": imp.ids[0], "postings": postings, **change}])
        assert code == "VALIDATION_FAILED"
    assert imp.refused(scope={"all": True, "postings": postings})[0] == "VALIDATION_FAILED"
    edit(imp, *postings, set={"payee": "Bakery"})


def told(r: Any) -> list[tuple[str, str]]:
    assert (r.status_code, body(r)["error"]["code"]) == (422, "VALIDATION_FAILED"), r.text
    return [(i["path"], i["message"]) for i in body(r)["error"]["issues"]]


def test_a_posting_to_remove_is_named_by_a_whole_number(imp: Import) -> None:
    """FR-2, on a line that would keep others: `true` is never the posting 1."""
    split(imp)
    for place in (True, "1", 1.0):
        assert imp.refused(edits=[{"draft_id": imp.ids[0], "postings": [{"remove": place}]}])[0] == "VALIDATION_FAILED"


MISFITS: list[tuple[list[Any], str]] = [
    ([{"index": 2, "set": {"amount": "1.00"}}], "/edits/1/postings/0/index"),
    ([{"add": {}}, {"index": 2, "set": {"amount": "1.00"}}], "/edits/1/postings/1/index"),  # not one just added
    ([{"add": {}}, {"remove": 2}], "/edits/1/postings/1/remove"),
    ([{"add": {}, "at": 3}], "/edits/1/postings/0/at"),
    ([{"remove": 1}], "/edits/1/postings"),  # none left beside the line's own
    ([{"index": 1, "set": {"account": CHECKING}}], "/edits/1/postings/0/set/account"),
    ([{"add": {"account": CHECKING}}], "/edits/1/postings/0/add/account"),
    ([{"index": 1, "set": {"amount": "1.005"}}], "/edits/1/postings/0/set/amount"),
    ([{"index": 1, "set": {"currency": "JPY"}}], "/edits/1/postings/0/set/currency"),
    ([{"add": posting(FOOD, "1.005")}], "/edits/1/postings/0/add/amount"),
]


def test_what_does_not_fit_the_line_is_refused_with_its_place(imp: Import) -> None:
    held = imp.rig.files()
    good = {"draft_id": imp.ids[1], "set": {"payee": "x"}}
    for postings, path in MISFITS:
        r = imp.send(edits=[good, {"draft_id": imp.ids[0], "postings": postings}])
        assert [p for p, _ in told(r)] == [path], postings
    assert imp.rig.files() == held


def test_a_posting_can_be_replaced_in_one_call(imp: Import) -> None:
    edit(imp, {"remove": 1}, {"add": posting(FOOD, "12.50")})
    assert imp.lines()[0]["other"] == [posting(FOOD, "12.50")]


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"account": "Expenses:Fod"}, "ACCOUNT_UNKNOWN"),
        ({"currency": "eur"}, "CURRENCY_UNKNOWN"),
        ({"currency": "EUR\u200b"}, "CURRENCY_UNKNOWN"),
    ],
)
def test_an_account_or_currency_the_books_do_not_know_is_refused(
    imp: Import, change: dict[str, Any], code: str
) -> None:
    for postings in ([{"index": 1, "set": change}], [{"add": change}]):
        found, details = imp.refused(edits=[{"draft_id": imp.ids[0], "postings": postings}])
        assert found == code
        if code == "CURRENCY_UNKNOWN":
            assert details == {"account": None, "stated_in": "request"}


def test_a_split_line_has_no_one_category_until_it_is_put_together(imp: Import) -> None:
    split(imp)
    assert imp.refused(scope={"all": True, "set": {"account": FOOD}})[0] == "SEVERAL_CATEGORIES"
    edit(imp, {"remove": 2}, {"remove": 3})
    imp.ok(scope={"all": True, "set": {"account": FOOD}})
    assert {x["other"][0]["account"] for x in imp.lines()} == {FOOD}


@pytest.mark.error_code("CURRENCY_UNKNOWN")
def test_an_unknown_currency_is_told_with_its_posting_whichever_it_is(imp: Import) -> None:
    """V-1, V-5: the second posting of the second edit."""
    held = imp.rig.files()
    for place, last in (("set", {"index": 1, "set": {"currency": "eur"}}), ("add", {"add": posting(None, "1", "eur")})):
        edits = [
            {"draft_id": imp.ids[1], "postings": [{"add": posting(None, "1.00")}]},
            {"draft_id": imp.ids[0], "postings": [{"add": posting(None, "1.00")}, last]},
        ]
        err = body(imp.send(edits=edits))["error"]
        assert err["code"] == "CURRENCY_UNKNOWN"
        assert [i["path"] for i in err["issues"]] == [f"/edits/1/postings/1/{place}/currency"]
    assert imp.rig.files() == held
