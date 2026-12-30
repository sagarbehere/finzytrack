"""A test module never imports another test module (S1063).

A test module's body runs where it is first imported. Collected by pytest, it runs in the context its package's
conftest gives that module (on Windows, the engine's tests over the in-memory fake are collected under the POSIX path
model, `engine/tests/conftest.py`). Imported by another module, inside a test or at that module's collection, it runs
in that module's context instead, and only in a run that did not collect it first: a CI shard, one file, one test. The
`engine-windows (rest)` shard of 422cce08 failed so: `tests/test_preview_ops.py` imported
`tests.ledger.test_cloud_unavailable` inside a test, which imported `tests.ledger.test_writer`, whose body builds a
world over the fake, under Windows' model. So helpers shared between modules live in support modules
(`<name>_support.py` beside the tests, or the existing fakes and worlds), never in a `test_*` module.

The check reads every `.py` file under `engine/tests` and `backend/tests` (the two pytest suites) with `ast`, so an
import inside a function counts, and a script in a string (a child process's text) does not. Refused: importing a
module whose last name starts with `test_` (`import a.test_b`, `from a.test_b import x`, `from a import test_b`,
`from .test_b import x`, `from . import test_b`), and `importlib.import_module`, `__import__` or `pytest.importorskip` of
such a name written as a constant (first argument or `name=`/`modname=`). Importing from the suite a name that pytest
would collect again in the importing module is refused too: a `test_*` or `Test*` name, or `*`. A support module
(`*_support.py`) defines no test at its top level (`def test_*`, `class Test*`, a `TestCase` subclass), so nothing it
holds is collected where it is imported (S1063 verifier F2). Limits: a name built at run time is not read; a test
class with another name imported by name (not by `*`) from a module other than a support module is not seen.
"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SUITES = (REPO / "engine" / "tests", REPO / "backend" / "tests")


def _is_test_name(name: str) -> bool:
    return name.startswith("test_")


def _last(dotted: str) -> str:
    return dotted.rsplit(".", 1)[-1]


IMPORTERS = ("import_module", "__import__", "importorskip")
"""Calls that import a module named by their first argument (or `name=`, `modname=`)."""
TEST_CASES = ("TestCase", "IsolatedAsyncioTestCase")


def _in_tests(node: ast.ImportFrom) -> bool:
    """An import from the suite's own package (`tests...`) or a relative one."""
    return node.level > 0 or (node.module or "").split(".")[0] == "tests"


def _named(call: ast.Call) -> ast.expr | None:
    if call.args:
        return call.args[0]
    return next((k.value for k in call.keywords if k.arg in ("name", "modname")), None)


def imported_test_modules(source: str) -> list[tuple[int, str]]:
    """Each import in `source` of a test module, of a `test_*` or `Test*` name from the suite, or of everything a
    suite module holds (`*`), as (line, what is imported)."""
    found: list[tuple[int, str]] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found += [(node.lineno, a.name) for a in node.names if _is_test_name(_last(a.name))]
        elif isinstance(node, ast.ImportFrom):
            module = "." * node.level + (node.module or "")
            if node.module and _is_test_name(_last(node.module)):
                found.append((node.lineno, module))
                continue
            for a in node.names:
                if _is_test_name(a.name) or (_in_tests(node) and (a.name == "*" or a.name.startswith("Test"))):
                    found.append((node.lineno, f"{module}.{a.name}"))
        elif isinstance(node, ast.Call):
            func = node.func
            called = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else ""
            first = _named(node)
            if (
                called in IMPORTERS
                and isinstance(first, ast.Constant)
                and isinstance(first.value, str)
                and _is_test_name(_last(first.value))
            ):
                found.append((node.lineno, first.value))
    return found


def tests_outside_test_modules(source: str) -> list[tuple[int, str]]:
    """Each test pytest would collect from `source` at its top level (`def test_*`, `class Test*`, a `TestCase`
    subclass), as (line, name): a support module holds none, so importing it brings in none."""
    found: list[tuple[int, str]] = []
    for node in ast.parse(source).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and _is_test_name(node.name):
            found.append((node.lineno, node.name))
        elif isinstance(node, ast.ClassDef):
            bases = {b.attr if isinstance(b, ast.Attribute) else b.id if isinstance(b, ast.Name) else "" for b in node.bases}
            if node.name.startswith("Test") or bases & set(TEST_CASES):
                found.append((node.lineno, node.name))
    return found


def offenders(roots: tuple[Path, ...] = SUITES) -> list[str]:
    """`path:line: name` for every test-module import under `roots`."""
    out: list[str] = []
    for root in roots:
        for path in sorted(root.rglob("*.py")):
            source = path.read_text(encoding="utf-8")
            shown = path.relative_to(REPO) if path.is_relative_to(REPO) else path
            out += [f"{shown}:{line}: {name}" for line, name in imported_test_modules(source)]
            if path.name.endswith("_support.py"):  # a sample test file run by path in a child stays legal
                out += [f"{shown}:{line}: defines {name}" for line, name in tests_outside_test_modules(source)]
    return out


