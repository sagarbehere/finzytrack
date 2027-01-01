#!/usr/bin/env python3
"""The pre-push hook's first step (S0031, the M0 gate red team H1 and H2): make the checks see what is pushed.

The pre-push checks run on the working tree. They test the pushed commits only when the tree IS the pushed commit,
so this script refuses the push unless:
  - every ref being pushed points at HEAD (a tag is peeled to its commit); pushing another branch or an older
    commit is refused, as is a ref name or sha that does not resolve;
  - the tree is clean: `git status` shows no tracked change and no untracked file that is not ignored (read with
    the file-system monitor off and untracked files shown, whatever the clone's config says);
  - no index entry hides a change from `git status` (assume-unchanged or skip-worktree);
  - no ignored file could change what the checks run: an ignored source or config file (`.py`, `.ts`, `.toml`,
    `conftest.py`, ...) is refused anywhere except in the dot-named cache folders of TRUSTED_DIR_NAMES and the
    dependency and build folders of TRUSTED_PATHS, whose content the runners do not collect; inside `__pycache__`
    only bytecode (`.pyc`) is accepted, which Python never imports without its source.
    Stated limit: a forged `.pyc` carrying a tracked source's timestamp and size would run instead of that source;
    building one is a deliberate act, out of reach like the guard's deliberately built commands (PROCESS.md §11).
  - no replacement object or graft changes what git shows (S0031 verifier F2): with a `refs/replace/*` ref or
    `info/grafts`, every local read (checkout, status, rev-list, cat-file) can see other objects than the ones
    `git push` sends, so either one refuses the push; every git read here also runs with replacements off
    (the hooks export GIT_NO_REPLACE_OBJECTS=1 too);
  - git's environment names the git folder found from this folder (S0229): inside a linked worktree git gives the
    hook an absolute GIT_DIR, and every check starts without it (`scripts/gate_timer.py`), so a GIT_DIR or a
    GIT_WORK_TREE that names another repository is refused. The comparison is of git folders: GIT_COMMON_DIR,
    GIT_OBJECT_DIRECTORY or GIT_INDEX_FILE aimed elsewhere pass here and fail the HEAD and tree checks instead.
A ref deletion pushes no commit and is let through here (the guard hook refuses deletions by agents).

On success it prints one line per pushed ref for `check_staged.py --range` and `privacy_scan.py --range`:
  - an existing remote branch: REMOTE_SHA..LOCAL_SHA (git reports REMOTE_SHA from the remote itself);
  - a new remote branch, or a remote sha this clone does not have: MERGE_BASE..LOCAL_SHA with the remote's own
    `next` (read with `git ls-remote` at the URL the push goes to, never from this clone's remote-tracking refs,
    which a commit can move); when the remote has none, FLOOR..LOCAL_SHA, where FLOOR is the commit that started
    v0.4 from an empty tree (so the legacy history below it is not read); the bare LOCAL_SHA (its whole history)
    only when FLOOR is not below it. The findings already in v0.4's public history (six blobs and one commit
    message, by exact sha) are excused by `privacy_scan.HISTORY_BASELINE`, so FLOOR..HEAD passes on known history
    and refuses anything new (S0031 verifier R2-4);
  and, for a pushed annotated tag, `tag TAG_SHA` for it and for every tag object it points through (a tag of a
  tag), whose messages `privacy_scan.py --tag-message` scans.

With `--still HEAD_SHA` (the last step of the pre-push hook, S0031 verifier F3) it checks only that HEAD is still
HEAD_SHA and the tree is still clean: another process (a parallel agent, an editor's autosave) that changed the
tree during the ~90 s of checks changed what they tested. Stated limit: a change made and undone between the two
checks is not seen. With `--config DIGEST` (S0229, the escape of 2026-12-03) it also checks that the repository's
git config files (the common `config` and this worktree's `config.worktree`) still have the bytes whose digest
`--config-digest` printed at the start of the checks: a test that reached the real repository through git's
environment once set `core.bare = true` and a `[user]` there. Stated limit: a change made and undone during the checks,
and a change to any other file of the git folder, are not seen.

With `--mode` (S0141, BL-0308; owner, 2026-11-21: "I'm accepting the inbox note as written", change C) it reads the
pre-push lines on stdin and prints the gate's mode, `mid-slice` or `full`, and always exits 0. It prints `mid-slice`
only when all of these hold, and `full` otherwise (also when it cannot read something, so the default is the whole
gate):
  - the input is well formed and pushes at least one branch; every pushed ref is a branch (`refs/heads/`) whose new
    commit is HEAD; no tag is pushed (a tag is a release mark) and nothing is only deleted;
  - the HEAD commit's message, read from the raw commit object (so no git configuration changes the reading), has a
    trailer block: a last paragraph after the subject, every line of it `Key: value` (the key letters, digits and
    `-`, then `: `), and in that block exactly one line whose key is `Gate` in any case, and that line is exactly
    `Gate: mid-slice`.
A mark anywhere else (the subject, a body paragraph, a last paragraph with a prose line, an earlier commit of the
range, a tag message, an environment variable) is not read. The pre-push hook runs the full-only checks unless this
prints exactly `mid-slice` and exits 0; it runs `vue-tsc` in the mid-slice and full modes (S1005, IMP-0132).
Stated limit: nothing stops a commit that lands a slice from carrying the mark (the gates' self-defence is frozen,
PROCESS.md section 9); the whole-tree checks then run at the next unmarked push, and the range checks ran on this one.

A third mode, `docs` (S0172, BL-0317; owner, 2026-11-28, IMP-0081, on BL-0317's row): a push that is not mid-slice
and whose changes since the last commit that passed a full or docs gate in this clone touch only document paths runs
the doc checks and not the package checks. `--mode` prints `docs` only when, besides the branch and HEAD rules above:
  - this clone's green record (`<git-path finzytrack>/green-push`, one full commit name and a newline) names a commit
    that is an ancestor of HEAD (or HEAD itself);
  - every entry of `git diff --raw --no-renames` from it to HEAD is a regular file (mode 100644 or 100755) on both
    sides, or added or deleted as one, at a path `doc_path` accepts: under `design/` and not a path of PACKAGE_READS
    (what a package check reads), or exactly one of ROOT_DOCS (the root's Markdown files no package check reads),
    compared without case (a case-insensitive disk holds one file for both spellings).
Anything else, unreadable included, is `full`. The base is the clone's green record, never the remote's tip: a
mid-slice push puts code on the remote that only the light gate checked (the S0172 journal). Which checks read which
paths is the S0172 journal's inventory; `test_push_gate.DocsSelectionInventory` keeps the package reads current.
Its stated limit: a walk from a root bound under another name, a case variant of design, and non-code files are not seen; a reviewer adding a folder walk in package code checks it by hand.

The full mode's parts (S1080, BL-1183; owner, 2026-12-31, OQ-2 "C", IMP-0152): `--parts` prints which parts' suites
(format, lint, types and tests of the engine, backend, frontend and shell; PART_CHECKS) a full push runs: `none`, or
the names in PARTS order one space apart. Only when the push is of branches at HEAD (as for `--mode`) and the changes
from the green record to HEAD read as for the docs mode, a part is named when a changed path reaches it (`reach`: the
first folder's rule in REACH, compared without case; the paths of CROSS_READS, which another part's suite reads; no
part for a document path, or under SCRIPTS_NO_PART; every part for a root file that is not a document and for a folder
REACH does not list), or reaches a part it builds on (BUILDS_ON: screen <- contract <- server <- engine). Anything
else (no record, a record not below HEAD, a link, a submodule, a tag, a deletion, anything unreadable, an exception)
prints every part. `test_push_gate.PartsReachInventory` keeps REACH and CROSS_READS complete: every tracked top-level
folder has its rule, and every path a package's code names outside its folder reaches that package. Stated limits:
those of that scan (a path never spelled from a top-level folder at a string's start is not seen), and a tool
environment changed without a tracked change; CI runs every suite.

With `--still HEAD_SHA --record MODE` the last step also writes the green record, HEAD_SHA, when the tree check passed,
MODE is exactly `full` or `docs`, and the check timer's log of this hook run (`last-run-pre-push.json`, its `run` equal
to `FT_GATE_RUN`) holds every check RECORD_NEEDS names for that mode and only passed checks (S1080: in the full mode,
less the checks of the parts `--parts` would not name, read again here; a skipped part is green at HEAD because
nothing it reads changed since the record, where it passed). Otherwise the record is
left as it was. A failure to write it is ignored: the next push then compares against an older commit or runs
everything. Stated limits: the record is this clone's; an agent can write it (the gates' self-defence is frozen,
PROCESS.md section 9); a log the timer failed to save (it ignores write errors) can lack a failed check, which only a
later write failure of the same run could hide; a tool environment changed without a tracked change is not seen.

The whole-tree pass (BL-1023; owner, 2026-12-18, "Yes to all", OQ-6 B (1)): the staged-file guard and the privacy scan
over every tracked file run in every full push, and in a mid-slice or docs push only when the scanners or their lists
changed since this clone's last passing pass. `--scan-key` prints the digest of what that pass reads besides the tree
(SCANNER_FILES, the Python version and the owner's denylist; `scanner_key`), which the hook reads before any check.
`--whole-tree MODE KEY` prints `skip` only when MODE is exactly `mid-slice` or `docs` and the record
(`<git-path finzytrack>/scanned-tree`: a full commit name, a space, the key and a newline) names HEAD or a commit below
it with exactly KEY; else `run`, also when anything cannot be read, and it always exits 0. `--still ... --scan-key KEY`
writes that record, HEAD and KEY, when the tree check passed and this hook run's log holds both whole-tree checks, each
passed. The range scans read every blob a push adds on every push, so a skipped pass leaves nothing pushed unread.
Stated limits: the record is this clone's and an agent can write it, like the green record; a blob of
`privacy_scan.HISTORY_BASELINE` (already public) added again passes the range scan, so only the next full push
refuses it; content in HEAD's tree that reached the remote without this clone's gate (another clone's push, an edit
or merge made on GitHub and pulled here) is not refused by this clone's mid-slice or docs pushes, only by a full push
and by CI's whole-tree scan (it is already public: a lost alarm, not a new leak; S1044 verifier V4).

Usage (from .githooks/pre-push):  python3 scripts/check_push.py <remote> [<push url>] < <pre-push stdin>
                                  python3 scripts/check_push.py --mode < <pre-push stdin>
                                  python3 scripts/check_push.py --parts < <pre-push stdin>
                                  python3 scripts/check_push.py --config-digest
                                  python3 scripts/check_push.py --scan-key
                                  python3 scripts/check_push.py --whole-tree <mode> <key>
                                  python3 scripts/check_push.py --still <HEAD sha> [--record <mode>] [--config <digest>]
                                                                [--scan-key <key>]
Exit 0 = lines printed (maybe none), 1 = refused.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import PurePosixPath

import git_env  # S0229: git's repository-locating variables

ZERO = "0" * 40
SHA = re.compile(r"^[0-9a-f]{40}$")
# Ignored cache folders matched by name anywhere: a dot name is not an importable package, pytest skips dot
# folders and the test globs do not match them.
TRUSTED_DIR_NAMES = {".venv", ".pytest_cache", ".ruff_cache", ".import_linter_cache", ".mypy_cache", ".hypothesis",
                     ".vite", ".pnpm-store", ".stryker-tmp", ".vscode", ".idea"}  # the last two: editor settings
# Dependency and build folders, matched by their exact place (a `node_modules` elsewhere could be imported by
# unittest discovery as a package): their content is installed or generated, and no runner collects code there.
TRUSTED_PATHS = ("frontend/node_modules/", "shell/src-tauri/target/", "shell/src-tauri/gen/", "frontend/dist/",
                 "frontend/test-results/", "frontend/playwright-report/", "build/", "backend/mutants/",
                 "backend/htmlcov/", "htmlcov/", "mutants/", "frontend/reports/", "reports/")  # reports: Stryker
# Claude Code's own ignored state (agent worktrees, schedules, local settings): no git hook or test runner reads
# it. Its hooks folder is excluded: the guard meta-tests import from it.
TRUSTED_CLAUDE = (".claude/",)
UNTRUSTED_CLAUDE = (".claude/hooks/",)
# The commit that started v0.4 from an empty tree on next ("next: start v0.4 from an empty tree; .gitignore first").
FLOOR = "2777d57fb52ab00252a022545aeb4e1161cfae41"  # a commit name  privacy-scan: allow secret-entropy
CODE_SUFFIXES = {".py", ".pyc", ".pyo", ".pth", ".pyi", ".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs",
                 ".cjs", ".vue", ".toml", ".cfg", ".ini", ".rs", ".sh", ".bash", ".zsh", ".json", ".jsonc", ".json5",
                 ".yaml", ".yml"}
CODE_NAMES = {"conftest.py", "pytest.ini", "tox.ini", "setup.cfg", "Makefile", ".importlinter", ".npmrc",
              ".python-version", ".editorconfig", ".browserslistrc"}
# Tool configuration and ignore files by name pattern: `.prettierignore`, `.eslintrc*`, `.prettierrc*`, ...
CODE_NAME = re.compile(r"^\.(?:[a-z0-9-]+ignore|[a-z0-9-]+rc(?:\..*)?)$", re.I)


@dataclass(frozen=True)
class Ref:
    local_ref: str
    local_sha: str
    remote_ref: str
    remote_sha: str


def parse_refs(text: str) -> tuple[list[Ref], list[str]]:
    refs: list[Ref] = []
    problems: list[str] = []
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        parts = line.split()
        if len(parts) != 4 or not SHA.match(parts[1]) or not SHA.match(parts[3]):
            problems.append(f"pre-push input line {n} is not '<local ref> <sha> <remote ref> <sha>': {line[:120]!r}")
            continue
        refs.append(Ref(*parts))
    return refs, problems


def git(*args: str, check: bool = True) -> str:
    proc = subprocess.run(["git", "--no-replace-objects", "-c", "core.fsmonitor=false", *args], capture_output=True,
                          text=True, errors="surrogateescape", env={**os.environ, "GIT_NO_REPLACE_OBJECTS": "1"})
    if check and proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:3])}: {proc.stderr.strip()[-300:]}")
    return proc.stdout if proc.returncode == 0 else ""


def git_dir_elsewhere() -> str | None:
    """S0229: every check starts without git's repository-locating variables (`scripts/gate_timer.py`) and finds the
    repository from this folder; None when that is the git folder git named for this hook (its GIT_DIR in a linked
    worktree), else the refusal."""

    def found(env: dict[str, str]) -> str | None:
        proc = subprocess.run(["git", "rev-parse", "--absolute-git-dir"], capture_output=True, text=True, env=env)
        out = proc.stdout.strip()
        return os.path.realpath(out) if proc.returncode == 0 and out else None

    named, here = found(dict(os.environ)), found(git_env.scrubbed())
    if named is not None and named == here:
        return None
    return (f"git's environment names another git folder ({named or '?'}) than this folder's ({here or '?'}); the "
            "checks start without it, so they would read another repository. Push from the work tree you push")


def commit_of(sha: str) -> str | None:
    out = git("rev-parse", "--verify", "--quiet", f"{sha}^{{commit}}", check=False).strip()
    return out if SHA.match(out) else None


def untrusted_ignored(entries: list[str], walk=os.walk) -> list[str]:
    """Ignored source and config files outside the trusted folders. `entries` are `git status --ignored` paths:
    a folder ends with '/' and is searched, skipping trusted folders inside it."""
    bad: list[str] = []

    def is_code(rel: str) -> bool:
        p = PurePosixPath(rel)
        if p.parent.name == "__pycache__" and p.suffix == ".pyc":
            return False  # bytecode beside its source's folder; never imported without the source
        return p.name in CODE_NAMES or p.suffix.lower() in CODE_SUFFIXES or bool(CODE_NAME.match(p.name))

    def trusted(rel: str) -> bool:
        if rel.startswith(TRUSTED_CLAUDE) and not rel.startswith(UNTRUSTED_CLAUDE) and rel != ".claude/":
            return True
        return rel.startswith(TRUSTED_PATHS) or any(part in TRUSTED_DIR_NAMES for part in PurePosixPath(rel).parts)

    for entry in entries:
        if trusted(entry):
            continue
        if not entry.endswith("/"):
            if is_code(entry):
                bad.append(entry)
            continue
        for dirpath, dirnames, filenames in walk(entry):
            rel_dir = dirpath.replace(os.sep, "/").rstrip("/") + "/"
            dirnames[:] = [d for d in dirnames if not trusted(rel_dir + d + "/")]
            bad += [rel_dir + f for f in filenames if is_code(rel_dir + f)]
    return bad


def tree_problems() -> list[str]:
    problems: list[str] = []
    replaced = git("for-each-ref", "--format=%(refname)", "refs/replace/").split()
    grafts = git("rev-parse", "--git-path", "info/grafts").strip()
    if replaced or (grafts and os.path.exists(grafts)):
        problems.append(f"replacement objects or grafts change what git shows ({(replaced or [grafts])[0]}); the "
                        "checks would not read what is pushed. Remove them (git replace -d, or the grafts file) first")
    status = git("status", "--porcelain=v1", "-z", "--untracked-files=all", "--ignore-submodules=none")
    dirty = [e for e in status.split("\0") if e]
    if dirty:
        problems.append(f"the working tree differs from HEAD ({len(dirty)} entr(y/ies), e.g. {dirty[0]!r}); the checks "
                        "would test files that are not pushed. Commit or remove them first")
    hidden = [ln[2:] for ln in git("ls-files", "-v", "-z").split("\0") if ln[:1].islower() or ln[:1] == "S"]
    if hidden:
        problems.append(f"{len(hidden)} index entr(y/ies) hide changes from git status (assume-unchanged or "
                        f"skip-worktree), e.g. {hidden[0]!r}; clear them with git update-index first")
    ignored = git("status", "--porcelain=v1", "-z", "--ignored=traditional", "--untracked-files=normal")
    entries = [e[3:] for e in ignored.split("\0") if e.startswith("!! ")]
    bad = untrusted_ignored(entries)
    if bad:
        problems.append(f"ignored source or config file(s) the checks could load, e.g. {bad[0]!r} ({len(bad)} in "
                        "all); move or remove them first")
    return problems


def object_type(sha: str) -> str:
    return git("cat-file", "-t", sha, check=False).strip()


def remote_next(remote: str) -> str | None:
    if not remote:
        return None
    out = git("ls-remote", "--", remote, "refs/heads/next", check=False).split()
    return out[0] if out and SHA.match(out[0]) else None


def ranges_for(refs: list[Ref], remote: str) -> list[str]:
    out: list[str] = []
    for r in refs:
        if r.local_sha == ZERO:
            continue
        tip = commit_of(r.local_sha)
        base = r.remote_sha if r.remote_sha != ZERO and commit_of(r.remote_sha) else None
        if base is None:
            nxt = remote_next(remote)
            if nxt and commit_of(nxt):
                mb = git("merge-base", r.local_sha, nxt, check=False).strip()
                base = mb if SHA.match(mb) else None
            elif tip and commit_of(FLOOR) and _is_ancestor(FLOOR, tip):
                base = FLOOR
        out.append(f"{base}..{tip}" if base else f"{tip}")
        out += [f"tag {t}" for t in tag_chain(r.local_sha)]
    return out


def tag_chain(sha: str) -> list[str]:
    """The tag objects from `sha` down to the first object that is not a tag (S0031 verifier R2-6)."""
    chain: list[str] = []
    while SHA.match(sha) and object_type(sha) == "tag" and sha not in chain and len(chain) < 100:
        chain.append(sha)
        header = git("cat-file", "tag", sha, check=False).split("\n", 1)[0]
        sha = header.split()[1] if header.startswith("object ") and len(header.split()) == 2 else ""
    return chain


def _is_ancestor(a: str, b: str) -> bool:
    return subprocess.run(["git", "--no-replace-objects", "merge-base", "--is-ancestor", a, b],
                          capture_output=True).returncode == 0


def main(argv: list[str] | None = None, stdin: str | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--still"]:
        options = dict(zip(argv[2::2], argv[3::2], strict=False))
        # S0229: a misspelt option is no silent pass
        if len(argv) % 2 or set(options) - {"--record", "--config", "--scan-key"}:
            print(f"pre-push: refused: check_push.py --still: unknown arguments {argv[2:]}", file=sys.stderr)
            return 1
        return still(argv[1] if len(argv) > 1 else "", options.get("--record"), options.get("--config"),
                     options.get("--scan-key"))
    if argv == ["--scan-key"]:
        try:
            print(scanner_key())
        except Exception as exc:  # noqa: BLE001 - any failure: the hook runs the whole-tree pass
            print(f"pre-push: the scanners' key cannot be read ({exc}); the whole-tree pass runs", file=sys.stderr)
            return 1
        return 0
    if argv[:1] == ["--whole-tree"]:
        return print_whole_tree(argv[1:])
    if argv == ["--config-digest"]:
        try:
            print(config_digest())
        except (OSError, RuntimeError) as exc:
            print(f"pre-push: refused: cannot read the repository's git config: {exc}", file=sys.stderr)
            return 1
        return 0
    if argv[:1] == ["--mode"]:
        return print_mode(stdin)
    if argv[:1] == ["--parts"]:
        return print_parts(stdin)
    remote = (argv[1] if len(argv) > 1 and argv[1] else argv[0]) if argv else ""  # the push URL when git gives it
    refs, problems = parse_refs(sys.stdin.read() if stdin is None else stdin)
    elsewhere = git_dir_elsewhere()
    if elsewhere:
        problems.append(elsewhere)
    head = commit_of("HEAD")
    for r in refs:
        if r.local_sha == ZERO:
            continue
        tip = commit_of(r.local_sha)
        if tip is None:
            problems.append(f"{r.local_ref}: {r.local_sha[:12]} is not a commit here")
        elif tip != head:
            problems.append(f"{r.local_ref} ({tip[:12]}) is not HEAD ({(head or '?')[:12]}); the checks run on the "
                            "working tree, so only HEAD can be pushed. Check out what you push, or push HEAD")
    if not problems:
        problems += tree_problems()
    if problems:
        for p in problems:
            print(f"pre-push: refused: {p}", file=sys.stderr)
        return 1
    for rng in ranges_for(refs, remote):
        print(rng)
    return 0


MID_SLICE = "mid-slice"
FULL = "full"
DOCS = "docs"
GREEN = "green-push"
# Document paths a package check reads (S0172 journal, "Which checks read which paths"): a change to one runs everything.
# A path matches itself and everything below it.
PACKAGE_READS = (
    "design/backlog.md",  # backend test_tla_mapping.py (a PLANNED row's backlog ID); test_tool_guidance.py (S0333)
    "design/invariants.md",  # check_invariants.py --ran, after the package suites (the enforcement files)
    "design/specs/engine-jobs.md",  # backend test_engine_job_texts_spec.py, test_save_job.py
    "design/generated/engine-job-texts.md",  # the same two; frontend queryState.test.ts (S0203)
    "design/specs/mirror/surface.toml",  # engine tests/mirror/test_surface.py; backend tests/query/test_query_ops.py,
    # tests/mirror/test_price_asof.py (S2527)
    # and backend/scripts/gen_query_surface.py (S0228)
    "design/demo", "design/s0027-case-probe",  # backend test_gen_demo_script.py: these must not exist
    "design/specs/verticals/b-dashboards-core.md",  # backend tests/recipes/test_codes.py: B.3's codes (S2500);
    # test_limits.py: B.1's count limits (S2500 fix round 3)
)
# The root-level documents a docs push may change: a closed list, each read by no package test or tool (S0172 round 1,
# F1; owner, 2026-11-29: "Narrow the rule (Recommended)"). Markdown anywhere else runs everything: engine tests walk the
# corpus folders (`corpora/`), prettier checks `frontend/`, and nothing was checked for the rest.
ROOT_DOCS = ("readme.md", "claude.md", "security.md")
REGULAR = {"100644", "100755"}
# What a green run's log must hold, per mode (the hook's run labels; test_push_gate checks them against the hook):
# every check of the mode except the canary, the per-range checks, the time report and this last step.
_DOC_CHECKS = ("invariants", "workflow files parse", "cargo 14-day rule (new entries verified)",
               "check-script meta-tests", "capability map", "generated artifacts", "write corpus", "oracle tests")
# S1080 (BL-1183): each part's checks, the hook's section of that part (test_push_gate checks them against the hook)
PART_CHECKS = {
    "backend": ("ruff format (backend)", "ruff lint (backend)", "pyright", "import contracts", "declared dependencies",
                "backend tests"),
    "engine": ("ruff format (engine)", "ruff lint (engine)", "pyright (engine)", "import contracts (engine)",
               "engine tests"),
    "shell": ("rustfmt", "clippy", "shell unit tests"),
    "frontend": ("prettier (frontend)", "eslint (frontend)", "frontend unit tests",
                 "unused code and dependencies (knip)"),
}
# the full mode's checks that run whatever the parts: the frontend's types (every mode but docs) and the proof that
# the enforcement tests of the runners that ran ran
_FULL_ALWAYS = ("vue-tsc", "enforcement tests ran")
# BL-1023: the whole-tree pass runs in every full push and in a lighter one only when the scanners changed, so only
# the full mode's record needs it.
WHOLE_TREE_CHECKS = ("staged-file guard (all tracked files)", "privacy scan (all tracked files)")
RECORD_NEEDS = {DOCS: _DOC_CHECKS,
                FULL: WHOLE_TREE_CHECKS + _DOC_CHECKS + _FULL_ALWAYS + tuple(c for p in PART_CHECKS.values() for c in p)}

# S1080 (BL-1183; owner, 2026-12-31, OQ-2 "C", IMP-0152): which parts' suites a full push runs. The parts with suites in
# the hook, in its order of output; each also runs when a part it builds on changed (screen <- contract <- server <-
# engine: the frontend builds on the backend and the engine, the backend on the engine; the shell's Rust suite reads
# only `shell/`, its packaged build is CI's). The contract (`contracts/`, the generated API files) has no suite of its
# own: the three suites read it, and `check_generated` compares it on every full push.
PARTS = ("engine", "backend", "frontend", "shell")
BUILDS_ON = {"engine": (), "backend": ("engine",), "frontend": ("engine", "backend"), "shell": ()}
ALL_PARTS = PARTS
# Which parts' suites read a changed path, by its first folder, compared without case (a case-insensitive disk holds
# one folder for both spellings). Every tracked top-level folder has its own rule (test_push_gate.PartsReachInventory);
# a path in another folder, and a file at the root that is not one of ROOT_DOCS, reaches every part.
REACH = {
    "engine": ("engine",),
    "backend": ("backend",),
    "frontend": ("frontend",),
    "shell": ("shell",),
    "contracts": ("engine", "backend", "frontend"),  # schemas and contracts the three suites load and compare
    "corpora": ("engine", "backend", "frontend"),  # ledgers and vectors the three suites read
    "formal": ("engine", "backend"),  # the TLA+ models' traces the conformance and mapping tests read
    "design": ("engine", "backend", "frontend"),  # a path `doc_path` refuses: PACKAGE_READS (the docs mode's list)
    "scripts": ALL_PARTS,  # the gate's own tools and the scripts package tests run; but SCRIPTS_NO_PART below
    ".githooks": ALL_PARTS,  # the hooks decide how the suites run
    ".github": (),  # workflows: read by CI, the workflow parse and the meta-tests, which always run
    ".claude": (),  # the agents' files and hooks: read by the meta-tests only
}
# Under scripts/, the folders no package suite reads: the meta-tests and the oracle tests (they always run)
SCRIPTS_NO_PART = ("scripts/tests/", "scripts/oracle/tests/")
# Files inside one part that another part's suite reads (test_push_gate.PartsReachInventory finds them by a scan of the
# package code): a path matches itself and everything below it.
CROSS_READS = {
    "backend/src/app/platform/observability/redaction.py": ("engine",),  # engine tests/test_decision_names.py
    "frontend/tests/unit/fixtures": ("backend",),  # the backend's tests/api/test_*_fixtures.py compare the answers
    "frontend/src/app/theme.css": ("backend",),  # the backend's tests/recipes/test_themes.py
    "shell/src-tauri/tauri.conf.json": ("frontend",),  # the frontend's vite.config.ts and tests/unit/app/csp.test.ts
}
SCANNED = "scanned-tree"
# BL-1023: what the whole-tree checks read besides the tree itself (test_push_gate checks the list against the
# scanners' imports): the two scanners, the module they import, the detect-secrets environment's definition (its
# rules are its version's) and the MANIFEST; the owner's denylist, outside the repository, is keyed too.
SCANNER_FILES = ("scripts/privacy_scan.py", "scripts/check_staged.py", "scripts/git_range.py",
                 "scripts/secrets-scan/proven_scan.py", "scripts/secrets-scan/pyproject.toml",
                 "scripts/secrets-scan/uv.lock", "corpora/MANIFEST.tsv")
SCANNER_KEY = re.compile(r"[0-9a-f]{64}")
SKIP, RUN = "skip", "run"
MARK = "Gate: mid-slice"
TRAILER_LINE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]*: ")


def raw_message(sha: str) -> str | None:
    """The commit's message as stored: the raw object after its header (no git configuration applies)."""
    proc = subprocess.run(["git", "--no-replace-objects", "cat-file", "commit", sha], capture_output=True,
                          env={**os.environ, "GIT_NO_REPLACE_OBJECTS": "1"})
    if proc.returncode != 0 or b"\n\n" not in proc.stdout:
        return None
    try:
        return proc.stdout.split(b"\n\n", 1)[1].decode("utf-8")
    except UnicodeDecodeError:
        return None


