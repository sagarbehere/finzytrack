"""One caller, one kind, one change status (S1035, BL-1037; the G2 broad review's R-15: "Caller identity defined
twice, its kind seven times").

Who calls is one `Caller` in `app.platform.callers`, with its kind (`CallerKind`, `KINDS`) and its codec; a change's
status is one literal, `app.workspaces.applies.Status`, built on the outcome record's `app.platform.trail.Settled`.
This scan reads, as source (AST), every module of `app` and refuses:

1. **A kind set outside its home:** a `Literal[...]`, tuple, list or set whose texts hold two or more of the
   caller kinds (`window`, `agent`, `assistant`), outside `app.platform.callers`.
2. **A status set outside its homes:** the same with two or more of the change statuses (`queued`, `pending`,
   `applied`, `not_applied`, `unknown`), outside `app.platform.trail` (the outcome's `Settled`) and
   `app.workspaces.applies` (`Status`).
   Also counted as one set (S1035 verifier F2): a union of one-text literals (`Literal["window"] | Literal["agent"]`),
   a `case` pattern of alternatives (`case "window" | "agent":`), and the text values a class body assigns (an enum
   of kinds or statuses).
3. **A second caller class:** a class named `Caller` or `PlanCaller`, or a class whose annotated fields hold `kind`,
   `client`, `conversation` and `key`, outside `app.platform.callers`, unless reviewed (`REVIEWED`); and **a second
   name for the one class** outside its home (`PlanCaller = Caller`, `from app.platform.callers import Caller as
   PlanCaller`, any binding of `PlanCaller`), which would quiet the import failure a lane branch meets at its merge.

A tuple, list or set that is the right side of `in` or `not in` is a test of a value, not a definition, and is not
counted (`c.status in ("unknown", "pending")`), and neither is a dict keyed by some of the words (a count per
status), unless it holds every kind or every status (a copy of the set: use `KINDS`). Stated limits: a set built at
run time (`{k for k in …}`, a join of texts) or spelled through names is not seen; the frontend's copies come from
the generated API and are not read.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import get_args, override

import pytest

from app.platform.callers import KINDS as KINDS_SET
from app.platform.callers import CallerKind
from app.platform.trail import SETTLED, Settled
from app.workspaces.applies import Status

SRC = Path(__file__).resolve().parents[2] / "src"
KINDS = frozenset({"window", "agent", "assistant"})
STATUSES = frozenset({"queued", "pending", "applied", "not_applied", "unknown"})
KIND_HOME = frozenset({"app.platform.callers"})
STATUS_HOMES = frozenset({"app.platform.trail", "app.workspaces.applies"})
CALLER_FIELDS = frozenset({"kind", "client", "conversation", "key"})
REVIEWED = frozenset(
    {
        ("app.changes.party", "Party"),  # the wire's model of a caller (its kind from `CallerKind`)
    }
)
"""A class with the caller's four fields that is not a second caller (by review; the module and the class)."""


def _texts(elts: list[ast.expr | None]) -> frozenset[str]:
    return frozenset(e.value for e in elts if isinstance(e, ast.Constant) and isinstance(e.value, str))


def _union_texts(node: ast.expr) -> list[ast.expr | None]:
    """The one-text literals a `|` chain unites (`Literal["window"] | Literal["agent"] | None`)."""
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return [*_union_texts(node.left), *_union_texts(node.right)]
    if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant):
        return [node.slice]
    return []


def _whole(texts: frozenset[str]) -> frozenset[str]:
    """The texts when they hold a whole set (every kind or every status), else none: a use of a part is no copy."""
    return texts if texts >= KINDS or texts >= STATUSES else frozenset()


