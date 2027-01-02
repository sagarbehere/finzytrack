#!/usr/bin/env python3
"""Invariant coverage check (design/INVARIANTS.md; design/process/PROCESS.md, "Invariants").

Rules:
  - headings `### INV-NN: <title>`, numbered 01..N without gaps or duplicates;
  - each invariant has **Rule**, **Why**, **Enforced by** and **Status** bullets;
  - Status is `enforced`, `pending (BL-nnnn, by <milestone>)` or `review-only`;
  - `enforced`: every backticked file path on the Enforced-by line exists and mentions the ID, and at least
    one of them is a test in a folder the pre-push hook runs, or a check script a git hook runs (S0031: the
    manual CI, ci.yml, does not count; it runs before releases only, ADR-0060);
    an enforcement file that still holds a fixme test does not count (S0029 verifier F4);
    no enforcement file switches a test off (S0031, the M0 gate red team M2): no skip, skipif, xfail,
    importorskip, unittest skip, skipIf, skipUnless, expectedFailure, SkipTest, skipTest or load_tests in
    Python (the one exception: a skip that cannot fire on macOS, where the hooks run, written exactly as
    `unittest.skipUnless(sys.platform == "darwin", ...)`; it fires when the test is called, after its fixtures, so
    such a test makes what needs macOS in its body, S0113 round 2), no skip, todo, skipIf or runIf in TypeScript, and no
    collect_ignore, pytest_ignore_collect or skip form in a conftest.py above a Python enforcement test;
    the same ban holds for every test file under backend/tests/architecture, named or not (S0033);
    stated limits: string indirection (getattr), a conftest hook that filters or marks items, and the pytest
    configuration are out of this static scan;
    the parametrize rule (a non-empty literal list) is not applied to a test under `engine/tests/` or
    `backend/tests/` whose package's `pyproject.toml` sets `empty_parameter_set_mark = "fail_at_collect"` under
    `[tool.pytest.ini_options]` and has no `pytest.ini`, `tox.ini` or `setup.cfg` beside it that pytest would read
    first (S0156 round 1, V1-2): there pytest fails an empty parameter set at collection, however it is spelled,
    so the rule only kept cases built from names (effect counts, typed lambdas) out of the count; its stated
    limit: a runner given `-c` or `-o` in the pre-push hook could override that setting;
  - milestones (S0275, IMP-0116; roadmap §1, ADR-0072/0073): MILESTONES, the plan's Phase S (`S`), its lanes
    (`L-A`, `L-B`, `L-Accounts`, `L-Investments`, `L-Assistant`, `L-Settings`, `L-Workspaces`), `Platform` and
    `post-v0.4`; a cell may add a note after the value (`Platform (agent)`). RANK orders them: S first, the lanes
    and Platform side by side, post-v0.4 last. The old M0-M12 values are history: refused wherever an item is due
    (an open row, a fixme, a pending invariant), unread on a closed row; an open row citing `moves with <ID>
    (IMP-0070)` must sit on that row's milestone while it is open (S0275 verifier V1-1, `moves_with_problems`);
  - `pending`: the backlog item exists in design/backlog.md and is not marked done; with FT_MILESTONE_EXIT set (a
    milestone-exit run; one of EXITS: a milestone other than post-v0.4, or `v0.4` for the release), a pending
    invariant due by that exit fails (`due_by`: the exit itself or a lower rank; `v0.4`: anything before post-v0.4);
  - backlog items (every row of a design/backlog.md table whose header starts with `ID` and has `Milestone` and
    `Status` columns): each ID is on one row only (S0033), the status is one of STATUSES, and an open or
    in-progress item names a milestone; in a milestone-exit run, an open or in-progress item due by the exit fails.
    Review findings are closed by slices, not by the passage of time (S0023). A row renumbered to settle an ID given
    out on two branches says `renumbered from <BL ID>` as a `;`-part of its Ref cell (S0292, IMP-0119): one old ID
    is claimed by one row, a row claims one old ID, never its own, and claims form no cycle (`renumber_problems`;
    the act is check_deferrals');
  - fixme markers in the test trees (S0029): each names an open or in-progress backlog row with the same
    milestone (so the row keeps a milestone-exit run red), and a milestone-exit run fails on a fixme due by it.
With `--ran DIR` (S0105, BL-0078; the pre-push hook, after the last test runner) it checks instead that the
enforcement tests ran: each test file on an `enforced` Enforced-by line ran at least one test and skipped none (but a
test `ONE_SYSTEM_TESTS` names, on another system than its own; IMP-0149), read from the runners' JUnit reports in DIR
(REPORTS: pytest's for the backend and the engine, vitest's, and run_meta_tests.py's for the meta-tests and the oracle
tests). A report that is missing or does not parse, and an
enforcement test no report covers, fail. With `--parts` (S1080, BL-1183: the pre-push hook's part selection, `none` or
part names from `PART_REPORTS` and `shell`, one space apart) the reports of the parts not named are not required: the
hook did not run those suites, whose tests passed at the clone's green commit and read nothing that changed since; the
meta-tests' and the oracle's reports are always required. An argument in another shape fails. This sees what the static scan cannot: a conftest hook that deselects or
marks items, the pytest configuration, string indirection.
Usage: python3 scripts/check_invariants.py [--ran DIR [--parts PARTS]]
Exit 0 = ok, 1 = problems.
"""

from __future__ import annotations

