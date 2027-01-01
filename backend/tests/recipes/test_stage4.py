"""The checker's stage 4, the catalog, and the tokens and links of a visualization (B-core B.3 stages 3-4; S2502, BC2).

Spec: B.3 stage 4: "every `fn`, …, viz, chart type, format, generator, `optionsFrom` source, page and query key, theme
token exists; `args` … validate against their schemas; dropped items are errors naming `replaced_by`; deprecated ones
warnings." Stage 3: "`select` links name what exists" (carried from BC1 on BL-2500, S2500 V1-F9). B.1 "Templates":
"`{{params.x}}` … (titles, link values, `args`; a whole-value token keeps the parameter's type); `{{period.from}}`,
`{{period.to}}` (titles, link values, `args`); `{{row.x}}`, `{{column.key}}`, `{{column.from}}`, `{{column.to}}`,
`{{value}}` (link values only); `{{theme.…}}` (colour fields only) … `helpText` and `emptyText` take `{{params.…}}` and
`{{period.…}}` …; `noteTexts` and `readoutLinks[].label` also take `{{row.…}}`". B.1 "Links": the `transactions` page
"with the Transactions URL's names", `dashboard` "with `tab` and the target dashboard's parameter names". B.9 tokens.
Words: Part A 1 ("cash_instruments is no longer in Finzytrack. Use a ledger step with …"; "budget_for_range still works
in Finzytrack 0.4 and will be removed in a later version. Use a ledger step with the "budget" measure, or choose Update
this dashboard."). Each refusal sits beside what must pass (EP-29).
"""

from __future__ import annotations

from typing import Any

import pytest

from app.measures.facts import BOUNDS
from app.recipes.catalog.registry import SECTIONS, catalog
from app.recipes.usecases.check import check_text, check_value
from tests.recipes.support import found, month, text_of

pytestmark = [pytest.mark.cap("CAP-DASH-VALIDATION")]

W = "/widgets/0"
S = f"{W}/steps/1"
V = f"{W}/visualization"


def with_fn(fn: str, args: dict[str, Any] | None = None, inputs: list[str] | None = None) -> dict[str, Any]:
    doc = month()
    step: dict[str, Any] = {"id": "f", "kind": "fn", "fn": fn, "inputs": ["main"] if inputs is None else inputs}
    if args is not None:
        step["args"] = args
    doc["widgets"][0]["steps"].append(step)
    return doc


def issues(doc: object) -> list[tuple[str, str, str]]:
    return [(one.code.value, one.path, one.severity) for one in check_text(text_of(doc)).issues]


# -- functions ---------------------------------------------------------------------------------------------------------


def test_a_known_function_with_its_arguments_has_no_issue() -> None:
    assert issues(with_fn("groupBy", {"key": ["currency"], "sum": ["amount"]})) == []
    assert issues(with_fn("sortBy", {"field": "amount", "order": "desc"})) == []
    assert issues(with_fn("firstRow")) == []
    assert issues(with_fn("limit", {"count": 5})) == []
    assert issues(with_fn("where", {"field": "currency", "in": ["USD", "EUR"]})) == []


def test_an_unknown_function_is_named_with_its_near_miss_and_its_arguments_are_not_judged() -> None:
    checked = check_text(text_of(with_fn("gropBy", {"anything": 1})))
    assert [(one.code.value, one.path, one.suggestion) for one in checked.issues] == [
        ("UNKNOWN_NAME", f"{S}/fn", "groupBy")
    ]
    assert dict(checked.issues[0].args) == {"name": "gropBy", "what": "function"}


def test_an_unknown_function_never_gets_a_dropped_one_as_its_near_miss() -> None:
    """S2502 V5: the near-miss is chosen among the functions that run; `nne` is one edit from the dropped `none`."""
    (one,) = [i for i in check_text(text_of(with_fn("nne"))).issues if i.code.value == "UNKNOWN_NAME"]
    assert one.suggestion is None
    (two,) = [i for i in check_text(text_of(with_fn("limt"))).issues if i.code.value == "UNKNOWN_NAME"]
    assert two.suggestion == "limit"