def mode_of_message(message: str) -> tuple[str, str]:
    """`mid-slice` when the message's trailer block holds exactly the one `Gate` line `Gate: mid-slice`."""
    paragraphs = re.split(r"\n(?:[ \t]*\n)+", message.strip("\n"))
    if len(paragraphs) < 2:
        return FULL, "no trailer block"
    block = paragraphs[-1].split("\n")
    if not all(TRAILER_LINE.match(line) for line in block):
        return FULL, "the last paragraph is not a trailer block"
    gates = [line for line in block if line.split(":", 1)[0].lower() == "gate"]
    if not gates:
        return FULL, "no Gate trailer"
    if gates != [MARK]:
        return FULL, f"the Gate trailer is not exactly {MARK!r}: {gates[:2]!r}"
    return MID_SLICE, f"HEAD's trailer {MARK!r}"


def doc_path(path: str) -> bool:
    """A path whose change no package check reads (the module docstring)."""
    parts = path.split("/")
    if not path or any(part in ("", ".", "..") for part in parts):
        return False
    low = path.lower()
    if low in ROOT_DOCS:
        return True
    if any(low == p or low.startswith(p + "/") for p in PACKAGE_READS):
        return False
    return low.startswith("design/")


def reach(path: str) -> tuple[str, ...]:
    """S1080: the parts whose suites read this path (the tables above), before the parts above them are added."""
    parts = path.split("/")
    if not path or any(part in ("", ".", "..") for part in parts):
        return ALL_PARTS
    low = path.lower()
    extra = tuple(p for prefix, readers in CROSS_READS.items() if low == prefix or low.startswith(prefix + "/")
                  for p in readers)
    if doc_path(path):
        return extra
    if len(parts) == 1:
        return ALL_PARTS  # a root file: tool configuration (`.gitignore`, `.gitattributes`) or unknown
    if low.startswith(SCRIPTS_NO_PART):
        return extra
    return REACH.get(parts[0].lower(), ALL_PARTS) + extra


