"""An SQL amount its author marks as a balance of a day (S2530; BL-2537; B-core B.1 `columns`, B.4 "What adds up"). The
owner, 2026-12-31, asked whether "never add balances of different days" also covers balances from someone's own SQL:
"A", the author can mark it, then the rule applies; an unmarked amount is still added. Figures by hand."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from app.recipes.catalog.registry import catalog
from tests.recipes.contained_support import ran_as_agent
from tests.recipes.ledger_support import rig as rig_of
from tests.recipes.ledger_support import step
from tests.recipes.ledger_support import table as ledger_table
from tests.recipes.run_support import Rig, board, card, codes, fn, said, sql
from tests.recipes.sums_support import SPENDING

pytestmark = [
    pytest.mark.op("dashboards.run"),
    pytest.mark.cap("CAP-TX-GROUPBY"),
    pytest.mark.cap("CAP-TX-APPENDTOTAL"),
    pytest.mark.cap("CAP-TX-RUNNINGSUM"),
    pytest.mark.cap("CAP-TX-PIVOT"),
]

type Row = tuple[str | None, ...]

HEAD = ("account", "day", "currency", "held")
OWNERS: tuple[Row, ...] = (
    ("Bank", "2026-01-31", "USD", "1000"),
    ("Bank", "2026-02-28", "USD", "1100"),
    ("Bank", "2026-03-31", "USD", "1200"),
)
"""The owner's own example: 3,300 is money nobody ever had."""
CASH: tuple[Row, ...] = (("Cash", "2026-01-31", "USD", "50"), ("Cash", "2026-02-28", "USD", "60"))
MARKED = {"held": ["money:currency", "day:day"]}
UNMARKED = {"held": "money:currency"}


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def text(rows: tuple[Row, ...], names: tuple[str, ...] = HEAD) -> str:
    def cell(one: str | None) -> str:
        return "NULL" if one is None else "'" + one.replace("'", "''") + "'"

    def name(one: str) -> str:
        return '"' + one.replace('"', '""') + '"'

    head, *more = rows
    first = "SELECT " + ", ".join(f"{cell(c)} AS {name(n)}" for c, n in zip(head, names, strict=True))
    return " UNION ALL ".join([first, *("SELECT " + ", ".join(map(cell, row)) for row in more)])


def query(rows: tuple[Row, ...] = OWNERS, columns: dict[str, Any] = MARKED) -> dict[str, Any]:
    return sql("q", text(rows), columns=columns)


CALLS: dict[str, dict[str, Any]] = {
    "groupBy": {"key": "account", "sum": ["held"]},
    "appendTotal": {"field": "held"},
    "runningSum": {"fields": ["held"], "orderBy": "day"},
}
PIVOT: dict[str, Any] = {"type": "pivot"}


def table(r: Rig, rows: tuple[Row, ...], columns: dict[str, Any] = MARKED, **args: Any) -> dict[str, Any]:
    made = fn("p", "pivot", "q", **({"rowField": "account", "columnField": "day", "valueField": "held"} | args))
    (got,) = r.run(board(card("c", query(rows, columns), made, visualization=PIVOT)))["widgets"]
    assert got["status"] == "ok", got["issues"]
    return got["frame"]["pivot"]


# -- the owner's rule --------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", CALLS)
def test_a_marked_balance_is_never_added_over_two_days(rig: Rig, name: str) -> None:
    doc = board(card("c", query(), fn("f", name, "q", **CALLS[name])), card("fine", query()))
    for more in ({}, {"check_only": True}):
        got, fine = rig.run(doc, **more)["widgets"]
        assert (got["status"], codes(got), fine["status"]) == ("error", ["NOT_ADDITIVE"], "ok")
    assert '"held" is what is held on one day, and these rows are of different days' in said(got["issues"][0])


@pytest.mark.parametrize("name", CALLS)
def test_an_unmarked_amount_is_added_over_all_rows(rig: Rig, name: str) -> None:
    """The author's word, as before: a sum of purchases has a date in every row too."""
    got = rig.card(query(columns=UNMARKED), fn("f", name, "q", **CALLS[name]))
    assert (got["status"], got["issues"]) == ("ok", [])
    assert "3300" in got["frame"]["rows"][-1]


