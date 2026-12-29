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
`from .test_b import x`, `from . import test_b`), and `importlib.import_module` or `__import__` of such a name written
as a constant. Importing a name that starts with `test_` from a support module is refused too: pytest would collect it
a second time, in the importing module.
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


def imported_test_modules(source: str) -> list[tuple[int, str]]:
    """Each import in `source` of a test module (or of a `test_*` name), as (line, what is imported)."""
    found: list[tuple[int, str]] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found += [(node.lineno, a.name) for a in node.names if _is_test_name(_last(a.name))]
        elif isinstance(node, ast.ImportFrom):
            module = "." * node.level + (node.module or "")
            if node.module and _is_test_name(_last(node.module)):
                found.append((node.lineno, module))
            else:
                found += [(node.lineno, f"{module}.{a.name}") for a in node.names if _is_test_name(a.name)]
        elif isinstance(node, ast.Call) and node.args:
            func = node.func
            called = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else ""
            first = node.args[0]
            if (
                called in ("import_module", "__import__")
                and isinstance(first, ast.Constant)
                and isinstance(first.value, str)
                and _is_test_name(_last(first.value))
            ):
                found.append((node.lineno, first.value))
    return found


def offenders(roots: tuple[Path, ...] = SUITES) -> list[str]:
    """`path:line: name` for every test-module import under `roots`."""
    out: list[str] = []
    for root in roots:
        for path in sorted(root.rglob("*.py")):
            for line, name in imported_test_modules(path.read_text(encoding="utf-8")):
                shown = path.relative_to(REPO) if path.is_relative_to(REPO) else path
                out.append(f"{shown}:{line}: {name}")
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


if __name__ == "__main__":
    unittest.main()
