"""A caller's kind is read in one place (S1048, BL-1138; the dependency review's T11, ADR-0072's amendment of
2026-12-27).

Whether a caller is an AI (`is_ai_caller`: an outside AI app or the built-in assistant) or an outside AI app over MCP
(`is_ai_app`: keys, the "Allow AI apps" switch, the per-key limit and level) is answered by `app.platform.callers`
alone, so L-assistant widens or keeps each rule where it is named. This scan reads, as source (AST), every module of
`app` except `app.platform.callers` and refuses, whatever the other side is (S1048 verifier F1: a kind held in another
name, `d["kind"]`, `caller_json(c)["kind"]`, `str(c.kind)`, `"agent" in (c.kind,)`):

1. a comparison (`==`, `!=`, `in`, `not in`; a chain counts each link) with a text of `window`, `agent` or
   `assistant`, or a literal tuple, list or set holding one, on either side;
2. a `case` pattern holding such a text anywhere (`case "agent":`, `case "window" | "x":`,
   `case Caller(kind="agent"):`, `case {"kind": "agent"}:`).

Two comparisons with the same words are not a caller's kind and pass, each in its own module only, by its exact
source (`EXCEPTIONS`): the plan store's quota class (`plan_class == "window"`) and the transport's scope marker
(`request.scope.get(CALLER_KEY) != "agent"`), which is set before any `Caller` exists. Stated limits: a kind text held
in a constant of another name (`AGENT = "agent"`), a lookup keyed by kind (`{"agent": …}[c.kind]`), a method
(`c.kind.startswith("ag")`) and a membership test against a set built at run time are not seen.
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
EXCEPTIONS = frozenset(
    {
        ("app.platform.plans", "plan_class == 'window'"),  # the plan store's quota class, not a caller's kind
        ("app.api.mcp_route", "request.scope.get(CALLER_KEY) != 'agent'"),  # the transport's scope marker
    }
)
"""A comparison with a kind's word that is no caller's kind (by review; the module and the comparison's source)."""


def _kind_text(node: ast.expr | None) -> bool:
    """A kind text, or a literal tuple, list or set holding one."""
    if isinstance(node, ast.Constant):
        return isinstance(node.value, str) and node.value in KINDS
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        return any(_kind_text(e) for e in node.elts)
    return False


class _Scan(ast.NodeVisitor):
    def __init__(self, module: str) -> None:
        self.module = module
        self.found: list[str] = []

    @override
    def visit_Compare(self, node: ast.Compare) -> None:
        operands = [node.left, *node.comparators]
        links = zip(node.ops, operands, operands[1:], strict=False)
        hit = any(isinstance(op, COMPARES) and (_kind_text(a) or _kind_text(b)) for op, a, b in links)
        if hit and (self.module, ast.unparse(node)) not in EXCEPTIONS:
            self.found.append(
                f"{self.module}:{node.lineno} compares with a caller kind's text: use is_ai_caller or is_ai_app "
                "(app.platform.callers)"
            )
        self.generic_visit(node)

    @override
    def visit_match_case(self, node: ast.match_case) -> None:
        if any(isinstance(p, ast.MatchValue) and _kind_text(p.value) for p in ast.walk(node.pattern)) or any(
            isinstance(p, ast.MatchMapping) and any(_kind_text(k) for k in p.keys) for p in ast.walk(node.pattern)
        ):
            self.found.append(
                f"{self.module}:{node.pattern.lineno} matches a caller kind's text: use is_ai_caller or is_ai_app "
                "(app.platform.callers)"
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
        pytest.param('def f(caller_kind):\n    return caller_kind == "agent"\n', id="a kind under another name"),
        pytest.param('def f(d):\n    return d["kind"] == "agent"\n', id="a record's kind"),
        pytest.param('def f(c):\n    return caller_json(c)["kind"] != "window"\n', id="the codec's kind"),
        pytest.param('def f(c):\n    return str(c.kind) == "agent"\n', id="a kind through str"),
        pytest.param('def f(c):\n    return "agent" in (c.kind,)\n', id="the text in a tuple of the kind"),
        pytest.param('def f(c):\n    return c.kind in ("agent", "assistant")\n', id="kind in a tuple"),
        pytest.param('def f(c):\n    return c.kind not in {"window"}\n', id="kind not in a set"),
        pytest.param('def f(c, k):\n    return k == 1 and c.kind == "agent"\n', id="inside a boolean"),
        pytest.param('def f(c):\n    return 0 < 1 == 1 != c.kind == "agent"\n', id="a chained comparison"),
        pytest.param('def f(plan_class):\n    return plan_class == "window"\n', id="the plan class elsewhere"),
        pytest.param(
            'def f(c):\n    match c.kind:\n        case "agent":\n            return 1\n    return 0\n',
            id="match case agent",
        ),
        pytest.param(
            'def f(c):\n    match c.kind:\n        case "window" | "assistant":\n            return 1\n    return 0\n',
            id="match case alternatives",
        ),
        pytest.param(
            'def f(c):\n    match c:\n        case Caller(kind="agent"):\n            return 1\n    return 0\n',
            id="a class pattern",
        ),
        pytest.param(
            'def f(d):\n    match d:\n        case {"kind": "agent"}:\n            return 1\n    return 0\n',
            id="a mapping pattern's value",
        ),
        pytest.param(
            'def f(d):\n    match d:\n        case {"agent": _}:\n            return 1\n    return 0\n',
            id="a mapping pattern's key",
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


@pytest.mark.parametrize(
    ("module", "body"),
    [
        ("app.platform.plans", 'def f(plan_class):\n    return plan_class == "window"\n'),
        ("app.api.mcp_route", 'def f(request):\n    return request.scope.get(CALLER_KEY) != "agent"\n'),
    ],
)
def test_each_exception_passes_only_in_its_own_module(module: str, body: str) -> None:
    assert scan(body, module) == []
    assert scan(body, "app.other") != []


def test_the_home_may_read_the_kind() -> None:
    body = 'def is_ai_app(c):\n    return c.kind == "agent"\n'
    assert scan(body, HOME) == []
    assert scan(body, "app.platform.other") != []
