"""An answer's JSON in pieces, byte for byte what one call would write (BL-0384; S0232).

pydantic serializes a model in one Rust call that holds the GIL from start to end: a capped `query.sql` answer (10,000
rows of 29 cells) took about 21 ms, and four at once kept `/health` waiting up to 204 ms (S0228's measurement), since
the event loop could not take the GIL back while a worker thread was inside that call. `chunked_json` writes the same
bytes in pieces of at most `CHUNK` list items: between two pieces the interpreter may hand the GIL to the loop.

How: a model is written field by field through its own serializer (`include={field}`), so every field keeps its typed
serialization (its annotations, `inf_nan` as null, nested models); a list field of more than `CHUNK` items is written
`CHUNK` items at a time (`serialize_items`: one call per slice; pydantic's `include` by index was tried and costs a walk
of the whole list per piece), and a nested model that is exactly its field's type is written the same way,
recursively. A model whose JSON a field-by-field writing could change (a computed field, an alias used
for serialization, a custom serializer, an excluded field, extra fields) is written in one call (`serialize_part` on
the whole model). `plain` is the same for `model_dump(mode="json")`: the JSON-ready Python value, in pieces.

A field taken out of a model for an AI caller (S1531, `app.ops.window_only.is_cleaned`) is not written. Any other field
that is missing is an error, for every caller.

`tests/mcp/test_encoder.py` holds both to one call's answer byte for byte (property tests). Stated limit: a list
nested inside a list's item is written with its item, so only lists that are a model's fields are cut.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from typing import Any, Final, cast

from pydantic import BaseModel
from pydantic_core import to_json, to_jsonable_python

from app.ops.window_only import is_cleaned

__all__ = ["CHUNK", "PIECE_BYTES", "chunked_json", "json_slices", "plain", "serialize_items", "serialize_part"]

CHUNK: Final = 500
"""A list longer than this is written in slices (BL-0384's 21 ms for 10,000 rows in one call)."""
FIRST_SLICE: Final = 32
"""The first slice's items; each next slice is sized from the bytes the last one wrote (`json_slices`)."""
PIECE_BYTES: Final = 256 * 1024
"""About how much JSON one slice writes: well under a millisecond of the GIL, whatever the items' size (S0232 round
1, RT-F2: a slice counted in items could be hundreds of megabytes when each item is large)."""


def json_slices(items: list[Any], write: Callable[[list[Any]], bytes]) -> bytes:
    """`[...]` of `items`, each slice's JSON written by `write` (one call, its brackets dropped). The slices start at
    `FIRST_SLICE` items and are then sized to about `PIECE_BYTES` from what the previous one wrote, so one call writes
    a bounded amount unless a single item is larger (one item is never cut)."""
    parts: list[bytes] = []
    start, step = 0, FIRST_SLICE
    while start < len(items):
        written = write(items[start : start + step])
        parts.append(written[1:-1])
        start += step
        step = max(1, min(step * 4, step * PIECE_BYTES // max(1, len(written))))
    return b"[" + b",".join(p for p in parts if p) + b"]"


def serialize_part(model: BaseModel, include: Any, *, json: bool) -> Any:
    """One call of the model's own serializer over the part `include` names (None: the whole model). A model
    cleaned for an AI caller (S1531) is written without pydantic's warnings: a union's serializer warns of every branch
    a field was taken out of, quoting its values into the log."""
    serializer = type(model).__pydantic_serializer__
    warnings = is_cleaned(model) is None
    if json:
        return serializer.to_json(model, include=include, warnings=warnings)
    return serializer.to_python(model, mode="json", include=include, warnings=warnings)


def _piecewise(model: BaseModel) -> bool:
    """Whether writing `model` field by field gives the bytes of one call (the module's docstring)."""
    cls = type(model)
    decorators = cls.__pydantic_decorators__
    if cls.model_computed_fields or decorators.field_serializers or decorators.model_serializers:
        return False
    if cls.model_config.get("serialize_by_alias") or cls.model_config.get("extra") == "allow":
        return False
    return all(f.exclude is not True and f.serialization_alias is None for f in cls.model_fields.values())


def chunked_json(model: BaseModel) -> bytes:
    """`model.model_dump_json().encode()`, written in pieces (the module's docstring)."""
    if not _piecewise(model):
        return serialize_part(model, None, json=True)
    parts: list[bytes] = []
    gone = is_cleaned(model) or ()
    for name, field in type(model).model_fields.items():
        if name in gone:
            continue
        value = getattr(model, name)
        key = to_json(name)
        if isinstance(value, BaseModel) and _exactly(value, field.annotation):
            parts.append(key + b":" + chunked_json(value))
        elif isinstance(value, list) and len(cast("list[Any]", value)) > CHUNK:
            items = cast("list[Any]", value)
            parts.append(key + b":" + json_slices(items, partial(serialize_items, json=True)))
        else:
            written: bytes = serialize_part(model, {name}, json=True)  # b'{"name":<value>}'
            parts.append(written[1:-1])
    return b"{" + b",".join(parts) + b"}"


def plain(model: BaseModel) -> Any:
    """`model.model_dump(mode="json")`, made in pieces (the module's docstring)."""
    if not _piecewise(model):
        return serialize_part(model, None, json=False)
    out: dict[str, Any] = {}
    gone = is_cleaned(model) or ()
    for name, field in type(model).model_fields.items():
        if name in gone:
            continue
        value = getattr(model, name)
        if isinstance(value, BaseModel) and _exactly(value, field.annotation):
            out[name] = plain(value)
        elif isinstance(value, list) and len(cast("list[Any]", value)) > CHUNK:
            items = cast("list[Any]", value)
            out[name] = [
                x for i in range(0, len(items), CHUNK) for x in serialize_items(items[i : i + CHUNK], json=False)
            ]
        else:
            out[name] = serialize_part(model, {name}, json=False)[name]
    return out


def _exactly(value: BaseModel, annotation: object) -> bool:
    """`value` is of its field's declared type itself (a subclass is written by the parent's call)."""
    return cast("object", type(value)) is annotation


def serialize_items(items: list[Any], *, json: bool) -> Any:
    """One call over a slice of a list field's items, as the field's serializer writes them: by field name (pydantic's
    default for a model's JSON), infinities and NaN as null (its `ser_json_inf_nan` default). The items are written
    by their runtime type: a model item by its own serializer, a value as JSON writes it (the property tests hold it
    to the typed call for the product's outputs)."""
    if json:
        return to_json(items, by_alias=False, inf_nan_mode="null")
    return to_jsonable_python(items, by_alias=False, inf_nan_mode="null")
