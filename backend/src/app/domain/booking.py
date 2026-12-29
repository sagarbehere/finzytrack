"""Beancount's booking methods, as an account's `open` or `option "booking_method"` names them (A-accounts G3, MR3-21;
ADR-0031; S0327).

The names are Beancount's own (its `Booking` enum, pinned by `tests/metadata/test_vocabulary_engine.py`, which asks
Beancount in the engine's interpreter: the main sidecar never imports it, ADR-0054); this module adds only the one
plain line each form shows, and why a method cannot be used. AVERAGE is listed but unavailable: Beancount 3 refuses
it on every reduction ("AVERAGE method is not supported"); its words name no tool ("Average cost is not offered:
Finzytrack keeps each lot's own cost.", I-investments [RR-T19], BL-2000). Nothing here refuses a method an `open`
names: Beancount's parser decides that (S0326).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

__all__ = ["METHODS", "BookingMethod", "method_named"]


@dataclass(frozen=True, slots=True)
class BookingMethod:
    """One method: its name as Beancount writes it, one plain line, and why it cannot be used (None: it can)."""

    method: str
    line: str
    why_not: str | None = None


METHODS: Final[tuple[BookingMethod, ...]] = (
    # TODO(BL-0591): Beancount books an unnamed sale of every matching lot; this line and the spec change together.
    BookingMethod("STRICT", "A sale must name its lot when more than one could match."),
    BookingMethod("STRICT_WITH_SIZE", "Like STRICT, but a lot of exactly the sold size is taken."),
    BookingMethod("NONE", "No lot matching: a sale may leave mixed lots, and gains are not tracked."),
    BookingMethod(
        "AVERAGE",
        "Sell at the average cost of all lots.",
        "Average cost is not offered: Finzytrack keeps each lot's own cost.",
    ),
    BookingMethod("FIFO", "Sell the oldest lots first."),
    BookingMethod("LIFO", "Sell the newest lots first."),
    BookingMethod("HIFO", "Sell the lots with the highest cost first."),
)
"""Every method of Beancount's `Booking`, in its order."""


def method_named(name: str) -> BookingMethod | None:
    """The method `name` names exactly, or None."""
    return next((m for m in METHODS if m.method == name), None)
