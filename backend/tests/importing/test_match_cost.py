"""What matching costs inside `import.parse_file`, whatever the lines (S1510 fix round 1, the verifier's V-4 and V-5:
two CSV files of 3,000 lines of -1.00 on one day took 29 s and 2.36 GB; a ledger of many postings of one amount scanned
every one per line).

Spec: A-import B.2's As built (S1510): each line's candidates are read by bisection in indexes by amount and by key
(at most `MAX_LISTED` by amount and `ID_SCAN` per id, nearest dates first; a crowd is counted by bisection, never
read), the likeness reads at most `LIKENESS_CHARS` characters and is computed only for the listed candidates, and the
earlier files' drafts are kept as their few matched fields. So a parse whose lines all share one amount and one day
costs about what a parse of as many lines with no candidates costs. Fix round 2 (R2-7, SR-H1) adds three shapes: one
FITID on every line of a file read twice (its key lists), ten files of one amount on one day, and a parse after a
restatus of every earlier line (its edit log, read once per parse).

Each shape runs in a child process of its own (its peak memory is its own) and is held to its plain twin, the same
numbers of lines and postings with amounts that match nothing, never to a fixed time:
- **memory**: the child's peak at most 1.75 times the plain twin's, and 2.5 times for the edit log's shape: its parse
  restatuses every earlier line in one line of the log, and the store parses one line whole (the log no longer: S1515,
  BL-1543; `tests/platform/test_session_segments.py`); a bound per shape since fix round 6 (the verifier's V4-6).
  Since "Show, don't pair" every line of these shapes carries up to `MAX_LISTED` candidates and a parse restatuses
  every earlier line that gains one; measured at fix round 6 (two runs each): `files_same` 1.50, `session_long_same`
  1.29, `session_same` 1.12, `keylist_same` 1.12, `ledger_same` and `ledger_long_same` 1.00, `editlog_same` 2.37. A
  quadratic cost is still caught: round 1's V-4 was 19 times, round 5's re-copying tail read 7 times;
- **time**: the parse's CPU time (user and system; since fix round 5, as S1043 made the backend's linear-time checks)
  at most 5 times the plain twin's, a hang detector: the matched shapes read, rank and list their candidates, and the
  edit log's shape folds its session (the fold rewrites the drafts files: 1.9 s of wall-clock writes on a busy disk,
  6.1 times its twin in a loaded suite run, 3.5 times alone). One pair over the bound is measured again, up to three
  pairs in turn, and the least of each side is held to it (BL-3004: load between the two runs of one pair read 5.6
  where 3.0 to 4.8 is usual); a cost that is really over it is over it every time.
POSIX only (`resource`; `tests/windows_pending.py`).
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from tests.windows_pending import NO_RUSAGE_MATCH

pytestmark = [pytest.mark.op("import.parse_file"), pytest.mark.cap("CAP-IMP-DEDUPE")]

BACKEND = Path(__file__).resolve().parents[2]
N = 3000
TIMES = 5
TRIES = 3

CHILD = r"""
import json, resource, sys, tempfile, time
from pathlib import Path
from tests.importing.ofx_files import bank, trn, v1
from tests.importing.session_support import SessionRig, uid
from tests.transactions.support import P, T

shape, n = sys.argv[1], int(sys.argv[2])
CHK = "Assets:Bank:Checking"
ACCOUNTS = [(CHK, "Assets", "2026-01-01", None), ("Expenses:Food", "Expenses", "2026-01-01", None)]
RULE = '''name: Test Bank
skip_lines_start: 1
date_format: "%d/%m/%Y"
column_count: 3
columns: {date: 1, payee: 2, amount: 3}
default_account: Assets:Bank:Checking
default_currency: EUR
match: {file_name: 'bank_*.csv'}
'''
same = shape.endswith("same")
long_payee = "long" in shape
pad = "X" * 1000 if long_payee else ""  # a payee is at most 1,024 characters (the reader)

def amount(i: int, base: int) -> str:
    return "-1.00" if same else f"-{base + i}.00"

ledger = []
if shape.startswith(("ledger", "editlog")):
    ledger = [
        T("2026-03-04", f"Shop {i}{pad}", "", (P(CHK, amount(i, 10000)), P("Expenses:Food", amount(i, 10000)[1:])))
        for i in range(n)
    ]
