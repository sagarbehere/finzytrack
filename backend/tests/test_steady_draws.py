"""The draws of a derandomized property test are the same whatever modules the run imported (S1534, BL-1028;
`tests/steady_draws.py`). `engine/tests` and `backend/tests` hold the same file."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from hypothesis.internal.conjecture import providers

from tests import steady_draws

PACKAGE = Path(__file__).resolve().parents[1]

CHILD = """
import hashlib, sys
from hypothesis import given, settings, strategies as st
from tests import steady_draws

steady, modules = sys.argv[1] == "steady", sys.argv[2:]
if steady:
    steady_draws.install()
for name in modules:
    __import__(name)
seen = hashlib.sha256()

@settings(max_examples=300, derandomize=True, database=None, deadline=None)
@given(st.integers(), st.text(), st.floats(), st.binary())
def draw(a, b, c, d):
    seen.update(repr((a, b, c, d)).encode())

draw()
print(seen.hexdigest())
"""


def draws(folder: Path, kind: str, modules: list[str], hash_seed: str) -> str:
    """The digest of all a derandomized test draws in a fresh process that imported `modules`."""
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(PACKAGE), str(folder)]), "PYTHONHASHSEED": hash_seed}
    cmd = [sys.executable, "-c", CHILD, kind, *modules]
    done = subprocess.run(  # noqa: S603 (this file's own child script)
        cmd, cwd=folder, env=env, stdout=subprocess.PIPE, text=True, check=True
    )
    return done.stdout.strip()


@pytest.fixture
def local_module(tmp_path: Path) -> str:
    """A module Hypothesis takes for the user's own, with literals of each kind it collects."""
    source = "NUMBERS = [123457, 765433, 2.71828]\nWORDS = ['a rare word', 'another one', b'some bytes']\n"
    (tmp_path / "ft_local_module.py").write_text(source)
    return "ft_local_module"


def test_this_run_draws_no_local_constants() -> None:
    """`conftest.py` installed it, for every test of the run."""
    assert getattr(providers, steady_draws.HOOK) is steady_draws.no_local_constants


def test_the_draws_are_the_same_whatever_modules_are_imported(tmp_path: Path, local_module: str) -> None:
    assert draws(tmp_path, "steady", [], "1") == draws(tmp_path, "steady", [local_module], "2")


def test_hypothesis_alone_still_draws_from_the_imported_modules(tmp_path: Path, local_module: str) -> None:
    """The test above can fail: without `install` the same two processes draw differently. When this fails, Hypothesis
    no longer does so, and `steady_draws` can go."""
    assert draws(tmp_path, "plain", [], "1") != draws(tmp_path, "plain", [local_module], "1")


def test_a_hypothesis_without_the_function_stops_the_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delattr(providers, steady_draws.HOOK)
    with pytest.raises(pytest.UsageError, match="_get_local_constants any more"):
        steady_draws.install()
