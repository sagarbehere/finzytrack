"""Helpers other test modules use, moved out of `tests.architecture.test_tla_mapping` (S1063): a test module never
imports another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

import ast
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]


ENGINE_JOBS = "engine-jobs"
"""A marker's model when it names none (`ledger_engine.tla.tla_action`'s default). Since S0087 a marker may name the
mirror-publish model (`model="mirror-publish"`), whose map `test_tla_mapping_mirror_publish.py` checks."""


@dataclass(frozen=True, slots=True)
class Marker:
    action: str
    where: str
    model: str = ENGINE_JOBS


DISJUNCT = re.compile(r"(?:\\E\s+[^:]+:\s*)*([A-Za-z_][A-Za-z0-9_]*)(?:\([^()]*\))?")
"""One disjunct of a step: an operator, applied or not, under any number of existentials."""


def defined_operators(model: str) -> set[str]:
    return set(re.findall(r"^([A-Za-z_][A-Za-z0-9_]*)(?:\([^)]*\))?\s*==", model, re.MULTILINE))


def definition_body(model: str, name: str) -> str:
    """The body of the top-level definition `name ==`: the rest of its line and every following line until the next
    line that starts in the first column (the next definition), blank lines included; TLA+ line comments dropped.
    A group is read whole, however its lines are spaced (S0053 verifier R2-F2)."""
    lines = model.splitlines()
    starts = [i for i, line in enumerate(lines) if re.match(rf"{name}\s*==", line)]
    assert len(starts) == 1, f"{name}: defined {len(starts)} times in the model, not once"
    first = starts[0]
    body = [lines[first].split("==", 1)[1]]
    for line in lines[first + 1 :]:
        if line[:1] not in ("", " ", "\t"):
            break
        body.append(line)
    return "\n".join(re.sub(r"\\\*.*$", "", line) for line in body)


def disjuncts(model: str, name: str) -> list[str]:
    """The disjuncts of the definition `name`, with or without a leading `\\/`; an empty one is kept, for the caller
    to refuse."""
    parts = [part.strip() for part in re.split(r"\\/", definition_body(model, name))]
    return parts[1:] if parts[0] == "" else parts


def step_actions(model: str, group: str) -> set[str]:
    """The actions a group of `Next` names. Each disjunct must be an operator of the model, applied or not, possibly
    under existentials (`\\/ A`, `\\/ A(x)`, `\\/ \\E i \\in S : \\E j \\in T : A(i, j)`); any other form is refused
    rather than dropped, since a dropped disjunct would leave its action out of the required set."""
    defined = defined_operators(model)
    names: set[str] = set()
    for part in disjuncts(model, group):
        read = DISJUNCT.fullmatch(part)
        assert read is not None, (
            f"{group}: cannot read the disjunct {part!r}; write it as an action, or extend the reader"
        )
        assert read.group(1) in defined, f"{group}: cannot read the disjunct {part!r}: no operator of that name"
        names.add(read.group(1))
    return names


def markers(roots: Iterable[Path]) -> list[Marker]:
    """Every `@tla_action(...)` decorator in the Python sources under `roots`, read from the AST."""
    found: list[Marker] = []
    for root in roots:
        for path in sorted(root.rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    continue
                for deco in node.decorator_list:
                    if not isinstance(deco, ast.Call):
                        continue
                    func = deco.func
                    name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
                    if name != "tla_action":
                        continue
                    shown = (
                        path.relative_to(REPO).as_posix() if path.is_relative_to(REPO) else path.as_posix()
                    )  # `/` on every OS
                    where = f"{shown}:{node.lineno} {node.name}"
                    model = ENGINE_JOBS
                    for kw in deco.keywords:
                        literal = isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str)
                        assert kw.arg == "model", f"{where}: a marker takes only `model=` as a literal"
                        assert literal, f"{where}: a marker takes only `model=` as a literal"
                        assert isinstance(kw.value, ast.Constant)
                        model = str(kw.value.value)
                    for arg in deco.args:
                        literal = isinstance(arg, ast.Constant) and isinstance(arg.value, str)
                        assert literal, f"{where}: a marker names actions as string literals"
                        assert isinstance(arg, ast.Constant)
                        assert isinstance(arg.value, str)
                        found.append(Marker(arg.value, where, model))
    return found


def next_groups(model: str) -> list[str]:
    """The groups `Next` is the disjunction of, every one of them, each a bare operator name."""
    groups = disjuncts(model, "Next")
    for group in groups:
        assert re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", group), f"Next: cannot read the disjunct {group!r} as a group"
    return groups


def of_model(found: Iterable[Marker], model: str) -> list[Marker]:
    return [m for m in found if m.model == model]


def m(action: str) -> Marker:
    return Marker(action, "toy.py:1 f")
