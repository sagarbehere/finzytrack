"""The rebuild after a save, inside the engine (`ledger_engine.ledger.rebuild`; `design/specs/engine-jobs.md` §6.7,
§7; ADR-0068 D1; BL-0118; S0070), on real APFS in scratch folders (Beancount's own loader reads the disk). Written from
the spec's lines:

- §6.7 "After every landed save the sidecar queues a background rebuild of the mirror with Beancount's real loader";
  BL-0118: Beancount's own loader, never the replica, and no pickle cache read or written;
- §7 "record the fingerprint of the bytes they read ... A moved fingerprint discards the result and runs the job
  again": the set observed before and after the load; a load that used a file outside the set is a moved disk too;
- ADR-0059: no encrypted file is decrypted;
- §6.7 "Its publish ... follows `design/specs/mirror/publish.md` §4" (S0087, BL-0113): the folder and the cleanup
  first, then the build, the re-check just before the swap (§7: the set observed again, no `.open` journal), the swap;
  a job that finds the published generation fresh (§8) builds nothing.
"""

from __future__ import annotations

import importlib
import os
import shutil
import sqlite3
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path
from typing import Any, override

import beancount.loader as loader_module
import beancount.parser.parser as parser_module
import pytest

from ledger_engine.fs.this_os import for_this_os
from ledger_engine.ledger import beancount_port as port
from ledger_engine.ledger import overlay, rebuild
from ledger_engine.ledger.core.ledger_set import Fingerprint, LedgerSet, decode, digest
from ledger_engine.ledger.fingerprint import observe
from ledger_engine.ledger.policy import DesktopPolicy
from ledger_engine.mirror import publish as pb
from ledger_engine.mirror.store import SqliteStore
from tests.beancount_text import escaped
from tests.fresh_engine import fresh_engine
from tests.mirror.publish_support import BUILT_AT, CUR, ENGINE_BUILD, KEY, TODAY, current_in, fs_now, meta
from tests.windows_pending import NO_FIFO, NO_UID

pytestmark = pytest.mark.inv("INV-22")

MAIN = b'option "operating_currency" "USD"\ninclude "inc.bean"\n2026-01-01 open Assets:Cash\n'
INC = b'2026-01-01 open Expenses:Food\n2026-01-02 * "Lunch"\n  Expenses:Food  5 USD\n  Assets:Cash\n'


@dataclass
class FakeJob:
    events: list[str] = field(default_factory=list[str])

    def progress(self, phase: rebuild.Phase) -> None:
        self.events.append(phase)


CACHE: list[Path] = []
"""The current test's cache folder (`go`'s target), set by the autouse fixture below."""


@pytest.fixture(autouse=True)
def cache(tmp_path: Path) -> Iterator[Path]:
    c = tmp_path / "cache"
    c.mkdir()
    CACHE.append(c)
    yield c
    CACHE.pop()


def target(**kw: Any) -> rebuild.Target:
    t = rebuild.Target(
        app_cache=str(CACHE[-1]),
        workspace_key=KEY,
        app_local_data=str(CACHE[-1].parent / "app"),
        lineage="lin1",
        floor=0,
        today=TODAY,
        built_at=BUILT_AT,
        now_ns=fs_now(CACHE[-1]),
        engine_build=ENGINE_BUILD,
    )
    return replace(t, **kw)


def go(ports: rebuild.Ports, hint: Fingerprint, job: FakeJob, **kw: Any) -> rebuild.Answer:
    """The rebuild with its publish into the test's cache folder (publish.md §4), in its own fresh engine (S0142)."""
    with fresh_engine():
        return rebuild.run(ports, hint, job, target(**kw))


@pytest.fixture
def root(tmp_path: Path) -> Path:
    led = tmp_path / "L"
    led.mkdir()
    (led / "main.bean").write_bytes(MAIN)
    (led / "inc.bean").write_bytes(INC)
    return led / "main.bean"


def hint_of(root: Path) -> Fingerprint:
    """The saved plan's fingerprint: what the preview's load read, in its own fresh engine (S0142, BL-0299)."""
    with fresh_engine():
        loaded = overlay.load(str(root), {}, DesktopPolicy())
    assert isinstance(loaded, overlay.Loaded)
    return loaded.fingerprint


def with_load(around: Callable[[], object]) -> rebuild.Ports:
    """The real load, with an outside program's act right after it."""

    def load(r: str, parsed: list[str], keys: object) -> port.ParseResult:
        out = port.real_load(r, parsed)
        around()
        return out

    return rebuild.Ports(load=load)


def test_the_rebuild_is_beancounts_own_load_and_writes_nothing(root: Path) -> None:
    before = sorted(p.name for p in root.parent.iterdir())
    job = FakeJob()
    a = go(rebuild.Ports(), hint_of(root), job)
    real_entries, real_errors, _ = port.real_load(str(root))
    assert (a.outcome, a.entries, a.errors) == ("loaded", len(real_entries), len(real_errors))
    assert a.entries > 0
    assert a.fingerprint == observe(hint_of(root).ledger_set)
    assert job.events == ["updating_views"]
    assert sorted(p.name for p in root.parent.iterdir()) == before  # no `.main.bean.picklecache` (BL-0118)


