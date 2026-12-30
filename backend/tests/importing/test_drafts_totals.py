"""`import.drafts.totals` (`app.importing.operations`, `app.importing.totals`; A-import B.2, Part A item 5; B-J17,
A-J17, A-J23, A-J29; S1517, I6 part P3), over the HTTP edge and through MCP, with a real session store, real rule
files and a synthetic mirror (INV-23).

Spec: for each file read, in its one currency, the money in, the money out (without a minus) and the net over every
line of it, those left out included: the figure the statement check adds up; beside it the same three over the lines to
save, and the statement's opening and closing in the ledger's sign. For the whole import, each line in one count: to
decide, left out, to save. Exact decimals.

Must not pass: a net that differs from the statement check's sum; a rounded sum; two files or two currencies added
together; one line in two counts, or in none; an undecided line counted as one to save; another caller's import.
"""

from __future__ import annotations

import json
import random
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app.platform.sessions import SessionStore, StoppedRead, Unreadable
from tests.importing.drafts_support import UPDATE, Import, add, decide
from tests.importing.ofx_files import card, trn, v1
from tests.importing.parse_file_support import ACCOUNTS, LEDGER, LINES, META, ofx, write
from tests.importing.session_support import SessionRig, uid
from tests.importing.stage_rows_support import Rows, row
from tests.mcp.support import data_of, error_of
from tests.transactions.support import K, refusal

pytestmark = [pytest.mark.op("import.drafts.totals"), pytest.mark.cap("CAP-IMP-REVIEW")]

TOTALS = "import.drafts.totals"
CARD = "Liabilities:Card"


@pytest.fixture
def rig(tmp_path: Path) -> SessionRig:
    return SessionRig(tmp_path, LEDGER, ACCOUNTS, META)


def totals(rig: SessionRig, session_id: str) -> Any:
    return rig.get(TOTALS, session_id=session_id)["data"]


def amounts(money_in: str, money_out: str, net: str) -> dict[str, str]:
    return {"money_in": money_in, "money_out": money_out, "net": net}


def test_each_line_is_in_one_count_and_the_files_net_is_the_statements_sum(rig: SessionRig, tmp_path: Path) -> None:
    imp = Import(rig, tmp_path, *LINES)
    add(imp, "b.ofx", ofx(trn("-12.50", "CORNER BAKERY", "20260304", "Z-9")))
    imp.ids = [x["draft_id"] for x in imp.lines()]
    whole = amounts("2400.00", "15.50", "2384.50")
    data = totals(rig, imp.id)
    first, second = data["sources"]
    assert {k: v for k, v in first.items() if k != "source_id"} == {
        "account": "Assets:Bank:Checking",
        "currency": "EUR",
        "all_lines": whole,
        "to_save": amounts("2400.00", "3.00", "2397.00"),  # the bakery is still to decide
        "opening": None,
        "opening_known": True,
        "closing": "1234.50",
        "unread_rows": 0,
    }
    assert (second["all_lines"], second["to_save"]) == (amounts("0", "12.50", "-12.50"), amounts("0", "0", "0"))
    assert first["source_id"] != second["source_id"]
    assert (data["session_revision"], data["counts"], data["kept"]) == (
        imp.revision,
        {"to_decide": 2, "left_out": 0, "to_save": 2},
        0,
    )
    decide(imp, 0, "keep")
    decide(imp, 3, "leave_out")
    decide(imp, 1, "leave_out")  # one nobody flagged
    data = totals(rig, imp.id)
    first, second = data["sources"]
    assert (first["all_lines"], first["to_save"]) == (whole, amounts("0", "15.50", "-15.50"))
    assert (second["all_lines"], second["to_save"]) == (amounts("0", "12.50", "-12.50"), amounts("0", "0", "0"))
    assert (data["session_revision"], data["counts"], data["kept"]) == (
        imp.revision,
        {"to_decide": 0, "left_out": 2, "to_save": 2},
        1,
    )


