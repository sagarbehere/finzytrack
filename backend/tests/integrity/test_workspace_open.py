"""P1 integrity tests for opening a workspace (review:27 §1(d), Appendix B): L1-04 (M3 since S0199). I6 runs on the real
switch path in `test_failed_open.py` since S0204.

Spec: INV-29 (record only after `READY`/`WARMING`; a missing ledger is never created), INV-30 (opening never writes
the folder), ADR-0019 (a missing ledger is `LEDGER_UNAVAILABLE`, never auto-created), ADR-0015 (the v0.3 "export the
mirror" endpoints are not rebuilt), review:23 §3.3 step 3.4 and §3.9 (a failed open is never persisted; opening builds
a new container and nothing is swapped in place), ARCHITECTURE.md §2.2 (`platform/adapters` is the only place that
does real I/O) and ADR-0054 (ledger writes happen in the engine, through the write contract).

L10.M-1's test moved to `test_missing_ledger.py` in S0173, against the boot, the first open built.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pytest

from tests.integrity.planned import planned

APP = Path(__file__).resolve().parents[2] / "src" / "app"


# Calls that write or remove a file, by name wherever they appear (S0029 verifier F1: the adapters' own write
# functions count too, a Path method's mode is its first argument, and `Path.replace` takes one argument).
WRITE_NAMES = {
    "write_text",
    "write_bytes",
    "atomic_replace",
    "touch",
    "unlink",
    "rmdir",
    "symlink_to",
    "hardlink_to",
    "mkstemp",
    "NamedTemporaryFile",
    "rename",
    "renames",
}
WRITE_FUNCS = {("os", f) for f in ("replace", "link", "symlink", "remove", "truncate", "open")} | {
    ("shutil", f) for f in ("copy", "copy2", "copyfile", "copytree", "move", "rmtree")
}
# Modules outside platform/adapters/ that may call an adapter's write function: the app-level stores, once built,
# each added here as a reviewed change. A ledger file is never among their targets: the engine writes ledgers
# through the write contract (ADR-0054, ADR-0008). Empty until the first such store lands.
ALLOWED_WRITERS: set[str] = set()


# S0331 round 1 (V-4): `os.open` counts as a write unless its flags, written in place, are built only from these
# names with `|` (or a conditional whose both sides are): the bridge's key file is opened without waiting, read only.
# A flag held in a variable, a call, or any other flag (O_WRONLY, O_RDWR, O_CREAT, O_TRUNC, O_APPEND, ...) counts.
READ_ONLY_FLAGS = {"O_RDONLY", "O_NONBLOCK", "O_CLOEXEC", "O_BINARY", "O_NOFOLLOW", "O_DIRECTORY", "O_NOINHERIT"}


def _read_only(flags: ast.expr) -> bool:
    if isinstance(flags, ast.BinOp) and isinstance(flags.op, ast.BitOr):
        return _read_only(flags.left) and _read_only(flags.right)
    if isinstance(flags, ast.IfExp):
        return _read_only(flags.body) and _read_only(flags.orelse)
    return (
        isinstance(flags, ast.Attribute)
        and isinstance(flags.value, ast.Name)
        and flags.value.id == "os"
        and flags.attr in READ_ONLY_FLAGS
    )


def _os_open_reads(node: ast.Call) -> bool:
    """An `os.open` call whose flags, written in place, only read."""
    arg = node.args[1] if len(node.args) > 1 else next((k.value for k in node.keywords if k.arg == "flags"), None)
    return arg is not None and _read_only(arg)


def _mode(node: ast.Call, index: int) -> object:
    if len(node.args) > index:
        arg = node.args[index]
        return arg.value if isinstance(arg, ast.Constant) else None
    kw = next((k.value for k in node.keywords if k.arg == "mode"), None)
    return kw.value if isinstance(kw, ast.Constant) else None


def _writes(node: ast.Call) -> bool:
    """The scan's rule for one call: does it write or remove a file (S0331 round 2, R2-2: factored out to be tested)."""
    func = node.func
    owner = func.value.id if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) else ""
    name = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else ""
    # builtin open(path, mode) has the mode second; Path.open(mode) first
    mode = _mode(node, 1) if isinstance(func, ast.Name) else _mode(node, 0) if name == "open" else None
    return (
        name in WRITE_NAMES
        or ((owner, name) in WRITE_FUNCS and not ((owner, name) == ("os", "open") and _os_open_reads(node)))
        or (name == "open" and isinstance(mode, str) and any(c in mode for c in "wax+"))
        or (name == "replace" and isinstance(func, ast.Attribute) and owner != "os" and len(node.args) == 1)
    )


