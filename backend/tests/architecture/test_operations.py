"""Every operation is tested and served by every adapter (S0228; `design/specs/shared-layer.md` §2.3, §2.6).

Spec: §2.6 ("`@pytest.mark.op(name)`: an architecture test fails when an op has no marked test, or raises an
undeclared code. This is the `error_code` marker pattern"; "One parametrised test per adapter, checking that the HTTP
route, the MCP tool and their errors are generated for every op"), §2.3 (the route's method, path, scope and writes;
`contracts/operations.json`). The MCP adapter's half joins with it (S-M). "Raises an undeclared code" is checked where
the code is raised: every test app (`tests.api.support.create_app`) and every direct dispatcher test runs a strict
dispatcher, which raises `UndeclaredErrorCode` (`test_the_tests_apps_run_a_strict_dispatcher`). Each rule sits beside
the case that must not pass (EP-29).
"""

from __future__ import annotations

import ast
import json
import re
from collections.abc import Iterable
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from pydantic import BaseModel, computed_field

from app.api import export_openapi
from app.api.contract import operations_catalogue
from app.main import REGISTRY
from app.ops.context import OpContext
from app.ops.dispatcher import UndeclaredErrorCode
from app.ops.op import NoInput, Op, query
from app.ops.registry import Registry, RegistryError
from app.platform.errors import ErrorCode, error
from app.platform.observability.events import API_INTERNAL_ERROR
from app.workspaces.access import Unknown
from tests.api.support import FakeContainer, FixedAccess, client, create_app

TESTS = Path(__file__).resolve().parents[1]
REPO = TESTS.parents[1]


def marked_ops(sources: Iterable[str]) -> set[str]:
    """Every name in a `pytest.mark.op("…")` marker of these test sources (a decorator or a `pytestmark` entry)."""
    out: set[str] = set()
    for text in sources:
        for node in ast.walk(ast.parse(text)):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "op"
                and isinstance(node.func.value, ast.Attribute)
                and node.func.value.attr == "mark"
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                out.add(node.args[0].value)
    return out


def _sources() -> list[str]:
    return [p.read_text(encoding="utf-8") for p in sorted(TESTS.rglob("test_*.py"))]


def test_every_registered_operation_has_a_marked_test() -> None:
    assert sorted({op.name for op in REGISTRY.ops} - marked_ops(_sources())) == []


def test_every_marked_operation_is_registered() -> None:
    assert sorted(marked_ops(_sources()) - {op.name for op in REGISTRY.ops}) == []


@pytest.mark.parametrize(
    "source",
    [
        pytest.param("def test_x(): pass\n", id="no marker"),
        pytest.param('@pytest.mark.cap("query.sql")\ndef test_x(): pass\n', id="another marker"),
        pytest.param('# @pytest.mark.op("query.sql")\n', id="a comment"),
        pytest.param('"""pytest.mark.op("query.sql")"""\n', id="a docstring"),
        pytest.param('@pytest.mark.op("query.sqlx")\ndef test_x(): pass\n', id="another name"),
    ],
)
def test_an_operation_without_a_marked_test_is_reported(source: str) -> None:
    assert "query.sql" not in marked_ops([source])


@pytest.mark.parametrize(
    "source",
    [
        pytest.param('@pytest.mark.op("query.sql")\ndef test_x(): pass\n', id="a decorator"),
        pytest.param('pytestmark = [pytest.mark.op("query.sql")]\n', id="a module mark"),
    ],
)
def test_a_marked_test_counts(source: str) -> None:
    assert "query.sql" in marked_ops([source])


# -- one parametrised test per adapter ---------------------------------------------------------------------------------

DOC = export_openapi(REGISTRY)
CATALOGUE = operations_catalogue(REGISTRY)


def op_path(op: Op[Any, Any]) -> str:
    return f"/api/ops/{op.name}" if op.scope == "app" else f"/api/w/{{ws}}/ops/{op.name}"