def test_a_decision_opened_again_is_to_decide(rig: SessionRig, tmp_path: Path) -> None:
    imp = Import(rig, tmp_path, *LINES)
    decide(imp, 0, "keep")
    assert totals(rig, imp.id)["counts"] == {"to_decide": 0, "left_out": 0, "to_save": 3}
    add(imp, "b.ofx", ofx(trn("-12.50", "CORNER BAKERY", "20260304", "Z-9")))
    data = totals(rig, imp.id)
    assert (data["counts"], data["kept"]) == ({"to_decide": 2, "left_out": 0, "to_save": 2}, 0)


FLIPPED = """\
name: Card CSV
skip_lines_start: 1
date_format: "%d/%m/%Y"
columns: {date: 1, payee: 2, amount: 3, balance: 4}
column_count: 4
sign: flip
default_account: Liabilities:Card
default_currency: CUR
match: {file_name: 'card_*.csv'}
"""


def read_card(rig: SessionRig, tmp: Path, rows: list[str], currency: str = "EUR") -> Any:
    rig.rule("card.yaml", FLIPPED.replace("CUR", currency))
    path = write(tmp, ("Date,Text,Amount,Balance\n" + "\n".join(rows) + "\n").encode(), f"card_{uid()}.csv")
    return rig.ok("import.parse_file", {"request_id": uid(), "file": {"path": path}})


@pytest.mark.parametrize(
    ("rows", "opening", "closing", "net"),
    [
        (["04/03/2026,SHOES,42.50,142.50", "05/03/2026,PAID,-100.00,42.50"], "-100.00", "-42.50", "57.50"),
        # a closing of nothing says nothing about the sign: the opening was owed all the same (D4)
        (["04/03/2026,SHOES,42.50,142.50", "05/03/2026,PAID,-142.50,0.00"], "-100.00", "0.00", "100.00"),
        (["04/03/2026,SHOES,42.50,42.50"], "0.00", "-42.50", "-42.50"),
    ],
)
def test_the_opening_and_closing_are_in_the_ledgers_sign(
    rig: SessionRig, tmp_path: Path, rows: list[str], opening: str, closing: str, net: str
) -> None:
    data = read_card(rig, tmp_path, rows)
    assert data["source"]["statement"]["breaks"] == []
    (source,) = totals(rig, data["session_id"])["sources"]
    assert (source["account"], source["opening"], source["closing"], source["all_lines"]["net"]) == (
        CARD,
        opening,
        closing,
        net,
    )
    assert Decimal(opening) + Decimal(net) == Decimal(closing)
    assert Decimal(data["source"]["statement"]["lines_sum"]) == -Decimal(net)  # the check runs in the file's sign


@pytest.mark.parametrize(
    ("rows", "opening", "known"),
    [
        (["04/03/2026,SHOES,42.50,142.50"], "-100.00", True),
        (["04/03/2026,SHOES,42.50,142.50", "05/03/2026,PAID,-142.50,0.00"], "-100.00", True),  # told by the lines
        (["04/03/2026,PAID,-100.00,0.00", "05/03/2026,SHOES,100.00,"], None, False),  # told by nothing
        (["04/03/2026,SHOES,42.50,42.50", "05/03/2026,PAID,-42.50,0.00"], "0.00", True),  # zero has no sign (BL-1557)
        (["04/03/2026,SHOES,42.50,"], None, True),  # the statement has none
    ],
)
def test_the_opening_of_a_file_read_by_an_earlier_build(
    rig: SessionRig, tmp_path: Path, rows: list[str], opening: str | None, known: bool
) -> None:
    """V3: it kept the opening in the file's own sign only. Must not pass: "none" for a statement that has one."""
    data = read_card(rig, tmp_path, rows)
    (now,) = totals(rig, data["session_id"])["sources"]
    path = rig.sessions_dir / data["session_id"] / "session.json"
    value = json.loads(path.read_bytes())
    value["format"] = 4
    del value["sources"][0]["meta"]["facts"]["statement"]["opening_ledger_sign"]
    path.write_bytes(json.dumps(value).encode())
    rig.restart_app()  # this build
    (then,) = totals(rig, data["session_id"])["sources"]
    assert now["opening_known"] is True
    assert (then["opening"], then["opening_known"]) == (opening, known)
    assert then == {**now, "opening": opening, "opening_known": known}


