"""One backend error model (L1-05; EP-13; ARCHITECTURE.md §6.2, §6.3; S0103).

@regression-guard (S0103: `next` meets these rules since S0046; this pins them). The edge's mapping (a well-formed
`DomainError` to its registry status, a malformed one, any other exception and a framework refusal to `INTERNAL` or
`ROUTE_NOT_FOUND`) is tested through the API in `tests/api/test_envelope.py`; the import contract `http-at-the-edge`
keeps every HTTP framework out of the modules below `app.api`. This file holds the two rules of EP-13 an import
contract cannot see, each default-deny with its reviewed sites:

1. **No swallowing** (§6.3). Every handler that catches everything (`except:`, `except Exception`, `except
   BaseException`, alone or in a tuple) is at a reviewed place (`CATCH_ALL`), counted per function. A handler that
   ends with a bare `raise` of what it caught (clean up, then re-raise) is counted apart, as `reraise`.
2. **No string matching on messages** (§6.2). The text of an exception (`str(e)`, `repr(e)`, `format(e)`, an
   f-string of it, `e.args`), where `e` is a name bound by an `except` clause or a parameter annotated as an
   exception, is never compared, searched or matched (`==`, `!=`, `in`, `startswith`, `find`, `re.*`, a `match`
   subject), directly or through a local bound to it. Putting the text into a value (a refusal's detail shown to the
   user) is not matching. The reviewed sites are `TEXT_MATCH`.
"""

from __future__ import annotations

import ast
from collections import Counter
from dataclasses import dataclass

import pytest

from tests.architecture.loop_calls import SRC, module_name

LOSES_A_LINE = "a log line that raises loses that line, never a decision (S0041)"