import argparse
import ast
import os
import re
import sys
import tomllib
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
# The milestones an open item is due in (S0275, IMP-0116; the owner, 2026-12-08: "Replace the column with phase/lane
# (Cleanest, Recommended)"): Phase S, the lanes of Phase L, platform work, and after v0.4 (roadmap §1).
LANES = ("L-A", "L-B", "L-Accounts", "L-Investments", "L-Assistant", "L-Settings", "L-Workspaces")
MILESTONES = ("S", *LANES, "Platform", "post-v0.4")
RANK = {"S": 0, **dict.fromkeys(LANES, 1), "Platform": 1, "post-v0.4": 2}
RELEASE = "v0.4"
EXITS = (*MILESTONES[:-1], RELEASE)
HEAD = re.compile(r"^### (INV-(\d{2})): (.+)$")
BULLET = re.compile(r"^- \*\*(Rule|Why|Enforced by|Status):\*\*\s*(.*)$")
PENDING = re.compile(r"^pending \((BL-\d{4}), by ([^\s()]+)\)$")
PATH_TOKEN = re.compile(r"`([^`\s]+)`")
STATUSES = {"open", "in-progress", "done", "removed", "post-v0.4", "parked"}
DUE = re.compile(r"^(" + "|".join(re.escape(m) for m in MILESTONES) + r")(?=$| \()")
# A row's move with its first consumer (PROCESS.md §5, IMP-0070): read here (the row must sit on its open consumer's
# milestone, S0275 verifier V1-1) and by the deferral check (the move itself).
MOVES_WITH_RULE = "IMP-0070"
MOVES_WITH = re.compile(r"(?<![\w-])moves with ([A-Z][\w.-]*) \(" + MOVES_WITH_RULE + r"\)")
# A row renumbered to settle an ID given out on two branches (S0292, IMP-0119): the row that took the new ID says
# `renumbered from <old ID>` in its Ref cell, as a `;`-separated part of its own that starts with those words (S0292
# verifier F2: the words elsewhere, in a title or inside a sentence, are prose and claim nothing). Read here (what one
# file shows) and by the deferral check (the act, per pushed range).
RENUMBERED_FROM = re.compile(r"renumbered from (BL-\d{4})(?![\w-])")
# The git hooks that run checks (S0031, M4): a check run only by the manual CI does not count as enforcing.
RUNNERS = [".githooks/pre-commit", ".githooks/pre-push"]
# Test folders, and the text in .githooks/pre-push that runs each (S0031): a test counts as enforcement only
# when its folder is run at every push.
PUSHED_TEST_ROOTS = {
    "backend/tests/": ".venv/bin/pytest",
    "frontend/tests/": "node_modules/.bin/vitest run",
    "scripts/tests/": "scripts/run_meta_tests.py",  # S0034: the parallel runner of `discover -s scripts/tests`
    "scripts/oracle/tests/": "run_meta_tests.py --start scripts/oracle/tests",  # S0105: the runner, for its report
    "engine/tests/": "cd engine && .venv/bin/python -m pytest",  # S0049: the engine's own environment (S0035)
}


# S0105 (BL-0078): the JUnit report each pushed test folder's runner writes (a file in the hook's report folder), the
# folder its testcases are named from, and how: `module` is pytest's classname (the test file's dotted path from the
# package root, then any class), `path` the file's path from that folder (vitest; run_meta_tests.py, run from the root).
REPORTS = {
    "backend/tests/": ("backend.xml", "backend/", "module"),
    "engine/tests/": ("engine.xml", "engine/", "module"),
    "frontend/tests/": ("frontend.xml", "frontend/", "path"),
    "scripts/tests/": ("scripts.xml", "", "path"),
    "scripts/oracle/tests/": ("oracle.xml", "", "path"),
}

# S1080 (BL-1183): the report each part's runner writes, when the pre-push hook runs that part's suites (the shell's
# Rust tests write none)
PART_REPORTS = {"engine": "engine.xml", "backend": "backend.xml", "frontend": "frontend.xml"}
PART_NAMES = ("engine", "backend", "frontend", "shell")


def parse_parts(text: str) -> tuple[str, ...] | None:
    """`none`, or distinct part names one space apart; None for any other shape."""
    if text == "none":
        return ()
    names = text.split(" ")
    if not text or any(n not in PART_NAMES for n in names) or len(set(names)) != len(names):
        return None
    return tuple(names)


# S2511 (IMP-0149; owner, 2026-12-29: "approved, allow those three tests by name with that wording"): "An enforcement
# test may be skipped at a push only if it is listed by its exact name with the one system it needs, and the push runs
# on another system. Every other skipped enforcement test fails the push." By (file, name in the runner's report), the
# `sys.platform` it needs. Only the owner adds a line. The names are whole for the meta-tests; pytest's report puts the
# class in another field, so a backend or engine line would need the class added to the key first (S2511-I1).
ONE_SYSTEM_TESTS: dict[tuple[str, str], str] = {
    # macOS's firmlinks: its data volume's folder and the root name the same folders; no other system has them
    ("scripts/tests/test_oracle_copies.py",
     "test_oracle_copies.CopiesTest.test_refuses_the_firmlink_spelling_of_a_forbidden_folder"): "darwin",
    ("scripts/tests/test_oracle_copies.py",
     "test_oracle_copies.LocalTierTest.test_firmlink_spellings_of_the_tier_and_the_live_folder"): "darwin",
    ("scripts/tests/test_dev_launch.py",
     "test_dev_launch.SourceFolderTest.test_the_firmlink_spelling_and_dot_dot_are_the_same_folder"): "darwin",
}


def parse(text: str) -> list[dict]:
    invs: list[dict] = []
    for line in text.splitlines():
        if m := HEAD.match(line):
            invs.append({"id": m.group(1), "num": int(m.group(2)), "title": m.group(3), "fields": {}})
        elif invs and (b := BULLET.match(line)):
            invs[-1]["fields"][b.group(1)] = b.group(2).strip()
    return invs


def looks_like_path(tok: str) -> bool:
    return "/" in tok and not tok.startswith(("http", "~")) and "." in tok.rsplit("/", 1)[-1]


def is_test(path: str) -> bool:
    name = Path(path).name
    return "/tests/" in f"/{path}" and (name.startswith("test_") or ".test." in name or ".spec." in name)


# S0156 round 1 (V1-2): the test folders whose package configures pytest itself; there an empty parameter set fails at
# collection when the package says so (`fails_empty_sets`).
PYTEST_PACKAGES = {"engine/tests/": "engine", "backend/tests/": "backend"}
OTHER_PYTEST_CONFIGS = ("pytest.ini", ".pytest.ini", "tox.ini", "setup.cfg")


def fails_empty_sets(path: str, root: Path) -> bool:
    """Whether pytest, run as the pre-push hook runs it (from the package folder), fails an empty parameter set at
    collection for the test `path`: its package's `pyproject.toml` sets `empty_parameter_set_mark = "fail_at_collect"`
    under `[tool.pytest.ini_options]`, and no other pytest configuration file stands beside it (pytest would read that
    one first). Anything unreadable answers False: the literal rule then applies (fails closed)."""
    package = next((pkg for folder, pkg in PYTEST_PACKAGES.items() if path.startswith(folder)), None)
    if package is None or any((root / package / name).exists() for name in OTHER_PYTEST_CONFIGS):
        return False
    try:
        with (root / package / "pyproject.toml").open("rb") as fh:
            data = tomllib.load(fh)
    except (OSError, tomllib.TOMLDecodeError):
        return False
    options = data.get("tool", {}).get("pytest", {}).get("ini_options", {})
    return isinstance(options, dict) and options.get("empty_parameter_set_mark") == "fail_at_collect"