def parts_for(paths: list[str]) -> tuple[str, ...]:
    """S1080: the parts whose suites run for these changed paths, in PARTS order: a part runs when a path reaches it
    or a part it builds on."""
    reached = {p for path in paths for p in reach(path)}
    return tuple(p for p in PARTS if reached & {p, *BUILDS_ON[p]})


def state_file(name: str) -> str | None:
    """A file in this clone's state folder (the check timer's), or None outside a repository."""
    folder = git("rev-parse", "--git-path", "finzytrack", check=False).strip()
    return os.path.join(folder, name) if folder else None


def green_commit() -> str | None:
    """The green record's commit, when it is well formed and a commit here."""
    path = state_file(GREEN)
    try:
        with open(path or "", encoding="ascii") as fh:
            text = fh.read(200)
    except (OSError, UnicodeDecodeError):
        return None
    if not re.fullmatch(r"[0-9a-f]{40}\n", text):
        return None
    return commit_of(text[:40])


def changed_since_green(head: str) -> tuple[list[str] | None, str]:
    """The paths changed from this clone's green record to HEAD, each a regular file on both sides (or added or
    deleted as one), with the record's short name as the reason; or None and why not (no record, a record not below
    HEAD, a link, a submodule, anything unreadable)."""
    green = green_commit()
    if green is None:
        return None, "no green commit is recorded in this clone"
    if not _is_ancestor(green, head):
        return None, f"the green commit {green[:12]} is not below HEAD"
    raw = subprocess.run(["git", "--no-replace-objects", "-c", "core.quotePath=false", "diff", "--raw", "-z",
                          "--no-renames", "--no-abbrev", "--no-ext-diff", "--no-textconv", green, head, "--"],
                         capture_output=True, env={**os.environ, "GIT_NO_REPLACE_OBJECTS": "1"})
    if raw.returncode != 0:
        return None, "the changes since the green commit cannot be read"
    fields = raw.stdout.split(b"\0")
    if fields and fields[-1] == b"":
        fields.pop()
    if len(fields) % 2:
        return None, "the changes since the green commit cannot be read"
    paths = []
    for meta, name in zip(fields[::2], fields[1::2]):
        head_fields = meta.decode("ascii", "replace").lstrip(":").split()
        try:
            path = name.decode("utf-8")
        except UnicodeDecodeError:
            return None, "a changed path is not UTF-8"
        if len(head_fields) != 5:
            return None, "the changes since the green commit cannot be read"
        old_mode, new_mode, status = head_fields[0], head_fields[1], head_fields[4]
        modes_ok = {old_mode, new_mode} <= REGULAR | {"000000"} and (old_mode, new_mode) != ("000000", "000000")
        if status not in ("A", "D", "M", "T") or not modes_ok:
            return None, f"{path!r} changed in a way the docs mode does not take (a link, a submodule)"
        paths.append(path)
    return paths, green[:12]


