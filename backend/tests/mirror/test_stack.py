"""The stack of the threads that prepare a recipe's SQL (S2514; S2512's red team).

SQLite's parser and planner recurse: a chain of CTEs that passes the check needs about 3 MB of stack, more than a
Windows thread has by default (about 2 MB), and a stack used up ends the process. So a check's child prepares on a
thread of `CHILD_STACK` and the app's own threads have `THREAD_STACK`, twice that: what fits in the child fits in the
run. These run on every OS of the CI, which is the only check of Windows and macOS there is."""

from __future__ import annotations

import subprocess
import sys
from itertools import pairwise, product
from pathlib import Path

import pytest

from app.mirror.prepare_apart import CHILD_STACK
from app.mirror.query import THREAD_STACK
from tests.mirror.support import make_mirror

pytestmark = pytest.mark.inv("INV-09")

BACKEND = Path(__file__).resolve().parents[2]


def deep(steps: int) -> str:
    """A chain of `steps` CTEs, each a UNION over the one before it: the deepest shape found."""
    words = {"as", "by", "if", "in", "is", "no", "of", "on", "or", "to", "do", "all", "and", "asc", "end", "for", "key"}
    words |= {"not", "row", "set", "add"}
    letters = "abcdefghijklmnopqrstuvwxyz"
    names = [n for size in (1, 2, 3) for n in map("".join, product(letters, repeat=size)) if n not in words][:steps]
    links = "".join(f",{b}(x)AS(SELECT 1 UNION SELECT*FROM {a})" for a, b in pairwise(names))
    return f"WITH a(x) AS(SELECT 1){links}SELECT 1 FROM {names[-1]}"  # noqa: S608 (fixed text)


RUN = """
import sys, threading
from app.mirror.query import QueryRows, QueryRunner, UserSql
threading.stack_size(int(sys.argv[2]))
got = []
text = sys.stdin.buffer.read().decode("utf-8")
one = threading.Thread(target=lambda: got.append(QueryRunner(sys.argv[1]).run_user_sql(UserSql(text))))
one.start(); one.join()
print(type(got[0]).__name__)
"""


def runs(path: Path, text: str, stack: int) -> str | None:
    """What the runner answers on a thread of `stack` bytes in a process of its own; None when that process ended."""
    done = subprocess.run(  # noqa: S603 (this interpreter and a fixed script)
        [sys.executable, "-c", RUN, str(path), str(stack)],
        input=text.encode("utf-8"), capture_output=True, timeout=120, cwd=BACKEND, check=False,
    )  # fmt: skip
    return done.stdout.decode("utf-8").strip() if done.returncode == 0 else None


def test_the_deepest_statements_run_on_the_apps_threads(tmp_path: Path) -> None:
    """Under the runner's own limits (`query.sql`'s): a recipe's are lower."""
    text = deep(2400)
    assert len(text) < 100_000
    mirror = make_mirror(tmp_path / "m.db")
    assert runs(mirror, text, THREAD_STACK) == "QueryRows"
    assert runs(mirror, text, 1024 * 1024) is None  # the danger is real: a small stack ends the process


@pytest.mark.parametrize(("operator", "wildcard"), [("LIKE", "%"), ("GLOB", "*")])
def test_the_longest_pattern_runs_on_the_apps_threads(tmp_path: Path, operator: str, wildcard: str) -> None:
    """Each wildcard of a pattern is one call deeper: about 25,000 of them fit SQLite's 50,000 bytes."""
    pattern = f"replace(hex(zeroblob(24900)), '00', '{wildcard}a')"
    text = f"SELECT replace(hex(zeroblob(24950)), '00', 'a') {operator} {pattern} AS x"
    mirror = make_mirror(tmp_path / "m.db")
    assert runs(mirror, text, THREAD_STACK) == "QueryRows"


def test_the_child_has_half_of_what_the_run_has() -> None:
    assert 2 * CHILD_STACK <= THREAD_STACK


def test_the_sidecar_sets_its_threads_stack_before_it_starts_one() -> None:
    script = (
        "import sys, threading\nfrom app import main\n"
        "assert main.main(['--app-local-data', sys.argv[1], '--app-cache', sys.argv[2]]) == 2\n"  # no token: refused
        "print(threading.stack_size())"
    )
    here = str(BACKEND)
    done = subprocess.run(  # noqa: S603 (this interpreter and a fixed script)
        [sys.executable, "-c", script, str(BACKEND / "missing"), here], capture_output=True, cwd=BACKEND, check=True
    )
    assert int(done.stdout) == THREAD_STACK
