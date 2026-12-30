"""The focus check's waited-for rebuild, the sidecar's job (`app.platform.engine_jobs.rebuild.check_spec`,
`check_work`; S0205, BL-0215). Over the fake engine port with a real scheduler. Written from the spec's lines:

- engine-jobs §2: the `rebuild` is "waited-for after the focus check"; §3: waited-for work goes before background work
  and waited-for jobs are never merged;
- §5.3: only the rebuild after a save is sent uncounted: a check's engine death is a stop toward the bound, and the
  scheduler answers it as any waited-for read's (`ENGINE_STOPPED`);
- §7: at most 3 tries, then `changing`; an `.open` journal is `paused`; Beancount's own load failing is a refusal that
  names its file and line (S0098), which the check passes on (the background rebuild only logs its reason);
- §5.1: an engine that ran no user code is kept: a check that found the generation fresh loaded nothing.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from typing import Any

import pytest

from app.platform.engine_jobs.rebuild import Loaded, NotLoaded, check_spec, check_work, rebuild_spec, rebuild_work
from app.platform.engine_jobs.scheduler import Done, Failed
from app.platform.errors import ErrorCode
from tests.host_paths import host
from tests.platform.fake_job_engine import BLOCK, CRASH
from tests.platform.rebuild_job_support import CLOCK, FP2, LV, NOT_PUBLISHED, TARGET, W1, Rig, loaded, moved

pytestmark = [pytest.mark.cap("CAP-DATA-EXTERNAL-EDIT")]

LV4 = "4/sha256:" + "4" * 64


def fresh(number: int = 4, ledger_version: str = LV4) -> dict[str, object]:
    out = {**moved(), "outcome": "fresh", "publish": "fresh", "number": number, "ledger_version": ledger_version}
    return {**out, "fingerprint": TARGET.fingerprint}


@pytest.fixture
def make() -> Iterator[Any]:
    rigs: list[Rig] = []

    def build(scripted: dict[str, list[object]]) -> Rig:
        rigs.append(Rig(scripted))
        return rigs[-1]

    yield build
    for r in rigs:
        r.jobs.close()


def check(rig: Rig) -> object:
    return rig.run(rig.jobs.submit(check_spec(W1), check_work(TARGET, CLOCK)))


def test_the_check_is_a_waited_for_rebuild_of_the_user() -> None:
    spec = check_spec(W1)
    assert (spec.kind, spec.workspace, spec.waited_for, spec.confirmed, spec.owner) == (
        "rebuild",
        W1,
        True,
        False,
        "user",
    )


def test_a_fresh_generation_answers_its_version_and_keeps_the_engine(make: Any) -> None:
    """Nothing was loaded, so the next job runs in the same engine (§5.1): the check stays cheap."""
    rig = make({"rebuild": [fresh(), fresh()]})
    assert check(rig) == Done(Loaded(0, 0, 1, "fresh", 4, LV4))
    assert check(rig) == Done(Loaded(0, 0, 1, "fresh", 4, LV4))
    serials = [s for s, op in rig.serials() if op == "rebuild"]
    assert serials[0] == serials[1]


def test_a_published_generation_answers_its_version_and_retires_the_engine(make: Any) -> None:
    rig = make({"rebuild": [loaded(), fresh(1, LV)]})
    assert check(rig) == Done(Loaded(7, 0, 1, "published", 1, LV))
    check(rig)
    serials = [s for s, op in rig.serials() if op == "rebuild"]
    assert serials[0] != serials[1]  # it ran the ledger's plugins (§5.1)


def test_every_try_is_sent_counted(make: Any) -> None:
    rig = make({"rebuild": [moved(), loaded()]})
    assert check(rig) == Done(Loaded(7, 0, 2, "published", 1, LV))
    assert rig.engine.uncounted == []


def test_a_death_of_the_checks_engine_is_answered_by_the_scheduler(make: Any) -> None:
    rig = make({"rebuild": [CRASH]})
    out = check(rig)
    assert isinstance(out, Failed), out
    assert out.error.code == ErrorCode.ENGINE_STOPPED


def test_a_disk_that_keeps_moving_is_changing_after_three_tries(make: Any) -> None:
    rig = make({"rebuild": [moved(), moved(), moved(), loaded()]})
    assert check(rig) == Done(NotLoaded("changing"))
    assert rig.ops() == ["rebuild"] * 3


def test_an_open_journal_is_paused(make: Any) -> None:
    rig = make({"rebuild": [{**moved(), "outcome": "paused"}]})
    assert check(rig) == Done(NotLoaded("paused"))


@pytest.mark.parametrize(("why", "line"), [("number_failed", 12), ("beancount_failed", None), ("cache_on_share", None)])
def test_a_refusal_names_its_file_and_line(make: Any, why: str, line: int | None) -> None:
    path = host("/L/main.bean")
    refused = {**moved(), "outcome": "refused", "refusal": why, "refused": path, "line": line}
    rig = make({"rebuild": [refused]})
    assert check(rig) == Done(NotLoaded(why, path, line))  # type: ignore[arg-type]


@pytest.mark.parametrize("why", ["inexact", "replaced", "incomplete"])
def test_a_build_not_published_names_no_generation(make: Any, why: str) -> None:
    rig = make({"rebuild": [{**loaded(), **NOT_PUBLISHED, "publish": why}]})
    assert check(rig) == Done(Loaded(7, 0, 1, why))  # type: ignore[arg-type]


def test_a_check_goes_ahead_of_a_queued_background_rebuild(make: Any) -> None:
    """§3: the oldest waited-for job first; the background one then finds the check's generation fresh."""
    rig = make({"rebuild": [BLOCK, fresh(), fresh()]})
    first = rig.jobs.submit(rebuild_spec(W1), rebuild_work(TARGET, CLOCK))  # running, blocked
    rig.called("rebuild")
    queued = rig.jobs.submit(rebuild_spec(W1), rebuild_work(TARGET, CLOCK))
    checked = rig.jobs.submit(check_spec(W1), check_work(replace(TARGET, fingerprint=FP2), CLOCK))
    rig.engine.release("rebuild")
    for t in (first, checked, queued):
        rig.run(t)
    order = [p["fingerprint"] for _, op, p in rig.engine.params if op == "rebuild"]
    assert order == [TARGET.fingerprint, FP2, TARGET.fingerprint]


def test_two_checks_are_never_merged(make: Any) -> None:
    rig = make({"rebuild": [fresh(), fresh()]})
    a = rig.jobs.submit(check_spec(W1), check_work(TARGET, CLOCK))
    b = rig.jobs.submit(check_spec(W1), check_work(TARGET, CLOCK))
    assert rig.run(a) == rig.run(b) == Done(Loaded(0, 0, 1, "fresh", 4, LV4))
    assert rig.ops() == ["rebuild", "rebuild"]


def test_the_check_sends_the_floor(make: Any) -> None:
    rig = make({"rebuild": [fresh()]})
    rig.run(rig.jobs.submit(check_spec(W1), check_work(replace(TARGET, floor=41), CLOCK)))
    assert rig.engine.params[-1][2]["floor"] == 41
