"""What a card calls an account (B-boards "Account names on cards", B.8 item 19 (b); S2539, BC12c).

- **The label** is the account's `display-name` when its own `open` has one, else its path below its root:
  `Insurance:Health` for `Expenses:Insurance:Health`. The path and its segments come from the engine's account grammar
  through the mirror (EP-23): nothing here, nor anywhere in `app`, takes a name apart.
- **Its parts** are the label cut where it may stand on two lines: the path's segments, or the one text of a
  `display-name`.
- **An account's own postings beside the accounts under it** are `<label> itself` (`Car itself`): the bare `Car` reads
  as all of it.
- **No answer is None**: the full name is then all there is. Two accounts may have one label; only the full name tells
  them apart, and nothing is added to a label to do so.
Pure.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.domain.invisible import shows_nothing

__all__ = ["AccountLabel", "AccountPath", "itself", "label_of"]


@dataclass(frozen=True, slots=True)
class AccountPath:
    """An account's path below its root and its segments, as the engine gives them."""

    text: str
    segments: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AccountLabel:
    text: str
    parts: tuple[str, ...]


def label_of(path: AccountPath | None, display_name: str | None) -> AccountLabel | None:
    """The label of the account at `path`; a `display_name` that shows nothing is none."""
    if display_name is not None and not shows_nothing(display_name):
        return AccountLabel(display_name, (display_name,))
    return None if path is None else AccountLabel(path.text, path.segments)


def itself(label: AccountLabel) -> AccountLabel:
    """The label of the account's own postings, without those of the accounts under it."""
    return AccountLabel(f"{label.text} itself", (*label.parts[:-1], f"{label.parts[-1]} itself"))