CATCH_ALL: dict[tuple[str, str, str], tuple[int, str]] = {
    ("app.mcp.server", "McpServer._run", "swallow"): (
        1,
        "the MCP edge (S0232; §6.3 as the API edge): a bug in a tool call is logged as `api.internal_error` and "
        "answered INTERNAL as a tool error (re-raised in the tests' strict apps)",
    ),
    ("app.workspaces.applies", "WorkspaceApplies._work.work", "swallow"): (
        1,
        "the apply's pending record (S0238): a bug while building or writing it is logged `trail.not_written` and "
        "the apply refused TRAIL_UNAVAILABLE before the save, so nothing is saved without its record and the change "
        "never stays `queued`",
    ),
    ("app.workspaces.applies", "WorkspaceApplies._work.work", "reraise"): (
        1,
        "the apply's save (S0238): any exception after the pending record records the change `unknown` (never a "
        "guess, INV-22), then is re-raised for the scheduler's own rule",
    ),
    ("app.workspaces.settling", "TrailSettler.__call__", "swallow"): (
        1,
        "the open's settling of the trail (S0259): a bug is logged `trail.not_settled {internal}` and settles nothing "
        "more, so what it did not write stays `unknown` (never a guess, INV-22) and the open goes on",
    ),
    ("app.recipes.usecases.contained", "Contained.run", "swallow"): (
        1,
        'the boundary around one card, step, parameter or file of the dashboards (S2524; the owner: "one broke '
        'dashboard or widget should never take down the rest"): logged each time as `recipes.part_failed`, that part '
        "answers an error naming no cause, and the others go on; `EndsAll` (told to stop, no mirror) passes through "
        "(test_contained.py, test_contained_named.py)",
    ),
    ("app.importing.rules.store", "_load", "swallow"): (
        1,
        "the YAML loader on one rule file of the workspace (S1509, BL-1500): ruamel.yaml raises many kinds on a "
        "damaged or hostile file (a scanner, parser, composer or constructor error, a duplicate key, a codec error), "
        "so any exception makes that file unusable, its reason quoting nothing of it (the loader's message quotes "
        "the file); only the loader runs inside the `try` (test_rule_store.py)",
    ),
    ("app.importing.adapters.old_xls", "_step", "swallow"): (
        1,
        "one call into xlrd on an old XLS's records (S0332, BL-0512): xlrd raises anything on a damaged or hostile "
        "file (an assertion, an index, a struct or codec error), so any exception but MemoryError refuses the file as "
        "damaged; only xlrd runs inside (a lambda per call), so a bug of Finzytrack's own is never taken for the "
        "file's (test_old_xls.py::test_a_fault_in_finzytracks_own_code_is_never_taken_for_the_files)",
    ),
    ("app.api.errors", "Edge.__call__", "swallow"): (
        1,
        "the API edge (§6.3): any exception logged with the request id and answered INTERNAL (re-raised when the "
        "answer had started)",
    ),
    ("app.api.errors", "Edge.__call__", "reraise"): (
        1,
        "the API edge (§6.3): a failed container factory answered INTERNAL, then re-raised for the server's log",
    ),
    ("app.boot.sequence", "Boot._end", "swallow"): (
        1,
        "the boot thread's open (S0184): logged, the open failed INTERNAL with nothing recorded, so the boot never "
        "stays OPENING",
    ),
    ("app.boot.sequence", "safe_probe", "swallow"): (
        1,
        "the boot's and a switch's probe of its target (§6.3, S0173, S0188): logged `boot.internal_error`, the target "
        "judged like a folder the system would not show, so neither stays waiting",
    ),
    ("app.mcp.bridge", "Bridge._carry", "swallow"): (
        1,
        "the bridge's request thread (S0248): a bug of ours is answered -32603 with the request's id, nothing of the "
        "request shown, and the thread's slot freed; the bridge writes nothing to stderr (INV-23)",
    ),
    ("app.boot.switching", "Switcher._drive", "swallow"): (
        1,
        "the switch's thread (§6.3, S0188): the switch marked broken under its lock and logged "
        "`switch.internal_error` (fail-stop, S0188 round 2), never left under way",
    ),
    ("app.boot.switching", "Switcher._critical", "swallow"): (
        1,
        "the switch's lock (§6.3, S0188 round 2): a raise inside a step under it marks the switch broken before the "
        "lock is let go and is logged, then `_Stopped` is raised to the caller (fail-stop; never a stale phase)",
    ),
    ("app.platform.engine_jobs.scheduler", "EngineJobs._loop", "swallow"): (
        1,
        "the scheduler thread's top-level loop (§6.3's sidecar loop): logged `jobs.internal_error`, the loop goes on",
    ),
    ("app.platform.engine_jobs.scheduler", "EngineJobs._handle", "swallow"): (
        1,
        "a request's step on the scheduler thread: logged, the caller gets its fallback, never None",
    ),
    ("app.platform.engine_jobs.scheduler", "EngineJobs._step", "swallow"): (
        2,
        "one effect of a step, and telling an ended job's worker (S0189 round 1, RT-F3): logged, the step's other "
        "effects still happen (S0058 verifier F1)",
    ),
    ("app.platform.engine_jobs.scheduler", "EngineJobs._run", "swallow"): (
        1,
        "the job runner (§6.3): logged, the job ends INTERNAL",
    ),
    ("app.platform.engine_jobs.scheduler", "EngineJobs._reset", "swallow"): (
        1,
        "Try again's reset beside the scheduler thread: logged, the engine is tried again anyway",
    ),
    ("app.platform.engine_jobs.scheduler", "EngineJobs._wait_lock", "suppress"): (1, LOSES_A_LINE),
    ("app.platform.engine_jobs.scheduler", "EngineJobs._log_exit", "suppress"): (1, LOSES_A_LINE),
    ("app.platform.engine_jobs.scheduler", "EngineJobs._log_internal", "suppress"): (1, LOSES_A_LINE),
    ("app.platform.engine_jobs.scheduler", "EngineJobs._log_line", "swallow"): (
        1,
        "a decision log line (S0192, engine-jobs §12): a raise in its encoding or sink loses that line, logged "
        "`jobs.internal_error`; the step and its effects go on",
    ),
    ("app.platform.engine_jobs.scheduler", "_Worker._log_decision", "swallow"): (
        1,
        "an engine decision's log line (S0192): a raise loses that line, logged; the job still gets its reply",
    ),
    ("app.platform.engine_jobs.scheduler", "_Worker._log_decision", "suppress"): (1, LOSES_A_LINE),
    ("app.platform.adapters.engine_client", "_pump_stderr", "swallow"): (
        1,
        "the engine's stderr pump: a log sink that raises is dropped, so the pump keeps draining the pipe (the "
        "failure cannot be logged to the sink that failed)",
    ),
    ("app.platform.adapters.engine_client", "_Filler._run", "suppress"): (1, LOSES_A_LINE),
    ("app.platform.adapters.engine_client", "EngineClient._effect", "suppress"): (1, LOSES_A_LINE),
    ("app.platform.adapters.engine_client", "EngineClient._spawn", "suppress"): (
        1,
        "the scheduler's spawn report: a receiver that raises must not take the start down; interrupts go on",
    ),
    ("app.platform.adapters.engine_client", "EngineClient._reap", "suppress"): (
        1,
        "the scheduler's end report: a receiver that raises must not take the reaper down",
    ),
    ("app.platform.adapters.engine_client", "EngineClient._call", "reraise"): (
        1,
        "feeds the supervision table `Interrupted`, then re-raises",
    ),
    ("app.mirror.prices", "PriceAsof.__call__", "reraise"): (
        1,
        "SQLite says only that a function raised: what it was is kept for the runner, which raises it again (S2527)",
    ),
    ("app.mirror.files", "open_mirror", "swallow"): (
        1,
        "closes the connection; only the named outcomes become values (`NotAMirrorError`, `MemoryError`, a SQLite "
        "error `app_read_outcome` names), anything else is re-raised (a swallow by type, never by message)",
    ),
    # S1507: the `Llm` adapter turns every failure of a model call into one `LlmFailed(why)` raised after the handler,
    # so it carries no context: the provider's text (which may echo the key) never travels with it (L-assistant §B.7).
    ("app.platform.adapters.llm", "PydanticAiLlm.read", "swallow"): (
        1,
        "every failure of the model call becomes `LlmFailed(why)` (its kind read from the chain by `_why`), raised "
        "after the handler without the exception's text (test_llm.py::test_status_answers_map_to_fixed_words)",
    ),
    ("app.platform.adapters.llm", "PydanticAiLlm.converse", "swallow"): (
        1,
        "as `read`: a failure outside the run's stream (the client's close) becomes `LlmFailed(why)`; the run's own "
        "failures reach `_Stream.on_error`, which streams our words (test_llm.py::test_a_provider_error_mid_turn_*)",
    ),
    ("app.platform.adapters.llm", "PydanticAiLlm._build", "swallow"): (
        1,
        "round 1 (F4/RT-2): the client's build becomes `LlmFailed(setup_failed)` raised after the handler, without "
        "the text a library put in its message (test_llm.py::test_a_failure_while_building_*)",
    ),
    # S1508: the key's read moved into `_open` (shared with the models list); the probe's plain answer and the models
    # list fail as `read` does
    ("app.platform.adapters.llm", "PydanticAiLlm._open", "swallow"): (
        1,
        "round 1 (F4/RT-2): the `KeySource`'s read becomes `LlmFailed(key_unreadable)` raised after the handler, "
        "without the text it put in its message (test_llm.py::test_a_key_source_that_raises_*)",
    ),
    ("app.platform.adapters.llm", "PydanticAiLlm._say", "swallow"): (
        1,
        "as `read`: the probe's plain answer's failure becomes `LlmFailed(why)` raised after the handler "
        "(test_llm.py::test_test_connection_fails_in_fixed_words)",
    ),
    ("app.platform.adapters.llm", "PydanticAiLlm.models.build", "swallow"): (
        1,
        "the models list's client build becomes `LlmFailed(setup_failed)`, without the library's text",
    ),
    ("app.platform.adapters.llm", "PydanticAiLlm.models", "swallow"): (
        1,
        "as `read`: the list's failure becomes `LlmFailed(why)` raised after the handler "
        "(test_llm.py::test_the_models_list_*)",
    ),
    ("app.platform.adapters.llm", "_agent_tool.call", "swallow"): (
        1,
        "a tool's exception ends the turn as `tool_failed`, raised after the handler without its text "
        "(test_llm.py::test_a_tool_that_raises_ends_the_turn_as_tool_failed)",
    ),
}
"""(module, function, kind) -> (how many such handlers, why)."""

