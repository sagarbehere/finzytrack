"""The institution of an account: the one resolver (I-investments §1 "An institution, and how holdings are grouped",
B.2a's atom; [OMR-1], [R3-D1], [JR2-T22]; ADR-0026 (6); BL-0659; S3001). Pure.

An institution is where an account is held and who sends its statement. **The rule, the only one:** an account
belongs to the institution named by the `institution` fact on its own `open`, or on the `open` of the nearest account
above it that has one (inherited down the tree). Nothing else decides: no parent-account rule, no account's own
segment, never a name (INV-15; the owner: stated facts over guessing). Holdings' sections (`investments.holdings`)
and the dashboards' `institution` dimension call this one function, so the two never group differently.

- The name is the fact's text with the spaces around it trimmed, its case kept ("Harbor" and "harbor" are two
  names); a fact whose text is empty once trimmed names nothing, so the search goes on above it (ADR-0026's rule for
  an empty declaration).
- "Above" is the account tree's parent as the mirror reads it (`Assets:US:Harbor:VOO` → `Assets:US:Harbor` →
  `Assets:US` → `Assets`; `app.mirror.listing`'s `_parents`, the build's account grammar, EP-23): the caller passes
  each name's direct parent, never a name taken apart here. Only an account with an `open` can carry a fact, so
  `facts` holds the declared accounts'.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

__all__ = ["Institution", "institution_of"]


@dataclass(frozen=True, slots=True)
class Institution:
    """An account's institution: its name, and the account whose `open` carries the fact (the account itself or the
    nearest one above it)."""

    name: str
    written_on: str


def institution_of(account: str, facts: Mapping[str, str], parent: Mapping[str, str | None]) -> Institution | None:
    """The institution of `account` (the module's rule), or None: `facts` maps each account whose `open` carries an
    `institution` to its value as written, `parent` each name of the tree to its direct parent (None, or absent: a
    root)."""
    name: str | None = account
    while name is not None:
        value = facts.get(name)
        if value is not None and (text := value.strip()):
            return Institution(text, name)
        name = parent.get(name)
    return None
