"""Every module the engine's tests share imports under either path model (S1063).

A shared module (a module under `tests/` that another module there imports) is first imported wherever a run
first needs it: at the collection of a module over the in-memory fake (on Windows, under the POSIX model,
`tests/conftest.py`), or inside a test of a module that runs with the host's model. So its import must not depend on
the model in force: work over the fake at import (building a world, splitting a `/...` path) fails under Windows'
model, as `tests/ledger/test_writer.py`'s did in the `engine-windows (rest)` shard of 422cce08 when another test
imported it. That work belongs inside a function or a test. Test modules themselves are never imported by another
module (`scripts/tests/test_test_module_imports.py`).

Each model's imports run in a fresh process, so nothing this run imported earlier hides one.
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

TESTS = Path(__file__).resolve().parent
ENGINE = TESTS.parent

CHILD = """
import importlib, json, sys, traceback
from ledger_engine.fs import pathmodel
model = {"posix": pathmodel.POSIX, "windows": pathmodel.WINDOWS}[sys.argv[1]]
failed = {}
with pathmodel.simulating(model):
    for name in sys.argv[2:]:
        try:
            importlib.import_module(name)
        except BaseException as e:  # a module-level skip is a BaseException (pytest's `Skipped`)
            failed[name] = "".join(traceback.format_exception_only(type(e), e)).strip()
print(json.dumps(failed))
"""


def shared_modules(root: Path = TESTS) -> list[str]:
    """Every module under `root` that a module under `root` imports (by `ast`, at the top or inside a function, relative
    imports resolved), by dotted name: `from a.b import c` counts `a.b.c` when it is a module there, else `a.b`."""
    package = root.name
    found: set[str] = set()

    def module_file(name: str) -> Path | None:
        rel = Path(*name.split("."))
        for candidate in (root.parent / rel.with_suffix(".py"), root.parent / rel / "__init__.py"):
            if candidate.is_file():
                return candidate
        return None

    for path in sorted(root.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                found |= {a.name for a in node.names if a.name.split(".")[0] == package}
            elif isinstance(node, ast.ImportFrom):
                here = path.relative_to(root.parent).with_suffix("").parts[:-1]  # the module's package
                base = ".".join(here[: len(here) - node.level + 1]) if node.level else ""
                module = ".".join(p for p in (base, node.module or "") if p)
                if module.split(".")[0] != package:
                    continue
                for a in node.names:
                    sub = f"{module}.{a.name}"
                    found.add(sub if module_file(sub) else module)
    return sorted(n for n in found if module_file(n))


def failing_imports(model: str, names: list[str], path: Path = ENGINE) -> dict[str, str]:
    """The modules of `names` whose import fails under `model` ("posix" or "windows"), in a fresh process whose
    first import path is `path`: name -> the error's last line."""
    out = subprocess.run(  # noqa: S603
        [sys.executable, "-c", CHILD, model, *names], cwd=path, capture_output=True, text=True, check=True, timeout=300
    )
    return json.loads(out.stdout.strip().splitlines()[-1])


def model_dependent(names: list[str], path: Path = ENGINE) -> dict[str, str]:
    """The modules of `names` whose import fails under one path model and not the other (or fails otherwise), with
    the error and its model. A module that refuses this OS at import (`tests/fs/cloud_provider.py` off Windows) fails
    the same under both: not this check's business."""
    posix, windows = failing_imports("posix", names, path), failing_imports("windows", names, path)
    return {
        name: f"{model}: {error}"
        for model, failed, other in (("posix", posix, windows), ("windows", windows, posix))
        for name, error in failed.items()
        if other.get(name) != error
    }


def test_the_shared_modules_are_found() -> None:
    """A wrong folder would pass vacuously."""
    names = shared_modules()
    assert {"tests.fakes.memfs", "tests.ledger.worlds", "tests.windows_pending", "tests.mirror.support"} <= set(names)


def test_no_shared_module_imports_differently_under_the_two_path_models() -> None:
    assert model_dependent(shared_modules()) == {}


def test_a_module_that_works_over_the_fake_at_import_is_refused(tmp_path: Path) -> None:
    """Must not pass: a planted module that splits a POSIX path at import, as `worlds.world()` does."""
    package = tmp_path / "planted"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "fine.py").write_text("X = 1\n")
    (package / "unused.py").write_text("from ledger_engine.fs.port import split_absolute\nsplit_absolute('/w/a')\n")
    (package / "test_x.py").write_text(
        "from . import fine\nfrom planted.at_import import *\n\ndef test_x() -> None:\n"
        "    import planted.in_a_function\n"
    )
    (package / "at_import.py").write_text("from ledger_engine.fs.port import split_absolute\nsplit_absolute('/w/a')\n")
    (package / "in_a_function.py").write_text(
        "from ledger_engine.fs.port import split_absolute\n\ndef later() -> None:\n    split_absolute('/w/a')\n"
    )
    names = shared_modules(package)
    assert names == ["planted.at_import", "planted.fine", "planted.in_a_function"]  # `unused`: nothing imports it
    (package / "this_os_only.py").write_text("raise ImportError('not on this OS')\n")
    names.append("planted.this_os_only")  # fails under both models: accepted
    assert failing_imports("posix", names, tmp_path) == {"planted.this_os_only": "ImportError: not on this OS"}
    found = model_dependent(names, tmp_path)
    assert list(found) == ["planted.at_import"], found
    assert found["planted.at_import"].startswith("windows: "), found
    assert "MalformedPathError" in found["planted.at_import"], found
