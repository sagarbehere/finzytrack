"""`import.parse_file` lists each line's candidates before it is staged (A-import B.2 "Matching", "The Draft", "The
import key"; Flow 1 step 3, Flow 2's overlapping files; slice I5 part 1, S1510; CAP-IMP-DEDUPE, CAP-IMP-TRANSFER-PAIR),
over the HTTP edge and through MCP, with a real session store and a synthetic mirror (INV-23: every name, amount, id
and date is invented).

Spec, from the design as the owner amended it (2026-12-27: "Show, don't pair (Rec.)"): each draft carries its import
key elements (`keys`: `v1:ofx:<FITID>`, else `v1:h:` over the date, amount, currency, the payee or, when the rule maps
none, the narration, and the ordinal) and, when it has candidates, `status.match {strongest, total, total_exact,
candidates: [{against, target | draft_id, date, payee, amount, account, evidence, shared_id, id_source, id_repeated,
same_amount, days_apart, payee_likeness}]}`: every ledger posting on the anchor account at the call's generation and
every line of the import's other files of that account that shares an id with it within 30 days, or has its amount
within `match_window_days` (the line's own file's; for two lines of two files the wider of theirs), with its evidence
(`identical`: the same bank-given id the bank does not repeat, amount and date, "Bank IDs only (Rec.)"; `transfer`:
the unkeyed leg of a transfer whose other leg is keyed; `same_details`: the same date, amount and payee as written;
`same_id`; `nearby`), each a label that decides nothing, with the shared id's source (`bank`, `content`, `other`). A
line with a candidate needs review; none is decided or left out, no line points at one twin, and no bulk action
leaves lines out (owner, 2026-12-28: "Remove the bulk buttons (Rec.)"). A posting on another account, a legacy
`content_hash` and a line with no candidate change nothing. A repeat answers its first answer; a fault or a stop in
the matcher stages nothing; an import holds at most 64 MiB (owner, 2026-12-27: "Same 64 MiB cap (Rec.)").
"""

from __future__ import annotations

import sqlite3
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app.domain.match import KeyRow, h_element
from app.domain.match import line_keys as domain_line_keys
from tests.api.support import body
from tests.importing.ofx_files import bank, trn, v1
from tests.importing.session_support import WINDOW, SessionRig, uid
from tests.mcp.support import data_of
from tests.transactions.support import GEN1, GEN2, K, P, T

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
        "2026-03-04",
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


def top(draft: dict[str, Any]) -> tuple[str, Any, int]:
    """A draft's first candidate: (its evidence, the ledger id or the draft id it names, the days apart)."""
    e = draft["status"]["match"]["candidates"][0]
    return (e["evidence"], e["target"]["id"] if e["target"] is not None else e["draft_id"], e["days_apart"])


def test_each_line_lists_its_ledger_candidates_before_it_is_staged(rig: SessionRig, tmp_path: Path) -> None:
    drafts = by_ref(parse(rig, write(tmp_path, ofx(*LINES))))
    assert [d["keys"] for d in drafts.values()] == [[f"v1:ofx:F-{n}"] for n in range(1, 8)]

    identical = drafts["F-1"]["status"]
    assert identical["needs"] == ["category", "review"]  # flagged for the user to decide, never left out
    assert identical["match"] == {
        "strongest": "identical",
        "total": 1,
        "total_exact": True,
        "kinds": ["same_bank_id"],
        "candidates": [
            {
                "against": "ledger",
                "target": {
                    "id": "k:v1:ofx:F-1",
                    "content_hash": identical["match"]["candidates"][0]["target"]["content_hash"],
                },
                "draft_id": None,
                "date": "2026-03-04",
                "payee": "Corner Bakery",
                "amount": "-12.50",
                "account": CHK,
                "evidence": "identical",
                "shared_id": "key",
                "id_source": "bank",
                "id_repeated": False,
                "same_amount": True,
                "days_apart": 0,
                "payee_likeness": 100,
            }
        ],
    }

    nearby = drafts["F-2"]["status"]
    assert nearby["needs"] == ["category", "review"]
    assert nearby["match"]["strongest"] == "nearby"
    (entry,) = nearby["match"]["candidates"]
    assert (entry["target"]["id"], entry["shared_id"], entry["days_apart"], entry["payee_likeness"]) == (
        "hand-1",
        None,
        0,
        100,
    )

    transfer = drafts["F-4"]["status"]
    assert transfer["needs"] == ["category", "review"]
    assert top(drafts["F-4"]) == ("transfer", "k:v1:ofx:S-9", 2)

    legacy = drafts["F-5"]
    assert top(legacy) == ("identical", "legacy-5", 0)
    assert legacy["status"]["match"]["candidates"][0]["shared_id"] == "legacy"

    for quiet in ("F-3", "F-6", "F-7"):  # no candidate, another account's posting, the legacy content hash
        assert drafts[quiet]["status"] == {"needs": ["category"], "match": None, "decision": None, "reopened": None}


def test_a_legacy_key_of_another_account_marks_its_transfers_other_leg(rig: SessionRig, tmp_path: Path) -> None:
    # v0.2.x imported the savings statement: the FITID and `source_account` name savings, a leg is on savings, and
    # the checking leg is unkeyed
    con = sqlite3.connect(rig.folder / GEN2)
    try:
        con.execute(
            "UPDATE m_postings SET transaction_metadata_json = json_set(transaction_metadata_json, '$.source_account',"
            " 'Assets:Bank:Savings') WHERE transaction_id = 'legacy-5'"
        )
        con.execute(
            "UPDATE m_postings SET account = 'Assets:Bank:Savings' WHERE transaction_id = 'legacy-5'"
            " AND account = 'Expenses:Food'"
        )
        con.commit()
    finally:
        con.close()
    rig.swap(GEN2)
    drafts = by_ref(parse(rig, write(tmp_path, ofx(LINES[4]))))
    assert top(drafts["F-5"]) == ("transfer", "legacy-5", 0)


def test_an_overlapping_second_file_is_matched_within_the_import(rig: SessionRig, tmp_path: Path) -> None:
    first = parse(rig, write(tmp_path, ofx(*LINES)))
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
    earlier = by_ref(listed(rig, first))
    assert earlier["F-1"]["draft_id"] == by_ref(first)["F-1"]["draft_id"]

    def named(d: dict[str, Any]) -> list[tuple[str, Any]]:
        return [
            (e["evidence"], e["target"]["id"] if e["target"] is not None else e["draft_id"])
            for e in d["status"]["match"]["candidates"]
        ]

    # F-1 is in the ledger and in both files: each copy lists the ledger's entry and the other copy, both identical;
    # neither points at the other as its one twin. F-3 is in both files only: each lists the other
    assert named(drafts["F-1"]) == [("identical", "k:v1:ofx:F-1"), ("identical", earlier["F-1"]["draft_id"])]
    assert named(earlier["F-1"]) == [("identical", "k:v1:ofx:F-1"), ("identical", drafts["F-1"]["draft_id"])]
    assert named(drafts["F-3"]) == [("identical", earlier["F-3"]["draft_id"])]
    assert ("identical", drafts["F-3"]["draft_id"]) in named(earlier["F-3"])
    # F-8 has another OFX id, and the first file's payroll of the same amount is a day away: nearby
    assert named(drafts["F-8"]) == [("nearby", earlier["F-3"]["draft_id"])]


