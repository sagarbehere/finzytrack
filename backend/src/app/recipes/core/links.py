"""Where a visualization holds its links (B-core B.1 "Links"; S2502, BC2).

A link (`{page, query}` or `{select}`) stands at one of a visualization's link keys (`clickLink`, `valueLink`,
`rowTotalLink`, `columnTotalLink`, `link`), at a table column's `link`, as a value of `seriesClickLinks` (or inside its
menu), and at each `link` of a menu (`links`, `readoutLinks`). `links(viz, at)` answers each with its place, in the
document's order; anything of the wrong shape is passed over (stage 2 reports it).
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Final, cast

from app.recipes.core.issues import Parts

__all__ = ["LINK_KEYS", "MENU_KEYS", "links"]

LINK_KEYS: Final = frozenset({"clickLink", "valueLink", "rowTotalLink", "columnTotalLink", "link"})
"""A visualization's keys that hold one link."""
MENU_KEYS: Final = frozenset({"links", "readoutLinks"})
"""A visualization's keys that hold a menu: a list of `{label, link}`."""


def _obj(value: object) -> dict[str, object] | None:
    return cast("dict[str, object]", value) if isinstance(value, dict) else None


def _menu(value: object, at: Parts) -> Iterator[tuple[Parts, dict[str, object]]]:
    if isinstance(value, list):
        for i, entry in enumerate(cast("list[object]", value)):
            item = _obj(entry)
            link = _obj(item.get("link")) if item is not None else None
            if link is not None:
                yield (*at, i, "link"), link


def links(viz: object, at: Parts) -> Iterator[tuple[Parts, dict[str, object]]]:
    """Each link of the visualization `viz` (at `at`) with its place (the module's docstring)."""
    obj = _obj(viz)
    if obj is None:
        return
    for key, value in obj.items():
        if key in LINK_KEYS and (link := _obj(value)) is not None:
            yield (*at, key), link
        elif key in MENU_KEYS:
            yield from _menu(value, (*at, key))
        elif key == "columns" and isinstance(value, list):
            for i, column in enumerate(cast("list[object]", value)):
                col = _obj(column)
                if col is not None and (link := _obj(col.get("link"))) is not None:
                    yield (*at, key, i, "link"), link
        elif key == "seriesClickLinks" and (series := _obj(value)) is not None:
            for name, one in series.items():
                if (link := _obj(one)) is None:
                    continue
                if "links" in link:
                    yield from _menu(link.get("links"), (*at, key, name, "links"))
                else:
                    yield (*at, key, name), link
