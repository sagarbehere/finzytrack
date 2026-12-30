"""The stack a recipe's SQL is prepared and run on (S2514; S2512's red team).

SQLite's parser and planner recurse: a chain of CTEs that passes the check needs about 3 MB of stack, more than a
Windows thread has by default (about 2 MB), and a stack used up ends the process. So both kinds of child work on a
thread of `CHILD_STACK`: the deepest statement under every limit is prepared and runs. (One that needed more would end
its own process and be an error; nothing else of the app.) These run on every OS of the CI, which is the only check of
Windows and macOS there is."""

from __future__ import annotations

from itertools import pairwise, product
from pathlib import Path

import pytest

from app.mirror import apart_child
from app.mirror.prepare_apart import prepare_apart
from app.mirror.query import QueryRows, UserSql
from app.mirror.run_apart import NoAnswer
from tests.mirror.apart_support import boot, passed, run_one
from tests.mirror.support import make_mirror

pytestmark = pytest.mark.inv("INV-09")


def deep(steps: int) -> str:
    """A chain of `steps` CTEs, each a UNION over the one before it: the deepest shape found."""
    words = {"as", "by", "if", "in", "is", "no", "of", "on", "or", "to", "do", "all", "and", "asc", "end", "for", "key"}
    words |= {"not", "row", "set", "add"}
    letters = "abcdefghijklmnopqrstuvwxyz"
    names = [n for size in (1, 2, 3) for n in map("".join, product(letters, repeat=size)) if n not in words][:steps]
    links = "".join(f",{b}(x)AS(SELECT 1 UNION SELECT*FROM {a})" for a, b in pairwise(names))
    return f"WITH a(x) AS(SELECT 1){links}SELECT 1 FROM {names[-1]}"  # noqa: S608 (fixed text)


def test_the_deepest_statement_is_prepared_and_runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    text = deep(2400)
    assert len(text) < 100_000
    mirror = make_mirror(tmp_path / "m.db")
    assert prepare_apart([(UserSql(text), ())]) == [passed(text)]
    assert isinstance(run_one(mirror, text), QueryRows)
    assert apart_child.CHILD_STACK >= 2 * 3 * 1024 * 1024  # twice what it needed when it was measured
    boot(monkeypatch, "from app.mirror import apart_child; apart_child.CHILD_STACK = 1 << 20; apart_child.run()")
    assert run_one(mirror, text) == NoAnswer("failed")  # the danger is real, and it is the child's alone


@pytest.mark.parametrize(("operator", "wildcard"), [("LIKE", "%"), ("GLOB", "*")])
def test_the_longest_pattern_runs(tmp_path: Path, operator: str, wildcard: str) -> None:
    """Each wildcard of a pattern is one call deeper: about 25,000 of them fit SQLite's 50,000 bytes."""
    pattern = f"replace(hex(zeroblob(24900)), '00', '{wildcard}a')"
    text = f"SELECT replace(hex(zeroblob(24950)), '00', 'a') {operator} {pattern} AS x"
    assert isinstance(run_one(make_mirror(tmp_path / "m.db"), text), QueryRows)
