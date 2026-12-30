"""Helpers other test modules use, moved out of `tests.ledger.test_copy` (S1063): a test module never imports another
(`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

import errno
import hashlib
import posixpath
import re
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

import pytest

from ledger_engine.fs.port import LegacyAbsent, LegacyHeld
from ledger_engine.kernel.ledger_set import Absent, Content, FileState, Fingerprint, LedgerSet
from ledger_engine.ledger import copy_check, overlay
from ledger_engine.ledger.copy import CopyPlan, CopyPorts, run
from ledger_engine.ledger.create import CreateOutcome, NewFile, NotCreated
from tests.fakes.memfs import MemFS

U = "/u"


T = "/u/copy"


ALD = "/app"


B = "/s/books"


ROOT = f"{B}/main.beancount"


PRICES = f"{B}/prices/p.beancount"


RATES = "/s/shared/r.beancount"


DOCS = "/s/docs"


PDF = f"{DOCS}/Assets/Bank/2026-01-07.x.pdf"


MAIN = (
    b'option "title" "Books"\n'
    b'option "documents" "../docs"\n'
    b"2026-01-01 open Assets:Cash EUR\n"
    b'include "prices/p.beancount"\n'
    b'include "../shared/r.beancount"\n'
)


COPIED_MAIN = MAIN.replace(b"../docs", b"documents").replace(b"../shared/r.beancount", b"outside/r.beancount")


SOURCES: dict[str, bytes] = {
    ROOT: MAIN,
    PRICES: b"2026-01-02 price EUR 1.10 USD\n",
    RATES: b"2026-01-03 price EUR 1.11 USD\n",
    PDF: b"%PDF statement " * 20,
}


LEDGER_FILES = (ROOT, PRICES, RATES)


WS_JSON = b'{"format": 1, "min_reader": 1, "lineage_id": "7e1c3b52-6a0e-4f43-9d2c-8f1b2c3d4e5f"}\n'


PLAN = CopyPlan("j8", T, ROOT, (NewFile("workspace.json", WS_JSON),), ALD, ())


EXPECTED: dict[str, bytes] = {
    f"{T}/main.beancount": COPIED_MAIN,
    f"{T}/prices/p.beancount": SOURCES[PRICES],
    f"{T}/outside/r.beancount": SOURCES[RATES],
    f"{T}/documents/Assets/Bank/2026-01-07.x.pdf": SOURCES[PDF],
}


CHUNK = 7


_TITLE = re.compile(rb'^option "title" "([^"]*)"', re.MULTILINE)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass
class Job:
    phases: list[str] = field(default_factory=lambda: [])
    gated: int = 0
    at_gate: Callable[[], None] | None = None

    def progress(self, phase: str) -> None:
        self.phases.append(phase)

    def gate(self) -> None:
        self.gated += 1
        if self.at_gate is not None:
            self.at_gate()


@dataclass
class Lock:
    world: World
    path: str

    def release(self) -> None:
        self.world.log.append(f"release {self.path}")
        self.world.held.discard(self.path)


@dataclass
class World:
    """The sources (plain bytes: the source is never on the fake, so nothing of the job can write it), the fake disk
    of the target and the journals, the legacy locks' states, and a log of what the ports were asked."""

    fs: MemFS
    src: dict[str, bytes] = field(default_factory=lambda: dict(SOURCES))
    locks: dict[str, list[str]] = field(default_factory=lambda: {})  # path -> answers in order ("absent", "free"…)
    held: set[str] = field(default_factory=lambda: set())
    log: list[str] = field(default_factory=lambda: [])
    on_source: Callable[[str], None] | None = None
    on_copy_load: Callable[[], None] | None = None
    copy_title: bytes | None = None
    copy_parses: tuple[str, ...] = ()
    copy_documents: tuple[str, ...] = ()  # the files of `document` entries the copy's load checked
    plugins: tuple[tuple[str, None], ...] = ()  # the `plugin` directives the ledger names
    ledger_files: tuple[str, ...] = LEDGER_FILES

    # -- the ports ------------------------------------------------------------------------------------------------
    def try_lock(self, path: str) -> Lock | LegacyAbsent | LegacyHeld:
        answers = self.locks[path]
        answer = answers.pop(0) if len(answers) > 1 else answers[0]
        self.log.append(f"try {path} {answer}")
        if answer == "error":
            raise OSError(errno.EIO, "cannot lock")
        if answer == "held":
            return LegacyHeld()
        if answer == "absent":
            return LegacyAbsent()
        self.held.add(path)
        return Lock(self, path)

    def source(self, path: str) -> Iterator[bytes]:
        self.log.append(f"read {path}")
        if self.on_source is not None:
            self.on_source(path)
        if path not in self.src:
            raise FileNotFoundError(errno.ENOENT, "gone")
        data = self.src[path]
        for i in range(0, len(data), CHUNK):
            yield data[i : i + CHUNK]

    def file_state(self, path: str) -> FileState:
        return Content(sha(self.src[path])) if path in self.src else Absent()

    def fingerprint(self) -> Fingerprint:
        listing = {
            DOCS: {p[len(DOCS) + 1 :]: True for p in self.src if p.startswith(DOCS + "/")},
        }
        files = {p: self.file_state(p) for p in self.ledger_files}
        globs = {f"{B}/prices/p.beancount": [PRICES], f"{B}/../shared/r.beancount": [RATES]}
        return Fingerprint.of(ROOT, files, globs, listing, {})

    def observe(self, ledger_set: LedgerSet) -> Fingerprint:
        assert ledger_set == self.fingerprint().ledger_set
        return self.fingerprint()

    def load(self, root: str) -> overlay.LoadResult:
        """Beancount's load as far as the comparison reads it: the options (the title read from the root's bytes, the
        files parsed, the documents root, the plugins named)."""
        self.log.append(f"load {root}")
        return self.load_result(root)

    def check(self, request: copy_check.CheckRequest) -> copy_check.CheckResult:
        """The copy's load in its fresh process, as the check reads it (`copy_check.check_loaded`, the child's own)."""
        self.log.append(f"check {request.root}")
        return copy_check.check_loaded(self.load_result(request.root), request)

    def load_result(self, root: str) -> overlay.LoadResult:
        if root == ROOT:
            title = _TITLE.search(self.src.get(ROOT, b""))
            options = {
                "filename": ROOT,
                "include": sorted(self.ledger_files),
                "documents": ["../docs"],
                "title": title.group(1).decode() if title else "",
                "plugin": list(self.plugins),
            }
            return overlay.Loaded([], [], options, self.fingerprint())
        if self.on_copy_load is not None:
            self.on_copy_load()
        assert root == f"{T}/main.beancount"
        title = _TITLE.search(self.fs.file(root) or b"")
        files = [p for p in EXPECTED if p.endswith(".beancount")] + list(self.copy_parses)
        options = {
            "filename": root,
            "include": sorted(files),
            "documents": ["documents"],
            "title": self.copy_title.decode() if self.copy_title else (title.group(1).decode() if title else ""),
            "plugin": list(self.plugins),
        }
        documents = {p: True for p in self.copy_documents}
        fp = Fingerprint.of(root, {p: Content(sha(self.fs.file(p) or b"")) for p in files}, {}, {}, documents)
        return overlay.Loaded([], [], options, fp)

    def ports(self) -> CopyPorts:
        return CopyPorts(
            self.fs,
            self,  # the legacy locks
            load=self.load,
            source=self.source,
            observe=self.observe,
            file_state=self.file_state,
            regular=lambda path: path in self.src,
            check=self.check,
        )