def docs_mode(head: str) -> tuple[str, str]:
    """`docs` when only document paths changed since the green record (the module docstring); else `full`."""
    paths, reason = changed_since_green(head)
    if paths is None:
        return FULL, reason
    for path in paths:
        if not doc_path(path):
            return FULL, f"{path!r} changed since the green commit {reason}"
    return DOCS, f"only documents changed since the green commit {reason}"


def pushed_head(stdin: str) -> tuple[str | None, str]:
    """HEAD, when the push is of branches only, each at HEAD, with nothing deleted; else None and why not."""
    refs, problems = parse_refs(stdin)
    if problems:
        return None, "the push input is not well formed"
    pushed = [r for r in refs if r.local_sha != ZERO]
    if not pushed or len(pushed) != len(refs):
        return None, "nothing is pushed, or a ref is deleted"
    if any(not r.remote_ref.startswith("refs/heads/") or not r.local_ref.startswith("refs/heads/") for r in pushed):
        return None, "a tag or a ref that is not a branch is pushed"
    head = commit_of("HEAD")
    if head is None or any(r.local_sha != head for r in pushed):
        return None, "a pushed ref is not HEAD"
    return head, ""


def push_mode(stdin: str) -> tuple[str, str]:
    """The gate's mode for this push (the module docstring); anything unclear is `full`."""
    head, reason = pushed_head(stdin)
    if head is None:
        return FULL, reason
    message = raw_message(head)
    if message is None:
        return FULL, "HEAD's message cannot be read"
    mode, reason = mode_of_message(message)
    return (mode, reason) if mode == MID_SLICE else docs_mode(head)


