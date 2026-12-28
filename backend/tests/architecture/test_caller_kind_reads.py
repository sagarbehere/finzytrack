"""A caller's kind is read in one place (S1048, BL-1138; the dependency review's T11, ADR-0072's amendment of
2026-12-27).

Whether a caller is an AI (`is_ai_caller`: an outside AI app or the built-in assistant) or an outside AI app over MCP
(`is_ai_app`: keys, the "Allow AI apps" switch, the per-key limit and level) is answered by `app.platform.callers`
alone, so L-assistant widens or keeps each rule where it is named. This scan reads, as source (AST), every module of
`app` except `app.platform.callers` and refuses a comparison of a caller's kind with a kind literal: `==`, `!=`, `in`
or `not in` (a literal tuple, list or set holding a kind) between a name `kind` or an attribute `.kind` and a text of
`window`, `agent` or `assistant`, either way round; and a `match` on a `kind` or `.kind` with a `case` of a kind text.

Not a caller's kind, and so not refused: a comparison of another name with the same text (the plan store's
`plan_class == "window"`, the transport's scope marker `scope.get(CALLER_KEY) != "agent"`, which is set before any
`Caller` exists). Stated limits: a kind held in a variable of another name (`k = c.kind; k == "agent"`), a lookup
keyed by kind (`{"agent": …}[c.kind]`) and `getattr(c, "kind")` are not seen.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import override

import pytest

SRC = Path(__file__).resolve().parents[2] / "src"
KINDS = frozenset({"window", "agent", "assistant"})
HOME = "app.platform.callers"
COMPARES = (ast.Eq, ast.NotEq, ast.In, ast.NotIn)


def _kind_text(node: ast.expr) -> bool:
    """A kind text, or a literal tuple, list or set holding one."""
    if isinstance(node, ast.Constant):
        return isinstance(node.value, str) and node.value in KINDS
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        return any(_kind_text(e) for e in node.elts)
    return False


def _is_kind(node: ast.expr) -> bool:
    return (isinstance(node, ast.Name) and node.id == "kind") or (
        isinstance(node, ast.Attribute) and node.attr == "kind"
    )


def _pattern_texts(p: ast.pattern) -> bool:
    if isinstance(p, ast.MatchValue):
        return _kind_text(p.value)
    if isinstance(p, ast.MatchOr):
        return any(_pattern_texts(q) for q in p.patterns)
    if isinstance(p, ast.MatchAs) and p.pattern is not None:
        return _pattern_texts(p.pattern)
    return False


class _Scan(ast.NodeVisitor):
    def __init__(self, module: str) -> None:
        self.module = module
        self.found: list[str] = []

    @override
    def visit_Compare(self, node: ast.Compare) -> None:
        operands = [node.left, *node.comparators]
        for op, left, right in zip(node.ops, operands, operands[1:], strict=False):
            if not isinstance(op, COMPARES):
                continue
            if (_is_kind(left) and _kind_text(right)) or (_is_kind(right) and _kind_text(left)):
                self.found.append(
                    f"{self.module}:{node.lineno} compares a caller's kind with a literal: use is_ai_caller or "
                    "is_ai_app (app.platform.callers)"
                )
        self.generic_visit(node)

    @override
    def visit_Match(self, node: ast.Match) -> None:
        if _is_kind(node.subject) and any(_pattern_texts(c.pattern) for c in node.cases):
            self.found.append(
                f"{self.module}:{node.lineno} matches a caller's kind against a literal: use is_ai_caller or "
                "is_ai_app (app.platform.callers)"
            )
        self.generic_visit(node)


def scan(source: str, module: str) -> list[str]:
    """What the rule refuses in one module's source (nothing in the kind's home)."""
    if module == HOME:
        return []
    s = _Scan(module)
    s.visit(ast.parse(source))
    return s.found


def _module(path: Path) -> str:
    return ".".join(path.relative_to(SRC).with_suffix("").parts)


def test_no_module_reads_a_callers_kind_outside_its_home() -> None:
    found = [f for path in sorted(SRC.rglob("*.py")) for f in scan(path.read_text(encoding="utf-8"), _module(path))]
    assert found == []


@pytest.mark.parametrize(
    "body",
    [
        pytest.param('def f(caller):\n    return caller.kind == "agent"\n', id="kind == agent"),
        pytest.param('def f(caller):\n    return caller.kind != "agent"\n', id="kind != agent"),
        pytest.param('def f(ctx):\n    return ctx.caller.kind != "window"\n', id="a nested kind != window"),
        pytest.param('def f(p):\n    return "assistant" == p.applier.kind\n', id="reversed: assistant == kind"),
        pytest.param('def f(kind):\n    return kind == "window"\n', id="a parameter named kind"),
        pytest.param('def f(c):\n    return c.kind in ("agent", "assistant")\n', id="kind in a tuple"),
        pytest.param('def f(c):\n    return c.kind not in {"window"}\n', id="kind not in a set"),
        pytest.param('def f(c, k):\n    return k == 1 and c.kind == "agent"\n', id="inside a boolean"),
        pytest.param('def f(c):\n    return 0 < 1 == 1 != c.kind == "agent"\n', id="a chained comparison"),
        pytest.param(
            'def f(c):\n    match c.kind:\n        case "agent":\n            return 1\n    return 0\n',
            id="match case agent",
        ),
        pytest.param(
            'def f(c):\n    match c.kind:\n        case "window" | "assistant":\n            return 1\n    return 0\n',
            id="match case alternatives",
        ),
    ],
)
def test_the_rule_refuses_a_kind_compared_with_a_literal(body: str) -> None:
    """Must not pass: each shape reads a caller's kind outside its home."""
    assert scan(body, "app.x") != []


@pytest.mark.parametrize(
    "body",
    [
        pytest.param("def f(c):\n    return is_ai_app(c)\n", id="the predicate"),
        pytest.param('def f(plan_class):\n    return plan_class == "window"\n', id="a plan class"),
        pytest.param('def f(scope, k):\n    return scope.get(k) != "agent"\n', id="the transport scope marker"),
        pytest.param('def f(op):\n    return op.kind == "stage"\n', id="an operation's kind"),
        pytest.param("def f(a, b):\n    return a.kind == b.kind\n", id="two kinds compared"),
        pytest.param(
            "def f(c):\n    match c.kind:\n        case Kind.ID:\n            return 1\n    return 0\n",
            id="match on another kind",
        ),
    ],
)
def test_the_rule_lets_through_other_texts_and_kinds(body: str) -> None:
    assert scan(body, "app.x") == []


def test_the_home_may_read_the_kind() -> None:
    body = 'def is_ai_app(c):\n    return c.kind == "agent"\n'
    assert scan(body, HOME) == []
    assert scan(body, "app.platform.other") != []
