"""Helpers other test modules use, moved out of `tests.ledger.test_save_conformance` (S1063): a test module never
imports another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[3]


CORPUS = REPO / "formal" / "tla" / "engine-jobs" / "traces" / "corpus.json"


type State = dict[str, Any]


def undelta(steps: list[State]) -> list[State]:
    """The states of a trace, from the corpus's steps (each the variables that changed, and under "-" the ones gone;
    a copy of `gen_traces.undelta`, which a test may not import)."""
    states: list[State] = []
    for step in steps:
        state = {**(states[-1] if states else {}), **step}
        for k in state.pop("-", []):
            del state[k]
        states.append(state)
    return states


@cache
def corpus() -> tuple[State, tuple[State, ...]]:
    lines = CORPUS.read_text(encoding="utf-8").splitlines()
    rows = [json.loads(line) for line in lines[1:]]
    return json.loads(lines[0]), tuple({**r, "states": undelta(r["steps"])} for r in rows)


class Divergence(AssertionError):
    pass
