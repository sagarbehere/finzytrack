# ruff: noqa: S311 (the randomness of a test)
"""One broken card never takes down another (S2524; the owner, 2026-12-31: "one broke dashboard or widget should never
take down the rest. see that this is so"): one card of a good dashboard is broken at random, in its text or by an
exception anywhere in its work, and every other card answers as it did without the fault."""

from __future__ import annotations

import copy
import json
import random
import sys
from collections.abc import Iterator
from pathlib import Path
from types import CodeType
from typing import Any, cast

import pytest

from app.recipes.usecases.contained import Contained
from tests.recipes.contained_support import ASKED, READERS, but, cards_of, good, own_of, read, served
from tests.recipes.ledger_support import rig as ledger_rig

pytestmark = [pytest.mark.cap("CAP-DASH-RUN"), pytest.mark.cap("CAP-DASH-VALIDATION"), pytest.mark.op("dashboards.run")]

SHARDS = 8
CARDS = [card["id"] for card in good()["widgets"]]


def deep(n: int) -> Any:
    value: Any = 1
    for _ in range(n):
        value = [value]
    return value


JUNK: tuple[Any, ...] = (
    None, True, 0, -5, 1.5, 10**30, "", "x", "{{nope}}", "<b>x</b>", "\ud800", "x" * 3000, [], {}, [None], [[]],
    {"$gen": 1},
    "9999-12-31", "0001-01-01", "month", "balance", "Assets:Bank", ["balance"], ["period"], ["Nobody:Knows"],
    {"x": {"y": "z"}}, ["x"] * 300, {str(i): i for i in range(150)}, deep(70), deep(300),
)  # fmt: skip


def places(value: Any, at: tuple[str | int, ...] = ()) -> Iterator[tuple[str | int, ...]]:
    """Every place in `value`, itself first."""
    yield at
    if isinstance(value, dict | list):
        pairs = cast("Any", value.items() if isinstance(value, dict) else enumerate(cast("list[Any]", value)))
        for key, one in pairs:
            yield from places(one, (*at, key))


def broken(
    doc: dict[str, Any], i: int, rng: random.Random, at: tuple[str | int, ...], key: str = "widgets"
) -> dict[str, Any]:
    """`doc` with its card `i` (or the entry `i` of its `key`) broken at `at`: another
    value there, the key gone, or a key more."""
    doc = json.loads(json.dumps(doc))  # no object of it shared by two cards
    holder: Any = doc[key]
    path = (i, *at)
    for part in path[:-1]:
        holder = holder[part]
    how = rng.choice(("junk", "junk", "gone", "more")) if at else "junk"
    if how == "gone":
        del holder[path[-1]]
    elif how == "more" and isinstance(holder[path[-1]], dict):
        holder[path[-1]][rng.choice(("zzz", "", "<i>", "$gen", "kind"))] = rng.choice(JUNK)
    else:
        holder[path[-1]] = copy.deepcopy(rng.choice(JUNK))
    return doc


def cases() -> list[tuple[int, tuple[str | int, ...], int]]:
    """Every place of every card, each once; the seed picks how it breaks."""
    out = [(i, at) for i, card in enumerate(good()["widgets"]) for at in places(card)]
    return [(i, at, n) for n, (i, at) in enumerate(out)]


@pytest.mark.parametrize("shard", range(SHARDS))
def test_a_card_broken_anywhere_in_its_text_changes_no_other(tmp_path: Path, shard: int) -> None:
    rig = ledger_rig(tmp_path)
    doc = good()
    rig.write(doc)
    whole, kept = rig.run("board", **ASKED), served(rig)
    for i, at, seed in cases()[shard::SHARDS]:
        bad = broken(doc, i, random.Random(seed), at)
        where = f"card {i} at {at}, seed {seed}"
        rig.write(bad)
        got, now = rig.run("board", **ASKED), served(rig)
        assert but(cards_of(got), i) == but(cards_of(whole), i), where
        assert own_of(without_told(got)) == own_of(whole), where
        assert len(got["widgets"]) == len(whole["widgets"]), where
        mine = got["widgets"][i]
        assert mine["status"] != "error" or mine["issues"], where
        assert but(now["document"]["widgets"], i) == but(kept["document"]["widgets"], i), where
        own = doc["widgets"][i]["id"]
        others = [one for one in kept["param_deps"] if one["widget"] != own]
        ids = {one["widget"] for one in others}
        assert [one for one in now["param_deps"] if one["widget"] in ids] == others, where


def without_told(got: dict[str, Any]) -> dict[str, Any]:
    """The answer without what it says of a choice for a card that lost its id."""
    left = [one for one in got["issues"] if one["code"] != "NOT_THERE"]
    return {**got, "issues": left, "issues_total": got["issues_total"] - len(got["issues"]) + len(left)}


def test_a_choice_for_a_card_that_is_broken_and_asking_for_all_by_name_changes_no_other(tmp_path: Path) -> None:
    rig = ledger_rig(tmp_path)
    doc = good()
    asked = {**ASKED, "widgets": CARDS}
    whole = {one["id"]: one for one in cards_of(rig.run(doc, **asked))}
    for i in range(len(CARDS)):
        for at in ((), ("id",), ("title",), ("steps",)):
            for seed in range(2):
                if at == ("steps",) and "steps" not in doc["widgets"][i]:
                    continue
                bad = broken(doc, i, random.Random(seed), at)
                got = {one["id"]: one for one in cards_of(rig.run(bad, **asked))}
                others = [card for n, card in enumerate(CARDS) if n != i]
                assert [got[card] for card in others] == [whole[card] for card in others], (i, at, seed)