@pytest.mark.parametrize("name", CALLS)
def test_marked_balances_of_one_day_add_up(rig: Rig, name: str) -> None:
    rows = (OWNERS[0], CASH[0])
    call = {**CALLS[name], **({"key": "currency"} if name == "groupBy" else {})}
    got = rig.card(query(rows), fn("f", name, "q", **call))
    assert (got["status"], got["issues"]) == ("ok", [])
    assert "1050" in got["frame"]["rows"][-1]


def test_a_pivot_has_each_months_total_and_none_across_the_months(rig: Rig) -> None:
    got = table(rig, (*OWNERS, *CASH))
    assert (got["row_totals"], got["column_totals"]) == (False, True)
    (total,) = got["totals"]
    assert ([one["value"] for one in total["cells"]], total["total"]) == (["1050", "1160", "1200"], None)
    assert [one["total"] for one in got["rows"]] == [None, None]
    assert table(rig, (*OWNERS, *CASH), UNMARKED)["totals"][0]["total"] == "3410"


def test_money_that_moved_is_not_shown_twice(rig: Rig) -> None:
    """S2526 F2, from SQL: one row a line, of two days."""
    moved = (("A", "2026-01-31", "USD", "1000"), ("B", "2026-02-28", "USD", "1000"))
    got = table(rig, moved)
    assert ([one["total"] for one in got["rows"]], got["totals"][0]["total"]) == ([None, None], None)
    turned = table(rig, moved, rowField="day", columnField="account")
    assert [one["total"] for one in turned["rows"]] == ["1000", "1000"]
    assert (turned["column_totals"], turned["totals"]) == (False, [])


def test_a_months_name_is_only_a_key(rig: Rig) -> None:
    """Brief, item 4: nothing says that "Jan" is a period of the day, so with two days no total stands."""
    names = ("month", *HEAD)
    source = sql("q", text(tuple(("Jan" if "-01-" in str(r[1]) else "Feb", *r) for r in (OWNERS[0], *CASH)), names),
                 columns=MARKED)  # fmt: skip
    by_name = fn("p", "pivot", "q", rowField="account", columnField="month", valueField="held")
    one = fn("w", "where", "q", field="month", equals="Jan")
    alone = {**by_name, "inputs": ["w"]}
    doc = board(card("two", source, by_name, visualization=PIVOT), card("one", source, one, alone, visualization=PIVOT))
    two, january = (one["frame"]["pivot"] for one in rig.run(doc)["widgets"])
    assert (two["row_totals"], two["column_totals"], two["totals"]) == (False, False, [])
    assert january["totals"][0]["total"] == "1050"


def test_the_mark_goes_with_the_amount(rig: Rig) -> None:
    plucked = rig.card(query(), fn("f", "pluck", "q", field="held"))
    assert [(c["name"], c["day_column"]) for c in plucked["frame"]["columns"]] == [
        ("held", "day"),
        ("currency", None),
        ("day", None),
    ]
    chain = (fn("s", "sortBy", "q", field="held"), fn("p", "pluck", "s", field="held"))
    got = rig.card(query(), *chain, fn("f", "groupBy", "p", key=[], sum=["held"]))
    assert codes(got) == ["NOT_ADDITIVE"]


def test_units_are_marked_the_same_way(rig: Rig) -> None:
    got = rig.card(query(columns={"held": ["units:currency", "day:day"]}), fn("f", "appendTotal", "q", field="held"))
    assert codes(got) == ["NOT_ADDITIVE"]


def test_an_ai_app_is_told_the_day_column(rig: Rig) -> None:
    (got,) = ran_as_agent(rig, board(card("c", query())))["widgets"]
    held = got["frame"]["columns"][3]
    assert (held["type"], held["currency_column"], held["day_column"], held["additive"]) == (
        "money", "currency", "day", True,
    )  # fmt: skip