class _Scan(ast.NodeVisitor):
    def __init__(self, module: str) -> None:
        self.module = module
        self.found: list[str] = []
        self.tested: set[int] = set()

    def _at(self, node: ast.AST, what: str) -> None:
        self.found.append(f"{self.module}:{getattr(node, 'lineno', 0)} {what}")

    def _set(self, node: ast.AST, texts: frozenset[str]) -> None:
        if len(texts & KINDS) >= 2 and self.module not in KIND_HOME:
            self._at(node, f"a caller kind set {sorted(texts & KINDS)}: use app.platform.callers")
        if len(texts & STATUSES) >= 2 and self.module not in STATUS_HOMES:
            self._at(node, f"a change status set {sorted(texts & STATUSES)}: use app.workspaces.applies.Status")

    @override
    def visit_Compare(self, node: ast.Compare) -> None:
        for op, right in zip(node.ops, node.comparators, strict=True):
            if isinstance(op, (ast.In, ast.NotIn)) and isinstance(right, (ast.Tuple, ast.List, ast.Set)):
                self.tested.add(id(right))
        self.generic_visit(node)

    def _collection(self, node: ast.Tuple | ast.List | ast.Set) -> None:
        texts = _texts(list(node.elts))
        self._set(node, _whole(texts) if id(node) in self.tested else texts)
        self.generic_visit(node)

    visit_Tuple = _collection
    visit_List = _collection
    visit_Set = _collection

    @override
    def visit_Dict(self, node: ast.Dict) -> None:
        self._set(node, _whole(_texts(list(node.keys))))
        self.generic_visit(node)

    @override
    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        if self.module not in KIND_HOME and (self.module, node.name) not in REVIEWED:
            fields = {s.target.id for s in node.body if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name)}
            if node.name in ("Caller", "PlanCaller") or fields >= CALLER_FIELDS:
                self._at(node, f"a second caller class {node.name}: use app.platform.callers.Caller")
        values = [s.value for s in node.body if isinstance(s, (ast.Assign, ast.AnnAssign)) and s.value is not None]
        self._set(node, _texts(list(values)))  # an enum's members, or any class's text constants, taken together
        self.generic_visit(node)

    @override
    def visit_BinOp(self, node: ast.BinOp) -> None:
        if isinstance(node.op, ast.BitOr):  # a nested `|` is seen again with fewer texts: no new finding
            self._set(node, _texts(_union_texts(node)))
        self.generic_visit(node)

    @override
    def visit_MatchOr(self, node: ast.MatchOr) -> None:
        values = [p.value for p in node.patterns if isinstance(p, ast.MatchValue)]
        self._set(node, _texts(list(values)))
        self.generic_visit(node)

    def _alias(self, node: ast.AST, name: str, target: str) -> None:
        if self.module in KIND_HOME:
            return
        if target == "PlanCaller" or (name == "Caller" and target != "Caller"):
            self._at(node, f"a second name {target} for Caller: use app.platform.callers.Caller")

    @override
    def visit_Assign(self, node: ast.Assign) -> None:
        value = node.value
        name = value.id if isinstance(value, ast.Name) else value.attr if isinstance(value, ast.Attribute) else ""
        for t in node.targets:
            if isinstance(t, ast.Name):
                self._alias(node, name, t.id)
        self.generic_visit(node)

    @override
    def visit_TypeAlias(self, node: ast.TypeAlias) -> None:
        value = node.value
        name = value.id if isinstance(value, ast.Name) else value.attr if isinstance(value, ast.Attribute) else ""
        self._alias(node, name, node.name.id)
        self.generic_visit(node)

    @override
    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        for a in node.names:
            self._alias(node, a.name, a.asname or a.name)


def scan(source: str, module: str) -> list[str]:
    s = _Scan(module)
    s.visit(ast.parse(source))
    return s.found


def _module(path: Path) -> str:
    return ".".join(path.relative_to(SRC).with_suffix("").parts)


def test_the_caller_its_kind_and_the_change_status_are_each_defined_once() -> None:
    found = [f for path in sorted(SRC.rglob("*.py")) for f in scan(path.read_text(encoding="utf-8"), _module(path))]
    assert found == []


def test_each_value_set_is_its_literals_values() -> None:
    """The homes write a literal's values out once more, as a set to test against (the globals check takes no
    `get_args` call); held equal here, so the two never drift."""
    assert frozenset(get_args(CallerKind)) == KINDS_SET
    assert frozenset(get_args(Settled)) == SETTLED
    assert get_args(Status) == ("queued", "pending", "applied", "not_applied", "unknown")


def test_each_home_holds_its_definition() -> None:
    """The scan's homes are where the definitions are (a home emptied would let a copy elsewhere look like the one)."""
    callers = (SRC / "app/platform/callers.py").read_text(encoding="utf-8")
    assert 'CallerKind = Literal["window", "agent", "assistant"]' in callers
    assert "class Caller:" in callers
    assert 'Settled = Literal["applied", "not_applied", "unknown"]' in (SRC / "app/platform/trail.py").read_text(
        encoding="utf-8"
    )
    assert 'Status = Literal["queued", "pending", Settled]' in (SRC / "app/workspaces/applies.py").read_text(
        encoding="utf-8"
    )


