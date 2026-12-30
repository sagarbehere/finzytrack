"""Tier 1's adapter until Settings → Categories exists (L-assistant CR1; CR3a connects its rules here)."""

from __future__ import annotations

from collections.abc import Sequence

from app.categorizer.core.suggest import RuleMatch
from app.domain.text import UntrustedText

__all__ = ["NoCategoryRules"]


class NoCategoryRules:
    """No rules: every line goes on to "last time"."""

    __slots__ = ()

    def matching(self, payee: UntrustedText | None, narration: UntrustedText) -> Sequence[RuleMatch]:
        return ()