def print_mode(stdin: str | None = None) -> int:
    """`--mode`: print the mode on stdout and its reason on stderr; exit 0 whatever happens."""
    try:
        mode, reason = push_mode(sys.stdin.read() if stdin is None else stdin)
    except Exception as e:  # noqa: BLE001 - any failure means the whole gate
        mode, reason = FULL, f"the mode could not be read ({type(e).__name__})"
    if mode == MID_SLICE:
        print(f"pre-push: mid-slice push ({reason}): only the privacy, real-data, range, invariant and workflow "
              "checks and the frontend's types run; the landing push runs everything", file=sys.stderr)
    elif mode == DOCS:
        print(f"pre-push: {reason}: the doc checks run, not the package checks", file=sys.stderr)
    else:
        print(f"pre-push: the whole gate runs ({reason})", file=sys.stderr)
    print(mode)
    return 0


def selected_parts(head: str) -> tuple[tuple[str, ...], str]:
    """S1080: the parts a full push at HEAD runs (the module docstring); every part when anything is unclear."""
    paths, reason = changed_since_green(head)
    if paths is None:
        return ALL_PARTS, reason
    return parts_for(paths), f"what changed since the green commit {reason}"


def push_parts(stdin: str) -> tuple[tuple[str, ...], str]:
    """S1080: the parts this push's full gate runs; every part for a push that is not of branches at HEAD."""
    head, reason = pushed_head(stdin)
    if head is None:
        return ALL_PARTS, reason
    return selected_parts(head)