TEXT_MATCH: dict[tuple[str, str], str] = {
    ("app.mirror.query", "_no_such_table"): (
        "SQLite's own message: it reports a missing table only as the generic SQLITE_ERROR, with no code of its own; "
        "the resolver fails closed on any other answer (a read of the name is refused)"
    ),
    ("app.mirror.query", "printf_values"): (
        "SQLite's own message for a call with too many values (no code of its own): it only chooses the words; a "
        "mismatch leaves SQLite's, still an error (S2514)"
    ),
    ("app.mirror.query", "_raised"): (
        "Python's one message for a function of ours that failed, whatever it raised: it only chooses the words; a "
        "mismatch leaves Python's, still an error (S2514)"
    ),
    ("app.mirror.schema_only", "_missing_table"): (
        "SQLite's own message, as the resolver reads it (no code of its own for a missing table): it only decides "
        "whether a statement that reads a step is left to the run; a mismatch makes it a mistake, still an error"
    ),
    ("app.mirror.schema_only", "_no_name"): (
        "Python's sqlite3 refuses a `?` bound by name with this text alone, before running, with no SQLite code; a "
        "mismatch makes it a mistake, still an error (S2504 RT-L2)"
    ),
    ("app.mirror.schema_only", "_second_statement"): (
        "Python's sqlite3 refuses a second statement with this text alone, before running, with no SQLite code; a "
        "mismatch makes it a mistake, still an error"
    ),
}

