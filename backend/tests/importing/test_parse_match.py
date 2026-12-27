"""`import.parse_file` matches each line before it is staged (A-import B.2 "Matching", "The Draft", "The import key";
Flow 1 step 3, Flow 2's overlapping files; slice I5 part 1, S1510; CAP-IMP-DEDUPE, CAP-IMP-TRANSFER-PAIR), over the
HTTP edge and through MCP, with a real session store and a synthetic mirror (INV-23: every name, amount, id and date
is invented).

Spec, from the design: each draft carries its import key elements (`keys`: `v1:ofx:<FITID>`, else `v1:h:` over the
date, amount, currency, the payee or, when the rule maps none, the narration, and the ordinal) and, when the matcher
finds one, `status.match {kind, against, matches: [{target | draft_id, date, payee, amount, account, days_apart,
payee_likeness}]}`: `exact` (a shared key element, or a legacy `ofx_id`/`external_id`, with the same amount and the
same date: already in your ledger, left out by default; owner, 2026-12-27: "Stricter exact (Rec.)"),
`transfer_counterpart` (the unkeyed leg of a transfer whose other leg carries the other statement's key), `possible`
(the same id otherwise within 30 days, the same amount within `match_window_days`, or other ids the same day with
alike payees: `needs` gains `review`). Matching is against the ledger's postings on the anchor account at the call's
generation and the import's other files of the same account (`against: session`), one assignment whatever the order
the files were added; a line left without a pair that had a candidate is a possible duplicate all the same. A posting
on another account, a legacy `content_hash` and a line with no candidate change nothing. A repeat answers its first
answer; a fault or a stop in the matcher stages nothing; an import holds at most 64 MiB (owner, 2026-12-27: "Same 64
MiB cap (Rec.)").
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


def test_each_line_is_matched_against_the_ledger_before_it_is_staged(rig: SessionRig, tmp_path: Path) -> None:
    drafts = by_ref(parse(rig, write(tmp_path, ofx(*LINES))))
    assert [d["keys"] for d in drafts.values()] == [[f"v1:ofx:F-{n}"] for n in range(1, 8)]

    exact = drafts["F-1"]["status"]
    assert exact["needs"] == ["category", "review"]  # flagged for the user to decide, never left out by default
    assert exact["match"]["kind"] == "exact"
    assert exact["match"]["against"] == "ledger"
    assert exact["match"]["matches"] == [
        {
            "target": {"id": "k:v1:ofx:F-1", "content_hash": exact["match"]["matches"][0]["target"]["content_hash"]},
            "draft_id": None,
            "date": "2026-03-04",
            "payee": "Corner Bakery",
            "amount": "-12.50",
            "account": CHK,
            "days_apart": 0,
            "payee_likeness": 100,
            "shared": False,
        }
    ]

    possible = drafts["F-2"]["status"]
    assert possible["needs"] == ["category", "review"]
    assert (possible["match"]["kind"], possible["match"]["against"]) == ("possible", "ledger")
    (entry,) = possible["match"]["matches"]
    assert (entry["target"]["id"], entry["days_apart"], entry["payee_likeness"]) == ("hand-1", 0, 100)

    transfer = drafts["F-4"]["status"]
    assert transfer["needs"] == ["category", "review"]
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
    match = drafts["F-5"]["status"]["match"]
    assert (match["kind"], match["matches"][0]["target"]["id"]) == ("transfer_counterpart", "legacy-5")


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
    # F-1 is in the ledger and in both files: one copy is already in your ledger, the other already in this import
    # (it points at the first), whichever file was added first; F-3 is in both files only
    for ref in ("F-1", "F-3"):
        pair = sorted(
            [(earlier[ref]["status"]["match"], earlier[ref]), (drafts[ref]["status"]["match"], drafts[ref])],
            key=lambda m: m[0] is not None and m[0]["against"] == "session",
        )
        (kept_match, kept), (match, _twin) = pair
        assert (match["kind"], match["against"], match["matches"][0]["target"]) == ("exact", "session", None)
        assert match["matches"][0]["draft_id"] == kept["draft_id"]
        assert (kept_match and kept_match["against"]) == ("ledger" if ref == "F-1" else None)
    # F-8 has another OFX id than every other line, and another date: a line of its own
    assert drafts["F-8"]["status"] == {"needs": ["category"], "match": None}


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
    # V-1 (owner, 2026-12-26: "Same amount, else review (Rec.)"): the bank reused F-1 for the rent 16 days after the
    # bakery's -12.50 saved with it: never "already in your ledger" (left out), flagged for review instead
    drafts = by_ref(parse(rig, write(tmp_path, late(trn("-1450.00", "LANDLORD RENT", "20260320", "F-1")))))
    status = drafts["F-1"]["status"]
    assert status["needs"] == ["category", "review"]
    assert (status["match"]["kind"], status["match"]["matches"][0]["target"]["id"]) == ("possible", "k:v1:ofx:F-1")
    assert status["match"]["matches"][0]["days_apart"] == 16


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
    # V-3: one assignment over the import's lines and the hand-typed -50.00
    ledger = [T("2026-03-20", "Grocer", "", (P(CHK, "-50.00"), P("Expenses:Food", "50.00")), id="hand-1")]
    rig = SessionRig(tmp_path, ledger, ACCOUNTS, META)
    first = parse(rig, write(tmp_path, late(trn("-50.00", "GROCER", "20260318", "A-1")), "a.ofx"))
    assert by_ref(first)["A-1"]["status"]["match"]["kind"] == "possible"
    second = parse(
        rig, write(tmp_path, late(trn("-50.00", "GROCER", "20260321", "B-1")), "b.ofx"), session_id=first["session_id"]
    )
    # every candidate of the amount (owner, 2026-12-27: "Flag them all (Rec.)"): the lines are three days apart, so the
    # most pairs are the first line with the posting and the second line with the first: both flagged
    got = by_ref(second)["B-1"]["status"]
    assert (got["match"]["kind"], got["match"]["against"], got["needs"]) == (
        "possible",
        "session",
        ["category", "review"],
    )
    assert got["match"]["matches"][0]["draft_id"] == by_ref(first)["A-1"]["draft_id"]
    now = listed(rig, first)["drafts_page"]
    (status,) = [d["status"] for d in now["items"]]
    assert status["needs"] == ["category", "review"]
    assert (status["match"]["kind"], status["match"]["matches"][0]["target"]["id"]) == ("possible", "hand-1")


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
    status = drafts["F-1"]["status"]
    assert status["needs"] == ["category", "review"]
    assert (status["match"]["kind"], status["match"]["matches"][0]["target"]["id"]) == ("possible", "k:v1:ofx:F-1")
    assert status["match"]["matches"][0]["days_apart"] == 2


CSV_RULE = RULE.format(text="payee", more="")


def _everything(rig: SessionRig, session_id: str, names: dict[str, str]) -> dict[tuple[str, int], Any]:
    """Every line of the import by (its file's name, its row): its match, the target named by a ledger id or by the
    (file name, row) of the line it points at."""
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
        e = m["matches"][0]
        target = e["target"]["id"] if e["target"] is not None else drafts[e["draft_id"]]
        out[who] = (m["kind"], m["against"], target, e["days_apart"], status["needs"])
    return out


def test_files_added_in_any_order_give_every_line_the_same_match(tmp_path: Path) -> None:
    # the owner's pick (2026-12-27: "One matching over all the import's lines and the ledger together (no file
    # order), so no line ever loses a flag"): a CSV with a pending text, an OFX of the same month, and the CSV
    # downloaded again later with a new line, added in three orders, against a hand-typed posting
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
    assert seen[1] == seen[0]
    assert seen[2] == seen[0]
    got = seen[0]
    # nothing is silently new: of the grocer's three copies none is (the hand-typed posting holds it), of the kiosk's
    # three one is kept and the two others point at it; the bakery line is new
    kept = {who for who, v in got.items() if v[0] is None}
    assert ("bank_new.csv", 4) in kept
    assert len(kept) == 2
    assert all(got[who][0] is not None for who in (("bank_old.csv", 2), ("march.ofx", 1), ("bank_new.csv", 2)))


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
    one = drafts["L-1"]["status"]["match"]
    assert (one["kind"], one["matches"][0]["target"]["id"]) == ("exact", "l1")
    two = drafts["L-2"]["status"]["match"]
    assert (two["kind"], two["matches"][0]["target"]["id"]) == ("possible", "l2")  # the same id a day later


def test_a_changed_id_scheme_with_an_alike_payee_on_the_same_day_is_a_possible_duplicate(tmp_path: Path) -> None:
    # DR-5 (v0.3's same-day rule): the bank changed its FITIDs between two downloads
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
    status = drafts["NEW-12"]["status"]
    assert status["needs"] == ["category", "review"]
    assert (status["match"]["kind"], status["match"]["matches"][0]["target"]["id"]) == ("possible", "ah")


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
    assert all(d["status"]["match"] is None or d["status"]["match"]["kind"] == "possible" for d in items)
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
    assert items[0]["status"]["match"]["kind"] == "exact"


@pytest.mark.error_code("IMPORT_TOO_LARGE")
def test_an_import_holds_at_most_its_byte_bound(
    rig: SessionRig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # SR-H2 (owner, 2026-12-27: "Same 64 MiB cap (Rec.)": "A file that would cross it is refused with its reason, and
    # nothing already in the session is touched"): the bound made small here to reach it
    from app.platform import staged

    def size() -> int:  # what the bound counts: the edit log and the drafts
        return sum(len(v) for k, v in rig.files().items() if k.endswith(".jsonl"))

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
    # one byte is refused, one that reaches it exactly goes in
    from app.platform import staged

    def size() -> int:
        return sum(len(v) for k, v in rig.files().items() if k.endswith(".jsonl"))

    def bound(n: int) -> None:
        bounds = tuple(
            staged.FamilyBound(b.family, b.window, b.per_ai_client, n) if b.family == "import" else b
            for b in staged.BOUNDS
        )
        monkeypatch.setattr(staged, "BOUNDS", bounds)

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

    def counted(self: SessionStore, folder: Path, *, after: int) -> Any:
        reads.append(str(folder))
        return real(self, folder, after=after)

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


def test_no_match_kind_leaves_a_line_out_by_default(rig: SessionRig, tmp_path: Path) -> None:
    # every matched line, whatever its kind (already in your ledger, already in this import, the other half of a
    # transfer, a possible duplicate), is flagged for review with its evidence; none is decided for the user. Must not
    # pass: a match kind whose line carries no `review` (it would be left out, or saved, without the user's decision)
    first = parse(rig, write(tmp_path, ofx(*LINES)))
    second = parse(rig, write(tmp_path, ofx(LINES[0], LINES[2]), "b.ofx"), session_id=first["session_id"])
    seen: set[tuple[str, str]] = set()
    for page in (listed(rig, first)["drafts_page"]["items"], second["drafts_page"]["items"]):
        for d in page:
            m = d["status"]["match"]
            if m is None:
                assert "review" not in d["status"]["needs"]
                continue
            seen.add((m["kind"], m["against"]))
            assert d["status"]["needs"] == ["category", "review"], d
            assert m["matches"]  # its evidence
    assert {
        ("exact", "ledger"),
        ("exact", "session"),
        ("transfer_counterpart", "ledger"),
        ("possible", "ledger"),
    } <= seen


@pytest.mark.parametrize("kind", ["exact", "transfer_counterpart", "possible"])
def test_an_earlier_line_given_any_match_needs_review(kind: str) -> None:
    # the restatus of an earlier file's line follows the same rule as a new line's draft: every match needs review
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
    new = restatus(earlier_line(held), {"kind": kind, "against": "ledger", "matches": []})
    assert new is not None
    assert new["needs"] == ["category", "review"]
    # a flag is never cleared by a later file (RT2-3): a line whose match went is re-opened for the user's decision
    assert restatus(earlier_line({**held, "status": new}), None) == {"needs": ["category", "review"], "match": None}


# --- fix round 4 (owner, 2026-12-27: "Group copies first (Rec.)", "Flag them all (Rec.)") ---------------------------


def _all(rig: SessionRig, session_id: str, sources: list[str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for s in sources:
        out += rig.get("import.drafts.list", session_id=session_id, source_id=s)["data"]["items"]
    return out


@pytest.mark.parametrize("second", [["10", "12", "14"], ["10", "11"]])
def test_leaving_out_the_copies_keeps_every_real_line(tmp_path: Path, second: list[str]) -> None:
    # RT2-1 (the data-safety red team's probe 7b): two overlapping downloads of coffees a day or two apart. Leaving out
    # every "already in this import" and keeping every possible duplicate keeps every real coffee; no flag points at a
    # line that is itself a copy
    rig = SessionRig(tmp_path, [], ACCOUNTS, META)
    rig.rule("bank.yaml", CSV_RULE)
    first_days = ["08", "10", "12"] if len(second) == 3 else ["08", "10"]
    one = "Date,Description,Amount\n" + "".join(f"{d}/03/2026,CAFE,-3.50\n" for d in first_days)
    two = "Date,Description,Amount\n" + "".join(f"{d}/03/2026,CAFE,-3.50\n" for d in second)
    a = parse(rig, write(tmp_path, one, "bank_1.csv"))
    b = parse(rig, write(tmp_path, two, "bank_2.csv"), session_id=a["session_id"])
    drafts = _all(rig, a["session_id"], [a["source"]["source_id"], b["source"]["source_id"]])
    copies = {
        d["draft_id"]
        for d in drafts
        if d["status"]["match"]
        and (d["status"]["match"]["kind"], d["status"]["match"]["against"]) == ("exact", "session")
    }
    for d in drafts:
        m = d["status"]["match"]
        assert m is None or m["matches"][0]["draft_id"] not in copies
    kept = sorted(d["date"] for d in drafts if d["draft_id"] not in copies)
    assert kept == sorted(f"2026-03-{x}" for x in set(first_days) | set(second))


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


def test_a_line_with_no_pair_of_its_own_says_so_in_its_evidence(tmp_path: Path) -> None:
    # RT2-4: `shared` reaches the draft: two coffees against one hand-typed coffee, the second has no pair of its own
    ledger = [T("2026-03-11", "Coffee", "", (P(CHK, "-3.00"), P("Expenses:Food", "3.00")), id="c1")]
    rig = SessionRig(tmp_path, ledger, ACCOUNTS, META)
    drafts = by_ref(
        parse(
            rig,
            write(tmp_path, ofx(trn("-3.00", "COFFEE", "20260311", "C-1"), trn("-3.00", "COFFEE", "20260311", "C-2"))),
        )
    )
    shared = sorted(d["status"]["match"]["matches"][0]["shared"] for d in drafts.values())
    assert shared == [False, True]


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