OPERATIONS = [
    "accounts.balances",
    "accounts.get",
    "accounts.list",
    "agents.allow",
    "agents.get",
    "agents.keys.change",
    "agents.keys.create",
    "agents.keys.list",
    "agents.keys.remove",
    "agents.keys.revoke",
    "ai.provider.get",  # S1508
    "ai.provider.header.clear",  # S1508
    "ai.provider.header.set",  # S1508
    "ai.provider.key.clear",  # S1508
    "ai.provider.key.set",  # S1508
    "ai.provider.models",  # S1508
    "ai.provider.set",  # S1508
    "ai.provider.test",  # S1508
    "changes.apply",
    "changes.get",
    "changes.list",
    "changes.mark_reviewed",
    "changes.propose_undo",
    "changes.save_guard",  # S1073
    "changes.set_aside_damaged",
    "commodities.list",  # S1055
    "dashboard_themes.list",  # S2513
    "dashboards.catalog",  # S2502
    "dashboards.get",  # S2505
    "dashboards.list",  # S2505
    "dashboards.run",  # S2514
    "dashboards.validate",  # S2500
    "guide.get",
    "import.add_blank",  # S1526
    "import.drafts.list",  # S1500
    "import.drafts.totals",  # S1517
    "import.drafts.update",  # S1516
    "import.parse_file",
    "import.rules.get",  # S1537
    "import.rules.list",  # S1537
    "import.rules.try",  # S1537
    "import.sessions.discard",
    "import.sessions.get",
    "import.sessions.list",
    "import.stage_rows",  # S1518
    "investments.get",
    "investments.holdings",
    "investments.layouts",  # S3003
    "ledger.errors",
    "metadata.vocabulary",
    "query.schema",
    "query.sql",
    "reconcile.propose_check",
    "reconcile.propose_check_delete",  # S2006
    "reconcile.propose_check_edit",  # S2006
    "reconcile.status",
    "secrets.clear",  # S1506
    "secrets.set",  # S1506
    "transactions.add",
    "transactions.drafts.discard",
    "transactions.drafts.get",
    "transactions.drafts.settle",
    "transactions.drafts.stage",
    "transactions.get",
    "transactions.list",
    "transactions.of_targets",  # S1067: the window's draft rows (R2-D8)
    "transactions.propose_changes",
    "transactions.propose_delete",
    "transactions.propose_edit",
    "transactions.totals",
    "workspace.version",
    "workspaces.current",
]
"""The registry's operations, written out so the parametrized tests below can never run over an empty list (an
enforcement file's parametrize is a non-empty literal, `scripts/check_invariants.py`): each decorator repeats it, and
both are held equal to the registry (`test_the_lists_are_the_registrys`)."""


def test_the_lists_are_the_registrys() -> None:
    assert sorted(op.name for op in REGISTRY.ops) == OPERATIONS
    for test in (
        test_every_operation_has_its_http_route,
        test_every_operation_has_its_catalogue_entry_with_every_code_it_may_answer,
    ):
        (mark,) = [m for m in getattr(test, "pytestmark") if m.name == "parametrize"]  # noqa: B009
        assert sorted(mark.args[1]) == OPERATIONS