def listed(rig: SessionRig, parsed: dict[str, Any]) -> dict[str, Any]:
    """The source's drafts as `import.drafts.list` reads them now (an earlier file's, after a later parse)."""
    return {
        "drafts_page": rig.get(
            "import.drafts.list", session_id=parsed["session_id"], source_id=parsed["source"]["source_id"]
        )["data"]
    }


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
    assert by_ref(second)["F-3"]["status"] == {"needs": ["category"], "match": None, "decision": None, "reopened": None}


def test_a_repeat_keeps_its_first_matches(rig: SessionRig, tmp_path: Path) -> None:
    payload = {"request_id": uid(), "file": {"path": write(tmp_path, ofx(LINES[0]))}}
    first = rig.ok("import.parse_file", payload)
    assert by_ref(first)["F-1"]["status"]["match"]["strongest"] == "identical"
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
    assert drafts[0]["status"]["match"]["strongest"] == "identical"
    assert drafts[1]["status"]["needs"] == ["category", "review"]
    assert drafts[1]["status"]["match"]["candidates"][0]["payee_likeness"] == 100


@pytest.mark.parametrize("fault", [RuntimeError("boom"), "stop"])
def test_a_matcher_fault_or_stop_stages_nothing(
    rig: SessionRig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: object
) -> None:
    from app.domain.match import Stopped
    from app.importing import operations

    def broken(*_a: object, **_k: object) -> object:
        raise Stopped if fault == "stop" else fault  # type: ignore[misc]

    monkeypatch.setattr(operations, "find", broken)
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


@pytest.mark.parametrize(("more", "kind"), [("", "nearby"), ("match_window_days: 1", None)])
def test_the_rules_window_is_used(rig: SessionRig, tmp_path: Path, more: str, kind: str | None) -> None:
    # the hand-typed Honda line is dated 03-05; the statement's 03-07: 2 days apart
    rig.rule("bank.yaml", RULE.format(text="payee", more=more))
    drafts = parse(rig, write(tmp_path, CSV, "bank_march.csv"))["drafts_page"]["items"]
    match = drafts[1]["status"]["match"]
    assert (match and match["strongest"]) == kind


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
    assert top(drafts["F-44"]) == (
        "nearby",
        "own-1",
        0,
    )  # the same shape on the account  # the same shape on the account


# --- fix round 1 (the verifier's V-1, V-2, V-3) ---------------------------------------------------------------------


def late(*lines: str) -> bytes:
    return v1(bank(*lines, acct="CHK-0042", end="20260330"))


def test_a_reused_id_with_another_amount_is_a_possible_duplicate(rig: SessionRig, tmp_path: Path) -> None:
    # V-1 (owner, 2026-12-26: "Same amount, else review (Rec.)"): the bank reused F-1 for the rent 16 days after the
    # bakery's -12.50 saved with it: never "already in your ledger" (left out), flagged for review instead
    drafts = by_ref(parse(rig, write(tmp_path, late(trn("-1450.00", "LANDLORD RENT", "20260320", "F-1")))))
    assert drafts["F-1"]["status"]["needs"] == ["category", "review"]
    assert top(drafts["F-1"]) == ("same_id", "k:v1:ofx:F-1", 16)


def test_an_id_repeated_in_one_file_gives_each_line_its_own_key(rig: SessionRig, tmp_path: Path) -> None:
    items = parse(
        rig, write(tmp_path, late(trn("-4.00", "A", "20260320", "F-9"), trn("-60.00", "B", "20260321", "F-9")))
    )
    assert [d["keys"] for d in items["drafts_page"]["items"]] == [["v1:ofx:F-9"], ["v1:ofx:F-9~dup2"]]


def test_every_transfer_leg_near_a_line_is_listed(tmp_path: Path) -> None:
    # V-2's shape: no leg is given to one line only; each line lists every leg within the window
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
    got = [[(e["evidence"], e["target"]["id"]) for e in d["status"]["match"]["candidates"]] for d in drafts.values()]
    assert got == [[("transfer", "t1")], [("transfer", "t1"), ("transfer", "t2")]]


def test_a_later_file_joins_an_earlier_lines_candidates(tmp_path: Path) -> None:
    # V-3's shape: two lines of two files and a hand-typed -50.00: no line takes the posting from another
    ledger = [T("2026-03-20", "Grocer", "", (P(CHK, "-50.00"), P("Expenses:Food", "50.00")), id="hand-1")]
    rig = SessionRig(tmp_path, ledger, ACCOUNTS, META)
    first = parse(rig, write(tmp_path, late(trn("-50.00", "GROCER", "20260318", "A-1")), "a.ofx"))
    a = by_ref(first)["A-1"]
    assert [top(a)] == [("nearby", "hand-1", 2)]
    second = parse(
        rig, write(tmp_path, late(trn("-50.00", "GROCER", "20260321", "B-1")), "b.ofx"), session_id=first["session_id"]
    )
    b = by_ref(second)["B-1"]
    assert b["status"]["needs"] == ["category", "review"]
    assert [(e["evidence"], e["against"], e["days_apart"]) for e in b["status"]["match"]["candidates"]] == [
        ("nearby", "ledger", 1),
        ("nearby", "session", 3),
    ]
    assert b["status"]["match"]["candidates"][1]["draft_id"] == a["draft_id"]
    (now,) = listed(rig, first)["drafts_page"]["items"]  # the earlier line now lists the later one too
    assert now["status"]["needs"] == ["category", "review"]
    assert [(e["against"], e["draft_id"]) for e in now["status"]["match"]["candidates"]] == [
        ("ledger", None),
        ("session", b["draft_id"]),
    ]


def test_an_earlier_files_matches_stay_when_a_later_file_is_far_away(rig: SessionRig, tmp_path: Path) -> None:
    # every parse matches the import's lines again, the earlier file's too: their ledger postings are read for their
    # own dates, so a later file two months away takes nothing from them
    first = parse(rig, write(tmp_path, ofx(*LINES)))
    later = v1(bank(trn("-5.00", "KIOSK", "20260520", "F-90"), acct="CHK-0042", end="20260531"))
    second = parse(rig, write(tmp_path, later, "may.ofx"), session_id=first["session_id"])
    assert by_ref(second)["F-90"]["status"]["match"] is None
    now = listed(rig, first)["drafts_page"]
    assert [d["status"] for d in now["items"]] == [d["status"] for d in first["drafts_page"]["items"]]


# --- fix round 2 (the verifier's R2-*, the data-safety red team's DR-*, the security red team's SR-*) ---------------


def test_a_resent_line_with_a_new_date_is_only_a_possible_duplicate(rig: SessionRig, tmp_path: Path) -> None:
    # owner, 2026-12-27 ("Stricter exact (Rec.)"): the bank sent F-1 again two days later: one review click, never
    # left out as "already in your ledger"
    drafts = by_ref(parse(rig, write(tmp_path, ofx(trn("-12.50", "CORNER BAKERY", "20260306", "F-1")))))
    assert drafts["F-1"]["status"]["needs"] == ["category", "review"]
    assert top(drafts["F-1"]) == ("same_id", "k:v1:ofx:F-1", 2)


CSV_RULE = RULE.format(text="payee", more="")


