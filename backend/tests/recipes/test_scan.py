"""INV-09's scan of a recipe's texts (B-core B.6, B.3 stage 6; S2503, BC5).

Spec: B.6: "The checker refuses, in any text a recipe holds (titles, help, labels, every string in `visualization` and
its `options`): an HTML tag (`<` followed by a letter, `/` or `!`) or a character reference (`&name;` or `&#…;`; a bare
`&` as in "R&D; travel" passes, **[TR-T30]**), and `javascript:`." "URLs: refused only in option fields the renderer
could fetch (…, and any `url(`); an `image://` value is refused wherever it stands (**[TR-T29]**); a URL in `helpText`
or a title is plain text and passes (**[TR-T30]**)." B.3: codes `MARKUP` and `URL_IN_OPTION`. SQL and BQL take `:name`
and are code: `<` is a comparison there. Each refusal sits beside what must pass (EP-29).
"""

from __future__ import annotations

from typing import Any

import pytest

from app.recipes.usecases.check import check_text, check_value
from tests.recipes.support import errors, month, text_of

pytestmark = [
    pytest.mark.cap("CAP-DASH-OPTIONS-SAFE"),
    pytest.mark.cap("CAP-DASH-VALIDATION"),
    pytest.mark.inv("INV-09"),
]

TITLE = "/widgets/0/title"


def titled(title: str) -> dict[str, Any]:
    doc = month()
    doc["widgets"][0]["title"] = title
    return doc


def codes(doc: dict[str, Any]) -> list[tuple[str, str]]:
    return [(c, p) for c, p in errors(doc) if c in ("MARKUP", "URL_IN_OPTION")]


@pytest.mark.parametrize(
    "text",
    [
        "<b>Income</b>",
        "a<img src=x onerror=alert(1)>",
        "</title>",
        "<!-- x -->",
        "<svg/onload=alert(1)>",
        "<Script>",
        "&lt;script&gt;",
        "&amp;",
        "&#60;",
        "&#x3C;",
        "&#X3c;",
        "javascript:alert(1)",
        "JaVaScRiPt:alert(1)",
        "see &copy; 2026",
    ],
)
def test_markup_is_refused(text: str) -> None:
    assert codes(titled(text)) == [("MARKUP", TITLE)]


@pytest.mark.parametrize(
    "text",
    [
        "R&D; travel",
        "AT&T",
        "&D;",
        "Food & drink",
        "a < b",
        "x<1",
        "<=",
        "<-",
        "< b",
        "&#;",
        "&#x;",
        "&copy",
        "fish&chips;",
        "java script:",
        "https://example.org/help",
        "{{params.year}} income",
        "Income ↑ 5% <",
    ],
)
def test_text_that_is_not_markup_passes(text: str) -> None:
    assert codes(titled(text)) == []


def test_one_issue_per_text_naming_where_the_markup_starts() -> None:
    (one,) = check_text(text_of(titled("Total <b>x</b> and <i>y</i>"))).issues
    assert (one.code.value, one.path, one.args["found"]) == ("MARKUP", TITLE, "<b>x</b> and <i>y</i>")


def test_every_text_is_scanned_wherever_it_stands() -> None:
    doc = month()
    doc["title"] = "<b>"
    doc["description"] = "<b>"
    doc["params"][0]["label"] = "<b>"
    widget = doc["widgets"][0]
    widget["helpText"] = "<b>"
    widget["visualization"]["clickLink"]["query"]["accountContains"] = "<b>"
    widget["steps"][0]["columns"] = {"<b>": "number"}
    assert sorted(codes(doc)) == [
        ("MARKUP", "/description"),
        ("MARKUP", "/params/0/label"),
        ("MARKUP", "/title"),
        ("MARKUP", "/widgets/0/helpText"),
        ("MARKUP", "/widgets/0/steps/0/columns/<b>"),
        ("MARKUP", "/widgets/0/visualization/clickLink/query/accountContains"),
    ]


def test_an_fn_steps_args_are_scanned() -> None:
    doc = month()
    doc["widgets"][0]["steps"].append(
        {"id": "top", "kind": "fn", "fn": "limit", "inputs": ["main"], "args": {"n": 5, "x": "<b>"}}
    )
    assert ("MARKUP", "/widgets/0/steps/1/args/x") in codes(doc)


def test_only_a_steps_own_sql_and_bql_are_code() -> None:
    """A key named `sql` or `bql` elsewhere (an `fn` step's argument, a note text) holds text like any other."""
    doc = month()
    doc["widgets"][0]["steps"].append(
        {"id": "top", "kind": "fn", "fn": "limit", "inputs": ["main"], "args": {"sql": "<b>", "bql": "<i>"}}
    )
    doc["widgets"][0]["visualization"]["noteTexts"] = {"sql": "<b>"}
    assert sorted(codes(doc)) == [
        ("MARKUP", "/widgets/0/steps/1/args/bql"),
        ("MARKUP", "/widgets/0/steps/1/args/sql"),
        ("MARKUP", "/widgets/0/visualization/noteTexts/sql"),
    ]


