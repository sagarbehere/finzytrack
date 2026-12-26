"""What one `dashboards.validate` call may cost, whatever the recipe (S2500 fix round 2; the owner, 2026-12-26: "Fix at
the root (Rec.)", for the security red team's RT-H1 and RT-H2 and the verifier's V2-F2 and V2-F3).

Spec: B-core B.3 and B.11 as amended by S2500 (at most 1,000 issues and `MAX_ISSUE_BYTES` of them, `issues_total`, each
echoed text cut) and the owner's answer: "the depth check runs first, line/column is computed only for the ≤1,000
listed issues (no pointer per value), every echoed text (widget, step, path, other) is cut to a short length, repeated
identical issues collapse to one, and the answer has a byte budget too".

Every hostile shape of both repro sets (the red team's and the verifier's), sized near the recipe cap, runs in a child
process of its own and is held to the cost of a plain recipe of about the same size, never to a fixed time:
- **the answer** (over HTTP, and as the MCP server writes it: wrapped, twice) is at most 4 times the recipe's bytes
  plus 4 times the issues' byte budget;
- **the peak memory** of the child is at most 4 times a plain recipe's child's;
- **the time** is at most 100 times a plain recipe's (a hang detector: shapes with many issues cost about 30 µs per
  issue, linear; the scans alone are held to 20 times by `test_parse.py`'s V1-F1 test).
"""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Callable
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from app.recipes.usecases.check import MAX_ISSUE_BYTES, MAX_RECIPE_BYTES

pytestmark = pytest.mark.cap("CAP-DASH-VALIDATION")

CAP = MAX_RECIPE_BYTES - 4000
BACKEND = Path(__file__).resolve().parents[2]

CHILD = """
import json, resource, sys, time
from app.mcp.encoding import Wrapping
from app.ops.encoding import plain
from app.recipes.operations import ValidateOutput, _issue
from app.recipes.usecases.check import check_text, check_value
text = sys.stdin.read()
start = time.perf_counter()
checked = check_text(text)
spent = time.perf_counter() - start
try:
    value = json.loads(text)
except (ValueError, RecursionError):
    value = None
if isinstance(value, dict):
    start = time.perf_counter()
    check_value(value)
    spent = max(spent, time.perf_counter() - start)
document = None if checked.document is None else json.dumps(checked.document, ensure_ascii=False)
out = ValidateOutput(issues=[_issue(o) for o in checked.issues], issues_total=checked.total, document=document)
http = len(out.model_dump_json().encode())
wrapped = json.dumps(Wrapping.of(ValidateOutput).wrap(plain(out)), ensure_ascii=False).encode()
mcp = 2 * len(wrapped)  # structuredContent and the text block hold the same JSON
print(json.dumps({"spent": spent, "rss": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, "http": http,
                  "mcp": mcp, "listed": len(checked.issues), "total": checked.total}))
"""


def _base(**over: Any) -> dict[str, Any]:
    doc: dict[str, Any] = {
        "schemaVersion": 3,
        "id": "d",
        "title": "T",
        "layout": {"columns": 12},
        "widgets": [
            {
                "id": "w",
                "title": "W",
                "area": "1/1/2/2",
                "visualization": {"type": "kpi"},
                "steps": [{"id": "s", "kind": "sql", "sql": "SELECT 1"}],
            }
        ],
    }
    doc.update(over)
    return doc


def _compact(doc: object) -> str:
    return json.dumps(doc, separators=(",", ":"))