def _everything(rig: SessionRig, session_id: str, names: dict[str, str]) -> dict[tuple[str, int], Any]:
    """Every line of the import by (its file's name, its row): its candidates, each named by a ledger id or by the
    (file name, row) of the line, with its evidence."""
    drafts: dict[str, tuple[str, int]] = {}
    out: dict[tuple[str, int], Any] = {}
    rows: list[tuple[tuple[str, int], Any]] = []
    for source_id, name in names.items():
        for d in rig.get("import.drafts.list", session_id=session_id, source_id=source_id)["data"]["items"]:
            drafts[d["draft_id"]] = (name, d["row"])
            rows.append(((name, d["row"]), d["status"]))
    for who, status in rows:
        m = status["match"]
        if m is None:
            out[who] = (None, status["needs"])
            continue
        out[who] = (
            m["total"],
            [
                (
                    e["evidence"],
                    e["target"]["id"] if e["target"] is not None else drafts[e["draft_id"]],
                    e["days_apart"],
                )
                for e in m["candidates"]
            ],
            status["needs"],
        )
    return out


def test_files_added_in_any_order_give_every_line_the_same_match(tmp_path: Path) -> None:
    # no file order (owner, 2026-12-27: "Stricter exact", then "Show, don't pair"): a CSV with a pending text, an OFX
    # of the same month, and the CSV downloaded again later with a new line, added in three orders, against a
    # hand-typed posting: every line lists the same candidates
    ledger = [T("2026-03-20", "Grocer", "", (P(CHK, "-50.00"), P("Expenses:Food", "50.00")), id="hand-1")]
    files = {
        "bank_old.csv": "Date,Description,Amount\n19/03/2026,POS PENDING GROCER,-50.00\n18/03/2026,KIOSK,-4.00\n",
        "march.ofx": ofx_late(trn("-50.00", "GROCER", "20260320", "X-1"), trn("-4.00", "KIOSK", "20260318", "X-0")),
        "bank_new.csv": (
            "Date,Description,Amount\n19/03/2026,POS PENDING GROCER,-50.00\n18/03/2026,KIOSK,-4.00\n"
            "22/03/2026,BAKERY,-7.00\n"
        ),
    }
    seen: list[dict[tuple[str, int], Any]] = []
    for k, order in enumerate(
        (
            ("bank_old.csv", "march.ofx", "bank_new.csv"),
            ("bank_new.csv", "bank_old.csv", "march.ofx"),
            ("march.ofx", "bank_new.csv", "bank_old.csv"),
        )
    ):
        folder = tmp_path / str(k)
        folder.mkdir()
        rig = SessionRig(folder, ledger, ACCOUNTS, META)
        rig.rule("bank.yaml", CSV_RULE)
        session: str | None = None
        names: dict[str, str] = {}
        for name in order:
            data = files[name]
            more = {} if session is None else {"session_id": session}
            out = parse(rig, write(folder, data, name), **more)
            session = out["session_id"]
            names[out["source"]["source_id"]] = name
        assert session is not None
        seen.append(_everything(rig, session, names))
    # the order the files were added breaks ties between equal candidates only: the same flags, counts and candidates
    same = [
        {who: v if v[0] is None else (v[0], sorted(v[1], key=repr), v[2]) for who, v in got.items()} for got in seen
    ]
    assert same[1] == same[0]
    assert same[2] == same[0]
    got = seen[0]
    # nothing is silently new: only the bakery line has no candidate; the kiosk lines of the two CSVs and the OFX have
    # the same details (the same date, amount and payee as written; "Bank IDs only (Rec.)": never identical)
    assert [who for who, v in got.items() if v[0] is None] == [("bank_new.csv", 4)]
    assert ("same_details", ("bank_new.csv", 3), 0) in got[("bank_old.csv", 3)][1]
    assert ("same_details", ("march.ofx", 2), 0) in got[("bank_old.csv", 3)][1]
    assert got[("march.ofx", 1)][1][0] == ("nearby", "hand-1", 0)


def ofx_late(*lines: str) -> bytes:
    return v1(bank(*lines, acct="CHK-0042", end="20260330"))


def test_a_legacy_key_whose_source_account_names_no_leg_is_this_accounts(tmp_path: Path) -> None:
    # DR-4: v0.2.x wrote `source_account` on the transaction; the account was renamed since, so it names no leg of
    # the entry: the legacy id is this account's (a duplicate is "already in your ledger", never new or a transfer)
    ledger = [
        T(
            "2026-03-02",
            "Bakery",
            "",
            (P(CHK, "-12.50"), P("Expenses:Food", "12.50")),
            id="l1",
            meta={"external_id": "L-1", "external_id_type": "OFX", "source_account": "Assets:OldBank:Checking"},
        ),
        T(
            "2026-03-10",
            "Grocer",
            "",
            (P(CHK, "-7.00"), P("Expenses:Food", "7.00")),
            id="l2",
            meta={"external_id": "L-2", "external_id_type": "OFX", "source_account": "Assets:OldBank:Checking"},
        ),
    ]
    rig = SessionRig(tmp_path, ledger, ACCOUNTS, META)
    drafts = by_ref(
        parse(
            rig,
            write(tmp_path, ofx(trn("-12.50", "BAKERY", "20260302", "L-1"), trn("-7.00", "GROCER", "20260311", "L-2"))),
        )
    )
    assert top(drafts["L-1"]) == ("identical", "l1", 0)
    assert top(drafts["L-2"]) == ("same_id", "l2", 1)  # the same id a day later


def test_a_changed_id_scheme_on_the_same_day_is_nearby(tmp_path: Path) -> None:
    # DR-5: the bank changed its FITIDs between two downloads
    ledger = [
        T(
            "2026-03-12",
            "Albert Heijn",
            "",
            (P(CHK, "-48.20", meta={"import-key": "v1:ofx:OLD-12"}), P("Expenses:Food", "48.20")),
            id="ah",
        ),
    ]
    rig = SessionRig(tmp_path, ledger, ACCOUNTS, META)
    drafts = by_ref(parse(rig, write(tmp_path, ofx(trn("-48.20", "ALBERT HEIJN 1043", "20260312", "NEW-12")))))
    assert drafts["NEW-12"]["status"]["needs"] == ["category", "review"]
    assert top(drafts["NEW-12"]) == ("nearby", "ah", 0)


def test_a_dup_number_at_parse_skips_what_the_ledger_holds(tmp_path: Path) -> None:
    # R2-1 (ADR-0026 amendment of 2026-12-17, item 2): the ledger holds F-9 and F-9~dup2; a file reusing F-9 twice
    # numbers its second line ~dup3, and neither new line is "already in your ledger"
    ledger = [
        T("2026-03-01", "A", "", (P(CHK, "-4.00", meta={"import-key": "v1:ofx:F-9"}), P("Expenses:Food", "4.00"))),
        T(
            "2026-03-01",
            "B",
            "",
            (P(CHK, "-60.00", meta={"import-key": "v1:ofx:F-9~dup2"}), P("Expenses:Food", "60.00")),
        ),
    ]
    rig = SessionRig(tmp_path, ledger, ACCOUNTS, META)
    first = parse(
        rig, write(tmp_path, late(trn("-5.00", "C", "20260320", "F-9"), trn("-61.00", "D", "20260321", "F-9")))
    )
    items = first["drafts_page"]["items"]
    assert [d["keys"] for d in items] == [["v1:ofx:F-9"], ["v1:ofx:F-9~dup3"]]
    assert all(d["status"]["match"] is None or d["status"]["match"]["strongest"] != "identical" for d in items)
    # and what the import holds: a second file reusing F-9 twice takes the next number no line holds
    again = parse(
        rig,
        write(tmp_path, late(trn("-8.00", "E", "20260325", "F-9"), trn("-9.00", "F", "20260326", "F-9")), "e.ofx"),
        session_id=first["session_id"],
    )
    assert [d["keys"] for d in again["drafts_page"]["items"]] == [["v1:ofx:F-9"], ["v1:ofx:F-9~dup4"]]


