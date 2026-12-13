"""P1 integrity tests for the import pipeline (review:27 §1(d), Appendix B: M6): I5, L4-01, L4-02, L4-03, L4-06.

Spec: ADR-0027 (statement lines are anchor postings, the other side an open slot; only open slots are suggestion
targets; matching runs at parse and again at commit, duplicates are skipped and reported with an explicit override
`~dup<n>`; one tabular reader on the kernel parsers), ADR-0026 (`import-key` elements `v<N>:<kind>:<ref>[~dup<n>]` on
every anchor posting; `content_hash` is never written; entry meta only from the contract list), INV-14 (nothing
silently dropped, guessed or defaulted; re-import idempotent), review:L4 §1.4 to §1.9 (the Draft contract, the
`debit_credit_columns` convention, `match`, the commit) and review:L8 §1.3 acceptance tests 3 and 6.

Interface: `importing/` with `core/` and `usecases.py` (ARCHITECTURE.md §2.2, §9.3). The data contract (`Draft`,
`DraftPosting`, `StatementLine`, `Provenance`, `Match`) is review:L4 §1.4's, which ADR-0027 adopts ("one Draft
contract"). Assumed, not decided: the module `app.importing.core.model` for it; `suggest.targets(drafts)` and
`suggest.apply(drafts, suggestions)`; `match.match(drafts, index)`; `commit.plan_commit(drafts, decisions, index)`
returning `.inserts` (entry texts) and `.skipped` (draft keys); a ledger index built by `match.index_from_text(text)`.
L4-03's reader is built (S0282: `app.importing.core.tabular.read_rows` with a `TabularRule`, one outcome per row) and
its test ported (S0289).
"""

from __future__ import annotations

import ast
import hashlib
import re
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app.importing.core.buckets import Line, Rejected, tally
from app.importing.core.rows import grid_rows
from app.importing.core.tabular import ColumnsNotConfirmed, read_rows
from app.importing.rules.model import RuleRead, read_rule
from tests.integrity.planned import planned

MODEL = "app.importing.core.model"


def _draft_model() -> None:
    """Look up every planned name the draft helpers use, so a test makes all its lookups before using any."""
    for module, name in ((MODEL, "Draft"), (MODEL, "DraftPosting"), (MODEL, "Provenance"), ("app.domain", "Amount")):
        planned(module, name)


def _amount(number: str, currency: str) -> Any:
    return planned("app.domain", "Amount")(Decimal(number), currency)


def _posting(account: str | None, number: str | None = None, currency: str = "USD", **kw: Any) -> Any:
    units = _amount(number, currency) if number is not None else None
    return planned(MODEL, "DraftPosting")(account=account, units=units, **kw)


def _draft(key: str, postings: list[Any], *, anchor: int | None = 0, source: str = "ofx", **kw: Any) -> Any:
    provenance = planned(MODEL, "Provenance")(source=source, file_sha256=None, locator=key)
    fields: dict[str, Any] = {
        "key": key,
        "date": date(2026, 3, 4),
        "flag": "*",
        "payee": "Payee",
        "narration": "",
        "tags": frozenset[str](),
        "links": frozenset[str](),
        "meta": dict[str, Any](),
        "postings": tuple(postings),
        "anchor": anchor,
        "provenance": provenance,
    } | kw
    return planned(MODEL, "Draft")(**fields)


@pytest.mark.fixme(id="L4-01", due="L-A", reason="capability not built")
def test_autocategorize_fills_only_open_slots() -> None:
    targets = planned("app.importing.core.suggest", "targets")
    apply = planned("app.importing.core.suggest", "apply")
    suggestion = planned(MODEL, "Suggestion")
    _draft_model()
    statement = _draft("s1", [_posting("Liabilities:Card", "-12.00"), _posting(None)])
    buy = _draft(
        "b1",
        [_posting("Assets:Broker:AAPL", "2", "AAPL"), _posting("Assets:Broker:Cash", "-380.00")],
        anchor=None,
        source="investment",
    )
    transfer = _draft(
        "t1",
        [_posting("Assets:Savings", "500.00"), _posting("Assets:Checking", "-500.00")],
        anchor=None,
        source="manual",
    )
    three = _draft(
        "m1",
        [_posting("Assets:Checking", "-30.00"), _posting("Expenses:Food", "20.00"), _posting(None)],
        source="tabular",
    )
    drafts = [statement, buy, transfer, three]

    # Only None slots are targets; a draft with no open slot is never sent (review:L4 §1.7).
    assert sorted(targets(drafts)) == [("m1", 2), ("s1", 1)]
    guess = {
        d.key: (suggestion(slot=i, account="Expenses:Shopping", confidence=0.9, engine="classifier", reason="t"),)
        for d in drafts
        for i in range(len(d.postings))
    }
    after = {d.key: d for d in apply(drafts, guess)}
    assert after["s1"].postings[1].account == "Expenses:Shopping"
    assert after["m1"].postings[2].account == "Expenses:Shopping"
    for key in ("b1", "t1"):  # the cash leg of a buy and the savings leg of a transfer are untouched
        assert after[key].postings == {d.key: d for d in drafts}[key].postings
    assert after["m1"].postings[:2] == three.postings[:2]


