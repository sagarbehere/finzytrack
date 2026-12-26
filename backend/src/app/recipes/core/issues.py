"""A recipe's located issues and the closed registry of their codes (B-core B.3; F14; S2500).

**An issue** names its place and says what is wrong: `severity` (error: the widget, or the dashboard, does not run and a
save is refused; warning: it runs and saves; note: the editor only), `code` (a key of `CODES`), `args` (the values of
its template's named holes), `path` (a JSON Pointer into the document; the AI's place, never shown on screen,
[UX-D24]), and, where known, `widget` (the widget's title), `step` (the step's id), `line` and `column` (in the text the
caller sent) and `suggestion` (a key of our own models, for a near-miss).

**Words and untrusted text** (B.3, [RR-F14]): an issue never carries a composed sentence. Each code's words are a
template with named holes, and `args` holds the values; the window composes the sentence and an AI gets the template and
the values, so a widget title or a key from the recipe never sits inside our sentence on its way to an AI (the encoder
wraps every text of `args` as untrusted, `app.recipes.operations`). The place ("Chart "Spending": ") is the window's
prefix from `widget` and `step`, never part of a template.

The registry is closed: a code is added with the slice that first gives it, its template's holes equal to the `args`
every producer passes (`tests/recipes/test_codes.py`).
"""

from __future__ import annotations

import re
import string
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Final, Literal

__all__ = [
    "SEVERITIES",
    "Code",
    "CodeSpec",
    "Issue",
    "Severity",
    "cut",
    "holes",
    "issue",
    "pointer",
    "spec_for",
    "specs",
]

type Severity = Literal["error", "warning", "note"]
type ArgValue = str | int

SEVERITIES: Final = ("error", "warning", "note")
"""The levels, most severe first: the issue list's order."""


class Code(StrEnum):
    """The issue codes this slice gives (B.3's list; later stages add theirs)."""

    JSON_SYNTAX = "JSON_SYNTAX"
    FORMAT_TOO_OLD = "FORMAT_TOO_OLD"
    FORMAT_NOT_YET_READ = "FORMAT_NOT_YET_READ"
    UNKNOWN_KEY = "UNKNOWN_KEY"
    MISSING_KEY = "MISSING_KEY"
    BAD_VALUE = "BAD_VALUE"
    DUPLICATE_ID = "DUPLICATE_ID"
    UNKNOWN_REF = "UNKNOWN_REF"
    CYCLE = "CYCLE"
    AREA_OVERLAP = "AREA_OVERLAP"
    NOT_SHOWN = "NOT_SHOWN"
    OVERLAP_NOT_CHECKED = "OVERLAP_NOT_CHECKED"


@dataclass(frozen=True, slots=True)
class CodeSpec:
    """A code's words: its severity, its template (named holes, `{name}`) and what to do next."""

    code: Code
    severity: Severity
    template: str
    next_step: str