def test_a_redownload_of_a_crowded_reused_id_is_never_silently_new(tmp_path: Path) -> None:
    # R2-2 (the verifier's test at parse): 20 lines of one day sharing FITID X, saved before, read again
    rows = [(f"-{k + 1}.00", f"SHOP {k}") for k in range(20)]
    keys = domain_line_keys([KeyRow(date(2026, 3, 20), Decimal(a), "EUR", p, ofx="X") for a, p in rows])
    ledger = [
        T("2026-03-20", p, "", (P(CHK, a, meta={"import-key": k[0]}), P("Expenses:Food", a[1:])), id=f"t{n}")
        for n, ((a, p), k) in enumerate(zip(rows, keys, strict=True))
    ]
    rig = SessionRig(tmp_path, ledger, ACCOUNTS, META)
    items = parse(rig, write(tmp_path, late(*(trn(a, p, "20260320", "X") for a, p in rows))))["drafts_page"]["items"]
    assert len(items) == 20
    assert [d["keys"] for d in items if d["status"]["match"] is None] == []
    # the bank repeats X: never identical, each lists its own posting to review
    assert top(items[0]) == ("same_details", "t0", 0)  # the same date, amount and payee; the id tells nothing
    assert items[0]["status"]["match"]["candidates"][0]["id_repeated"] is True
    assert all(top(d)[:2] == ("same_details", f"t{n}") for n, d in enumerate(items) if n)


def _no_fold(monkeypatch: pytest.MonkeyPatch) -> None:
    """A fold that frees nothing (S1515: the store folds at the bound before it refuses), so that what a call adds can
    be reckoned to the byte."""
    from app.platform.sessions import SessionStore

    def nothing(*_args: Any) -> None:
        return None

    monkeypatch.setattr(SessionStore, "_fold", nothing)