def test_sums_are_exact_past_28_digits(rig: SessionRig, tmp_path: Path) -> None:
    big, cent = "12345678901234567890123456789012.34", "0.01"
    data = read_card(rig, tmp_path, [f"04/03/2026,A,-{big},", f"05/03/2026,B,-{cent},", f"06/03/2026,C,{big},"])
    (source,) = totals(rig, data["session_id"])["sources"]
    assert source["all_lines"] == amounts("12345678901234567890123456789012.35", big, "0.01")
    assert (source["opening"], source["closing"]) == (None, None)


def test_two_files_and_two_currencies_are_never_added_up(rig: SessionRig, tmp_path: Path) -> None:
    imp = Import(rig, tmp_path, *LINES)
    add(imp, "again.ofx", ofx(*LINES))  # the same account and currency
    path = write(tmp_path, v1(cards=card(trn("-5.00", "SHOP", "20260304", "C-1"), curdef="USD")), "card.qfx")
    rig.ok("import.parse_file", {"request_id": uid(), "session_id": imp.id, "file": {"path": path}})
    data = totals(rig, imp.id)
    assert [(s["currency"], s["all_lines"]["net"]) for s in data["sources"]] == [
        ("EUR", "2384.50"),
        ("EUR", "2384.50"),
        ("USD", "-5.00"),
    ]
    told = {"session_revision", "counts", "needs", "kinds_unknown", "kept", "sources"}
    assert set(data) == {*told, "by_hand", "by_hand_not_summed"}  # no sum over them
    assert (data["by_hand"], data["by_hand_not_summed"]) == ([], 0)


def test_rows_that_could_not_be_read_are_told_beside_counts_of_nothing_left_to_do(
    rig: SessionRig, tmp_path: Path
) -> None:
    """S1521 RT-L2. Must not pass: every count 0 and nothing that says two rows still block the save."""
    read = [row("2026-03-04", "5.00"), row("2026-13-04", "7.00"), row("2026-03-04", "1,0")]
    sent = Rows(rig)
    data = sent.ok(read)
    line = data["drafts_page"]["items"][0]["draft_id"]
    ask = {"session_id": data["session_id"], "expected_revision": data["session_revision"]}
    edits = [{"draft_id": line, "set": {"account": "Expenses:Food"}}]
    sent.at["expected_revision"] = rig.ok(UPDATE, {"request_id": uid(), **ask, "edits": edits})["session_revision"]
    got = totals(rig, data["session_id"])
    assert set(got["needs"].values()) == {0}
    assert (got["counts"], got["sources"][0]["unread_rows"]) == ({"to_decide": 0, "left_out": 0, "to_save": 1}, 2)
    sent.ok([row("2026-03-05", "x")])  # over every batch
    assert totals(rig, data["session_id"])["sources"][0]["unread_rows"] == 3


def test_a_zero_line_and_a_file_of_no_lines(rig: SessionRig, tmp_path: Path) -> None:
    imp = Import(rig, tmp_path, trn("0.00", "FEE WAIVED", "20260304", "F-1"))
    add(imp, "none.ofx", ofx())
    data = totals(rig, imp.id)
    assert [s["all_lines"] for s in data["sources"]] == [amounts("0", "0", "0.00"), amounts("0", "0", "0")]
    assert data["counts"] == {"to_decide": 0, "left_out": 0, "to_save": 1}


