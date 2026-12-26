"""`import.parse_file` matches each line before it is staged (A-import B.2 "Matching", "The Draft", "The import key";
Flow 1 step 3, Flow 2's overlapping files; slice I5 part 1, S1510; CAP-IMP-DEDUPE, CAP-IMP-TRANSFER-PAIR), over the
HTTP edge and through MCP, with a real session store and a synthetic mirror (INV-23: every name, amount, id and date
is invented).

Spec, from the design: each draft carries its import key elements (`keys`: `v1:ofx:<FITID>`, else `v1:h:` over the
date, amount, currency, the payee or, when the rule maps none, the narration, and the ordinal) and, when the matcher
finds one, `status.match {kind, against, matches: [{target | draft_id, date, payee, amount, account, days_apart,
payee_likeness}]}`: `exact` (a shared key element, or a legacy `ofx_id`/`external_id`, within 30 days: already in your
ledger, left out by default), `transfer_counterpart` (the unkeyed leg of a transfer whose other leg carries the other
statement's key), `possible` (the same amount within `match_window_days`: `needs` gains `review`). Matching is
against the ledger's postings on the anchor account at the call's generation, then against the import's earlier files
of the same account (`against: session`), one to one across them. A posting on another account, a legacy
`content_hash` and a line with no candidate change nothing. A repeat answers its first answer; a fault or a stop in
the matcher stages nothing.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app.domain.match import h_element
from tests.api.support import body
from tests.importing.ofx_files import bank, trn, v1
from tests.importing.session_support import SessionRig, uid
from tests.mcp.support import data_of
from tests.transactions.support import GEN2, K, P, T

pytestmark = [
    pytest.mark.op("import.parse_file"),
    pytest.mark.cap("CAP-IMP-DEDUPE"),
    pytest.mark.cap("CAP-IMP-TRANSFER-PAIR"),
    pytest.mark.inv("INV-21"),
]

CHK = "Assets:Bank:Checking"
ACCOUNTS = [
    (CHK, "Assets", "2026-01-01", None),
    ("Assets:Bank:Savings", "Assets", "2026-01-01", None),
    ("Liabilities:Card", "Liabilities", "2026-01-01", None),
    ("Expenses:Food", "Expenses", "2026-01-01", None),
    ("Expenses:Car", "Expenses", "2026-01-01", None),
    ("Equity:Opening", "Equity", "2026-01-01", None),
]
META = {CHK: {"ofx-bank-id": "CHK-0042"}}
LEDGER = [
    T("2026-03-01", "Opening", "", (P(CHK, "1000.00"), P("Equity:Opening", "-1000.00"))),
    # saved by an earlier import of this account: its key is on the anchor posting (ADR-0026)
    T(
        "2026-03-02",
        "Corner Bakery",
        "",
        (P(CHK, "-12.50", meta={"import-key": "v1:ofx:F-1"}), P("Expenses:Food", "12.50")),
        id="k:v1:ofx:F-1",
    ),
    # typed by hand: no key
    T("2026-03-05", "Honda Financial Services", "", (P(CHK, "-389.00"), P("Expenses:Car", "389.00")), id="hand-1"),
    # the savings statement was imported first: its key is on the savings leg; the checking leg is unkeyed (T11)
    T(
        "2026-03-06",
        "Transfer from checking",
        "",
        (P("Assets:Bank:Savings", "250.00", meta={"import-key": "v1:ofx:S-9"}), P(CHK, "-250.00")),
        id="k:v1:ofx:S-9",
    ),
    # written by v0.2.x: the legacy exact key on the transaction, this account its source (INV-21)
    T(
        "2026-03-10",
        "Grocer",
        "",
        (P(CHK, "-7.00"), P("Expenses:Food", "7.00")),
        meta={"external_id": "F-5", "external_id_type": "OFX", "source_account": CHK},
        id="legacy-5",
    ),
    # the same amount on another account: never a candidate
    T("2026-03-11", "Coffee", "", (P("Liabilities:Card", "-3.00"), P("Expenses:Food", "3.00")), id="card-6"),
    # v0.3's content hash is never matched (backlog I5); 13 days from the line, so the amount cannot match either
    T(
        "2026-03-25",
        "Bookshop",
        "",
        (P(CHK, "-9.99"), P("Expenses:Food", "9.99")),
        meta={"content_hash": "the-lines-own-hash", "source_account": CHK},
        id="legacy-7",
    ),
]
LINES = (
    trn("-12.50", "CORNER BAKERY", "20260304", "F-1"),
    trn("-389.00", "HONDA FINANCIAL SERVICES", "20260305", "F-2"),
    trn("2400.00", "PAYROLL", "20260305", "F-3", kind="CREDIT"),
    trn("-250.00", "TRANSFER TO SAVINGS", "20260308", "F-4"),
    trn("-7.00", "GROCER", "20260310", "F-5"),
    trn("-3.00", "COFFEE", "20260311", "F-6"),
    trn("-9.99", "BOOKSHOP", "20260312", "F-7"),
)


@pytest.fixture
def rig(tmp_path: Path) -> SessionRig:
    return SessionRig(tmp_path, LEDGER, ACCOUNTS, META)


def write(tmp: Path, data: bytes | str, name: str = "march.ofx") -> str:
    path = tmp / name
    path.write_bytes(data.encode() if isinstance(data, str) else data)
    return str(path)


def ofx(*lines: str) -> bytes:
    return v1(bank(*lines, acct="CHK-0042", end="20260316"))


def parse(rig: SessionRig, path: str, **more: Any) -> Any:
    return rig.ok("import.parse_file", {"request_id": uid(), "file": {"path": path}, **more})


def by_ref(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {d["reference"]: d for d in data["drafts_page"]["items"]}


def test_each_line_is_matched_against_the_ledger_before_it_is_staged(rig: SessionRig, tmp_path: Path) -> None:
    drafts = by_ref(parse(rig, write(tmp_path, ofx(*LINES))))
    assert [d["keys"] for d in drafts.values()] == [[f"v1:ofx:F-{n}"] for n in range(1, 8)]

    exact = drafts["F-1"]["status"]
    assert exact["needs"] == ["category"]  # left out by default; nothing to review
    assert exact["match"]["kind"] == "exact"
    assert exact["match"]["against"] == "ledger"
    assert exact["match"]["matches"] == [
        {
            "target": {"id": "k:v1:ofx:F-1", "content_hash": exact["match"]["matches"][0]["target"]["content_hash"]},
            "draft_id": None,
            "date": "2026-03-02",
            "payee": "Corner Bakery",
            "amount": "-12.50",
            "account": CHK,
            "days_apart": 2,
            "payee_likeness": 100,
        }
    ]

    possible = drafts["F-2"]["status"]
    assert possible["needs"] == ["category", "review"]
    assert (possible["match"]["kind"], possible["match"]["against"]) == ("possible", "ledger")
    (entry,) = possible["match"]["matches"]
    assert (entry["target"]["id"], entry["days_apart"], entry["payee_likeness"]) == ("hand-1", 0, 100)

    transfer = drafts["F-4"]["status"]
    assert transfer["needs"] == ["category"]
    assert transfer["match"]["kind"] == "transfer_counterpart"
    assert (transfer["match"]["matches"][0]["target"]["id"], transfer["match"]["matches"][0]["days_apart"]) == (
        "k:v1:ofx:S-9",
        2,
    )

    legacy = drafts["F-5"]["status"]["match"]
    assert (legacy["kind"], legacy["matches"][0]["target"]["id"]) == ("exact", "legacy-5")

    for quiet in ("F-3", "F-6", "F-7"):  # no candidate, another account's posting, the legacy content hash
        assert drafts[quiet]["status"] == {"needs": ["category"], "match": None}


def test_a_legacy_key_of_another_account_marks_its_transfers_other_leg(rig: SessionRig, tmp_path: Path) -> None:
    # v0.2.x imported the savings statement: the FITID and `source_account` name savings, the checking leg is unkeyed
    con = sqlite3.connect(rig.folder / GEN2)
    try:
        con.execute(
            "UPDATE m_postings SET transaction_metadata_json = json_set(transaction_metadata_json, '$.source_account',"
            " 'Assets:Bank:Savings') WHERE transaction_id = 'legacy-5'"
        )
        con.commit()
    finally:
        con.close()
    rig.swap(GEN2)
    drafts = by_ref(parse(rig, write(tmp_path, ofx(LINES[4]))))
    match = drafts["F-5"]["status"]["match"]
    assert (match["kind"], match["matches"][0]["target"]["id"]) == ("transfer_counterpart", "legacy-5")


def test_an_overlapping_second_file_is_matched_within_the_import(rig: SessionRig, tmp_path: Path) -> None:
    first = parse(rig, write(tmp_path, ofx(*LINES)))
    earlier = by_ref(first)
    second = rig.ok(
        "import.parse_file",
        {
            "request_id": uid(),
            "session_id": first["session_id"],
            "file": {
                "path": write(tmp_path, ofx(LINES[0], LINES[2], trn("2400.00", "PAYROLL", "20260306", "F-8")), "b.ofx")
            },
        },
    )
    drafts = by_ref(second)
    # F-1 is already in the ledger, but the first file's F-1 holds that transaction (one to one across the import):
    # it is already in this import
    for ref in ("F-1", "F-3"):
        match = drafts[ref]["status"]["match"]
        assert (match["kind"], match["against"]) == ("exact", "session")
        assert match["matches"][0]["draft_id"] == earlier[ref]["draft_id"]
        assert match["matches"][0]["target"] is None
    # F-8 has another OFX id than every earlier line: a line of its own
    assert drafts["F-8"]["status"] == {"needs": ["category"], "match": None}


def test_another_accounts_file_in_the_same_import_is_not_matched_against(rig: SessionRig, tmp_path: Path) -> None:
    first = parse(rig, write(tmp_path, ofx(LINES[2])))
    second = rig.ok(
        "import.parse_file",
        {
            "request_id": uid(),
            "session_id": first["session_id"],
            "anchor_account": "Assets:Bank:Savings",
            "file": {"path": write(tmp_path, v1(bank(LINES[2], acct="SAV-1")), "s.ofx")},
        },
    )
    assert by_ref(second)["F-3"]["status"] == {"needs": ["category"], "match": None}


def test_a_repeat_keeps_its_first_matches(rig: SessionRig, tmp_path: Path) -> None:
    payload = {"request_id": uid(), "file": {"path": write(tmp_path, ofx(LINES[0]))}}
    first = rig.ok("import.parse_file", payload)
    assert by_ref(first)["F-1"]["status"]["match"]["kind"] == "exact"
    con = sqlite3.connect(rig.folder / GEN2)
    try:
        con.execute("DELETE FROM m_postings WHERE transaction_id = 'k:v1:ofx:F-1'")
        con.commit()
    finally:
        con.close()
    rig.swap(GEN2)
    assert rig.ok("import.parse_file", payload) == first
    rig.ok("import.sessions.discard", {"request_id": uid(), "session_id": first["session_id"]})
    fresh = parse(rig, write(tmp_path, ofx(LINES[0]), "again.ofx"))
    assert by_ref(fresh)["F-1"]["status"]["match"] is None  # the new generation, read by a new call


def test_an_agent_reads_the_same_matches(rig: SessionRig, tmp_path: Path) -> None:
    out = rig.agent().call(
        "import_parse_file", {"workspace": K, "request_id": uid(), "file": {"path": write(tmp_path, ofx(*LINES))}}
    )
    drafts = data_of(out)["drafts_page"]["items"]  # rows 1 and 2: F-1 and F-2
    assert drafts[0]["status"]["match"]["kind"] == "exact"
    assert drafts[1]["status"]["needs"] == ["category", "review"]
    assert drafts[1]["status"]["match"]["matches"][0]["payee_likeness"] == 100


@pytest.mark.parametrize("fault", [RuntimeError("boom"), "stop"])
def test_a_matcher_fault_or_stop_stages_nothing(
    rig: SessionRig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: object
) -> None:
    from app.domain.match import Stopped
    from app.importing import operations

    def broken(*_a: object, **_k: object) -> object:
        raise Stopped if fault == "stop" else fault  # type: ignore[misc]

    monkeypatch.setattr(operations, "match", broken)
    r = rig.post("import.parse_file", {"request_id": uid(), "file": {"path": write(tmp_path, ofx(*LINES))}})
    if fault == "stop":
        assert (body(r)["error"]["code"], body(r)["error"]["details"]) == ("MIRROR_UNAVAILABLE", {"reason": "busy"})
    else:
        assert r.status_code == 500
    assert rig.files() == {}


# --- CSV by rule: the `h:` key and the rule's thresholds ------------------------------------------------------------

CSV = "Date,Description,Amount\n04/03/2026,CORNER BAKERY,-12.50\n07/03/2026,HONDA FINANCIAL SERVICES,-389.00\n"
RULE = """\
name: Test Bank
skip_lines_start: 1
date_format: "%d/%m/%Y"
column_count: 3
columns: {{date: 1, {text}: 2, amount: 3}}
default_account: Assets:Bank:Checking
default_currency: EUR
match: {{file_name: 'bank_*.csv'}}
{more}
"""


def test_a_csv_line_takes_its_content_key_from_the_payee(rig: SessionRig, tmp_path: Path) -> None:
    rig.rule("bank.yaml", RULE.format(text="payee", more=""))
    drafts = parse(rig, write(tmp_path, CSV, "bank_march.csv"))["drafts_page"]["items"]
    assert drafts[0]["keys"] == [h_element(date(2026, 3, 4), Decimal("-12.50"), "EUR", "CORNER BAKERY", 0)]


def test_a_rule_with_no_payee_column_takes_the_narration(rig: SessionRig, tmp_path: Path) -> None:
    rig.rule("bank.yaml", RULE.format(text="narration", more=""))
    drafts = parse(rig, write(tmp_path, CSV, "bank_march.csv"))["drafts_page"]["items"]
    assert drafts[0]["keys"] == [h_element(date(2026, 3, 4), Decimal("-12.50"), "EUR", "CORNER BAKERY", 0)]
    assert drafts[0]["payee"] == ""


@pytest.mark.parametrize(("more", "kind"), [("", "possible"), ("match_window_days: 1", None)])
def test_the_rules_window_is_used(rig: SessionRig, tmp_path: Path, more: str, kind: str | None) -> None:
    # the hand-typed Honda line is dated 03-05; the statement's 03-07: 2 days apart
    rig.rule("bank.yaml", RULE.format(text="payee", more=more))
    drafts = parse(rig, write(tmp_path, CSV, "bank_march.csv"))["drafts_page"]["items"]
    match = drafts[1]["status"]["match"]
    assert (match and match["kind"]) == kind


def test_padding_and_a_sub_accounts_posting_are_never_candidates(tmp_path: Path) -> None:
    sub = CHK + ":Sub"
    ledger = [
        *LEDGER,
        T("2026-03-04", None, "Padding", (P(CHK, "-42.00"), P("Equity:Opening", "42.00")), flag="P", id="pad-1"),
        T("2026-03-04", "Shop", "", (P(sub, "-43.00"), P("Expenses:Food", "43.00")), id="sub-1"),
        T("2026-03-04", "Shop", "", (P(CHK, "-44.00"), P("Expenses:Food", "44.00")), id="own-1"),
    ]
    rig = SessionRig(tmp_path, ledger, [*ACCOUNTS, (sub, "Assets", "2026-01-01", None)], META)
    lines = (
        trn("-42.00", "PAD", "20260304", "F-42"),
        trn("-43.00", "SHOP", "20260304", "F-43"),
        trn("-44.00", "SHOP", "20260304", "F-44"),
    )
    drafts = by_ref(parse(rig, write(tmp_path, ofx(*lines))))
    assert drafts["F-42"]["status"]["match"] is None
    assert drafts["F-43"]["status"]["match"] is None
    assert drafts["F-44"]["status"]["match"]["matches"][0]["target"]["id"] == "own-1"  # the same shape on the account


# --- fix round 1 (the verifier's V-1, V-2, V-3) ---------------------------------------------------------------------


def late(*lines: str) -> bytes:
    return v1(bank(*lines, acct="CHK-0042", end="20260330"))


def test_a_reused_id_with_another_amount_is_a_possible_duplicate(rig: SessionRig, tmp_path: Path) -> None:
    # V-1 (owner, 2026-12-26: "Same amount, else review (Rec.)"): the bank reused F-1 for the rent 18 days after the
    # bakery's -12.50 saved with it: never "already in your ledger" (left out), flagged for review instead
    drafts = by_ref(parse(rig, write(tmp_path, late(trn("-1450.00", "LANDLORD RENT", "20260320", "F-1")))))
    status = drafts["F-1"]["status"]
    assert status["needs"] == ["category", "review"]
    assert (status["match"]["kind"], status["match"]["matches"][0]["target"]["id"]) == ("possible", "k:v1:ofx:F-1")
    assert status["match"]["matches"][0]["days_apart"] == 18


def test_an_id_repeated_in_one_file_gives_each_line_its_own_key(rig: SessionRig, tmp_path: Path) -> None:
    items = parse(
        rig, write(tmp_path, late(trn("-4.00", "A", "20260320", "F-9"), trn("-60.00", "B", "20260321", "F-9")))
    )
    assert [d["keys"] for d in items["drafts_page"]["items"]] == [["v1:ofx:F-9"], ["v1:ofx:F-9~dup2"]]


def test_transfer_counterparts_are_matched_the_most_at_parse(tmp_path: Path) -> None:
    # V-2: the closest pair first would leave the 03-20 line with nothing and the transfer written twice
    sav = "Assets:Bank:Savings"
    ledger = [
        T(
            "2026-03-22",
            "To savings",
            "",
            (P(sav, "250.00", meta={"import-key": "v1:ofx:S-1"}), P(CHK, "-250.00")),
            id="t1",
        ),
        T(
            "2026-03-25",
            "To savings",
            "",
            (P(sav, "250.00", meta={"import-key": "v1:ofx:S-2"}), P(CHK, "-250.00")),
            id="t2",
        ),
    ]
    rig = SessionRig(tmp_path, ledger, ACCOUNTS, META)
    lines = (trn("-250.00", "TRANSFER", "20260320", "C-1"), trn("-250.00", "TRANSFER", "20260322", "C-2"))
    drafts = by_ref(parse(rig, write(tmp_path, late(*lines))))
    got = [(d["status"]["match"]["kind"], d["status"]["match"]["matches"][0]["target"]["id"]) for d in drafts.values()]
    assert got == [("transfer_counterpart", "t1"), ("transfer_counterpart", "t2")]


def test_a_later_files_closer_line_takes_the_hand_typed_posting(tmp_path: Path) -> None:
    # V-3: one assignment over the import's lines: the second file's line, one day from the hand-typed -50.00, takes
    # it from the first file's line (two days), whose draft is marked again (nothing now) in the same call
    ledger = [T("2026-03-20", "Grocer", "", (P(CHK, "-50.00"), P("Expenses:Food", "50.00")), id="hand-1")]
    rig = SessionRig(tmp_path, ledger, ACCOUNTS, META)
    first = parse(rig, write(tmp_path, late(trn("-50.00", "GROCER", "20260318", "A-1")), "a.ofx"))
    assert by_ref(first)["A-1"]["status"]["match"]["kind"] == "possible"
    second = parse(
        rig, write(tmp_path, late(trn("-50.00", "GROCER", "20260321", "B-1")), "b.ofx"), session_id=first["session_id"]
    )
    got = by_ref(second)["B-1"]["status"]
    assert (got["match"]["kind"], got["match"]["matches"][0]["target"]["id"], got["needs"]) == (
        "possible",
        "hand-1",
        ["category", "review"],
    )
    listed = rig.get("import.drafts.list", session_id=first["session_id"], source_id=first["source"]["source_id"])[
        "data"
    ]
    assert listed["session_revision"] == second["session_revision"]
    assert [d["status"] for d in listed["items"]] == [{"needs": ["category"], "match": None}]


def test_an_earlier_files_matches_stay_when_a_later_file_is_far_away(rig: SessionRig, tmp_path: Path) -> None:
    # every parse matches the import's lines again, the earlier file's too: their ledger postings are read for their
    # own dates, so a later file two months away takes nothing from them
    first = parse(rig, write(tmp_path, ofx(*LINES)))
    later = v1(bank(trn("-5.00", "KIOSK", "20260520", "F-90"), acct="CHK-0042", end="20260531"))
    second = parse(rig, write(tmp_path, later, "may.ofx"), session_id=first["session_id"])
    assert by_ref(second)["F-90"]["status"]["match"] is None
    listed = rig.get("import.drafts.list", session_id=first["session_id"], source_id=first["source"]["source_id"])
    assert [d["status"] for d in listed["data"]["items"]] == [d["status"] for d in first["drafts_page"]["items"]]