def _long_key_over_values() -> str:
    doc = _base()
    doc["k" * 64_000] = [0] * ((CAP - 66_000) // 2)
    return _compact(doc)


def _long_key_over_bad_tokens() -> str:
    doc = _base()
    doc["widgets"][0]["steps"] = [{"id": "s", "kind": "fn", "fn": "f", "args": {"k" * 64_000: "{{x}}" * 80_000}}]
    return _compact(doc)


def _title_of_bad_tokens() -> str:
    doc = _base()
    doc["widgets"][0]["title"] = "{{x}}" * ((CAP - 300) // 5)
    return _compact(doc)


def _long_title_and_its_tokens() -> str:
    doc = _base()
    doc["widgets"][0]["title"] = "T" * 100_000 + "".join(f"{{{{params.p{i}}}}}" for i in range(20_000))
    return _compact(doc)


def _long_step_id_and_bad_tokens() -> str:
    doc = _base()
    args = {"a": "".join(f"{{{{params.x{i}}}}}" for i in range(20_000))}
    doc["widgets"][0]["steps"] = [{"id": "a" * 100_000, "kind": "fn", "fn": "f", "args": args}]
    return _compact(doc)


def _long_title_overlapped_by_many() -> str:
    widgets = [{"id": "w", "title": "t" * 200_000, "area": "1/1/2/2", "output": "s", "visualization": {"type": "kpi"}}]
    widgets += [
        {"id": f"w{i}", "title": "t", "area": "1/1/2/2", "output": "s", "visualization": {"type": "kpi"}}
        for i in range(3_000)
    ]
    return _compact(_base(widgets=widgets, steps=[{"id": "s", "kind": "sql", "sql": "x"}]))


def _many_widgets() -> str:
    widgets = [
        {"id": f"w{i}", "title": "t", "area": f"{i + 1}/1/{i + 2}/2", "output": "s", "visualization": {"type": "kpi"}}
        for i in range(5_000)
    ]
    return _compact(_base(widgets=widgets))


def _many_unknown_keys() -> str:
    doc = _base()
    doc.update({f"titl{i:06d}": 0 for i in range(30_000)})
    return _compact(doc)


def _deep_lists_of_tokens() -> str:
    deep = json.loads("[" * 58 + '"{{x}}"' + "]" * 58)
    doc = _base()
    doc["widgets"][0]["steps"] = [{"id": "s", "kind": "fn", "fn": "f", "args": {"a": [deep] * 3_000}}]
    return _compact(doc)


def _deep_long_keys() -> str:
    doc = _base()
    node = doc
    for i in range(60):
        node[f"{i}" + "k" * 6_000] = {}
        node = node[f"{i}" + "k" * 6_000]
    node["v"] = [0] * 50_000
    return _compact(doc)


def _deep_places_of_distinct_issues() -> str:
    node: dict[str, Any] = {}
    args: dict[str, Any] = {"a": node}
    for i in range(55):
        node[f"{i}" + "k" * 100] = node = {}
    node["v"] = [f"{{{{params.p{i}}}}}" for i in range(2_000)]
    return _compact(
        _base(widgets=[{**_base()["widgets"][0], "steps": [{"id": "s", "kind": "fn", "fn": "f", "args": args}]}])
    )


def _numbers_past_the_depth() -> str:
    return '{"schemaVersion":3,"x":' + "[" * 990 + "0," * 200_000 + "0" + "]" * 990 + "}"


def _many_inputs() -> str:
    return _compact(_base(steps=[{"id": "a", "kind": "sql", "sql": "x", "inputs": ["nope"] * 50_000}]))


def _long_cycle() -> str:
    n = 7_000
    steps = [{"id": f"s{i}", "kind": "sql", "sql": "x", "inputs": [f"s{(i + 1) % n}"]} for i in range(n)]
    return _compact(_base(steps=steps))


def _dense_graph() -> str:
    steps = [{"id": f"s{i}", "kind": "sql", "sql": "x", "inputs": [f"s{j}" for j in range(i)]} for i in range(250)]
    return _compact(_base(steps=steps))


def _bad_steps() -> str:
    doc = _base()
    doc["steps"] = [{"id": "X", "kind": "sql", "sql": 1, "inputs": [1]} for _ in range(8_000)]
    return _compact(doc)


def _escaped_long_key() -> str:
    return '{"schemaVersion":3,"' + "\\u0041" * 80_000 + '":1}'


SHAPES: dict[str, Callable[[], str]] = {
    "a long key over many values (RT-H1, V2-F2)": _long_key_over_values,
    "a long key over bad tokens (RT-H1)": _long_key_over_bad_tokens,
    "a title of bad tokens (RT-H2)": _title_of_bad_tokens,
    "a long title and its tokens (V2-F3)": _long_title_and_its_tokens,
    "a long step id and bad tokens (RT-H2)": _long_step_id_and_bad_tokens,
    "a long title overlapped by many (RT-H2)": _long_title_overlapped_by_many,
    "many widgets (V1-F2)": _many_widgets,
    "many unknown keys (RT)": _many_unknown_keys,
    "deep lists of tokens (RT)": _deep_lists_of_tokens,
    "deep long keys (RT-H1)": _deep_long_keys,
    "deep places of distinct issues (RT-H2)": _deep_places_of_distinct_issues,
    "numbers past the depth (RT-H1)": _numbers_past_the_depth,
    "many inputs (RT)": _many_inputs,
    "a long cycle (V1-F3)": _long_cycle,
    "a dense graph (RT)": _dense_graph,
    "bad steps (RT)": _bad_steps,
    "an escaped long key (RT)": _escaped_long_key,
}


def _run(text: str, limit: float) -> dict[str, float]:
    done = subprocess.run(  # noqa: S603 - this interpreter and a fixed script
        [sys.executable, "-c", CHILD],
        input=text,
        capture_output=True,
        text=True,
        timeout=limit,
        check=True,
        cwd=BACKEND,
    )
    answer: dict[str, float] = json.loads(done.stdout)
    return answer


@cache
def _plain() -> dict[str, float]:
    return _run(_compact(_base(description="x" * CAP)), 600)


@pytest.mark.parametrize("build", list(SHAPES.values()), ids=list(SHAPES))
def test_RT_H1_H2_one_call_costs_about_what_a_plain_recipe_of_its_size_does(build: Callable[[], str]) -> None:
    text = build()
    size = len(text.encode())
    assert size <= MAX_RECIPE_BYTES
    plain = _plain()
    got = _run(text, 600)  # a hang is stopped here; the bound below is relative
    assert got["http"] <= 4 * size + 4 * MAX_ISSUE_BYTES, got
    assert got["mcp"] <= 4 * (4 * size + 4 * MAX_ISSUE_BYTES), got
    assert got["rss"] <= 4 * plain["rss"], (got, plain)
    assert got["spent"] <= 100 * max(plain["spent"], 0.01), (got, plain)
