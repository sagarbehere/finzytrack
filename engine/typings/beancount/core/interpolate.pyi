# Beancount 3.2.3 (re-read in S0213) beancount/core/interpolate.py: the names the engine uses (S0049).
from collections.abc import Mapping
from decimal import Decimal
from typing import Any, Literal

from beancount.core.data import Posting
from beancount.core.inventory import Inventory
from beancount.utils.defdict import ImmutableDictWithDefault

AUTOMATIC_META: str

def infer_tolerances(
    postings: list[Posting],
    options_map: dict[str, Any],
    use_cost: bool | None = None,
    mode: Literal["max", "min"] = "max",
) -> ImmutableDictWithDefault: ...
def compute_residual(postings: list[Posting]) -> Inventory: ...
def quantize_with_tolerance(tolerances: Mapping[str, Decimal], currency: str, number: Decimal) -> Decimal: ...
