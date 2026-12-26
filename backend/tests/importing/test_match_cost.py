"""What matching costs inside `import.parse_file`, whatever the lines (S1510 fix round 1, the verifier's V-4 and V-5:
two CSV files of 3,000 lines of -1.00 on one day took 29 s and 2.36 GB; a ledger of many postings of one amount scanned
every one per line).

Spec: A-import B.2's As built (S1510): each line is compared with at most `MAX_PAIRS` candidates in each list it reads
(the nearest by date, found by bisection in indexes by amount and by key), the likeness reads at most `LIKENESS_CHARS`
characters and is computed only where it orders pairs, and the earlier files' drafts are kept as their few matched
fields, a page at a time. So a parse whose lines all share one amount and one day costs about what a parse of as many
lines with no candidates costs.

Each shape runs in a child process of its own (its peak memory is its own) and is held to its plain twin, the same
numbers of lines and postings with amounts that match nothing, never to a fixed time:
- **memory**: the child's peak at most 1.5 times the plain twin's;
- **time**: the parse at most 5 times the plain twin's (a hang detector: the matched shapes compare, rank and assign
  their pairs, about 1.6 to 2.3 times on an idle machine).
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

CHILD = r"""
import json, resource, sys, tempfile, time
from pathlib import Path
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
if shape.startswith("ledger"):
    ledger = [
        T("2026-03-04", f"Shop {i}{pad}", "", (P(CHK, amount(i, 10000)), P("Expenses:Food", amount(i, 10000)[1:])))
        for i in range(n)
    ]
with tempfile.TemporaryDirectory() as tmp:
    tmp_path = Path(tmp)
    rig = SessionRig(tmp_path, ledger, ACCOUNTS, {})
    rig.rule("bank.yaml", RULE)

    def csv(name: str, tag: str, base: int) -> str:
        p = tmp_path / name
        rows = "".join(f"04/03/2026,{tag} {i}{pad},{amount(i, base)}\n" for i in range(n))
        p.write_text("Date,Payee,Amount\n" + rows)
        return str(p)

    session = None
    if shape.startswith("session"):
        first = {"request_id": uid(), "file": {"path": csv("bank_a.csv", "A", 20000)}}
        session = rig.ok("import.parse_file", first)["session_id"]
    payload = {"request_id": uid(), "file": {"path": csv("bank_b.csv", "B", 40000)}}
    if session is not None:
        payload["session_id"] = session
    start = time.perf_counter()
    out = rig.ok("import.parse_file", payload)
    spent = time.perf_counter() - start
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
    ],
)
def test_many_lines_of_one_amount_cost_about_what_lines_with_no_candidates_cost(hostile: str, plain: str) -> None:
    if sys.platform == "win32":
        raise pytest.skip.Exception(NO_RUSAGE_MATCH)
    bad, base = _run(hostile), _run(plain)
    assert bad["marked"] > 0  # the shape matched (the first page's lines)
    assert base["marked"] == 0
    assert bad["rss"] <= 1.5 * base["rss"], (bad, base)
    assert bad["spent"] <= 5 * base["spent"], (bad, base)