def test_a_dropped_function_is_an_error_naming_what_to_use() -> None:
    (one,) = check_text(text_of(with_fn("cash_instruments", {}, inputs=[]))).issues
    assert (one.code.value, one.path, one.severity) == ("DROPPED", f"{S}/fn", "error")
    assert one.args["name"] == "cash_instruments"
    assert "ledger step" in str(one.args["instead"])
    assert '"balance"' in str(one.args["instead"])


def test_none_is_dropped_its_step_read_through() -> None:
    (one,) = check_text(text_of(with_fn("none"))).issues
    assert (one.code.value, one.severity) == ("DROPPED", "error")


def test_budget_for_range_still_runs_with_a_warning_naming_the_budget_measure() -> None:
    doc = with_fn("budget_for_range", {"from": "{{period.from}}", "to": "{{period.to}}"}, inputs=[])
    (one,) = check_text(text_of(doc)).issues
    assert (one.code.value, one.path, one.severity) == ("DEPRECATED", f"{S}/fn", "warning")
    assert '"budget" measure' in str(one.args["instead"])
    assert "Update this dashboard" in str(one.args["instead"])


@pytest.mark.parametrize(
    ("fn", "args", "expected"),
    [
        pytest.param(
            "sortBy",
            {"feild": "a"},
            [("UNKNOWN_KEY", f"{S}/args/feild"), ("MISSING_KEY", f"{S}/args/field")],
            id="unknown argument",
        ),
        pytest.param("pluck", {}, [("MISSING_KEY", f"{S}/args/field")], id="missing argument"),
        pytest.param("limit", {"count": "five"}, [("BAD_VALUE", f"{S}/args/count")], id="wrong type"),
        pytest.param("sortBy", {"field": "a", "order": "up"}, [("BAD_VALUE", f"{S}/args/order")], id="wrong enum"),
        pytest.param("groupBy", {"key": "a", "sum": "b"}, [("BAD_VALUE", f"{S}/args/sum")], id="sum is a list"),
    ],
)
def test_a_functions_arguments_are_checked_against_its_schema(
    fn: str, args: dict[str, Any], expected: list[tuple[str, str]]
) -> None:
    assert [(c, p) for c, p, _ in issues(with_fn(fn, args))] == expected


def test_an_unknown_argument_gets_its_near_miss() -> None:
    (one,) = [i for i in check_text(text_of(with_fn("sortBy", {"feild": "a"}))).issues if i.code.value == "UNKNOWN_KEY"]
    assert one.suggestion == "field"


def test_a_whole_value_token_stands_for_a_typed_argument() -> None:
    doc = with_fn("limit", {"count": "{{params.n}}"})
    doc["widgets"][0]["params"] = [{"name": "n", "type": "number", "default": 5}]
    assert issues(doc) == []
    doc = with_fn("envelopeRollover", {"reset": "{{params.fresh}}", "resetFrom": "{{period.from}}"}, ["main", "main"])
    doc["widgets"][0]["params"] = [{"name": "fresh", "type": "boolean", "default": False}]
    assert issues(doc) == []


def test_a_token_with_text_around_it_is_text_not_a_typed_value() -> None:
    doc = with_fn("limit", {"count": "{{params.n}} rows"})
    doc["widgets"][0]["params"] = [{"name": "n", "type": "number", "default": 5}]
    assert [(c, p) for c, p, _ in issues(doc)] == [("BAD_VALUE", f"{S}/args/count")]


