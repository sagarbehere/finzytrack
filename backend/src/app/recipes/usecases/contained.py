"""The boundary around one card, step, parameter or file (S2524; the owner, 2026-12-31: "one broke dashboard or widget
should never take down the rest").

`Contained.run` does one part's work. An exception nobody expected there is a bug of ours: it is logged each time
(`recipes.part_failed`, as `api.internal_error` is), the part answers what `failed` says (an error naming no cause, or
a file that is not shown), and the other parts go on. **What ends everything passes through** (`EndsAll`): the run was
told to stop, the mirror cannot be read, the whole answer does not fit. With no log to tell, nothing is contained: the
exception goes on, so a fault is never hidden.
"""

from __future__ import annotations

import traceback
from collections.abc import Callable
from typing import Literal

from app.platform.observability.events import RECIPE_PART_FAILED, EventSink
from app.recipes.core.issues import Parts

__all__ = ["Contained", "EndsAll", "Part"]

type Part = Literal["check", "param", "step", "card", "answer", "file"]


class EndsAll(Exception):
    """What no single part can answer for: it goes through every boundary."""


class Contained:
    """The boundaries of one call (the module's docstring)."""

    __slots__ = ("_log",)

    def __init__(self, log: EventSink | None = None) -> None:
        self._log = log

    def run[T](self, part: Part, at: Parts, work: Callable[[], T], failed: Callable[[], T]) -> T:
        """`work`'s answer, or `failed`'s when it raised what nobody expected; `at`, the part's place (none for a
        file)."""
        if self._log is None:
            return work()
        try:
            return work()
        except EndsAll:
            raise
        except Exception as exc:  # noqa: BLE001 (reviewed: tests/architecture/test_error_model.py)
            self._log(
                RECIPE_PART_FAILED,
                part=part,
                exception_type=type(exc).__name__,
                exception="".join(traceback.format_exception(exc)),
            )
        return failed()
