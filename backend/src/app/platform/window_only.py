"""The mark of a field that is for Finzytrack's own window and never for an AI (S1531; BL-0498 part 3;
`design/specs/shared-layer.md` §2.1 "Window-only fields", B-J14; A-import T15).

`Annotated[str | None, WindowOnly]` on a field of an operation's output model, or of an error's details, says: this
value goes to the window alone (a statement's raw line, a file's title row). The mark is the class itself, never an
instance. It only states the fact; the one place that acts on it is the dispatcher's way out
(`app.ops.window_only.taken_out`), for every caller that is an AI (`app.platform.callers.is_ai_caller`). The field's
JSON Schema carries `x-ft-window-only: true`, so the contract shows it.

It lives here, below `app.ops`, because the error registry's details carry it too, and it imports nothing, so a pure
core that names an error code stays pure.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any, Final

__all__ = ["WINDOW_ONLY_KEY", "WindowOnly", "carries_mark"]

WINDOW_ONLY_KEY: Final = "x-ft-window-only"
"""The mark in a field's JSON Schema."""


class WindowOnly:
    """The mark (the module's docstring)."""

    @classmethod
    def __get_pydantic_json_schema__(cls, core_schema: Any, handler: Callable[[Any], dict[str, Any]]) -> dict[str, Any]:
        return {**handler(core_schema), WINDOW_ONLY_KEY: True}


def carries_mark(metadata: Iterable[object]) -> bool:
    """Whether an annotation's metadata holds the mark (an instance of it, written by mistake, counts too)."""
    return any(m is WindowOnly or isinstance(m, WindowOnly) for m in metadata)