def test_a_text_argument_built_from_tokens_is_read_and_its_form_waits_for_the_run() -> None:
    """S2502 V2: B.1 substitutes `{{params.x}}` in `args`; text around a token makes text, so a date or a choice (both
    text) may be built from tokens and is checked after substitution (the run's, BC6a); a number may not (v0.3
    widget-gallery: `"from": "{{params.year}}-01-01"`)."""
    year = {"from": "{{params.year}}-01-01", "to": "{{params.year}}-12-31"}
    assert [(c, p) for c, p, s in issues(with_fn("budget_for_range", year, [])) if s == "error"] == []
    order = with_fn("pivot", {"sortRowsBy": "{{params.order}}_desc"})
    order["widgets"][0]["params"] = [{"name": "order", "type": "select", "default": "total"}]
    assert issues(order) == []
    assert issues(with_fn("pivot", {"sortRowsBy": "{{params.year}}"})) == []
    # with no token, the form is checked here
    bad = with_fn("budget_for_range", {"from": "2026-1-1", "to": "2026-12-31"}, [])
    assert [(c, p) for c, p, s in issues(bad) if s == "error"] == [("BAD_VALUE", f"{S}/args/from")]
    assert [(c, p) for c, p, _ in issues(with_fn("pivot", {"sortRowsBy": "total"}))] == [
        ("BAD_VALUE", f"{S}/args/sortRowsBy")
    ]
    # a display format is for texts that are shown: the run refuses it in an argument, and so does this (S2513 F5)
    shown = with_fn("pivot", {"sortRowsBy": "{{params.year:short}}"})
    assert [(c, p) for c, p, _ in issues(shown)] == [("BAD_VALUE", f"{S}/args/sortRowsBy")]
    # a text that only looks like a token is not one
    assert [(c, p) for c, p, _ in issues(with_fn("pivot", {"sortRowsBy": "{{x"}))] == [
        ("BAD_VALUE", f"{S}/args/sortRowsBy")
    ]


@pytest.mark.parametrize(
    ("fn", "inputs"),
    [("groupBy", ["main", "main"]), ("joinBudgetActual", ["main"]), ("sortBy", [])],
    ids=["one too many", "one too few", "none"],
)
def test_a_function_reads_exactly_its_inputs(fn: str, inputs: list[str]) -> None:
    doc = with_fn(
        fn, {"key": "a", "sum": ["b"]} if fn == "groupBy" else {"field": "a"} if fn == "sortBy" else {}, inputs
    )
    assert [(c, p) for c, p, _ in issues(doc)] == [("BAD_VALUE", f"{S}/inputs")]


# -- generators and sources --------------------------------------------------------------------------------------------


def test_a_generator_is_known_and_takes_its_arguments() -> None:
    doc = month()
    doc["params"][0]["default"] = {"$gen": "currentYer"}
    doc["params"][1]["options"] = {"$gen": "monthOptions", "fromat": "short"}
    checked = check_text(text_of(doc))
    assert [(one.code.value, one.path, one.suggestion) for one in checked.issues] == [
        ("UNKNOWN_NAME", "/params/0/default/$gen", "currentYear"),
        ("UNKNOWN_KEY", "/params/1/options/fromat", "format"),
    ]


def test_a_generator_gives_a_value_or_a_list_and_stands_where_that_goes() -> None:
    doc = month()
    doc["params"][0]["default"] = {"$gen": "monthOptions"}
    doc["params"][1]["options"] = {"$gen": "currentMonth"}
    assert [(c, p) for c, p, _ in issues(doc)] == [
        ("BAD_VALUE", "/params/0/default/$gen"),
        ("BAD_VALUE", "/params/1/options/$gen"),
    ]


def test_generator_arguments_are_typed() -> None:
    doc = month()
    doc["params"][0]["options"] = {"$gen": "yearRange", "count": "5"}
    doc["params"][1]["default"] = {"$gen": "today", "format": "week"}
    assert [(c, p) for c, p, _ in issues(doc)] == [
        ("BAD_VALUE", "/params/0/options/count"),
        ("BAD_VALUE", "/params/1/default/format"),
    ]


def test_an_options_source_is_one_the_catalog_has() -> None:
    doc = month()
    doc["params"][0]["optionsFrom"] = "yaers"
    checked = check_text(text_of(doc))
    assert [(one.code.value, one.path, one.suggestion) for one in checked.issues] == [
        ("UNKNOWN_NAME", "/params/0/optionsFrom", "years")
    ]


