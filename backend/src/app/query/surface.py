"""The types of the mirror's public surface as `query.schema` answers it (S0228; `design/specs/mirror/README.md`
"Three layers"). The data is `surface_gen.py`, generated from `design/specs/mirror/surface.toml` by
`backend/scripts/gen_query_surface.py` and held by `scripts/check_generated.py` (INV-19): the `r_<name>` view of every
table, with the columns marked `user_sql = true`, each with its type, format, meaning and sign convention.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["SurfaceColumn", "SurfaceTable"]


@dataclass(frozen=True, slots=True)
class SurfaceColumn:
    name: str
    type: str
    format: str
    meaning: str
    sign: str | None


@dataclass(frozen=True, slots=True)
class SurfaceTable:
    name: str
    row: str
    columns: tuple[SurfaceColumn, ...]