def specs() -> tuple[CodeSpec, ...]:
    """The registry, built on each call (INV-11: no module-level container)."""
    return (
        CodeSpec(
            Code.JSON_SYNTAX,
            "error",
            "The file is not valid JSON: line {line}, column {column}: {reason}.",
            "Correct the text at that place.",
        ),
        CodeSpec(
            Code.FORMAT_TOO_OLD,
            "error",
            "This dashboard was written for Finzytrack 0.1.",
            "Open it once in Finzytrack 0.2 or 0.3 to update it, or ask AI Assistant to rewrite it.",
        ),
        # BL-2500: interim, until the version 2 upgrader (B-core BC3a) reads such a file; its words are B-core's BC4
        # row's (S1007). Nothing is released before BC3a.
        CodeSpec(
            Code.FORMAT_NOT_YET_READ,
            "error",
            "This file was written for Finzytrack 0.2 or 0.3; it opens once this version can read it.",
            "Wait for the version that reads it, or rewrite it in the current format.",
        ),
        CodeSpec(
            Code.UNKNOWN_KEY,
            "error",
            '"{key}" is not a setting here.',
            "Remove it, or use the suggested name.",
        ),
        CodeSpec(Code.MISSING_KEY, "error", '"{key}" is missing.', "Add it."),
        CodeSpec(Code.BAD_VALUE, "error", "This value is not allowed here: {rule}.", "Change the value."),
        CodeSpec(Code.DUPLICATE_ID, "error", '"{id}" is used more than once.', "Give each one its own name."),
        CodeSpec(
            Code.UNKNOWN_REF,
            "error",
            '"{name}" names no {what} here.',
            "Use the name of one that exists here.",
        ),
        CodeSpec(
            Code.CYCLE,
            "error",
            "These steps read each other in a circle: {steps}.",
            "Make one of them read from another step.",
        ),
        CodeSpec(
            Code.AREA_OVERLAP,
            "warning",
            'This widget\'s place on the grid overlaps "{other}".',
            "Move one of them.",
        ),
        CodeSpec(
            Code.NOT_SHOWN,
            "note",
            'This widget has no place on the grid ("area"), so it is not shown.',
            'Give it an "area" to show it.',
        ),
        # S2500 fix round 1 (V1-F2): the overlap check's bound, said where it stopped (not in B.3's list)
        CodeSpec(
            Code.OVERLAP_NOT_CHECKED,
            "note",
            "Finzytrack did not compare the places of {count} widgets with every other widget's place: the dashboard"
            " has too many widgets to compare them all.",
            "Check those places by eye, or split the dashboard.",
        ),
    )


def spec_for(code: Code) -> CodeSpec:
    """`code`'s words."""
    return next(spec for spec in specs() if spec.code == code)


@dataclass(frozen=True, slots=True)
class Issue:
    """One located issue (the module's docstring)."""

    severity: Severity
    code: Code
    args: Mapping[str, ArgValue]
    path: str
    widget: str | None = None
    step: str | None = None
    line: int | None = None
    column: int | None = None
    suggestion: str | None = None

    @property
    def template(self) -> str:
        return spec_for(self.code).template


def holes(template: str) -> frozenset[str]:
    """The named holes of a template (`{name}`)."""
    return frozenset(name for _, name, _, _ in string.Formatter().parse(template) if name)


def issue(code: Code, path: str, *, suggestion: str | None = None, **args: ArgValue) -> Issue:
    """An issue of `code` at `path`, with its registry severity; `args` must fill exactly the template's holes."""
    spec = spec_for(code)
    if holes(spec.template) != frozenset(args):
        msg = f"{code}: args {sorted(args)} do not fill the holes {sorted(holes(spec.template))}"
        raise ValueError(msg)
    return Issue(
        spec.severity,
        code,
        {k: cut(v) if isinstance(v, str) else v for k, v in args.items()},
        path,
        suggestion=suggestion,
    )


_ESCAPE: Final = re.compile(r"[~/]")


MAX_ECHO: Final = 120
"""The most characters of the recipe's own text an issue repeats in one value (a title, a key, a step id, a name):
longer ones are cut, with an ellipsis, so an answer's size never multiplies a long text by its issues (S2500 fix
round 2, RT-H2 / V2-F3)."""
MAX_PART: Final = 64
"""The most characters of one part of an issue's place: a longer key is cut, with an ellipsis (RT-H2). Such a place is
no exact pointer; the window and the AI still see which object holds it."""


def cut(text: str, limit: int = MAX_ECHO) -> str:
    """`text`, or its first `limit - 1` characters and an ellipsis."""
    return text if len(text) <= limit else text[: limit - 1] + "…"


def pointer(*parts: str | int) -> str:
    """The JSON Pointer (RFC 6901) of `parts`, each part cut to `MAX_PART`: "" for the whole document."""
    return "".join(
        "/" + _ESCAPE.sub(lambda m: "~0" if m.group() == "~" else "~1", cut(str(p), MAX_PART)) for p in parts
    )