def _file_writes() -> list[str]:
    """Calls that write files in any `app` module outside `platform/adapters/` (ARCHITECTURE.md §2.2)."""
    hits: list[str] = []
    for path in sorted(APP.rglob("*.py")):
        rel = path.relative_to(APP).as_posix()
        if rel.startswith("platform/adapters/") or rel in ALLOWED_WRITERS:
            continue
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Call) and _writes(node):
                func = node.func
                owner = func.value.id if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) else ""
                name = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else ""
                hits.append(f"{rel}:{node.lineno} {owner}.{name}")
    return hits


@pytest.mark.fixme(id="L1-04", due="L-Workspaces", reason="capability not built")
def test_seeding_goes_through_the_write_contract_and_no_mirror_export_endpoint_exists(tmp_path: Path) -> None:
    """Seeding and seed refresh cannot bypass the write lock (review:L1 L1-04): the main sidecar writes no file outside
    its I/O adapters, nothing outside them calls an adapter's write function (ledger writes are the engine's, through
    the contract that takes the locks, ADR-0054 and ADR-0008), demo seeding hands its file to the writer as a plan
    instead of writing it, and the unlocked v0.3 mirror export endpoints do not exist (ADR-0015).

    Interface: `seed_demo` (review:27 M3 (d): "writes the generated demo into the demo workspace … through the
    contract's file-creation path"). Assumed, not decided: `app.boot.demo.seed_demo(demo_root, writer=...)` calling
    `writer.commit(plan)` once, with `plan.creates` naming the files; `create_app` taking a no-I/O container factory.
    """
    assert _file_writes() == []

    create_app = planned("app.api", "create_app")
    seed_demo = planned("app.boot.demo", "seed_demo")
    paths = {route.path for route in create_app(lambda: None).routes}
    assert not {p for p in paths if p.endswith(("/ledger/export", "/export/status")) or "/mirror/export" in p}

    plans: list[Any] = []

    class RecordingWriter:  # stands in for the engine client's commit, which takes the locks (ADR-0008)
        def commit(self, plan: Any) -> Any:
            plans.append(plan)
            return plan

    demo_root = tmp_path / "demo"
    seed_demo(demo_root, writer=RecordingWriter())
    assert len(plans) == 1
    assert "main.beancount" in {Path(p).name for p in plans[0].creates}
    assert not (demo_root / "main.beancount").exists()  # seeding did not write the ledger itself


@pytest.mark.parametrize(
    ("call", "reads"),
    [
        ("os.open(p, os.O_RDONLY)", True),
        ("os.open(p, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)", True),
        ("os.open(p, os.O_RDONLY | os.O_BINARY if w else os.O_RDONLY | os.O_NONBLOCK)", True),
        ("os.open(p, flags=os.O_RDONLY)", True),
        ("os.open(p, os.O_WRONLY)", False),
        ("os.open(p, os.O_RDWR)", False),
        ("os.open(p, os.O_RDONLY | os.O_CREAT)", False),
        ("os.open(p, os.O_RDONLY | os.O_TRUNC)", False),
        ("os.open(p, os.O_RDONLY if w else os.O_WRONLY)", False),
        ("os.open(p, flags)", False),
        ("os.open(p, os.O_RDONLY | extra)", False),
        ("os.open(p, other.O_RDONLY)", False),
        ("os.open(p, 0)", False),
        ("os.open(p)", False),
    ],
)
def test_the_write_scan_lets_through_only_an_os_open_whose_flags_only_read(call: str, reads: bool) -> None:
    """S0331 round 1 (V-4): the scan's one exception (`_os_open_reads`) holds only for flags written in place from
    read-only names; anything else is still a write."""
    node = ast.parse(call, mode="eval").body
    assert isinstance(node, ast.Call)
    assert _os_open_reads(node) is reads


@pytest.mark.parametrize(
    ("call", "writes"),
    [
        ("os.open(p, os.O_WRONLY)", True),
        ("os.open(p, os.O_RDONLY | os.O_CREAT)", True),
        ("os.open(p, flags)", True),
        ("os.open(p)", True),
        ("os.open(p, os.O_RDONLY)", False),
        ("os.open(p, os.O_RDONLY | os.O_BINARY if w else os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)", False),
        ("os.replace(a, b)", True),
        ("open(p, 'w')", True),
        ("open(p)", False),
    ],
)
def test_the_write_scan_counts_a_writing_os_open_and_lets_through_only_a_reading_one(call: str, writes: bool) -> None:
    """S0331 round 2 (R2-2): the scan itself (`_writes`, the rule `_file_writes` applies to every call outside the
    adapters) uses the read-only exception for `os.open` only when its flags only read; any other `os.open` writes."""
    node = ast.parse(call, mode="eval").body
    assert isinstance(node, ast.Call)
    assert _writes(node) is writes
