#!/usr/bin/env python3
"""The strict type check once per target platform (S0113): `<package>/.venv/bin/pyright --pythonplatform <P>` for each
P in PLATFORMS, in parallel, with the package's own pinned `pyrightconfig.json` (only the platform is passed). Pyright
otherwise checks for the platform it runs on, so a macOS-only name (`fcntl.F_FULLFSYNC`) passed the type check on a Mac
and failed it on the Linux CI runner; a module that states its platform once at its top
(`if sys.platform != "darwin": raise ImportError(...)`) is checked in full for that platform and skipped for the others.

Windows joined in S0127 (BL-0260): each POSIX-only module states its platform once at its top or selects per platform
(`ledger_engine.fs.this_os`; a function that uses a POSIX-only name starts with `if sys.platform == "win32": raise ...`;
a POSIX-only test skips with `raise pytest.skip.Exception(...)`, the reason in `tests/windows_pending.py`).

No pass asks the network (S0178): the PyPI `pyright` wrapper otherwise asks pypi.org on every run whether a newer
pyright exists, and a slow DNS lookup turned a 6 s check into 50 s. Each child gets OFFLINE_ENV (skip that question;
run the pyright bundled in the wheel, which is the locked version, never an `npm install`) and loses DROPPED_ENV (a
forced or Pylance-matched version would fetch another pyright from npm or GitHub and check with it instead of the
lock's). Other variables pass through. Stated limits (the wrapper still reaches the network through `nodeenv`): on a
machine with no `node` on PATH it downloads node once; a parent `PYRIGHT_PYTHON_GLOBAL_NODE=0` does the same even
with node on PATH, and a parent `PYRIGHT_PYTHON_NODE_VERSION` re-installs node (`nodeenv --force`) on every pass.
Every machine that runs the gate has node, and neither variable is set by anything here.

Passes only when every pass ran and reported no error; each pass's output is printed under its platform, and a failure
names it. Used by the T0 pre-push hook and the manual CI run (`ci.yml`), for `backend/` and `engine/`.

Usage: python3 scripts/pyright_platforms.py <package dir>
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Final

PLATFORMS: Final = ("Darwin", "Linux", "Windows")
OFFLINE_ENV: Final = {"PYRIGHT_PYTHON_IGNORE_WARNINGS": "1", "PYRIGHT_PYTHON_USE_BUNDLED_PYRIGHT": "1"}
DROPPED_ENV: Final = frozenset({"PYRIGHT_PYTHON_FORCE_VERSION", "PYRIGHT_PYTHON_PYLANCE_VERSION"})


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__.strip().splitlines()[-1], file=sys.stderr)
        return 2
    package = Path(argv[0])
    pyright = package / ".venv" / "bin" / "pyright"
    if not pyright.is_file():
        print(f"pyright_platforms: {pyright} missing; run `uv sync --locked` in {package}", file=sys.stderr)
        return 1
    env = {k: v for k, v in os.environ.items() if k not in DROPPED_ENV} | OFFLINE_ENV
    runs = {
        p: subprocess.Popen(  # noqa: S603 (the package's own pyright, no shell)
            [str(pyright.absolute()), "--pythonplatform", p],
            cwd=package,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        for p in PLATFORMS
    }
    failed: list[str] = []
    for p, run in runs.items():
        out, _ = run.communicate()
        print(f"--- pyright --pythonplatform {p} ---\n{out.rstrip()}")
        if run.returncode != 0:
            failed.append(p)
    for p in failed:
        print(f"pyright_platforms: pyright --pythonplatform {p}: FAILED", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
