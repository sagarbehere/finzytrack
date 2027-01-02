"""The registry of operations: one explicit tuple, checked once (`design/specs/shared-layer.md` §2.1, §2.2; S0228).

The composition root builds it from every slice's `OPERATIONS` (`app.main.REGISTRY`); the HTTP routes, the catalogue
`contracts/operations.json` and (S-M) the MCP tools are generated from it, so an operation that is not in it is served
nowhere. It is an immutable tuple: nothing is registered at run time (INV-11).

`Registry(ops)` refuses, listing every problem (`RegistryError`):

- a name outside `area.verb[_object]` (lower-case letters, digits and `_`, segments joined by `.`), longer than 64
  characters (MCP's limit for a tool's name), or whose MCP form (`.` as `_`) is another operation's, or a duplicate;
- a version below 1;
- a kind outside the served ones: `query`, since S0236 `propose`, since S0238 `apply`, since S0240 round 3 `stage`
  (its first operation, `changes.set_aside_damaged`);
- an `apply` that is not `changes.apply` (§2.1: "`apply`: only `changes.apply`"; S0238): the one way a ledger is
  written, so no slice declares a second;
- an `apply` declaring a code the error registry gives no outcome (S1052, BL-1041: `ErrorSpec.outcome`; INV-22), so
  every refusal of a save says whether it saved;
- a `transport` of `post` on a kind that is not a query (propose, stage and apply are always POST);
- a GET query whose input is not flat (each field a scalar, an enum of scalars, or a list of those, optional or not):
  a structured input does not belong in a query string, and is declared `transport="post"`;
- a joined operation with input fields, of the app scope, or a second joined operation (one join per open);
- a `stage` whose input has no required `request_id` of the kernel's form (`app.ops.fields.RequestId`: a string
  with its lower-case UUID pattern; shared-layer §2.8, B-J13, BL-0498 part 1; S0307), every stage alike (fix round 1,
  F9: owner, 2026-12-12, "Add request_id (Recommended)"), and one that does not declare `REQUEST_ID_REUSED` (fix
  round 3, RT2-3: the same request id with another body is refused), unless it is an app stage, which has no answer
  book (the book is the open workspace's, `app.workspaces.answers`; S1038), so a repeat runs again; `queues` on any
  kind but a stage or a propose
  (S1013: a propose from staged state, `transactions.propose_changes` from a draft, reads and records the draft in its
  turn, so a stage of it waits; A-transactions B.2.2); and `own_answers` on any kind but a stage;
- `answer_book` false (S1506; shared-layer §2.8 "Named exemptions") on anything but a window-only stage with no answers
  and no queue of its own (`secrets.set`, `secrets.clear`); such a stage need not declare `REQUEST_ID_REUSED`, which
  only the answer book raises;
- a config write (`declared_writes="config"`, S1038, BL-1036) on any kind but a stage, or on a stage an AI may call
  (`agents=True`): the owner's OQ-1 B (2026-12-18) makes an AI-allowed config write a propose that `changes.apply`
  applies, with its trail entry and Undo (BL-1134), never a direct write; a change-log write (`declared_writes="trail"`,
  S1057, BL-1043) on any kind but a stage, or on an app-scope stage (the change log is a workspace's);
- `stops_when_left` (S2517) on any kind but a query, or on a joined operation (its run is every caller's): a write that
  started runs to its end whether or not its client left;
- `newest_only` (S1537) on anything but a workspace's query that declares `stops_when_left` and is not joined: only a
  long read of one caller may be ended by that caller's next one;
- an `agent_heap_group` (S2520) that is no lower-case word, on an operation that states no `agents_at_once`, or whose
  operations state different ones (the group has one count, so one bound);
- an output, or the details of a code it may answer, written in a form the window-only rule cannot answer for, a mark
  inside or not (`app.ops.window_only.problems`, whose docstring lists the forms allowed; S1531, B-J14); a window-only
  mark (`app.platform.window_only.WindowOnly`) in an input's schema, where it would mean nothing;
- an input field named `workspace` (S0230, the architecture read's overflow): an MCP tool's input is the operation's
  input plus `workspace` (§2.3), which such a field would collide with.

`get(name)` answers the operation, or raises `OPERATION_UNKNOWN` (S0230: a `DomainError`, so an MCP tool call naming
no operation gets an answer, never a bare `LookupError`).
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Final

from app.ops.fields import REQUEST_ID_PATTERN
from app.ops.op import Op
from app.ops.window_only import problems as mark_problems
from app.platform.errors import ErrorCode, error, spec_for
from app.platform.window_only import WINDOW_ONLY_KEY

__all__ = ["NAME", "Registry", "RegistryError", "registry_problems"]

NAME: Final = re.compile(r"[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+")
GROUP: Final = re.compile(r"[a-z][a-z0-9_]*")
MAX_NAME: Final = 64
SERVED_KINDS: Final = frozenset({"query", "propose", "stage", "apply"})
APPLY_NAME: Final = "changes.apply"
SCALARS: Final = frozenset({"string", "integer", "number", "boolean", "null"})


class RegistryError(ValueError):
    """A registry whose operations break the rules (the module's docstring); the message lists every problem."""


@dataclass(frozen=True, slots=True)
class Registry:
    """The registered operations (the module's docstring), checked when it is made."""

    ops: tuple[Op[Any, Any], ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "ops", tuple(self.ops))  # a list given is kept as a tuple: nothing changes it
        problems = registry_problems(self.ops)
        if problems:
            raise RegistryError("\n".join(problems))

    def get(self, name: str) -> Op[Any, Any]:
        for op in self.ops:
            if op.name == name:
                return op
        raise error(ErrorCode.OPERATION_UNKNOWN)


def registry_problems(ops: tuple[Op[Any, Any], ...]) -> list[str]:
    out: list[str] = []
    seen: dict[str, str] = {}
    for op in ops:
        out.extend(f"{op.name!r}: {p}" for p in _problems(op))
        if op.mcp_name in seen:
            other = seen[op.mcp_name]
            what = "is registered twice" if other == op.name else f"has the MCP name of {other!r}"
            out.append(f"{op.name!r}: {what} ({op.mcp_name})")
        else:
            seen[op.mcp_name] = op.name
    bounds: dict[str, set[int | None]] = {}
    for op in ops:
        if op.agent_heap_group is not None:
            bounds.setdefault(op.agent_heap_group, set()).add(op.agents_at_once)
    out.extend(f"the group {name!r}: its operations state different bounds" for name, n in bounds.items() if len(n) > 1)
    for code in sorted({code for op in ops for code in op.all_errors()}):  # S1531
        spec = spec_for(code)
        if spec is not None and spec.details is not None:
            out.extend(f"{code}: {p}" for p in mark_problems(spec.details))
    joined = [op.name for op in ops if op.joined]
    if len(joined) > 1:
        out.append(f"{', '.join(map(repr, joined))}: only one operation may be joined (one join per open)")
    return out


def _problems(op: Op[Any, Any]) -> Iterator[str]:
    if not NAME.fullmatch(op.name):
        yield "a name is area.verb[_object]: lower-case words of letters, digits and _, joined by ."
    if len(op.name) > MAX_NAME:
        yield f"a name has at most {MAX_NAME} characters (MCP's limit for a tool), not {len(op.name)}"
    if op.version < 1:
        yield f"a version is 1 or more, not {op.version}"
    if op.kind not in SERVED_KINDS:
        yield f"the kind {op.kind!r} is not served"
    if op.kind == "apply" and op.name != APPLY_NAME:
        yield f"only {APPLY_NAME} is an apply (the one way a ledger is written, shared-layer §2.1)"
    if op.kind == "apply":  # S1052 (BL-1041): each refusal of a save says whether it saved (INV-22)
        for code in sorted(c for c in op.all_errors() if (s := spec_for(c)) is None or s.outcome is None):
            yield f"{code} has no outcome in the error registry (ErrorSpec.outcome): a save's refusal must state one"
    if op.transport == "post" and op.kind != "query":
        yield "only a query declares its transport (propose, stage and apply are always POST)"
    if op.method == "GET" and not _flat(op.input.model_json_schema()):
        yield 'a GET input is flat (scalars, enums, lists of scalars); declare transport="post" for another'
    if op.kind == "stage" and not _has_request_id(op.input):
        yield "a stage's input has a required request_id: a lower-case UUID (app.ops.fields.RequestId; §2.8)"
    if op.queues is not None and op.kind not in ("stage", "propose"):
        yield "only a stage, or a propose from staged state, runs in a session's queue"
    if op.own_answers and op.kind != "stage":
        yield "only a stage keeps its own answers"
    if op.kind == "stage" and op.scope != "app" and op.answer_book and ErrorCode.REQUEST_ID_REUSED not in op.errors:
        yield "a stage declares REQUEST_ID_REUSED (a request id sent again with another body; §2.8)"
    if not op.answer_book and (op.kind != "stage" or op.own_answers or op.queues is not None or op.agents):
        yield "only a window-only stage with no answers or queue of its own is kept out of the answer book (S1506)"
    if op.declared_writes != "none" and op.kind != "stage":
        yield (
            f"only a stage declares a {op.declared_writes} write (a query and a propose write nothing; the apply a "
            "ledger)"
        )
    elif op.declared_writes == "config" and op.agents:
        yield (
            "a config write an AI may call goes through propose and changes.apply (OQ-1 B): a direct config "
            "write is window-only (agents=False)"
        )
    elif op.declared_writes == "trail" and op.scope == "app":
        yield "the change log is a workspace's: an app-scope stage cannot declare a trail write (S1057)"
    wire = set(op.input.model_fields) | set(op.input.model_json_schema().get("properties", {}))  # names and aliases
    if "workspace" in wire:
        yield "an input field may not be named workspace (the MCP tool adds the workspace to the input)"
    yield from mark_problems(op.output)  # S1531
    if WINDOW_ONLY_KEY in json.dumps(op.input.model_json_schema()):
        yield "a window-only mark in an input means nothing: what a caller sends, it has (S1531)"
    if op.agents_at_once is not None:  # S0311: a bound of 0 would refuse every agent call of it
        if op.agents_at_once < 1:
            yield f"agents_at_once is 1 or more (or None), not {op.agents_at_once}"
        if not op.agents:
            yield "agents_at_once bounds agent calls: only an operation offered to agents declares it"
    if op.agent_heap_group is not None:
        if not GROUP.fullmatch(op.agent_heap_group):
            yield "a group's name is one lower-case word of letters, digits and _ (never an operation's name)"
        if op.agents_at_once is None:
            yield "an operation of a group states agents_at_once, the slots the group shares (S2520)"
    if op.stops_when_left and op.kind != "query":
        yield "only a query stops when its client leaves (a write that started runs to its end; S2517)"
    if op.stops_when_left and op.joined:
        yield "a joined operation's run is every caller's: it does not stop when one of them leaves (S2517)"
    if op.newest_only and (not op.stops_when_left or op.scope == "app"):  # the two rules above hold for it then
        yield "only a workspace's query that stops when its client leaves runs a caller's newest call alone (S1537)"
    if op.joined:
        if op.input.model_fields:
            yield "a joined operation takes no input (every caller asks the same question)"
        if op.scope == "app":
            yield "a joined operation is a workspace operation (the open's container holds its join)"


def _has_request_id(model: type[Any]) -> bool:
    schema: dict[str, Any] = model.model_json_schema(mode="validation")
    field: object = schema.get("properties", {}).get("request_id")
    required: list[str] = schema.get("required", [])
    if not isinstance(field, dict) or "request_id" not in required:
        return False
    spec: dict[str, Any] = field  # pyright: ignore[reportUnknownVariableType]
    return spec.get("type") == "string" and spec.get("pattern") == REQUEST_ID_PATTERN


def _flat(schema: dict[str, Any]) -> bool:
    defs: dict[str, Any] = schema.get("$defs", {})
    properties: dict[str, Any] = schema.get("properties", {})
    return all(_flat_field(field, defs, allow_list=True) for field in properties.values())


def _flat_field(node: dict[str, Any], defs: dict[str, Any], *, allow_list: bool) -> bool:
    ref = node.get("$ref")
    if isinstance(ref, str):
        return _flat_field(defs.get(ref.rsplit("/", 1)[-1], {}), defs, allow_list=allow_list)
    for key in ("anyOf", "oneOf"):
        if key in node:
            return all(_flat_field(n, defs, allow_list=allow_list) for n in node[key])
    if "const" in node or "enum" in node:
        return node.get("type", "string") in SCALARS
    kind = node.get("type")
    if kind == "array" and allow_list:
        return _flat_field(node.get("items", {}), defs, allow_list=False)
    return kind in SCALARS