CATCH_ALL_NAMES = frozenset({"Exception", "BaseException"})
TEXT_CALLS = frozenset({"str", "repr", "format", "ascii"})
SEARCH_METHODS = frozenset(
    {"startswith", "endswith", "find", "rfind", "index", "rindex", "count", "partition", "rpartition", "split"}
)
TEXT_METHODS = frozenset({"lower", "upper", "casefold", "strip", "lstrip", "rstrip", "replace", "removeprefix"})
REGEX_FUNCTIONS = frozenset({"search", "match", "fullmatch", "findall", "finditer", "sub", "subn", "split"})


@dataclass(frozen=True, slots=True)
class Found:
    module: str
    function: str
    kind: str  # "swallow", "reraise", "suppress" or "match"
    line: int


def _catches_all(handler: ast.ExceptHandler) -> bool:
    t = handler.type
    if t is None:
        return True
    names = t.elts if isinstance(t, ast.Tuple) else [t]
    return any(isinstance(n, ast.Name) and n.id in CATCH_ALL_NAMES for n in names)


def _suppresses_all(node: ast.expr) -> bool:
    """`contextlib.suppress(Exception)` (or `BaseException`, among other types): a catch-all without `except`."""
    return (
        isinstance(node, ast.Call)
        and ast.unparse(node.func) in ("contextlib.suppress", "suppress")
        and any(isinstance(a, ast.Name) and a.id in CATCH_ALL_NAMES for a in node.args)
    )


def _reraises(handler: ast.ExceptHandler) -> bool:
    """Every way out of the handler re-raises what it caught: it ends with a bare `raise` (or `raise e`), and nothing
    in it returns, breaks, continues or raises something else (S0103 round 1, verifier F5)."""
    last = handler.body[-1]
    if not (
        isinstance(last, ast.Raise)
        and (last.exc is None or (isinstance(last.exc, ast.Name) and last.exc.id == handler.name))
    ):
        return False
    stack: list[ast.AST] = list(handler.body[:-1])
    while stack:
        node = stack.pop()
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda | ast.ClassDef):
            continue
        if isinstance(node, ast.Return | ast.Break | ast.Continue):
            return False
        if isinstance(node, ast.Raise) and not (
            node.exc is None or (isinstance(node.exc, ast.Name) and node.exc.id == handler.name)
        ):
            return False
        stack.extend(ast.iter_child_nodes(node))
    return True


def _exception_annotation(node: ast.expr | None) -> bool:
    text = ast.unparse(node) if node is not None else ""
    return any(part.endswith(("Error", "Exception")) for part in text.replace("|", " ").split())