@pytest.mark.error_code("IMPORT_TOO_LARGE")
def test_an_import_holds_at_most_its_byte_bound(
    rig: SessionRig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # SR-H2 (owner, 2026-12-27: "Same 64 MiB cap (Rec.)": "A file that would cross it is refused with its reason, and
    # nothing already in the session is touched"): the bound made small here to reach it
    from app.platform import staged

    def size() -> int:  # what the bound counts: the edit log and the drafts
        return sum(len(v) for k, v in rig.files().items() if k.endswith(".jsonl"))

    _no_fold(monkeypatch)
    first = parse(rig, write(tmp_path, ofx(*LINES[:2])))
    before = size()
    parse(rig, write(tmp_path, ofx(LINES[5]), "c.ofx"), session_id=first["session_id"])
    step = size() - before  # what one more one-line file adds
    bound = size() + step + 100
    bounds = tuple(
        staged.FamilyBound(b.family, b.window, b.per_ai_client, bound) if b.family == "import" else b
        for b in staged.BOUNDS
    )
    monkeypatch.setattr(staged, "BOUNDS", bounds)
    held = rig.files()
    r = rig.post(
        "import.parse_file",
        {
            "request_id": uid(),
            "session_id": first["session_id"],
            "file": {"path": write(tmp_path, ofx(*LINES), "b.ofx")},
        },
    )
    assert r.status_code == 409, r.text
    err = body(r)["error"]
    assert (err["code"], err["details"]) == ("IMPORT_TOO_LARGE", {"bound": bound})
    assert rig.files() == held  # nothing already in the session is touched, no file of the call is left
    fits = parse(rig, write(tmp_path, ofx(LINES[6]), "d.ofx"), session_id=first["session_id"])
    assert fits["session_revision"] == first["session_revision"] + 2
    assert size() <= bound


@pytest.mark.error_code("IMPORT_TOO_LARGE")
def test_the_bound_counts_the_drafts_held_and_the_files_own(
    rig: SessionRig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # SR-H2: the bound is the session's edit log and its drafts, the file's own included: a file that would pass it by
    # one byte is refused, one that reaches it exactly goes in; S1515: when a fold makes the room, it goes in too
    from app.platform import staged

    def size() -> int:
        return sum(len(v) for k, v in rig.files().items() if k.endswith(".jsonl"))

    def bound(n: int) -> None:
        bounds = tuple(
            staged.FamilyBound(b.family, b.window, b.per_ai_client, n) if b.family == "import" else b
            for b in staged.BOUNDS
        )
        monkeypatch.setattr(staged, "BOUNDS", bounds)

    folding = pytest.MonkeyPatch()
    _no_fold(folding)
    first = parse(rig, write(tmp_path, ofx(*LINES[:2])))
    before = size()
    rid = "00000000-0000-4000-8000-000000000001"
    payload = {"request_id": rid, "session_id": first["session_id"]}
    rig.ok(
        "import.parse_file",
        {**payload, "file": {"path": write(tmp_path, ofx(trn("-3.00", "CAFE", "20260311", "F-6")), "c.ofx")}},
    )
    step = size() - before  # what this one-line file added
    payload["request_id"] = "00000000-0000-4000-8000-000000000002"
    nxt = {**payload, "file": {"path": write(tmp_path, ofx(trn("-4.00", "CAFE", "20260311", "F-8")), "d.ofx")}}
    bound(size() + step - 1)
    held = rig.files()
    assert body(rig.post("import.parse_file", nxt))["error"]["code"] == "IMPORT_TOO_LARGE"
    assert rig.files() == held
    bound(size() + step)
    rig.ok("import.parse_file", nxt)
    assert size() == before + 2 * step
    folding.undo()
    third = {**payload, "request_id": uid()}
    third["file"] = {"path": write(tmp_path, ofx(trn("-5.00", "CAFE", "20260311", "F-9")), "e.ofx")}
    assert rig.ok("import.parse_file", third)["session_revision"] == 4
    assert size() < before + 2 * step
    listed = rig.get("import.drafts.list", session_id=first["session_id"])["data"]["items"]
    assert [d["anchor"]["amount"] for d in listed][-3:] == ["-3.00", "-4.00", "-5.00"]


@pytest.mark.error_code("IMPORT_TOO_LARGE")
def test_a_new_import_whose_file_alone_passes_the_bound_is_refused(
    rig: SessionRig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.platform import staged

    assert staged.bytes_bound("import") == staged.MAX_DRAFT_BYTES == 64 * 1024 * 1024  # the owner's 64 MiB
    bounds = tuple(
        staged.FamilyBound(b.family, b.window, b.per_ai_client, 2000) if b.family == "import" else b
        for b in staged.BOUNDS
    )
    monkeypatch.setattr(staged, "BOUNDS", bounds)
    from app.platform import sessions

    written: list[int] = []  # the drafts' bytes handed to the file: they stop at the bound, never the whole file's
    real = sessions.files.write_new

    def counted(folder: Path, name: str, chunks: Any, stop: Any = None) -> None:
        def each() -> Any:
            for chunk in chunks:
                if name.startswith("drafts-") and name.endswith(".jsonl"):
                    written.append(len(chunk))
                yield chunk

        real(folder, name, each(), *(() if stop is None else (stop,)))

    monkeypatch.setattr(sessions.files, "write_new", counted)
    many = ofx(*(trn(f"-{k + 1}.00", f"SHOP {k}", "20260310", f"M-{k}") for k in range(200)))
    r = rig.post("import.parse_file", {"request_id": uid(), "file": {"path": write(tmp_path, many)}})
    assert body(r)["error"]["code"] == "IMPORT_TOO_LARGE"
    assert rig.files() == {}
    assert 0 < sum(written) <= 2000


def test_the_earlier_lines_are_read_with_the_edit_log_read_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # SR-H1: a page read per hundred drafts read the whole edit log each time; the earlier lines are read in one pass
    from app.platform.sessions import SessionStore

    rig = SessionRig(tmp_path, [], ACCOUNTS, META)
    rig.rule("bank.yaml", CSV_RULE)
    rows = "".join(f"{1 + k % 28:02d}/03/2026,SHOP {k},-{k + 1}.00\n" for k in range(250))
    first = parse(rig, write(tmp_path, "Date,Description,Amount\n" + rows, "bank_a.csv"))
    one = "Date,Description,Amount\n01/03/2026,SHOP 0,-1.00\n"
    parse(rig, write(tmp_path, one, "bank_b.csv"), session_id=first["session_id"])  # an edit: line 1 restatused
    reads: list[str] = []
    real = SessionStore._lines  # pyright: ignore[reportPrivateUsage]

    def counted(self: SessionStore, folder: Path, folded: int, *, after: int) -> Any:
        reads.append(str(folder))
        return real(self, folder, folded, after=after)

    def no_page(*_a: object, **_k: object) -> object:
        msg = "a page read"
        raise AssertionError(msg)

    monkeypatch.setattr(SessionStore, "_lines", counted)
    monkeypatch.setattr(SessionStore, "_page", no_page)
    parse(rig, write(tmp_path, one.replace("SHOP 0", "SHOP X"), "bank_c.csv"), session_id=first["session_id"])
    assert len(reads) <= 2  # the drafts' one pass, and a fold the call may make after its commit point


def test_a_stop_while_the_earlier_lines_are_read_decides_nothing(tmp_path: Path) -> None:
    # SR-H1: the one-pass read asks the stop at each draft
    from app.platform.sessions import StoppedRead

    rig = SessionRig(tmp_path, [], ACCOUNTS, META)
    first = parse(rig, write(tmp_path, ofx(*LINES)))
    source = {first["source"]["source_id"]}
    got = rig.store.drafts(WINDOW, first["session_id"], source, lambda d: d["draft_id"], lambda: False)
    assert got == [d["draft_id"] for d in first["drafts_page"]["items"]]
    with pytest.raises(StoppedRead):
        rig.store.drafts(WINDOW, first["session_id"], source, lambda d: d, lambda: True)


def test_the_ledger_is_read_only_around_each_lines_date(rig: SessionRig) -> None:
    # SR-M: a file of two lines years apart read every posting between them; only 30 days around each line are read
    from app.importing.matching import windows
    from app.mirror import listing

    assert windows([date(1995, 1, 1), date(2030, 1, 1), date(1995, 1, 20)]) == [
        ("1994-12-02", "1995-02-19"),
        ("2029-12-02", "2030-01-31"),
    ]
    assert windows([date(2026, 3, 1), date(2026, 5, 1)]) == [("2026-01-30", "2026-05-31")]  # touching: one
    assert windows([date(2026, 3, 1), date(2026, 5, 3)]) == [("2026-01-30", "2026-03-31"), ("2026-04-03", "2026-06-02")]
    assert windows([date.min, date(1, 1, 20)]) == [("0001-01-01", "0001-02-19")]  # S1518: no line lies beyond
    assert windows([date.max, date(9999, 12, 5), date(9999, 12, 1)]) == [("9999-11-01", "9999-12-31")]
    con = sqlite3.connect(rig.folder / GEN1)
    try:
        got = listing.match_candidates(con, CHK, "EUR", [("2026-02-02", "2026-03-03"), ("2026-03-09", "2026-04-08")])
        assert [(r.date, r.transaction_id) for r in got][1:] == [("2026-03-10", "legacy-5"), ("2026-03-25", "legacy-7")]
        assert got[0].date == "2026-03-01"  # the opening; nothing of 03-04 to 03-08
        assert {r.transaction_id: r.legs for r in got}["legacy-5"] == frozenset({"Expenses:Food"})
        near = listing.match_candidates(con, CHK, "EUR", [("2026-03-06", "2026-03-06")])
        assert [(r.transaction_id, r.other_leg_keyed, r.legs) for r in near] == [
            ("k:v1:ofx:S-9", True, frozenset({"Assets:Bank:Savings"}))
        ]
        assert listing.match_candidates(con, CHK, "EUR", []) == []
    finally:
        con.close()


# --- fix round 3: flag everything, decide nothing (owner, 2026-12-27: "1. A") ----------------------------------------


def test_no_candidate_leaves_a_line_out_or_decides_it(rig: SessionRig, tmp_path: Path) -> None:
    # every line with a candidate, whatever its evidence (identical in your ledger, identical in this import, a
    # transfer, nearby), is flagged for review with its evidence; none is decided for the user. Must not pass: a line
    # with a candidate that carries no `review` (it would be left out, or saved, without the user's decision)
    first = parse(rig, write(tmp_path, ofx(*LINES)))
    second = parse(rig, write(tmp_path, ofx(LINES[0], LINES[2]), "b.ofx"), session_id=first["session_id"])
    seen: set[tuple[str, str]] = set()
    for page in (listed(rig, first)["drafts_page"]["items"], second["drafts_page"]["items"]):
        for d in page:
            m = d["status"]["match"]
            if m is None:
                assert "review" not in d["status"]["needs"]
                continue
            seen.update((e["evidence"], e["against"]) for e in m["candidates"])
            assert d["status"]["needs"] == ["category", "review"], d
            assert m["candidates"]  # its evidence
    assert {
        ("identical", "ledger"),
        ("identical", "session"),
        ("transfer", "ledger"),
        ("nearby", "ledger"),
    } <= seen


@pytest.mark.parametrize("evidence", ["identical", "transfer", "same_details", "same_id", "nearby"])
def test_an_earlier_line_given_any_candidate_needs_review(evidence: str) -> None:
    # the restatus of an earlier file's line follows the same rule as a new line's draft: any candidate needs review
    from app.importing.matching import earlier_line, restatus

    held = {
        "draft_id": "d1",
        "date": "2026-03-04",
        "payee": "SHOP",
        "narration": "",
        "keys": ["v1:h:1"],
        "anchor": {"account": CHK, "amount": "-1.00", "currency": "EUR"},
        "status": {"needs": ["category"], "match": None},
    }
    new = restatus(earlier_line(held), {"strongest": evidence, "total": 1, "total_exact": True, "candidates": []})
    assert new is not None
    assert new["needs"] == ["category", "review"]
    # a flag is never cleared by a later file (RT2-3): a line whose candidates went is re-opened for the user's decision
    assert restatus(earlier_line({**held, "status": new}), None) == {"needs": ["category", "review"], "match": None}


# --- fix round 4 (owner, 2026-12-27: "Group copies first (Rec.)", "Flag them all (Rec.)") ---------------------------


def _all(rig: SessionRig, session_id: str, sources: list[str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for s in sources:
        out += rig.get("import.drafts.list", session_id=session_id, source_id=s)["data"]["items"]
    return out


@pytest.mark.parametrize("second", [["10", "12", "14"], ["10", "11"], ["08", "10"]])
def test_overlapping_csv_downloads_are_flagged_line_by_line(tmp_path: Path, second: list[str]) -> None:
    # RT2-1 (the data-safety red team's probes 7 and 7b) under "Bank IDs only (Rec.)": two overlapping CSV downloads
    # (no bank id) of coffees a day or two apart. Every copy is flagged, a copy by "same_details"; the user leaves the
    # copies out one by one
    rig = SessionRig(tmp_path, [], ACCOUNTS, META)
    rig.rule("bank.yaml", CSV_RULE)
    first_days = ["08", "10", "12"] if len(second) == 3 else ["08", "10"]
    one = "Date,Description,Amount\n" + "".join(f"{d}/03/2026,CAFE,-3.50\n" for d in first_days)
    two = "Date,Description,Amount\n" + "".join(f"{d}/03/2026,CAFE,-3.50\n" for d in second)
    a = parse(rig, write(tmp_path, one, "bank_1.csv"))
    b = parse(rig, write(tmp_path, two, "bank_2.csv"), session_id=a["session_id"])
    sources = [a["source"]["source_id"], b["source"]["source_id"]]
    drafts = _all(rig, a["session_id"], sources)
    assert all(d["status"]["match"] is not None for d in drafts)  # each has a coffee in the other file nearby
    assert all(d["status"]["needs"] == ["category", "review"] for d in drafts)
    copies = {d["date"] for d in drafts if d["status"]["match"]["strongest"] == "same_details"}
    assert copies == {f"2026-03-{x}" for x in set(first_days) & set(second)}


@pytest.mark.parametrize("second", [["10", "12", "14"], ["10", "11"], ["08", "10"]])
def test_overlapping_ofx_downloads_flag_every_copy_identical(tmp_path: Path, second: list[str]) -> None:
    # the same with the bank's ids: each copy is labelled identical, a bank id, and waits for the user like any line
    rig = SessionRig(tmp_path, [], ACCOUNTS, META)
    first_days = ["08", "10", "12"] if len(second) == 3 else ["08", "10"]

    def dl(days: list[str]) -> bytes:
        return ofx(*(trn("-3.50", "CAFE", f"202603{d}", f"C{d}") for d in days))

    a = parse(rig, write(tmp_path, dl(first_days), "a.ofx"))
    b = parse(rig, write(tmp_path, dl(second), "b.ofx"), session_id=a["session_id"])
    sources = [a["source"]["source_id"], b["source"]["source_id"]]
    drafts = _all(rig, a["session_id"], sources)
    assert all(d["status"]["needs"] == ["category", "review"] for d in drafts)
    copies = {f"2026-03-{x}" for x in set(first_days) & set(second)}
    for d in drafts:
        e = d["status"]["match"]["candidates"][0]
        if d["date"] in copies:
            assert (e["evidence"], e["id_source"], e["id_repeated"]) == ("identical", "bank", False)
        else:
            assert e["evidence"] != "identical"


# --- fix round 6 (owner, 2026-12-27: "Bank IDs only (Rec.)"; RT3-1, RT3-2, V4-2) --------------------------------------

# a card cycle cut by posting date with lines shown by purchase date: metro ride A (purchased 03-10, posted 03-10) in
# the first statement, ride B (purchased 03-10, posted 03-11) in the next: two rides, the same date, amount and payee
CYCLE_1 = "Date,Description,Amount\n05/03/2026,GROCER,-40.00\n10/03/2026,METRO,-2.90\n"
CYCLE_2 = "Date,Description,Amount\n10/03/2026,METRO,-2.90\n12/03/2026,BAKERY,-6.00\n"


def test_two_look_alike_purchases_split_across_two_statements_are_both_flagged(tmp_path: Path) -> None:
    # RT3-1 (the red team's test): each file keys its ride at ordinal 0, so both carry one content key; before fix
    # round 6 they were "identical" and the bulk leave-out (removed in fix round 7) dropped ride B
    rig = SessionRig(tmp_path, [], ACCOUNTS, META)
    rig.rule("bank.yaml", CSV_RULE)
    a = parse(rig, write(tmp_path, CYCLE_1, "bank_cycle1.csv"))
    b = parse(rig, write(tmp_path, CYCLE_2, "bank_cycle2.csv"), session_id=a["session_id"])
    sources = [a["source"]["source_id"], b["source"]["source_id"]]
    drafts = _all(rig, a["session_id"], sources)
    rides = [d for d in drafts if d["date"] == "2026-03-10"]
    assert rides[0]["keys"] == rides[1]["keys"]
    assert [d["status"]["match"]["strongest"] for d in rides] == ["same_details", "same_details"]
    assert all(d["status"]["needs"] == ["category", "review"] for d in rides)
    assert [d["status"]["match"]["candidates"][0]["id_source"] for d in rides] == ["content", "content"]


def test_a_look_alike_of_a_saved_line_is_never_identical(tmp_path: Path) -> None:
    # RT3-1 against the ledger (the red team's test): ride A was saved from the first statement with its content key;
    # the next statement's ride B carries the same key
    key = h_element(date(2026, 3, 10), Decimal("-2.90"), "EUR", "METRO", 0)
    ledger = [
        T("2026-03-01", "Opening", "", (P(CHK, "1000.00"), P("Equity:Opening", "-1000.00"))),
        T(
            "2026-03-10",
            "METRO",
            "",
            (P(CHK, "-2.90", meta={"import-key": key}), P("Expenses:Car", "2.90")),
            id="ride-A",
        ),
    ]
    rig = SessionRig(tmp_path, ledger, ACCOUNTS, META)
    rig.rule("bank.yaml", CSV_RULE)
    b = parse(rig, write(tmp_path, CYCLE_2, "bank_cycle2.csv"))
    drafts = _all(rig, b["session_id"], [b["source"]["source_id"]])
    assert drafts[0]["keys"] == [key]
    assert top(drafts[0]) == ("same_details", "ride-A", 0)
    assert drafts[0]["status"]["needs"] == ["category", "review"]


OTHER_RULE = (
    RULE.format(text="payee", more="match_window_days: 0")
    .replace("bank_*.csv", "other_*.csv")
    .replace("Test Bank", "Other Bank")
)


def test_a_later_files_window_never_relists_an_earlier_line(tmp_path: Path) -> None:
    # RT3-2 (the red team's test): file A (window 3) has a line 2 days from the hand-typed Honda posting; file B's rule
    # says 0. A's line keeps its candidate: each line is read with its own file's window
    rig = SessionRig(tmp_path, LEDGER, ACCOUNTS, META)
    rig.rule("bank.yaml", CSV_RULE)
    rig.rule("other.yaml", OTHER_RULE)
    a = parse(rig, write(tmp_path, "Date,Description,Amount\n07/03/2026,HONDA FIN,-389.00\n", "bank_a.csv"))
    before = a["drafts_page"]["items"][0]["status"]
    assert before["match"]["candidates"][0]["days_apart"] == 2
    parse(
        rig,
        write(tmp_path, "Date,Description,Amount\n20/03/2026,SHOP,-1.00\n", "other_b.csv"),
        session_id=a["session_id"],
    )
    assert _all(rig, a["session_id"], [a["source"]["source_id"]])[0]["status"] == before


def test_an_earlier_files_own_window_is_kept_when_a_later_file_is_read(tmp_path: Path) -> None:
    # RT3-2: file A's rule says window 0, its line 2 days from the hand-typed Honda posting: no candidate; a later
    # file of the default window (3) leaves it so (the window A was read with is held in its source)
    rig = SessionRig(tmp_path, LEDGER, ACCOUNTS, META)
    rig.rule("bank.yaml", CSV_RULE)
    rig.rule("other.yaml", OTHER_RULE)
    a = parse(rig, write(tmp_path, "Date,Description,Amount\n07/03/2026,HONDA FIN,-389.00\n", "other_a.csv"))
    assert a["drafts_page"]["items"][0]["status"]["match"] is None
    parse(
        rig,
        write(tmp_path, "Date,Description,Amount\n20/03/2026,SHOP,-1.00\n", "bank_b.csv"),
        session_id=a["session_id"],
    )
    assert _all(rig, a["session_id"], [a["source"]["source_id"]])[0]["status"]["match"] is None


@pytest.mark.parametrize("order", ["window_3_first", "window_0_first"])
def test_two_files_with_other_windows_list_each_other_whatever_the_order(tmp_path: Path, order: str) -> None:
    # RT3-2 (the red team's test): the same coffee, in a file of window 3 and, dated two days later, in a file of
    # window 0: the pair takes the wider window, so each line lists the other, in either order
    rig = SessionRig(tmp_path, [], ACCOUNTS, META)
    rig.rule("bank.yaml", CSV_RULE)
    rig.rule("other.yaml", OTHER_RULE)
    fa = write(tmp_path, "Date,Description,Amount\n07/03/2026,CAFE,-4.40\n", "bank_a.csv")
    fb = write(tmp_path, "Date,Description,Amount\n09/03/2026,CAFE,-4.40\n", "other_b.csv")
    first_, second_ = (fa, fb) if order == "window_3_first" else (fb, fa)
    x = parse(rig, first_)
    y = parse(rig, second_, session_id=x["session_id"])
    drafts = _all(rig, x["session_id"], [x["source"]["source_id"], y["source"]["source_id"]])
    assert [top(d)[0::2] for d in drafts] == [("nearby", 2), ("nearby", 2)]
    assert all(d["status"]["needs"] == ["category", "review"] for d in drafts)


def test_a_bank_that_reuses_ids_flags_both_purchases(tmp_path: Path) -> None:
    # H1 (the data-safety red team's p1_order): one FITID on every line; a morning download (the kiosk) and an
    # evening one (a bakery, then the kiosk). The bank repeats the id, so nothing is identical, and every line is
    # flagged for the user
    rig = SessionRig(tmp_path, [], ACCOUNTS, META)
    a = parse(rig, write(tmp_path, ofx(trn("-5.00", "KIOSK", "20260310", "0")), "a.ofx"))
    b = parse(
        rig,
        write(tmp_path, ofx(trn("-5.00", "BAKERY", "20260310", "0"), trn("-5.00", "KIOSK", "20260310", "0")), "b.ofx"),
        session_id=a["session_id"],
    )
    sources = [a["source"]["source_id"], b["source"]["source_id"]]
    drafts = _all(rig, a["session_id"], sources)
    assert [d["keys"] for d in drafts] == [["v1:ofx:0"], ["v1:ofx:0"], ["v1:ofx:0~dup2"]]
    assert all(d["status"]["needs"] == ["category", "review"] for d in drafts)
    bakery = drafts[1]["status"]["match"]["candidates"][0]
    assert (bakery["evidence"], bakery["id_repeated"], bakery["draft_id"]) == ("same_id", True, drafts[0]["draft_id"])


def test_a_crowd_is_listed_to_its_bound_and_counted(tmp_path: Path) -> None:
    from app.domain.match import MAX_LISTED

    ledger = [
        T("2026-03-04", f"Cafe {k}", "", (P(CHK, "-3.00"), P("Expenses:Food", "3.00")), id=f"c{k}") for k in range(12)
    ]
    rig = SessionRig(tmp_path, ledger, ACCOUNTS, META)
    (d,) = parse(rig, write(tmp_path, ofx(trn("-3.00", "CAFE", "20260304", "C-1"))))["drafts_page"]["items"]
    m = d["status"]["match"]
    assert (len(m["candidates"]), m["total"], m["total_exact"]) == (MAX_LISTED, 12, True)


def test_a_reworded_line_a_day_from_its_ledger_twin_is_flagged(tmp_path: Path) -> None:
    # Q2 (owner, 2026-12-27: "Flag them all (Rec.)"): a bank that changed its id scheme and reworded the payee, the
    # line a day from its ledger twin: a possible duplicate, never silently new; and V3-1 at parse (25 lines of one day)
    def keyed(payee: str, key: str, tid: str) -> T:
        legs = (P(CHK, "-10.00", meta={"import-key": key}), P("Expenses:Food", "10.00"))
        return T("2026-03-04", payee, "", legs, id=tid)

    ledger = [
        keyed("POS 4411 SWIGGY", "v1:ofx:OLD-0", "s0"),
        *(keyed(f"SHOP {k}", f"v1:ofx:OLD{k}", f"t{k}") for k in range(1, 25)),
    ]
    rig = SessionRig(tmp_path, ledger, ACCOUNTS, META)
    lines = [
        trn("-10.00", "UPI/SWIGGY/BLR", "20260305", "NEW-0"),
        *(trn("-10.00", f"SHOP {k}", "20260304", f"NEW{k}") for k in range(1, 25)),
    ]
    out = parse(rig, write(tmp_path, ofx(*lines)))
    items = rig.get("import.drafts.list", session_id=out["session_id"])["data"]["items"]
    assert len(items) == 25
    assert [d["payee"] for d in items if d["status"]["match"] is None] == []


def test_two_lines_and_one_posting_each_list_the_posting(tmp_path: Path) -> None:
    # RT2-4's shape without pairing: two coffees against one hand-typed coffee; each lists it, nothing chooses which
    # line "has" it, and the two lines of one file never list each other
    ledger = [T("2026-03-11", "Coffee", "", (P(CHK, "-3.00"), P("Expenses:Food", "3.00")), id="c1")]
    rig = SessionRig(tmp_path, ledger, ACCOUNTS, META)
    drafts = by_ref(
        parse(
            rig,
            write(tmp_path, ofx(trn("-3.00", "COFFEE", "20260311", "C-1"), trn("-3.00", "COFFEE", "20260311", "C-2"))),
        )
    )
    assert [[top(d)] for d in drafts.values()] == [[("nearby", "c1", 0)]] * 2
    assert all(d["status"]["match"]["total"] == 1 for d in drafts.values())


def test_a_file_in_another_currency_never_clears_an_earlier_lines_flag(tmp_path: Path) -> None:
    # V3-3 (the verifier's test): the earlier lines read are the anchor's in the file's currency; a USD file never
    # re-matches the EUR lines. Must not pass: the EUR line losing `review`
    ledger = [
        T(
            "2026-03-04",
            "Corner Bakery",
            "",
            (P(CHK, "-12.50", meta={"import-key": "v1:ofx:F-1"}), P("Expenses:Food", "12.50")),
            id="k1",
        )
    ]
    rig = SessionRig(tmp_path, ledger, ACCOUNTS, META)
    first = parse(rig, write(tmp_path, ofx(trn("-12.50", "CORNER BAKERY", "20260304", "F-1")), "eur.ofx"))
    assert first["drafts_page"]["items"][0]["status"]["needs"] == ["category", "review"]
    usd = v1(bank(trn("-5.00", "SHOP", "20260305", "U-1"), acct="CHK-0042", end="20260316", curdef="USD"))
    r = rig.post(
        "import.parse_file",
        {"request_id": uid(), "session_id": first["session_id"], "file": {"path": write(tmp_path, usd, "usd.ofx")}},
    )
    assert r.status_code == 200, r.text
    items = listed(rig, first)["drafts_page"]["items"]
    assert items[0]["status"]["match"] is not None
    assert items[0]["status"]["needs"] == ["category", "review"]


# --- fix round 7 (owner, 2026-12-28: "Remove the bulk buttons (Rec.)"; R4-1 to R4-4, V5-2, V5-4) ----------------------

OPENING = T("2026-03-01", "Opening", "", (P(CHK, "1000.00"), P("Equity:Opening", "-1000.00")))


def _ofx_from(*lines: str, start: str) -> bytes:
    return v1(bank(*lines, acct="CHK-0042", start=start, end="20260316", balance=""))


# the data-safety red team's run 4: FITIDs numbered again in each download. Download 1 (to 03-10 noon): the grocer
# (FITID 1), ride A (FITID 2); download 2 (from 03-10): ride A again (FITID 1), ride B, a new ride (FITID 2)
R4_D1 = _ofx_from(trn("-40.00", "GROCER", "20260309", "1"), trn("-2.90", "METRO", "20260310", "2"), start="20260301")
R4_D2 = _ofx_from(trn("-2.90", "METRO", "20260310", "1"), trn("-2.90", "METRO", "20260310", "2"), start="20260310")


def _rides(drafts: list[dict[str, Any]], source: str) -> dict[str, dict[str, Any]]:
    return {d["reference"]: d for d in drafts if d["source_id"] == source and d["date"] == "2026-03-10"}


def test_r4_1_ids_renumbered_per_download_leave_both_rides_flagged(tmp_path: Path) -> None:
    # R4-1: ride B (download 2's FITID 2) is labelled identical to download 1's ride A; the label leaves nothing out:
    # both of download 2's rides wait for the user, each with its candidates
    rig = SessionRig(tmp_path, [OPENING], ACCOUNTS, META)
    a = parse(rig, write(tmp_path, R4_D1, "d1.ofx"))
    b = parse(rig, write(tmp_path, R4_D2, "d2.ofx"), session_id=a["session_id"])
    sources = [a["source"]["source_id"], b["source"]["source_id"]]
    rides = _rides(_all(rig, a["session_id"], sources), sources[1])
    assert all(d["status"]["needs"] == ["category", "review"] for d in rides.values())
    assert rides["2"]["status"]["match"]["strongest"] == "identical"
    assert rides["1"]["status"]["match"]["strongest"] == "same_details"


@pytest.mark.parametrize(
    "saved",
    [
        T(
            "2026-03-10",
            "METRO",
            "",
            (P(CHK, "-2.90", meta={"import-key": "v1:ofx:2"}), P("Expenses:Car", "2.90")),
            id="ride-A",
        ),
        T(
            "2026-03-10",
            "METRO",
            "",
            (P(CHK, "-2.90"), P("Expenses:Car", "2.90")),
            meta={"external_id": "2", "external_id_type": "OFX", "source_account": CHK},
            id="ride-A",
        ),
    ],
    ids=["R4-2-saved", "R4-4-legacy"],
)
def test_r4_a_saved_ride_sharing_a_fitid_leaves_both_new_rides_flagged(tmp_path: Path, saved: Any) -> None:
    # R4-2 (ride A saved from download 1 with FITID 2) and R4-4 (a v0.3 entry's legacy OFX id 2)
    rig = SessionRig(tmp_path, [OPENING, saved], ACCOUNTS, META)
    b = parse(rig, write(tmp_path, R4_D2, "d2.ofx"))
    rides = _rides(_all(rig, b["session_id"], [b["source"]["source_id"]]), b["source"]["source_id"])
    assert all(d["status"]["needs"] == ["category", "review"] for d in rides.values())
    assert [top(rides[r]) for r in ("1", "2")] == [("same_details", "ride-A", 0), ("identical", "ride-A", 0)]


def test_r4_3_a_fitid_made_from_the_content_leaves_the_second_ride_flagged(tmp_path: Path) -> None:
    fit = "20260310-2.90-METRO"
    ride_a = T(
        "2026-03-10",
        "METRO",
        "",
        (P(CHK, "-2.90", meta={"import-key": f"v1:ofx:{fit}"}), P("Expenses:Car", "2.90")),
        id="ride-A",
    )
    rig = SessionRig(tmp_path, [OPENING, ride_a], ACCOUNTS, META)
    st2 = _ofx_from(trn("-2.90", "METRO", "20260310", fit), trn("-6.00", "BAKERY", "20260312", "B"), start="20260310")
    (ride_b, bakery) = parse(rig, write(tmp_path, st2, "st2.ofx"))["drafts_page"]["items"]
    assert (top(ride_b), ride_b["status"]["needs"]) == (("identical", "ride-A", 0), ["category", "review"])
    assert bakery["status"]["match"] is None


def test_look_alikes_in_two_csvs_have_the_same_details_whatever_their_ordinal(tmp_path: Path) -> None:
    # V5-2 (the verifier's probe at parse): CSV 1 holds two look-alike rides (ordinals 0 and 1), CSV 2 one; CSV 2's
    # ride lists both with the same details, one by its content key, one by its fields
    rig = SessionRig(tmp_path, [], ACCOUNTS, META)
    rig.rule("bank.yaml", CSV_RULE)
    a = parse(
        rig, write(tmp_path, "Date,Description,Amount\n10/03/2026,METRO,-2.90\n10/03/2026,METRO,-2.90\n", "bank_1.csv")
    )
    b = parse(
        rig,
        write(tmp_path, "Date,Description,Amount\n10/03/2026,METRO,-2.90\n", "bank_2.csv"),
        session_id=a["session_id"],
    )
    (ride,) = _all(rig, a["session_id"], [b["source"]["source_id"]])
    got = sorted((e["evidence"], e["id_source"] or "") for e in ride["status"]["match"]["candidates"])
    assert got == [("same_details", ""), ("same_details", "content")]
