"""The kernel's staged-state bounds (`app.platform.staged`; shared-layer §2.8, B-J12; BL-0498 part 2; S0307).

Spec: every family's bound is declared once; the window holds one import, an AI client four imports and, counted
apart, four reconciliations; a client's threads share its count.
"""

from __future__ import annotations

import pytest

from app.platform.callers import Caller
from app.platform.staged import BOUNDS, bound_for, count_key


def test_the_bounds_are_declared_once_per_family() -> None:
    assert [b.family for b in BOUNDS] == ["import", "reconcile", "transactions-draft"]


@pytest.mark.parametrize(
    ("family", "owner", "bound"),
    [
        ("import", Caller("window"), 1),
        ("import", Caller("agent", "Claude Desktop", "c1"), 4),
        ("import", Caller("assistant", None, "c1"), 4),
        ("reconcile", Caller("agent", "Claude Desktop"), 4),
        ("reconcile", Caller("window"), None),
        ("transactions-draft", Caller("window"), 1),  # S1012: one kept draft per workspace
        ("transactions-draft", Caller("agent", "Claude Desktop", "c1", "AbCdEfGh-_1"), 1),  # one staged draft
    ],
)
def test_each_callers_bound(family: str, owner: Caller, bound: int | None) -> None:
    assert bound_for(family, owner) == bound


def test_an_undeclared_family_has_no_bound_of_its_own() -> None:
    with pytest.raises(LookupError):
        bound_for("drafts", Caller("window"))


def test_a_keys_threads_and_names_share_one_count_and_keys_count_apart() -> None:
    """S1006: the count is the key's (design S-K §10), whatever name the key has or the app claims; another key with
    the same name counts apart. Must not pass: a count by name."""
    a1 = count_key(Caller("agent", "Claude Desktop", "c1", "AbCdEfGh-_1"))
    a2 = count_key(Caller("agent", "Claude Desktop", "c2", "AbCdEfGh-_1"))
    renamed = count_key(Caller("agent", "Ledger helper", "c1", "AbCdEfGh-_1"))
    assert a1 == a2 == renamed
    assert a1 != count_key(Caller("agent", "Claude Desktop", "c1", "ZyXwVuTs012"))
    assert a1 != count_key(Caller("agent", "Claude Desktop", "c1"))
    assert count_key(Caller("window")) == ("window", None)


def test_s1048_the_assistants_sessions_count_apart_from_the_windows() -> None:
    """S1048 (BL-1138; verifier F3, mutant M16): the built-in assistant is an AI caller (`is_ai_caller`), so its
    sessions fall in its kind's count, never in the window's one."""
    assert count_key(Caller("assistant", None, "chat-1")) == ("assistant", None)
    assert count_key(Caller("assistant", None, "chat-1")) != count_key(Caller("window"))
