"""The counted guards' own tools (S1533): each kind of work costs its steps, a quadratic one fails the rule and its
linear twin passes, and what has no rule is refused (`tests.counted_steps`, `tests.regex_steps`)."""

from __future__ import annotations

import _ast
import ast
import re

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tests import regex_steps
from tests.counted_steps import CountedCode, Growth, Uncounted

KINDS = {
    "a loop in a loop": ("for i, _ in enumerate(t):\n  for _ in range(i): pass", "for _ in t: pass"),
    "a while loop": ("i = 0\nwhile i < len(t) * len(t) // 16: i += 1", "i = 0\nwhile i < len(t): i += 1"),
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
    "a dict copied": (
        "d = {}\nfor i, _ in enumerate(t): d = {**d, i: 0}",
        "d = {}\nfor i, _ in enumerate(t): d[i] = 0",
    ),
    "two dicts joined": (
        "d = {}\nfor i, _ in enumerate(t): d = d | {i: 0}",
        "d = {}\nfor i, _ in enumerate(t): d |= {i: 0}",
    ),
    "two sets joined": (
        "d = frozenset()\nfor i, _ in enumerate(t): d = d | {i}",
        "d = set()\nfor i, _ in enumerate(t): d.add(i)",
    ),
    "a set less another": (
        "d = set(range(len(t)))\nfor _ in t: d - {1}",
        "d = set(range(len(t)))\nfor i, _ in enumerate(t): d.discard(i)",
    ),
    "two lists compared": ("x = list(t)\ny = list(t)\nfor _ in t: x == y", "x = list(t)\nfor _ in t: x == ['b']"),
    "two texts ordered": ("u = t + 'b'\nfor _ in t: t < u", "for c in t: c < t"),
    "a chain of comparisons": ("u = t + ''\nfor _ in t: t == u == t", "for c in t: 'a' <= c <= 'z'"),
    "the rest unpacked": ("x = list(t)\nwhile x: _, *x = x", "for c in t: a, b = c, c"),
    "the rest in a loop's target": ("for _ in t:\n  for a, *b in [t]: pass", "for a, *b in [t]: pass"),
    "the rest in a pattern": (
        "x = list(t)\nfor _ in t:\n    match x:\n      case [_, *r]: pass",
        "for c in t:\n    match c:\n      case 'a': pass",
    ),
    "a dict's values summed": (
        "d = dict.fromkeys(range(len(t)), 1)\nfor _ in t: sum(d.values())",
        "for _ in t: sum((1, 2))",
    ),
    "in a dict's values": (
        "d = dict.fromkeys(range(len(t)), 1)\nfor _ in t: 2 in d.values()",
        "d = {}\nfor _ in t: 2 in d.keys()",
    ),
    "an iterator run inside c": (
        "from itertools import islice\nx = list(t)\nfor _ in t: next(islice(iter(x), len(x) - 1, None))",
        "from collections import deque\ndeque(iter(t), maxlen=0)",
    ),
    "a method called inside c": (
        "any(map(t.__contains__, ['z'] * len(t)))",
        "any(map('ab'.__contains__, ['z'] * len(t)))",
    ),
    "a pattern run inside c": (
        "import re\nany(map(re.compile('b').search, [t] * len(t)))",
        "import re\nany(map(re.compile('b').search, t))",
    ),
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
    assert (steep := growth(quadratic)).verdict == "steeper", steep
    assert (sound := growth(linear)).verdict == "linear", sound


@pytest.mark.parametrize(
    "body",
    [
        "x = []\nfor c in t: x.extend((c, c))",
        "d = {}\nfor i, _ in enumerate(t): d.update({i: 1})",
        "d = set()\nfor i, _ in enumerate(t): d.update((i,))",
        "d = set(range(9999))\nfor i, _ in enumerate(t): d.remove(i)",
        "from collections import deque\nd = deque()\nfor c in t: d.extend((c,))",
        "from collections import defaultdict\nd = defaultdict(int)\n"
        "for i, _ in enumerate(t):\n    d[i] += 1\n    d.get(3)",
        "from heapq import heappush\nd = []\nfor i, _ in enumerate(t): heappush(d, i)",
        "import re\nre.compile('b').sub('', count=0, string=t)\nfor c in t: re.sub('a', 'b', c)",
        "from itertools import islice\nx = []\nfor c in t: list(islice((c, c), 1))",
    ],
    ids=["extend", "dict-update", "set-update", "remove", "deque", "defaultdict", "heap", "re-arguments", "islice"],
)
def test_sound_code_that_grows_a_container_is_linear(body: str) -> None:
    """What is added to a container is charged, not what it holds (the verifier's F2)."""
    assert (sound := growth(body)).verdict == "linear", sound


def test_a_failure_names_the_places_that_grew() -> None:
    said = repr(growth("for _ in t: pass\nfor _ in t: t.replace('b', 'c')")).splitlines()
    assert said[0].startswith("steeper")
    assert said[1].strip().startswith("written:4 str.replace: ")


def test_a_text_grown_in_place_is_told_with_its_cure() -> None:
    """A stated limit: CPython may copy the text, so it is charged as a copy."""
    assert "keep a list and `join` it" in repr(growth("s = ''\nfor c in t: s += c"))


def test_a_module_refused_by_name_is_counted_once_it_is_a_root() -> None:
    body = "def read(t):\n  from collections import Counter\n  Counter(t)\n"
    with pytest.raises(Uncounted, match="add its module to the guard's roots"):
        (counted := CountedCode()).growth(counted.written(body).read, lambda n: "a" * n, 300)
    counted = CountedCode("collections")
    assert counted.growth(counted.written(body).read, lambda n: "a" * n, 300).verdict == "linear"


WRITTEN = """
import os
from io import BytesIO as B, BytesIO
type T = int
class K[A, *B, **C]:
    n: int = 1
@staticmethod
def f(a, *b, c=1, **d): return None
def g():
    global G
    G = 1
    def h():
        nonlocal_ = 1
        def i():
            nonlocal nonlocal_
            nonlocal_ = 2
        i()
    h()
    yield 1
    yield from (x for x in [1])
def read(t):
    x = {**{1: 2}, 3: 4}; y = {1}; z = [1, *y]; (a, b) = z; u = t[0:1]; del z[0]; z[0:1] = [1]
    a += 1; a -= 1; a *= 2; a /= 1; a = int(a) // 1 % 9 ** 1 << 1 >> 1 | 1 ^ 0 & 1; ~a; +a; -a; not a
    a == 1 != 2 < 3 <= 4; 2 > 1 >= 0; a is None; a is not None; 1 in y; 1 not in y; a and b or b
    f(*z, **{"d": 1}); list(g()); (lambda q: q)(1); 1 if a else 2; f"{a!r:>3}"; (w := 1); z[0]
    [i for i in z if i]; {i for i in z}; {i: i for i in z}; (i for i in z)
    for i in z:
        if i: continue
        break
    while False: a.real @ a
    with BytesIO() as s: pass
    try: raise ValueError
    except ValueError: pass
    match [1, {"k": 2}, t, None]:
        case [1, *_] if False: pass
        case {"k": 1, **r}: pass
        case [int()] | None: pass
        case _ as v: pass
    assert x
"""
REFUSED = {
    "AsyncFunctionDef": "async def f(): pass",
    "AsyncFor": "async def f():\n  async for _ in x: pass",
    "AsyncWith": "async def f():\n  async with x: pass",
    "Await": "async def f(): await x",
    "TryStar": "try: pass\nexcept* ValueError: pass",
    "Slice": "x[1:2, 3]",
}


def test_every_kind_of_syntax_is_counted_or_refused() -> None:
    """Over the node types of this Python's own `ast`: a new one fails here until the counter has a case for it, and
    stands refused until then."""
    counted = CountedCode()
    written = counted.written(WRITTEN)
    counted.steps(lambda: written.read("ab"), 10_000)
    for source in REFUSED.values():
        with pytest.raises(Uncounted):
            counted.written(source)
    families = (
        ast.stmt,
        ast.expr,
        ast.expr_context,
        ast.pattern,
        ast.operator,
        ast.unaryop,
        ast.cmpop,
        ast.boolop,
        ast.type_param,
    )
    kinds = {name for name in dir(_ast) for kind in [getattr(_ast, name)] if kind not in families and _is_kind(kind)}
    assert {type(node).__name__ for node in ast.walk(ast.parse(WRITTEN))} | set(REFUSED) >= kinds


def _is_kind(kind: object) -> bool:
    return (
        isinstance(kind, type)
        and issubclass(kind, ast.AST)
        and kind is not ast.AST
        and not issubclass(kind, ast.mod | ast.type_ignore)
        and kind is not ast.excepthandler
    )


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
        pytest.param("import zlib\nzlib.compressobj()", id="no-size"),
        pytest.param("import io\nlist(io.StringIO(t))", id="a-file-given-to-c"),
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
    *(
        r"a*b",
        r"(a|ab)(c|bcd)(d*)",
        r"(a*)*b",
        r"(a|b)*?c",
        r"a{2,3}b?",
        r"(?:a{0,2}b){1,3}",
        r"(a)(?:x\1)?",
        r"a??b",
        r"a*+b",
        r"a*+a",
        r"(?>a|ab)c",
    ),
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