def shared_places() -> list[tuple[str, int, tuple[str | int, ...]]]:
    doc = good()
    return [(key, i, at) for key in ("params", "steps") for i, one in enumerate(doc[key]) for at in places(one)]


@pytest.mark.parametrize("shard", range(4))
def test_a_shared_part_broken_anywhere_changes_only_the_cards_that_read_it(tmp_path: Path, shard: int) -> None:
    rig = ledger_rig(tmp_path)
    doc = good()
    rig.write(doc)
    whole, kept = cards_of(rig.run("board", **ASKED)), served(rig)
    for key, i, at in shared_places()[shard::4]:
        stays = [n for n, card in enumerate(CARDS) if card not in READERS[key, i]]
        for seed in range(6):
            rig.write(broken(doc, i, random.Random(seed), at, key))
            where = f"{key} {i} at {at}, seed {seed}"
            got, now = cards_of(rig.run("board", **ASKED)), served(rig)
            assert [got[n] for n in stays] == [whole[n] for n in stays], where
            assert now["document"]["widgets"] == kept["document"]["widgets"], where
            deps = {one["widget"]: one["params"] for one in now["param_deps"]}
            for one in kept["param_deps"]:
                if one["widget"] not in READERS[key, i]:
                    assert deps[one["widget"]] == one["params"], where


def test_the_document_answered_holds_only_parts_of_the_right_shape(tmp_path: Path) -> None:
    rig = ledger_rig(tmp_path)
    doc = good()
    doc["widgets"][1]["title"] = 5
    rig.write(doc)
    document = served(rig)["document"]
    assert document["widgets"][1] is None
    assert [one["id"] for one in but(document["widgets"], 1)] == but(CARDS, 1)


# -- an exception anywhere in a card's work ----------------------------------------------------------------------------


class Raises:
    """Raises in the `at`-th function of ours that starts while the card `card`'s own work runs, and counts them."""

    PLACES = ("/app/recipes/", "/app/measures/", "/app/domain/", "/app/mirror/run_apart.py")

    def __init__(self, monkeypatch: pytest.MonkeyPatch, card: int, kind: type[Exception]) -> None:
        self.kind = kind
        self.at = 0
        self.count = 0
        self.inside: list[bool] = []
        self.where = ""
        real = Contained.run
        me = self

        def run(contained: Contained, part: Any, at: Any, work: Any, failed: Any) -> Any:
            def counted() -> Any:
                me.inside.append(tuple(at[:2]) == ("widgets", card))
                try:
                    return work()
                finally:
                    me.inside.pop()

            return real(contained, part, at, counted, failed)

        monkeypatch.setattr(Contained, "run", run)

    def started(self, code: CodeType, _offset: int) -> None:
        name = code.co_filename.replace("\\", "/")
        if not self.inside or not self.inside[-1] or "/tests/" in name or not any(p in name for p in self.PLACES):
            return
        self.count += 1
        if self.count == self.at:
            self.where = f"{name}:{code.co_qualname}"
            raise self.kind


TOOL = 4


@pytest.fixture
def watched() -> Iterator[Any]:
    """`sys.monitoring`, which sees every thread: the run is on a worker's."""
    monitoring = sys.monitoring
    monitoring.use_tool_id(TOOL, "s2524")

    def on(raises: Raises | None) -> None:
        monitoring.register_callback(TOOL, monitoring.events.PY_START, None if raises is None else raises.started)
        monitoring.set_events(TOOL, 0 if raises is None else monitoring.events.PY_START)

    yield on
    on(None)
    monitoring.free_tool_id(TOOL)


@pytest.mark.parametrize("i", range(len(CARDS)))
def test_an_exception_anywhere_in_a_cards_work_changes_no_other(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, watched: Any, i: int
) -> None:
    rig = ledger_rig(tmp_path)
    doc = good()
    whole = rig.run(doc)
    rng = random.Random(i)
    kinds = (RuntimeError, KeyError, RecursionError, MemoryError, ValueError, AssertionError)
    raises = Raises(monkeypatch, i, rng.choice(kinds))
    watched(raises)
    assert rig.run(doc) == whole  # watched, and nothing raised
    total = raises.count
    assert total > 10
    rig.container.log.failures_expected = True
    for at in sorted({1, 2, total, *(rng.randint(1, total) for _ in range(9))}):
        raises.kind, raises.at, raises.count = rng.choice(kinds), at, 0
        rig.container.log.lines.clear()
        got = rig.run(doc)
        where = f"card {i}, {raises.kind.__name__} in start {at} of {total}: {raises.where}"
        assert but(cards_of(got), i) == but(cards_of(whole), i), where
        assert own_of(got) == own_of(whole), where
        if raises.count >= at:  # an own `except` of the code may take a kind it expects, and answer as it should
            told = [event.name for event, _ in rig.container.log.lines]
            broke = "INTERNAL" in [one["code"] for one in got["widgets"][i]["issues"]]
            assert broke == ("recipes.part_failed" in told), where
            assert broke or got["widgets"][i]["status"] in ("error", whole["widgets"][i]["status"]), where
    watched(None)
    assert read(rig, "dashboards.list")["dashboards"] is not None
