"""The pristine rule's canonical text (B-core B.10 "Pristine", the owner's rule [OWN-PRISTINE], [OWN-THEMES]; B.15's
"BC4's must-not-pass tests"; T19; S2505).

Spec: a file equals a shipped version when, parsed as JSON as written (before any upgrade), it equals it ignoring only
whitespace and the order of keys in an object. A number is compared as its written text (`1.10` and `1.1` differ, so
do `100` and `1e2`); a string exactly as parsed (escapes decoded, no Unicode normalising); list order kept; a key
written twice makes the file edited; a value's type counts; a file that does not parse is edited. Each test fails on a
producer that compares too loosely (bytes, parsed numbers, normalised strings, sorted lists, last-key-wins).
"""

from __future__ import annotations

import json

import pytest

from app.recipes.core.canonical import canonical

pytestmark = [pytest.mark.cap("CAP-DASH-SEED-FIX")]

SHIPPED = (
    b'{"schemaVersion": 3, "id": "travel", "title": "Travel", "bound": 1.1, "big": 1e2, "colour": "purple",'
    b' "name": "Cafe\\u0301", "flag": true,'
    b' "widgets": [{"id": "a", "title": "A"}, {"id": "b", "title": "B"}]}'
)


def same(a: bytes, b: bytes) -> bool:
    ca, cb = canonical(a), canonical(b)
    return ca is not None and ca == cb


def doc(**changes: object) -> bytes:
    """The shipped file re-written with other spacing, CRLF line ends and keys in another order, then `changes`."""
    value = json.loads(SHIPPED)
    value.update(changes)
    items = list(reversed(list(value.items())))
    body = ",\r\n    ".join(f"{json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}" for k, v in items)
    return ("{\r\n    " + body + "\r\n}\r\n").encode()


def test_spacing_line_ends_and_key_order_are_not_an_edit() -> None:
    assert doc() != SHIPPED  # a bytes comparison would call this edited
    # json.dumps writes 1.1 and 100.0 from the parsed floats: write the numbers as the shipped file has them
    text = doc().decode().replace("100.0", "1e2")
    assert same(text.encode(), SHIPPED)


def test_nested_key_order_is_not_an_edit() -> None:
    a = b'{"w": [{"x": 1, "y": {"p": 1, "q": 2}}]}'
    b = b'{ "w" : [ { "y" : { "q" : 2 , "p" : 1 } , "x" : 1 } ] }'
    assert same(a, b)


@pytest.mark.parametrize(("shipped", "file"), [(b"1.1", b"1.10"), (b"1e2", b"100"), (b"1e2", b"1E2"), (b"0", b"-0")])
def test_a_number_is_compared_as_its_written_text(shipped: bytes, file: bytes) -> None:
    assert json.loads(shipped) == json.loads(file)  # equal as parsed numbers: such a comparison would miss the edit
    assert not same(b'{"n": ' + shipped + b"}", b'{"n": ' + file + b"}")


def test_another_text_is_an_edit() -> None:
    assert not same(SHIPPED, SHIPPED.replace(b'"purple"', b'"blue"'))


def test_a_composed_letter_where_the_shipped_one_is_decomposed_is_an_edit() -> None:
    composed = SHIPPED.replace(b"Cafe\\u0301", "Café".encode())
    assert not same(SHIPPED, composed)  # a Unicode-normalising comparison would call these equal


def test_an_escape_and_the_letter_it_names_are_the_same_text() -> None:
    assert same(b'{"t": "\\u00e9"}', '{"t": "é"}'.encode())
    assert same(SHIPPED, SHIPPED.replace(b"Cafe\\u0301", "Cafe\u0301".encode()))


def test_the_same_widgets_in_another_order_is_an_edit() -> None:
    swapped = SHIPPED.replace(
        b'{"id": "a", "title": "A"}, {"id": "b", "title": "B"}', b'{"id": "b", "title": "B"}, {"id": "a", "title": "A"}'
    )
    assert swapped != SHIPPED
    assert not same(SHIPPED, swapped)


def test_a_key_written_twice_is_an_edit_even_when_the_last_value_is_the_shipped_one() -> None:
    twice = SHIPPED.replace(b'"colour": "purple"', b'"colour": "blue", "colour": "purple"')
    assert json.loads(twice) == json.loads(SHIPPED)  # a parse that keeps the last value would call this equal
    assert canonical(twice) is None
    assert not same(SHIPPED, twice)


def test_a_nested_key_written_twice_is_an_edit() -> None:
    assert canonical(b'{"w": [{"id": "a", "id": "a"}]}') is None


@pytest.mark.parametrize(
    ("shipped", "file"), [(b"true", b'"true"'), (b"1", b'"1"'), (b"null", b'"null"'), (b"[]", b"{}")]
)
def test_a_value_of_another_type_is_an_edit(shipped: bytes, file: bytes) -> None:
    assert not same(b'{"v": ' + shipped + b"}", b'{"v": ' + file + b"}")


@pytest.mark.parametrize(
    "data",
    [
        b'{"schemaVersion": 3,',  # cut
        b"",
        b'{"n": NaN}',  # Python's reader takes it; JSON has no NaN
        b'{"n": Infinity}',
        b'\xef\xbb\xbf{"n": 1}',  # a byte-order mark: not JSON text
        b'{"t": "\xff"}',  # not UTF-8
        b'{"n": 1} {"n": 1}',  # two values
        pytest.param(b"[" * 100_000 + b"]" * 100_000, id="deep-parse"),  # past Python's own recursion
        pytest.param(b"[" * 65 + b"]" * 65, id="deep-65"),  # past MAX_DEPTH
    ],
)
def test_a_file_that_does_not_parse_is_edited(data: bytes) -> None:
    assert canonical(data) is None


def test_the_canonical_text_is_stable_and_compact() -> None:
    assert canonical(b'{ "b" : [1.10, "x", true, null], "a" : {"d": -0, "c": 1e2} }') == (
        '{"a":{"c":1e2,"d":-0},"b":[1.10,"x",true,null]}'
    )
    assert canonical('{"t": "é\\n\\"", "é": 1}'.encode()) == '{"t":"\\u00e9\\n\\"","\\u00e9":1}'


def test_keys_sort_by_their_text_whatever_their_escapes() -> None:
    assert canonical(b'{"\\u0062": 1, "a": 2}') == canonical(b'{"a": 2, "b": 1}')


def test_themes_follow_the_same_rule() -> None:
    theme = b'{"id": "quiet-slate", "version": 1, "brand": {"light": "#4A6FA5"}, "categorical": ["#111111", "#222222"]}'
    respaced = (
        b'{\n  "categorical": [ "#111111", "#222222" ],\n  "brand": { "light": "#4A6FA5" },\n'
        b'  "version": 1,\n  "id": "quiet-slate"\n}\n'
    )
    assert same(theme, respaced)
    assert not same(theme, theme.replace(b"#4A6FA5", b"#4a6fa5"))  # a comparison that lower-cases strings fails
    assert not same(theme, theme.replace(b'"#111111", "#222222"', b'"#222222", "#111111"'))  # one that sorts lists