class _Function:
    """One function's scan: the names that hold an exception, the locals that hold its text, the matches."""

    def __init__(self, fn: ast.FunctionDef | ast.AsyncFunctionDef | None) -> None:
        self.exceptions: set[str] = set()
        if fn is not None:
            args = [*fn.args.posonlyargs, *fn.args.args, *fn.args.kwonlyargs]
            self.exceptions = {a.arg for a in args if _exception_annotation(a.annotation)}
        self.texts: set[str] = set()

    def text_of(self, node: ast.expr) -> bool:
        """Whether `node` is the text of an exception (or derived from it by a text method)."""
        if isinstance(node, ast.Name):
            return node.id in self.texts
        if isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Name) and f.id in TEXT_CALLS and node.args:
                arg = node.args[0]
                return isinstance(arg, ast.Name) and arg.id in self.exceptions
            if isinstance(f, ast.Attribute) and f.attr in TEXT_METHODS | SEARCH_METHODS:
                return self.text_of(f.value)
            return False
        if isinstance(node, ast.Attribute):
            return node.attr == "args" and isinstance(node.value, ast.Name) and node.value.id in self.exceptions
        if isinstance(node, ast.Subscript):
            return self.text_of(node.value)
        if isinstance(node, ast.NamedExpr):
            return self.text_of(node.value)
        if isinstance(node, ast.JoinedStr):
            return any(
                isinstance(v, ast.FormattedValue) and isinstance(v.value, ast.Name) and v.value.id in self.exceptions
                for v in node.values
            )
        return False

    def matches(self, node: ast.AST) -> bool:
        if isinstance(node, ast.Compare):
            if not any(isinstance(op, ast.Eq | ast.NotEq | ast.In | ast.NotIn) for op in node.ops):
                return False  # `is None` asks whether there is a text, not what it says
            return any(self.text_of(x) for x in [node.left, *node.comparators])
        if isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Attribute) and f.attr in SEARCH_METHODS and self.text_of(f.value):
                return True
            if isinstance(f, ast.Attribute) and f.attr == "__contains__" and self.text_of(f.value):
                return True
            if (
                isinstance(f, ast.Attribute)
                and isinstance(f.value, ast.Name)
                and f.value.id == "re"
                and f.attr in REGEX_FUNCTIONS
            ):
                return any(self.text_of(a) for a in node.args)
        if isinstance(node, ast.Match):
            return self.text_of(node.subject)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("get", "pop"):
            return any(self.text_of(a) for a in node.args[:1])  # a table keyed on the message (verifier F5)
        if isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Load) and not self.text_of(node.value):
            return self.text_of(node.slice)
        return False


def scan(source: str, module: str) -> list[Found]:
    out: list[Found] = []

    def visit(body: list[ast.stmt], scope: str, fn: _Function) -> None:
        stack: list[ast.AST] = list(reversed(body))
        while stack:
            node = stack.pop()
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                inner = f"{scope}.{node.name}" if scope else node.name
                own = _Function(node if not isinstance(node, ast.ClassDef) else None)
                own.exceptions |= fn.exceptions  # a closure sees the enclosing names
                visit(node.body, inner, own)
                continue
            if isinstance(node, ast.ExceptHandler):
                if node.name:
                    fn.exceptions.add(node.name)
                if _catches_all(node):
                    out.append(Found(module, scope, "reraise" if _reraises(node) else "swallow", node.lineno))
            if isinstance(node, ast.With) and any(_suppresses_all(i.context_expr) for i in node.items):
                out.append(Found(module, scope, "suppress", node.lineno))
            if isinstance(node, ast.Assign | ast.AnnAssign) and node.value is not None and fn.text_of(node.value):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                fn.texts.update(t.id for t in targets if isinstance(t, ast.Name))
            if isinstance(node, ast.NamedExpr) and fn.text_of(node.value):
                fn.texts.add(node.target.id)
            if fn.matches(node):
                out.append(Found(module, scope, "match", getattr(node, "lineno", 0)))
            stack.extend(reversed(list(ast.iter_child_nodes(node))))

    visit(ast.parse(source).body, "", _Function(None))
    return out


def tree_findings() -> list[Found]:
    out: list[Found] = []
    for path in sorted((SRC / "app").rglob("*.py")):
        out.extend(scan(path.read_text(encoding="utf-8"), module_name(path, SRC)))
    return out


def problems(found: list[Found]) -> list[str]:
    out: list[str] = []
    counts = Counter((f.module, f.function, f.kind) for f in found if f.kind != "match")
    for key, n in sorted(counts.items()):
        want = CATCH_ALL.get(key)
        if want is None:
            out.append(f"{key[0]}:{key[1]}: {n} catch-all handler(s) ({key[2]}) outside the reviewed places (§6.3)")
        elif want[0] != n:
            out.append(f"{key[0]}:{key[1]}: {n} catch-all handler(s) ({key[2]}), {want[0]} reviewed")
    out.extend(f"stale catch-all review: {k}" for k in sorted(CATCH_ALL.keys() - counts.keys()))
    matched = {(f.module, f.function) for f in found if f.kind == "match"}
    out.extend(
        f"{f.module}:{f.function} line {f.line}: matches an exception's text (EP-13: compare codes)"
        for f in found
        if f.kind == "match" and (f.module, f.function) not in TEXT_MATCH
    )
    out.extend(f"stale text-match review: {k}" for k in sorted(TEXT_MATCH.keys() - matched))
    return sorted(out)