def posix_documents_roots(monkeypatch: pytest.MonkeyPatch) -> None:
    """The fake is a POSIX file system (its paths `/...`; `tests/conftest.py` gives these tests the POSIX path model on
    Windows). The loads here are stand-ins, but the copy's "loads the same" resolves each documents root by Beancount's
    own formula (`overlay.documents_roots`, `os.path`: `ntpath` on Windows), so on Windows it is pointed at POSIX's
    rules for the test, as `memledger` points the overlay's `path` at the fake (S0133, BL-0282). Beancount's reading
    of Windows paths runs on the real disk: `test_copy_layout.py`, `test_parity_corpus.py`."""
    if sys.platform == "win32":
        monkeypatch.setattr(overlay, "path", posixpath)


def new_world(*, target: str = "absent", no_excl: bool = False, case_insensitive: bool = True) -> World:
    fs = MemFS(case_insensitive=case_insensitive)
    fs.outside_mkdirs(U, no_swap=no_excl, no_excl=no_excl)
    fs.outside_mkdirs(f"{ALD}/local")
    if target == "empty":
        fs.outside_mkdirs(T)
    return World(fs)


def go(w: World, job: Job | None = None, plan: CopyPlan = PLAN) -> tuple[CreateOutcome, Job]:
    job = job or Job()
    return run(plan, w.ports(), job), job


def exists(fs: MemFS, path: str) -> bool:
    return any(p == path for p in fs.snapshot())


def not_copied(out: CreateOutcome, reason: str) -> NotCreated:
    assert isinstance(out, NotCreated), out
    assert out.reason == reason, out
    return out