@pytest.mark.parametrize(
    "body",
    [
        # the seven places of the base (R-15), as written there
        pytest.param('type CallerKind = Literal["window", "agent", "assistant"]\n', id="a type alias"),
        pytest.param('KINDS = frozenset({"window", "agent", "assistant"})\n', id="a frozenset"),
        pytest.param(
            'def f(raw):\n    return raw[0] in ("window", "agent", "assistant")\n',
            id="a membership test of every kind (the session owner's)",
        ),
        pytest.param('class P:\n    kind: Literal["window", "agent", "assistant"]\n', id="a model's field"),
        pytest.param(
            'def f(s):\n    return s in ("queued", "pending", "applied", "not_applied", "unknown")\n',
            id="a membership test of every status",
        ),
        pytest.param('type Admitted = Literal["window", "agent"]\n', id="a subset"),
        pytest.param('X = ["agent", "assistant"]\n', id="a list"),
        pytest.param('X = {"window": 1, "agent": 2, "assistant": 3}\n', id="a dict keyed by every kind"),
        pytest.param('STATUS = Literal["queued", "pending", "applied", "not_applied", "unknown"]\n', id="the status"),
        pytest.param('X = ("applied", "not_applied")\n', id="a status pair"),
        pytest.param("class PlanCaller:\n    pass\n", id="a class named PlanCaller"),
        pytest.param("class Caller:\n    pass\n", id="a class named Caller"),
        pytest.param(
            "class Who:\n    kind: str\n    client: str\n    conversation: str\n    key: str\n", id="the four fields"
        ),
        # S1035 verifier round 1, F2: shapes the first scan missed
        pytest.param('X = Literal["window"] | Literal["agent"]\n', id="a union of one-text literals"),
        pytest.param(
            'def f(k):\n    match k:\n        case "window" | "agent":\n            return 1\n',
            id="a case of alternatives",
        ),
        pytest.param(
            'import enum\nclass K(enum.StrEnum):\n    WINDOW = "window"\n    AGENT = "agent"\n', id="an enum of kinds"
        ),
        pytest.param(
            "import enum\nclass S(enum.StrEnum):\n    A = 'applied'\n    N = 'not_applied'\n", id="an enum of statuses"
        ),
        pytest.param("from app.platform.callers import Caller\nPlanCaller = Caller\n", id="an alias PlanCaller"),
        pytest.param("from app.platform import callers\nWho = callers.Caller\n", id="an alias of another name"),
        pytest.param("from app.platform.callers import Caller\ntype PlanCaller = Caller\n", id="a type alias"),
        pytest.param("from app.platform.callers import Caller as PlanCaller\n", id="an import as PlanCaller"),
    ],
)
def test_the_rule_refuses_a_second_definition(body: str) -> None:
    """Must not pass: each shape reads as clean outside the homes."""
    assert scan(body, "app.x") != []


@pytest.mark.parametrize(
    "body",
    [
        pytest.param('def f(owner):\n    return owner.kind == "window"\n', id="one kind compared"),
        pytest.param('def f(c):\n    return c.status in ("unknown", "pending")\n', id="a membership test"),
        pytest.param('def f(c):\n    return c.kind not in ["agent", "assistant"]\n', id="a membership test (list)"),
        pytest.param('X = Literal["window"]\n', id="one kind as a literal"),
        pytest.param('counts = {"applied": 0, "not_applied": 0}\n', id="a count per status"),
        pytest.param('X = Literal["window", "ai"]\n', id="one kind among other words"),
        pytest.param(
            "class Party:\n    kind: str\n    client: str\n    conversation: str\n    key: str\n", id="reviewed"
        ),
        pytest.param("from app.platform.callers import Caller\nWho = Caller | None\n", id="the one class in a union"),
        pytest.param("from app.platform.callers import Caller\n", id="the one class imported"),
        pytest.param('def f(k):\n    match k:\n        case "window":\n            return 1\n', id="one case"),
        pytest.param('class C:\n    status = "applied"\n    name = "window"\n', id="a class with one word each"),
        pytest.param("X = Literal['window'] | None\n", id="one kind or none"),
    ],
)
def test_the_rule_lets_through_uses_and_single_values(body: str) -> None:
    assert scan(body, "app.changes.party") == []


def test_the_homes_may_hold_their_own_definitions_only() -> None:
    kinds = 'CallerKind = Literal["window", "agent", "assistant"]\n'
    status = 'Status = Literal["queued", "pending", "applied"]\n'
    assert scan(kinds, "app.platform.callers") == []
    assert scan(status, "app.workspaces.applies") == []
    assert scan(status, "app.platform.callers") != []
    assert scan(kinds, "app.workspaces.applies") != []