def test_the_words_sql_and_bql_deeper_in_an_open_map_are_text() -> None:
    """V2: only a step's own place is code; a `ledger` spec, an `fn` step's or a generator's arguments may hold the
    same words at any depth (`steps/<j>/sql` among them), and they are scanned."""
    doc = month()
    doc["widgets"][0]["steps"].append(
        {
            "id": "l",
            "kind": "ledger",
            "ledger": {"steps": [{"sql": "<b>"}, {"bql": "<i>"}], "x": {"steps": {"0": {"sql": "<s>"}}}},
        }
    )
    doc["widgets"][0]["steps"].append(
        {"id": "f", "kind": "fn", "fn": "limit", "inputs": ["main"], "args": {"n": 5, "steps": [{"sql": "<b>"}]}}
    )
    doc["params"][0]["default"] = {"$gen": "civil_date", "steps": [{"bql": "<b>"}]}
    doc["widgets"][0]["visualization"]["noteTexts"] = {"steps": "<b>"}
    found = sorted(codes(doc))
    assert found == [
        ("MARKUP", "/params/0/default/steps/0/bql"),
        ("MARKUP", "/widgets/0/steps/1/ledger/steps/0/sql"),
        ("MARKUP", "/widgets/0/steps/1/ledger/steps/1/bql"),
        ("MARKUP", "/widgets/0/steps/1/ledger/x/steps/0/sql"),
        ("MARKUP", "/widgets/0/steps/2/args/steps/0/sql"),
        ("MARKUP", "/widgets/0/visualization/noteTexts/steps"),
    ]


def test_sql_and_bql_are_code_and_never_scanned() -> None:
    doc = month()
    doc["widgets"][0]["steps"][0]["sql"] = "SELECT currency, amount FROM postings WHERE amount <a AND x</b"
    doc["steps"] = [{"id": "b", "kind": "bql", "bql": "SELECT account WHERE number <b"}]
    assert codes(doc) == []


def test_R2_F3_only_the_key_a_steps_own_kind_names_is_code() -> None:
    """B.6, as the XSS oracle reads it (`test_xss_corpus.code_places`): a step's text is code only under the key its
    `kind` names, `sql` of an `sql` step and `bql` of a `bql` step; the other word on a step, or either on a step of
    another kind, is text (S2503 verifier round 2, R2-F3)."""
    doc = month()
    doc["steps"] = [
        {"id": "s", "kind": "ledger", "ledger": {"measure": "flow"}, "sql": "<script>x</script>"},
        {"id": "t", "kind": "sql", "sql": "SELECT 1 WHERE a <b", "bql": "<b>"},
        {"id": "u", "kind": "bql", "bql": "SELECT account WHERE number <b", "sql": "<i>"},
        {"id": "v", "sql": "<s>"},
    ]
    doc["widgets"][0]["steps"][0]["bql"] = "<u>"
    assert codes(doc) == [  # the document's order: `steps` was added after `widgets`
        ("MARKUP", "/widgets/0/steps/0/bql"),
        ("MARKUP", "/steps/0/sql"),
        ("MARKUP", "/steps/1/bql"),
        ("MARKUP", "/steps/2/sql"),
        ("MARKUP", "/steps/3/sql"),
    ]


def test_image_urls_are_refused_wherever_they_stand_and_url_only_in_options() -> None:
    assert codes(titled("image://x.png")) == [("URL_IN_OPTION", TITLE)]
    assert codes(titled("IMAGE://x.png")) == [("URL_IN_OPTION", TITLE)]
    assert codes(titled("url(x) is fine in a title")) == []
    doc = month()
    doc["widgets"][0]["visualization"] = {
        "type": "chart",
        "chartType": "bar",
        "options": {"series": [{"type": "bar", "symbol": "image://x.png", "name": "URL(x)"}]},
    }
    assert codes(doc) == [
        ("URL_IN_OPTION", "/widgets/0/visualization/options/series/0/symbol"),
        ("URL_IN_OPTION", "/widgets/0/visualization/options/series/0/name"),
    ]


def test_a_text_with_both_gets_both() -> None:
    assert codes(titled("<b>image://x")) == [("MARKUP", TITLE), ("URL_IN_OPTION", TITLE)]


def test_the_value_form_is_scanned_the_same() -> None:
    doc = titled("<b>")
    assert [(i.code.value, i.path) for i in check_value(doc).issues] == [("MARKUP", TITLE)]


def test_a_clean_recipe_gets_no_scan_issue() -> None:
    assert codes(month()) == []
