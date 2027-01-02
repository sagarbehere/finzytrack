"""A caller's newest call of an operation ends its older one (`Op.newest_only`, `OpContext.replaced`,
`app.workspaces.newest_calls`; A-import B.4, T7; S1537). Which is the newer is the order the calls were taken in, never
the order their threads run in."""

from __future__ import annotations

from typing import Any, cast

import pytest
from pydantic import BaseModel

from app.ops.context import NewestNotDeclared, OpContext
from app.ops.op import NoInput, Op
from app.ops.registry import Registry, RegistryError
from app.platform.callers import WINDOW
from app.workspaces.newest_calls import NewestCalls


def test_a_call_is_replaced_by_the_same_callers_next_one_only() -> None:
    calls = NewestCalls()
    first, other = calls.note(("op", "window")), calls.note(("op", "agent"))
    assert (first(), other()) == (False, False)
    second = calls.note(("op", "window"))
    assert (first(), second(), other()) == (True, False, False)
    del second  # the newer one has ended: the older one stays replaced
    assert (first(), other()) == (True, False)


def test_a_call_that_ended_leaves_nothing_behind() -> None:
    calls = NewestCalls()
    held = [calls.note(("op", str(n))) for n in range(50)]
    assert len(calls) == 50
    held.clear()
    assert len(calls) == 0


class Out(BaseModel, frozen=True):
    n: int


def _run(ctx: OpContext, inp: NoInput) -> Out:
    return Out(n=1)


def _op(**more: Any) -> Op[Any, Any]:
    fields: dict[str, Any] = {"kind": "query", "scope": "ledger", "stops_when_left": True} | more
    kind, scope = fields.pop("kind"), fields.pop("scope")
    return Op("area.verb", 1, kind, scope, "s", NoInput, Out, (), _run, newest_only=True, **fields)


def test_only_a_workspaces_long_read_declares_it() -> None:
    Registry((_op(),))
    for more in ({"stops_when_left": False}, {"scope": "app"}, {"joined": True}, {"kind": "propose"}):
        with pytest.raises(RegistryError):
            Registry((_op(**more),))


def test_an_operation_that_does_not_declare_it_cannot_ask() -> None:
    ctx = OpContext(WINDOW, None, cast("Any", None), cast("Any", None))
    with pytest.raises(NewestNotDeclared):
        ctx.replaced()