def test_the_totals_are_those_of_the_lines_as_listed(rig: SessionRig, tmp_path: Path) -> None:
    """Against a list added up here, over made-up files and decisions."""
    rand = random.Random(1517)  # noqa: S311 (test data)
    cents = [rand.choice([-1, 1]) * rand.randrange(1, 9_999_999) for _ in range(12)]
    lines = [trn(str(Decimal(c).scaleb(-2)), f"P{i}", f"202603{i + 1:02}", f"F-{i}") for i, c in enumerate(cents)]
    imp = Import(rig, tmp_path, *lines)
    add(imp, "b.ofx", ofx(*(x.replace("F-", "Z-") for x in lines[4:10])))
    imp.ids = [x["draft_id"] for x in imp.lines()]
    for i in rand.sample(range(len(imp.ids)), 9):
        decide(imp, i, rand.choice(["keep", "leave_out", "undecided"]))
    listed = imp.lines()
    data = totals(rig, imp.id)
    asked = [x for x in listed if "review" in x["status"]["needs"]]
    out = [x for x in listed if x["status"]["decision"] == "leave_out"]
    save = [x for x in listed if x not in asked and x not in out]
    assert min(len(asked), len(out), len(save)) > 0
    assert data["counts"] == {"to_decide": len(asked), "left_out": len(out), "to_save": len(save)}
    assert data["kept"] == sum(1 for x in listed if x["status"]["decision"] == "keep")
    for source in data["sources"]:
        for name, some in (("all_lines", listed), ("to_save", save)):
            figures = [Decimal(x["anchor"]["amount"]) for x in some if x["source_id"] == source["source_id"]]
            got = {k: Decimal(v) for k, v in source[name].items()}
            assert got == {
                "money_in": sum((a for a in figures if a > 0), Decimal(0)),
                "money_out": -sum((a for a in figures if a < 0), Decimal(0)),
                "net": sum(figures, Decimal(0)),
            }


@pytest.mark.error_code("SESSION_UNKNOWN")
def test_only_the_owner_reads_an_imports_totals(rig: SessionRig, tmp_path: Path) -> None:
    imp, agent = Import(rig, tmp_path, *LINES), rig.agent()
    ask = {"workspace": K, "session_id": imp.id}
    assert error_of(agent.call("import_drafts_totals", ask))["code"] == "SESSION_UNKNOWN"
    path = write(tmp_path, ofx(*LINES), "theirs.ofx")
    theirs = data_of(agent.call("import_parse_file", {"workspace": K, "request_id": uid(), "file": {"path": path}}))
    for unseen in (theirs["session_id"], uid()):
        assert refusal(rig.request(TOTALS, session_id=unseen))[1] == "SESSION_UNKNOWN"
    mine = data_of(agent.call("import_drafts_totals", {**ask, "session_id": theirs["session_id"]}))
    assert mine["counts"] == {"to_decide": 0, "left_out": 0, "to_save": 3}


@pytest.mark.parametrize(("fault", "code"), [(StoppedRead, "MIRROR_UNAVAILABLE"), (Unreadable, "SESSION_UNREADABLE")])
def test_a_read_that_stops_or_meets_damage_gives_no_totals(
    rig: SessionRig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: type[Exception], code: str
) -> None:
    imp = Import(rig, tmp_path, *LINES)

    def failed(*_a: Any, **_k: Any) -> None:
        raise fault

    monkeypatch.setattr(SessionStore, "drafts", failed)
    assert refusal(rig.request(TOTALS, session_id=imp.id))[1] == code


def test_an_import_discarded_while_it_is_read_is_gone_never_empty(
    rig: SessionRig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A query waits in no queue. Must not pass: totals of nothing, with no line to decide."""
    imp, real = Import(rig, tmp_path, *LINES), SessionStore.drafts

    def after_a_discard(*a: Any, **k: Any) -> Any:
        rig.ok("import.sessions.discard", {"request_id": uid(), "session_id": imp.id})
        return real(*a, **k)

    monkeypatch.setattr(SessionStore, "drafts", after_a_discard)
    assert refusal(rig.request(TOTALS, session_id=imp.id))[1] == "SESSION_UNKNOWN"
