"""Architecture contracts of the main sidecar (ARCHITECTURE.md §2.4; ADR-0054; INV-12 layering, INV-02).

Each contract is checked on the real tree and, beside it, on a copy with a planted violation that the spec
says must not pass (EP-29). The copy shadows the installed package through PYTHONPATH.
"""

from __future__ import annotations

import configparser
import os
import shutil
import subprocess
import sys
import tomllib
from importlib.util import find_spec
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[2]
LINT_IMPORTS = Path(sys.executable).parent / "lint-imports"


def lint_imports(src: Path) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PYTHONPATH": str(src), "COLUMNS": "400"}  # S1018: one line per contract in the report
    return subprocess.run(  # noqa: S603 (fixed argv: the venv's own lint-imports)
        [str(LINT_IMPORTS), "--config", str(BACKEND / ".importlinter"), "--no-cache"],
        cwd=src.parent,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    src = tmp_path / "src"
    shutil.copytree(BACKEND / "src", src, ignore=shutil.ignore_patterns("__pycache__"))
    return src


def plant(src: Path, module: str, text: str) -> None:
    parts = module.split(".")
    pkg = src.joinpath(*parts[:-1])
    for i in range(1, len(parts)):
        init = src.joinpath(*parts[:i], "__init__.py")
        init.parent.mkdir(parents=True, exist_ok=True)
        init.touch()
    # S1020: the same bytes on every OS: never the locale's code page (cp1252 on Windows) or its "\r\n".
    (pkg / f"{parts[-1]}.py").write_text(text, encoding="utf-8", newline="\n")


KEEP_TEXT = frozenset({"app.boot.core"})
"""Modules a plant adds to rather than replaces (S1018): the boot core's contract ignores its own `pathlib` import,
and an ignore that matches nothing fails the run."""


def kept(src: Path, module: str) -> str:
    return (
        src.joinpath(*module.split(".")).with_suffix(".py").read_text(encoding="utf-8") if module in KEEP_TEXT else ""
    )


def test_a_plant_keeps_the_text_in_utf8(tmp_path: Path) -> None:
    """S1020: a plant writes the same bytes on every platform: UTF-8 whatever the locale, `\\n` whatever the OS. The
    boot core's text carries a `§`; written in Windows' code page it is not UTF-8, and lint-imports fails before any
    contract (every boot-core plant failed there). The child turns a default-encoding read or write into an error and
    translates newlines as Windows does (the pure-Python `io` with `os.linesep` "\\r\\n"; verifier F-1), so this fails
    on every platform, not only on Windows."""
    text = "# § 2.4\n"
    script = (
        "import _pyio, io, os, sys\nfrom pathlib import Path\n"
        "os.linesep = '\\r\\n'\nio.open = _pyio.open\n"
        "from tests.architecture.test_contracts import kept, plant\n"
        "src = Path(sys.argv[1])\n"
        f"plant(src, 'app.boot.core', {text!r})\n"
        "plant(src, 'app.boot.core', kept(src, 'app.boot.core') + 'import os\\n')\n"
    )
    r = subprocess.run(  # noqa: S603 (fixed argv: this interpreter)
        [sys.executable, "-X", "warn_default_encoding", "-W", "error::EncodingWarning", "-c", script, str(tmp_path)],
        cwd=BACKEND,
        env={**os.environ, "PYTHONPATH": str(BACKEND)},
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert r.returncode == 0, r.stderr
    assert (tmp_path / "app" / "boot" / "core.py").read_bytes() == f"{text}import os\n".encode()


def test_contracts_hold_on_the_tree() -> None:
    r = lint_imports(BACKEND / "src")
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.mark.parametrize(
    ("module", "text", "contract"),
    [
        # ADR-0054: no Beancount anywhere in the main sidecar, whichever package.
        ("app.platform.planted", "import beancount\n", "never imports Beancount"),
        ("app.domain.planted", "from beancount.core import data\n", "never imports Beancount"),
        ("app.planted", "import beanquery\n", "never imports Beancount"),
        # Rule 3: domain is pure.
        ("app.domain.planted", "import os\n", "domain is pure"),
        ("app.domain.planted", "from pathlib import Path\n", "domain is pure"),
        ("app.domain.planted", "import pydantic\n", "domain is pure"),
        ("app.domain.planted", "import app.platform.adapters.fs\n", "Kernel layers"),
        # Rule 1: a lower layer never imports a higher one, including optional layers once they exist.
        ("app.domain.planted", "import app.platform\n", "Kernel layers"),
        ("app.platform.planted", "import app.api\n", "Kernel layers"),
        ("app.platform.planted", "import app.main\n", "Kernel layers"),  # app.main is a layer since S0030
        ("app.mirror.planted", "import app.workspaces\n", "Kernel layers"),
        # S1514: the categorizer sits below the slices that call it and above the mirror it reads; its core is pure.
        ("app.categorizer.planted", "import app.importing\n", "Kernel layers"),
        ("app.categorizer.planted", "import app.workspaces\n", "Kernel layers"),
        ("app.mirror.planted", "import app.categorizer\n", "Kernel layers"),
        ("app.categorizer.core.planted", "import app.mirror.reader\n", "Every slice core is pure"),
        ("app.workspaces.planted", "import app.boot\n", "Kernel layers"),
        # S2522 (F9, T36): the dashboards' measures sit below the slices and above `ops`; they import no slice.
        ("app.measures.planted", "import app.accounts\n", "Kernel layers"),
        ("app.measures.planted", "from app.recipes.core import frames\n", "Kernel layers"),
        ("app.ops.planted", "import app.measures\n", "Kernel layers"),
        # §2.3, ADR-0022, EP-10: content (the demo generator) is pure, with no clock, randomness or file system.
        ("app.content.demo.planted", "import random\n", "content is pure"),
        ("app.content.demo.planted", "import time\n", "content is pure"),
        ("app.content.planted", "from pathlib import Path\n", "content is pure"),
        ("app.content.planted", "import os\n", "content is pure"),
        ("app.content.demo.planted", "import app.platform\n", "content is pure"),
        ("app.content.demo.planted", "import app.boot.lifecycle\n", "content is pure"),
        # EP-15, EP-26 (S0039): only the registered-event log writes log lines; nothing else reaches a handler.
        ("app.planted", "import logging\n", "One logger"),
        ("app.platform.adapters.planted", "from logging import getLogger\n", "One logger"),
        ("app.platform.planted", "import structlog\n", "One logger"),
        ("app.domain.planted", "from structlog.contextvars import bind_contextvars\n", "One logger"),
        ("app.platform.observability_twin", "import logging.handlers\n", "One logger"),
        # §6.2, EP-13 (L1-05, S0103): only the edge and the entry know HTTP.
        ("app.platform.planted", "from fastapi import HTTPException\n", "Only the API edge and the entry know HTTP"),
        ("app.mirror.planted", "import starlette.exceptions\n", "Only the API edge and the entry know HTTP"),
        ("app.workspaces.planted", "import uvicorn\n", "Only the API edge and the entry know HTTP"),
        ("app.platform.engine_jobs.planted", "import fastapi\n", "Only the API edge and the entry know HTTP"),
        # ADR-0016 (L1-10, S0103): no SQLite connection outside the mirror package.
        ("app.api.planted", "import sqlite3\n", "SQLite only in the mirror package"),
        ("app.platform.adapters.planted", "from sqlite3 import connect\n", "SQLite only in the mirror package"),
        ("app.workspaces.planted", "import sqlite3\n", "SQLite only in the mirror package"),
        # The stand-in entry keeps the entry's own HTTP imports, so `http-at-the-edge`'s ignores still match.
        (
            "app.main",
            "import fastapi\nimport uvicorn\nimport socket\nimport sqlite3\n",
            "SQLite only in the mirror package",
        ),
        # S0103 round 1 (verifier F2): default-deny, so a package the contract does not name is held too.
        ("app.services.planted", "import sqlite3\n", "SQLite only in the mirror package"),
        ("app.selfcheck_twin", "import sqlite3\n", "SQLite only in the mirror package"),
        ("app.mirror_twin", "import sqlite3\n", "SQLite only in the mirror package"),
        ("app.boot.planted", "import fastapi\n", "Only the API edge and the entry know HTTP"),
        ("app.planted", "import starlette\n", "Only the API edge and the entry know HTTP"),
        ("app.api_twin", "import fastapi\n", "Only the API edge and the entry know HTTP"),
        ("app.services.planted", "import uvicorn\n", "Only the API edge and the entry know HTTP"),
        # Rule 3 for slice cores (S1018, BL-1033): indirect imports count (the session store does file I/O).
        ("app.importing.core.planted", "import app.platform.sessions\n", "Every slice core is pure"),
        ("app.importing.core.planted", "from app.platform.adapters import fs\n", "Every slice core is pure"),
        ("app.importing.core.session", "from pathlib import Path\n", "Every slice core is pure"),
        # Rule 2 (S1018): a slice's core never reaches its operations or use cases, a new core included.
        ("app.importing.core.planted", "import app.importing.operations\n", "Per-slice layers"),
        ("app.transactions.core.planted", "import app.transactions.operations\n", "Per-slice layers"),
        ("app.importing.core.planted", "import app.importing.usecases.planted\n", "Per-slice layers"),
        ("app.importing.usecases.planted", "import app.importing.operations\n", "Per-slice layers"),
        # S1507: the AI libraries, and the adapter that holds them, only in `app.platform.adapters.llm`.
        ("app.platform.planted", "import pydantic_ai\n", "The AI libraries only in the Llm adapter"),
        (
            "app.platform.adapters.planted",
            "from openai import AsyncOpenAI\n",
            "The AI libraries only in the Llm adapter",
        ),
        ("app.importing.planted", "import anthropic\n", "The AI libraries only in the Llm adapter"),
        ("app.platform.adapters.planted", "import httpx2\n", "The AI libraries only in the Llm adapter"),
        # S3008 round 1: the outgoing HTTP library only in its adapter, the adapter only from the composition root.
        ("app.prices.planted", "import httpx\n", "httpx only in the Http adapter"),
        ("app.platform.adapters.planted", "from httpcore import Request\n", "httpx only in the Http adapter"),
        ("app.planted", "import certifi\n", "httpx only in the Http adapter"),
        (
            "app.prices.planted",
            "import app.platform.adapters.http\n",
            "The Http adapter only from the composition root",
        ),
        ("app.mcp.planted", "import app.prices.lookups\n", "The edge never reaches the price clients"),
        ("app.api.planted", "import app.prices.lookups\n", "The edge never reaches the price clients"),
        ("app.prices.planted", "import socket\n", "Sockets only where they are used"),
        (
            "app.platform.planted",
            "from http.client import HTTPSConnection\n",
            "Sockets only where they are used",
        ),
        # The named exception (BL-1064): the boot's core still imports no I/O module itself.
        ("app.boot.core", "import os\n", "The boot core imports no I/O itself"),
        ("app.boot.core", "import app.platform.adapters.fs\n", "The boot core imports no I/O itself"),
    ],
)
def test_planted_violation_breaks_its_contract(tree: Path, module: str, text: str, contract: str) -> None:
    extras = ("app.api.routes", "app.workspaces.registry", "app.boot.lifecycle", "app.platform.adapters.fs")
    for extra in (*extras, "app.importing.usecases.planted"):  # S1018: a use-case layer for rule 2's plants
        if extra != module:
            plant(tree, extra, "")
    plant(tree, module, kept(tree, module) + text)
    r = lint_imports(tree)
    assert r.returncode != 0, f"planted {module}: {text!r} passed"
    # Every contract's name is printed with KEPT or BROKEN; the planted one must be the one that broke.
    # " BROKEN" may be followed by "(n ignored imports)" (S0039: the one-logger contract ignores its own package).
    broken = [line for line in r.stdout.splitlines() if " BROKEN" in line]
    assert any(contract in line for line in broken), r.stdout


# S0027 verifier F3: every forbidden entry of the purity contracts is planted on its own, so deleting one entry
# from `.importlinter` fails here. The lists are the spec (ARCHITECTURE.md §2.4 rules 3 and 7), not read from
# the contract file.
RULE_3_FORBIDDEN = (
    "fastapi",
    "pydantic",
    "sqlite3",
    "httpx",
    "portalocker",
    "os",
    "pathlib",
    "subprocess",
    "socket",
    "time",
    "random",
    "secrets",
    "uuid",
)
CONTENT_FORBIDDEN = (
    "app.platform",
    "app.mirror",
    "app.workspaces",
    "app.boot",
    "app.api",
    "app.main",
    *RULE_3_FORBIDDEN,
)
# S0040: the engine supervision table decides and the client does the I/O (EP-01): no adapter, no log writer, no
# process, thread, file or clock module. Every time comes in on an event.
SUPERVISION_FORBIDDEN = (
    "app.platform.adapters",
    "app.platform.observability.log",
    "app.platform.observability.redaction",
    "os",
    "pathlib",
    "subprocess",
    "threading",
    "queue",
    "socket",
    "signal",
    "time",
    "random",
    "secrets",
    "uuid",
    "datetime",
)


CORE_FORBIDDEN = (*RULE_3_FORBIDDEN, "app.platform.adapters")
"""Rule 3's list for a slice core (ARCHITECTURE.md §2.4 rule 3; S1018)."""
BOOT_CORE_FORBIDDEN = tuple(m for m in CORE_FORBIDDEN if m != "pathlib")
"""The boot core's direct imports (BL-1064): rule 3's list but `pathlib`, whose `PurePath` it reads names with."""


@pytest.mark.parametrize(
    ("source", "forbidden", "contract"),
    [
        *(("app.domain.planted", m, "domain is pure") for m in RULE_3_FORBIDDEN),
        *(("app.content.demo.planted", m, "content is pure") for m in CONTENT_FORBIDDEN),
        *(("app.platform.engine_supervision", m, "supervision table is pure") for m in SUPERVISION_FORBIDDEN),
        *(("app.importing.core.planted", m, "Every slice core is pure") for m in CORE_FORBIDDEN),
        *(("app.boot.core", m, "The boot core imports no I/O itself") for m in BOOT_CORE_FORBIDDEN),
    ],
)
def test_each_forbidden_entry_is_enforced(tree: Path, source: str, forbidden: str, contract: str) -> None:
    if forbidden.startswith("app."):
        plant(tree, f"{forbidden}.target", "")
    plant(tree, source, kept(tree, source) + f"import {forbidden}\n")
    r = lint_imports(tree)
    broken = [line for line in r.stdout.splitlines() if " BROKEN" in line]  # may end "(n ignored imports)"
    assert any(contract in line for line in broken), f"{source} importing {forbidden} passed: {r.stdout}"


def test_a_stale_ignore_fails_the_contract_run(tree: Path) -> None:
    """S0103 round 1: an ignore that matches no import is an error, never a warning, so a default-deny contract
    cannot keep an exemption the code no longer needs (the entry without its HTTP imports)."""
    plant(tree, "app.main", "import socket\n")  # its sockets kept (S3008 round 1): that contract's ignores match
    r = lint_imports(tree)
    assert r.returncode != 0
    assert "No matches for ignored import app.main -> fastapi" in r.stdout + r.stderr


def test_allowed_direction_passes(tree: Path) -> None:
    # Must pass: a higher layer importing a lower one (guards against contracts that refuse everything).
    plant(tree, "app.api.routes", "import app.platform\nimport app.domain\n")
    # S1018: a module of its own (the real clock is on the import core's chain, held by `cores-pure`).
    plant(tree, "app.platform.planted_clock", "import time\nimport app.domain\n")
    plant(tree, "app.mirror.reader", "import app.platform\n")
    plant(tree, "app.boot.lifecycle", "import app.workspaces\n")  # §2.3: boot may import kernel packages
    plant(tree, "app.workspaces.registry", "import app.mirror\nimport app.platform\n")  # §2.3: may import mirror
    plant(tree, "app.content.demo.planted", "import app.domain\nimport hashlib\n")  # §2.3: content may use domain
    plant(tree, "app.platform.observability.planted", "import logging\nimport structlog\n")  # its one home
    plant(tree, "app.mirror.planted", "import sqlite3\n")  # S0103: the mirror is SQLite's one home
    plant(tree, "app.api.planted", "import fastapi\nimport starlette\n")  # S0103: the edge knows HTTP
    # S1018: a slice core may use the domain and the platform's pure tables; its operations may import it.
    plant(tree, "app.importing.core.planted", "import app.domain\nimport app.platform.staged\nimport decimal\n")
    plant(tree, "app.importing.operations_planted", "import app.importing.core.planted\n")
    # S0040: the table may use the port's types, the codec's constants and the event registry (data).
    plant(
        tree,
        "app.platform.engine_supervision",
        "import math\nimport app.platform.engine\nimport app.platform.engine_protocol\n"
        "import app.platform.observability.events\n",
    )
    r = lint_imports(tree)
    assert r.returncode == 0, r.stdout + r.stderr


def lock_packages(lock_text: str) -> set[str]:
    return {p["name"] for p in tomllib.loads(lock_text).get("package", [])}


def test_beancount_is_not_importable_in_this_environment() -> None:
    # ADR-0054 decision 5: the main environment cannot import beancount.
    assert find_spec("beancount") is None
    assert find_spec("beanquery") is None


def test_lockfile_has_no_beancount() -> None:
    names = lock_packages((BACKEND / "uv.lock").read_text(encoding="utf-8"))
    assert "finzytrack-backend" in names  # the lock was parsed, not empty
    assert not names & {"beancount", "beanquery"}


def test_lock_check_sees_a_planted_beancount() -> None:
    planted = '[[package]]\nname = "beancount"\nversion = "3.2.0"\n'
    assert "beancount" in lock_packages(planted)


# -- every package has a place in the layers (S0230; S0228's architecture read, T9) ------------------------------------

LAYER_EXEMPT = {
    "app.content": "shipped content and the demo generator: pure, held by its own contract (`content-pure`)",
    "app.selfcheck": "the packaged build's engine self-check, an entry run on its own (`python -m app.selfcheck`)",
}
"""Top-level parts of `app` outside the kernel layers, each with why; every other one is a layer or on a layer's line
(ARCHITECTURE.md §2.4 rule 1; shared-layer §2.2)."""


def _contract(text: str, name: str) -> configparser.SectionProxy:
    parser = configparser.ConfigParser(interpolation=None)
    parser.read_string(text)
    return parser[f"importlinter:contract:{name}"]


def _lines(value: str) -> list[str]:
    return [line.strip() for line in value.splitlines() if line.strip() and not line.strip().startswith("#")]


def layered(text: str) -> tuple[set[str], set[str]]:
    """Every module the `kernel-layers` contract names (optional ones without their parentheses), and the slices' line:
    the line of independent packages (`a | b`) just below `app.mcp` (S2006, S2522: `app.builders | app.measures` sits
    between it and `app.ops`)."""
    layers = _lines(_contract(text, "kernel-layers")["layers"])
    names = {m.strip().strip("()") for line in layers for m in line.split("|")}
    slices = {m.strip() for m in layers[layers.index("app.mcp") + 1].split("|")}
    return names, slices


def layer_problems(text: str, parts: set[str]) -> list[str]:
    names, slices = layered(text)
    out = [f"{p}: in no kernel layer and not exempt" for p in sorted(parts - names - set(LAYER_EXEMPT))]
    forbidden = set(_lines(_contract(text, "edge-reads-the-registry")["forbidden_modules"]))
    if forbidden != slices:
        out.append(f"the slices' line {sorted(slices)} is not the edge's forbidden list {sorted(forbidden)}")
    return out


def top_level_parts(src: Path) -> set[str]:
    """Every top-level package (a folder with `__init__.py`) and module of `app`, by what is on disk."""
    app = src / "app"
    packages = {f"app.{p.name}" for p in app.iterdir() if p.is_dir() and (p / "__init__.py").exists()}
    modules = {f"app.{p.stem}" for p in app.glob("*.py") if p.name != "__init__.py"}
    return packages | modules


CONTRACTS = (BACKEND / ".importlinter").read_text(encoding="utf-8")


def test_T9_every_top_level_part_of_app_is_layered_or_exempt() -> None:
    parts = top_level_parts(BACKEND / "src")
    assert {"app.ops", "app.status", "app.query", "app.main"} <= parts  # the inventory reads the real tree
    assert layer_problems(CONTRACTS, parts) == []
    assert set(LAYER_EXEMPT) <= parts  # no stale exemption


def test_T9_a_new_package_in_no_layer_is_reported(tree: Path) -> None:
    plant(tree, "app.reports.operations", "")
    assert layer_problems(CONTRACTS, top_level_parts(tree)) == ["app.reports: in no kernel layer and not exempt"]


def test_T9_a_slice_on_the_line_the_edge_may_import_is_reported() -> None:
    line = (
        "    app.status | app.query | app.accounts | app.commodities | app.transactions | app.changes | app.importing"
        " | app.secrets | app.ai | app.metadata | app.agents | app.recipes"
        " | app.investments\n"
    )
    planted = CONTRACTS.replace(line, line.rstrip("\n") + " | app.reports\n", 1)
    assert planted != CONTRACTS
    (problem,) = layer_problems(planted, top_level_parts(BACKEND / "src") | {"app.reports"})
    assert "is not the edge's forbidden list" in problem


def test_T9_a_forbidden_module_off_the_slices_line_is_reported() -> None:
    planted = CONTRACTS.replace(
        "forbidden_modules =\n    app.status\n", "forbidden_modules =\n    app.boot\n    app.status\n", 1
    )
    assert planted != CONTRACTS
    (problem,) = layer_problems(planted, top_level_parts(BACKEND / "src"))
    assert "is not the edge's forbidden list" in problem


# -- every `*.core` is held to rule 3 (S1018, BL-1033; broad review B-3) -----------------------------------------------

CORE_EXCEPTIONS = {
    "app.boot.core": "BL-1064: reads the platform's outcome types from modules that do I/O; `boot-core-direct` holds "
    "its own imports",
}
"""Every `*.core` of `app` that `cores-pure` does not hold, each with its backlog row and the contract that holds what
it can (ARCHITECTURE.md §2.4 rule 3)."""


def cores(src: Path) -> set[str]:
    """Every module or package named `core` anywhere in `app`, by what is on disk."""
    app = src / "app"
    packages = {".".join(p.parent.relative_to(src).parts) for p in app.rglob("__init__.py") if p.parent.name == "core"}
    modules = {".".join((*p.parent.relative_to(src).parts, "core")) for p in app.rglob("core.py")}
    return packages | modules


def core_problems(text: str, found: set[str]) -> list[str]:
    held = set(_lines(_contract(text, "cores-pure")["source_modules"]))
    excepted = set(_lines(_contract(text, "boot-core-direct")["source_modules"]))
    out = [f"{c}: under no purity contract" for c in sorted(found - held - set(CORE_EXCEPTIONS))]
    out += [f"{c}: an exception the contract file does not hold" for c in sorted(set(CORE_EXCEPTIONS) - excepted)]
    return out


def test_every_core_is_pure_or_a_named_exception() -> None:
    found = cores(BACKEND / "src")
    assert {"app.importing.core", "app.boot.core"} <= found  # the inventory reads the real tree
    assert core_problems(CONTRACTS, found) == []
    assert set(CORE_EXCEPTIONS) <= found  # no stale exception


def test_a_new_slice_core_outside_the_contract_is_reported(tree: Path) -> None:
    plant(tree, "app.accounts.core.planted", "")
    assert core_problems(CONTRACTS, cores(tree)) == ["app.accounts.core: under no purity contract"]


def test_the_per_slice_layers_cover_every_slice() -> None:
    containers = set(_lines(_contract(CONTRACTS, "slice-layers")["containers"]))
    assert containers == layered(CONTRACTS)[1]
