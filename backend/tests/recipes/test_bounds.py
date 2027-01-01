"""What one `dashboards.validate` call may cost, whatever the recipe (S2500 fix rounds 2 and 3; the owner, 2026-12-26:
"Fix at the root (Rec.)", then "Count limits (Rec.)", for the security red team's RT-H1, RT-H2, RT2-H1 and RT2-H2 and
the verifier's V2-F2, V2-F3, V3-F1 and V3-F2).

Spec: B-core B.1's count limits and B.3's "Bounded answers" (at most 1,000 issues and 256 KiB of them as written,
`issues_total`, each echoed text cut) and the owner's answers: "the depth check runs first, line/column is computed only
for the ≤1,000 listed issues (no pointer per value), every echoed text (widget, step, path, other) is cut to a short
length, repeated identical issues collapse to one, and the answer has a byte budget too"; "A recipe over a limit is
refused before the shape check, with one issue naming the count. … Also: the code registry as a lookup table, each
widget's scope looked up instead of copied, and the byte budget counting bytes written (RT2-M1). test_bounds gets a
realistic baseline and these shapes."

Every hostile shape of the repro sets (the red team's two runs and the verifier's rounds 2 and 3), sized near the recipe
cap, runs in a child process of its own and is held to the cost of **a plain recipe of about the same size whose parse
has the same structure** (a step's spec holding a flat list of numbers: one small value per two bytes, as the hostile
shapes have; red team run 2's `plain_ints_shallow`; no recipe of that shape is valid since S2522 counted a `ledger`
spec, the last part that was open, so it is the cost of its parse and of one `TOO_MANY`: 0.9 times the Python memory it
held before), never to a fixed time:
- **the answer** over HTTP is at most 4 times the recipe's bytes plus 4 times the issues' byte budget, and as the MCP
  server writes it (the wrapped data and its JSON text) at most 4 times that HTTP bound. B.3's "about three times the
  HTTP one" is not asserted: a recipe text of quotes is sent at 2.97 times its HTTP answer (each quote written two bytes
  over HTTP, two plus four over MCP), so 3 times leaves no margin (S2500 landing, verifier round 4);
- **the peak memory** of the child is at most 4 times the plain recipe's child's, and the Python memory the calls hold
  at their peak (`tracemalloc`, the same under any load) at most 3 times the plain recipe's (S2500 fix round 3:
  measured at most 1.6 times for one call and 2.1 for four, a list of empty lists, whose parse alone makes an object per
  value; at the base d7e0ea30 the shapes of RT2-H1, RT2-H2 and V3-F1 held 3.6 to 11 times);
- **the time** is at most 100 times the plain recipe's (a hang detector; the scans alone are held to 20 times by
  `test_parse.py`'s V1-F1 test).
Four calls at once in one process (the server's worker threads) are held to four plain calls at once. Stage 6
prepares SQL in a child process of its own (S2504 fix round 1): the largest such child's peak memory is held to 4 times
the plain recipe's process too, and its time is the call's.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from functools import cache
from typing import Any

import pytest

from tests.recipes.support import run_child
from tests.windows_pending import NO_RUSAGE_RECIPE

pytestmark = pytest.mark.cap("CAP-DASH-VALIDATION")

MAX_RECIPE_BYTES = 512 * 1024
MAX_ISSUE_BYTES = 256 * 1024
"""B.3's numbers, written out (never read from the code; S2500 V3-F6)."""
CAP = MAX_RECIPE_BYTES - 4000