with tempfile.TemporaryDirectory() as tmp:
    tmp_path = Path(tmp)
    rig = SessionRig(tmp_path, ledger, ACCOUNTS, {"Assets:Bank:Checking": {"ofx-bank-id": "CHK-1"}})
    rig.rule("bank.yaml", RULE)

    def csv(name: str, tag: str, base: int, rows: int = n, day: str = "04/03/2026") -> str:
        p = tmp_path / name
        text = "".join(f"{day},{tag} {i}{pad},{amount(i, base)}\n" for i in range(rows))
        p.write_text("Date,Payee,Amount\n" + text)
        return str(p)

    def ofx(name: str, tag: str, base: int) -> str:
        # a bank that gives every line one FITID (the key lists' shape), or one each (its plain twin)
        p = tmp_path / name
        lines = (trn(amount(i, base), f"{tag} {i}", "20260304", "0" if same else f"{tag}{i}") for i in range(n))
        p.write_bytes(v1(bank(*lines, acct="CHK-1", end="20260310")))
        return str(p)

    def add(path: str, session: str | None) -> str:
        payload = {"request_id": uid(), "file": {"path": path}}
        if session is not None:
            payload["session_id"] = session
        return rig.ok("import.parse_file", payload)["session_id"]

    session = None
    measured = csv("bank_b.csv", "B", 40000)
    if shape.startswith("session"):
        session = add(csv("bank_a.csv", "A", 20000), None)
    elif shape.startswith("keylist"):  # the same reused-FITID file twice
        session = add(ofx("a.ofx", "A", 20000), None)
        measured = ofx("b.ofx", "B", 40000)
    elif shape.startswith("files"):  # nine earlier files of n/10 lines, then a tenth
        for f in range(9):
            session = add(csv(f"bank_{f}.csv", f"F{f}", 100000 * (f + 1), n // 10), session)
        measured = csv("bank_last.csv", "B", 40000, n // 10)
    elif shape.startswith("editlog"):  # a file two days off, then one on the day: every earlier line restatused
        session = add(csv("bank_a.csv", "A", 20000, day="02/03/2026"), None)
        session = add(csv("bank_c.csv", "C", 60000), session)
        measured = csv("bank_b.csv", "B", 900000, rows=n // 10)  # a small file: what is measured is the read
    payload = {"request_id": uid(), "file": {"path": measured}}
    if session is not None:
        payload["session_id"] = session
    start = time.process_time()  # CPU time: a disk busy with other work is not the parse's cost (S1043, BL-0521)
    out = rig.ok("import.parse_file", payload)
    spent = time.process_time() - start
    marked = sum(d["status"]["match"] is not None for d in out["drafts_page"]["items"])
print(json.dumps({"spent": spent, "rss": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, "marked": marked}))
"""


def _run(shape: str) -> dict[str, float]:
    done = subprocess.run(  # noqa: S603 (this file's own child script)
        [sys.executable, "-c", CHILD, shape, str(N)],
        cwd=BACKEND,
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )
    assert done.returncode == 0, done.stderr[-4000:]
    return json.loads(done.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize(
    ("hostile", "plain"),
    [
        ("session_same", "session_plain"),  # V-4: the earlier file's 3,000 lines of -1.00 on one day
        ("session_long_same", "session_long_plain"),  # and with 1,000-character payees
        ("ledger_same", "ledger_plain"),  # V-5: 3,000 postings of -1.00 on that day
        ("ledger_long_same", "ledger_long_plain"),
        ("keylist_same", "keylist_plain"),  # R2-7: one FITID on every line, twice (its key lists 2-4 times plain)
        ("files_same", "files_plain"),  # ten files of one amount on one day
        ("editlog_same", "editlog_plain"),  # SR-H1: a restatus of every earlier line, then a parse
    ],
)
def test_many_lines_of_one_amount_cost_about_what_lines_with_no_candidates_cost(hostile: str, plain: str) -> None:
    if sys.platform == "win32":
        raise pytest.skip.Exception(NO_RUSAGE_MATCH)
    bad, base = _run(hostile), _run(plain)
    if not hostile.startswith("editlog"):  # the edit log's measured file matches nothing in either: its cost is reading
        assert bad["marked"] > 0  # the shape matched (the first page's lines)
    assert base["marked"] == 0
    assert bad["rss"] <= (2.5 if hostile.startswith("editlog") else 1.75) * base["rss"], (bad, base)
    spent, plainly = [bad["spent"]], [base["spent"]]
    while min(spent) > TIMES * min(plainly) and len(spent) < TRIES:  # over the bound: measured again, side by side
        spent.append(_run(hostile)["spent"])
        plainly.append(_run(plain)["spent"])
    assert min(spent) <= TIMES * min(plainly), (spent, plainly)