def test_a_marked_balance_is_treated_as_the_ledger_steps_is(tmp_path: Path) -> None:
    """The same rows, once from the step and once from SQL: every function answers, or refuses, the same."""
    r = rig_of(tmp_path, SPENDING)
    step_ = step("q", measure="balance", by=["account"], every="month", accounts={"under": ["Assets"]},
                 start="2026-01-01", as_of="2026-03-31")  # fmt: skip
    rows = tuple(ledger_table(r.card(step_), "account", "period_to", "currency", "balance"))
    marked = sql("q", text(rows, ("account", "period_to", "currency", "balance")),
                 columns={"balance": ["money:currency", "day:period_to"], "period_to": "date"})  # fmt: skip
    first = fn("w", "where", "q", field="period_to", equals="2026-01-31")
    for name, args in (
        ("groupBy", {"key": "period_to", "sum": ["balance"]}),
        ("groupBy", {"key": "account", "sum": ["balance"]}),
        ("groupBy", {"key": "currency", "sum": ["balance"]}),
        ("appendTotal", {"field": "balance"}),
        ("appendTotal", {"field": "balance", "groupField": "period_to"}),
        ("runningSum", {"fields": ["balance"]}),
        ("pivot", {"rowField": "account", "columnField": "period_to", "valueField": "balance"}),
        ("pivot", {"rowField": "period_to", "columnField": "account", "valueField": "balance"}),
    ):
        shown = {"visualization": PIVOT} if name == "pivot" else {}
        for before in ([], [first]):
            made = fn("f", name, "w" if before else "q", **args)
            theirs, ours = (
                r.run(board(card("c", source, *before, made, **shown)))["widgets"][0] for source in (step_, marked)
            )
            assert (ours["status"], codes(ours)) == (theirs["status"], codes(theirs)), (name, args)
            if theirs["frame"] is None:
                continue
            if name == "pivot":
                for one in (theirs, ours):
                    for column in one["frame"]["pivot"]["columns"]:
                        del column["first_day"], column["last_day"]  # the step says `period_from` too
                assert ours["frame"]["pivot"] == theirs["frame"]["pivot"]
            else:
                shared = [c["name"] for c in ours["frame"]["columns"]]
                assert ledger_table(ours, *shared) == ledger_table(theirs, *shared), (name, args)


# -- the day -----------------------------------------------------------------------------------------------------------


def test_a_mark_that_names_no_column_is_an_error_at_its_place(rig: Rig) -> None:
    got = rig.card(query(columns={"held": ["money:currency", "day:as_of"]}))
    assert [(one["code"], one["path"]) for one in got["issues"]] == [("SHAPE", "/widgets/0/steps/0/columns/held")]
    assert 'gives no column "as_of" to name its day' in said(got["issues"][0])


@pytest.mark.parametrize("day", ["January", "2026-01", "2026-02-30", "31/01/2026", "", " 2026-01-31"])
def test_what_is_no_day_is_an_error_at_its_row(rig: Rig, day: str) -> None:
    """Must not pass: a text taken for a day, or the mark passed over; also in a row without an amount."""
    for held in ("5", None):
        got = rig.card(query((OWNERS[0], ("Bank", day, "USD", held))))
        assert [(one["code"], one["path"]) for one in got["issues"]] == [("SHAPE", "/widgets/0/steps/0/columns/held")]
        words = said(got["issues"][0])
        assert 'row 2 has in "day" no day written YYYY-MM-DD' in words
        assert "January" not in words


def test_an_amount_without_a_day_is_an_error(rig: Rig) -> None:
    got = rig.card(query((OWNERS[0], ("Bank", None, "USD", "5"))))
    assert codes(got) == ["SHAPE"]
    assert 'row 2 has an amount and no day in "day"' in said(got["issues"][0])


def test_a_number_is_no_day(rig: Rig) -> None:
    got = rig.card(sql("q", "SELECT 20260131 AS day, 'USD' AS currency, '5' AS held", columns=MARKED))
    assert codes(got) == ["SHAPE"]


EMPTY: Row = ("Loan", None, "USD", None)
"""An account with no balance yet, as a LEFT JOIN gives it: nothing known, of no day."""