def print_parts(stdin: str | None = None) -> int:
    """`--parts`: print the parts (PARTS order, one space between) or `none`, and the reason on stderr; exit 0
    whatever happens (every part on any failure)."""
    try:
        parts, reason = push_parts(sys.stdin.read() if stdin is None else stdin)
    except Exception as e:  # noqa: BLE001 - any failure runs every part
        parts, reason = ALL_PARTS, f"the parts could not be read ({type(e).__name__})"
    skipped = [p for p in PARTS if p not in parts]
    if skipped:
        print(f"pre-push: a full push runs the suites of {' and '.join(parts) or 'no part'}; not of "
              f"{' and '.join(skipped)}, which read nothing that changed ({reason}); CI runs them all",
              file=sys.stderr)
    else:
        print(f"pre-push: every part's suites run ({reason})", file=sys.stderr)
    print(" ".join(parts) or "none")
    return 0


def denylist_path() -> str:
    """The owner's denylist, at the path `privacy_scan.denylist_path` reads (test_push_gate keeps the two equal). Not
    imported from there: this step runs in the hook outside the check timer, with git's environment, so it loads no
    check script (S1044; test_git_isolation's stand-ins)."""
    return os.environ.get("FT_PRIVACY_DENYLIST") or os.path.join(os.path.expanduser("~"), ".config", "finzytrack",
                                                                  "privacy-denylist.txt")


