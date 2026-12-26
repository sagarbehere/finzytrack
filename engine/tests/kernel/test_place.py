"""The one home of an entry's place (S1019, BL-1034; broad review R-47, A-11): every reader of the `filename` and
`lineno` metadata, each rule named, on the values a ledger can hold there. Beancount sets them on every entry and
posting; a user's own `lineno:` or `filename:` metadata line replaces them (a number is a `Decimal`, `TRUE` a bool:
checked against Beancount's parser below)."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal

import pytest
from beancount.parser import parser

from ledger_engine.kernel import place
from ledger_engine.kernel.place import Place

OWN = {"filename": "/L/main.bean", "lineno": 3}
USER_NUMBER = {"filename": "/L/main.bean", "lineno": Decimal(7)}
USER_FRACTION = {"filename": "/L/main.bean", "lineno": Decimal("7.5")}
USER_TRUE = {"filename": "/L/main.bean", "lineno": True}
USER_FILE = {"filename": Decimal(5), "lineno": 3}
NO_LINE = {"filename": "/L/main.bean"}
NO_FILE = {"lineno": 3}
FALSE_LINE = {"filename": "/L/main.bean", "lineno": 0}


def test_a_users_lineno_and_filename_lines_replace_beancounts_own() -> None:
    """The values the rules below are held to are what Beancount's parser gives."""
    text = "2024-01-01 open Assets:A\n  lineno: TRUE\n\n2024-01-02 open Assets:B\n  lineno: 7\n  filename: 5\n"
    entries, _, _ = parser.parse_string(text, "/L/main.bean")
    assert [e.meta["lineno"] for e in entries] == [True, Decimal(7)]
    assert entries[1].meta["filename"] == Decimal(5)


@pytest.mark.parametrize(
    ("meta", "expected"),
    [
        (OWN, Place("/L/main.bean", 3)),
        (FALSE_LINE, Place("/L/main.bean", 0)),  # Beancount's documents step gives line 0
        (USER_NUMBER, None),
        (USER_TRUE, None),  # a bool is an int to Python, never a line
        (USER_FILE, None),
        (NO_LINE, None),
        (NO_FILE, None),
        ({}, None),
        (None, None),
    ],
)
def test_place_of_is_beancounts_own_place_or_none(meta: Mapping[str, object] | None, expected: Place | None) -> None:
    assert Place.of(meta) == expected


@pytest.mark.parametrize(
    ("meta", "expected"),
    [(OWN, 3), (USER_FILE, 3), (USER_NUMBER, None), (USER_TRUE, None), (NO_LINE, None), (None, None)],
)
def test_lineno_is_beancounts_own_line_whatever_the_file(
    meta: Mapping[str, object] | None, expected: int | None
) -> None:
    assert place.lineno(meta) == expected


@pytest.mark.parametrize(
    ("meta", "expected"),
    [
        (OWN, ("/L/main.bean", 3)),
        (USER_NUMBER, ("/L/main.bean", Decimal(7))),
        (USER_TRUE, ("/L/main.bean", True)),
        (USER_FILE, (Decimal(5), 3)),
        ({"filename": "/f", "lineno": [1]}, None),  # unhashable: only a plugin can put one there
        (NO_LINE, None),
        (NO_FILE, None),
        (None, None),
    ],
)
def test_key_is_the_raw_pair_as_an_identity(meta: Mapping[str, object] | None, expected: object) -> None:
    assert place.key(meta) == expected


@pytest.mark.parametrize(
    ("meta", "expected"),
    [
        (OWN, ("/L/main.bean", 3)),
        (USER_FRACTION, ("/L/main.bean", 7)),  # stated limit: a user's fraction is cut
        (USER_FILE, ("5", 3)),
        (NO_LINE, ("/L/main.bean", 0)),
        (NO_FILE, None),
        ({"filename": None, "lineno": 3}, None),
        (None, None),
    ],
)
def test_location_is_the_pad_pairings_lossy_pair(meta: Mapping[str, object] | None, expected: object) -> None:
    assert place.location(meta) == expected


def test_line_is_a_parsed_entrys_line_a_users_number_included() -> None:
    assert [place.line(m) for m in (OWN, USER_NUMBER, USER_FRACTION, USER_TRUE)] == [3, 7, 7, 1]
    with pytest.raises(KeyError):
        place.line(NO_LINE)