def runs_at_push(path: str, root: Path) -> bool:
    """The test's folder is run by the pre-push hook."""
    hook = root / ".githooks/pre-push"
    text = hook.read_text(encoding="utf-8") if hook.is_file() else ""
    return any(path.startswith(folder) and marker in text for folder, marker in PUSHED_TEST_ROOTS.items())


def runs_somewhere(path: str, root: Path) -> bool:
    for r in RUNNERS:
        p = root / r
        if p.exists() and path in p.read_text(encoding="utf-8"):
            return True
    return False


def backlog_state(backlog: str, bl_id: str) -> str | None:
    """The table row that defines the backlog item (its first cell is the ID), or None if absent."""
    for line in backlog.splitlines():
        if re.match(rf"^\|\s*{re.escape(bl_id)}\s*\|", line):
            return line
    return None


# Tables with a Milestone or Status column that are not backlog items (the status legend, the doubles lookup).
REFERENCE_TABLES = {("Status", "Meaning"), ("Double", "Canonical", "Milestone")}


def table_rows(backlog: str, problems: list[str] | None = None) -> list[dict[str, str]]:
    """Rows of every backlog table whose header starts with `ID` and has `Milestone` and `Status` columns.

    Fails closed on shape (S0023 verifier F1): any other table that mentions a milestone or a status (a renamed,
    indented or quoted header) is reported in `problems`, so its rows cannot silently drop out of an exit run.
    """
    rows: list[dict[str, str]] = []
    header: list[str] | None = None
    for line in backlog.splitlines():
        if not line.lstrip(" >").startswith("|"):
            header = None
            continue
        cells = [c.strip() for c in line.strip().lstrip(">").strip().strip("|").split("|")]
        if header is None:
            header = cells
            item_table = line.startswith("|") and header[0] == "ID" and {"Milestone", "Status"} <= set(header)
            mentions = any(re.search(r"milestone|status", c, re.I) for c in header)
            if mentions and not item_table and tuple(header) not in REFERENCE_TABLES and problems is not None:
                problems.append(f"backlog table {' | '.join(header)!r}: an item table starts at column 0 with the "
                                "header cells `ID`, `Milestone` and `Status` exactly")
        elif not set(line) <= set("|-: >") and line.startswith("|") and header[0] == "ID" \
                and {"Milestone", "Status"} <= set(header):
            rows.append(dict(zip(header, cells)))
    return rows


def due_milestone(cell: str) -> str | None:
    """The milestone a cell names, alone or before a note in brackets (`Platform (agent)`); None for any other."""
    m = DUE.match(cell)
    return m.group(1) if m else None


def due_by(due: str | None, milestone_exit: str | None) -> bool:
    """Whether an item due in `due` must be closed at the exit `milestone_exit` (S0275): the exit's own milestone and
    every lower rank (a lane's exit also needs Phase S closed); the release, everything before post-v0.4."""
    if due not in RANK or milestone_exit not in EXITS:
        return False
    if milestone_exit == RELEASE:
        return RANK[due] < RANK["post-v0.4"]
    return due == milestone_exit or RANK[due] < RANK[milestone_exit]


def duplicate_ids(rows: list[dict[str, str]]) -> list[str]:
    """IDs on more than one row (S0033 verifier F2): readers that keep the first row and readers that keep the last
    would disagree, so a done row could hide an open duplicate."""
    seen: dict[str, int] = {}
    for r in rows:
        seen[r.get("ID", "")] = seen.get(r.get("ID", ""), 0) + 1
    return [bid for bid, n in seen.items() if n > 1]


def renumber_claims(rows: list[dict[str, str]]) -> dict[str, list[str]]:
    """Row ID -> every old ID its Ref cell claims, one `;`-separated part starting `renumbered from <BL ID>` each
    (S0292; verifier F2: prose elsewhere is no claim), in order, repeats kept."""
    out: dict[str, list[str]] = {}
    for r in rows:
        parts = (RENUMBERED_FROM.match(part.strip()) for part in r.get("Ref", "").split(";"))
        out.setdefault(r.get("ID", ""), []).extend(m.group(1) for m in parts if m)
    return out


def renumber_problems(rows: list[dict[str, str]]) -> list[str]:
    """S0292 (IMP-0119): what one backlog file can show of a renumbering. One old ID is claimed by one row (two rows
    claiming it would split one item's record); a row claims one old ID, once (no two items merged into one, no
    chain carried on one row); never its own ID; and claims form no cycle. A claim whose old ID is still a row is
    allowed: after the merge that row is the other branch's item (journal D3). The act itself (the old row gone, the
    new row open on its milestone) is the deferral check's, per pushed range."""
    claims = renumber_claims(rows)
    out: list[str] = []
    claimed_by: dict[str, list[str]] = {}
    for bid, olds in claims.items():
        if len(olds) > 1:
            out.append(f"backlog {bid}: renumbered from more than one ID ({', '.join(olds)}); a row was renumbered "
                       "from one old ID, said once")
        elif olds and olds[0] == bid:
            out.append(f"backlog {bid}: renumbered from its own ID")
        for old in dict.fromkeys(olds):
            claimed_by.setdefault(old, []).append(bid)
    out += [f"backlog {old}: {' and '.join(bids)} each say they were renumbered from it; one row takes an old ID"
            for old, bids in claimed_by.items() if len(bids) > 1]
    single = {bid: olds[0] for bid, olds in claims.items() if len(olds) == 1 and olds[0] != bid}
    seen: set[frozenset[str]] = set()
    for start in single:
        path, cur = [start], single[start]
        while cur in single and cur not in path:
            path.append(cur)
            cur = single[cur]
        if cur == start and frozenset(path) not in seen:
            seen.add(frozenset(path))
            out.append(f"backlog {start}: renumbered in a cycle ({' <- '.join([*path, start])})")
    return out


