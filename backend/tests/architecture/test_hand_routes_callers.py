"""The product builds its app with the product's own list of hand routes (S1038 verifier round 2, Q1; INV-28).

`create_app`'s `hand_routes` (S1038 fix round 1) names the routes besides the registry's an app may serve; left out,
it is the product's list, `hand_route_keys()`. Only the tests' apps, which serve probe routers of their own, name
another list. This scan reads every module of `app` as source (AST) and refuses, so a product call site cannot widen
the list the guard holds it to:

1. **A call that names `hand_routes`:** any call with a `hand_routes=` keyword (a call of `create_app`, or of a
   wrapper that passes it on).
2. **A call of `create_app` that spreads keywords** (`create_app(f, **kw)`), which could carry `hand_routes` unseen.

`create_app` takes `hand_routes` by keyword only, so no positional argument can carry it. Stated limits: a call through
another name bound at run time (`build = create_app; build(f, **kw)`) or `functools.partial` is not seen.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src"


def _called_name(call: ast.Call) -> str:
    f = call.func
    return f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""


def scan(source: str, module: str) -> list[str]:
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        if any(k.arg == "hand_routes" for k in node.keywords):
            found.append(f"{module}:{node.lineno} names hand_routes (only the tests' apps name another list)")
        if _called_name(node) == "create_app" and any(k.arg is None for k in node.keywords):
            found.append(f"{module}:{node.lineno} spreads keywords into create_app (it could carry hand_routes)")
    return found


def _module(path: Path) -> str:
    return ".".join(path.relative_to(SRC).with_suffix("").parts)


def _product_calls() -> list[str]:
    calls: list[str] = []
    for path in sorted(SRC.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and _called_name(node) == "create_app":
                calls.append(_module(path))
    return calls


@pytest.mark.inv("INV-28")
def test_no_product_module_names_another_list_of_hand_routes() -> None:
    found = [f for path in sorted(SRC.rglob("*.py")) for f in scan(path.read_text(encoding="utf-8"), _module(path))]
    assert found == []


@pytest.mark.inv("INV-28")
def test_the_scan_sees_the_products_call_sites() -> None:
    """The positive control: the scan reads the modules that build the product's app (the served app and the
    contract's export), so a clean result is not an empty one."""
    assert {"app.main", "app.api.contract"} <= set(_product_calls())


@pytest.mark.inv("INV-28")
@pytest.mark.parametrize(
    "body",
    [
        pytest.param("create_app(f, callers=c, ops=o, hand_routes=keys)", id="create_app naming hand_routes"),
        pytest.param("api.create_app(f, callers=c, ops=o, hand_routes=keys)", id="through the package"),
        pytest.param("build(f, hand_routes=keys)", id="a wrapper passing it on"),
        pytest.param("create_app(f, **kw)", id="keywords spread into create_app"),
    ],
)
def test_the_rule_refuses_a_product_call_naming_another_list(body: str) -> None:
    assert scan(body, "app.planted") != []


@pytest.mark.inv("INV-28")
def test_the_rule_lets_the_products_own_calls_through() -> None:
    assert scan("create_app(lambda: user, callers=callers, ops=REGISTRY)", "app.planted") == []
    assert scan("route_scope_problems(app, ops, hand_routes)", "app.planted") == []