def test_a_generators_argument_takes_no_token() -> None:
    """S2513 F7: a parameter never reads another one."""
    for currencies, wanted in ((["USD"], []), (["USD", "{{params.year}}"], [("BAD_VALUE", "currencies/1")])):
        doc = month()
        made = {"$gen": "currencyOptions", "currencies": currencies}
        doc["params"].append({"name": "c", "type": "select", "options": made})
        assert [(c, p.removeprefix("/params/2/options/")) for c, p, _ in issues(doc)] == wanted


# -- theme tokens ------------------------------------------------------------------------------------------------------


def test_a_theme_token_works_in_a_colour_setting_and_must_exist() -> None:
    doc = month()
    doc["widgets"][0]["visualization"]["iconColor"] = "{{theme.series.incme}}"
    checked = check_text(text_of(doc))
    assert [(one.code.value, one.path, one.suggestion) for one in checked.issues] == [
        ("UNKNOWN_NAME", f"{V}/iconColor", "series.income")
    ]
    doc["widgets"][0]["visualization"]["iconColor"] = "#336699"
    assert issues(doc) == []


def test_a_theme_token_outside_a_colour_setting_is_refused() -> None:
    doc = month()
    doc["widgets"][0]["visualization"]["emptyText"] = "{{theme.brand}}"
    assert [(c, p) for c, p, _ in issues(doc)] == [("BAD_VALUE", f"{V}/emptyText")]


# -- links -------------------------------------------------------------------------------------------------------------


def link_doc(link: dict[str, Any]) -> dict[str, Any]:
    doc = month()
    doc["widgets"][0]["visualization"]["clickLink"] = link
    return doc


def test_a_transactions_link_takes_only_the_transactions_urls_names() -> None:
    doc = link_doc({"page": "transactions", "query": {"accountContain": "Income"}})
    checked = check_text(text_of(doc))
    assert [(one.code.value, one.path, one.suggestion) for one in checked.issues] == [
        ("UNKNOWN_KEY", f"{V}/clickLink/query/accountContain", "accountContains")
    ]


def test_a_dashboard_link_names_its_tab() -> None:
    assert issues(link_doc({"page": "dashboard", "query": {"tab": "year-summary", "year": "{{row.year}}"}})) == []
    assert [(c, p) for c, p, _ in issues(link_doc({"page": "dashboard", "query": {"year": "2026"}}))] == [
        ("MISSING_KEY", f"{V}/clickLink/query/tab")
    ]


def test_an_accounts_link_and_kind_roots() -> None:
    assert issues(link_doc({"page": "accounts", "query": {"focus": "{{row.account}}"}})) == []
    query = {"account": {"$kind": "Income"}, "dateFrom": "{{period.from}}"}
    assert issues(link_doc({"page": "transactions", "query": query})) == []


@pytest.mark.parametrize(
    ("link", "key"),
    [
        ({"page": "transactions", "query": {"dateFrom": {"$kind": "Income"}}}, "dateFrom"),
        ({"page": "transactions", "query": {"accountContains": {"$kind": "Income"}}}, "accountContains"),
        ({"page": "transactions", "query": {"currency": {"$kind": "Income"}}}, "currency"),
        ({"page": "accounts", "query": {"focus": {"$kind": "Income"}}}, "focus"),
        ({"page": "dashboard", "query": {"tab": {"$kind": "Income"}}}, "tab"),
        ({"page": "dashboard", "query": {"tab": "t", "account": {"$kind": "Income"}}}, "account"),
    ],
    ids=["dateFrom", "accountContains", "currency", "accounts focus", "dashboard tab", "dashboard account"],
)
def test_kind_is_taken_only_as_a_transactions_links_account(link: dict[str, Any], key: str) -> None:
    """S2502 V1: B.1 "a link's `account` may be `{"$kind": …}`"; B-boards B.8 item 19 (a): the link builder writes it as
    the Transactions URL's `account` (or `accountType`). Anywhere else it is a wrong value, once, at its key."""
    assert [(c, p) for c, p, _ in issues(link_doc(link))] == [("BAD_VALUE", f"{V}/clickLink/query/{key}")]
    assert issues(link_doc({"page": "transactions", "query": {"account": {"$kind": "Income"}}})) == []
    # a key the page lacks is its own issue, once
    unknown = link_doc({"page": "transactions", "query": {"acount": {"$kind": "Income"}}})
    assert [(c, p) for c, p, _ in issues(unknown)] == [("UNKNOWN_KEY", f"{V}/clickLink/query/acount")]


