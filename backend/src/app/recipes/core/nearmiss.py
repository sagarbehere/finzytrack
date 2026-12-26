"""The near-miss rule for an unknown key (B-core B.2 M15, B.3 stage 2; [RR-F18]; S2500).

A key is a near-miss of an allowed key when their edit distance (Levenshtein: one letter added, removed or changed) is
at most 1 for an unknown key of four letters or fewer, and at most 2 for a longer one; the suggestion is the single
closest allowed key, and a tie at the closest distance is no near-miss (two equally likely meanings are not guessed).
In a version 3 document a near-miss is still an error, with its suggestion (F18); only a version 2 file's near-miss is
a warning (the upgrader, BC3a).
"""

from __future__ import annotations

from collections.abc import Iterable

__all__ = ["distance", "near_miss"]


def distance(a: str, b: str) -> int:
    """The Levenshtein distance of `a` and `b`."""
    if len(a) < len(b):
        a, b = b, a
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb)))
        previous = current
    return previous[-1]


def near_miss(key: str, allowed: Iterable[str]) -> str | None:
    """The one allowed key `key` was most likely meant as, or None (the module's docstring)."""
    limit = 1 if len(key) <= 4 else 2
    best: list[str] = []
    best_distance = limit + 1
    for candidate in allowed:
        if abs(len(key) - len(candidate)) > limit:
            continue  # the distance is at least the difference in length: linear in a long key (S2500 V1-F1)
        d = distance(key, candidate)
        if d < best_distance:
            best, best_distance = [candidate], d
        elif d == best_distance:
            best.append(candidate)
    return best[0] if len(best) == 1 and best_distance <= limit else None
