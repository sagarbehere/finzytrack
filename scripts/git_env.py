#!/usr/bin/env python3
"""Git's repository-locating environment, cleared before tests run (S0229, the escape of 2026-12-03).

Inside a linked worktree git runs a hook with an absolute `GIT_DIR` (the worktree's git folder, whose common folder is
the main checkout's `.git`). A test that runs `git -C <scratch> init` or `git config` with that environment writes into
the real repository instead of its scratch one: `GIT_DIR` outranks `-C` and the current folder. Every gate place that
starts tests clears these variables first (the pre-push hook, `run_meta_tests.py`, the Stop hook, `mutants.py`), and
the test helpers that run git on a scratch repository build their environment with `isolated()`.

`LOCATING` is what `git rev-parse --local-env-vars` names (git's own list of the variables local to one repository,
the ones git clears when it runs a command in another repository), except `GIT_NO_REPLACE_OBJECTS`, which the push
gate keeps exported (S0031 verifier F2), plus `GIT_NAMESPACE` and `GIT_DISCOVERY_ACROSS_FILESYSTEM`. A meta-test
holds it to the installed git's list. `GIT_CEILING_DIRECTORIES` is kept: it only stops git's upward search, so a
user's value can never point a test at a repository.

Usage: python3 scripts/git_env.py --names     (one name per line, for a hand run; the gates clear them in `gate_timer.py`)
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping, MutableMapping
from pathlib import Path

LOCATING: tuple[str, ...] = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_IMPLICIT_WORK_TREE",
    "GIT_COMMON_DIR",
    "GIT_INDEX_FILE",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_GRAFT_FILE",
    "GIT_REPLACE_REF_BASE",
    "GIT_SHALLOW_FILE",
    "GIT_PREFIX",
    "GIT_CONFIG",
    "GIT_CONFIG_PARAMETERS",
    "GIT_CONFIG_COUNT",
    "GIT_NAMESPACE",
    "GIT_DISCOVERY_ACROSS_FILESYSTEM",
)
# Kept exported by the gates on purpose; in git's local list, not in LOCATING (a scratch repository's tests may pop it)
KEPT = ("GIT_NO_REPLACE_OBJECTS",)


def scrubbed(env: Mapping[str, str] | None = None) -> dict[str, str]:
    """A copy of `env` (default: this process's environment) without the locating variables."""
    source = os.environ if env is None else env
    return {k: v for k, v in source.items() if k not in LOCATING}


def scrub(environ: MutableMapping[str, str] | None = None) -> None:
    """Remove the locating variables from `environ` (default: this process's environment, so every process it starts
    inherits the cleared one)."""
    target = os.environ if environ is None else environ
    for name in LOCATING:
        target.pop(name, None)


def isolated(config: Path | None = None, env: Mapping[str, str] | None = None) -> dict[str, str]:
    """The environment for git on a scratch repository: scrubbed, with git's defaults for replacement objects, no
    system config and `config` (a file of the test's, made empty when missing; default: none, the null device) as the
    global one."""
    if config is not None and not config.exists():
        config.write_text("")
    out = {k: v for k, v in scrubbed(env).items() if k not in KEPT}
    out.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull if config is None else str(config))
    return out


def main(argv: list[str]) -> int:
    if argv == ["--names"]:
        print("\n".join(LOCATING))
        return 0
    print(__doc__.rsplit("Usage: ", 1)[1].strip(), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
