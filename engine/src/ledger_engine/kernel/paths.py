"""`canonical_path` and `path_key` as values (`design/specs/engine-jobs.md` §6.3; S0060). Pure.

`path_key` is the identity of every fingerprint entry, journal match and registry deduplication: the canonical
spelling of the deepest existing ancestor joined with the rest as written, each component folded by the rule of the
directory that holds it (macOS: NFD always, plus `casefold` on a case-insensitive volume; Windows: ordinal upper case
unless the folder is case-sensitive, its root among the components: S0127), joined as this OS joins a path
(`ledger_engine.fs.pathmodel`). So the key of a path does
not depend on whether its file exists: an absent `Prices.beancount` and the file a save then creates as
`prices.beancount` on a case-insensitive volume have one key. Python's folding can only merge names a volume keeps
apart, never split names it treats as one (§15: it fails closed).
"""

from __future__ import annotations

from typing import Final

from ledger_engine.fs.pathmodel import host
from ledger_engine.fs.port import MalformedPathError, Resolved, fold

__all__ = ["ENCRYPTED_SUFFIXES", "canonical_path", "fold", "path_key"]

ENCRYPTED_SUFFIXES: Final = (".gpg", ".asc")
"""A file Finzytrack never edits, writes or loads into a candidate (ADR-0059; any letter case: compare the name's
`lower()`): the one definition (S1019, BL-1034; broad review R-48), read by the overlay's candidate rule, the
save's step 0, the writer's check of a resolved name and the splicer. Beancount-free, so the writer imports it
without loading Beancount."""


def canonical_path(resolved: Resolved) -> str:
    """The canonical path: the existing part's stored spelling, then the rest as written."""
    return host().join(resolved.existing + resolved.rest)


def path_key(resolved: Resolved) -> str:
    """The key: every component of the canonical path folded by its rule."""
    parts = resolved.existing + resolved.rest
    if len(resolved.rules) != len(parts):
        raise MalformedPathError("one_rule_per_component")
    return host().join([fold(p, r) for p, r in zip(parts, resolved.rules, strict=True)])