def test_kind_elsewhere_is_refused_in_a_menu_a_column_and_a_series_too() -> None:
    bad = {"page": "transactions", "query": {"dateTo": {"$kind": "Expenses"}}}
    doc = month()
    doc["widgets"][0]["visualization"] = {
        "type": "chart",
        "chartType": "bar",
        "seriesClickLinks": {"A": bad, "B": {"links": [{"label": "x", "link": bad}]}},
        "readoutLinks": [{"label": "y", "link": bad}],
    }
    assert sorted(p for c, p, _ in issues(doc) if c == "BAD_VALUE") == sorted(
        [
            f"{V}/seriesClickLinks/A/query/dateTo",
            f"{V}/seriesClickLinks/B/links/0/link/query/dateTo",
            f"{V}/readoutLinks/0/link/query/dateTo",
        ]
    )


def test_BL2500_a_select_link_names_a_parameter_in_scope() -> None:
    """S2500 V1-F9's must-not-pass: a `{select: {param: …}}` naming no parameter of its scope is `UNKNOWN_REF`."""
    doc = link_doc({"select": {"year": "{{row.year}}", "acount": "{{row.account}}"}})
    checked = check_text(text_of(doc))
    assert [(one.code.value, one.path, dict(one.args)) for one in checked.issues] == [
        ("UNKNOWN_REF", f"{V}/clickLink/select/acount", {"name": "acount", "what": "parameter"})
    ]
    doc["widgets"][0]["params"] = [{"name": "acount", "type": "select"}]
    assert issues(doc) == []


def test_a_select_link_in_a_menu_a_column_and_a_series_is_checked_too() -> None:
    doc = month()
    bad = {"select": {"gone": "x"}}
    doc["widgets"][0]["visualization"] = {
        "type": "table",
        "columns": [{"key": "a", "label": "A", "link": bad}],
    }
    doc["widgets"].append(
        {
            "id": "c",
            "title": "C",
            "area": "2 / 1 / 3 / 5",
            "output": "main",
            "steps": [{"id": "main2", "kind": "sql", "sql": "SELECT 1"}],
            "visualization": {
                "type": "chart",
                "chartType": "bar",
                "seriesClickLinks": {"A": bad, "B": {"links": [{"label": "x", "link": bad}]}},
                "readoutLinks": [{"label": "y", "link": bad}],
            },
        }
    )
    doc["widgets"][1]["output"] = "main2"
    assert sorted(p for c, p, _ in issues(doc) if c == "UNKNOWN_REF") == sorted(
        [
            f"{V}/columns/0/link/select/gone",
            "/widgets/1/visualization/seriesClickLinks/A/select/gone",
            "/widgets/1/visualization/seriesClickLinks/B/links/0/link/select/gone",
            "/widgets/1/visualization/readoutLinks/0/link/select/gone",
        ]
    )


