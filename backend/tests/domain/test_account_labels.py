"""`app.domain.account_labels`: a card's name for an account (S2539, BC12c; B-boards "Account names on cards"; M10)."""

from __future__ import annotations

import pytest

from app.domain.account_labels import AccountLabel, AccountPath, itself, label_of

pytestmark = pytest.mark.cap("CAP-DASH-LEDGER-STEP")

HEALTH = AccountPath("Insurance:Health", ("Insurance", "Health"))


def test_the_path_is_the_label_and_its_segments_the_parts() -> None:
    assert label_of(HEALTH, None) == AccountLabel("Insurance:Health", ("Insurance", "Health"))


def test_a_display_name_is_the_whole_label_and_its_one_part() -> None:
    assert label_of(HEALTH, "Family cover: 2026") == AccountLabel("Family cover: 2026", ("Family cover: 2026",))
    assert label_of(None, "Everything") == AccountLabel("Everything", ("Everything",))


@pytest.mark.parametrize("blank", ["", " ", "\n\t", "\u00a0", "\u200b", "\ufeff", " \u2060\u00ad "])
def test_a_blank_display_name_is_none(blank: str) -> None:
    assert label_of(HEALTH, blank) == label_of(HEALTH, None)
    assert label_of(None, blank) is None


def test_a_name_with_something_to_see_is_kept_as_written() -> None:
    """A joiner inside a name is part of how it is written."""
    for name in ("\u200bCar", "\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645", "  pad  "):
        assert label_of(HEALTH, name) == AccountLabel(name, (name,))


def test_nothing_known_is_no_label() -> None:
    assert label_of(None, None) is None


def test_an_accounts_own_postings_are_itself_in_the_last_part() -> None:
    label = label_of(AccountPath("Food:Groceries", ("Food", "Groceries")), None)
    assert label is not None
    assert itself(label) == AccountLabel("Food:Groceries itself", ("Food", "Groceries itself"))