def test_catch_alls_and_text_matches_are_only_at_the_reviewed_places() -> None:
    assert problems(tree_findings()) == []


def test_every_reviewed_entry_has_a_reason() -> None:
    assert all(why.strip() for _, why in CATCH_ALL.values())
    assert all(why.strip() for why in TEXT_MATCH.values())


def handler(caught: str, *lines: str) -> str:
    """`def f()` with `g()` in a `try` and `lines` in its `except <caught>:` handler."""
    return "def f():\n    try:\n        g()\n    except " + caught + ":\n" + "".join(f"        {x}\n" for x in lines)


@pytest.mark.parametrize(
    ("source", "kind"),
    [
        (handler("Exception", "pass"), "swallow"),
        (handler("", "return None").replace("except :", "except:"), "swallow"),
        (handler("(ValueError, BaseException) as e", "log(e)"), "swallow"),
        (handler("BaseException as e", "raise RuntimeError() from e"), "swallow"),
        (handler("BaseException", "close()", "raise"), "reraise"),
        # S0103 round 1 (verifier F5): one path swallows, so it is no re-raise.
        (
            handler(
                "BaseException as e", "close()", "if isinstance(e, KeyboardInterrupt):", "    return None", "raise"
            ),
            "swallow",
        ),
        (handler("BaseException", "raise RuntimeError('x')", "raise"), "swallow"),
        (handler("OSError as e", "return MESSAGES.get(str(e))"), "match"),
        (handler("OSError as e", "return MESSAGES[str(e)]"), "match"),
        ("import contextlib\n\ndef f():\n    with contextlib.suppress(Exception):\n        g()\n", "suppress"),
        (
            "from contextlib import suppress\n\ndef f():\n    with suppress(OSError, BaseException):\n        g()\n",
            "suppress",
        ),
        (handler("ValueError as e", "if 'bad' in str(e):", "    h()"), "match"),
        (handler("ValueError as e", "return str(e).startswith('x')"), "match"),
        (handler("OSError as e", "return e.args[0] == 'gone'"), "match"),
        (handler("OSError as e", "m = str(e).lower()", "return m == 'x'"), "match"),
        (handler("OSError as e", "return f'{e}' != 'x'"), "match"),
        ("import re\n\n" + handler("OSError as e", "return re.search('x', repr(e))"), "match"),
        ("def f(err: ValueError) -> bool:\n    return 'x' in str(err)\n", "match"),
        ("def f(err: 'sqlite3.Error | None') -> bool:\n    return str(err).endswith('x')\n", "match"),
        (handler("OSError as e", "match str(e):", "    case 'x':", "        pass"), "match"),
        (handler("OSError as e", "if (t := str(e)) == 'x':", "    h()"), "match"),
    ],
)
def test_planted_shapes_are_found(source: str, kind: str) -> None:
    found = scan(source, "app.planted")
    assert kind in [f.kind for f in found]
    assert problems(found + tree_findings()) != []


@pytest.mark.parametrize(
    "source",
    [
        "def f():\n    try:\n        g()\n    except ValueError as e:\n        return Refused('invalid', str(e))\n",
        "def f():\n    try:\n        g()\n    except OSError as e:\n        return e.errno == 2\n",
        "def f(e: sqlite3.Error) -> bool:\n    return e.sqlite_errorcode == 1\n",
        "def f(text: str) -> bool:\n    return 'x' in str(text)\n",
        "def f():\n    try:\n        g()\n    except (ValueError, OSError):\n        return None\n",
    ],
)
def test_codes_and_text_as_a_value_pass(source: str) -> None:
    assert scan(source, "app.planted") == []


def test_a_second_catch_all_in_a_reviewed_function_fails() -> None:
    found = [*tree_findings(), Found("app.api.errors", "Edge.__call__", "swallow", 1)]
    assert any("2 catch-all handler(s)" in p for p in problems(found))


def test_a_reviewed_place_that_is_gone_is_stale() -> None:
    found = [f for f in tree_findings() if f.function != "_pump_stderr"]
    assert any(p.startswith("stale catch-all review") for p in problems(found))
