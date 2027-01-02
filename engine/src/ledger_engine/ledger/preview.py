"""The preview job, inside the engine (`design/specs/engine-jobs.md` §2's `preview`, §7; ARCHITECTURE.md §9.2 steps 2
and 3; ADR-0008, ADR-0067, ADR-0068 D1; S0116). It writes nothing.

A preview plans a change on the published mirror generation the plan was made on and checks it with the write-safety
contract (`ledger.contract.prepare`), so the save that may follow writes exactly the texts it returns, on the
fingerprint it returns. `run(ports, root, generation, mutator, request, where, job)`:
0. this workspace's `.open` journal (one, or a journal folder that cannot be listed): `paused`, nothing read (§7);
1. **the baseline**: the published generation (`mirror.publish.read_baseline`: its `meta` and its `ledger_errors`).
   It must be the generation the plan was made on (`generation`, its number), complete, built by this engine build
   and DDL, this ledger's (its root's `path_key` is `root`'s), and fresh on disk (its own ledger set observed now
   has its digest). Otherwise `stale`, nothing loaded: the generation's errors are not those of the files the plan
   edits, so the preview's list of new errors would not be true. The sidecar plans again after a rebuild. A
   `not_fresh` answer whose generation has a stamp that decodes and names this `root` carries that stamp as the
   **hint** for the rebuild the sidecar queues (S0118, BL-0255): a stamp names every include pattern the ledger's
   load read, so the rebuild's own stamp names them too (the `rebuild` op refuses a hint of another root). Every other
   `stale` answer carries none (S0118 round 1, red team RT-F1: the root alone would drop the include patterns from
   the next stamp): `unpublished` (no generation, or one whose errors cannot be read), a stamp that cannot be decoded,
   another ledger's, and `other_generation` (the published generation may be fresh, and the sidecar plans again on
   it). With no usable mirror a reopen builds it (engine-jobs §15);
2. **the snapshot**: the bytes of every ledger file the generation's fingerprint names, read now, each with the
   SHA-256 the fingerprint holds (else `moved`: the disk changed since step 1); in the fingerprint's order, the root
   first (the order `route_insert` breaks ties of Fava's `insert-entry` options in);
3. **the plan**: the producer registered for `mutator` (`PRODUCERS`; ADR-0009: every mutator is an edit producer)
   turns `request` into an edit plan and its intended change; an unknown mutator, a producer's refusal or a fault
   in it refuses at step `plan`. Each mutator's slice adds its own (S0235: `txn.add`; S0262: `data.undo`; S0326:
   `account.edit`; S0330: `txn.batch`; S2000: `balance.add`; S1538: `import.commit`, whose
   request comes typed: `Typed`; the contract's tests register a test-only one). A
   producer that names its targets by reference (`Resolving`: `txn.batch`, BL-0059) also gets a `targets.Lookup`
   that reads, on demand, the transactions those references name from this same generation by its name
   (`mirror.publish.read_targets`; None when they cannot be read, which the producer refuses);
4. **prepare** (`contract.prepare`, with the desktop `LoadPolicy`, the generation's balances, which `net_effect`
   subtracts: protocol v3, S0235, and, for a plan that removes or replaces, the booked transactions of those entries'
   key digests, read from the same generation by its name (`mirror.publish.read_booked`; protocol v6, S0268: their
   values before; a read that fails gives no entry list, never a refusal): `Prepared` or `Refused` naming the step;
5. **the re-check** (§7), before answering: the generation still fresh on disk, the plan's fingerprint observed again
   (a change: `moved`; the sidecar runs the job again in a fresh engine), and the `.open` journal again (`paused`);
6. **the candidate read only the generation's files** (S1016, broad review A-20): a prepared plan whose load read a
   ledger file the generation's stamp does not name (publish.md §11 "the stamp's globs": a
   glob an outside edit added before a rebuild whose hint did not name it, then a file under it) is `stale`
   `not_fresh`, never a plan: the generation is not the baseline of the disk the plan's load read, so `net_effect`
   would count that file's postings as the plan's and its errors as new. The hint is the plan's own fingerprint, the
   one set that names the pattern: the rebuild from it loads (`publishing.within`) and its stamp names the pattern.

The load runs the ledger's plugins (one load with plugins per engine process): the sidecar retires the engine after
the job. The answer holds no entry object (INV-10): texts, hashes, the fingerprint, the splices, the new errors, and
the plan's effect as plain values (`core.effect`).
"""

from __future__ import annotations

import gc
import hashlib
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field
from typing import Final, Literal, Protocol

from ledger_engine.fs.port import FileSystem
from ledger_engine.fs.this_os import for_this_os
from ledger_engine.kernel import booked as bk
from ledger_engine.kernel.ledger_set import Content, Fingerprint, LedgerSet, UndecodableError, decode
from ledger_engine.ledger import contract, overlay, publishing
from ledger_engine.ledger import fingerprint as _fingerprint
from ledger_engine.ledger.core import (
    account_edit,
    balance_add,
    balance_edit,
    effect,
    entry_keys,
    import_commit,
    txn_add,
    txn_batch,
    undo,
)
from ledger_engine.ledger.core import semantic_diff as sd
from ledger_engine.ledger.core import source_edit as se
from ledger_engine.ledger.policy import DESKTOP, LoadPolicy
from ledger_engine.mirror import publish as pb
from ledger_engine.mirror.core import schema
from ledger_engine.mirror.store import SqliteStore