LEDGER_WITH_LINE = """2026-01-01 open Liabilities:Card USD
2026-01-01 open Expenses:Food USD
2026-03-04 * "Payee" ""
  Liabilities:Card  -12.00 USD
    import-key: "v1:ofx:FIT123"
  Expenses:Food
"""


@pytest.mark.fixme(id="L4-02", due="L-A", reason="capability not built")
def test_commit_rematches_skips_and_reports_duplicates_with_an_explicit_override() -> None:
    match = planned("app.importing.core.match", "match")
    index_from_text = planned("app.importing.core.match", "index_from_text")
    plan_commit = planned("app.importing.core.commit", "plan_commit")
    _draft_model()
    line = _draft(
        "s1",
        [_posting("Liabilities:Card", "-12.00", meta={"import-key": "v1:ofx:FIT123"}), _posting("Expenses:Food")],
    )

    # At parse the ledger did not have it yet ...
    assert match([line], index_from_text("2026-01-01 open Liabilities:Card USD\n"))["s1"].kind == "new"
    # ... but by commit time it does (a retried POST, a second tab): commit re-matches and skips, whatever the decision.
    current = index_from_text(LEDGER_WITH_LINE)
    plan = plan_commit([line], {"s1": "create"}, current)
    assert plan.inserts == ()
    assert list(plan.skipped) == ["s1"]
    # The explicit override writes it as a confirmed second occurrence (ADR-0026: `~dup<n>`).
    plan = plan_commit([line], {"s1": "create-duplicate"}, current)
    assert len(plan.inserts) == 1
    assert re.search(r'import-key: "v\d+:ofx:FIT123~dup1"', plan.inserts[0])


@pytest.mark.fixme(id="I5", due="L-A", reason="capability not built")
def test_duplicate_detection_never_uses_the_legacy_content_hash() -> None:
    """Legacy `content_hash` values are tolerated (read, passed through), never matched and never written.

    The legacy entry carries the real v0.2.2 content hash of the draft (design/specs/mirror/README.md, "content
    hash": SHA-256 of `date|payee|narration|amount|account`, here `2026-03-04|Payee||-12.00 USD|Liabilities:Card`),
    but another date and amount, so no tier other than a revived hash tier could match it. The source half: neither
    `importing/` nor any `app` module it imports names the key (`mirror.reader` alone may, to serve the column)."""
    match = planned("app.importing.core.match", "match")
    index_from_text = planned("app.importing.core.match", "index_from_text")
    plan_commit = planned("app.importing.core.commit", "plan_commit")
    importing = Path(planned("app.importing", "__file__")).parent
    _draft_model()
    legacy_hash = hashlib.sha256(b"2026-03-04|Payee||-12.00 USD|Liabilities:Card").hexdigest()
    legacy = f"""2026-01-01 open Liabilities:Card USD
2025-06-01 * "Other shop" ""
  content_hash: "{legacy_hash}"
  Liabilities:Card  -99.00 USD
  Expenses:Misc
"""
    line = _draft("s1", [_posting("Liabilities:Card", "-12.00"), _posting("Expenses:Food")])

    found = match([line], index_from_text(legacy))["s1"]
    assert found.kind == "new"
    assert "content_hash" not in plan_commit([line], {"s1": "create"}, index_from_text(legacy)).inserts[0]
    assert [m for m in _imported_app_modules(importing) if "content_hash" in m.read_text()] == []


def _imported_app_modules(package: Path) -> list[Path]:
    """The package's own modules and every `app` module they import, transitively (but `app.mirror.reader`)."""
    src = package.parents[1]
    seen: dict[Path, None] = {}
    todo = list(package.rglob("*.py"))
    while todo:
        path = todo.pop()
        if path in seen:
            continue
        seen[path] = None
        for node in ast.walk(ast.parse(path.read_text())):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else []
            if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names = [node.module] + [f"{node.module}.{a.name}" for a in node.names]
            for name in names:
                if not name.startswith("app.") or name.startswith("app.mirror.reader"):
                    continue
                base = src / Path(*name.split("."))
                todo += [c for c in (base.with_suffix(".py"), base / "__init__.py") if c.is_file()]
    return list(seen)


