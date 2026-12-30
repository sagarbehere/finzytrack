"""Helpers other test modules use, moved out of `tests.workspaces.test_diff_hunks` (S1063): a test module never imports
another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

import difflib


def nl_lines(text: str) -> list[str]:
    """`text`'s lines ended by `\\n` only (S0236 round 1, F1/DS-2: never `str.splitlines`, which also breaks at a form
    feed, U+2028 and others): written independently of the module."""
    parts = text.split("\n")
    return [p + "\n" for p in parts[:-1]] + ([parts[-1]] if parts[-1] else [])


def unified(old: str, new: str) -> list[str]:
    """`difflib`'s hunks, one string each, with `diff`'s marker after a last line with no line end."""
    out: list[str] = []
    for line in list(difflib.unified_diff(nl_lines(old), nl_lines(new), n=3))[2:]:
        text = line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
        if text.startswith("@@"):
            out.append(text)
        else:
            out[-1] += text
    return out