type Phase = Literal["checking_change"]
PHASE: Final[Phase] = "checking_change"
type Outcome = Literal["prepared", "refused", "moved", "paused", "stale"]
type Stale = Literal["unpublished", "other_generation", "not_fresh"]

type Producer = Callable[[se.Snapshot, Mapping[str, object], str], sd.Produced | se.Refusal]
"""An edit producer (ADR-0009): `(snapshot, request, root) -> EditPlan + IntendedChange`, or the primitives' refusal;
`root` is the ledger's root file (the stamp's), the default file of an insert (S0235 round 1, DS-F3)."""


@dataclass(frozen=True, slots=True)
class Resolving:
    """An edit producer whose request names its targets by reference (`{id, content_hash}`, BL-0059): `(snapshot,
    request, root, lookup)`, where `lookup` reads the published generation's rows of those references (S0330)."""

    produce: Callable[[se.Snapshot, Mapping[str, object], str, bk.Lookup], sd.Produced | se.Refusal]


@dataclass(frozen=True, slots=True)
class Typed:
    """An edit producer of a typed request (`import.commit`, S1538; BL-1173 makes every one so): the protocol turned the
    wire's model into it, so its shape is checked once, there. Any other request refuses the plan `bad_request`."""

    produce: Callable[[se.Snapshot, import_commit.Request, str], sd.Produced | se.Refusal]


type AnyProducer = Producer | Resolving | Typed
type Request = Mapping[str, object] | import_commit.Request

PRODUCERS: Final[dict[str, AnyProducer]] = {
    txn_add.MUTATOR: txn_add.produce,
    undo.MUTATOR: undo.produce,
    txn_batch.MUTATOR: Resolving(txn_batch.produce),
    account_edit.MUTATOR: account_edit.produce,
    balance_add.MUTATOR: balance_add.produce,
    balance_edit.EDIT: balance_edit.produce_edit,
    balance_edit.DELETE: balance_edit.produce_delete,
    import_commit.MUTATOR: Typed(import_commit.produce),
}
"""The producer of each mutator, by its intent-table id (`design/specs/write-path/intent-table.toml`): each mutator's
slice adds its own (S0235: `txn.add`, the first; S0262: `data.undo`; S0330: `txn.batch`; S0326: `account.edit`;
S2000: `balance.add`; S2006: `balance.edit`, `balance.delete`; S1538: `import.commit`)."""


class Job(Protocol):
    def progress(self, phase: Phase) -> None: ...


@dataclass(frozen=True, slots=True)
class Where:
    """The workspace: the app's cache folder (its mirror), its registry key and lineage id, the app's machine-local
    folder (its `.open` journals), and this engine's build (the generation must be this build's)."""

    app_cache: str
    workspace_key: str
    app_local_data: str
    lineage: str
    engine_build: str


def _overlay_load(root: str, candidates: Mapping[str, bytes], policy: LoadPolicy) -> overlay.LoadResult:
    """The overlay load with the garbage collector paused while it runs (ADR-0008 amendment)."""
    collecting = gc.isenabled()
    gc.disable()
    try:
        return overlay.load(root, candidates, policy)
    finally:
        if collecting:
            gc.enable()


@dataclass(frozen=True, slots=True)
class Ports:
    load: contract.Load = _overlay_load
    observe: Callable[[LedgerSet], Fingerprint] = _fingerprint.observe
    read: Callable[[str], bytes] = _fingerprint.read_regular
    fs: FileSystem = field(default_factory=for_this_os)
    store: pb.BaselineStore = field(default_factory=SqliteStore)


@dataclass(frozen=True, slots=True)
class Answer:
    """`prepared` (`prepared` holds the write plan), `refused` (`refused` names the step and why), `moved` (the disk
    changed during the job: run it again), `paused` (an unfinished save's `.open` journal) or `stale` (`stale` says
    why the published generation is not the plan's baseline; `hint`, for `not_fresh` only and only when the
    generation's stamp is this ledger's: the fingerprint the rebuild starts from, the module's docstring)."""

    outcome: Outcome
    prepared: contract.Prepared | None = None
    refused: contract.Refused | None = None
    stale: Stale | None = None
    hint: Fingerprint | None = None


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _baseline_fresh(ports: Ports, base: pb.Baseline, root: str, where: Where) -> bool:
    meta = base.current.meta

    def ours(r: str) -> bool:
        return pb.same_ledger(ports.fs, r, root)

    def observe(f: Fingerprint) -> Fingerprint:
        return ports.observe(f.ledger_set)

    return (
        meta.build_complete
        and meta.export_version == schema.EXPORT_VERSION
        and meta.engine_build == where.engine_build
        and pb.fresh_on_disk(meta, observe, ours)
    )


