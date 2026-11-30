"""The words of the switcher's list (S0196, BL-0342): one home for each status's text (INV-12; the screens show the
server's words). The owner's words on the switch mock-up (board "1 · Before", frame "1 · The switcher"; owner,
2026-11-30: "The rest looks good"). Pure.
"""

from __future__ import annotations

from typing import Final, Literal

type Status = Literal["open_now", "available", "unavailable", "blocked"]
"""A registered workspace's status in the list (`app.workspaces.listing.status_of` says how each is judged)."""

STATUSES: Final[tuple[Status, ...]] = ("open_now", "available", "unavailable", "blocked")


def status_text(status: Status) -> str:
    """The words of `status`."""
    match status:
        case "open_now":
            return "Open now"
        case "available":
            return "Available"
        case "unavailable":
            return "Unavailable"
        case "blocked":
            return "Blocked"