def check_backlog(backlog: str, milestone_exit: str | None) -> list[str]:
    errors: list[str] = []
    rows = table_rows(backlog, errors)
    errors += [f"backlog {bid!r}: the ID is on more than one row; an item has exactly one" for bid in duplicate_ids(rows)]
    errors += renumber_problems(rows)
    by_id = {r.get("ID", ""): r for r in rows}
    for row in rows:
        bid, status, cell = row.get("ID", ""), row.get("Status", ""), row.get("Milestone", "")
        if status not in STATUSES:
            errors.append(f"backlog {bid}: status {status!r} is not one of {sorted(STATUSES)}")
            continue
        if status not in ("open", "in-progress"):
            continue
        due = due_milestone(cell)
        if due not in MILESTONES:
            errors.append(f"backlog {bid}: {status} item needs a milestone (one of {', '.join(MILESTONES)}), not {cell!r}")
            continue
        if due_by(due, milestone_exit):
            errors.append(f"backlog {bid}: still {status} at the exit of {milestone_exit} (due by {due})")
        errors += moves_with_problems(bid, due, " | ".join(row.values()), by_id)
    return errors


def moves_with_problems(bid: str, due: str, text: str, by_id: dict[str, dict[str, str]]) -> list[str]:
    """S0275 verifier V1-1: an open row that says it `moves with <ID> (IMP-0070)` is due where that consumer is, while
    the consumer is open; a closed consumer is history (the row's milestone is then its own). An ID that names no row
    is refused: the citation would anchor nothing."""
    out: list[str] = []
    for m in MOVES_WITH.finditer(text):
        consumer = by_id.get(m.group(1))
        if consumer is None:
            out.append(f"backlog {bid}: moves with {m.group(1)}, which is not a row of the backlog")
        elif consumer.get("Status") in ("open", "in-progress") \
                and due_milestone(consumer.get("Milestone", "")) != due:
            out.append(f"backlog {bid}: moves with {m.group(1)} ({MOVES_WITH_RULE}), so it is due where "
                       f"{m.group(1)} is ({consumer.get('Milestone')!r}), not in {due!r}")
    return out


# Fixme markers (S0029; review:27 §1(d)). A test written before its capability exists carries
#   Python:      @pytest.mark.fixme(id="L4-01", due="L-A", reason="capability not built")
#   vitest:      fixme({ id: 'L4-01', due: 'L-A', reason: 'capability not built' }, title, body)   (wraps it.fails)
#   Playwright:  test.fixme(title, fixme({ id: 'BL-0068', due: 'L-A', reason: '…' }), body)  (details from the helper,
#                so the report names the spec file, not the helper)
# (the helpers are FIXME_HELPERS; nothing else may call it.fails, test.fail or test.fixme). The ID names a backlog row that
# is open or in progress with the same milestone; that row keeps the exit run red until the test stops being fixme.
# A test may not be switched off any other way where it matters (S0029 verifier F3): in the frontend trees no
# skip, todo, skipIf or runIf at all (none is used); in Python, in an `integrity/` folder, in a file with a fixme
# marker or in a file naming a P1 finding, no skip, skipif, importorskip, imperative xfail or xfail marker (a fixme is
# the only way to say "not yet"), and nowhere a soft `xfail(strict=False)`. Other Python skips stay BL-0040 (parked).
# Out of reach, like the INV-07 aliasing: getattr(pytest.mark, "fixme") and other string indirection.
FIXME_ROOTS = ["backend/tests", "frontend/tests", "frontend/e2e", "scripts/tests", "scripts/oracle/tests"]
FIXME_HELPERS = {"frontend/tests/fixme.ts", "frontend/e2e/fixme.ts"}
# review:27 §1(d): the P1 integrity findings.
P1_FINDINGS = ("I4", "I5", "I6", "L1-04", "L4-01", "L4-02", "L4-03", "L4-06", "L3-01", "L3-11", "L3-14", "L10-02",
               "L10.M-1", "L10.M-2", "L10-06", "L11.M-2", "L6-12", "I7", "I8", "L9-01", "L9.M-1", "L9.M-3", "L8-01",
               "L8-02", "L8.M-1")
P1_MENTION = re.compile(r"(?<![\w.-])(?:" + "|".join(re.escape(i) for i in P1_FINDINGS) + r")(?![\w-])")
PY_DISABLE = {"skip", "skipif", "xfail", "importorskip", "skipIf", "skipUnless", "expectedFailure", "SkipTest",
              "skipTest"}
# In an enforcement file (S0031): every way to switch a test off, also unittest's module hook that picks tests.
# S0031 verifier F1: also the attributes unittest and pytest read to skip (`__unittest_skip__`,
# `__unittest_expecting_failure__`, `__test__ = False`); an empty parametrize list is refused separately.
PY_UNITTEST_ATTRS = {"__unittest_skip__", "__unittest_skip_why__", "__unittest_expecting_failure__", "__test__"}
PY_DISABLE_STRICT = PY_DISABLE | {"load_tests"} | PY_UNITTEST_ATTRS
# In a conftest.py above an enforcement test: what removes tests from collection or skips them (xfail is left to
# the fixme hook of backend/tests/conftest.py; a strict xfail fails a passing test).
CONFTEST_DISABLE = (PY_DISABLE - {"xfail"}) | {"collect_ignore", "collect_ignore_glob", "pytest_ignore_collect"} \
    | PY_UNITTEST_ATTRS
FIXME_KEYS = ("id", "due", "reason")
TS_SOURCES = (".ts", ".mts", ".cts", ".tsx", ".js", ".mjs", ".vue")
# Every use of a runner's known-failure marker, or of the helper's name, in a TypeScript test file.
TS_MARKER_USE = re.compile(r"(?<![\w$])fixme\b|\.\s*(?:fixme|fails?)\b|\[\s*['\"`](?:fixme|fails?)['\"`]\s*\]")
TS_HELPER_CALL = re.compile(r"(?<![\w$.])fixme\s*\(\s*\{\s*id:\s*'([^'\n]*)',\s*due:\s*'([^'\n]*)',"
                            r"\s*reason:\s*'([^'\n]*)',?\s*\}\s*[,)]")