REFUSED = {
    "import a module": "import tests.ledger.test_writer\n",
    "import a module as": "import tests.ledger.test_writer as tw\n",
    "a name from a module": "from tests.ledger.test_writer import check_told\n",
    "a fixture from a module": "from tests.test_save_ops import setup as setup\n",
    "a module from its package": "from tests.ledger import test_create as tc\n",
    "relative, a name": "from .test_writer import check_told\n",
    "relative, the module": "from . import test_writer\n",
    "inside a test": "def test_x() -> None:\n    from tests.ledger.test_cloud_unavailable import offline\n",
    "inside a class method": "class C:\n    def f(self) -> None:\n        import tests.test_open_ops\n",
    "inside a conditional": "import sys\nif sys.platform == 'win32':\n    from tests.a.test_b import X\n",
    "by importlib": "import importlib\nimportlib.import_module('tests.ledger.test_writer')\n",
    "by import_module": "from importlib import import_module\nimport_module('tests.test_save_ops')\n",
    "by __import__": "__import__('tests.ledger.test_writer')\n",
    "by import_module, by keyword": "import importlib\nimportlib.import_module(name='tests.ledger.test_writer')\n",
    "by pytest.importorskip": "import pytest\nw = pytest.importorskip('tests.ledger.test_writer')\n",
    "by importorskip, by keyword": "from pytest import importorskip\nimportorskip(modname='tests.test_save_ops')\n",
    "a Test* class from a support module": "from tests.ledger.writer_support import TestSweep\n",
    "a Test* class, relative": "from .writer_support import TestSweep\n",
    "everything from a support module": "from tests.ledger.writer_support import *\n",
    "everything, relative": "from .support import *\n",
    "a test function from a support module": "from tests.ledger.writer_support import test_helper\n",
    "a bare module (scripts' style)": "import test_mutants\n",
}

ACCEPTED = {
    "a support module": "from tests.ledger.writer_support import check_told\n",
    "a support module, as module": "from tests.ledger import worlds\n",
    "the fake": "from tests.fakes.memfs import MemFS\n",
    "test_ inside a name, not at its start": "from tests.contest import latest_test_x\nimport tests.ledger.my_test_data\n",
    "a product module": "from ledger_engine.ledger.writer import durable_commit\n",
    "a script in a string": "CHILD = 'from tests.recipes import test_parse'\n",
    "a dynamic name": "import importlib\nname = 'tests.x'\nimportlib.import_module(name)\n",
    "a test function defined here": "def test_a() -> None:\n    pass\n",
    "a Test* name from outside the suite": "from fastapi.testclient import TestClient\n",
    "everything from outside the suite": "from os.path import *\n",
}


class TestModuleImportsTest(unittest.TestCase):
    def test_no_test_module_imports_another(self) -> None:
        self.assertEqual(offenders(), [], "move the helper to a support module (S1063)")

    def test_the_check_reads_both_suites(self) -> None:
        """A wrong root would pass vacuously: each suite has hundreds of modules."""
        for root in SUITES:
            self.assertGreater(len(list(root.rglob("test_*.py"))), 100, root)

    def test_every_planted_test_module_import_is_refused(self) -> None:
        for name, source in REFUSED.items():
            with self.subTest(name):
                self.assertEqual(len(imported_test_modules(source)), 1, source)

    def test_imports_of_support_modules_and_strings_are_accepted(self) -> None:
        for name, source in ACCEPTED.items():
            with self.subTest(name):
                self.assertEqual(imported_test_modules(source), [], source)

    def test_offenders_names_the_file_and_line(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "test_a.py").write_text("x = 1\n\ndef test_x() -> None:\n    from tests.test_b import y\n")
            (root / "b_support.py").write_text("from tests.ledger import worlds\n")
            found = [o.rsplit("/", 1)[-1] for o in offenders((root,))]
            self.assertEqual(found, ["test_a.py:4: tests.test_b"])

    def test_a_test_defined_outside_a_test_module_is_refused(self) -> None:
        planted = {
            "a test function": "def test_x() -> None:\n    pass\n",
            "an async test function": "async def test_x() -> None:\n    pass\n",
            "a Test* class": "class TestSweep:\n    pass\n",
            "a TestCase": "import unittest\nclass Sweep(unittest.TestCase):\n    pass\n",
            "a TestCase, imported by name": "from unittest import TestCase\nclass Sweep(TestCase):\n    pass\n",
            "an async TestCase": "import unittest\nclass S(unittest.IsolatedAsyncioTestCase):\n    pass\n",
        }
        for name, source in planted.items():
            with self.subTest(name):
                self.assertEqual(len(tests_outside_test_modules(source)), 1, source)
        fine = "def check_x() -> None:\n    def test_inner() -> None:\n        pass\n\nclass Rig:\n    pass\n"
        self.assertEqual(tests_outside_test_modules(fine), [])  # nested: pytest does not collect it

    def test_offenders_names_a_test_in_a_support_module_but_not_in_a_test_module(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "test_a.py").write_text("def test_x() -> None:\n    pass\n")
            (root / "a_support.py").write_text("x = 1\n\n\nclass TestHelper:\n    pass\n")
            found = [o.rsplit("/", 1)[-1] for o in offenders((root,))]
            self.assertEqual(found, ["a_support.py:4: defines TestHelper"])


if __name__ == "__main__":
    unittest.main()