def scanner_key() -> str:
    """BL-1023: a digest of what the whole-tree checks read besides the tree: the Python version, each of
    SCANNER_FILES (its bytes in the working tree, which the hook's first step proved clean, or missing) and the owner's
    denylist at the path the privacy scan reads it from (its bytes, or missing)."""
    import hashlib
    import platform

    root = git("rev-parse", "--show-toplevel").strip()
    if not root:
        raise RuntimeError("git named no work tree")
    digest = hashlib.sha256(f"python {platform.python_version()}\0".encode())
    for name, path in [*((rel, os.path.join(root, rel)) for rel in SCANNER_FILES),
                       ("denylist", denylist_path())]:
        digest.update(name.encode() + b"\0")
        try:
            with open(path, "rb") as fh:
                data = fh.read()
            digest.update(b"file %d\0" % len(data) + data)
        except FileNotFoundError:
            digest.update(b"missing\0")
    return digest.hexdigest()


def whole_tree(mode: str, key: str) -> tuple[str, str]:
    """BL-1023 (owner, 2026-12-18, OQ-6 B (1)): `skip` the whole-tree privacy and staged-file pass only in the
    mid-slice and docs modes, when this clone's record of the last passing pass names HEAD or a commit below it and
    the scanner key KEY the hook computed at its start; `run` for everything else."""
    if mode not in (MID_SLICE, DOCS):
        return RUN, "a full push runs it"
    if not SCANNER_KEY.fullmatch(key):
        return RUN, "the scanners' key could not be read"
    try:
        with open(state_file(SCANNED) or "", encoding="ascii") as fh:
            text = fh.read(200)
    except (OSError, UnicodeDecodeError):
        return RUN, "no passing whole-tree pass is recorded in this clone"
    m = re.fullmatch(r"([0-9a-f]{40}) ([0-9a-f]{64})\n", text)
    if m is None:
        return RUN, "no passing whole-tree pass is recorded in this clone"
    if m.group(2) != key:
        return RUN, "the scanners or their lists changed since it last passed"
    passed, head = commit_of(m.group(1)), commit_of("HEAD")
    if passed is None or head is None or not _is_ancestor(passed, head):
        return RUN, f"its last pass, at {m.group(1)[:12]}, is not below HEAD"
    return SKIP, f"the scanners and their lists are unchanged since it passed at {passed[:12]}"