# -- tokens in a visualization's texts ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("place", "value", "ok"),
    [
        pytest.param(
            "clickLink",
            {"page": "transactions", "query": {"accountContains": "{{row.account}}"}},
            True,
            id="row in a link value",
        ),
        pytest.param(
            "clickLink",
            {"page": "transactions", "query": {"dateFrom": "{{column.from}}"}},
            True,
            id="column in a link value",
        ),
        pytest.param(
            "clickLink", {"page": "transactions", "query": {"search": "{{value}}"}}, True, id="value in a link value"
        ),
        pytest.param(
            "clickLink",
            {"page": "transactions", "query": {"currency": "{{params.gone}}"}},
            False,
            id="an unknown param in a link value",
        ),
        pytest.param(
            "clickLink",
            {"page": "transactions", "query": {"currency": "{{theme.brand}}"}},
            False,
            id="theme in a link value",
        ),
        pytest.param("emptyText", "Nothing in {{period.from}} for {{params.year}}", True, id="emptyText period"),
        pytest.param("emptyText", "Nothing for {{row.account}}", False, id="row in emptyText"),
        pytest.param("noteTexts", {"DIVISOR_ZERO": "No income in {{row.currency}}"}, True, id="row in a note text"),
        pytest.param("secondaryLabel", "YTD {{params.year}}", False, id="a label shown as written"),
        pytest.param("amountField", "{{row.x}}", False, id="a field name"),
        pytest.param(
            "links",
            [{"label": "Open {{row.x}}", "link": {"select": {"year": "1"}}}],
            False,
            id="row in a kpi menu label",
        ),
        pytest.param(
            "links",
            [{"label": "Show {{params.year}}", "link": {"select": {"year": "1"}}}],
            False,
            id="params in a kpi menu label",
        ),
        pytest.param(
            "links",
            [{"label": "Show {{period.from}}", "link": {"select": {"year": "1"}}}],
            False,
            id="period in a kpi menu label",
        ),
    ],
)
def test_tokens_in_a_visualizations_texts_stand_only_where_they_mean_something(
    place: str, value: object, ok: bool
) -> None:
    doc = month()
    doc["widgets"][0]["visualization"][place] = value
    assert (issues(doc) == []) is ok, issues(doc)


def test_a_series_menu_label_holds_no_token_and_a_readout_label_takes_params_period_and_row() -> None:
    """S2502 V6: B.1 names `readoutLinks[].label` (with `noteTexts`) as taking `{{row.…}}` "also", beside `helpText`'s
    and `emptyText`'s params and period; a kpi's or a series' menu label is not named, so it holds none."""
    menu = [{"label": "Show {{params.year}}", "link": {"select": {"year": "1"}}}]
    doc = month()
    viz = {"type": "chart", "chartType": "bar", "seriesClickLinks": {"A": {"links": menu}}}
    doc["widgets"][0]["visualization"] = viz
    assert [(c, p) for c, p, _ in issues(doc)] == [("BAD_VALUE", f"{V}/seriesClickLinks/A/links/0/label")]
    label = "{{params.year}} from {{period.from}}: {{row.m}}"
    doc["widgets"][0]["visualization"] = {
        "type": "chart",
        "chartType": "bar",
        "readoutLinks": [{"label": label, "link": {"select": {"year": "1"}}}],
    }
    assert issues(doc) == []


def test_a_readout_link_label_takes_row_tokens() -> None:
    doc = month()
    doc["widgets"][0]["visualization"] = {
        "type": "chart",
        "chartType": "bar",
        "readoutLinks": [{"label": "Open {{row.period_month_name}}", "link": {"select": {"month": "{{row.m}}"}}}],
    }
    assert issues(doc) == []


def test_the_value_form_gives_the_same_issues() -> None:
    doc = with_fn("gropBy")
    assert [(one.code, one.path) for one in check_value(doc).issues] == [
        (one.code, one.path) for one in check_text(text_of(doc)).issues
    ]


def test_month_summary_still_has_no_issue() -> None:
    assert found(month()) == []


@pytest.mark.parametrize("args", ["absent", None], ids=["no args", "args null"])
def test_a_function_with_required_arguments_and_none_given_names_each_missing_one(args: object) -> None:
    doc = with_fn("pluck")
    if args is None:
        doc["widgets"][0]["steps"][1]["args"] = None
    assert [(c, p) for c, p, _ in issues(doc)] == [("MISSING_KEY", f"{S}/args/field")]


def test_a_colour_takes_theme_tokens_only_and_another_token_is_a_wrong_value_not_an_unknown_colour() -> None:
    doc = month()
    doc["widgets"][0]["visualization"]["iconColor"] = "{{params.year}}"
    assert [(c, p) for c, p, _ in issues(doc)] == [("BAD_VALUE", f"{V}/iconColor")]


@pytest.mark.parametrize("token", ["{{rows.account}}", "{{row.}}", "{{values}}", "{{column.keys}}"])
def test_a_link_token_is_one_of_its_names_never_a_longer_word(token: str) -> None:
    doc = link_doc({"page": "transactions", "query": {"search": token}})
    assert [(c, p) for c, p, _ in issues(doc)] == [("BAD_VALUE", f"{V}/clickLink/query/search")]


