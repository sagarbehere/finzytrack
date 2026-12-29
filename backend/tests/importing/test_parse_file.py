"""`import.parse_file` and `import.drafts.list` (`app.importing.operations`; A-import B.2, slice I4b part 1: OFX; job
1, job 3, job 15's detection; CAP-IMP-ANCHOR-CHECK, CAP-IMP-OFX-DETECT, CAP-IMP-OFX; S1500), over the HTTP edge and
through MCP, with a real session store and a synthetic mirror (INV-23: every name, amount, id and date is invented).

Spec, from the design: a statement is named by its full path (T6) and read through the one read-by-path port
(`FILE_UNREADABLE {why}`); the caller gets an import of its own (J-D1: a new session, whose id is never the request
id), or adds the file to its own session; each statement of the file is a source whose facts name the file (never
its path), its kind, its account and where that came from, its currency, its dates, where the account's lines end in
the ledger (D3), every row in a bucket (INV-14) and its statement check (D16: the closing at the end of the day before
DTASOF only when proven); the account is the one whose `open` holds the file's OFX account id among its `ofx-bank-id`
ids (ADR-0026), or the one given, and must be a declared (`ACCOUNT_UNKNOWN`) Assets or Liabilities account
(`ANCHOR_WRONG_KIND`) open on every line's date (`ANCHOR_NOT_OPEN`); none found is `ANCHOR_NEEDED`; each line is a
draft whose anchor posting is the statement's and whose other side is empty (needs a category); a repeat answers the
first answer; `drafts.list` pages every draft of the caller's session.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from app.platform.sessions import NewSource
from tests.api.support import body
from tests.importing.ofx_files import bank, card, ledgerbal, trn, v1
from tests.importing.session_support import AGENT, WINDOW, SessionRig, uid
from tests.mcp.support import data_of, error_of
from tests.transactions.support import K, P, T

pytestmark = [
    pytest.mark.op("import.parse_file"),
    pytest.mark.op("import.drafts.list"),
    pytest.mark.cap("CAP-IMP-ANCHOR-CHECK"),
    pytest.mark.cap("CAP-IMP-OFX-DETECT"),
    pytest.mark.cap("CAP-IMP-OFX"),
]

ACCOUNTS = [
    ("Assets:Bank:Checking", "Assets", "2026-01-01", None),
    ("Liabilities:Card", "Liabilities", "2026-01-01", None),
    ("Expenses:Food", "Expenses", "2026-01-01", None),
    ("Assets:Late", "Assets", "2026-03-05", None),
    ("Assets:Closed", "Assets", "2025-01-01", "2026-03-05"),
    ("Assets:Twin", "Assets", "2026-01-01", None),
    ("Equity:Opening", "Equity", "2026-01-01", None),
]
META = {
    "Assets:Bank:Checking": {"ofx-bank-id": "OLD-0001 CHK-0042", "account_number": "0042"},
    "Liabilities:Card": {"ofx-bank-id": "CARD-0007"},
    "Assets:Twin": {"ofx-bank-id": "TWIN-0001"},
    "Assets:Late": {"ofx-bank-id": "TWIN-0001"},
}
LEDGER = [
    T(
        "2026-03-01",
        "Opening",
        "",
        (P("Assets:Bank:Checking", "1000.00"), P("Equity:Opening", "-1000.00")),
    ),
]
LINES = (
    trn("-12.50", "CORNER BAKERY", "20260304", "F-1"),
    trn("2400.00", "PAYROLL", "20260305", "F-2", kind="CREDIT"),
    trn("-3.00", "COFFEE", "20260306", "F-3"),
)


@pytest.fixture
def rig(tmp_path: Path) -> SessionRig:
    return SessionRig(tmp_path, LEDGER, ACCOUNTS, META)


def write(tmp: Path, data: bytes, name: str = "march.ofx") -> str:
    path = tmp / name
    path.write_bytes(data)
    return str(path)


def ofx(*lines: str, acct: str = "CHK-0042", end: str = "20260316", balance: str | None = None) -> bytes:
    return v1(bank(*lines, acct=acct, end=end, balance=balance))


def parse(rig: SessionRig, path: str, **more: Any) -> Any:
    return rig.post("import.parse_file", {"request_id": uid(), "file": {"path": path}, **more})


def code(response: Any) -> tuple[str, Any]:
    error = body(response)["error"]
    return error["code"], error["details"]


# --- a statement read into an import ----------------------------------------------------------------------------------


def test_an_ofx_file_is_read_into_a_new_import_with_its_facts_and_lines(rig: SessionRig, tmp_path: Path) -> None:
    rid = uid()
    path = write(tmp_path, ofx(*LINES))
    data = rig.ok("import.parse_file", {"request_id": rid, "file": {"path": path}})
    assert data["session_id"] != rid  # a new id, never derived from the request's (RT-8)
    assert data["session_revision"] == 1
    source = data["source"]
    assert source["name"] == "march.ofx"
    assert str(tmp_path) not in str(data)  # the path never comes back (INV-23)
    assert (source["kind"], source["rule"]) == ("ofx", None)
    assert (source["anchor_account"], source["anchor_from"], source["currency"]) == (
        "Assets:Bank:Checking",
        "detected",
        "EUR",
    )
    assert source["dates"] == {"first": "2026-03-04", "last": "2026-03-06"}
    assert source["ledger_ends"] == "2026-03-01"
    assert source["buckets"] == {
        "rows": 3,
        "lines": 3,
        "not_transactions": [],
        "rejected": [],
        "counts": {"not_transactions": {}, "rejected": {}},
        "unlisted": {"not_transactions": 0, "rejected": 0},
    }
    statement = source["statement"]
    # DTEND is DTASOF's own day, so the closed day is not proven: the bank's figure at its own date
    assert (statement["kind"], statement["closing"], statement["closing_ledger_sign"]) == ("ofx", "1234.50", "1234.50")
    assert (statement["as_of"], statement["closed_day"], statement["lines_on_day"]) == ("2026-03-16", False, 0)
    assert statement["stated_time"] == "09:12:00"  # DTASOF's time of day as the file writes it (V-12)
    assert statement["zones_differ"] is True  # DTASOF states a zone, the lines (dates only) none (V3-3)
    assert statement["lines_sum"] == "2384.50"
    page = data["drafts_page"]
    assert (page["total"], page["next_cursor"], page["prev_cursor"]) == (3, None, None)
    first = page["items"][0]
    assert (first["row"], first["date"], first["payee"]) == (1, "2026-03-04", "CORNER BAKERY")
    assert first["anchor"] == {"account": "Assets:Bank:Checking", "amount": "-12.50", "currency": "EUR"}
    assert first["other"] == [{"account": None, "amount": "12.50", "currency": "EUR"}]
    assert (first["reference"], first["flag"]) == ("F-1", "*")
    assert first["status"] == {"needs": ["category"], "match": None, "decision": None, "reopened": None}
    assert first["keys"] == ["v1:ofx:F-1"]  # I5: the line's import key (S1510)
    assert first["source_id"] == source["source_id"]
    assert len({d["draft_id"] for d in page["items"]}) == 3


def test_a_repeat_answers_the_first_answer_and_adds_nothing(rig: SessionRig, tmp_path: Path) -> None:
    payload = {"request_id": uid(), "file": {"path": write(tmp_path, ofx(*LINES))}}
    first = rig.ok("import.parse_file", payload)
    files = rig.files()
    assert rig.ok("import.parse_file", payload) == first
    assert rig.files() == files
    other = {**payload, "file": {"path": write(tmp_path, ofx(*LINES), "april.ofx")}}
    assert code(rig.post("import.parse_file", other))[0] == "REQUEST_ID_REUSED"


def test_a_repeat_after_the_file_is_gone_still_answers_the_first_answer(rig: SessionRig, tmp_path: Path) -> None:
    # a retry after a lost answer (B-J13) is answered before the file is read again
    path = write(tmp_path, ofx(*LINES))
    payload = {"request_id": uid(), "file": {"path": path}}
    first = rig.ok("import.parse_file", payload)
    Path(path).unlink()
    assert rig.ok("import.parse_file", payload) == first
    more = {**payload, "session_id": first["session_id"], "request_id": uid()}
    assert code(rig.post("import.parse_file", more)) == ("FILE_UNREADABLE", {"why": "missing", "reason": None})


def test_a_second_file_is_added_to_the_same_import(rig: SessionRig, tmp_path: Path) -> None:
    first = rig.ok("import.parse_file", {"request_id": uid(), "file": {"path": write(tmp_path, ofx(*LINES))}})
    card_file = write(tmp_path, v1(cards=card(trn("42.50", "BOOKSHOP", "20260310", "C-1"))), "card.qfx")
    second = rig.ok(
        "import.parse_file", {"request_id": uid(), "file": {"path": card_file}, "session_id": first["session_id"]}
    )
    assert (second["session_id"], second["session_revision"]) == (first["session_id"], 2)
    source = second["source"]
    assert (source["anchor_account"], source["name"]) == ("Liabilities:Card", "card.qfx")
    # the card's closing in the file's sign and the ledger's (no flip for OFX: the standard's sign)
    assert source["statement"]["closing"] == "-142.50"
    listed = rig.get("import.drafts.list", **{"session_id": first["session_id"]})["data"]
    assert [d["payee"] for d in listed["items"]] == ["CORNER BAKERY", "PAYROLL", "COFFEE", "BOOKSHOP"]
    by_source = rig.get("import.drafts.list", **{"session_id": first["session_id"], "source_id": source["source_id"]})[
        "data"
    ]
    assert [d["payee"] for d in by_source["items"]] == ["BOOKSHOP"]
    assert rig.get("import.sessions.get", **{"session_id": first["session_id"]})["data"]["files"] == [
        "march.ofx",
        "card.qfx",
    ]


def test_a_file_of_two_statements_is_refused_with_its_reason(rig: SessionRig, tmp_path: Path) -> None:
    # refuse first (IMP-0075): a combined download is rare and v0.3 read only its first statement; BL-1504
    data = v1(bank(LINES[0], acct="CHK-0042"), card(trn("42.50", "BOOKSHOP", "20260310", "C-1")))
    out = parse(rig, write(tmp_path, data, "both.ofx"))
    assert code(out) == (
        "FILE_UNREADABLE",
        {
            "why": "unreadable",
            "reason": "This file holds 2 statements. Finzytrack reads a file of one statement for now.",
        },
    )
    assert rig.files() == {}


def test_an_id_two_accounts_hold_names_no_account(rig: SessionRig, tmp_path: Path) -> None:
    assert code(parse(rig, write(tmp_path, ofx(*LINES, acct="TWIN-0001"))))[0] == "ANCHOR_NEEDED"


def test_an_id_is_one_whole_element_of_the_set(rig: SessionRig, tmp_path: Path) -> None:
    # "CHK-004" is part of "CHK-0042", "OLD-0001 CHK" of the set's text: neither is one of its ids (ADR-0026)
    assert code(parse(rig, write(tmp_path, ofx(*LINES, acct="CHK-004"))))[0] == "ANCHOR_NEEDED"
    assert code(parse(rig, write(tmp_path, ofx(*LINES, acct="OLD-0001 CHK"), "b.ofx")))[0] == "ANCHOR_NEEDED"


# --- the anchor -------------------------------------------------------------------------------------------------------


@pytest.mark.error_code("ANCHOR_NEEDED")
def test_an_account_given_is_used_when_none_is_detected(rig: SessionRig, tmp_path: Path) -> None:
    path = write(tmp_path, ofx(*LINES, acct="NEW-0099"))
    assert code(parse(rig, path))[0] == "ANCHOR_NEEDED"
    data = rig.ok(
        "import.parse_file",
        {"request_id": uid(), "file": {"path": path}, "anchor_account": "Assets:Bank:Checking"},
    )
    assert (data["source"]["anchor_account"], data["source"]["anchor_from"]) == (
        "Assets:Bank:Checking",
        "given",
    )


def test_an_account_given_wins_over_the_detected_one(rig: SessionRig, tmp_path: Path) -> None:
    data = rig.ok(
        "import.parse_file",
        {"request_id": uid(), "file": {"path": write(tmp_path, ofx(*LINES))}, "anchor_account": "Assets:Twin"},
    )
    assert (data["source"]["anchor_account"], data["source"]["anchor_from"]) == ("Assets:Twin", "given")


def test_an_unknown_account_is_refused(rig: SessionRig, tmp_path: Path) -> None:
    out = parse(rig, write(tmp_path, ofx(*LINES)), anchor_account="Assets:Nowhere")
    assert code(out) == ("ACCOUNT_UNKNOWN", {"accounts": ["Assets:Nowhere"]})


@pytest.mark.error_code("ANCHOR_WRONG_KIND")
def test_an_account_that_is_not_assets_or_liabilities_is_refused(rig: SessionRig, tmp_path: Path) -> None:
    out = parse(rig, write(tmp_path, ofx(*LINES)), anchor_account="Expenses:Food")
    assert code(out) == ("ANCHOR_WRONG_KIND", {"account": "Expenses:Food", "account_kind": "Expenses"})


@pytest.mark.error_code("ANCHOR_NOT_OPEN")
@pytest.mark.parametrize(
    ("account", "opened", "closed"),
    [("Assets:Late", "2026-03-05", None), ("Assets:Closed", "2025-01-01", "2026-03-05")],
)
def test_an_account_not_open_on_every_lines_date_is_refused(
    rig: SessionRig, tmp_path: Path, account: str, opened: str, closed: str | None
) -> None:
    out = parse(rig, write(tmp_path, ofx(*LINES)), anchor_account=account)
    assert code(out) == (
        "ANCHOR_NOT_OPEN",
        {"account": account, "first": "2026-03-04", "last": "2026-03-06", "open_date": opened, "close_date": closed},
    )
    assert rig.files() == {}


def test_an_account_open_from_the_first_line_through_its_close_on_the_last_is_taken(
    rig: SessionRig, tmp_path: Path
) -> None:
    # Beancount's own rule: a posting on the `open` date and on the `close` date is allowed
    lines = (trn("-1.00", "A", "20260305", "F-1"),)
    first = rig.ok(
        "import.parse_file",
        {"request_id": uid(), "file": {"path": write(tmp_path, ofx(*lines))}, "anchor_account": "Assets:Late"},
    )
    assert first["source"]["anchor_account"] == "Assets:Late"
    second = rig.ok(
        "import.parse_file",
        {
            "request_id": uid(),
            "file": {"path": write(tmp_path, ofx(*lines), "b.ofx")},
            "anchor_account": "Assets:Closed",
            "session_id": first["session_id"],
        },
    )
    assert second["source"]["anchor_account"] == "Assets:Closed"


# --- refusals that stage nothing --------------------------------------------------------------------------------------


def _relative(tmp: Path) -> str:
    return "relative/march.ofx"


def _missing(tmp: Path) -> str:
    return str(tmp / "missing.ofx")


def _text(tmp: Path) -> str:
    return write(tmp, b"a,b\n", "march.txt")  # S1509: CSV is read now; a text file is not a statement type


def _folder(tmp: Path) -> str:
    return str(tmp)


@pytest.mark.parametrize(
    ("make", "why"),
    [(_relative, "not_absolute"), (_missing, "missing"), (_text, "extension"), (_folder, "extension")],
)
@pytest.mark.error_code("FILE_UNREADABLE")
def test_a_path_the_port_refuses_is_file_unreadable(
    rig: SessionRig, tmp_path: Path, make: Callable[[Path], str], why: str
) -> None:
    out = parse(rig, make(tmp_path))
    assert code(out) == ("FILE_UNREADABLE", {"why": why, "reason": None})
    assert rig.files() == {}


def test_an_ofx_file_the_reader_refuses_stages_nothing(rig: SessionRig, tmp_path: Path) -> None:
    out = parse(rig, write(tmp_path, b"not an ofx file at all"))
    error_code, details = code(out)
    assert (error_code, details["why"]) == ("FILE_UNREADABLE", "unreadable")
    assert details["reason"]  # the reader's words, quoting nothing of the file
    assert rig.files() == {}


def test_a_large_file_that_is_not_ofx_is_refused_from_its_head(
    rig: SessionRig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # S1500 security red team RS-1: refused from its first bytes, before the hash pass or any whole read
    from app.importing.adapters.ofx import HEAD, NOT_OFX
    from app.platform import file_read

    hashed: list[int] = []
    real = hashlib.sha256

    def spy() -> Any:
        hashed.append(1)
        return real()

    monkeypatch.setattr(file_read, "hashlib", SimpleNamespace(sha256=spy))  # the port's own hashlib only
    path = tmp_path / "march.ofx"
    with path.open("wb") as f:
        f.truncate(64 * HEAD)  # zeros, as a disk image or an archive under an .ofx name
    assert code(parse(rig, str(path))) == ("FILE_UNREADABLE", {"why": "unreadable", "reason": NOT_OFX})
    assert (hashed, rig.files()) == ([], {})


def test_a_payee_longer_than_its_bound_is_a_listed_row(rig: SessionRig, tmp_path: Path) -> None:
    # S1500 security red team RS-3: one huge payee never reaches an answer; its row is listed, never cut
    data = ofx(trn("-1.00", "N" * 100_000, "20260304", "F-9"), *LINES)
    source = rig.ok("import.parse_file", {"request_id": uid(), "file": {"path": write(tmp_path, data)}})["source"]
    assert source["buckets"]["rejected"] == [
        {
            "row": 1,
            "through": None,
            "column": 5,
            "why": "ofx_field_long",
            "message": source["buckets"]["rejected"][0]["message"],
        }
    ]
    assert "N" * 1025 not in str(source)


def test_a_reader_fault_stages_nothing(rig: SessionRig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.importing import operations

    def boom(*_a: object, **_k: object) -> object:
        raise RuntimeError

    monkeypatch.setattr(operations, "read_ofx", boom)
    assert parse(rig, write(tmp_path, ofx(*LINES))).status_code == 500
    assert rig.files() == {}


def test_a_stop_while_the_drafts_are_written_applies_nothing(
    rig: SessionRig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.importing import operations

    real = operations.NewSource

    def stopping(source_id: str, meta: Any, drafts: Any, append: bool) -> NewSource:
        def later() -> Iterator[Any]:
            first = True
            for d in drafts:
                if not first:
                    rig.container.containers.pop(K)  # the workspace's open ends mid-write
                first = False
                yield d

        return real(source_id, meta, later(), append)

    monkeypatch.setattr(operations, "NewSource", stopping)
    out = parse(rig, write(tmp_path, ofx(*LINES)))
    assert code(out)[0] in {"MIRROR_UNAVAILABLE", "WORKSPACE_NOT_OPEN"}
    assert [p for p in rig.files() if not p.startswith(".")] == []


# --- one writer per import (J-D1) -------------------------------------------------------------------------------------


def test_another_callers_session_is_unknown(rig: SessionRig, tmp_path: Path) -> None:
    theirs = rig.session(AGENT)
    out = parse(rig, write(tmp_path, ofx(*LINES)), session_id=theirs)
    assert code(out)[0] == "SESSION_UNKNOWN"


def test_another_callers_session_is_unknown_before_the_file_is_read(rig: SessionRig, tmp_path: Path) -> None:
    # V-8: the session is checked first, so a missing file tells nothing and nothing is read
    theirs = rig.session(AGENT)
    assert code(parse(rig, str(tmp_path / "none.ofx"), session_id=theirs))[0] == "SESSION_UNKNOWN"
    assert code(parse(rig, str(tmp_path / "none.ofx"), session_id=uid()))[0] == "SESSION_UNKNOWN"


@pytest.mark.error_code("IMPORT_SESSIONS_FULL")
def test_a_caller_at_its_bound_is_refused_before_the_file_is_read(rig: SessionRig, tmp_path: Path) -> None:
    rig.ok("import.parse_file", {"request_id": uid(), "file": {"path": write(tmp_path, ofx(*LINES))}})
    assert code(parse(rig, str(tmp_path / "none.ofx")))[0] == "IMPORT_SESSIONS_FULL"


def test_an_agent_parses_into_its_own_import_and_pages_its_drafts(rig: SessionRig, tmp_path: Path) -> None:
    rig.session(WINDOW)
    agent = rig.agent()
    many = tuple(trn("-1.00", f"SHOP {i}", "20260310", f"F-{i}") for i in range(130))
    path = write(tmp_path, ofx(*many))
    data = data_of(agent.call("import_parse_file", {"workspace": K, "request_id": uid(), "file": {"path": path}}))
    assert str(tmp_path) not in str(data)
    page = data["drafts_page"]
    assert (len(page["items"]), page["total"]) == (100, 130)
    rest = data_of(
        agent.call(
            "import_drafts_list",
            {
                "workspace": K,
                "session_id": data["session_id"],
                "source_id": data["source"]["source_id"],  # the first page is this file's (its cursor's filter)
                "cursor": page["next_cursor"],
            },
        )
    )
    # an AI caller gets file text marked untrusted (INV-09, ADR-0033)
    assert [d["payee"] for d in rest["items"]] == [{"untrusted": f"SHOP {i}"} for i in range(100, 130)]
    assert rest["next_cursor"] is None
    # the window's own session is not the agent's; the agent's is not the window's
    window = rig.get("import.sessions.list")["data"]
    assert {s["read_only"] for s in window["sessions"] if s["session_id"] == data["session_id"]} == {True}


def test_a_cursor_of_another_session_is_refused(rig: SessionRig, tmp_path: Path) -> None:
    many = tuple(trn("-1.00", f"SHOP {i}", "20260310", f"F-{i}") for i in range(3))
    data = rig.ok("import.parse_file", {"request_id": uid(), "file": {"path": write(tmp_path, ofx(*many))}})
    page = rig.get("import.drafts.list", **{"session_id": data["session_id"], "limit": 1})["data"]
    agent = rig.agent()
    theirs = data_of(
        agent.call(
            "import_parse_file",
            {"workspace": K, "request_id": uid(), "file": {"path": write(tmp_path, ofx(*many), "b.ofx")}},
        )
    )
    out = error_of(
        agent.call(
            "import_drafts_list", {"workspace": K, "session_id": theirs["session_id"], "cursor": page["next_cursor"]}
        )
    )
    assert out["code"] == "CURSOR_MISMATCH"
    junk = rig.request("import.drafts.list", **{"session_id": data["session_id"], "cursor": "not-a-cursor"})
    assert code(junk)[0] == "CURSOR_MISMATCH"


@pytest.mark.error_code("SOURCE_UNKNOWN")
def test_drafts_of_a_source_the_import_does_not_hold_are_refused(rig: SessionRig, tmp_path: Path) -> None:
    # V-7: a wrong source id is told apart from a source with no lines
    data = rig.ok("import.parse_file", {"request_id": uid(), "file": {"path": write(tmp_path, ofx(*LINES))}})
    out = rig.request("import.drafts.list", **{"session_id": data["session_id"], "source_id": uid()})
    assert code(out)[0] == "SOURCE_UNKNOWN"


def test_drafts_list_counts_every_draft_and_names_the_imports_revision(rig: SessionRig, tmp_path: Path) -> None:
    # V-4, V-11: `total` counts the whole filter, not the page; `session_revision` is the one decisions carry
    first = rig.ok("import.parse_file", {"request_id": uid(), "file": {"path": write(tmp_path, ofx(*LINES))}})
    sid = first["session_id"]
    more = tuple(trn("-1.00", f"SHOP {i}", "20260310", f"G-{i}") for i in range(2))
    second = rig.ok(
        "import.parse_file",
        {"request_id": uid(), "file": {"path": write(tmp_path, ofx(*more), "b.ofx")}, "session_id": sid},
    )
    page = rig.get("import.drafts.list", **{"session_id": sid, "limit": 2})["data"]
    assert (len(page["items"]), page["total"], page["session_revision"]) == (2, 5, second["session_revision"])
    one = rig.get("import.drafts.list", **{"session_id": sid, "source_id": second["source"]["source_id"], "limit": 1})[
        "data"
    ]
    assert (len(one["items"]), one["total"]) == (1, 2)


def test_drafts_of_a_session_the_caller_does_not_hold_are_unknown(rig: SessionRig) -> None:
    theirs = rig.session(AGENT)
    assert code(rig.request("import.drafts.list", **{"session_id": theirs}))[0] == "SESSION_UNKNOWN"
    assert code(rig.request("import.drafts.list", **{"session_id": uid()}))[0] == "SESSION_UNKNOWN"


@pytest.mark.error_code("IMPORT_SESSIONS_FULL")
def test_a_fifth_agent_import_is_refused(rig: SessionRig, tmp_path: Path) -> None:
    agent = rig.agent()
    path = write(tmp_path, ofx(*LINES))
    for _ in range(4):
        data_of(agent.call("import_parse_file", {"workspace": K, "request_id": uid(), "file": {"path": path}}))
    out = error_of(agent.call("import_parse_file", {"workspace": K, "request_id": uid(), "file": {"path": path}}))
    assert out["code"] == "IMPORT_SESSIONS_FULL"


def test_the_window_holds_one_import(rig: SessionRig, tmp_path: Path) -> None:
    path = write(tmp_path, ofx(*LINES))
    rig.ok("import.parse_file", {"request_id": uid(), "file": {"path": path}})
    assert code(parse(rig, path))[0] == "IMPORT_SESSIONS_FULL"


def test_the_closed_day_is_proven_when_the_list_ends_after_dtasof(rig: SessionRig, tmp_path: Path) -> None:
    data = ofx(*LINES, end="20260317", balance=ledgerbal("1234.50", "20260316"))
    s = rig.ok("import.parse_file", {"request_id": uid(), "file": {"path": write(tmp_path, data)}})["source"]
    assert (s["statement"]["as_of"], s["statement"]["closed_day"]) == ("2026-03-15", True)


def at(day: str, clock: str) -> str:
    """An OFX date written as a day and its time (two pieces, so no run of digits reads as an account number)."""
    return day + clock


@pytest.mark.parametrize(
    ("as_of", "end", "posted", "closed", "lines_after"),
    [
        # P3a: DTASOF in UTC (21:00 on the 15th in New York), a line at 22:00 on the 15th written in New York time
        (
            at("20260316", "020000.000[+0:UTC]"),
            at("20260317", "000000[-5:EST]"),
            at("20260315", "220000.000[-5:EST]"),
            False,
            0,
        ),
        # P3b: DTASOF at 23:00 on the 15th in New York, a line written in UTC at 03:00 on the 16th (in the balance)
        (
            at("20260315", "230000.000[-5:EST]"),
            at("20260317", "000000[-5:EST]"),
            at("20260316", "030000.000[+0:UTC]"),
            False,
            1,
        ),
        # P3c, the control: every date in one zone
        (
            at("20260315", "210000.000[-5:EST]"),
            at("20260317", "000000[-5:EST]"),
            at("20260314", "220000.000[-5:EST]"),
            True,
            0,
        ),
    ],
    ids=["P3a", "P3b", "P3c"],
)
def test_the_closed_day_is_not_claimed_when_the_files_dates_state_different_zones(
    rig: SessionRig, tmp_path: Path, as_of: str, end: str, posted: str, closed: bool, lines_after: int
) -> None:
    # S1500 finance red team RF-2 (the owner's "only when the file proves it")
    data = ofx(trn("-4.50", "COFFEE", posted, "F-1"), end=end, balance=ledgerbal("1000.00", as_of))
    s = rig.ok("import.parse_file", {"request_id": uid(), "file": {"path": write(tmp_path, data)}})["source"]
    statement = s["statement"]
    assert (statement["closed_day"], statement["zones_differ"], statement["lines_after"]) == (
        closed,
        not closed,
        lines_after,
    )


@pytest.mark.error_code("ANCHOR_WRONG_CURRENCY")
def test_an_account_whose_open_does_not_take_the_statements_currency_is_refused(tmp_path: Path) -> None:
    # S1500 finance red team RF-4: Beancount refuses a posting in a currency its account's `open` does not list
    rig = SessionRig(tmp_path, LEDGER, ACCOUNTS, META, {"Assets:Bank:Checking": ["USD", "GBP"]})
    out = parse(rig, write(tmp_path, ofx(*LINES)))
    assert code(out) == ("ANCHOR_WRONG_CURRENCY", {"account": "Assets:Bank:Checking", "currency": "EUR"})
    assert rig.files() == {}


def test_an_open_that_lists_the_statements_currency_or_none_takes_it(tmp_path: Path) -> None:
    rig = SessionRig(tmp_path, LEDGER, ACCOUNTS, META, {"Assets:Bank:Checking": ["USD", "EUR"], "Assets:Twin": []})
    assert rig.ok("import.parse_file", {"request_id": uid(), "file": {"path": write(tmp_path, ofx(*LINES))}})
    other = {
        "request_id": uid(),
        "file": {"path": write(tmp_path, ofx(*LINES), "b.ofx")},
        "anchor_account": "Assets:Twin",
    }
    agent = rig.agent()
    source = data_of(agent.call("import_parse_file", {"workspace": K, **other}))["source"]
    assert source["anchor_account"] == {"untrusted": "Assets:Twin"}