def test_split_debit_credit_columns_parse_every_row() -> None:
    """@regression-guard (S0289: the planned test ported to the reader S0282 built; it passes on the base's product).

    Changed expectation, the owner's call (2026-12-11, "Write the 0 line"; S0289 journal): a row with an empty debit
    and a credit of `0` is a zero line, at the scale written, as the bank wrote it (Beancount allows a zero posting),
    where the planned test rejected it ("never a zero-amount line")."""
    read = read_rule(
        {
            "name": "Split columns",
            "skip_lines_start": 1,
            "date_format": "%d/%m/%Y",
            "default_currency": "INR",
            "columns": {"date": 1, "payee": 2, "amount_debit": 3, "amount_credit": 4},
            "column_count": 4,
        }
    )
    assert isinstance(read, RuleRead), read
    grid = [
        ["Date", "Narration", "Withdrawal", "Deposit"],
        ["01/03/2026", "RENT", "25000.00", "0.00"],  # review:L4 demo D9: legacy CSV gave RENT 0
        ["02/03/2026", "SWIGGY", "450.00", "-"],  # legacy CSV dropped this row
        ["03/03/2026", "SALARY", "", "90000.00"],
        ["04/03/2026", "BOTH", "10.00", "10.00"],  # two present non-zero cells: rejected, never guessed
        ["05/03/2026", "NEITHER", " ", "0"],  # only a zero: a zero line (owner, 2026-12-11)
    ]

    read_out = read_rows(lambda start, end: grid_rows(grid, start, end), read.rule)
    assert not isinstance(read_out, ColumnsNotConfirmed), read_out
    report = list(read_out)
    assert tally(report).rows == len(grid)  # every row in one bucket (INV-14)

    # A debit is money out of the statement holder's account: negative on the anchor (review:L4 §1.5).
    assert [(ln.payee.text, ln.amount) for ln in report if isinstance(ln, Line)] == [
        ("RENT", Decimal("-25000.00")),
        ("SWIGGY", Decimal("-450.00")),
        ("SALARY", Decimal("90000.00")),
        ("NEITHER", Decimal("0")),
    ]
    assert [(r.row, r.why) for r in report if isinstance(r, Rejected)] == [(5, "amount_debit_and_credit")]


@pytest.mark.parametrize(
    ("columns", "cells", "written"),
    [
        ({"amount_debit": 3, "amount_credit": 4}, [" ", "0"], "0"),
        ({"amount_debit": 3, "amount_credit": 4}, ["0", "-"], "0"),
        ({"amount_debit": 3, "amount_credit": 4}, ["0", "0"], "0"),
        ({"amount_debit": 3, "amount_credit": 4}, ["0.00", "0.00"], "0.00"),
        ({"amount_debit": 3, "amount_credit": 4}, ["NIL", "0.00"], "0.00"),
        ({"amount": 3}, ["0.00"], "0.00"),
        ({"amount": 3}, ["0"], "0"),
    ],
)
def test_a_zero_only_row_is_a_zero_line_at_the_scale_written(
    columns: dict[str, int], cells: list[str], written: str
) -> None:
    """@regression-guard (S0289 F1: the build keeps the written scale; it passes on the base's product).

    A row whose only amount is a zero is a zero line at the scale the bank wrote (INV-06; owner, 2026-12-11, "Write
    the 0 line"): `0` stays `0`, `0.00` stays `0.00`. Compared with `str()`, because `==` on Decimal ignores scale."""
    read = read_rule(
        {
            "name": "Zero",
            "date_format": "%d/%m/%Y",
            "default_currency": "INR",
            "columns": {"date": 1, "payee": 2, **columns},
            "column_count": 2 + len(cells),
        }
    )
    assert isinstance(read, RuleRead), read
    grid = [["05/03/2026", "NEITHER", *cells]]

    read_out = read_rows(lambda start, end: grid_rows(grid, start, end), read.rule)
    assert not isinstance(read_out, ColumnsNotConfirmed), read_out
    report = list(read_out)

    assert [str(ln.amount) for ln in report if isinstance(ln, Line)] == [written], report


@pytest.mark.fixme(id="L4-06", due="L-A", reason="capability not built")
def test_tags_and_links_are_kept_on_commit() -> None:
    index_from_text = planned("app.importing.core.match", "index_from_text")
    plan_commit = planned("app.importing.core.commit", "plan_commit")
    _draft_model()
    line = _draft(
        "s1",
        [_posting("Liabilities:Card", "-12.00"), _posting("Expenses:Travel")],
        tags=frozenset({"trip-goa", "tax"}),
        links=frozenset({"invoice-42"}),
    )

    text = plan_commit([line], {"s1": "create"}, index_from_text("2026-01-01 open Liabilities:Card USD\n")).inserts[0]

    header = text.splitlines()[0]
    assert {"#trip-goa", "#tax", "^invoice-42"} <= set(header.split())