# -- dates -------------------------------------------------------------------------------------------------------------

FN_DATES = [
    ("joinBudgetActual", "periodStart", 2),
    ("joinBudgetActual", "periodEnd", 2),
    ("envelopeRollover", "resetFrom", 2),
    ("envelopeBalances", "resetFrom", 2),
    ("budget_for_range", "from", 0),
    ("budget_for_range", "to", 0),
]
LEDGER_DATES: list[tuple[str, ...]] = [
    ("as_of",),
    ("from",),
    ("to",),
    *((holder, "meta", "maturity-date", b) for holder in ("accounts", "where") for b in BOUNDS),
    ("accounts", "meta", "maturity-date"),
    ("where", "meta", "maturity-date"),
]


def date_places(name: str, schema: dict[str, Any]) -> list[str]:
    """Each property of a catalog entry's JSON Schema that takes a written date, as `<entry>.<model>.<key>`."""
    out: list[str] = []
    models = {name: schema, **schema.get("$defs", {})}
    for model, one in models.items():
        for key, value in one.get("properties", {}).items():
            if any(str(arm.get("pattern", "")).startswith("^[0-9]{4}-") for arm in value.get("anyOf", [value])):
                out.append(f"{name}.{model}.{key}")
    return sorted(out)


def test_the_dates_tested_are_all_the_catalog_has() -> None:
    """The inventory is the catalog's own schemas, so a new date argument fails here until it is tested below."""
    entries = [e for name in SECTIONS for e in catalog().section(name) if e.args is not None]
    found = [place for e in entries for place in date_places(e.name, e.args or {})]
    fns = [f"{fn}.{fn}.{key}" for fn, key, _ in FN_DATES]
    step = ["ledger.ledger." + key for key in ("as_of", "from", "to")] + [f"ledger.Dates.{b}" for b in BOUNDS]
    assert sorted(found) == sorted(fns + step)


def date_issues(step: dict[str, Any]) -> list[tuple[str, str, object]]:
    doc = month()
    doc["steps"] = [step]
    found = check_text(text_of(doc)).issues
    return [(i.code.value, i.path, i.args.get("rule")) for i in found if i.severity == "error"]


@pytest.mark.parametrize("day", ["2026-02-30", "2025-02-29", "2026-13-01", "2026-00-10", "0000-01-01"])
def test_a_day_the_calendar_does_not_have_is_refused_wherever_the_catalog_has_a_date(day: str) -> None:
    """S2535 (BR-30, BL-2506)."""
    for fn, key, inputs in FN_DATES:
        need = {} if key == "to" or fn != "budget_for_range" else {"to": "2026-12-31"}
        step = {"id": "s", "kind": "fn", "fn": fn, "inputs": ["main"] * inputs, "args": {**need, key: day}}
        if not inputs:
            del step["inputs"]
        assert ("BAD_VALUE", f"/steps/0/args/{key}", "the calendar has no such day") in date_issues(step), (fn, key)
        step["args"] = {**need, key: "2024-02-29"}
        assert [one for one in date_issues(step) if "/args" in one[1]] == [], (fn, key)
    for place in LEDGER_DATES:
        assert [path for _, path, _ in date_issues(ledger_at(place, day))] == [ledger_path(place)], place
        assert date_issues(ledger_at(place, "2024-02-29")) == [], place


def ledger_at(place: tuple[str, ...], day: str) -> dict[str, Any]:
    spec: dict[str, Any] = {"measure": "balance" if place[0] == "as_of" else "flow"}
    at = spec
    for key in place[:-1]:
        at = at.setdefault(key, {})
    at[place[-1]] = day
    return {"id": "s", "kind": "ledger", "ledger": spec}


def ledger_path(place: tuple[str, ...]) -> str:
    """A value of a date key is judged with its key's other values, at `meta`."""
    return "/steps/0/ledger/" + "/".join(place[:2] if place[-1] == "maturity-date" else place)
