"""Helpers other test modules use, moved out of `tests.mcp.test_tools` (S1063): a test module never imports another
(`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

from typing import Any, cast

from tests.mcp.support import Agent


def wraps(node: Any) -> int:
    """How many `{"untrusted": …}` objects a schema declares."""
    if isinstance(node, dict):
        obj = cast("dict[str, Any]", node)
        props = obj.get("properties")
        here = (
            obj.get("type") == "object"
            and isinstance(props, dict)
            and set(cast("dict[str, Any]", props)) == {"untrusted"}
        )
        return int(here) + sum(wraps(v) for v in obj.values())
    if isinstance(node, list):
        return sum(wraps(v) for v in cast("list[Any]", node))
    return 0


def tools(agent: Agent) -> dict[str, dict[str, Any]]:
    listed = agent.result("tools/list")
    assert "nextCursor" not in listed or listed["nextCursor"] is None
    return {t["name"]: t for t in listed["tools"]}
