"""Parts of a model read apart (B-core B.3 "Bounded answers"; S2503 fix round 2, R2-1).

The checker's stage 2 reads a recipe a part at a time, so pydantic's errors for one part are all it holds at once
(`app.recipes.usecases.check`; pydantic keeps every error of one read, about 2 KB each, and an error-dense part can
hold one error a byte). A chart's options are the one place whose parts nest lists of objects inside a widget: its
`options`, each series, each level of a series, each `dataZoom` and each `graphic` are marked `apart(Model, ...)`.

A marked field is passed over when its model is read with `APART` in pydantic's context: its value, if it is of the
kind the field holds (a list of entries, or an object), is kept in the context's list, and the reader
(`app.recipes.usecases.shape.Reader`) reads it on its own afterwards, each entry by its model. A value of another kind
(a text where a list is due) is validated in place, so its error is the field's own. Read without the context (the
generated schema, any other caller), the field is validated in place as its type says.
"""

from __future__ import annotations

from typing import Final, cast

from pydantic import BaseModel, ValidationInfo, ValidatorFunctionWrapHandler, WrapValidator

__all__ = ["APART", "Apart", "Held", "apart"]

APART: Final = "apart"
"""The context key under which a reader passes its list of values to read apart (`Held`)."""

type Held = list[Apart]


class Apart:
    """A value passed over: the value itself, the model that reads it, and whether it is a list of entries."""

    __slots__ = ("entries", "model", "value")

    def __init__(self, value: object, model: type[BaseModel], *, entries: bool) -> None:
        self.value = value
        self.model = model
        self.entries = entries


def apart(model: type[BaseModel], *, entries: bool) -> WrapValidator:
    """The marker of a field read apart by `model`: a list of its entries (`entries`), or one object."""
    kind = list if entries else dict

    def defer(value: object, handler: ValidatorFunctionWrapHandler, info: ValidationInfo) -> object:
        context = cast("object", info.context)
        held = cast("dict[str, object]", context).get(APART) if isinstance(context, dict) else None
        if isinstance(held, list) and issubclass(type(value), kind):
            cast("Held", held).append(Apart(value, model, entries=entries))
            return value
        return handler(value)

    return WrapValidator(defer)