def print_whole_tree(argv: list[str]) -> int:
    """`--whole-tree MODE KEY`: print `skip` or `run` on stdout and the reason on stderr; exit 0 whatever happens."""
    try:
        decision, reason = whole_tree(*argv) if len(argv) == 2 else (RUN, "the step was called wrongly")
    except Exception as e:  # noqa: BLE001 - any failure runs the pass
        decision, reason = RUN, f"the decision could not be read ({type(e).__name__})"
    if decision == SKIP:
        print(f"pre-push: the whole-tree privacy and staged-file pass is skipped: {reason}; the range scan read "
              "everything this push adds", file=sys.stderr)
    else:
        print(f"pre-push: the whole-tree privacy and staged-file pass runs ({reason})", file=sys.stderr)
    print(decision)
    return 0


def config_digest() -> str:
    """S0229: a digest of the repository's git config files, the common folder's `config` and this worktree's
    `config.worktree` (each its bytes, or missing)."""
    import hashlib

    digest = hashlib.sha256()
    common = git("rev-parse", "--git-common-dir").strip()
    worktree = git("rev-parse", "--git-path", "config.worktree").strip()
    if not common or not worktree:
        raise RuntimeError("git named no git folder")
    for path in (os.path.join(common, "config"), worktree):
        try:
            with open(path, "rb") as fh:
                data = fh.read()
            digest.update(b"file %d\0" % len(data) + data)
        except FileNotFoundError:
            digest.update(b"missing\0")
    return digest.hexdigest()


def still(head_at_start: str, record_mode: str | None = None, config_at_start: str | None = None,
          scan_key: str | None = None) -> int:
    """The end of the pre-push hook: HEAD and the tree are what the checks started on (S0031 verifier F3), and the
    repository's git config is unchanged when its digest at the start is given (S0229). With a record mode, a clean,
    complete and green run also writes the green record (the module docstring)."""
    problems = []
    head = commit_of("HEAD")
    if not SHA.match(head_at_start) or head != head_at_start:
        problems.append(f"HEAD moved during the checks ({head_at_start[:12] or '?'} -> {(head or '?')[:12]})")
    if config_at_start is not None:
        try:
            now = config_digest()
        except (OSError, RuntimeError) as exc:
            now = f"unreadable ({exc})"
        if now != config_at_start:
            problems.append("the repository's git config (.git/config or this worktree's config.worktree) changed "
                            "during the checks, maybe by a test that reached the repository; compare it with what "
                            "you expect (core.bare, [user], core.hooksPath), restore it, then push again")
    try:
        problems += tree_problems()
    except RuntimeError as exc:  # S0229: a config with core.bare = true leaves git no work tree to read
        problems.append(f"git cannot read the tree ({exc})")
    for p in problems:
        print(f"pre-push: refused: the tree changed while the checks ran: {p}", file=sys.stderr)
    if not problems and record_mode is not None:
        record_green(head_at_start, record_mode)
    if not problems and scan_key is not None:
        record_scanned(head_at_start, scan_key)
    return 1 if problems else 0


def this_run_checks() -> list[dict] | None:
    """The check timer's log of this hook run (`FT_GATE_RUN`), or None."""
    import json

    path = state_file("last-run-pre-push.json")
    run = os.environ.get("FT_GATE_RUN")
    if path is None or not run:
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            log = json.load(fh)
    except (OSError, ValueError):
        return None
    checks = log.get("checks") if isinstance(log, dict) and log.get("run") == run else None
    if not isinstance(checks, list) or not all(isinstance(c, dict) for c in checks):
        return None
    return checks


def record_needs(record_mode: str, head: str) -> tuple[str, ...] | None:
    """What a green run of the mode must hold: in the full mode the checks that always run and those of the parts a
    push at HEAD selects (S1080; read here again, never taken from the hook)."""
    needs = RECORD_NEEDS.get(record_mode)
    if needs is None or record_mode != FULL:
        return needs
    try:
        parts, _ = selected_parts(head)
    except Exception:  # noqa: BLE001 - every part's checks, when the selection cannot be read
        parts = ALL_PARTS
    skipped = {c for p, checks in PART_CHECKS.items() if p not in parts for c in checks}
    return tuple(c for c in needs if c not in skipped)


def green_run(record_mode: str, head: str) -> bool:
    """This hook run's log holds every check the mode needs, and every logged check passed."""
    needs = record_needs(record_mode, head)
    checks = this_run_checks()
    if needs is None or checks is None:
        return False
    if any(c.get("status") != "passed" for c in checks):
        return False
    return set(needs) <= {c.get("label") for c in checks}


def record_scanned(head: str, scan_key: str) -> None:
    """BL-1023: after both whole-tree checks ran and passed in this hook run, record HEAD and the scanner key the
    hook computed at its start (`whole_tree` reads it); else leave the record as it was."""
    try:
        checks = this_run_checks()
        if checks is None or not SCANNER_KEY.fullmatch(scan_key):
            return
        mine = [c for c in checks if c.get("label") in WHOLE_TREE_CHECKS]
        if {c.get("label") for c in mine} != set(WHOLE_TREE_CHECKS) or any(c.get("status") != "passed" for c in mine):
            return
        path = state_file(SCANNED)
        if path is None:
            return
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = f"{path}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="ascii") as fh:
            fh.write(f"{head} {scan_key}\n")
        os.replace(tmp, path)
    except OSError:
        pass


def record_green(head: str, record_mode: str) -> None:
    """Write HEAD as the green record after a green run of a full or docs gate; else leave the record as it was."""
    try:
        if not green_run(record_mode, head):
            print(f"pre-push: no green record written (mode {record_mode!r}, or a check did not pass)",
                  file=sys.stderr)
            return
        path = state_file(GREEN)
        if path is None:
            return
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = f"{path}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="ascii") as fh:
            fh.write(head + "\n")
        os.replace(tmp, path)
        print(f"pre-push: green record: {head[:12]} (a later push runs the doc checks and the suites of the parts its "
              "changes reach)", file=sys.stderr)
    except OSError:
        pass


if __name__ == "__main__":
    sys.exit(main())