# Playwright's test.fixme is allowed only as test.fixme(<string title>, fixme({...}), ...): the helper call is then
# validated on its own.
TS_TEST_FIXME = re.compile(r"\.\s*fixme\(\s*(?:'(?:[^'\\\n]|\\.)*'|\"(?:[^\"\\\n]|\\.)*\"|`[^`]*`)\s*,\s*(?=fixme\s*\()")
# S1029 (owner, 2026-12-20: "B now"; IMP-0144): the one conditional marker, a Playwright test known to fail only in
# WebKit on Linux: `fixmeOnLinuxWebkit({ id: '…', due: '…', until: 'YYYY-MM-DD', reason: '…' }, browserName)`, the
# condition fixed in the helper (`frontend/e2e/fixme.ts`), the engine passed as the `browserName` fixture, never
# another value. `until` is no later than 7 days ahead and not past (IMP-0123); never in a file that names an
# invariant (INV-tagged tests are never quarantined, PROCESS.md §9.5). Stated limit: that it is the test body's
# first statement is not checked.
TS_PLATFORM_USE = re.compile(r"(?<![\w$.])fixmeOnLinuxWebkit\b")
TS_PLATFORM_CALL = re.compile(r"fixmeOnLinuxWebkit\(\s*\{\s*id:\s*'([^'\n]*)',\s*due:\s*'([^'\n]*)',"
                              r"\s*until:\s*'([^'\n]*)',\s*reason:\s*'([^'\n]*)',?\s*\},\s*browserName,?\s*\)")
INVARIANT_NAMED = re.compile(r"(?<![\w-])INV-\d+(?!\w)")
PLATFORM_FIXME_DAYS = 7
TS_IMPORT = re.compile(r"^\s*import\s+\{[^}]*\}\s+from\s+'[^'\n]*'", re.M)
# Switching a frontend test off: a member or indexed skip/todo/skipIf/runIf, or a runner marker taken by
# destructuring (`const { fails: later } = it`).
# `.only` is not matched here: the runners refuse it at run time, whatever its spelling (S0031 verifier R2-2): the
# pre-push hook runs vitest with --allowOnly=false, CI runs it with CI set, and Playwright has forbidOnly.
TS_DISABLE = re.compile(r"\.\s*(?:skip|todo|skipIf|runIf)\b|\[\s*['\"`](?:skip|todo|skipIf|runIf)['\"`]\s*\]"
                        r"|(?<![\w$.'\"`])(?:fails?|fixme|skip|todo|skipIf|runIf)\s*(?=[:,}])")


def _py_markers(rel: str, text: str) -> tuple[list[dict[str, str]], list[str]]:
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        return [], [f"{rel}: cannot parse ({exc.msg}, line {exc.lineno}); fixme markers fail closed"]
    calls = {id(n.func): n for n in ast.walk(tree) if isinstance(n, ast.Call)}
    # a bare decorator (`@expectedFailure`) or a raised name (`raise SkipTest`) switches a test off without a call
    bare = {id(d) for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            for d in n.decorator_list} | {id(n.exc) for n in ast.walk(tree) if isinstance(n, ast.Raise) and n.exc}
    markers: list[dict[str, str]] = []
    errors: list[str] = []
    protected = "/integrity/" in f"/{rel}" or bool(P1_MENTION.search(text)) or any(
        isinstance(n, ast.Attribute) and n.attr == "fixme" for n in ast.walk(tree))
    for node in ast.walk(tree):
        name = node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else ""
        if name not in PY_DISABLE or isinstance(node, ast.Name) and id(node) not in calls and id(node) not in bare:
            continue
        call = calls.get(id(node))
        soft = name == "xfail" and call is not None and any(
            k.arg == "strict" and not (isinstance(k.value, ast.Constant) and k.value.value is True) for k in call.keywords)
        if protected or soft:
            errors.append(f"{rel}:{node.lineno}: a test is not switched off here by `{ast.unparse(node)}`"
                          + (" (a soft xfail)" if soft else "; mark it fixme with its backlog row instead"))
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Attribute) and node.attr == "fixme"):
            continue
        call = calls.get(id(node))
        where = f"{rel}:{node.lineno}"
        kw = {k.arg: k.value for k in call.keywords} if call else {}
        if call is None or call.args or set(kw) != set(FIXME_KEYS) or not all(
                isinstance(v, ast.Constant) and isinstance(v.value, str) and v.value for v in kw.values()):
            errors.append(f"{where}: a fixme marker is a call with exactly id=, due= and reason= as non-empty "
                          f"string literals: {ast.unparse(call or node)}")
            continue
        markers.append({"where": where, **{k: v.value for k, v in kw.items()}})
    return markers, errors


def _ts_markers(rel: str, text: str) -> tuple[list[dict[str, str]], list[str]]:
    imports = [(m.start(), m.end()) for m in TS_IMPORT.finditer(text)]
    markers: list[dict[str, str]] = []
    errors: list[str] = []
    for off in TS_DISABLE.finditer(text):
        if not any(a <= off.start() < b for a, b in imports):
            line = text.count(chr(10), 0, off.start()) + 1
            errors.append(f"{rel}:{line}: a frontend test is not switched off ({off.group(0).strip()!r}); "
                          "mark it fixme with its backlog row instead")
    for use in TS_MARKER_USE.finditer(text):
        where = f"{rel}:{text.count(chr(10), 0, use.start()) + 1}"
        if any(a <= use.start() < b for a, b in imports):
            continue
        if text[max(0, use.start() - 4):use.start()] == "test" and TS_TEST_FIXME.match(text, use.start()):
            continue  # the details argument is the helper call, checked when the scan reaches it
        call = TS_HELPER_CALL.match(text, use.start())
        if call is None or not all(call.groups()):
            snippet = text[use.start():use.start() + 60].split("\n")[0]
            errors.append(f"{where}: only the fixme helper, called as fixme({{ id: '…', due: '…', reason: '…' }}, "
                          f"title, body) or test.fixme(title, fixme({{ … }}), body), marks a test known not to work "
                          f"yet: {snippet!r}")
            continue
        markers.append({"where": where, "id": call.group(1), "due": call.group(2), "reason": call.group(3)})
    for use in TS_PLATFORM_USE.finditer(text):
        where = f"{rel}:{text.count(chr(10), 0, use.start()) + 1}"
        if any(a <= use.start() < b for a, b in imports):
            continue
        call = TS_PLATFORM_CALL.match(text, use.start())
        if call is None or not all(call.groups()):
            snippet = text[use.start():use.start() + 60].split("\n")[0]
            errors.append(f"{where}: a test known to fail only in WebKit on Linux is marked only as fixmeOnLinuxWebkit("
                          f"{{ id: '…', due: '…', until: 'YYYY-MM-DD', reason: '…' }}, browserName): {snippet!r}")
            continue
        if INVARIANT_NAMED.search(text):
            errors.append(f"{where}: fixmeOnLinuxWebkit in a file that names an invariant: an INV-tagged test is "
                          "never quarantined; move the platform-bound check to a file of its own")
            continue
        markers.append({"where": where, "id": call.group(1), "due": call.group(2), "until": call.group(3),
                        "reason": call.group(4)})
    return markers, errors


