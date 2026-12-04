"""The open job, inside the engine (`design/specs/engine-jobs.md` §2's `open`, §7; `design/specs/mirror/publish.md`
§4, §8; ADR-0015, ADR-0064 decision 9, ADR-0012 F-6, ADR-0059; S0088, BL-0152).

When a workspace opens (the switch and the boot, BL-0154), its mirror must describe the disk before any save is
offered: the save's gate refuses `mirror_stale` while no fresh generation is published (publish.md §7). The open is
the job that publishes it. It reads the ledger and writes only the workspace's mirror folder in the app's cache
(owner, 2026-11-08, "Only its own mirror": never the ledger, the journals, `.finzytrack/` or another key's folder).

`run(ports, root, job, target)` (it runs the ledger's plugins, so the sidecar retires its engine after it):
0. the mirror folder and its cleanup (publish.md §4 step 1), first in every try, whatever follows; a folder of its
   path on a network share is refused there, before any effect (`refused`, `cache-on-share`, the folder named;
   publish.md §2, S0134);
1. this workspace's `.open` journal (one, or a journal folder that cannot be listed: `paused`; §7, ADR-0012 F-6: no
   result is returned over an unfinished save, and nothing is loaded);
2. a published generation that an open published (its `meta.published_by`) and that is still fresh (§8: this
   ledger's, its own set unchanged on disk, this engine build and DDL, today) ends the job: `fresh`, nothing loaded
   or built. A generation the rebuild after a save published is never taken: its stamp is what Beancount's loader
   read, which can lack an `include` an outside edit added before that rebuild (publish.md §11), so after any save the
   next open loads once (owner, 2026-11-08, "Open reloads after saves");
3. the overlay load of `root` (`overlay.load`, nothing in its overlay: Beancount's own result, its errors included,
   and the fingerprint of exactly the bytes it parsed, its `include` patterns, absent paths, documents roots and
   `document` files included); an encrypted file is refused (`refused`, the file named; ADR-0059: never decrypted);
4. its publish (publish.md §4 steps 2 to 8, `mirror.publish.publish`), stamped with that fingerprint, with the
   re-check just before the swap: the stamped set observed again (a change: `moved`, nothing published; the sidecar
   runs the job again in a fresh engine, at most 3 tries in a row, then `LEDGER_CHANGING`) and the `.open` journal
   looked for again (`paused`).

The answer carries counts, the generation's number and `ledger_version`, and for a refusal the file's path (the
sidecar never logs it, INV-23). A `loaded` or `fresh` answer also carries `drives` (S0212, BL-0166; engine-jobs
§6.8, §11): the kinds of drive without the swap that the folders a save can write in are on, which are the parent
folders of the ledger set's files (`drives_of`; documents roots are left out, no save writes there). It only asks
(INV-30), and a folder that cannot be asked is skipped: the notice never fails the open, and the save asks its own
write mode before any write. Unlike the rebuild, the open needs no hint: the overlay load finds the ledger set
itself, so its stamp names every pattern the ledger includes (the rebuild's limit "the stamp's globs" does not apply
to a generation an open published).
Any port operation may raise `OSError`, and a policy refusal other than an encrypted file cannot happen under the
desktop policy: the server answers both `engine.internal`.
"""

from __future__ import annotations

import gc
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Final, Literal, Protocol

from ledger_engine.fs.pathmodel import host
from ledger_engine.fs.port import CloudUnavailable, FileSystem
from ledger_engine.fs.this_os import for_this_os
from ledger_engine.ledger import fingerprint as _fingerprint
from ledger_engine.ledger import overlay, publishing
from ledger_engine.ledger.core.ledger_set import Fingerprint, LedgerSet, decode
from ledger_engine.ledger.handles import DriveKind, drive_kind
from ledger_engine.ledger.policy import DESKTOP
from ledger_engine.mirror import publish as pb
from ledger_engine.mirror.store import SqliteStore
from ledger_engine.tla import tla_action

type Phase = Literal["reading"]
PHASE: Final[Phase] = "reading"
type Outcome = Literal["loaded", "moved", "fresh", "paused", "refused"]
type Refusal = Literal["encrypted", "number-failed", "beancount-failed", "cache-on-share", "cloud-unavailable"]

Target = publishing.Target


class Job(Protocol):
    def progress(self, phase: Phase) -> None: ...


def _overlay_load(root: str) -> overlay.LoadResult:
    """Beancount's full load of the disk (the overlay load, nothing in its overlay), the garbage collector paused while
    it runs (ADR-0008 amendment)."""
    collecting = gc.isenabled()
    gc.disable()
    try:
        return overlay.load(root, {}, DESKTOP)
    finally:
        if collecting:
            gc.enable()


def _observe(ledger_set: LedgerSet) -> Fingerprint:
    return _fingerprint.observe(ledger_set)


@dataclass(frozen=True, slots=True)
class Ports:
    """The open's effects: the overlay load of a root, the observation of a ledger set, and the publish's: the
    file-system port, the mirror's store and the name's random tag."""

    load: Callable[[str], overlay.LoadResult] = _overlay_load
    observe: Callable[[LedgerSet], Fingerprint] = _observe
    fs: FileSystem = field(default_factory=for_this_os)
    store: pb.Store = field(default_factory=SqliteStore)
    tag: Callable[[], str] = pb.new_tag


