"""A secret never shows its value by accident (A-email-import B.2 "Typing", T23; ADR-0021; INV-23; S1506).

Spec: a password is a `Secret` from the request to the one place that sends it. Its `repr`, `str`, `format`, a log's
`%s`, JSON encoding, pickling and copying never give the value; only `reveal()` does. It is not a `str`, so it is never
passed as text by accident, and it cannot be changed after it is made.
"""

from __future__ import annotations

import copy
import json
import pickle
from collections.abc import Callable

import pytest

from app.domain.text import Secret

pytestmark = [pytest.mark.cap("CAP-WS-SECRETS")]

VALUE = "pw-invented-for-tests"


def test_reveal_gives_the_value() -> None:
    assert Secret(VALUE).reveal() == VALUE


SHOWN: list[Callable[[Secret], str]] = [
    lambda s: repr(s),
    lambda s: str(s),
    lambda s: f"{s}",
    lambda s: f"{s!r}",
    lambda s: f"{s:>40}",
    lambda s: "%s %r" % (s, s),  # noqa: UP031 (the logging module's own form)
    lambda s: repr([s, {"k": s}]),
]


@pytest.mark.parametrize("shown", SHOWN)
def test_no_text_form_shows_the_value(shown: Callable[[Secret], str]) -> None:
    text = shown(Secret(VALUE))
    assert VALUE not in text
    assert "<secret>" in text


def test_json_and_pickle_refuse_it() -> None:
    with pytest.raises(TypeError):
        json.dumps({"password": Secret(VALUE)})
    with pytest.raises(TypeError):
        pickle.dumps(Secret(VALUE))


def test_a_copy_is_the_same_secret_and_shows_nothing() -> None:
    s = Secret(VALUE)
    assert copy.copy(s).reveal() == VALUE
    assert copy.deepcopy(s).reveal() == VALUE


def test_it_is_not_text_and_cannot_be_changed() -> None:
    s = Secret(VALUE)
    assert not isinstance(s, str)
    with pytest.raises(AttributeError):
        s.value = "other"
    with pytest.raises(AttributeError):
        s._Secret__value = "other"  # noqa: S105  privacy-scan: allow secret-entropy (an invented value)
    assert s.reveal() == VALUE
    assert not hasattr(s, "__dict__")


def test_equal_values_are_equal_and_a_secret_is_no_dict_key() -> None:
    assert Secret(VALUE) == Secret(VALUE)
    assert Secret(VALUE) != Secret("pw-other")
    with pytest.raises(TypeError):
        hash(Secret(VALUE))


def test_only_text_is_kept() -> None:
    with pytest.raises(TypeError):
        Secret(b"bytes")  # type: ignore[arg-type]