def test_the_load_is_never_the_replica(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def no_replica(*_: object, **__: object) -> object:
        msg = "the overlay replica ran"
        raise AssertionError(msg)

    hint = hint_of(root)  # the plan's: what the preview's load read, its imports included (S0099)
    monkeypatch.setattr(overlay, "load", no_replica)
    assert go(rebuild.Ports(), hint, FakeJob()).outcome == "loaded"


def test_beancounts_errors_are_counted(root: Path) -> None:
    (root.parent / "inc.bean").write_bytes(INC + b'2026-01-03 * "Bad"\n  Expenses:Unknown  1 USD\n  Assets:Cash\n')
    a = go(rebuild.Ports(), hint_of(root), FakeJob())
    assert a.outcome == "loaded"
    assert a.errors == 1


def test_a_file_edited_during_the_load_is_a_moved_disk(root: Path) -> None:
    inc = root.parent / "inc.bean"
    a = go(with_load(lambda: inc.write_bytes(INC + b"; edited\n")), hint_of(root), FakeJob())
    assert a.outcome == "moved"
    assert a.fingerprint == observe(hint_of(root).ledger_set)  # the next try observes the disk as it is now
    assert (a.entries, a.errors) == (0, 0)


def test_an_edit_reverted_during_the_load_is_not_seen_and_the_disk_is_the_same(root: Path) -> None:
    """Content hashes: an edit undone before the second observation leaves equal observations (the A-B-A limit, §15)."""
    inc = root.parent / "inc.bean"

    def edit_and_revert() -> None:
        inc.write_bytes(INC + b"; edited\n")
        inc.write_bytes(INC)

    assert go(with_load(edit_and_revert), hint_of(root), FakeJob()).outcome == "loaded"


def test_a_load_that_read_a_file_outside_the_set_is_moved_with_the_wider_set(root: Path) -> None:
    """An include added after the plan (an outside edit before the rebuild): the set did not name the new file, so its
    bytes were not observed; the next try observes it."""
    hint = hint_of(root)
    new = root.parent / "more.bean"
    new.write_bytes(b"2026-01-01 open Assets:Bank\n")
    root.write_bytes(MAIN + b'include "more.bean"\n')
    a = go(rebuild.Ports(), hint, FakeJob())
    assert a.outcome == "moved"
    assert str(new) in dict(a.fingerprint.files)
    assert go(rebuild.Ports(), a.fingerprint, FakeJob()).outcome == "loaded"


def test_a_documents_root_outside_the_set_is_moved_with_it(root: Path) -> None:
    hint = hint_of(root)
    docs = root.parent / "docs"
    (docs / "Assets" / "Cash").mkdir(parents=True)
    root.write_bytes(MAIN + b'option "documents" "docs"\n')
    a = go(rebuild.Ports(), hint, FakeJob())
    assert a.outcome == "moved"
    assert str(docs) in dict(a.fingerprint.documents)
    assert go(rebuild.Ports(), a.fingerprint, FakeJob()).outcome == "loaded"


def test_a_document_file_outside_the_set_is_moved_with_it(root: Path) -> None:
    """S0070 mutant `wider-document-files`: a `document` entry an outside edit added after the save names a file the
    set does not; the load used it, so the rebuild tries again with it in the set."""
    hint = hint_of(root)
    receipt = root.parent / "receipt.pdf"
    receipt.write_bytes(b"%PDF-1.4\n")
    root.write_bytes(MAIN + b'2026-01-03 document Assets:Cash "receipt.pdf"\n')
    a = go(rebuild.Ports(), hint, FakeJob())
    assert a.outcome == "moved"
    assert str(receipt) in dict(a.fingerprint.document_files)
    assert go(rebuild.Ports(), a.fingerprint, FakeJob()).outcome == "loaded"


def test_an_encrypted_file_is_never_decrypted(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """ADR-0059: the real load meets an encrypted include and raises; no `gpg` runs."""
    (root.parent / "secret.bean.gpg").write_bytes(b"\x85\x01not really")
    root.write_bytes(MAIN + b'include "secret.bean.gpg"\n')
    hint = observe(LedgerSet(str(root), (str(root),), (), (), ()))
    with pytest.raises(port.EncryptedFileMet):
        go(rebuild.Ports(), hint, FakeJob())


def test_a_dated_file_under_a_documents_root_in_the_set_is_loaded_on_the_first_try(root: Path) -> None:
    """S0070 r1 F1 (verifier F1, red team F2): Beancount's documents step makes a `Document` entry for each dated file
    under a documents root; the root's listing already holds it, so it is not a file outside the set."""
    cash = root.parent / "docs" / "Assets" / "Cash"
    cash.mkdir(parents=True)
    (cash / "2026-01-02.receipt.pdf").write_bytes(b"x")
    root.write_bytes(MAIN + b'option "documents" "docs"\n')
    loads: list[str] = []

    def load(r: str, parsed: list[str], keys: object) -> port.ParseResult:
        loads.append(r)
        return port.real_load(r, parsed)

    a = go(rebuild.Ports(load=load), hint_of(root), FakeJob())
    assert (a.outcome, len(loads)) == ("loaded", 1)
    assert a.entries > 0


# -- the publish (S0087, BL-0113; publish.md §4, §8) ------------------------------------------------------------------


def mirror(cache: Path) -> Path:
    return cache / "workspaces" / KEY / "mirror"


def generations(cache: Path) -> list[str]:
    return sorted(p.name for p in mirror(cache).iterdir() if pb.gen_of(p.name) is not None)


def test_a_loaded_result_is_published_with_its_number_and_ledger_version(root: Path, cache: Path) -> None:
    a = go(rebuild.Ports(), hint_of(root), FakeJob())
    assert a.outcome == "loaded"
    assert isinstance(a.published, pb.Published), a
    name = current_in(mirror(cache))
    assert name is not None
    assert a.published.gen == pb.Gen(1, name)
    facts = meta(mirror(cache) / name)
    assert facts["ledger_version"] == a.published.ledger_version == f"1/{digest(a.fingerprint)}"
    assert facts["as_of"] == TODAY.isoformat()


def test_a_rebuild_that_finds_the_published_generation_fresh_builds_nothing(root: Path, cache: Path) -> None:
    first = go(rebuild.Ports(), hint_of(root), FakeJob())
    assert isinstance(first.published, pb.Published)
    loads: list[str] = []

    def load(r: str, parsed: list[str], keys: object) -> port.ParseResult:
        loads.append(r)
        return port.real_load(r, parsed)

    again = go(rebuild.Ports(load=load), hint_of(root), FakeJob())
    assert again.outcome == "fresh"
    assert again.published == first.published
    assert loads == []
    assert len(generations(cache)) == 1


@pytest.mark.parametrize("change", ["today", "engine_build", "disk"])
def test_a_generation_that_is_not_fresh_is_rebuilt(root: Path, cache: Path, change: str) -> None:
    go(rebuild.Ports(), hint_of(root), FakeJob())
    kw: dict[str, Any] = {}
    if change == "today":
        kw["today"] = date(2026, 11, 9)
    elif change == "engine_build":
        kw["engine_build"] = "a newer engine"
    else:
        (root.parent / "inc.bean").write_bytes(INC + b"; edited\n")
    a = go(rebuild.Ports(), hint_of(root), FakeJob(), **kw)
    assert a.outcome == "loaded"
    assert isinstance(a.published, pb.Published)
    assert a.published.gen.number == 2


def test_the_number_is_above_the_sidecars_floor(root: Path) -> None:
    a = go(rebuild.Ports(), hint_of(root), FakeJob(), floor=41)
    assert isinstance(a.published, pb.Published)
    assert a.published.gen.number == 42


def test_an_open_journal_seen_at_the_recheck_publishes_nothing(root: Path, cache: Path) -> None:
    """engine-jobs §7: "A `.open` journal refuses the job"; publish.md §4 step 7."""
    journal = cache.parent / "app" / "local" / KEY / "journal"

    def cut_save() -> None:
        journal.mkdir(parents=True)
        (journal / "s1-j1.open").write_bytes(b"{}")

    a = go(with_load(cut_save), hint_of(root), FakeJob())
    assert a.outcome == "paused"
    assert a.published is None
    assert not (mirror(cache) / CUR).exists()


class EditingStore(SqliteStore):
    """An outside edit while the build writes the generation."""

    def __init__(self, edit: Callable[[], object]) -> None:
        self._edit = edit

    @override
    def build(self, *args: Any, **kw: Any) -> Any:
        out = super().build(*args, **kw)
        self._edit()
        return out


def test_an_edit_during_the_build_is_moved_and_not_published(root: Path, cache: Path) -> None:
    inc = root.parent / "inc.bean"
    first = go(rebuild.Ports(), hint_of(root), FakeJob())
    assert isinstance(first.published, pb.Published)
    inc.write_bytes(INC + b"; one\n")
    ports = rebuild.Ports(store=EditingStore(lambda: inc.write_bytes(INC + b"; two\n")))
    a = go(ports, hint_of(root), FakeJob())
    assert a.outcome == "moved"
    assert a.fingerprint == observe(hint_of(root).ledger_set)  # the next try starts from the disk as it is now
    assert current_in(mirror(cache)) == first.published.gen.name
    assert len(generations(cache)) == 2  # the unpublished build waits for the next cleanup


def test_the_cleanup_runs_first_even_when_the_load_then_moves(root: Path, cache: Path) -> None:
    m = mirror(cache)
    m.mkdir(parents=True)
    (m / "junk").write_bytes(b"x")
    inc = root.parent / "inc.bean"
    a = go(with_load(lambda: inc.write_bytes(INC + b"; edited\n")), hint_of(root), FakeJob())
    assert a.outcome == "moved"
    assert a.cleaned is not None
    assert a.cleaned.removed == 1
    assert not (m / "junk").exists()


def test_after_the_ledger_is_located_elsewhere_the_old_places_generation_is_not_fresh(
    root: Path, cache: Path, tmp_path: Path
) -> None:
    """S0087 round 1 (red team F2): a copy of the ledger located under the same key, saved there: the generation of
    the old place is another ledger's, so the rebuild loads and publishes the new place."""
    assert go(rebuild.Ports(), hint_of(root), FakeJob()).outcome == "loaded"
    new = tmp_path / "New"
    shutil.copytree(root.parent, new)
    (new / "main.bean").write_bytes(MAIN + b'2026-02-01 * "Saved there"\n  Expenses:Food  9 USD\n  Assets:Cash\n')
    b = go(rebuild.Ports(), hint_of(new / "main.bean"), FakeJob())
    assert b.outcome == "loaded"
    assert isinstance(b.published, pb.Published)
    assert b.published.gen.number == 2


def test_the_generation_is_stamped_with_what_the_load_read_not_the_hint(root: Path, cache: Path) -> None:
    """S0087 round 1 (verifier V1; publish.md §8): a hint that names a file the ledger no longer includes (the queued
    rebuild of an earlier save) does not put that file in the generation's fingerprint, so deleting it later does not
    make every save refused."""
    hint = hint_of(root)  # names inc.bean
    root.write_bytes(b'option "operating_currency" "USD"\n2026-01-01 open Assets:Cash\n')  # a save dropped the include
    a = go(rebuild.Ports(), hint, FakeJob())
    assert a.outcome == "loaded"
    got = pb.read_published(for_this_os(), str(cache), KEY, SqliteStore())
    assert got is not None
    stamped = decode(got.meta.fingerprint.encode("ascii"))
    assert str(root.parent / "inc.bean") not in dict(stamped.files)
    assert str(root) in dict(stamped.files)
    (root.parent / "inc.bean").unlink()  # no longer part of the ledger
    assert pb.fresh_on_disk(
        got.meta, lambda fp: observe(fp.ledger_set), lambda r: pb.same_ledger(for_this_os(), r, str(root))
    )


def test_a_glob_the_ledger_still_includes_stays_in_the_stamp(root: Path, cache: Path) -> None:
    """The other side of V1: a file appearing under a glob the ledger includes makes the generation not fresh."""
    sub = root.parent / "sub"
    sub.mkdir()
    (sub / "a.bean").write_bytes(b"2026-01-01 open Assets:A\n")
    root.write_bytes(MAIN + b'include "sub/*.bean"\n')
    assert go(rebuild.Ports(), hint_of(root), FakeJob()).outcome == "loaded"
    got = pb.read_published(for_this_os(), str(cache), KEY, SqliteStore())
    assert got is not None

    def ours(r: str) -> bool:
        return pb.same_ledger(for_this_os(), r, str(root))

    def obs(fp: Fingerprint) -> Fingerprint:
        return observe(fp.ledger_set)

    assert pb.fresh_on_disk(got.meta, obs, ours)
    (sub / "b.bean").write_bytes(b"2026-01-01 open Assets:B\n")
    assert not pb.fresh_on_disk(got.meta, obs, ours)


def test_an_edit_between_the_load_and_the_stamp_is_moved_never_published(root: Path, cache: Path) -> None:
    """Round 1 (the stamp is observed after the load): an edit just before that observation would stamp the edited
    state on rows of the earlier one; the hint's set observed once more sees it, and nothing is published."""
    calls: list[int] = []
    inc = root.parent / "inc.bean"

    def observe_with_edit(s: LedgerSet) -> Fingerprint:
        calls.append(1)
        if len(calls) == 3:  # before, after, then the stamp's observation (no generation yet: no freshness check)
            inc.write_bytes(INC + b"; edited\n")
        return observe(s)

    a = go(rebuild.Ports(observe=observe_with_edit), hint_of(root), FakeJob())
    assert a.outcome == "moved"
    assert a.published is None
    assert not (mirror(cache) / CUR).exists()


# -- S0088: BL-0212 (the stamp and the fresh shortcut) and §7 before a fresh answer ------------------------------------


def test_a_glob_the_hint_names_and_the_stamp_lacks_is_not_fresh(root: Path, cache: Path) -> None:
    """BL-0212 V1 (the S0087 final verifier's repro): a glob `include` an outside edit added before the queued rebuild
    is not in that rebuild's stamp (its hint did not name it); once a file matches it, a later rebuild whose hint names
    the glob must not take the generation for fresh: it loads, and the new generation shows the file."""
    hint = hint_of(root)  # the save's plan: no glob
    sub = root.parent / "extra"
    sub.mkdir()
    root.write_bytes(MAIN + b'include "extra/*.bean"\n')  # an outside edit before the queued rebuild
    assert go(rebuild.Ports(), hint, FakeJob()).outcome == "loaded"
    (sub / "a.bean").write_bytes(b"2026-03-01 open Assets:Bank\n")
    b = go(rebuild.Ports(), hint_of(root), FakeJob())  # the next save's plan names the glob and its file
    assert b.outcome == "loaded"
    assert isinstance(b.published, pb.Published)
    got = pb.read_published(for_this_os(), str(cache), KEY, SqliteStore())
    assert got is not None
    assert str(sub / "a.bean") in dict(decode(got.meta.fingerprint.encode("ascii")).files)


def test_a_hint_naming_only_what_the_stamp_names_still_finds_it_fresh(root: Path) -> None:
    """@regression-guard (it held on 5893da6f): the other side of V1, the condition costs nothing when the hint is
    within the stamp."""
    assert go(rebuild.Ports(), hint_of(root), FakeJob()).outcome == "loaded"
    assert go(rebuild.Ports(), hint_of(root), FakeJob()).outcome == "fresh"


def test_a_glob_of_the_hint_that_matches_nothing_stays_in_the_stamp(root: Path, cache: Path) -> None:
    """@regression-guard (it held on 5893da6f; it kills mutant `if read & set(matches)`). BL-0212 V2 (the clause "or
    that match nothing" of `rebuild._read_by`): such a glob may still be in the ledger,
    so a file appearing under it later makes the generation not fresh."""
    (root.parent / "extra").mkdir()
    root.write_bytes(MAIN + b'include "extra/*.bean"\n')
    assert go(rebuild.Ports(), hint_of(root), FakeJob()).outcome == "loaded"
    got = pb.read_published(for_this_os(), str(cache), KEY, SqliteStore())
    assert got is not None

    def ours(r: str) -> bool:
        return pb.same_ledger(for_this_os(), r, str(root))

    def obs(fp: Fingerprint) -> Fingerprint:
        return observe(fp.ledger_set)

    assert pb.fresh_on_disk(got.meta, obs, ours)
    (root.parent / "extra" / "a.bean").write_bytes(b"2026-01-01 open Assets:A\n")
    assert not pb.fresh_on_disk(got.meta, obs, ours)


def test_a_file_the_ledger_no_longer_reads_changing_during_the_build_does_not_stop_the_publish(
    root: Path, cache: Path
) -> None:
    """@regression-guard (it held on 5893da6f). BL-0212 V3: the re-check before the swap observes the stamped set
    (what the load read), not the hint: a file the hint names that the ledger dropped may change during the build, and
    the generation is still published."""
    hint = hint_of(root)  # names inc.bean
    root.write_bytes(b'option "operating_currency" "USD"\n2026-01-01 open Assets:Cash\n')  # a save dropped the include
    inc = root.parent / "inc.bean"
    a = go(rebuild.Ports(store=EditingStore(lambda: inc.write_bytes(INC + b"; edited\n"))), hint, FakeJob())
    assert a.outcome == "loaded"
    assert isinstance(a.published, pb.Published)
    assert current_in(mirror(cache)) == a.published.gen.name


def test_an_open_journal_beside_a_fresh_generation_is_paused_not_fresh(root: Path, cache: Path) -> None:
    """engine-jobs §7: "Before returning a result ... the job checks that this workspace has no `.open` journal", a
    fresh answer included (S0088)."""
    assert go(rebuild.Ports(), hint_of(root), FakeJob()).outcome == "loaded"
    journal = cache.parent / "app" / "local" / KEY / "journal"
    journal.mkdir(parents=True)
    (journal / "s1-j1.open").write_bytes(b"{}")
    a = go(rebuild.Ports(), hint_of(root), FakeJob())
    assert a.outcome == "paused"
    assert a.published is None


def test_a_glob_the_hint_names_that_matches_nothing_and_the_stamp_lacks_is_not_fresh(root: Path, cache: Path) -> None:
    """BL-0212 V1, its glob half (S0088 mutant `within-ignores-globs`): the pattern matches nothing yet, so only the
    pattern itself tells the stamp lacks it; the rebuild loads and the new stamp names it, so a file appearing under
    it later makes the generation not fresh."""
    hint = hint_of(root)  # no glob
    (root.parent / "extra").mkdir()
    root.write_bytes(MAIN + b'include "extra/*.bean"\n')  # an outside edit before the queued rebuild
    assert go(rebuild.Ports(), hint, FakeJob()).outcome == "loaded"  # its stamp lacks the pattern
    b = go(rebuild.Ports(), hint_of(root), FakeJob())  # a hint that names the pattern (still matching nothing)
    assert b.outcome == "loaded"
    got = pb.read_published(for_this_os(), str(cache), KEY, SqliteStore())
    assert got is not None
    stamped = decode(got.meta.fingerprint.encode("ascii"))
    assert any(g.endswith("extra/*.bean") for g, _ in stamped.globs)


# -- S0088 round 1: `document` files are stamped whatever their path (red team F2) ------------------------------------


def _document_ledger(root: Path, doc: str) -> None:
    root.write_bytes(
        b'option "operating_currency" "USD"\noption "documents" "docs"\n2026-01-01 open Assets:Cash\n'
        + f'2026-01-02 document Assets:Cash "{escaped(doc)}"\n'.encode()
    )


@pytest.mark.parametrize("case", ["dotdot", "unlistable"])
def test_a_document_file_the_roots_listing_does_not_name_stays_in_the_stamp(root: Path, cache: Path, case: str) -> None:
    """S0088 round 1, red team F2 (r2, r2b): a `document` path under a documents root by its string but not named by
    the root's listing (a `..` in it; a file in a folder that can be entered but not listed) was dropped from the stamp,
    so deleting the file left the generation fresh. It is stamped now, and its deletion makes the generation stale."""
    docs = root.parent / "docs"
    docs.mkdir()
    if case == "dotdot":
        target = root.parent / "receipt.pdf"
        doc = f"{docs}/../receipt.pdf"
    else:
        (docs / "priv").mkdir()
        target = docs / "priv" / "receipt.pdf"
        doc = "docs/priv/receipt.pdf"
    target.write_bytes(b"%PDF-1.4\n")
    _document_ledger(root, doc)
    if case == "unlistable":
        (docs / "priv").chmod(0o311)
    try:
        plan = hint_of(root)
        assert go(rebuild.Ports(), plan, FakeJob()).outcome == "loaded"
        got = pb.read_published(for_this_os(), str(cache), KEY, SqliteStore())
        assert got is not None
        if case == "unlistable":
            (docs / "priv").chmod(0o711)
        target.unlink()
        if case == "unlistable":
            (docs / "priv").chmod(0o311)
        assert not pb.fresh_on_disk(
            got.meta, lambda fp: observe(fp.ledger_set), lambda r: pb.same_ledger(for_this_os(), r, str(root))
        )
        assert go(rebuild.Ports(), plan, FakeJob()).outcome == "loaded"
    finally:
        if case == "unlistable":
            (docs / "priv").chmod(0o700)


def test_a_document_file_outside_its_roots_by_a_dotdot_is_moved_with_it(root: Path) -> None:
    """S0088 round 1 (mutant `under-not-normalized`): a `document` path that starts with a documents root's string
    but leaves it by `..` is outside the root's listing, so a load that used it while the set did not name it is moved
    with it in the set (its bytes were not observed before the load)."""
    docs = root.parent / "docs"
    docs.mkdir()
    receipt = root.parent / "receipt.pdf"
    receipt.write_bytes(b"%PDF-1.4\n")
    root.write_bytes(MAIN + b'option "documents" "docs"\n')
    hint = hint_of(root)
    root.write_bytes(
        MAIN
        + b'option "documents" "docs"\n'
        + f'2026-01-03 document Assets:Cash "{escaped(docs)}/../receipt.pdf"\n'.encode()
    )
    a = go(rebuild.Ports(), hint, FakeJob())
    assert a.outcome == "moved"
    assert f"{docs}/../receipt.pdf" in dict(a.fingerprint.document_files)


def test_a_document_file_under_its_root_added_after_the_plan_and_deleted_during_the_load_is_moved(
    root: Path, cache: Path
) -> None:
    """BL-0217 (S0088 final round, red team r2 F1; its repro `a3_late_stamp.py`): an outside edit adds a `document`
    directive after the plan, its file under the documents root in a folder that can be entered but not listed. The
    hint never observed it; `_wider` skipped it because its path starts with the root's (`_under`), so the load's use
    of it was not a moved disk, and the stamp observed it only after the load, when it was already deleted: the
    generation was published with rows lacking Beancount's "File does not exist" error and stayed fresh. Every
    `document` file the load used and the hint lacks is now counted by itself: the try is `moved`, nothing published."""
    docs = root.parent / "docs"
    (docs / "priv").mkdir(parents=True)
    doc = docs / "priv" / "r.pdf"
    doc.write_bytes(b"x")
    (docs / "priv").chmod(0o311)
    try:
        base = MAIN + b'option "documents" "docs"\n'
        root.write_bytes(base)
        hint = hint_of(root)  # the save's plan
        root.write_bytes(
            base + f'2026-01-02 document Assets:Cash "{escaped(doc)}"\n'.encode()
        )  # outside edit, before the rebuild
        a = go(with_load(doc.unlink), hint, FakeJob())
        assert a.outcome == "moved", a
        if sys.platform == "win32":
            # Windows has no folder that can be entered but not listed (`chmod` sets only the read-only attribute;
            # the 2026-11-19 run 6): the root's listing names the file, so the hint observed it there, and its
            # deletion moved the listing, which the set to try next holds without it.
            assert dict(a.fingerprint.documents)[str(docs)] == ()
        else:
            assert str(doc) in dict(a.fingerprint.document_files)
        assert generations(cache) == []
    finally:
        (docs / "priv").chmod(0o700)


def test_a_document_file_outside_every_root_added_after_the_plan_and_deleted_during_the_load_is_moved(
    root: Path, cache: Path
) -> None:
    """@regression-guard (the rule held on the base). BL-0217's rule on every OS (S0133 verifier Q1: Windows has no
    unlistable folder, so the test above checks the root's listing there): a `document` file the load used and the
    hint lacks is counted by itself, here one outside every documents root, added after the plan and deleted during
    the load: `moved`, recorded, nothing published."""
    (root.parent / "docs").mkdir()
    (root.parent / "elsewhere").mkdir()
    doc = root.parent / "elsewhere" / "r.pdf"
    doc.write_bytes(b"x")
    base = MAIN + b'option "documents" "docs"\n'
    root.write_bytes(base)
    hint = hint_of(root)  # the save's plan
    root.write_bytes(base + f'2026-01-02 document Assets:Cash "{escaped(doc)}"\n'.encode())  # outside edit
    a = go(with_load(doc.unlink), hint, FakeJob())
    assert a.outcome == "moved", a
    assert dict(a.fingerprint.document_files)[str(doc)] is False  # observed after the load: gone
    assert generations(cache) == []


# -- a ledger Beancount's own load fails on, and numbers it rounds (BL-0123, S0098) ----------------------------------


def test_a_ledger_beancount_cannot_load_is_refused_naming_its_line_and_nothing_is_published(
    root: Path, cache: Path
) -> None:
    hint = hint_of(root)
    (root.parent / "inc.bean").write_bytes(
        INC + b'2026-01-03 * "Coins"\n  Assets:Cash  12345678901.123456789012345678 ETH\n  Expenses:Food\n'
    )
    a = go(rebuild.Ports(), hint, FakeJob())
    assert (a.outcome, a.refusal, a.refused, a.line) == ("refused", "number-failed", str(root.parent / "inc.bean"), 5)
    assert a.published is None
    assert generations(cache) == []


def test_a_ledger_fixed_while_beancount_failed_on_it_is_moved_not_refused(root: Path, cache: Path) -> None:
    """S0098 round 1, data-safety F2: the set is observed again before a refusal is answered."""
    inc = root.parent / "inc.bean"
    inc.write_bytes(INC + b'2026-01-03 * "Coins"\n  Assets:Cash  12345678901.123456789012345678 ETH\n  Expenses:Food\n')
    hint = observe(LedgerSet(str(root), (str(root), str(inc)), (), (), ()))

    def load(r: str, parsed: list[str], keys: object) -> port.ParseResult:
        try:
            return port.real_load(r, parsed)
        finally:
            inc.write_bytes(INC)  # the outside editor's fix lands while Beancount was failing on the old text

    a = go(rebuild.Ports(load=load), hint, FakeJob())
    assert a.outcome == "moved"
    assert a.fingerprint.files == observe(hint.ledger_set).files
    assert a.fingerprint == observe(a.fingerprint.ledger_set)
    assert generations(cache) == []


@pytest.mark.parametrize("act", ["delete", "unreadable"])
def test_a_file_gone_or_unreadable_right_after_the_load_is_a_moved_disk(root: Path, cache: Path, act: str) -> None:
    """S0098 round 1, verifier F3 / data-safety F1: the warnings read the parsed files again; a file gone or unreadable
    by then is a moved disk, never an exception (whose traceback would also name the path in the engine's log)."""
    if sys.platform == "win32" and act == "unreadable":
        raise pytest.skip.Exception(NO_UID)  # `chmod(0)` only sets the read-only attribute there
    inc = root.parent / "inc.bean"
    try:
        a = go(with_load(inc.unlink if act == "delete" else lambda: inc.chmod(0)), hint_of(root), FakeJob())
    finally:
        if inc.exists():
            inc.chmod(0o600)
    assert a.outcome == "moved"
    assert generations(cache) == []


def test_a_disk_error_in_the_rebuilds_load_is_raised_as_before(root: Path) -> None:
    def load(r: str, parsed: list[str], keys: object) -> port.ParseResult:
        del parsed
        raise PermissionError(13, "denied", r)

    with pytest.raises(PermissionError):
        go(rebuild.Ports(load=load), hint_of(root), FakeJob())


def test_the_rebuild_publishes_the_warnings_of_numbers_beancount_rounded(root: Path, cache: Path) -> None:
    """The warnings are rows of `ledger_errors` but not errors: the count is Beancount's, as bean-check's."""
    long = b"12345678901.123456789012345678"
    (root.parent / "inc.bean").write_bytes(
        INC + b'2026-01-03 * "Coins"\n  Assets:Cash  ' + long + b" ETH\n  Expenses:Food  -" + long + b" ETH\n"
    )
    a = go(rebuild.Ports(), hint_of(root), FakeJob())
    _, real_errors, _ = port.real_load(str(root))
    assert (a.outcome, a.errors) == ("loaded", len(real_errors))
    assert isinstance(a.published, pb.Published)
    con = sqlite3.connect(f"file:{mirror(cache) / a.published.gen.name}?mode=ro", uri=True)
    got = con.execute("SELECT source_file, line_number FROM ledger_errors WHERE message LIKE 'Number longer%'")
    assert list(got) == [(str(root.parent / "inc.bean"), 6), (str(root.parent / "inc.bean"), 7)]


# -- round 2: what the real load parsed (S0098 round 2, verifier F1, F2) ---------------------------------------------

WATCH = (
    "import os\n__plugins__ = ['p']\n"
    "def p(entries, options):\n"
    "    options['include'].append(os.path.join(os.path.dirname(options['filename']), '{name}'))\n"
    "    return entries, []\n"
)


def watching(root: Path, extra: str) -> None:
    """A plugin that adds a path to `options["include"]` (as plugins do, so Fava reloads when their data file
    changes); bean-check ignores one that is missing."""
    mod = "watch_" + root.parent.parent.name.replace("-", "_")
    (root.parent / f"{mod}.py").write_text(WATCH.replace("{name}", extra))
    root.write_bytes(f'option "insert_pythonpath" "TRUE"\nplugin "{mod}"\n'.encode() + MAIN)


def tries(root: Path) -> list[str]:
    """The rebuild as the sidecar tries it: each `moved` answer's fingerprint is the next hint, at most 3 tries."""
    hint, out = hint_of(root), list[str]()
    for _ in range(3):
        a = go(rebuild.Ports(), hint, FakeJob())
        out.append(a.outcome)
        if a.outcome != "moved":
            break
        hint = a.fingerprint
    return out


@pytest.mark.parametrize("extra", ["prices-not-yet-downloaded.csv", ""])
def test_a_path_a_plugin_adds_is_never_read_as_ledger_text(root: Path, extra: str) -> None:
    """A missing file or a folder (`""`: the ledger's own) a plugin names is no file the load parsed: the rebuild
    loads, as the base did, instead of answering `moved` forever."""
    watching(root, extra)
    port.real_load(str(root))  # bean-check: loads
    assert tries(root)[-1] == "loaded"


def test_a_data_file_a_plugin_adds_gives_no_warning(root: Path, cache: Path) -> None:
    """A regular file a plugin names is read by the plugin, not parsed as ledger text: a long digit run in it is no
    written number, for the rebuild as for the open (whose warnings see only the files it parsed)."""
    watching(root, "rates.csv")
    (root.parent / "rates.csv").write_text("date,rate\n2026-01-01,12345678901.123456789012345678\n")
    a = go(rebuild.Ports(), hint_of(root), FakeJob())
    assert a.outcome == "moved"  # the load used a file outside the set (the plugin's): tried again with it
    a = go(rebuild.Ports(), a.fingerprint, FakeJob())
    assert a.outcome == "loaded"
    assert isinstance(a.published, pb.Published)
    con = sqlite3.connect(f"file:{mirror(cache) / a.published.gen.name}?mode=ro", uri=True)
    assert list(con.execute("SELECT count(*) FROM ledger_errors WHERE message LIKE 'Number longer%'")) == [(0,)]
    loaded = overlay.load(str(root), {}, DesktopPolicy())
    assert isinstance(loaded, overlay.Loaded)
    assert loaded.warnings == []


def test_a_new_included_file_fixed_while_beancount_failed_on_it_is_moved_not_refused(root: Path) -> None:
    """The second look covers what the failed load parsed outside the set (verifier F2)."""
    hint = hint_of(root)
    new = root.parent / "new.bean"
    new.write_bytes(b'2026-01-03 * "Coins"\n  Assets:Cash  12345678901.123456789012345678 ETH\n  Expenses:Food\n')
    inc = root.parent / "inc.bean"
    inc.write_bytes(INC + b'include "new.bean"\n')

    def load(r: str, parsed: list[str], keys: object) -> port.ParseResult:
        try:
            return port.real_load(r, parsed)
        finally:
            new.write_bytes(b"")  # the outside editor's fix lands while Beancount was failing on the old text

    a = go(rebuild.Ports(load=load), hint, FakeJob())
    assert a.outcome == "moved", (a.outcome, a.refusal)
    assert str(new) in dict(a.fingerprint.files)


def test_the_real_load_reports_the_files_it_parsed(root: Path) -> None:
    parsed: list[str] = []
    port.real_load(str(root), parsed)
    assert parsed == [str(root), str(root.parent / "inc.bean")]


# -- S0211 (BL-0240 F1 and its test gap): the include closure, never a plugin's own load -------------------------------

LONG = "12345678901.123456789012345678"  # 29 significant digits: a written number Beancount rounds (a warning)
NESTED = (
    "import datetime, os\nfrom beancount import loader\nfrom beancount.core import data\n__plugins__ = ['p']\n"
    "def p(entries, options):\n"
    "    loader.load_file(os.path.join(os.path.dirname(options['filename']), 'other.bean'))\n"
    "    if {bad}:  # an entry Beancount's own checks cannot read: its load raises after this plugin\n"
    "        meta = data.new_metadata('<plugin>', 0)\n"
    "        doc = data.Document(meta, datetime.date(2026, 1, 2), 'Assets:Cash', 42, frozenset(), frozenset())\n"
    "        entries = entries + [doc]\n"
    "    return entries, []\n"
)


def loading_another(root: Path, *, bad: bool = False) -> Path:
    """A plugin that loads `other.bean` with Beancount's own `loader.load_file` (a ledger the root never includes,
    with a long number in it), and, when `bad`, adds an entry Beancount's checks raise on; `inc.bean` (included) has a
    long number too. Returns `other.bean`."""
    mod = "nested_" + root.parent.parent.name.replace("-", "_") + ("_bad" if bad else "")  # one module per code
    (root.parent / f"{mod}.py").write_text(NESTED.replace("{bad}", str(bad)))
    # S0247: Python's import system caches a folder's listing until the folder's time changes; on Windows that time
    # can stay the same within one clock tick (about 15 ms), so a second module written there right after a load had
    # imported the first was not found and Beancount told the plugin as an import error instead of raising
    importlib.invalidate_caches()
    other = root.parent / "other.bean"
    other.write_text(f"2026-01-01 price ETH {LONG} USD\n")
    (root.parent / "inc.bean").write_bytes(INC + f"2026-01-03 price ETH {LONG} USD\n".encode())
    root.write_bytes(f'option "insert_pythonpath" "TRUE"\nplugin "{mod}"\n'.encode() + MAIN)
    return other


def test_a_ledger_a_plugin_loads_gives_no_warning_and_the_open_agrees(root: Path, cache: Path) -> None:
    """BL-0240 F1: the rebuild's warnings read the ledger's include closure, as the open's read the files it parsed;
    a ledger a plugin loads by itself is no file of the ledger, so its long number is not warned (the open never
    did)."""
    loading_another(root)
    a = go(rebuild.Ports(), hint_of(root), FakeJob())
    assert a.outcome == "loaded"  # the set never observes the plugin's own ledger: no extra try
    assert isinstance(a.published, pb.Published)
    con = sqlite3.connect(f"file:{mirror(cache) / a.published.gen.name}?mode=ro", uri=True)
    query = "SELECT source_file, line_number, message FROM ledger_errors WHERE message LIKE 'Number longer%'"
    got = list(con.execute(query))
    assert [(f, n) for f, n, _ in got] == [(str(root.parent / "inc.bean"), 5)]
    opened = overlay.load(str(root), {}, DesktopPolicy())
    assert isinstance(opened, overlay.Loaded)
    assert [(w.source["filename"], w.source["lineno"], w.message) for w in opened.warnings] == got


def test_the_real_load_reports_its_include_closure_not_a_plugins_own_load(root: Path) -> None:
    loading_another(root)
    parsed: list[str] = []
    port.real_load(str(root), parsed)
    assert parsed == [str(root), str(root.parent / "inc.bean")]


APPENDS = (
    "import os\nfrom beancount import loader\n__plugins__ = ['p']\n"
    "def p(entries, options):\n"
    "    other = os.path.join(os.path.dirname(options['filename']), 'other.bean')\n"
    "    loader.load_file(other)\n"
    "    options['include'].append(other)  # so Fava reloads when it changes\n"
    "    return entries, []\n"
)


def test_a_plugin_that_appends_its_own_ledger_to_the_include_option_is_still_not_read(root: Path) -> None:
    """S0211 verifier F1: the closure is the include list as the ledger's own parse returned it, not the final
    `options["include"]` (the owner's rejected option (b)), which a plugin may append its own ledger to."""
    loading_another(root)
    mod = "appends_" + root.parent.parent.name.replace("-", "_")
    (root.parent / f"{mod}.py").write_text(APPENDS)
    root.write_bytes(f'option "insert_pythonpath" "TRUE"\nplugin "{mod}"\n'.encode() + MAIN)
    parsed: list[str] = []
    _, _, options = port.real_load(str(root), parsed)
    assert str(root.parent / "other.bean") in options["include"]  # the premise: the plugin named it
    assert parsed == [str(root), str(root.parent / "inc.bean")]


def test_a_load_that_raises_still_reports_every_file_it_parsed(root: Path) -> None:
    """@regression-guard (it held on the base, which never cut the list): the owner's (a), 2026-12-02: a load that
    raises keeps every file it parsed (S0149's cloud cause and S0098's second look read it), the plugin's own too."""
    other = loading_another(root, bad=True)
    parsed: list[str] = []
    with pytest.raises(TypeError):
        port.real_load(str(root), parsed)
    assert parsed == [str(root), str(root.parent / "inc.bean"), str(other)]


def test_the_loaders_parse_is_restored_after_every_load(root: Path) -> None:
    """@regression-guard (the base swapped only `parse_file` and restored it): Beancount's loader functions are its
    own again after a load that returns and after one that raises, and a plugin's own `loader.load_file` inside the
    load returns its own result."""

    def swapped() -> tuple[object, object]:
        return (loader_module._parse_recursive, parser_module.parse_file)  # pyright: ignore[reportPrivateUsage]

    real = swapped()
    loading_another(root)
    port.real_load(str(root), [])
    assert swapped() == real
    loading_another(root, bad=True)
    with pytest.raises(TypeError):
        port.real_load(str(root), [])
    assert swapped() == real


def refused_hint(root: Path) -> Fingerprint:
    """What the open's load read of a ledger Beancount fails on (its refusal's fingerprint, plugin code included)."""
    with fresh_engine():
        out = overlay.load(str(root), {}, DesktopPolicy())
    assert isinstance(out, overlay.LoadRefused), out
    assert out.read is not None
    return out.read


def tries_from(hint: Fingerprint) -> list[str]:
    """`tries`, from a given hint."""
    out = list[str]()
    for _ in range(3):
        a = go(rebuild.Ports(), hint, FakeJob())
        out.append(a.outcome)
        if a.outcome != "moved":
            break
        hint = a.fingerprint
    return out


CRASH = '2026-01-04 * "Coins"\n  Assets:Cash  12345678901.123456789012345678 ETH\n  Expenses:Food\n'
"""A transaction Beancount's load raises on (its fill cannot be quantized in 28 digits)."""


@pytest.mark.parametrize("shape", ["several files", "a glob"])
def test_an_unchanged_refusal_on_a_ledger_of_several_files_or_a_glob_is_refused_not_moved(
    root: Path, shape: str
) -> None:
    """@regression-guard (BL-0240's test gap: S0098 round 3's attack showed it holds): the second look widens only by a
    file outside the set; every file of an unchanged ledger is in it, by a plain include or a glob, so the first try is
    refused, not moved."""
    sub = root.parent / "years"
    sub.mkdir()
    (sub / "2025.bean").write_text('2025-06-01 * "Old"\n  Expenses:Food  1 USD\n  Assets:Cash\n')
    (sub / "2026.bean").write_text(CRASH)
    includes = (
        'include "years/*.bean"\n' if shape == "a glob" else 'include "years/2025.bean"\ninclude "years/2026.bean"\n'
    )
    root.write_bytes(MAIN + includes.encode())
    assert tries_from(refused_hint(root)) == ["refused"]


def test_a_refusal_after_a_plugins_own_load_takes_one_moved_try_then_is_refused(root: Path) -> None:
    """@regression-guard (the stated limit, engine-jobs §6.7; owner's (a), 2026-12-02): a load that raises keeps every
    file it parsed, a plugin's own ledger too, so the second look widens by it once; the next try is refused."""
    loading_another(root, bad=True)
    assert tries_from(refused_hint(root)) == ["moved", "refused"]


# -- the plugin code the load imports (S0099, BL-0124) ----------------------------------------------------------------

PLUGIN = '__plugins__ = ["keep"]\n\n\ndef keep(entries, options_map):\n    return entries, []\n'


def with_plugin(root: Path, name: str) -> Path:
    root.write_bytes(b'option "insert_pythonpath" "TRUE"\nplugin "' + name.encode() + b'"\n' + MAIN)
    src = root.parent / f"{name}.py"
    src.write_text(PLUGIN)
    return src


def test_a_plugin_edited_during_the_load_is_moved_and_nothing_is_published(root: Path, cache: Path) -> None:
    name = "ft_s0099_rebuild_edit"
    try:
        src = with_plugin(root, name)
        hint = hint_of(root)
        sys.modules.pop(name, None)
        a = go(with_load(lambda: src.write_text(PLUGIN + "# edited\n")), hint, FakeJob())
        assert a.outcome == "moved"
        assert not mirror(cache).exists() or generations(cache) == []
        assert observe(a.fingerprint.ledger_set) == a.fingerprint  # the next try starts from the disk as it is
    finally:
        sys.modules.pop(name, None)


def test_the_stamp_names_the_plugin_code_the_load_imported(root: Path) -> None:
    """publish.md §8: a generation is fresh only while the code its load ran is on disk."""
    name = "ft_s0099_rebuild_stamp"
    try:
        src = with_plugin(root, name)
        hint = hint_of(root)
        sys.modules.pop(name, None)
        a = go(rebuild.Ports(), hint, FakeJob())
        assert a.outcome == "loaded", a
        assert any(k[0] == name for k, _ in a.fingerprint.modules)
        assert observe(a.fingerprint.ledger_set) == a.fingerprint
        src.write_text(PLUGIN + "# edited\n")
        assert observe(a.fingerprint.ledger_set) != a.fingerprint
    finally:
        sys.modules.pop(name, None)


def test_a_load_that_imported_code_the_hint_does_not_name_is_moved_then_loaded(root: Path) -> None:
    """Like a file outside the set (S0070): the hint never observed that code before the load, so a change during the
    load could go unseen; the set widened by it is tried again, and then loads."""
    name = "ft_s0099_rebuild_wider"
    try:
        with_plugin(root, name)
        full = hint_of(root)
        hint = Fingerprint(full.root, full.files, full.globs, full.documents, full.document_files)
        sys.modules.pop(name, None)
        a = go(rebuild.Ports(), hint, FakeJob())
        assert a.outcome == "moved"
        assert any(k[0] == name for k, _ in a.fingerprint.modules)
        sys.modules.pop(name, None)
        assert go(rebuild.Ports(), a.fingerprint, FakeJob()).outcome == "loaded"
    finally:
        sys.modules.pop(name, None)


def test_a_refusal_after_the_plugin_was_fixed_is_moved_not_refused(root: Path) -> None:
    """S0098's rule "only an unchanged set is refused" covers the plugin's code: a plugin that raised at import and
    was fixed during the load is a moved disk."""
    name = "ft_s0099_rebuild_fixed"
    try:
        src = with_plugin(root, name)
        src.write_text("raise RuntimeError('broken')\n")
        hint = hint_of_refused(root)
        sys.modules.pop(name, None)
        a = go(with_load_failing(lambda: src.write_text(PLUGIN)), hint, FakeJob())
        assert a.outcome == "moved", a
    finally:
        sys.modules.pop(name, None)


def test_a_refusal_whose_plugin_code_the_hint_never_observed_is_moved(root: Path) -> None:
    """The failed load imported code the set does not name, so a change to it during the load could not be seen: the
    set widened by it is tried again (as for a file it parsed outside the set, S0098 round 2)."""
    name = "ft_s0099_rebuild_unseen"
    try:
        src = with_plugin(root, name)
        src.write_text("raise RuntimeError('broken')\n")
        full = hint_of_refused(root)
        hint = Fingerprint(full.root, full.files, full.globs, full.documents, full.document_files)
        sys.modules.pop(name, None)
        a = go(rebuild.Ports(), hint, FakeJob())
        assert a.outcome == "moved", a
        assert any(k[0] == name for k, _ in a.fingerprint.modules)
    finally:
        sys.modules.pop(name, None)


def test_plugin_code_changed_and_changed_back_around_the_load_is_moved(root: Path) -> None:
    """S0099 r1 (red team F5): the observations before and after the load agree, but the load imported other code
    (its own record, hashed as it imported, says so): the result is not the disk's."""
    name = "ft_s0099_rebuild_flip"
    try:
        src = with_plugin(root, name)
        hint = hint_of(root)
        sys.modules.pop(name, None)

        def load(r: str, parsed: list[str], keys: object) -> port.ParseResult:
            src.write_text(PLUGIN + "# other code\n")
            try:
                return port.real_load(r, parsed)
            finally:
                src.write_text(PLUGIN)

        a = go(rebuild.Ports(load=load), hint, FakeJob())
        assert a.outcome == "moved", a
    finally:
        sys.modules.pop(name, None)


def test_a_refusal_by_plugin_code_changed_and_changed_back_around_the_load_is_moved(root: Path) -> None:
    """S0099 r2 (verifier T1): the load ran a broken plugin that is no longer on disk (changed back before the
    observation after it); refusing would show a failure of code nobody has (S0098: only an unchanged set is
    refused)."""
    name = "ft_s0099_rebuild_refused_flip"
    try:
        src = with_plugin(root, name)
        hint = hint_of(root)
        sys.modules.pop(name, None)

        def load(r: str, parsed: list[str], keys: object) -> port.ParseResult:
            src.write_text("raise RuntimeError('broken')\n")
            try:
                return port.real_load(r, parsed)
            finally:
                src.write_text(PLUGIN)

        a = go(rebuild.Ports(load=load), hint, FakeJob())
        assert a.outcome == "moved", a
    finally:
        sys.modules.pop(name, None)


def hint_of_refused(root: Path) -> Fingerprint:
    with fresh_engine():  # as `hint_of`
        out = overlay.load(str(root), {}, DesktopPolicy())
    assert isinstance(out, overlay.LoadRefused), out
    assert out.read is not None
    return out.read


def with_load_failing(after: Callable[[], object]) -> rebuild.Ports:
    """The real load, which raises; an outside program's act right after it."""

    def load(r: str, parsed: list[str], keys: object) -> port.ParseResult:
        try:
            return port.real_load(r, parsed)
        finally:
            after()

    return rebuild.Ports(load=load)


def test_S0102_r1_an_include_its_observation_found_to_be_a_fifo_is_never_loaded(root: Path) -> None:
    """Round 1, red team F5: the rebuild's own observation before its load sees an include swapped for a FIFO as no
    regular file; Beancount's real load would open it with a blocking `open` and wait for ever. It raises at once, as
    a load that cannot read a file does (BL-0249 keeps a FIFO swapped in after this observation)."""
    if sys.platform == "win32":
        raise pytest.skip.Exception(NO_FIFO)
    hint = hint_of(root)
    inc = root.parent / "inc.bean"
    inc.unlink()
    os.mkfifo(inc)
    with pytest.raises(OSError, match="not a regular file"):
        go(rebuild.Ports(), hint, FakeJob())


def test_the_rebuilds_mirror_carries_the_parse_keys(root: Path, cache: Path) -> None:
    """S0234 round 1 (verifier F1): the mirror the rebuild after a save publishes carries each transaction's key
    digest, the same the open's load gives (`design/specs/mirror/README.md` "Transaction columns")."""
    a = go(rebuild.Ports(), hint_of(root), FakeJob())
    assert isinstance(a.published, pb.Published)
    con = sqlite3.connect(f"file:{mirror(cache) / a.published.gen.name}?mode=ro", uri=True)
    got = [r[0] for r in con.execute("SELECT DISTINCT transaction_key_digest FROM m_postings")]
    con.close()
    loaded = overlay.load(str(root), {}, DesktopPolicy())
    assert isinstance(loaded, overlay.Loaded)
    txns = [k for (kind, _), k in loaded.keys.items() if kind is port.Transaction]  # S0322: other kinds keyed too
    assert got == [None if k is None else k.digest for k in txns]
    assert got[0] is not None
    assert len(got[0]) == 64