@dataclass(frozen=True, slots=True)
class Answer:
    """`loaded` (Beancount's result for the disk the load parsed; `published` says what became of it), `moved` (the
    disk changed before the swap: nothing published), `fresh` (the published generation already describes the disk:
    nothing loaded; `published` is it), `paused` (an unfinished save's `.open` journal: nothing published) or
    `refused` (nothing loaded: `refusal` says why, `refused` names the file and `line` the line when known: an
    encrypted file, ADR-0059; or Beancount's own load raised on the ledger, `number-failed` or `beancount-failed`,
    `ledger.load_failure`). `entries` and `errors`: the load's counts (`loaded` only; `errors` counts Beancount's
    errors, as bean-check reports them; the warnings on numbers it rounded are rows of `ledger_errors` but not
    errors: S0098 round 1, finance F6). `cleaned`: what the cleanup did. `drives` (`loaded` and `fresh` only): the
    kinds of drive without the swap the ledger's folders are on, sorted, each once (`drives_of`; S0212)."""

    outcome: Outcome
    entries: int = 0
    errors: int = 0
    published: pb.Published | pb.NotPublished | None = None
    cleaned: pb.Cleaned | None = None
    refused: str | None = None
    refusal: Refusal | None = None
    line: int | None = None
    drives: tuple[DriveKind, ...] = ()


def drives_of(fs: FileSystem, ledger_set: LedgerSet) -> tuple[DriveKind, ...]:
    """The kinds of drive (`best_effort`, `network_share`; never `swap`) of the folders of `ledger_set`'s files, sorted
    and each once, for the open's notice (S0212, BL-0166; engine-jobs §11). One `open_dir` per distinct folder (INV-10);
    asking writes nothing (INV-30). A folder that cannot be asked (`OSError`: gone since the load, a volume that answers
    an error) is skipped."""
    kinds: set[DriveKind] = set()
    for folder in sorted({host().parent_and_name(f)[0] for f in ledger_set.files}):
        try:
            with fs.open_dir(folder) as h:
                kind = drive_kind(h)
        except OSError:
            continue
        if kind is not DriveKind.SWAP:
            kinds.add(kind)
    return tuple(sorted(kinds))


def _named(e: CloudUnavailable, root: str) -> str:
    """The file a `CloudUnavailable` names (`fingerprint.chunks` names every file it reads), else the root."""
    return e.filename if isinstance(e.filename, str) else root


@tla_action("StartPublish", "P_Obs", "P_Read", model="mirror-publish")
def run(ports: Ports, root: str, job: Job, target: Target) -> Answer:
    """The module's docstring: reads the ledger; writes only the workspace's mirror folder in the app's cache."""

    def observe(fp: Fingerprint) -> Fingerprint:
        return ports.observe(fp.ledger_set)

    try:
        folder = pb.open_folder(ports.fs, target.app_cache, target.workspace_key)  # step 0 (§4 step 1)
    except pb.CacheOnShare as e:  # publish.md §2 "On a network share" (S0134): refused before any effect
        return Answer("refused", refused=e.folder, refusal="cache-on-share")
    with folder as d:
        cleaned = pb.clean(d, ports.store, target.now_ns)
        if publishing.unfinished(ports.fs, target):  # step 1 (engine-jobs §7)
            return Answer("paused", cleaned=cleaned)
        cur = publishing.fresh_current(d, ports.store, cleaned, observe, ports.fs, root, target, by="open")  # step 2
        if cur is not None:
            drives = drives_of(ports.fs, decode(cur.meta.fingerprint.encode("ascii")).ledger_set)
            published = pb.Published(cur.gen, cur.meta.ledger_version)
            return Answer("fresh", published=published, cleaned=cleaned, drives=drives)
        job.progress(PHASE)
        try:
            loaded = ports.load(root)  # step 3: Beancount's full load (user code)
        except CloudUnavailable as e:  # S0149 (BL-0283): a cloud-only file Windows could not download, nothing loaded
            return Answer("refused", cleaned=cleaned, refused=_named(e, root), refusal="cloud-unavailable")
        if isinstance(loaded, overlay.LoadRefused):
            if loaded.read is not None and ports.observe(loaded.read.ledger_set) != loaded.read:
                return Answer("moved", cleaned=cleaned)  # the disk changed since Beancount failed on it: try again
            if loaded.reason == "encrypted" or loaded.reason == "number-failed" or loaded.reason == "beancount-failed":
                refusal: Refusal = loaded.reason
                return Answer("refused", cleaned=cleaned, refused=loaded.subject, refusal=refusal, line=loaded.line)
            msg = f"the desktop policy refused a load: {loaded.reason}"
            raise RuntimeError(msg)  # cannot happen under `DESKTOP`; the server answers `engine.internal`
        stamp = loaded.fingerprint  # exactly the bytes the load parsed (the overlay's `Loaded.fingerprint`)
        out = pb.publish(  # step 4
            d,
            cleaned,
            ports.store,
            (loaded.entries, loaded.reported, loaded.options),
            stamp,
            keys=loaded.keys,
            floor=target.floor,
            today=target.today,
            built_at=target.built_at,
            engine_build=target.engine_build,
            recheck=publishing.recheck(ports.fs, ports.observe, stamp, target),
            by="open",
            tag=ports.tag(),
        )
    if isinstance(out, pb.NotPublished) and out.why in ("moved", "paused"):
        return Answer(out.why, cleaned=cleaned)
    drives = drives_of(ports.fs, stamp.ledger_set)
    return Answer("loaded", len(loaded.entries), len(loaded.errors), published=out, cleaned=cleaned, drives=drives)