@pytest.mark.parametrize(
    "name",
    [
        "accounts.balances",
        "accounts.get",
        "accounts.list",
        "agents.allow",
        "agents.get",
        "agents.keys.change",
        "agents.keys.create",
        "agents.keys.list",
        "agents.keys.remove",
        "agents.keys.revoke",
        "ai.provider.get",  # S1508
        "ai.provider.header.clear",  # S1508
        "ai.provider.header.set",  # S1508
        "ai.provider.key.clear",  # S1508
        "ai.provider.key.set",  # S1508
        "ai.provider.models",  # S1508
        "ai.provider.set",  # S1508
        "ai.provider.test",  # S1508
        "changes.apply",
        "changes.get",
        "changes.list",
        "changes.mark_reviewed",
        "changes.propose_undo",
        "changes.save_guard",  # S1073
        "changes.set_aside_damaged",
        "commodities.list",  # S1055
        "dashboard_themes.list",  # S2513
        "dashboards.catalog",  # S2502
        "dashboards.get",  # S2505
        "dashboards.list",  # S2505
        "dashboards.run",  # S2514
        "dashboards.validate",  # S2500
        "guide.get",
        "import.add_blank",  # S1526
        "import.drafts.list",  # S1500
        "import.drafts.totals",  # S1517
        "import.drafts.update",  # S1516
        "import.parse_file",
        "import.rules.get",  # S1537
        "import.rules.list",  # S1537
        "import.rules.try",  # S1537
        "import.sessions.discard",
        "import.sessions.get",
        "import.sessions.list",
        "import.stage_rows",  # S1518
        "investments.get",
        "investments.holdings",
        "investments.layouts",  # S3003
        "ledger.errors",
        "metadata.vocabulary",
        "query.schema",
        "query.sql",
        "reconcile.propose_check",
        "reconcile.propose_check_delete",  # S2006
        "reconcile.propose_check_edit",  # S2006
        "reconcile.status",
        "secrets.clear",  # S1506
        "secrets.set",  # S1506
        "transactions.add",
        "transactions.drafts.discard",
        "transactions.drafts.get",
        "transactions.drafts.settle",
        "transactions.drafts.stage",
        "transactions.get",
        "transactions.list",
        "transactions.of_targets",  # S1067
        "transactions.propose_changes",
        "transactions.propose_delete",
        "transactions.propose_edit",
        "transactions.totals",
        "workspace.version",
        "workspaces.current",
    ],
)
def test_every_operation_has_its_http_route(name: str) -> None:
    op = REGISTRY.get(name)
    methods = DOC["paths"][op_path(op)]
    assert set(methods) == {op.method.lower()}
    route = methods[op.method.lower()]
    assert (route["x-ft-scope"], route["x-ft-writes"]) == (op.scope, op.writes)
    assert route["operationId"] == op.mcp_name
    ok = route["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
    # a generic output (`Page[AccountItem]`) is named with its brackets as `_` (S0231)
    assert ok == "#/components/schemas/Envelope_" + re.sub(r"[^A-Za-z0-9_]", "_", op.output.__name__) + "_"
    assert route["responses"]["default"]["content"]["application/json"]["schema"]["$ref"].endswith("ErrorEnvelope")
    workspace = [p for p in route.get("parameters", []) if p["in"] == "path"]
    assert [p["name"] for p in workspace] == ([] if op.scope == "app" else ["ws"])
    if op.method == "GET":
        assert "requestBody" not in route
        assert {p["name"] for p in route.get("parameters", []) if p["in"] == "query"} == set(op.input.model_fields)
    else:
        assert ("requestBody" in route) == bool(op.input.model_fields)


@pytest.mark.parametrize(
    "name",
    [
        "accounts.balances",
        "accounts.get",
        "accounts.list",
        "agents.allow",
        "agents.get",
        "agents.keys.change",
        "agents.keys.create",
        "agents.keys.list",
        "agents.keys.remove",
        "agents.keys.revoke",
        "ai.provider.get",  # S1508
        "ai.provider.header.clear",  # S1508
        "ai.provider.header.set",  # S1508
        "ai.provider.key.clear",  # S1508
        "ai.provider.key.set",  # S1508
        "ai.provider.models",  # S1508
        "ai.provider.set",  # S1508
        "ai.provider.test",  # S1508
        "changes.apply",
        "changes.get",
        "changes.list",
        "changes.mark_reviewed",
        "changes.propose_undo",
        "changes.save_guard",  # S1073
        "changes.set_aside_damaged",
        "commodities.list",  # S1055
        "dashboard_themes.list",  # S2513
        "dashboards.catalog",  # S2502
        "dashboards.get",  # S2505
        "dashboards.list",  # S2505
        "dashboards.run",  # S2514
        "dashboards.validate",  # S2500
        "guide.get",
        "import.add_blank",  # S1526
        "import.drafts.list",  # S1500
        "import.drafts.totals",  # S1517
        "import.drafts.update",  # S1516
        "import.parse_file",
        "import.rules.get",  # S1537
        "import.rules.list",  # S1537
        "import.rules.try",  # S1537
        "import.sessions.discard",
        "import.sessions.get",
        "import.sessions.list",
        "import.stage_rows",  # S1518
        "investments.get",
        "investments.holdings",
        "investments.layouts",  # S3003
        "ledger.errors",
        "metadata.vocabulary",
        "query.schema",
        "query.sql",
        "reconcile.propose_check",
        "reconcile.propose_check_delete",  # S2006
        "reconcile.propose_check_edit",  # S2006
        "reconcile.status",
        "secrets.clear",  # S1506
        "secrets.set",  # S1506
        "transactions.add",
        "transactions.drafts.discard",
        "transactions.drafts.get",
        "transactions.drafts.settle",
        "transactions.drafts.stage",
        "transactions.get",
        "transactions.list",
        "transactions.of_targets",  # S1067
        "transactions.propose_changes",
        "transactions.propose_delete",
        "transactions.propose_edit",
        "transactions.totals",
        "workspace.version",
        "workspaces.current",
    ],
)
def test_every_operation_has_its_catalogue_entry_with_every_code_it_may_answer(name: str) -> None:
    op = REGISTRY.get(name)
    (entry,) = [e for e in CATALOGUE["operations"] if e["name"] == op.name]
    assert entry["mcp_name"] == op.mcp_name
    assert (entry["kind"], entry["scope"], entry["method"], entry["path"]) == (
        op.kind,
        op.scope,
        op.method,
        op_path(op),
    )
    assert entry["errors"] == sorted(op.all_errors())
    assert set(op.errors) <= set(entry["errors"])
    # S0230 (T6): each schema is a document of its own, as an MCP tool's inputSchema and outputSchema are: the
    # model's own schema, its references only into its own `$defs`, nothing into `openapi.json`
    assert entry["input"] == op.input.model_json_schema(mode="validation")
    assert entry["output"] == op.output.model_json_schema(mode="serialization")
    for schema in (entry["input"], entry["output"]):
        for ref in refs(schema):
            assert ref.startswith("#/$defs/"), ref
            assert ref.removeprefix("#/$defs/") in schema["$defs"], ref
    # queries (S0228) and, since S0236, a propose: read only (it writes nothing), not idempotent (a new plan each call)
    # S0238: `changes.apply` writes the ledger, a repeat answers the same change; S0240 round 3, a stage (round 4,
    # SEC R7: destructive, it moves records out of the activity list; a repeat moves nothing more)
    if op.kind in ("apply", "stage"):
        assert entry["hints"] == {"read_only": False, "destructive": True, "idempotent": True}
    else:
        assert entry["hints"] == {"read_only": True, "destructive": False, "idempotent": op.kind == "query"}


def refs(node: Any) -> list[str]:
    if isinstance(node, dict):
        found: list[str] = []
        for key, value in node.items():  # pyright: ignore[reportUnknownVariableType]
            found += [value] if key == "$ref" and isinstance(value, str) else refs(value)
        return found
    if isinstance(node, list):
        return [r for value in node for r in refs(value)]  # pyright: ignore[reportUnknownVariableType]
    return []


def test_T6_an_output_with_nested_models_is_self_contained() -> None:
    """`ledger.errors`' output holds a list of another model: its schema carries that model in its own `$defs`."""
    (entry,) = [e for e in CATALOGUE["operations"] if e["name"] == "ledger.errors"]
    assert refs(entry["output"]) == ["#/$defs/LedgerErrorItem"]
    assert "x-ft-type" in json.dumps(entry["output"]["$defs"]["LedgerErrorItem"])  # the brands survive


class Doubled(BaseModel, frozen=True):
    """A model whose two schemas differ: its computed field is written, never read."""

    n: int

    @computed_field
    @property
    def twice(self) -> int:
        return 2 * self.n


def doubled(ctx: OpContext, inp: Doubled) -> Doubled:
    return inp


def test_V4_the_catalogue_holds_the_input_as_read_and_the_output_as_written() -> None:
    """S0230 verifier V4 (Low, c): the modes are told apart by a model whose schemas differ between them: a
    computed field, which the registry itself takes in no output (S1531), so its operation is given beside one."""
    op = query(
        name="test.doubled", version=1, scope="app", summary="s", input=Doubled, output=Doubled, errors=(), run=doubled
    )
    with pytest.raises(RegistryError):
        Registry((op,))
    (entry,) = operations_catalogue(cast("Registry", SimpleNamespace(ops=(op,))))["operations"]
    assert "twice" not in entry["input"]["properties"]  # read: no computed field
    assert "twice" in entry["output"]["properties"]  # written: the computed field is sent


def test_the_committed_catalogue_is_the_registrys() -> None:
    committed = json.loads((REPO / "contracts" / "operations.json").read_text(encoding="utf-8"))
    assert committed == json.loads(json.dumps(CATALOGUE))


def test_no_route_reaches_an_operation_but_its_own() -> None:
    """Every `/ops/` path of the contract is a registered operation's: nothing else is served under the prefix."""
    served = {path for path in DOC["paths"] if "/ops/" in path}
    assert served == {op_path(op) for op in REGISTRY.ops}


# -- the tests' apps run a strict dispatcher ---------------------------------------------------------------------------


class Out(BaseModel, frozen=True):
    n: int


def undeclared(ctx: OpContext, inp: NoInput) -> Out:
    raise error(ErrorCode.CURSOR_MISMATCH)


def test_the_tests_apps_run_a_strict_dispatcher() -> None:
    registry = Registry(
        (
            query(
                name="test.undeclared",
                version=1,
                scope="app",
                summary="s",
                input=NoInput,
                output=Out,
                errors=(),
                run=undeclared,
            ),
        )
    )
    container = FakeContainer(FixedAccess(Unknown()))
    r = client(create_app(lambda: container, ops=registry)).get("/api/ops/test.undeclared")
    assert r.status_code == 500  # the test's expected answer never comes
    [(event, fields)] = container.log.lines
    assert (event, fields["exception_type"]) == (API_INTERNAL_ERROR, UndeclaredErrorCode.__name__)
