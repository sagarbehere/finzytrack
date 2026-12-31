"""Meta-tests for scripts/check_money_dates.py (INV-06: money is exact; INV-07: civil dates, never a UTC "today").

The rules, from the spec (ADR-0023: money is `Decimal`, float only at display and in documented aggregation;
"today" is a civil date from the zone and the injected clock, never the UTC date):
- money is never turned into, read as, or summed as a float in product code;
- a civil date comes only from `app.domain.dates.civil_date`; nothing reads the system's day.
Each rule sits beside the planted case that must not pass and the allowed form that must (EP-29); the last test runs
the check on the real backend and engine trees.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import check_money_dates as cmd  # noqa: E402

PRODUCT = "backend/src/app/platform/planted.py"
HOME = "backend/src/app/domain/dates.py"

FLOAT_MONEY = (
    "from decimal import Decimal\nx = float(Decimal('10.50'))\n",
    "amounts = ['10.50']\ntotal = sum(map(float, amounts))\n",
    "import json\nx = json.loads('1.5', parse_float=float)\n",
    "convert = float\n",
    "def f(x: str) -> float:\n    return float(x)\n",
    "rows = sorted(['1.5', '10'], key=float)\n",
    "def f(v: str) -> bool:\n    return isinstance(float(v), int)\n",  # only the class argument is a type
)
FROM_FLOAT = (
    "from decimal import Decimal\nx = Decimal.from_float(0.1)\n",
    "import decimal\nx = decimal.getcontext().create_decimal_from_float(0.1)\n",
    "from decimal import Decimal\nmake = Decimal.from_float\n",
)
DECIMAL_OF_A_VALUE = (
    # S0092 verifier V1: pyright and RUF032 accept these
    "from decimal import Decimal\ndef f(x: float) -> Decimal:\n    return Decimal(x)\n",
    "from decimal import Decimal\ndef f(cents: int) -> Decimal:\n    return Decimal(cents / 100)\n",
    "import decimal\nx = decimal.Decimal(rate)\n",
    "import decimal as d\nx = d.Decimal(value=rate)\n",
    "from decimal import Decimal as D\nx = D(rate)\n",
    "import decimal\nx = decimal.getcontext().create_decimal(rate)\n",
    "from decimal import Decimal\nx = Decimal(int(rate))\n",
    "from decimal import Decimal\nx = Decimal(rate)  # exact:\n",
    # G1 plant T-01 (S0165): a float literal is a float on its face, never exact
    "from decimal import Decimal\nx = Decimal(0.1)\n",
    "from decimal import Decimal\nx = Decimal(-1.5)\n",
)
JSON_AS_FLOAT = (
    "import json\nx = json.loads('{\"amount\": 10.50}')\n",
    "import json\nwith open('f') as fh:\n    x = json.load(fh)\n",
    "import json as j\nx = j.loads(text)\n",
    "from json import loads\nx = loads(text)\n",
    "from json import loads as read\nx = read(text)\n",
    "import json\nd = json.JSONDecoder()\n",
    "from json import JSONDecoder\nd = JSONDecoder(strict=True)\n",
    # S0092 verifier V7
    "from json.decoder import JSONDecoder\nx = JSONDecoder().decode(t)\n",
    "import json\nx = json.decoder.JSONDecoder().decode(t)\n",
    "import json\nclass D(json.JSONDecoder):\n    pass\n",
    "from json import JSONDecoder\nclass D(JSONDecoder):\n    pass\n",
)
MATH_FLOAT = (
    "import math\nx = math.fsum(amounts)\n",
    "import math\nx = math.sqrt(amount)\n",
    "import math as m\nx = m.floor(amount)\n",
    "from math import fsum\n",
    "from math import isfinite, prod\n",
)
DECIMAL_SUM = (
    # S1503 (broad review E-6): built-in sum adds in the default context, 28 digits, and rounds silently
    "from decimal import Decimal\nx = sum(xs, Decimal(0))\n",
    "from decimal import Decimal\nx = sum((a for a in xs), Decimal('0.00'))\n",
    "import decimal\nx = sum(xs, decimal.Decimal(0))\n",
    "from decimal import Decimal as D\nx = sum(xs, start=D(0))\n",
)
ZONELESS = (
    "from datetime import UTC, datetime\nx = datetime.now(UTC).date()\n",
    "def f(clock):\n    return clock.now().date()\n",
    "def f(now):\n    return now.astimezone().date()\n",
    "def f(now):\n    return now.astimezone()\n",
    # S0092 verifier V2: the date through the instant's text or fields
    "def f(clock):\n    return clock.now().strftime('%Y-%m-%d')\n",
    "def f(clock):\n    return clock.now().isoformat()[:10]\n",
    "def f(clock):\n    return clock.now().isoformat().split('T')[0]\n",
    "def f(clock):\n    return clock.now().isoformat().partition('T')\n",
    "from datetime import date\ndef f(clock):\n    n = clock.now()\n    return date(n.year, n.month, n.day)\n",
    "def f(clock):\n    return clock.now().timetuple()\n",
    "def f(clock):\n    return clock.now().utctimetuple()\n",
)
SYSTEM_DAY = (
    "from datetime import date\nd = date\nx = d.today()\n",
    "import datetime\nD = datetime.datetime\nx = D.today()\n",
    "from datetime import datetime\nalias = datetime\nx = alias.utcnow()\n",
    "from datetime import datetime\nx = datetime.utcfromtimestamp(0)\n",
)
ALLOWED = (
    # float as a type, a duration marked as not money, and a float literal (pyright refuses it in Decimal arithmetic)
    "def f(seconds: float) -> float:\n    return seconds\n",
    "type Json = bool | int | float | str | None\n",
    "def f(v: object) -> bool:\n    return isinstance(v, int | float)\n",
    "def f(v: object) -> bool:\n    return isinstance(v, (int, float))\n",
    "def f(v: object) -> str:\n    match v:\n        case float():\n            return 'f'\n        case _:\n            return ''\n",
    "x: float = 0.5\n",
    "timeout = 30.0\n",
    "def f(v: int) -> float:\n    return float(v)  # not money: a duration in seconds\n",
    "from typing import Callable\nnow: Callable[[], float]\n",
    # Decimal from text, JSON with Decimal, math's checks on a float
    "from decimal import Decimal\nx = Decimal('10.50')\n",
    "from decimal import Decimal\nx = (Decimal(), Decimal(0), Decimal(-1), Decimal(f'{n}'), Decimal(str(n)))\n",
    "from decimal import Decimal\nx = Decimal(count)  # exact: count is an int\n",
    "from decimal import Decimal\nimport json\nx = json.loads(t, parse_float=Decimal)\n",
    "import json\nfrom decimal import Decimal\nx = json.loads(text, parse_float=Decimal)\n",
    "import json\nx = json.dumps({'a': '10.50'})\n",
    "import math\nok = math.isfinite(0.5) and not math.isnan(0.5) and math.inf > 0\n",
    "from math import isfinite, inf\n",
    # a count, a size: built-in sum of ints; exact_sum of Decimals
    "x = sum(1 for _ in xs)\n",
    "x = sum(sizes, 0)\n",
    "from app.domain.money import exact_sum\nx = exact_sum(xs)\n",
    # a civil date with its zone, a date from given parts, a field named today, a match on the date class
    "from datetime import UTC, datetime\nx = datetime.now(UTC).astimezone(UTC)\n",
    "def f(now, zone):\n    return now.astimezone(tz=zone)\n",
    "from datetime import date\nx = date(2026, 3, 31)\n",
    "from datetime import date\nx = date.fromisoformat('2026-03-31')\n",
    "def f(target):\n    return target.today\n",
    "def f(params):\n    return {'today': params.today}\n",
    "def f(d):\n    return (d.isoformat(), d.isoformat().encode(), f'{d.year}-{d.month}')\n",
    "def f(d, span):\n    return pay(d.year, span.end.year)\n",
    "import datetime\ndef f(v: object) -> bool:\n    match v:\n        case datetime.date():\n            return True\n"
    "        case _:\n            return False\n",
)


def found(source: str, rel: str = PRODUCT) -> list[str]:
    return cmd.problems_in(source, rel)


class Money(unittest.TestCase):
    def test_float_used_as_a_value_is_refused(self) -> None:
        for source in FLOAT_MONEY:
            with self.subTest(source=source):
                self.assertTrue(any("INV-06" in p and "float" in p for p in found(source)), found(source))

    def test_a_decimal_made_from_a_float_is_refused(self) -> None:
        for source in FROM_FLOAT:
            with self.subTest(source=source):
                self.assertTrue(any("from_float" in p for p in found(source)), found(source))

    def test_a_decimal_of_a_value_that_may_be_a_float_is_refused(self) -> None:
        for source in DECIMAL_OF_A_VALUE:
            with self.subTest(source=source):
                self.assertTrue(any("a Decimal from a value" in p for p in found(source)), found(source))

    def test_a_json_decode_without_parse_float_is_refused(self) -> None:
        for source in JSON_AS_FLOAT:
            with self.subTest(source=source):
                self.assertTrue(any("parse_float" in p for p in found(source)), found(source))

    def test_math_beyond_its_checks_is_refused(self) -> None:
        for source in MATH_FLOAT:
            with self.subTest(source=source):
                self.assertTrue(any("math." in p for p in found(source)), found(source))

    def test_builtin_sum_of_decimals_is_refused(self) -> None:
        for source in DECIMAL_SUM:
            with self.subTest(source=source):
                self.assertTrue(any("exact_sum" in p for p in found(source)), found(source))

    def test_a_minus_sign_before_an_amount_is_refused_where_amounts_are_worked_with(self) -> None:
        # BR-27: `-line.amount` rounds at 28 digits. Must not pass: the same line in either folder.
        source = "def f(a, b):\n    return b.amount == -a.amount\n"
        for rel in ("backend/src/app/domain/match.py", "backend/src/app/importing/core/x.py"):
            self.assertTrue(any("negated" in p for p in cmd.problems_in(source, rel)), rel)
        self.assertEqual(cmd.problems_in(source, "backend/src/app/recipes/x.py"), [])
        self.assertEqual(cmd.problems_in("x = a.amount - b.amount\ny = -a.days\nz = not a.amount\n", "backend/src/app/domain/x.py"), [])

    def test_the_mark_needs_a_reason(self) -> None:
        # Must not pass: an empty mark says nothing.
        self.assertTrue(found("x = float(v)  # not money:\n"))
        self.assertTrue(found("x = float(v)  # money: a duration\n"))


DOUBLE_HOME = "backend/src/app/importing/core/sheet_rows.py"
DOUBLE = (
    "import math\nfrom decimal import Decimal\n"
    "def double_value(value: float) -> Decimal | None:\n"
    "    if not math.isfinite(value):\n        return None\n    return Decimal(value)\n"
)


class FilesDouble(unittest.TestCase):
    """INV-06's one named exception (owner, 2026-12-14: "b"; S0332 V-2): a number a file format stores as a binary
    double is converted exactly where the file is read, in `sheet_rows.double_value` only, by name, never by a mark."""

    def test_the_named_function_may_make_a_decimal_of_the_double(self) -> None:
        self.assertEqual(found(DOUBLE, DOUBLE_HOME), [])

    def test_the_same_conversion_anywhere_else_is_refused(self) -> None:
        # Must not pass: the function in another file, another function of the file, a method or a nested function
        # of that name, the file's module level, and a lambda inside the function.
        elsewhere = (
            (DOUBLE, PRODUCT),
            (DOUBLE, "backend/src/app/importing/core/other_rows.py"),
            (DOUBLE, "engine/src/ledger_engine/sheet_rows.py"),
            (DOUBLE.replace("def double_value", "def number_of"), DOUBLE_HOME),
            ("from decimal import Decimal\nclass C:\n    def double_value(self, v: float) -> Decimal:\n"
             "        return Decimal(v)\n", DOUBLE_HOME),
            ("from decimal import Decimal\ndef outer(v: float) -> Decimal:\n    def double_value() -> Decimal:\n"
             "        return Decimal(v)\n    return double_value()\n", DOUBLE_HOME),
            ("from decimal import Decimal\ndef double_value(v: float) -> Decimal:\n    def inner() -> Decimal:\n"
             "        return Decimal(v)\n    return inner()\n", DOUBLE_HOME),
            ("from decimal import Decimal\ndef double_value(v: float) -> Decimal:\n"
             "    return (lambda: Decimal(v))()\n", DOUBLE_HOME),
            ("from decimal import Decimal\nx = Decimal(value)\n", DOUBLE_HOME),
            # A function of that name with a parameter of its own, not at the top level (S0332 round 2).
            ("from decimal import Decimal\ndef outer(v: float) -> Decimal:\n"
             "    def double_value(x: float) -> Decimal:\n        return Decimal(x)\n    return double_value(v)\n",
             DOUBLE_HOME),
            ("from decimal import Decimal\nclass C:\n    @staticmethod\n    def double_value(v: float) -> Decimal:\n"
             "        return Decimal(v)\n", DOUBLE_HOME),
            ("from decimal import Decimal\nif True:\n    def double_value(v: float) -> Decimal:\n"
             "        return Decimal(v)\n", DOUBLE_HOME),
        )
        for source, rel in elsewhere:
            with self.subTest(source=source, rel=rel):
                self.assertTrue(any("a Decimal from a value" in p for p in found(source, rel)), found(source, rel))

    def test_the_named_function_is_held_to_every_other_rule(self) -> None:
        # Must not pass: only the Decimal of the double is allowed there; a float made, a Decimal from_float, and
        # math beyond its checks are refused in it as anywhere.
        for line, words in (
            ("    return Decimal(float(value))\n", "float used as a value"),
            ("    return Decimal.from_float(value)\n", "from_float"),
            ("    return Decimal(math.floor(value))\n", "math.floor"),
        ):
            source = DOUBLE.replace("    return Decimal(value)\n", line)
            with self.subTest(line=line):
                self.assertTrue(any(words in p for p in found(source, DOUBLE_HOME)), found(source, DOUBLE_HOME))

    def test_the_named_function_may_convert_only_its_own_parameter_as_given(self) -> None:  # @regression-guard
        # The allowed forms: the parameter, bare, the one argument of a Decimal or a create_decimal call.
        for line in (
            "    return Context(prec=15).plus(Decimal(value)).normalize()\n",
            "    return Context(prec=15).create_decimal(value)\n",
            "    return decimal.Decimal(value)\n",
        ):
            source = "import decimal\nfrom decimal import Context\n" + DOUBLE.replace("    return Decimal(value)\n", line)
            with self.subTest(line=line):
                self.assertEqual(found(source, DOUBLE_HOME), [])

    def test_a_float_computed_inside_the_named_function_is_refused(self) -> None:
        # Must not pass (INV-06: the double "is never computed with as a float"; S0332 V2-1): float arithmetic in
        # the argument, a computed local, the parameter rebound before the call (assigned, augmented, by a walrus,
        # as a loop target, from a nested function), another or a second argument, a keyword, a negation.
        for body in (
            "    return Decimal(value * 1.1)\n",
            "    return Decimal(value / 100)\n",
            "    cents = value * 100 + 0.5\n    return Decimal(cents)\n",
            "    return Context().create_decimal(value + 0.1)\n",
            "    return decimal.Decimal(value - 0.01)\n",
            "    return Decimal(-value)\n",
            "    return Decimal(value, Context())\n",
            "    return Decimal(value=value)\n",
            "    return Decimal(value, context=Context())\n",
            "    value = value * 1.1\n    return Decimal(value)\n",
            "    value *= 1.1\n    return Decimal(value)\n",
            "    if (value := value + 0.1):\n        pass\n    return Decimal(value)\n",
            "    for value in (value * 2,):\n        pass\n    return Decimal(value)\n",
            "    def f() -> None:\n        nonlocal value\n        value = value / 3\n    f()\n    return Decimal(value)\n",
        ):
            source = "import decimal\nfrom decimal import Decimal, Context\ndef double_value(value: float) -> Decimal:\n" + body
            with self.subTest(body=body):
                self.assertTrue(any("a Decimal from a value" in p for p in found(source, DOUBLE_HOME)),
                                found(source, DOUBLE_HOME))

    def test_a_class_or_an_async_def_is_not_the_named_function(self) -> None:  # @regression-guard (S0332 V2-3)
        # Must not pass (S0332 V2-3): a class or an async def inside the function is not its body, and a top-level
        # `async def double_value` is not the named function.
        for source in (
            "from decimal import Decimal\ndef double_value(value: float) -> Decimal:\n"
            "    class K:\n        x = Decimal(value)\n    return K.x\n",
            "from decimal import Decimal\ndef double_value(value: float) -> Decimal:\n"
            "    async def inner() -> Decimal:\n        return Decimal(value)\n    return Decimal(0)\n",
            "from decimal import Decimal\nasync def double_value(value: float) -> Decimal:\n    return Decimal(value)\n",
        ):
            with self.subTest(source=source):
                self.assertTrue(any("a Decimal from a value" in p for p in found(source, DOUBLE_HOME)),
                                found(source, DOUBLE_HOME))


class Dates(unittest.TestCase):
    def test_a_date_without_a_zone_is_refused_outside_the_home(self) -> None:
        for source in ZONELESS:
            with self.subTest(source=source):
                self.assertTrue(any("INV-07" in p for p in found(source)), found(source))

    def test_the_home_may_take_the_date_in_a_zone(self) -> None:
        self.assertEqual(found("def f(now, tz):\n    return now.astimezone(tz).date()\n", HOME), [])

    def test_the_home_is_one_file(self) -> None:
        # Must not pass: another file named dates.py elsewhere is not the home.
        source = "def f(now):\n    return now.astimezone().date()\n"
        self.assertTrue(found(source, "engine/src/ledger_engine/dates.py"))
        self.assertTrue(found(source, "backend/src/app/platform/dates.py"))

    def test_the_systems_day_is_refused_through_an_alias_too(self) -> None:
        for source in SYSTEM_DAY:
            with self.subTest(source=source):
                self.assertTrue(any("INV-07" in p for p in found(source)), found(source))

    def test_the_home_may_take_the_date_through_text_or_fields(self) -> None:
        source = "from datetime import date\ndef f(n):\n    return (n.isoformat()[:10], date(n.year, n.month, n.day))\n"
        self.assertEqual(found(source, HOME), [])

    def test_the_systems_day_is_refused_in_the_home_too(self) -> None:
        self.assertTrue(found("from datetime import date\nd = date\nx = d.today()\n", HOME))


class Shape(unittest.TestCase):
    def test_allowed_forms_pass(self) -> None:
        for source in ALLOWED:
            with self.subTest(source=source):
                self.assertEqual(found(source), [])

    def test_a_file_that_does_not_parse_fails_closed(self) -> None:
        self.assertTrue(found("def (:\n"))

    def test_each_problem_names_its_file_and_line(self) -> None:
        self.assertEqual(found("x = 1\ny = float(z)\n"), [f"{PRODUCT}:2: " + cmd.FLOAT_MESSAGE])

    def test_the_command_scans_a_folder_and_fails_on_a_problem(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "src"
            (folder / "pkg").mkdir(parents=True)
            (folder / "pkg" / "ok.py").write_text("x = 1\n")
            self.assertEqual(cmd.main([str(folder)]), 0)
            (folder / "pkg" / "bad.py").write_text("x = float(y)\n")
            self.assertEqual(cmd.main([str(folder)]), 1)
            self.assertEqual(cmd.main([str(Path(tmp) / "missing")]), 1)


class RealTrees(unittest.TestCase):
    def test_the_backend_and_engine_product_code_is_clean(self) -> None:
        # INV-06, INV-07: the check holds on the real trees (backend/src, engine/src).
        trees = [cmd.ROOT / t for t in cmd.TREES]
        self.assertTrue(all(t.is_dir() for t in trees))
        self.assertEqual(cmd.check(trees), [])
        self.assertGreater(sum(1 for _ in cmd.files(trees)), 100)  # the trees were walked, not an empty folder


if __name__ == "__main__":
    unittest.main()