CHILD = """
import json, resource, sys, threading, time, tracemalloc
from app.mcp.encoding import Wrapping, _json, json_pieces
from app.ops.encoding import plain
from app.recipes.operations import ValidateOutput, issue_out
from app.recipes.usecases.check import check_text, check_value
calls = int(sys.argv[1])
text = sys.stdin.buffer.read().decode("utf-8")  # as `run_child` sends it
try:
    value = json.loads(text)
except (ValueError, RecursionError):
    value = None
spent = 0.0
checked = None
def one():
    global checked
    got = check_text(text)
    if isinstance(value, dict):
        check_value(value)
    checked = got
tracemalloc.start()
start = time.perf_counter()
threads = [threading.Thread(target=one) for _ in range(calls)]
for t in threads:
    t.start()
for t in threads:
    t.join()
spent = time.perf_counter() - start
traced = tracemalloc.get_traced_memory()[1]
tracemalloc.stop()
document = None if checked.document is None else json.dumps(checked.document, ensure_ascii=False)
out = ValidateOutput(issues=[issue_out(o) for o in checked.issues], issues_total=checked.total, document=document)
http = len(out.model_dump_json().encode())
structured = _json(plain(out), Wrapping.of(ValidateOutput).plan)
mcp = len(structured) + len(json_pieces(structured.decode()))  # structuredContent and its text block
rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
children = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss  # stage 6's own process (S2504 fix round 1)
print(json.dumps({"spent": spent, "rss": rss, "children": children, "traced": traced, "http": http, "mcp": mcp,
                  "listed": len(checked.issues), "total": checked.total}))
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
    return json.dumps(doc, separators=(",", ":"), ensure_ascii=False)


def _fn_args(args: object) -> str:
    """A recipe whose one step holds `args` in a `ledger` spec (counted and closed as an `fn`'s `args` are, S2522)."""
    return _compact(
        _base(widgets=[{**_base()["widgets"][0], "steps": [{"id": "s", "kind": "ledger", "ledger": args}]}])
    )


HEAD = '{"schemaVersion":3,"id":"d","title":"T","layout":{"columns":12},'
WIDGET = '{"id":"w","title":"W","area":"1/1/2/2","visualization":{"type":"kpi"}'


# -- the plain recipe --------------------------------------------------------------------------------------------------


def _plain_ints() -> str:
    """A step's spec holding a flat list of zeros, near the cap: read, then refused by its one count."""
    return _fn_args({"a": [0] * (CAP // 2)})


def _limits_filled_with_ledger_specs() -> str:
    """S2522: every spec names 200 measures and dimensions the catalog lacks, each looked for among its names."""
    spec = {"measure": [f"flo{i}" for i in range(200)], "by": [f"accoun{i}" for i in range(200)]}
    one = {"kind": "ledger", "ledger": spec}
    size = len(_compact(one)) + 20
    steps = [{"id": f"l{i}", **one} for i in range(min(200, (CAP - 400) // size))]
    return _compact(_base(steps=steps))


# -- round 2's shapes --------------------------------------------------------------------------------------------------


def _long_key_over_values() -> str:
    doc = _base()
    doc["k" * 64_000] = [0] * ((CAP - 66_000) // 2)
    return _compact(doc)


def _long_key_over_bad_tokens() -> str:
    doc = _base()
    doc["widgets"][0]["steps"] = [{"id": "s", "kind": "ledger", "ledger": {"k" * 64_000: "{{x}}" * 80_000}}]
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
    doc["widgets"][0]["steps"] = [{"id": "a" * 100_000, "kind": "ledger", "ledger": args}]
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
    return _fn_args({"a": [deep] * 3_000})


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
    return _fn_args(args)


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


# -- round 3's shapes: the verifier's (V3-F1, V3-F2, V3-F3, V3-F4) -----------------------------------------------------


def _deep_path(levels: int = 56) -> tuple[dict[str, Any], dict[str, Any]]:
    node: dict[str, Any] = {}
    args: dict[str, Any] = {"a": node}
    for i in range(levels):
        key = f"{i:02d}" + "k" * 63
        node[key] = {}
        node = node[key]
    return args, node


def _deep_path_many_tokens() -> str:
    args, node = _deep_path()
    node["v"] = "{{x}}" * ((CAP - len(_fn_args(args)) - 100) // 5)
    return _fn_args(args)


def _deep_path_many_distinct_unknown_params() -> str:
    args, node = _deep_path()
    size = len(_fn_args(args))
    tokens: list[str] = []
    while size < CAP - 200:
        tokens.append(f"{{{{params.p{len(tokens)}}}}}")
        size += len(tokens[-1])
    node["v"] = "".join(tokens)
    return _fn_args(args)


def _deep_path_strings_of_50_distinct_tokens() -> str:
    """Within the tokens limit: many texts near the depth limit, each with 50 distinct unknown parameters."""
    args, node = _deep_path(54)
    one = "".join(f"{{{{params.p{i}}}}}" for i in range(50))
    node["v"] = [one] * ((CAP - len(_fn_args(args))) // (len(one) + 3))
    return _fn_args(args)


def _deep_list_of_zeros() -> str:
    return HEAD + '"widgets":[],"x":' + "[" * 61 + "0," * ((CAP - 400) // 2) + "0" + "]" * 61 + "}"


def _deep_list_of_strings_in_args() -> str:
    inner = "[" * 55 + ",".join(['""'] * ((CAP - 1000) // 3)) + "]" * 55
    return _fn_args({"a": 0}).replace('"args":{"a":0}', '"args":{"a":' + inner + "}")


def _many_long_unknown_keys_same_prefix() -> str:
    doc = _base()
    doc.update({"z" * 70 + f"{i:07d}": 0 for i in range((CAP - 500) // 84)})
    return _compact(doc)


def _wide_many_widgets_each_many_tokens() -> str:
    widgets: list[dict[str, Any]] = []
    size = 0
    while size < CAP - 2000:
        w = {
            "id": f"w{len(widgets)}",
            "title": f"{{{{params.q{len(widgets)}}}}}" * 20,
            "area": "1/1/2/2",
            "output": "s",
            "visualization": {"type": "kpi"},
        }
        size += len(_compact(w)) + 1
        widgets.append(w)
    return _compact(_base(widgets=widgets, steps=[{"id": "s", "kind": "sql", "sql": "x"}]))


def _many_cycles() -> str:
    steps: list[dict[str, Any]] = []
    while len(_compact(steps)) < CAP - 1000 and len(steps) < 20_000:
        steps.append({"id": f"a{len(steps)}", "kind": "sql", "sql": "x", "inputs": [f"a{len(steps)}"]})
    return _compact(_base(steps=steps))


def _control_chars_unknown_keys() -> str:
    doc = _base()
    doc.update({("\u0001" * 120) + f"{i:06d}": 0 for i in range((CAP - 500) // (6 * 130 + 4))})
    return json.dumps(doc, separators=(",", ":"))


def _emoji_unknown_keys() -> str:
    doc = _base()
    doc.update({("\U0001f600" * 120) + f"{i:06d}": 0 for i in range((CAP - 500) // (4 * 126 + 4))})
    return _compact(doc)


# -- round 3's shapes: the red team's second run (RT2-H1, RT2-H2, RT2-M1, RT2-L1) --------------------------------------


def _scope_widgets_x(key: str, unit: str, share: float = 0.5) -> str:
    budget = CAP - 300
    items: list[str] = []
    used = 0
    while used < budget * (1 - share):
        items.append(unit % format(len(items), "x"))
        used += len(items[-1]) + 1
    widgets = ",".join(["{}"] * (int(budget * share) // 3))
    return HEAD + f'"{key}":[' + ",".join(items) + '],"widgets":[' + widgets + "]}"


def _scope_widgets_x_shared_steps() -> str:
    return _scope_widgets_x("steps", '{"id":"%s"}')


def _scope_widgets_x_params() -> str:
    return _scope_widgets_x("params", '{"name":"%s"}')


def _widgets_empty_objects() -> str:
    return HEAD + '"widgets":[' + "{}," * ((CAP - 200) // 3) + "{}]}"


def _widgets_zeros() -> str:
    return HEAD + '"widgets":[' + "0," * ((CAP - 200) // 2) + "0]}"


def _steps_empty_objects() -> str:
    return HEAD + '"widgets":[' + WIDGET + ',"output":"s"}],"steps":[' + "{}," * ((CAP - 300) // 3) + "{}]}"


def _params_empty_objects() -> str:
    steps = '"steps":[{"id":"s","kind":"sql","sql":"x"}]}'
    return HEAD + '"widgets":[' + WIDGET + "," + steps + '],"params":[' + "{}," * ((CAP - 300) // 3) + "{}]}"


def _widget_params_empty_objects() -> str:
    steps = '"steps":[{"id":"s","kind":"sql","sql":"x"}]'
    return HEAD + '"widgets":[' + WIDGET + "," + steps + ',"params":[' + "{}," * ((CAP - 300) // 3) + "{}]}]}"


def _deep_flat_ints() -> str:
    widgets = '"widgets":[' + WIDGET + ',"output":"s"}],"steps":[{"id":"s","kind":"sql","sql":"x"}],"x":'
    return HEAD + widgets + "[" * 61 + "0," * ((CAP - 200) // 2) + "0" + "]" * 61 + "}"


def _deep_flat_ints_in_viz() -> str:
    head = HEAD + '"steps":[{"id":"s","kind":"sql","sql":"x"}],"widgets":[{"id":"w","title":"W","area":"1/1/2/2",'
    return (
        head
        + '"output":"s","visualization":{"type":"kpi","x":'
        + "[" * 58
        + "0," * ((CAP - 300) // 2)
        + "0"
        + "]" * 58
        + "}}]}"
    )


def _deep_flat_strings_in_args() -> str:
    head = HEAD + '"widgets":[' + WIDGET + ',"steps":[{"id":"s","kind":"ledger","ledger":{"a":'
    return head + "[" * 56 + '"a",' * ((CAP - 300) // 4) + '"a"' + "]" * 56 + "}}]}]}"


def _deep_flat_empty_lists() -> str:
    head = HEAD + '"steps":[{"id":"s","kind":"sql","sql":"x"}],"widgets":[{"id":"w","title":"W","area":"1/1/2/2",'
    return (
        head
        + '"output":"s","visualization":{"type":"kpi","x":'
        + "[" * 57
        + "[]," * ((CAP - 300) // 3)
        + "[]"
        + "]" * 57
        + "}}]}"
    )


def _ctrl_echo_small_recipe() -> str:
    """A small recipe (about 10 KB) whose many issues each echo a widget title and a step id of control characters."""
    doc = _base()
    doc["widgets"][0]["title"] = "\u0001" * 120
    doc["widgets"][0]["steps"] = [{"id": "\u0001" * 120, "kind": "sql", "sql": "x", "inputs": [""] * 3000}]
    return json.dumps(doc, separators=(",", ":"))


def _ctrl_echo_within_the_limits() -> str:
    """As above within the count limits: 50 steps of 50 empty inputs, each issue echoing a widget title and a step id
    of 120 control characters (a step id is cut to 120 characters, each written as six bytes)."""
    doc = _base()
    doc["widgets"][0]["title"] = "\u0001" * 120
    doc["widgets"][0]["steps"] = [
        {"id": "\u0001" * 118 + f"{j:02d}", "kind": "sql", "sql": "x", "inputs": [""] * 50} for j in range(50)
    ]
    return json.dumps(doc, separators=(",", ":"))


def _max_answer_bytes() -> str:
    """Stage 3's issues only (so the document is echoed too), each echoing a title of control characters, and a
    visualization text of quotes filling the rest of the cap."""
    doc = _base(steps=[{"id": "s", "kind": "sql", "sql": "x"}])
    doc["widgets"][0]["title"] = "\u0001" * 120
    doc["widgets"][0]["steps"][0]["inputs"] = ["x"] * 50
    rest = CAP - len(json.dumps(doc, separators=(",", ":")).encode()) - 20
    doc["widgets"][0]["visualization"]["q"] = '"' * (rest // 2)
    return json.dumps(doc, separators=(",", ":"))


# -- round 3's shapes: the densest recipes within the count limits -----------------------------------------------------


def _limits_filled_with_bad_inputs() -> str:
    """200 widgets of 50 steps, each step with 50 inputs that are not text: stage 2's densest errors, up to the cap."""
    step = '{"id":"s%d","kind":"sql","sql":"x","inputs":[' + ",".join(["0"] * 50) + "]}"
    widgets: list[str] = []
    size = len(HEAD) + 20
    while size < CAP - 4000 and len(widgets) < 200:
        steps = ",".join(step % j for j in range(50))
        one = WIDGET.replace('"id":"w"', f'"id":"w{len(widgets)}"') + ',"steps":[' + steps + "]}"
        if size + len(one) > CAP:
            break
        widgets.append(one)
        size += len(one) + 1
    return HEAD + '"widgets":[' + ",".join(widgets) + "]}"


def _limits_filled_with_unknown_keys() -> str:
    """Every widget and step at 100 keys, the extra ones unknown, up to the cap."""
    extra = ",".join(f'"x{i}":0' for i in range(94))
    mine = ",".join(f'"x{i}":0' for i in range(90))
    step = '{"id":"s%d","kind":"sql","sql":"x",' + extra + "}"
    widgets: list[str] = []
    size = len(HEAD) + 20
    while len(widgets) < 200:
        steps = ",".join(step % j for j in range(50))
        one = WIDGET.replace('"id":"w"', f'"id":"w{len(widgets)}"') + ',"steps":[' + steps + "]," + mine + "}"
        if size + len(one) > CAP:
            break
        widgets.append(one)
        size += len(one) + 1
    return HEAD + '"widgets":[' + ",".join(widgets) + "]}"


def _limits_filled_with_options() -> str:
    """100 parameters of 200 empty options each (two missing keys an option), up to the cap."""
    param = '{"name":"p%d","type":"select","options":[' + ",".join(["{}"] * 200) + "]}"
    params: list[str] = []
    while len(params) < 100 and (len(params) + 1) * (len(param) + 1) < CAP - 400:
        params.append(param % len(params))
    steps = '"steps":[{"id":"s","kind":"sql","sql":"x"}]}'
    return HEAD + '"widgets":[' + WIDGET + "," + steps + '],"params":[' + ",".join(params) + "]}"


def _widget_params_of_empty_options() -> str:
    """Widgets of 100 parameters of 200 empty options each (two missing keys an option), up to the cap (S2500 verifier
    round 4, V4-F2: the densest shape it found within the limits)."""
    param = '{"name":"p%d","type":"select","options":[' + ",".join(["{}"] * 200) + "]}"
    widgets: list[str] = []
    size = len(HEAD) + 40
    while len(widgets) < 200:
        params: list[str] = []
        while len(params) < 100 and size + len(param) + 200 < CAP:
            params.append(param % len(params))
            size += len(params[-1]) + 1
        if not params:
            break
        head = WIDGET.replace('"id":"w"', f'"id":"w{len(widgets)}"')
        one = head + ',"output":"s","params":[' + ",".join(params) + "]}"
        widgets.append(one)
        size += 80
    return HEAD + '"steps":[{"id":"s","kind":"sql","sql":"x"}],"widgets":[' + ",".join(widgets) + "]}"


def _wide_args_of_unknown_tokens() -> str:
    """One `fn` step's `args` of 32,000 keys, each a text naming a parameter that does not exist: 32,000 issues placed
    in one wide object, whose keys' order is found once for it, never once per issue (S2500 verifier round 4, V4-F1:
    an index rebuilt per issue took 34 s against 0.16 s)."""
    return _fn_args({f"k{i:x}": "{{x}}" for i in range(32_000)})


def _a_cycle_of_200_shared_steps_of_50_inputs() -> str:
    steps = [
        {"id": f"s{i}", "kind": "sql", "sql": "x", "inputs": [f"s{(i + k + 1) % 200}" for k in range(50)]}
        for i in range(200)
    ]
    widgets = [
        {"id": f"w{i}", "title": "{{params.p}}", "area": "1/1/2/2", "output": "s0", "visualization": {"type": "kpi"}}
        for i in range(200)
    ]
    params = [{"name": f"p{i}" if i else "p", "type": "number"} for i in range(100)]
    return _compact(_base(steps=steps, widgets=widgets, params=params))


def _sql_steps(sql: str, inputs: list[str] | None = None) -> str:
    """The count limits filled with `sql` steps of one statement: 200 shared steps and 50 steps in each widget, as many
    widgets as fit under the cap (S2504: stage 6 prepares each)."""
    extra = {} if inputs is None else {"inputs": inputs}
    shared = [{"id": f"s{i}", "kind": "sql", "sql": sql, **extra} for i in range(200)]
    widget = {"id": "w", "title": "W", "area": "1/1/2/2", "visualization": {"type": "kpi"}}
    widgets: list[dict[str, Any]] = []
    while len(widgets) < 200:
        steps = [{"id": f"t{j}", "kind": "sql", "sql": sql, **extra} for j in range(50)]
        trial = [*widgets, {**widget, "id": f"w{len(widgets)}", "steps": steps}]
        if len(_compact(_base(steps=shared, widgets=trial)).encode()) > CAP:
            break
        widgets = trial
    return _compact(_base(steps=shared, widgets=widgets or [_base()["widgets"][0]]))


def _sql_many_statements() -> str:
    return _sql_steps("SELECT 1")


def _sql_many_mistakes() -> str:
    return _sql_steps("x")


def _sql_many_step_reads() -> str:
    return _sql_steps("SELECT * FROM steps.t0", ["t0"])


def _sql_statements_of_many_parameters() -> str:
    """Five statements at the runner's length limit, each binding as many parameters as fit (each bound as NULL)."""
    sql = "SELECT " + ",".join(f":p{i}" for i in range(11_000))
    steps = [{"id": f"s{i}", "kind": "sql", "sql": sql[:100_000].rsplit(",", 1)[0]} for i in range(5)]
    return _compact(_base(steps=steps))


def _sql_wide_joins_of_views() -> str:
    """Statements joining the widest view 64 times (SQLite's most tables in a join), as many as fit."""
    sql = "SELECT 1 FROM " + ",".join(f"r_postings a{i}" for i in range(64))  # noqa: S608 (a test's text)
    return _sql_steps(sql)


def _sql_wide_joins_with_conditions() -> str:
    """The same with a condition between each two: SQLite's planner weighs the whole join, and nothing stops it midway
    (S2512: a statement is prepared whole)."""
    where = " AND ".join(f"a{i}.year=a{i + 1}.year" for i in range(63))
    sql = "SELECT 1 FROM " + ",".join(f"r_postings a{i}" for i in range(64)) + " WHERE " + where  # noqa: S608 (a test's text)
    return _sql_steps(sql)


def _sql_costly_to_prepare_behind_a_where() -> str:
    """BL-2519: the scalar chain after a part SQLite plans first, where the check once stopped and passed it."""
    chain = _cte_chain(24, "(SELECT (SELECT x FROM a{p})+(SELECT x FROM a{p}) x)")
    return _sql_steps(f"SELECT 1 FROM postings WHERE year=1 UNION ALL SELECT 1 FROM ({chain})")  # noqa: S608 (a test's text)


def _sql_long_mistakes() -> str:
    """Statements whose mistake SQLite names with a long name: each echo is cut."""
    sql = "SELECT * FROM " + "x" * 2_000
    return _sql_steps(sql)


def _cte_chain(n: int, body: str) -> str:
    """A chain of CTEs each reading the one before it twice (`body` with `{p}` for it), which SQLite inlines
    exponentially while it prepares: under 1,500 bytes (S2504 fix round 1)."""
    parts = ["a0 AS NOT MATERIALIZED (SELECT 1 x)"]
    parts += [f"a{i} AS NOT MATERIALIZED " + body.format(p=i - 1) for i in range(1, n)]
    return "WITH " + ",".join(parts) + f" SELECT * FROM a{n - 1}"  # noqa: S608 (a test's text, never run)


def _sql_costly_to_prepare_over_a_view() -> str:
    """The verifier's F1: a UNION ALL chain over the widest view, 13 deep, in every SQL step the limits allow (at the
    base, over 10 minutes)."""

    def src(i: int) -> str:
        return "r_postings" if i == 0 else f"c{i - 1}"

    body = ",".join(f"c{i} AS(SELECT*FROM {src(i)} UNION ALL SELECT*FROM {src(i)})" for i in range(13))
    return _sql_steps(f"WITH {body} SELECT*FROM c12")


def _sql_costly_to_prepare_cross() -> str:
    """The red team's RT-M1: a cross join of the step before, 20 deep (at the base 98 s, 338 times a plain recipe)."""
    return _sql_steps(_cte_chain(20, "(SELECT q.x FROM a{p} q, a{p} r)"))


def _sql_costly_to_prepare_scalar() -> str:
    """The red team's RT-M2: scalar reads of the step before, 24 deep (at the base 43 s and all of SQLite's 256 MiB
    heap in the main process)."""
    return _sql_steps(_cte_chain(24, "(SELECT (SELECT x FROM a{p})+(SELECT x FROM a{p}) x)"))


def _sql_costly_to_prepare_under_the_heap() -> str:
    """The verifier's round 2: a cross join chain 14 deep, which prepares under the child's 16 MiB heap to SQLite's own
    mistake ("too many FROM clause terms") in about 0.12 s, in every SQL step the limits allow: the time bound, not the
    heap, holds it."""
    return _sql_steps(_cte_chain(14, "(SELECT q.x FROM a{p} q, a{p} r)"))


def _bql_unterminated_comments() -> str:
    """A BQL text of an unterminated comment over many lines, at the cap (its pattern is linear)."""
    steps = [{"id": "s", "kind": "bql", "bql": "/*" + "\n" * ((CAP - 400) // 2)}]
    return _compact(_base(steps=steps))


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
    "a deep path and many tokens (V3-F1)": _deep_path_many_tokens,
    "a deep path and many distinct parameters (V3-F1)": _deep_path_many_distinct_unknown_params,
    "a deep path and texts of 50 distinct parameters (V3-F1)": _deep_path_strings_of_50_distinct_tokens,
    "a deep list of zeros (V3-F2)": _deep_list_of_zeros,
    "a deep list of strings in args (V3-F2)": _deep_list_of_strings_in_args,
    "long unknown keys of one prefix (V3-F3)": _many_long_unknown_keys_same_prefix,
    "many widgets of many tokens (V3)": _wide_many_widgets_each_many_tokens,
    "many cycles (V3)": _many_cycles,
    "unknown keys of control characters (V3-F4)": _control_chars_unknown_keys,
    "unknown keys of emoji (V3-F4)": _emoji_unknown_keys,
    "widgets times shared steps (RT2-H1)": _scope_widgets_x_shared_steps,
    "widgets times parameters (RT2-H1)": _scope_widgets_x_params,
    "empty widgets (RT2-H2)": _widgets_empty_objects,
    "widgets of zeros (RT2-H2)": _widgets_zeros,
    "empty steps (RT2-H2)": _steps_empty_objects,
    "empty parameters (RT2-H2)": _params_empty_objects,
    "empty widget parameters (RT2-H2)": _widget_params_empty_objects,
    "a deep flat list of numbers (RT2-L1)": _deep_flat_ints,
    "a deep flat list in a visualization (RT2-L1)": _deep_flat_ints_in_viz,
    "a deep flat list of strings in args (RT2-L1)": _deep_flat_strings_in_args,
    "a deep flat list of empty lists (RT2-L1)": _deep_flat_empty_lists,
    "a small recipe echoing control characters (RT2-M1)": _ctrl_echo_small_recipe,
    "a small recipe echoing control characters, within the limits (RT2-M1)": _ctrl_echo_within_the_limits,
    "the largest answer (RT2-M1)": _max_answer_bytes,
    "the limits filled with bad inputs": _limits_filled_with_bad_inputs,
    "the limits filled with unknown keys": _limits_filled_with_unknown_keys,
    "the limits filled with empty options": _limits_filled_with_options,
    "a cycle of 200 shared steps under 200 widgets": _a_cycle_of_200_shared_steps_of_50_inputs,
    "widget parameters of empty options (V4-F2)": _widget_params_of_empty_options,
    "the limits filled with ledger specs of unknown names (S2522)": _limits_filled_with_ledger_specs,
    "a wide args object of unknown tokens (V4-F1)": _wide_args_of_unknown_tokens,
    "the limits filled with SQL statements (S2504)": _sql_many_statements,
    "the limits filled with SQL mistakes (S2504)": _sql_many_mistakes,
    "the limits filled with SQL over steps (S2504)": _sql_many_step_reads,
    "SQL statements of many parameters (S2504)": _sql_statements_of_many_parameters,
    "SQL joining the widest view 64 times (S2504)": _sql_wide_joins_of_views,
    "SQL joining the widest view 64 times with conditions (S2512)": _sql_wide_joins_with_conditions,
    "SQL costly to prepare behind a WHERE (S2512)": _sql_costly_to_prepare_behind_a_where,
    "SQL mistakes naming long names (S2504)": _sql_long_mistakes,
    "a BQL text of an unterminated comment (S2504)": _bql_unterminated_comments,
    "SQL costly to prepare over a view (S2504 V1-F1)": _sql_costly_to_prepare_over_a_view,
    "SQL costly to prepare, a cross join chain (S2504 RT-M1)": _sql_costly_to_prepare_cross,
    "SQL costly to prepare, a scalar chain (S2504 RT-M2)": _sql_costly_to_prepare_scalar,
    "SQL costly to prepare under the child's heap (S2504 V2)": _sql_costly_to_prepare_under_the_heap,
}


def _run(text: str, limit: float, calls: int = 1) -> dict[str, float]:
    if sys.platform == "win32":
        pytest.skip(NO_RUSAGE_RECIPE)
    answer: dict[str, float] = json.loads(run_child(CHILD, text, str(calls), timeout=limit))
    return answer


@cache
def _plain(calls: int = 1) -> dict[str, float]:
    return _run(_plain_ints(), 600, calls)


def _within(got: dict[str, float], plain: dict[str, float], size: int) -> None:
    assert got["http"] <= 4 * size + 4 * MAX_ISSUE_BYTES, got
    assert got["mcp"] <= 4 * (4 * size + 4 * MAX_ISSUE_BYTES), got
    assert got["rss"] <= 4 * plain["rss"], (got, plain)
    assert got["children"] <= 4 * plain["rss"], (got, plain)  # the largest child: stage 6's prepare (S2504)
    assert got["traced"] <= 3 * plain["traced"], (got, plain)
    assert got["spent"] <= 100 * max(plain["spent"], 0.01), (got, plain)


@pytest.mark.parametrize("build", list(SHAPES.values()), ids=list(SHAPES))
def test_one_call_costs_about_what_a_plain_recipe_of_its_size_does(build: Callable[[], str]) -> None:
    text = build()
    size = len(text.encode())
    assert size <= MAX_RECIPE_BYTES
    _within(_run(text, 600), _plain(), size)  # a hang is stopped at 600 s; the bounds are relative


def test_the_plain_recipe_is_refused_by_one_count() -> None:
    assert _plain()["total"] == 1


@pytest.mark.parametrize(
    "build",
    [_limits_filled_with_bad_inputs, _deep_path_strings_of_50_distinct_tokens, _sql_costly_to_prepare_scalar],
    ids=[
        "the limits filled with bad inputs",
        "a deep path and texts of 50 distinct parameters",
        "SQL costly to prepare, a scalar chain (S2504 RT-M2)",
    ],
)
def test_four_calls_at_once_cost_about_what_four_plain_calls_do(build: Callable[[], str]) -> None:
    text = build()
    _within(_run(text, 600, calls=4), _plain(4), len(text.encode()))