@pytest.mark.parametrize("rows", [(EMPTY, OWNERS[0], CASH[0]), (OWNERS[0], EMPTY, CASH[0])])
def test_a_row_with_no_amount_and_no_day_is_left_out_and_told(rig: Rig, rows: tuple[Row, ...]) -> None:
    """Must not pass: the totals of one day gone, or the row's empty day taken for the total's."""
    grouped = rig.card(query(rows), fn("f", "groupBy", "q", key="currency", sum=["held"]))
    assert grouped["frame"]["rows"] == [["USD", "2026-01-31", "1050"]]
    total = rig.card(query(rows), fn("f", "appendTotal", "q", field="held"))
    assert total["frame"]["rows"][-1] == ["Total", "2026-01-31", "USD", "1050", True]
    running = rig.card(query(rows), fn("f", "runningSum", "q", fields=["held"]))
    assert running["frame"]["rows"][-1][-1] == "1050"
    for got in (grouped, total, running):
        assert [(one["code"], one["args"]) for one in got["issues"]] == [("UNKNOWN_LEFT_OUT", {"count": 1})]
    assert table(rig, rows)["totals"][0]["total"] == "1050"


@pytest.mark.parametrize("name", CALLS)
def test_a_row_of_no_day_never_joins_two_days(rig: Rig, name: str) -> None:
    """Must not pass: a day forgotten because an empty one stood first, or between the two."""
    for rows in ((EMPTY, *OWNERS), (OWNERS[0], EMPTY, OWNERS[1])):
        call: dict[str, Any] = {
            **CALLS[name],
            **({"key": []} if name == "groupBy" else {}),
            **({"orderBy": "currency"} if name == "runningSum" else {}),
        }
        assert codes(rig.card(query(rows), fn("f", name, "q", **call))) == ["NOT_ADDITIVE"]
    first = fn("g", "groupBy", "q", key="account", sum=["held"])
    rows = (("A", None, "USD", None), ("A", "2026-01-31", "USD", "1"), ("B", "2026-02-28", "USD", "2"))
    call: dict[str, Any] = {**CALLS[name], "key": []} if name == "groupBy" else {**CALLS[name]}
    assert codes(rig.card(query(rows), first, fn("f", name, "g", **call)))[:1] == ["NOT_ADDITIVE"]


# -- the written form --------------------------------------------------------------------------------------------------

WRONG: tuple[Any, ...] = (
    ["money:currency"],
    ["money:currency", "day:"],
    ["money:currency", "day"],
    ["money:currency", "date:day"],
    ["day:day", "money:currency"],
    ["money:currency", "day:day", "day:day"],
    ["money:", "day:day"],
    ["number", "day:day"],
    ["text", "day:day"],
    ["date"],
    [],
    "money:",
    "day:day",
    "balance",
)


def checks(r: Rig, doc: dict[str, Any]) -> list[dict[str, Any]]:
    """What the checker says without a run, but for its notes."""
    found = r.post("dashboards.validate", {"document": doc}).json()["data"]["issues"]
    return [one for one in found if one["severity"] != "note"]


@pytest.mark.parametrize("wrong", WRONG, ids=str)
def test_a_wrong_mark_is_a_located_bad_value_that_says_how(rig: Rig, wrong: Any) -> None:
    doc = board(card("c", query(columns={"held": wrong})))
    checked = checks(rig, doc)
    ran = rig.run(doc)["widgets"][0]["issues"]
    for issues in (checked, ran):
        assert [(one["code"], one["path"]) for one in issues] == [("BAD_VALUE", "/widgets/0/steps/0/columns/held")]
        words = said(issues[0])
        assert '["money:<currency column>", "day:<day column>"]' in words
        assert "added over all rows" in words
        assert "…" not in words


@pytest.mark.parametrize("wrong", [None, 5, ""], ids=str)
def test_a_wrong_entry_is_said_of_the_entry_and_never_of_the_list(rig: Rig, wrong: Any) -> None:
    """Must not pass: "it should be text" of the list, which sends the author to an unmarked amount, then added."""
    issues = checks(rig, board(card("c", query(columns={"held": ["money:currency", wrong]}))))
    assert issues
    for one in issues:
        if one["path"] == "/widgets/0/steps/0/columns/held":
            assert '["money:<currency column>", "day:<day column>"]' in said(one)
        else:
            assert one["path"] == "/widgets/0/steps/0/columns/held/1"


