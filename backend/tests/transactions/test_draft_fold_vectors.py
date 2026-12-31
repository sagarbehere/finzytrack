"""The draft fold vectors (S1074, BL-1178; the owner's OQ-1 "C", 2026-12-31; A-transactions B.2.3 "As built (S1074)"):
the cases `backend/scripts/gen_draft_fold_vectors.py` makes at random from a fixed seed, with the server's own result
for each, which the window's tests replay through its draft and view
(`frontend/tests/unit/features/transactions/draft/foldVectors.test.ts`).

Here: the committed file is the generator's fresh output (as `scripts/check_generated.py` also checks), and its
population holds what the equality claim needs: every action kind the window's view draws, every refusal of the fold a
row's step can meet, undos of the last step and of an earlier one, steps on two rows, rows of every written shape, and
results of every kind. Each result is the fold's own: a refused case's step is the first step whose fold alone refuses,
and an effect case's acts fold without a refusal. Invented data (INV-23).
"""

from __future__ import annotations

import importlib.util
import itertools
import json
from collections import Counter
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from app.domain.errors import DomainError
from app.platform.errors import ErrorCode
from app.transactions.fold import fold
from app.transactions.steps import StepInput

pytestmark = [pytest.mark.inv("INV-02"), pytest.mark.cap("CAP-TXN-MODIFIED")]

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "backend" / "scripts" / "gen_draft_fold_vectors.py"
FILE = REPO / "corpora" / "vectors" / "draft_fold" / "draft_fold.json"


def _generator() -> ModuleType:
    spec = importlib.util.spec_from_file_location("gen_draft_fold_vectors", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def cases() -> list[dict[str, Any]]:
    return json.loads(FILE.read_text(encoding="utf-8"))["cases"]


def test_the_committed_vectors_are_the_generators_output() -> None:
    assert FILE.read_text(encoding="utf-8") == _generator().render()


def test_the_vectors_hold_every_act_and_refusal(cases: list[dict[str, Any]]) -> None:
    acts = Counter("undo" if "undo" in a else a["step"]["action"]["kind"] for c in cases for a in c["acts"])
    kinds = {"set", "append", "tags", "links", "posting", "posting_add", "posting_remove", "replace_account", "meta"}
    kinds |= {"delete", "keep"}
    assert set(acts) == kinds | {"undo"}
    assert all(acts[k] >= 30 for k in kinds), acts
    assert acts["undo"] >= 50
    refused = Counter(c["result"]["refused"]["kind"] for c in cases if "refused" in c["result"])
    assert set(refused) == set(_generator().REFUSALS)
    effects = [e for c in cases if "effects" in c["result"] for e in c["result"]["effects"]]
    assert len([c for c in cases if "effects" in c["result"]]) >= 100
    shapes = Counter(
        "deleted" if e.get("deleted") else "unchanged" if e.get("unchanged") else "edited" for e in effects
    )
    assert min(shapes["deleted"], shapes["unchanged"]) >= 20
    assert shapes["edited"] >= 100


def test_the_vectors_hold_every_row_shape_and_both_undos(cases: list[dict[str, Any]]) -> None:
    postings = [p for c in cases for r in c["rows"] for p in r["postings"]]
    assert any(p["auto"] for p in postings)
    assert any(p["source_index"] is None for p in postings)  # a plugin's line
    assert any(p["cost_written"] and p["cost_written"]["form"] == "{{}}" for p in postings)
    assert any(p["cost_written"] and p["cost_written"]["per"] and p["cost_written"]["total"] for p in postings)
    assert {p["price_written"]["form"] for p in postings if p["price_written"]} == {"@", "@@"}
    split = Counter((r["id"], p["source_index"]) for c in cases for r in c["rows"] for p in r["postings"])
    assert any(n > 1 for (_, i), n in split.items() if i is not None)  # a posting booked as several lines
    last = earlier = 0
    for c in cases:
        live: list[str] = []
        for a in c["acts"]:
            if "undo" not in a:
                live.append(a["step"]["id"])
            elif live[-1] == a["undo"]:
                live.pop()
                last += 1
            else:
                live.remove(a["undo"])
                earlier += 1
    assert last >= 30
    assert earlier >= 10
    assert any(len(a["step"]["scope"]["targets"]) == 2 for c in cases for a in c["acts"] if "step" in a)
    # a line's removal then the move of its account's lines: the removed line must not move (fold: `t.removed`)
    moved_after_removal = kept_after_delete = 0
    for c in cases:
        steps = [a["step"] for a in c["acts"] if "step" in a]
        for before, after in itertools.pairwise(steps):
            if before["action"]["kind"] == "posting_remove" and after["action"]["kind"] == "replace_account":
                moved_after_removal += 1
            if before["action"]["kind"] == "delete" and after["action"]["kind"] == "keep":
                kept_after_delete += 1  # Keep after Delete: the row is back (a deleted row sends only its delete)
    assert moved_after_removal >= 10
    assert kept_after_delete >= 10
    # a cost step that gives no number (and one with no label) on a written cost of its form: `merged_cost` keeps the
    # lot's numbers (and label) (fix round 1, RT1-3), in cases whose result is an effect
    no_number = no_label = 0
    for c in cases:
        if "effects" not in c["result"]:
            continue
        written = {
            (r["id"], p["source_index"]): p["cost_written"]
            for r in c["rows"]
            for p in r["postings"]
            if p["source_index"] is not None and p["cost_written"]
        }
        for a in c["acts"]:
            action = a.get("step", {}).get("action", {})
            cost = action.get("set", {}).get("cost") if action.get("kind") == "posting" else None
            if cost is None:
                continue
            for t in a["step"]["scope"]["targets"]:
                base = written.get((t["id"], action["source_index"]))
                if base is None or base["form"] != cost["form"]:
                    continue
                if "per" not in cost and "total" not in cost and (base["per"] or base["total"]):
                    no_number += 1
                if "label" not in cost and base["label"] is not None:
                    no_label += 1
    assert no_number >= 10
    assert no_label >= 5


def test_a_refused_cases_step_is_the_first_the_fold_refuses(cases: list[dict[str, Any]]) -> None:
    """The result is the fold's: the steps up to the refused one fold, adding it is refused (an oracle on the file)."""
    g = _generator()
    for c, (built, _acts) in zip(cases, g.drawn(), strict=True):
        if "refused" not in c["result"]:
            continue
        rows = {(r.id.text, r.content_hash): r for r in built}
        steps = g._server_steps(c["acts"])
        at = next(i for i, s in enumerate(steps) if s.id == c["result"]["refused"]["step"])
        before = [(f"/draft/{s.id}", StepInput.model_validate(s.model_dump(exclude={"id"}))) for s in steps[:at]]
        if before:
            _folds_or_changes_nothing(before, rows, c["id"])
        with pytest.raises(DomainError) as e:
            fold([*before, (f"/draft/{steps[at].id}", steps[at])], rows)
        assert e.value.code == ErrorCode.VALIDATION_FAILED, c["id"]


def _folds_or_changes_nothing(steps: list[tuple[str, StepInput]], rows: dict[Any, Any], case: str) -> None:
    try:
        fold(steps, rows)
    except DomainError as e:
        code = e.code
    else:
        return
    assert code == ErrorCode.NOTHING_TO_CHANGE, case
