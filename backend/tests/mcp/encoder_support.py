"""Helpers other test modules use, moved out of `tests.mcp.test_encoder` (S1063): a test module never imports another
(`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

import dataclasses
from types import UnionType
from typing import Literal, TypeAliasType, Union, get_args, get_origin, get_type_hints


def sample_value(hint: object, mark: str) -> object:
    """A value of the details field's type: our closed words as themselves, any free text as `mark`."""
    if isinstance(hint, TypeAliasType):
        return sample_value(hint.__value__, mark)
    if get_origin(hint) is Literal:
        return get_args(hint)[0]
    if get_origin(hint) in (Union, UnionType):
        return sample_value(next(a for a in get_args(hint) if a is not type(None)), mark)
    if get_origin(hint) is dict:  # S2514: an issue's values by their names
        return {"name": sample_value(get_args(hint)[1], mark)}
    if get_origin(hint) is tuple:
        return (sample_value(get_args(hint)[0], mark),)
    if dataclasses.is_dataclass(hint) and isinstance(hint, type):  # S1013: a details field of our records
        inner = get_type_hints(hint)
        return hint(**{f.name: sample_value(inner[f.name], mark) for f in dataclasses.fields(hint)})
    if hint is bool:
        return False
    if hint is int:
        return 3
    assert hint is str, hint
    return mark