def test_a_long_name_of_a_day_leaves_what_is_wrong_to_read(rig: Rig) -> None:
    got = rig.run(board(card("c", query(columns={"held": ["money:currency", "day:" + "d" * 60]}))))["widgets"][0]
    assert said(got["issues"][0]).endswith("to name its day.")


@pytest.mark.parametrize("wrong", [5, None, {"money": "currency"}, ["money:currency", 5]], ids=str)
def test_a_mark_of_a_wrong_shape_is_a_bad_value_too(rig: Rig, wrong: Any) -> None:
    doc = board(card("c", query(columns={"held": wrong})))
    issues = checks(rig, doc)
    assert issues
    assert {one["code"] for one in issues} == {"BAD_VALUE"}
    assert all(one["path"].startswith("/widgets/0/steps/0/columns/held") for one in issues)


@pytest.mark.parametrize(
    ("day", "currency"),
    [
        ("day:x", "day:y"),
        ("a:b", "c"),
        ("a", "b:c"),
        ("a,b", 'c"d'),
        ("::", ":"),
        ("as\nof", "a\nb"),
        ("day:", "money:"),
        ('["x"]', "]"),
        (" ", "\n"),
    ],
)
def test_any_name_can_be_the_day_or_the_currency(rig: Rig, day: str, currency: str) -> None:
    """Each entry holds one name, to its end, so no separator can stand in the wrong one."""
    source = sql("q", text(OWNERS, ("account", day, currency, "held")),
                 columns={"held": [f"money:{currency}", f"day:{day}"]})  # fmt: skip
    shown = rig.card(source)
    assert [(c["currency_column"], c["day_column"]) for c in shown["frame"]["columns"]][3] == (currency, day)
    assert codes(rig.card(source, fn("f", "appendTotal", "q", field="held"))) == ["NOT_ADDITIVE"]


def test_a_type_that_was_right_means_what_it_meant(rig: Rig) -> None:
    """`money:` takes all of its text, `day:` in it too."""
    source = sql("q", text(OWNERS, ("account", "day", "currency, day:day", "held")),
                 columns={"held": "money:currency, day:day"})  # fmt: skip
    got = rig.card(source, fn("f", "appendTotal", "q", field="held"))
    assert (got["status"], got["frame"]["rows"][-1][3]) == ("ok", "3300")


@pytest.mark.parametrize("day", ["held", "currency"])
def test_a_day_has_a_column_of_its_own(rig: Rig, day: str) -> None:
    """Must not pass: two columns of one name in an answer, or a day that is the currency."""
    rows = (("Bank", "2026-01-31", "2026-01-31", None),)
    got = rig.card(query(rows, {"held": ["money:currency", f"day:{day}"]}))
    assert codes(got) == ["SHAPE"]
    assert "a column of its own" in said(got["issues"][0])


def test_a_day_column_of_numbers_is_refused(rig: Rig) -> None:
    """All its cells empty, so none of them says it is no day. Must not pass: that column twice."""
    source = sql("q", "SELECT 'USD' AS currency, NULL AS held, NULL AS n",
                 columns={"held": ["money:currency", "day:n"], "n": "number"})  # fmt: skip
    assert codes(rig.card(source, fn("f", "groupBy", "q", key="currency", sum=["held", "n"]))) == ["BAD_ARG"]


# -- what an author reads ----------------------------------------------------------------------------------------------


def test_the_catalog_says_that_an_unmarked_amount_is_added_over_all_rows() -> None:
    kinds, functions = (
        dict((e.name, e.description) for e in catalog().section(s)) for s in ("step_kinds", "functions")
    )
    assert '["money:<currency column>", "day:<day column>"]' in kinds["sql"]
    for words in (kinds["sql"], *(functions[name] for name in (*CALLS, "pivot"))):
        assert "added over all rows" in words
        assert "balance" in words
        assert '"day:' in words
