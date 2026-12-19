"""Caller identity is `PlanCaller.same`, never `==` or a name (S1006, K1c; `design/specs/verticals/S-K-ai-app-keys.md`
§10; verifier round 1, V1-F1).

An AI app is its key: whether two callers are the same is `PlanCaller.same` (kind, key, conversation), and `client` is a
name shown, never an identity. The dataclasses' own `==` still compares every field (the name too), so a record's round
trip keeps its name (S1006 D1); that leaves `==` on two caller values a trap: it passes every test written before a
rename, and lane branches written before S1006 hold such comparisons (BL-1007). This scan reads, as source (AST), every
module of `app` that imports `Caller` or `PlanCaller` and refuses:

1. `==`, `!=`, `in` or `not in` between two operands that are not literals when one of them looks like a caller value:
   a name or attribute called `owner`, `viewer`, `caller`, `proposer`, `applier` or `by`, or a call of `as_plan()`,
   `_owner(...)`, `_ender(...)`, `Caller(...)` or `PlanCaller(...)`. A comparison of a caller's field (`owner.kind ==
   "window"`, `caller.key is None`) is not one, and neither is a comparison with a literal (`job.owner == "switch"`).
2. A read of a caller value's `.client` (the name) outside the places that show, record or bind the name (`SHOWN`):
   so no key, count or turn is built from a name (as lane/import's `creation_key(..., caller.client)`).

Stated limits: the scan goes by names, so a caller held in a variable of another name (`a == b`) is not seen, and a
module that never imports the two types is not read; a new place that shows the name is added to `SHOWN` by review.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import override

import pytest

SRC = Path(__file__).resolve().parents[2] / "src"
CALLER_NAMES = frozenset({"owner", "viewer", "caller", "proposer", "applier", "by"})
CALLER_CALLS = frozenset({"as_plan", "_owner", "_ender", "Caller", "PlanCaller"})
COMPARES = (ast.Eq, ast.NotEq, ast.In, ast.NotIn)
SHOWN = frozenset(
    {
        ("app.changes.party", "party_of"),  # the wire's `Party` (shown)
        ("app.platform.trail", "_caller"),  # the record (the name at the change)
        ("app.platform.plans", "_binding_value"),  # the preview hash binds what was shown
        ("app.platform.sessions", "_owner_json"),  # the session's owner on disk (shown as its `client`)
        ("app.ops.op", "Caller.as_plan"),  # the same caller as the platform keeps it
        ("app.importing.operations", "_info"),  # an import's `client`, shown to the window
        ("app.changes.activity", "_selects"),  # Activity's Who filter by the recorded name (display; BL-1006)
        ("app.changes.activity", "clients_of"),  # the Who filter's names
        ("app.ops.dispatcher", "_allowed"),  # S1008: the level's refusal names the key (its details, shown)
    }
)

NOT_CALLERS = frozenset(
    {
        # the plan store's claim answers the change id that holds the plan (`PlanStore.claim`), named `owner` there
        ("app.workspaces.applies", "WorkspaceApplies.apply", "owner"),
    }
)
"""A name of `CALLER_NAMES` that holds no caller in one function (by review; the place and the name)."""


def _callee(node: ast.Call) -> str | None:
    f = node.func
    if isinstance(f, ast.Name):
        return f.id
    if isinstance(f, ast.Attribute):
        return f.attr
    return None


def _caller_like(node: ast.expr) -> bool:
    if isinstance(node, ast.Name):
        return node.id in CALLER_NAMES
    if isinstance(node, ast.Attribute):
        return node.attr in CALLER_NAMES
    if isinstance(node, ast.Call):
        return _callee(node) in CALLER_CALLS
    return False


def _literal(node: ast.expr) -> bool:
    return isinstance(node, ast.Constant) or (
        isinstance(node, (ast.Tuple, ast.List, ast.Set)) and all(_literal(e) for e in node.elts)
    )


def _imports_callers(tree: ast.Module) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and any(a.name in ("Caller", "PlanCaller") for a in node.names):
            return True
    return False


class _Scan(ast.NodeVisitor):
    def __init__(self, module: str) -> None:
        self.module = module
        self.where: list[str] = []
        self.found: list[str] = []

    def _named(self, node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) -> None:
        self.where.append(node.name)
        self.generic_visit(node)
        self.where.pop()

    visit_FunctionDef = _named
    visit_AsyncFunctionDef = _named
    visit_ClassDef = _named

    def _at(self, node: ast.AST, what: str) -> None:
        self.found.append(f"{self.module}:{getattr(node, 'lineno', 0)} {what}")

    def _caller(self, node: ast.expr) -> bool:
        named = isinstance(node, ast.Name) and (self.module, ".".join(self.where), node.id) in NOT_CALLERS
        return _caller_like(node) and not named

    @override
    def visit_Compare(self, node: ast.Compare) -> None:
        operands = [node.left, *node.comparators]
        for op, left, right in zip(node.ops, operands, operands[1:], strict=False):
            if not isinstance(op, COMPARES) or _literal(left) or _literal(right):
                continue
            if self._caller(left) or self._caller(right):
                self._at(node, f"compares callers with {type(op).__name__}: use PlanCaller.same")
        self.generic_visit(node)

    @override
    def visit_Attribute(self, node: ast.Attribute) -> None:
        if node.attr == "client" and _caller_like(node.value):
            place = (self.module, ".".join(self.where))
            if place not in SHOWN:
                self._at(node, "reads a caller's name (`.client`) outside the places that show it")
        self.generic_visit(node)


def scan(source: str, module: str) -> list[str]:
    """What the rule refuses in one module's source (empty when it imports neither caller type)."""
    tree = ast.parse(source)
    if not _imports_callers(tree):
        return []
    s = _Scan(module)
    s.visit(tree)
    return s.found


