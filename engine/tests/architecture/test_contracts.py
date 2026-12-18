"""The engine's dependency contracts (`engine/.importlinter`; ARCHITECTURE.md §2.0, §2.4 rules 1 and 3; S1018, BL-1033).

Each contract is checked on the real tree and, beside it, on a copy with a planted violation that it must not let
pass (EP-29); the copy shadows the installed package through PYTHONPATH. The inventories (every top-level part of
`ledger_engine` has a layer; every `core` package and the kernel are sources of the purity contract) are read from
the disk, so a new package fails here until it is placed.
"""

from __future__ import annotations

import configparser
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[2]
SRC = ENGINE / "src"
CONTRACTS = (ENGINE / ".importlinter").read_text(encoding="utf-8")


def _lint_imports() -> str:
    found = shutil.which("lint-imports", path=str(Path(sys.executable).parent))
    assert found is not None, "lint-imports is not in the engine's environment (uv sync --locked)"
    return found


def lint_imports(src: Path) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PYTHONPATH": str(src), "COLUMNS": "400"}  # one line per contract in the report
    return subprocess.run(  # noqa: S603 (fixed argv: the venv's own lint-imports)
        [_lint_imports(), "--config", str(ENGINE / ".importlinter"), "--no-cache"],
        cwd=src.parent,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    src = tmp_path / "src"
    shutil.copytree(SRC, src, ignore=shutil.ignore_patterns("__pycache__"))
    return src


def plant(src: Path, module: str, text: str) -> None:
    parts = module.split(".")
    for i in range(1, len(parts)):
        init = src.joinpath(*parts[:i], "__init__.py")
        init.parent.mkdir(parents=True, exist_ok=True)
        init.touch()
    src.joinpath(*parts[:-1], f"{parts[-1]}.py").write_text(text, encoding="utf-8")


def broken(r: subprocess.CompletedProcess[str]) -> list[str]:
    """The lines naming a broken contract (" BROKEN" may be followed by "(n ignored imports)")."""
    return [line for line in r.stdout.splitlines() if " BROKEN" in line]


def test_the_contracts_hold_on_the_tree() -> None:
    r = lint_imports(SRC)
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.mark.parametrize(
    ("module", "text", "contract"),
    [
        # Rule 1: a lower layer never imports a higher one.
        ("ledger_engine.mirror.planted", "import ledger_engine.ledger.overlay\n", "Engine layers"),
        ("ledger_engine.mirror.planted", "from ledger_engine.ledger.core import effect\n", "Engine layers"),
        ("ledger_engine.mirror.core.planted", "import ledger_engine.ledger.save\n", "Engine layers"),
        ("ledger_engine.kernel.planted", "import ledger_engine.mirror.core.rows\n", "Engine layers"),
        ("ledger_engine.kernel.planted", "import ledger_engine.ledger.core.effect\n", "Engine layers"),
        ("ledger_engine.ledger.planted", "import ledger_engine.protocol.server\n", "Engine layers"),
        ("ledger_engine.protocol.planted", "import ledger_engine.__main__\n", "Engine layers"),
        ("ledger_engine.fs.planted", "import ledger_engine.kernel\n", "Engine layers"),
        ("ledger_engine.fs.planted", "import ledger_engine.tla\n", "Engine layers"),  # siblings, independent
        # The port is the bottom layer: it imports no engine module.
        ("ledger_engine.ledger.beancount_port", "import ledger_engine.kernel.values\n", "Beancount port imports no"),
        ("ledger_engine.ledger.beancount_port", "import ledger_engine.ledger.grammar_twin\n", "Beancount port"),
        ("ledger_engine.ledger.beancount_port", "import ledger_engine.fs.port\n", "Beancount port imports no"),
        # Rule 3: the kernel and every core are pure; default-deny inside the engine.
        ("ledger_engine.kernel.planted", "import ledger_engine.fs.this_os\n", "Kernel and cores are pure"),
        ("ledger_engine.ledger.core.planted", "import ledger_engine.ledger.writer\n", "Kernel and cores are pure"),
        ("ledger_engine.ledger.core.planted", "import ledger_engine.ledger.overlay\n", "Kernel and cores are pure"),
        ("ledger_engine.ledger.core.planted", "import ledger_engine.mirror.store\n", "Kernel and cores are pure"),
        ("ledger_engine.mirror.core.planted", "import ledger_engine.mirror.publish\n", "Kernel and cores are pure"),
        ("ledger_engine.mirror.core.planted", "import ledger_engine.ledger.core.effect\n", "Kernel and cores are pure"),
        ("ledger_engine.ledger.core.planted", "import ledger_engine.fs.posix\n", "Kernel and cores are pure"),
        ("ledger_engine.kernel.planted", "import ledger_engine.protocol\n", "Kernel and cores are pure"),
        # A module beside the core in its own package, with no I/O of its own: refused by name, never by a chain
        # (import-linter skips a forbidden package that holds the source; the contract names the modules).
        ("ledger_engine.ledger.core.planted", "import ledger_engine.ledger.policy\n", "Kernel and cores are pure"),
        ("ledger_engine.ledger.core.planted", "import ledger_engine.ledger.grammar_twin\n", "Kernel and cores"),
        ("ledger_engine.mirror.core.planted", "import ledger_engine.mirror.build\n", "Kernel and cores are pure"),
        ("ledger_engine.kernel.planted", "import ledger_engine.ledger.grammar_twin\n", "Kernel and cores are pure"),
        # S1018 round 1 (V-2): any module of `fs` but the port's values, a new one with no I/O import of its own
        # included; and the port's values are held pure themselves.
        ("ledger_engine.kernel.planted", "import ledger_engine.fs.planted_adapter\n", "Kernel and cores are pure"),
        ("ledger_engine.ledger.core.planted", "import ledger_engine.fs.planted_adapter\n", "Kernel and cores"),
        ("ledger_engine.fs.port", "import ledger_engine.fs.this_os\n", "Kernel and cores are pure"),
        ("ledger_engine.fs.pathmodel", "import os\n", "Kernel and cores are pure"),
    ],
)
def test_a_planted_violation_breaks_its_contract(tree: Path, module: str, text: str, contract: str) -> None:
    plant(tree, "ledger_engine.ledger.grammar_twin", "")  # every other target of a plant is a real module
    plant(tree, "ledger_engine.fs.planted_adapter", "import io\n")  # V-2: an adapter with no `os` import
    if module in ("ledger_engine.fs.port", "ledger_engine.fs.pathmodel"):
        text = tree.joinpath(*module.split(".")).with_suffix(".py").read_text(encoding="utf-8") + text
    if module == "ledger_engine.ledger.beancount_port":
        port = tree / "ledger_engine" / "ledger" / "beancount_port.py"
        text = port.read_text(encoding="utf-8") + text
    plant(tree, module, text)
    r = lint_imports(tree)
    assert r.returncode != 0, f"planted {module}: {text[-80:]!r} passed"
    assert any(contract in line for line in broken(r)), r.stdout + r.stderr


CORE_FORBIDDEN = (
    "pydantic",
    "sqlite3",
    "os",
    "pathlib",
    "shutil",
    "tempfile",
    "subprocess",
    "socket",
    "threading",
    "signal",
    "ctypes",
    "fcntl",
    "time",
    "random",
    "secrets",
    "uuid",
)
"""Rule 3's I/O, clock and randomness modules for the engine's cores (the spec, not read from the contract file, so
deleting an entry from `.importlinter` fails here)."""


@pytest.mark.parametrize("source", ["ledger_engine.kernel", "ledger_engine.ledger.core", "ledger_engine.mirror.core"])
@pytest.mark.parametrize("forbidden", CORE_FORBIDDEN)
def test_each_forbidden_module_is_refused_in_each_core(tree: Path, source: str, forbidden: str) -> None:
    plant(tree, f"{source}.planted", f"import {forbidden}\n")
    r = lint_imports(tree)
    assert any("Kernel and cores are pure" in line for line in broken(r)), f"{source} importing {forbidden}: {r.stdout}"


def test_the_allowed_directions_pass(tree: Path) -> None:
    """Must pass (guards against contracts that refuse everything): each layer importing lower ones, a core the port,
    the kernel and the file-system port's values, `ledger.core` the mirror's row builders, a shell anything below."""
    plant(tree, "ledger_engine.protocol.planted", "import ledger_engine.ledger.save\nimport ledger_engine.mirror\n")
    plant(tree, "ledger_engine.ledger.planted", "import ledger_engine.mirror.store\nimport os\n")
    plant(tree, "ledger_engine.mirror.planted", "import ledger_engine.kernel.values\nimport ledger_engine.fs.port\n")
    plant(
        tree,
        "ledger_engine.ledger.core.planted",
        "import ledger_engine.ledger.beancount_port\nimport ledger_engine.kernel.grammar\n"
        "import ledger_engine.mirror.core.rows\nimport ledger_engine.fs.pathmodel\nimport ledger_engine.tla\n"
        "import hashlib\nimport decimal\n",
    )
    plant(tree, "ledger_engine.kernel.planted", "import ledger_engine.ledger.beancount_port\nimport json\n")
    r = lint_imports(tree)
    assert r.returncode == 0, r.stdout + r.stderr


# -- the inventories ---------------------------------------------------------------------------------------------------


def _contract(name: str) -> configparser.SectionProxy:
    parser = configparser.ConfigParser(interpolation=None)
    parser.read_string(CONTRACTS)
    return parser[f"importlinter:contract:{name}"]


def _lines(value: str) -> list[str]:
    return [line.strip() for line in value.splitlines() if line.strip() and not line.strip().startswith("#")]


def layered() -> set[str]:
    return {m.strip() for line in _lines(_contract("engine-layers")["layers"]) for m in line.split("|")}


def top_level_parts(src: Path) -> set[str]:
    """Every top-level package (a folder with `__init__.py`) and module of `ledger_engine`, by what is on disk."""
    root = src / "ledger_engine"
    packages = {f"ledger_engine.{p.name}" for p in root.iterdir() if p.is_dir() and (p / "__init__.py").exists()}
    modules = {f"ledger_engine.{p.stem}" for p in root.glob("*.py") if p.name != "__init__.py"}
    return packages | modules


def core_packages(src: Path) -> set[str]:
    """Every package named `core` anywhere in `ledger_engine`, and the kernel, by what is on disk."""
    root = src / "ledger_engine"
    cores = {
        ".".join(("ledger_engine", *p.parent.relative_to(root).parts))
        for p in root.rglob("__init__.py")
        if p.parent.name == "core"
    }
    return cores | ({"ledger_engine.kernel"} if (root / "kernel" / "__init__.py").exists() else set())


def test_every_top_level_part_is_in_a_layer() -> None:
    parts = top_level_parts(SRC)
    assert {"ledger_engine.protocol", "ledger_engine.ledger", "ledger_engine.kernel"} <= parts  # read the real tree
    assert parts - layered() == set()


def test_a_new_top_level_package_in_no_layer_is_reported(tree: Path) -> None:
    plant(tree, "ledger_engine.reports.planted", "")
    assert top_level_parts(tree) - layered() == {"ledger_engine.reports"}


def test_every_core_and_the_kernel_are_sources_of_the_purity_contract() -> None:
    cores = core_packages(SRC)
    assert {"ledger_engine.kernel", "ledger_engine.ledger.core", "ledger_engine.mirror.core"} <= cores
    assert cores - set(_lines(_contract("cores-pure")["source_modules"])) == set()


def test_a_new_core_package_outside_the_purity_contract_is_reported(tree: Path) -> None:
    plant(tree, "ledger_engine.protocol.core.planted", "")
    sources = set(_lines(_contract("cores-pure")["source_modules"]))
    assert core_packages(tree) - sources == {"ledger_engine.protocol.core"}
