"""The counted guards' own tools (S1533): each kind of work costs its steps, a quadratic one fails the rule and its
linear twin passes, and what has no rule is refused (`tests.counted_steps`, `tests.regex_steps`)."""

from __future__ import annotations

import re

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tests import regex_steps
from tests.counted_steps import CountedCode, Growth, Uncounted

KINDS = {
    "a loop in a loop": ("for i, _ in enumerate(t):\n  for _ in range(i): pass", "for _ in t: pass"),
    "a while loop": ("i = 0\nwhile i < len(t) * len(t): i += 1", "i = 0\nwhile i < len(t): i += 1"),
    "a comprehension": ("[0 for _ in t for _ in t]", "[0 for _ in t]"),
    "a slice": ("for i in range(len(t)): t[i:]", "for i in range(len(t)): t[i:i + 9]"),
    "a find from the start": ("for i in range(len(t)): t.find('z')", "for i in range(len(t)): t.find('a', i)"),
    "a count": ("for i in range(len(t)): t.count('a', 0, i)", "for i in range(len(t)): t.count('a', i, i + 2)"),
    "a replace": ("for _ in t: t.replace('b', 'c')", "t.replace('b', 'c')"),
    "in a text": ("for _ in t: 'z' in t", "for _ in t: 'a' in t"),
    "in a list": ("x = list(t)\nfor _ in t: 'z' in x", "x = set(t)\nfor _ in t: 'z' in x"),
    "two texts compared": ("u = t + ''\nfor _ in t: u == t", "for _ in t: t == 'ab'"),
    "a text grown": ("s = ''\nfor c in t: s += c", "s = []\nfor c in t: s += [c]"),
    "a text joined": ("s = ''\nfor c in t: s = s + c", "s = []\nfor c in t: s.append(c)\n''.join(s)"),
    "an f-string": ("for _ in t: f'{t}'", "for c in t: f'{c}'"),
    "a list popped from its front": ("x = list(t)\nwhile x: x.pop(0)", "x = list(t)\nwhile x: x.pop()"),
    "a list cut at its front": ("x = list(t)\nwhile x: del x[0]", "x = {c: 0 for c in t}\nfor c in t: x[c] = 1"),
    "a display unpacked": ("for _ in t: [*t]", "[*t]"),
    "a sort": ("for _ in t: sorted(t)", "sorted(t, key=lambda c: c)"),
    "a call no rule names": ("import zlib\nfor _ in t: zlib.crc32(b)", "import zlib\nzlib.crc32(b)"),
    "a tree walked": (
        "from xml.etree.ElementTree import Element, SubElement\ne = Element('a')\n"
        "for _ in t: SubElement(e, 'b')\nfor _ in t: e.find('c')",
        "from xml.etree.ElementTree import Element\ne = Element('a')\nfor _ in t: e.append(Element('b'))\ne.find('c')",
    ),
    "a pattern that backtracks": (
        "import re\nre.compile('a*a*b').search(t[:60])\nre.compile('a+b').search(t)",
        "import re\nre.compile('a+b').match(t)",
    ),
}


def growth(body: str) -> Growth:
    counted = CountedCode()
    lines = body.replace("\n", "\n  ")
    read = counted.written(f"def read(t):\n  b = t.encode()\n  {lines}\n").read
    return counted.growth(read, lambda n: "a" * n, 300)


@pytest.mark.parametrize("kind", sorted(KINDS))
def test_each_kind_of_work_is_counted(kind: str) -> None:
    quadratic, linear = KINDS[kind]
    assert growth(quadratic).verdict == "steeper"
    assert growth(linear).verdict == "linear", growth(linear)


def test_an_input_the_reader_stops_reading_is_refused() -> None:
    assert growth("for _ in t[:400]: pass").verdict == "flatter"


@pytest.mark.parametrize(
    ("steps", "verdict"),
    [
        ((1000, 1100, 1300), "linear"),  # a fixed part hides nothing
        ((1000, 1100, 1309), "linear"),
        ((1000, 1100, 1310), "steeper"),
        ((1000, 1100, 1290), "linear"),
        ((1000, 1100, 1289), "flatter"),
        ((1000, 1000, 1000), "flatter"),
        ((1000, 1100), "steeper"),  # the count stopped at its bound
    ],
)
def test_the_rules_bounds_are_the_specified_ones(steps: tuple[int, ...], verdict: str) -> None:
    """2.1 and 1.9 (S1533): a linear reader gives 2, a quadratic one 4."""
    assert Growth(steps).verdict == verdict


@pytest.mark.parametrize(
    "body",
    [
        pytest.param("import textwrap\ntextwrap.dedent(t)", id="called"),
        pytest.param("import textwrap\nsorted([t], key=textwrap.dedent)", id="given-to-c"),
        pytest.param("import string\nstring.Formatter().format(t)", id="a-method"),
        pytest.param("import collections\ncollections.UserString(t)", id="a-class"),
        pytest.param("import functools, textwrap\nfunctools.partial(textwrap.dedent, t)()", id="a-partial"),
        pytest.param("import re\nre.sub('a', 'b', t)", id="re-by-its-module"),
    ],
)
def test_python_that_is_not_counted_is_refused(body: str) -> None:
    with pytest.raises(Uncounted):
        growth(body)


def steps(pattern: re.Pattern[str], method: str, text: str) -> int:
    taken: list[int] = []
    regex_steps.steps(pattern, method, text, 0, len(text), taken.append)
    return sum(taken)


PATTERNS = [
    *(r"a*b", r"(a|ab)(c|bcd)(d*)", r"(a*)*b", r"(a|b)*?c", r"a{2,3}b?", r"(?:a{0,2}b){1,3}", r"(a)(?:x\1)?", r"a??b"),
    *(
        r"(?<=a)b",
        r"(?<![ab])c",
        r"(?=ab)a",
        r"(?!ab)a",
        r"^a|b$",
        r"\Aa|b\Z",
        r"[^ab]+",
        r"[a-c\d]+\s",
        r".+b",
        r"(a?)*?b",
    ),
    *(r"(?i:AB)c", r"(?s:.)b", r"(?m:^)a", r"(?m:b$)", r""),
]


@given(
    st.sampled_from(PATTERNS),
    st.sampled_from(["match", "fullmatch", "search", "finditer"]),
    st.text("abcdxAB1 \n", max_size=12),
)
def test_the_counted_match_answers_as_re_does(pattern: str, method: str, text: str) -> None:
    """`steps` compares every answer, groups included, with `re`'s and raises `WrongAnswer` when they differ."""
    assert steps(re.compile(pattern), method, text) > 0


def test_a_match_that_is_not_res_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:

    def nothing(*_: object) -> None:
        return None

    monkeypatch.setattr("tests.regex_steps._Matcher.run", nothing)
    with pytest.raises(regex_steps.WrongAnswer):
        steps(re.compile("a"), "match", "a")


@pytest.mark.parametrize(
    ("pattern", "power"),
    [("a+b", 2), ("a*a*a*b", 4), ("a+", 1), (r"[^b]*", 1)],
    ids=["square", "fourth", "run", "class"],
)
def test_backtracking_costs_its_power_of_the_length(pattern: str, power: int) -> None:
    """`a+b` sought in n times `a` fails from each place after each length, n * n / 2; each further `a*` is one power
    more; a run taken whole is one scan."""
    small, large = (steps(re.compile(pattern), "search", "a" * n) for n in (32, 64))
    assert 2 ** (power - 0.5) < large / small < 2 ** (power + 0.5)