def _module(path: Path) -> str:
    return ".".join(path.relative_to(SRC).with_suffix("").parts)


def test_no_module_compares_callers_other_than_by_same_or_builds_on_their_names() -> None:
    found = [f for path in sorted(SRC.rglob("*.py")) for f in scan(path.read_text(encoding="utf-8"), _module(path))]
    assert found == []


HEAD = "from app.platform.plans import PlanCaller\nfrom app.ops.op import Caller\n"


@pytest.mark.parametrize(
    "body",
    [
        # lane/import's four sites at S1006's merge (BL-1007), as written there
        pytest.param("def f(held, owner):\n    return held.owner != owner\n", id="importing held.owner != owner"),
        pytest.param("def f(v, viewer):\n    return v.owner != viewer\n", id="importing v.owner != viewer"),
        pytest.param("def f(v, owner):\n    if v.owner != owner:\n        pass\n", id="sessions v.owner != owner"),
        pytest.param(
            "def f(caller):\n    return creation_key(FAMILY.name, caller.kind, caller.client)\n",
            id="creation_key by the caller's name",
        ),
        pytest.param("def f(a, ctx):\n    return a.proposer == ctx.caller.as_plan()\n", id="proposer == as_plan()"),
        pytest.param("def f(raw, owner):\n    return _owner(raw) == owner\n", id="_owner(raw) == owner"),
        pytest.param("def f(v, last, owner):\n    return _ender(v, last) == owner\n", id="_ender(...) == owner"),
        pytest.param("def f(owner, owners):\n    return owner in owners\n", id="owner in owners"),
        pytest.param("def f(s):\n    return s.proposer == s.applier\n", id="proposer == applier"),
        pytest.param("def f(owner):\n    return {owner.client: 1}\n", id="a dict keyed by the name"),
    ],
)
def test_the_rule_refuses_an_identity_by_equality_or_by_name(body: str) -> None:
    """Must not pass: each shape reads as clean."""
    assert scan(HEAD + body, "app.x") != []


@pytest.mark.parametrize(
    "body",
    [
        pytest.param("def f(a, b):\n    return a.same(b)\n", id="same"),
        pytest.param('def f(owner):\n    return owner.kind == "window"\n', id="a field with a literal"),
        pytest.param("def f(caller):\n    return caller.key is None\n", id="the key is None"),
        pytest.param('def f(job):\n    return job.owner == "switch"\n', id="an owner compared with a literal"),
        pytest.param("def f(a, b):\n    return (a.kind, a.key) == (b.kind, b.key)\n", id="the identity's fields"),
        pytest.param("def party_of(c):\n    return c.client\n", id="a name read off another variable"),
    ],
)
def test_the_rule_lets_through_same_fields_and_literals(body: str) -> None:
    assert scan(HEAD + body, "app.x") == []


def test_a_module_that_imports_neither_caller_type_is_not_read() -> None:
    """`owner != os.geteuid()` (a file's owner, `app.platform.adapters.app_folder`) is no caller."""
    assert scan("import os\ndef f(owner):\n    return owner != os.geteuid()\n", "app.y") == []


def test_a_name_reviewed_as_no_caller_passes_only_in_its_own_function() -> None:
    body = HEAD + "class WorkspaceApplies:\n    def apply(self, owner, change_id):\n        return owner != change_id\n"
    assert scan(body, "app.workspaces.applies") == []
    assert scan(body.replace("def apply", "def other"), "app.workspaces.applies") != []


def test_a_name_read_in_a_place_that_shows_it_passes_and_elsewhere_fails() -> None:
    body = HEAD + "def party_of(c, owner):\n    return owner.client\n"
    assert scan(body, "app.changes.party") == []
    assert scan(body, "app.changes.other") != []