def _snapshot(ports: Ports, stamp: Fingerprint) -> se.Snapshot | None:
    """Every ledger file the stamp read, at the bytes it read (None: one differs now)."""
    names = [p for p, state in stamp.files if isinstance(state, Content)]
    names.sort(key=lambda p: p != stamp.root)  # the root first, the rest in the stamp's order
    files: dict[str, bytes] = {}
    for path, state in stamp.files:
        if isinstance(state, Content):
            data = ports.read(path)
            if _sha256(data) != state.sha256:
                return None
            files[path] = data
    return se.Snapshot({p: files[p] for p in names})


def _produced(
    producer: AnyProducer, snapshot: se.Snapshot, request: Request, root: str, lookup: bk.Lookup
) -> sd.Produced | se.Refusal:
    if isinstance(producer, Typed) != isinstance(request, import_commit.Request):
        return se.Refusal(se.Reason.BAD_REQUEST, None, "the request is another mutator's")
    if isinstance(request, import_commit.Request):
        assert isinstance(producer, Typed)  # noqa: S101 (just compared)
        return producer.produce(snapshot, request, root)
    if isinstance(producer, Resolving):
        return producer.produce(snapshot, request, root, lookup)
    assert not isinstance(producer, Typed)  # noqa: S101 (just compared)
    return producer(snapshot, request, root)


def _plan(
    producer: AnyProducer, snapshot: se.Snapshot, request: Request, root: str, lookup: bk.Lookup
) -> sd.Produced | contract.Refused:
    try:
        made = _produced(producer, snapshot, request, root, lookup)
    except Exception as e:  # noqa: BLE001 (INV-22: a producer that fails refuses the plan; nothing was written)
        return contract.Refused("plan", "fault", None, type(e).__name__)
    if isinstance(made, se.Refusal):
        return contract.Refused("plan", str(made.reason), made.path, made.detail, later=made.later)
    return made


def run(
    ports: Ports,
    root: str,
    generation: int,
    mutator: str,
    request: Request,
    where: Where,
    job: Job,
    producers: Mapping[str, AnyProducer] = PRODUCERS,
) -> Answer:
    """The module's docstring: steps 0 to 5. It writes nothing."""
    if publishing.unfinished(ports.fs, where):  # step 0
        return Answer("paused")
    base = pb.read_baseline(ports.fs, where.app_cache, where.workspace_key, ports.store)  # step 1
    if base is None:
        return Answer("stale", stale="unpublished")
    if base.current.gen.number != generation:
        return Answer("stale", stale="other_generation")
    try:
        stamp = decode(base.current.meta.fingerprint.encode("ascii"))
    except (UnicodeEncodeError, UndecodableError):
        return Answer("stale", stale="not_fresh")
    if not _baseline_fresh(ports, base, root, where):
        return Answer("stale", stale="not_fresh", hint=stamp if stamp.root == root else None)
    snapshot = _snapshot(ports, stamp)  # step 2
    if snapshot is None:
        return Answer("moved")
    producer = producers.get(mutator)  # step 3
    if producer is None:
        return Answer("refused", refused=contract.Refused("plan", "unknown_mutator", None, "no producer by that name"))
    gen = base.current.gen.name

    def lookup(refs: Collection[bk.Ref]) -> Mapping[bk.Ref, tuple[bk.BookedTxn, ...]] | None:
        return pb.read_targets(ports.fs, where.app_cache, where.workspace_key, gen, ports.store, refs)

    produced = _plan(producer, snapshot, request, stamp.root, lookup)
    if isinstance(produced, contract.Refused):
        return Answer("refused", refused=produced)
    job.progress(PHASE)
    baseline = entry_keys.error_keys(base.errors)
    wanted = effect.wanted(produced.intent)  # S0268: the removed and changed entries' values before, by digest
    booked: bk.Baseline | None = (
        pb.read_booked(ports.fs, where.app_cache, where.workspace_key, base.current.gen.name, ports.store, wanted)
        if wanted
        else {}
    )
    result = contract.prepare(  # step 4
        snapshot, produced, stamp.root, baseline, DESKTOP, load=ports.load, baseline_sums=base.sums, booked=booked
    )
    if not _baseline_fresh(ports, base, root, where):  # step 5
        return Answer("moved")
    if isinstance(result, contract.Prepared) and ports.observe(result.fingerprint.ledger_set) != result.fingerprint:
        return Answer("moved")
    if publishing.unfinished(ports.fs, where):
        return Answer("paused")
    if isinstance(result, contract.Refused):
        return Answer("refused", refused=result)
    if _read_beyond(stamp, result.fingerprint):  # step 6 (S1016)
        return Answer("stale", stale="not_fresh", hint=result.fingerprint)
    return Answer("prepared", prepared=result)


def _read_beyond(stamp: Fingerprint, candidate: Fingerprint) -> bool:
    """Step 6: whether the candidate's load read a ledger file the generation's stamp does not name (S1016, broad
    review A-20). Files only: a file read under a pattern is one of them, and a pattern that matched nothing added no
    posting or error; a `document` file and plugin code are not compared either: a plan may name a document no
    generation read, and the plan's own fingerprint holds it (step 5)."""
    return not set(candidate.ledger_set.files) <= set(stamp.ledger_set.files)