def _darwin_only(call: ast.Call | None) -> bool:
    """`unittest.skipUnless(sys.platform == "darwin", <reason>)`: a skip that cannot fire where the hooks run."""
    if call is None or len(call.args) != 2 or call.keywords or not isinstance(call.func, ast.Attribute):
        return False
    cond, func = call.args[0], call.func
    return (func.attr == "skipUnless" and isinstance(func.value, ast.Name) and func.value.id == "unittest"
            and isinstance(cond, ast.Compare) and len(cond.ops) == 1 and isinstance(cond.ops[0], ast.Eq)
            and ast.unparse(cond.left) == "sys.platform" and isinstance(cond.comparators[0], ast.Constant)
            and cond.comparators[0].value == "darwin")


def _py_disabling(rel: str, text: str, names: set[str], allow_darwin: bool, parametrize: bool = True) -> list[str]:
    """Every Name, attribute, import or definition in `names` (S0031: an enforcement file, a conftest above one), and
    with `parametrize`, every parametrize whose list is not a non-empty literal."""
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        return [f"{rel}: cannot parse ({exc.msg}, line {exc.lineno}); it fails closed"]
    calls = {id(n.func): n for n in ast.walk(tree) if isinstance(n, ast.Call)}
    out: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            found = [node.attr]
        elif isinstance(node, ast.Name):
            found = [node.id]
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            found = [a.name.rsplit(".", 1)[-1] for a in node.names] + [a.asname for a in node.names if a.asname]
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            found = [node.name]
        elif isinstance(node, ast.Assign | ast.AnnAssign | ast.AugAssign):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            found = [t.id for t in targets if isinstance(t, ast.Name)]
        else:
            continue
        for name in found:
            if name not in names:
                continue
            if allow_darwin and isinstance(node, ast.Attribute) and _darwin_only(calls.get(id(node))):
                continue
            out.append(f"{rel}:{getattr(node, 'lineno', '?')}: `{name}` switches a test off in an enforcement file")
    for call in calls.values() if parametrize else ():  # S0031 verifier F1: an empty parameter list skips the test
        func = call.func
        if (func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")) != "parametrize":
            continue
        values = call.args[1] if len(call.args) > 1 else next((k.value for k in call.keywords if k.arg == "argvalues"), None)
        if not (isinstance(values, (ast.List, ast.Tuple)) and values.elts):
            out.append(f"{rel}:{call.lineno}: a parametrize without a non-empty literal list switches a test off in an "
                       "enforcement file (an empty list skips the test, and a name can be empty)")
    return out


def switched_off(rel: str, text: str, root: Path, parametrize: bool = True, any_path: bool = False) -> list[str]:
    """S0031 (M2): the ways a test is switched off, in an enforcement file and the conftest.py files above it.
    `parametrize=False` (a capability's tagged test, S0105) leaves out the static parametrize rule: the backend's
    and the engine's pytest configuration fail an empty parameter set at collection."""
    if not is_test(rel) and not any_path:  # S0031 verifier F8: the name rules are for test files; `any_path` (a
        return []  # capability's tagged test, S0105 round 1 F3) applies them to a test file outside `tests/` too (e2e)
    if rel.endswith(".py"):
        errors = _py_disabling(rel, text, PY_DISABLE_STRICT, allow_darwin=True, parametrize=parametrize)
        parent = PurePosixPath(rel).parent
        for folder in [parent, *parent.parents]:
            conf = root / folder / "conftest.py"
            if conf.is_file():
                errors += _py_disabling(conf.relative_to(root).as_posix(),
                                        conf.read_text(encoding="utf-8", errors="replace"), CONFTEST_DISABLE, False)
        return errors
    if rel.endswith(TS_SOURCES):
        imports = [(m.start(), m.end()) for m in TS_IMPORT.finditer(text)]
        return [f"{rel}:{text.count(chr(10), 0, m.start()) + 1}: {m.group(0).strip()!r} switches a test off in an "
                "enforcement file" for m in TS_DISABLE.finditer(text) if not any(a <= m.start() < b for a, b in imports)]
    return []


# Folders whose every test file is held to the enforcement-file skip ban whether or not an invariant names it (S0033,
# seeded-defect run 1 E06): the architecture tests are the gates' own tests (layering contracts, globals, the fixme
# marker, the gates), and none of them may be switched off.
ALWAYS_ENFORCED = ("backend/tests/architecture",)


def architecture_switched_off(root: Path) -> list[str]:
    """The skip ban of an enforcement file (`switched_off`), on every test file under ALWAYS_ENFORCED."""
    errors: list[str] = []
    for folder in ALWAYS_ENFORCED:
        for path in sorted((root / folder).rglob("*")) if (root / folder).is_dir() else []:
            rel = path.relative_to(root).as_posix()
            if path.is_file() and is_test(rel):
                errors += switched_off(rel, path.read_text(encoding="utf-8", errors="replace"), root)
    return list(dict.fromkeys(errors))


def _has_fixme(rel: str, text: str) -> bool:
    """Any fixme marker or fixme-shaped use in a file, well formed or not."""
    if rel.endswith(".py"):
        markers, errors = _py_markers(rel, text)
        return bool(markers) or any("fixme" in e for e in errors)
    if rel.endswith(TS_SOURCES):
        return bool(TS_MARKER_USE.search(text) or TS_PLATFORM_USE.search(text))
    return False


def fixme_markers(root: Path) -> tuple[list[dict[str, str]], list[str]]:
    """Every fixme marker under FIXME_ROOTS, and the uses that are not a well-formed marker."""
    markers: list[dict[str, str]] = []
    errors: list[str] = []
    for base in FIXME_ROOTS:
        for path in sorted((root / base).rglob("*")) if (root / base).is_dir() else []:
            rel = path.relative_to(root).as_posix()
            if not path.is_file() or "node_modules" in path.parts or rel in FIXME_HELPERS:
                continue
            if path.suffix == ".py":
                found = _py_markers(rel, path.read_text(encoding="utf-8", errors="replace"))
            elif path.suffix in TS_SOURCES:
                found = _ts_markers(rel, path.read_text(encoding="utf-8", errors="replace"))
            else:
                continue
            markers += found[0]
            errors += found[1]
    return markers, errors


def check_fixme(root: Path, backlog: str, milestone_exit: str | None, today: date | None = None) -> list[str]:
    markers, errors = fixme_markers(root)
    today = today or date.today()
    rows = {r.get("ID", ""): r for r in table_rows(backlog)}
    for m in markers:
        where, bid, due = m["where"], m["id"], m["due"]
        row = rows.get(bid)
        if row is None:
            errors.append(f"{where}: fixme names {bid!r}, which is not a backlog item")
            continue
        status, row_due = row.get("Status", ""), due_milestone(row.get("Milestone", ""))
        if status not in ("open", "in-progress"):
            errors.append(f"{where}: fixme names {bid}, which is {status!r}: a closed item cannot keep a test fixme")
        elif due != row_due:
            errors.append(f"{where}: fixme {bid} says due {due!r}, the backlog row says {row_due}")
        if "until" in m:  # S1029: a Linux WebKit fixme holds at most 7 days (IMP-0123)
            try:
                until = date.fromisoformat(m["until"])
            except ValueError:
                errors.append(f"{where}: fixmeOnLinuxWebkit until {m['until']!r} is no date (YYYY-MM-DD)")
            else:
                if until < today:
                    errors.append(f"{where}: fixmeOnLinuxWebkit {bid} ran out on {until}: fix the test or ask again")
                elif until > today + timedelta(days=PLATFORM_FIXME_DAYS):
                    errors.append(f"{where}: fixmeOnLinuxWebkit {bid} until {until} is more than "
                                  f"{PLATFORM_FIXME_DAYS} days ahead (IMP-0123)")
        if due_by(due, milestone_exit):
            errors.append(f"{where}: fixme {bid} is still fixme at the exit of {milestone_exit} (due by {due})")
    return errors


def check(text: str, root: Path, backlog: str | None, milestone_exit: str | None) -> list[str]:
    errors: list[str] = []
    invs = parse(text)
    if not invs:
        return ["no invariants found"]
    nums = [i["num"] for i in invs]
    if nums != list(range(1, len(invs) + 1)):
        errors.append(f"invariant numbers must run 01..{len(invs):02d} without gaps or duplicates: {nums}")
    for inv in invs:
        iid, f = inv["id"], inv["fields"]
        for field in ("Rule", "Why", "Enforced by", "Status"):
            if not f.get(field):
                errors.append(f"{iid}: missing **{field}:**")
        status = f.get("Status", "")
        if status == "enforced":
            paths = [t for t in PATH_TOKEN.findall(f.get("Enforced by", "")) if looks_like_path(t)]
            if not paths:
                errors.append(f"{iid}: enforced, but Enforced by names no file")
            ok_runner = False
            for p in paths:
                fp = root / p
                if not fp.is_file():
                    errors.append(f"{iid}: enforcement file {p} does not exist")
                    continue
                content = fp.read_text(encoding="utf-8", errors="replace")
                if iid not in content:
                    errors.append(f"{iid}: enforcement file {p} does not mention {iid}")
                if _has_fixme(p, content):  # S0029 verifier F4: a pending test enforces nothing
                    errors.append(f"{iid}: enforcement file {p} holds fixme tests; it enforces once none is left")
                literal = not fails_empty_sets(p, root)  # S0156 round 1 (V1-2)
                errors += [f"{iid}: {e}" for e in switched_off(p, content, root, parametrize=literal)]
                if (is_test(p) and runs_at_push(p, root)) or (not is_test(p) and runs_somewhere(p, root)):
                    ok_runner = True
            if paths and not ok_runner:
                errors.append(f"{iid}: no enforcement file is a test the pre-push hook runs or a check a git hook runs")
        elif status == "review-only":
            pass
        elif m := PENDING.match(status):
            bl_id, due = m.groups()
            if due not in MILESTONES:
                errors.append(f"{iid}: unknown milestone {due} (use one of {', '.join(MILESTONES)})")
            if backlog is None:
                errors.append(f"{iid}: pending on {bl_id}, but design/backlog.md does not exist")
            else:
                line = backlog_state(backlog, bl_id)
                if line is None:
                    errors.append(f"{iid}: pending on {bl_id}, which is not in design/backlog.md")
                elif re.search(r"\b(done|closed|removed)\b", line, re.I):
                    errors.append(f"{iid}: {bl_id} is closed but the invariant is still pending")
            if due_by(due, milestone_exit):
                errors.append(f"{iid}: still pending at the exit of {milestone_exit} (due by {due})")
        else:
            errors.append(f"{iid}: Status must be 'enforced', 'pending (BL-nnnn, by <milestone>)' or 'review-only', "
                          f"not {status!r}")
    return errors


def enforcement_tests(text: str) -> list[str]:
    """The test files named on the Enforced-by line of every `enforced` invariant, once each."""
    out: list[str] = []
    for inv in parse(text):
        f = inv["fields"]
        if f.get("Status", "") == "enforced":
            out += [t for t in PATH_TOKEN.findall(f.get("Enforced by", "")) if looks_like_path(t) and is_test(t)]
    return list(dict.fromkeys(out))


def report_for(path: str) -> tuple[str, str, str] | None:
    """The REPORTS entry of the folder that holds `path` (the longest folder that matches), or None."""
    folders = [f for f in REPORTS if path.startswith(f)]
    return REPORTS[max(folders, key=len)] if folders else None


def _testcase_name(path: str, base: str, kind: str) -> str:
    rel = path[len(base):]
    return rel[:-3].replace("/", ".") if kind == "module" and rel.endswith(".py") else rel


def _defined_tests(text: str, unittest_only: bool) -> tuple[list[tuple[str | None, str]], set[str]] | None:
    """(the (class or None, function) pairs of the tests a Python file defines, its top-level class names), or None
    when it does not parse. pytest collects `test*` functions and the `test*` methods of `Test*` classes and of
    TestCases; unittest (`unittest_only`) only the TestCases' (a class of the file whose base is one counts). A
    definition shadowed by a later one of the same name is left out."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return None

    def last(body: list[ast.stmt]) -> list[ast.stmt]:
        names = {n.name: i for i, n in enumerate(body) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
        return [n for i, n in enumerate(body) if getattr(n, "name", None) is None or names.get(n.name) == i]

    classes = [n for n in last(tree.body) if isinstance(n, ast.ClassDef)]
    cases: set[str] = set()
    changed = True
    while changed:
        changed = False
        for c in classes:
            bases = [b.attr if isinstance(b, ast.Attribute) else getattr(b, "id", "") for b in c.bases]
            if c.name not in cases and any(b.endswith("TestCase") or b in cases for b in bases):
                cases.add(c.name)
                changed = True
    out: list[tuple[str | None, str]] = []
    for n in last(tree.body):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test") and not unittest_only:
            out.append((None, n.name))
        elif isinstance(n, ast.ClassDef) and (n.name in cases or not unittest_only and n.name.startswith("Test")):
            out += [(n.name, f.name) for f in last(n.body)
                    if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and f.name.startswith("test")]
    return out, {c.name for c in classes}


def ran_problems(text: str, reports: Path, root: Path = ROOT, system: str = sys.platform,
                 parts: tuple[str, ...] | None = None) -> list[str]:
    """S0105 (BL-0078): every enforcement test file ran, and skipped none but those `ONE_SYSTEM_TESTS` allows on
    `system`; for a Python file, every test function and
    method it defines ran (round 1 F1: a hook that deselects the invariant's own test while another test of the file
    runs), a parametrized test by any of its cases. A TypeScript file must run at least one test (its tests are not
    read here)."""
    problems: list[str] = []
    loaded: dict[str, list[ET.Element] | None] = {}
    for path in enforcement_tests(text):
        entry = report_for(path)
        if entry is None:
            problems.append(f"{path}: no runner report covers this enforcement test, so it is not proven to run")
            continue
        report, base, kind = entry
        if parts is not None and any(r == report and p not in parts for p, r in PART_REPORTS.items()):
            continue  # S1080: this push did not run that part's suites
        if report not in loaded:
            try:
                loaded[report] = list(ET.parse(reports / report).getroot().iter("testcase"))
            except (OSError, ET.ParseError) as e:
                loaded[report] = None
                problems.append(f"{report}: the runner's report cannot be read ({e}); the enforcement tests it covers "
                                "are not proven to run")
        cases = loaded[report]
        if cases is None:
            continue
        name = _testcase_name(path, base, kind)
        defined: tuple[list[tuple[str | None, str]], set[str]] | None = ([], set())
        if path.endswith(".py"):
            try:
                source = (root / path).read_text(encoding="utf-8", errors="replace")
            except OSError as e:
                problems.append(f"{path}: cannot be read ({e}); its tests are not proven to run")
                continue
            defined = _defined_tests(source, unittest_only=kind == "path")
            if defined is None:
                problems.append(f"{path}: does not parse; its tests are not proven to run")
                continue
        tests, classes = defined
        if kind == "module":  # the module itself, or one of its own classes (never a package of the same name)
            mine = [c for c in cases if (cn := c.get("classname") or "") == name
                    or cn.startswith(name + ".") and cn[len(name) + 1:].split(".")[0] in classes]
        else:
            mine = [c for c in cases if (c.get("classname") or "") == name]
        skipped = [n for c in mine if c.find("skipped") is not None
                   and ONE_SYSTEM_TESTS.get((path, n := c.get("name", "?")), system) == system]
        if not mine:
            problems.append(f"{path}: ran no test at this push (not in {report}); an enforcement test must run")
            continue
        if skipped:
            problems.append(f"{path}: skipped {len(skipped)} of {len(mine)} tests at this push ({', '.join(skipped[:3])})"
                            "; an enforcement test may not be skipped (ONE_SYSTEM_TESTS lists the exceptions)")

        def ran(cls: str | None, fn: str) -> bool:
            for c in mine:
                cn, tn = c.get("classname") or "", c.get("name") or ""
                if kind == "module" and cn == (f"{name}.{cls}" if cls else name) and (tn == fn or tn.startswith(fn + "[")):
                    return True
                if kind == "path" and cls and (tn == f"{cls}.{fn}" or tn.endswith(f".{cls}.{fn}")):
                    return True
            return False

        missing = [f"{c}.{f}" if c else f for c, f in tests if not ran(c, f)]
        if missing:
            problems.append(f"{path}: {len(missing)} of its {len(tests)} tests did not run at this push "
                            f"({', '.join(missing[:3])}); every test of an enforcement file must run")
    return problems


def main(root: Path = ROOT, argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Invariant coverage check.")
    ap.add_argument("--ran", type=Path, help="the folder of the test runners' JUnit reports (pre-push, S0105)")
    ap.add_argument("--parts", help="with --ran: the parts whose suites ran (S1080), `none` or names one space apart")
    args = ap.parse_args([] if argv is None else argv)
    text = (root / "design/INVARIANTS.md").read_text(encoding="utf-8")
    if args.ran is not None:
        parts = None if args.parts is None else parse_parts(args.parts)
        if args.parts is not None and parts is None:
            print(f"check-invariants: --parts {args.parts!r} is not `none` or part names one space apart",
                  file=sys.stderr)
            return 1
        problems = ran_problems(text, args.ran, root, parts=parts)
        for e in problems:
            print(f"check-invariants: {e}", file=sys.stderr)
        return 1 if problems else 0
    bl = root / "design/backlog.md"
    backlog = bl.read_text(encoding="utf-8") if bl.exists() else None
    milestone_exit = os.environ.get("FT_MILESTONE_EXIT")
    if milestone_exit and milestone_exit not in EXITS:
        print(f"check-invariants: FT_MILESTONE_EXIT={milestone_exit!r} is not one of {', '.join(EXITS)}", file=sys.stderr)
        return 1
    errors = check(text, root, backlog, milestone_exit) + architecture_switched_off(root)
    if backlog:
        errors += check_backlog(backlog, milestone_exit) + check_fixme(root, backlog, milestone_exit)
    for e in errors:
        print(f"check-invariants: {e}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(argv=sys.argv[1:]))
