"""The open workspace's container and the user container's generation floors (ARCHITECTURE.md §2.2, §2.5; ADR-0063;
INV-10, INV-11, INV-31; L1-07, BL-0126; S0204).

**`WorkspaceContainer`**: what serves the open workspace's requests. It exists exactly while its workspace is open:
`WorkspaceSlot`, a listener of the open-workspace record (`app.workspaces.open_workspace.OpenWorkspace`), builds a new
one when the record tells an open (before the record publishes it, so the gate never serves a workspace without its
container) and lets it go when the record tells the close (after the record stopped serving it). Stay keeps the same
object. At most one exists (ADR-0063): an open told while one is held is a broken invariant and raises. Each open
builds a new object, so a request that holds the container it was admitted with knows whether the workspace's open
has ended since, even after A→B→A (`same_open`).

It holds nothing resident (INV-10, ADR-0011): its key, its mirror folder, the user container's floors, the ledger's root
and lineage the open loaded (`OpenedLedger`, S0205) and how a focus check runs (`Checks`). Every read pins the
generation `current.db` names once (`pinned`; `app.mirror.files.pin`, publish.md §7) and reads only that file through
`app.mirror.reader.Reader` or `app.mirror.query.QueryRunner`, one read-only connection opened and closed by each read.

**The focus check** (`check_version`; S0205, BL-0215; ADR-0037; the owner's "F2: on focus and ⌘R (Recommended)",
2026-12-01): is the ledger on disk still the one the published generation describes? Only the engine can say (ADR-0054:
the sidecar never reads a ledger file). The check pins the published generation, reads its stamp, and queues a
waited-for `rebuild` from that stamp (`app.platform.engine_jobs.rebuild.check_spec`), with the session's floor: the
engine's fresh shortcut answers when nothing changed (publish.md §8: the stamp's ledger set observed again); else it
loads and publishes a new generation. A version is answered only from that answer, never from the pin. The workspace is
not moved to any other state meanwhile: reads go on from the generation they pin (ADR-0015), and a save meanwhile is
checked against the disk by the engine's own gate (publish.md §7). With no usable stamp (no published generation, or a
stamp that names no root) nothing is queued; a stamp whose root is another file than the open's, by the engine's
identity, rebuilds nothing (a case-only rename is the same file, S0205 Q1) (engine-jobs §2 "Limit (no usable
mirror)", S0118 round 1; BL-0272 lifts it). **Stated limits:** a burst of requests shares one check
(`CheckJoin`, S0205 verifier V1), at most two threads of the worker pool the routes share; a
check whose requesters have gone runs to its end (its rebuild only writes the app's cache, and a
cancel on every refocus could restart a long load again and again; S0205 D9).
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from functools import partial
from pathlib import Path
from typing import Final, Protocol, cast

from app.domain.dates import civil_date
from app.domain.errors import DomainError
from app.mirror.files import MirrorUnavailable, generation_name, generation_number, mirror_dir, pin
from app.mirror.query import QueryRunner
from app.mirror.reader import MirrorInfo, Reader
from app.platform.adapters.secrets_file import SecretStore, WorkspaceSecrets
from app.platform.callers import Caller
from app.platform.clock import Clock
from app.platform.engine_jobs.rebuild import (
    Loaded,
    NotLoaded,
    RebuildTarget,
    check_spec,
    check_work,
    stamp_root,
)
from app.platform.engine_jobs.scheduler import EngineJobs, Failed
from app.platform.errors import (
    ErrorCode,
    MirrorNotUpdatedDetails,
    MirrorNotUpdatedReason,
    WritesPausedDetails,
    error,
)
from app.platform.plans import NO_BINDING, Binding
from app.platform.sessions import Family, SessionStore
from app.platform.trail import ReviewMarks
from app.workspaces.access import WorkspaceKey
from app.workspaces.answers import StageAnswers
from app.workspaces.applies import Applied, ChangeStatus, Listed, PlanHeld, SaveGuard, UndoScan, change_link
from app.workspaces.newest_calls import NewestCalls
from app.workspaces.open_record import OpenedLedger
from app.workspaces.queues import SessionQueues
from app.workspaces.recipe_cache import RecipeCache
from app.workspaces.run_places import RunPlaces
from app.workspaces.writes import Advise, Guard, Kinds, Previewed, Summary

LOCAL: Final = "local"
"""The folder of the workspaces' machine-local state under the app's folder (as the trail's, `trail_files.LOCAL`)."""
MAX_FLOOR: Final = 999_999_999_999
"""The largest generation number (publish.md §3: `N` has at most 12 digits, the floor's bound too)."""


class Previews(Protocol):
    """How the open workspace's propose plans a change (`app.workspaces.writes.WorkspacePreviews`; a fake in tests)."""

    def preview(
        self,
        key: str,
        ledger: OpenedLedger,
        generation: int,
        mutator: str,
        request: Mapping[str, object],
        *,
        ai: bool = False,
        binding: Binding = NO_BINDING,
        guard: Guard | None = None,
        kinds: Kinds | None = None,
        advise: Advise | None = None,
        summary: Summary | None = None,
    ) -> Previewed | DomainError: ...

    def check_plan(
        self,
        key: str,
        ledger: OpenedLedger,
        generation: int,
        mutator: str,
        request: Mapping[str, object],
        *,
        ai: bool = False,
    ) -> DomainError | None: ...


class Applies(Protocol):
    """How the open workspace's apply saves a kept plan and tells a change's status (`app.workspaces.applies.
    WorkspaceApplies`; a fake in tests)."""

    def apply(
        self,
        key: str,
        ledger: OpenedLedger,
        plan_id: str,
        preview_hash: str,
        acknowledged: frozenset[str],
        applier: Caller,
    ) -> Applied | DomainError: ...

    def status(self, key: str, change_id: str) -> ChangeStatus | DomainError: ...

    def save_guard(self, key: str) -> SaveGuard: ...

    def release_plan(self, key: str, plan_id: str) -> PlanHeld: ...

    def listed(self, key: str, entry: str | None = None) -> tuple[Listed, ...] | DomainError: ...

    def undo_scan(self, key: str, change_id: str) -> UndoScan | DomainError: ...

    def set_aside(self, key: str) -> int | DomainError: ...

    def set_aside_count(self, key: str) -> int | None: ...

    def mark_reviewed(self, key: str, change_ids: tuple[str, ...], reviewed: tuple[str, ...] = ()) -> ReviewMarks: ...

    @property
    def ui_origin(self) -> str | None:
        """The window's origin the change links are made under (S0253; None: no link)."""
        ...


class Registered(Protocol):
    def registered(self, key: str) -> bool: ...


class GenerationFloors:
    """The highest generation number seen per workspace key this session (the module's docstring)."""

    __slots__ = ("_lock", "_registry", "_seen")

    def __init__(self, registry: Registered) -> None:
        self._registry = registry
        self._seen: dict[str, int] = {}
        self._lock = threading.Lock()

    def floor(self, key: str) -> int:
        """The floor to send with a job for `key`: 0 when nothing was seen."""
        with self._lock:
            return self._seen.get(key, 0)

    def seen(self, key: str, number: int) -> None:
        """A generation `number` of `key` was published or served. Every other key no longer registered is dropped,
        so at most the registry's rows and `key` are held (an open's key may not be registered yet)."""
        if not 0 < number <= MAX_FLOOR:
            return  # not a generation number (publish.md §3); nothing raises the floor past the bound
        with self._lock:
            for old in [k for k in self._seen if k != key and not self._registry.registered(k)]:
                del self._seen[old]
            if number > self._seen.get(key, 0):
                self._seen[key] = number


@dataclass(frozen=True, slots=True)
class PinnedRead:
    """One pinned generation of the mirror (`WorkspaceContainer.pinned`): its name (`gen-N-<hex>`, which a page's
    cursor binds), its `meta`, and the reader and the user-query runner of that one file."""

    generation: str
    info: MirrorInfo
    reader: Reader
    runner: QueryRunner

    @property
    def number(self) -> int | None:
        """The generation's number N (publish.md §3), which a preview is ordered on (S0236)."""
        return generation_number(self.generation + ".db")


@dataclass(frozen=True, slots=True)
class Checks:
    """How the open workspace's focus check runs (S0205): the user container's queue and clock, and the app's
    machine-local folder (the engine looks for an `.open` journal under it)."""

    jobs: EngineJobs
    clock: Clock
    app_local_data: Path


@dataclass(frozen=True, slots=True)
class Checked:
    """The focus check's answer: the `ledger_version` of the generation the engine found fresh or published."""

    ledger_version: str


@dataclass(frozen=True, slots=True)
class NoUsableStamp:
    """The published generation's stamp cannot start a rebuild of this ledger: nothing was queued."""


class NoOpenedLedger(RuntimeError):
    """A focus check of a container built without the open's root, lineage or `Checks`: a wiring bug (`INTERNAL`)."""


type CheckAnswer = Checked | MirrorUnavailable | NoUsableStamp | DomainError
type Offload[T] = Callable[[Callable[[], T]], Awaitable[T]]
"""Runs work off the event loop on a worker thread (the API edge passes its `run_in_threadpool`)."""

_REFUSALS: Final = frozenset({"number_failed", "beancount_failed", "cache_on_share", "cloud_unavailable"})


class _Pending:
    """One focus check of the open workspace, from its request until its job has started (`started`)."""

    __slots__ = ("started", "task")

    def __init__(self) -> None:
        self.started = False
        self.task: asyncio.Future[object] | None = None

    def mark_started(self) -> None:
        self.started = True  # the job's worker thread; read on the event loop under `CheckJoin`'s lock


class CheckJoin:
    """The open workspace's focus checks, joined (S0205 verifier V1): a check asked for while another is asked for
    and its job has not started yet joins that one, and both requesters get its answer; it holds no worker thread of
    its own while it waits (it awaits the first one's task). A check asked for once the job has started gets a new one,
    since that job may have looked at the disk before it was asked. So at most two checks of a workspace hold a worker
    thread at a time (one whose job runs, one waiting for it), whatever the number of requests, so the worker pool
    every route shares (anyio's 40 tokens) keeps answering `/health`, the switch and the quit. They run on that
    pool, never on asyncio's default executor, which the event loop's end joins: a check waiting there would hold a
    stop's engine close for up to 300 s (S0205 round 2, R2-1). A check runs to its end when
    its requesters have gone (shielded), which a joiner also gets. Since S0228 the dispatcher runs the one joined
    operation through it (`app.ops.dispatcher`; `workspace.version`), whose run answers a value, never raises."""

    __slots__ = ("_live", "_pending")

    def __init__(self) -> None:
        self._pending: _Pending | None = None
        self._live: set[asyncio.Future[object]] = set()  # running checks: at most two (the docstring)

    async def check[T](self, run: Callable[[Callable[[], None]], T], offload: Offload[T]) -> T:
        """The answer of the check this request joins or starts; `run(mark_started)` is the check itself, run on a
        worker thread by `offload` (the API edge's pool: its threads are not joined when the event loop ends, so a
        stop closes the engine at once, S0205 round 2, R2-1). Called on the event loop."""
        # Only the event loop's thread runs this (no await between the look and the change), so no lock is needed;
        # `started` is set by the job's worker thread, a single attribute write
        pending = self._pending
        if pending is None or pending.started or pending.task is None or pending.task.done():
            pending = _Pending()
            pending.task = cast(
                "asyncio.Future[object]", asyncio.ensure_future(offload(partial(run, pending.mark_started)))
            )
            self._pending = pending
            self._live.add(pending.task)
            pending.task.add_done_callback(self._live.discard)
        return cast("T", await asyncio.shield(pending.task))


@dataclass(frozen=True, slots=True, eq=False, weakref_slot=True)
class WorkspaceContainer:
    """The open workspace's services (the module's docstring). Compared by identity: each open builds a new one."""

    key: WorkspaceKey
    mirror_dir: str
    floors: GenerationFloors
    ledger: OpenedLedger | None = None
    checks: Checks | None = None
    joined: CheckJoin = field(default_factory=CheckJoin)
    previews: Previews | None = None
    applies: Applies | None = None
    queues: SessionQueues = field(default_factory=SessionQueues)
    """The app's one queue map (S0307; fix round 1, RT-2): the slot gives every open the same one, keyed by workspace
    (`in_turn`), so a call of a new open waits for the old open's call on the same session."""
    answers: StageAnswers = field(default_factory=StageAnswers)
    """The app's one answer book for a stage that keeps no answers of its own (S0307 fix round 1, F9), shared alike."""
    recipe_cache: RecipeCache = field(default_factory=RecipeCache)
    """This open's checks of its dashboard files (S2505, B-core B.3; `app.workspaces.recipe_cache`): a new open, a
    new cache."""
    runs: RunPlaces = field(default_factory=RunPlaces)
    """The places of this open's dashboard runs (S2514, B-core B.7; `app.workspaces.run_places`)."""
    newest: NewestCalls = field(default_factory=NewestCalls)
    """Which call is the window's newest, for an operation of which it runs only that one (S1537;
    `app.workspaces.newest_calls`)."""
    secret_store: SecretStore | None = None
    """The app's one secret store (S1506; A-email-import EM0), given to every open: `secrets()` is this open's scope."""

    def civil_today(self) -> date:
        """The civil date now, in the zone the app runs in (INV-07), by the user container's clock."""
        if self.checks is None:
            raise NoOpenedLedger(self.key)
        return civil_date(self.checks.clock.now())

    async def in_turn[T](self, keys: Iterable[str], work: Callable[[], Awaitable[T]]) -> T:
        """`work` run in its turn on each of `keys` in this workspace (`app.workspaces.queues`)."""
        return await self.queues.run([f"{self.key}/{k}" for k in keys], work)

    async def once[T](self, key: tuple[str | None, ...], body: str, work: Callable[[], Awaitable[T]]) -> T:
        """`work`'s result for a stage call's `key` and request `body` in this workspace, run once
        (`app.workspaces.answers`)."""
        return await self.answers.once((self.key, *key), body, work)

    def local_dir(self) -> Path | None:
        """The workspace's machine-local folder, `<app_local_data>/local/<key>/` (ADR-0017): its staged sessions live
        there (S0307). None when the container was made without the app's folder (tests of the slot alone)."""
        return None if self.checks is None else self.checks.app_local_data / LOCAL / self.key

    def folder(self) -> Path | None:
        """The workspace folder this open loaded (its canonical path; S1509: Import reads its `.finzytrack/rules/`);
        None when the container was made without it (tests of the slot alone)."""
        return None if self.ledger is None or self.ledger.folder is None else Path(self.ledger.folder)

    def secrets(self) -> WorkspaceSecrets | None:
        """This workspace's secrets (S1506; ADR-0021: a workspace reads only its own scope), keyed by this container's
        key, so a call admitted before a switch reads and writes its own workspace's file; None without the app's
        store (tests of the slot alone)."""
        return None if self.secret_store is None else self.secret_store.scope(self.key)

    def session_store(self, family: Family) -> SessionStore | None:
        """The store of `family`'s staged sessions in this workspace (S0307), made per call; None without the app's
        folder (tests of the slot alone)."""
        local = self.local_dir()
        checks = self.checks
        if local is None or checks is None:
            return None
        return SessionStore(local, family, checks.clock.now)

    def preview(
        self,
        generation: int,
        mutator: str,
        request: Mapping[str, object],
        *,
        ai: bool = False,
        binding: Binding = NO_BINDING,
        guard: Guard | None = None,
        kinds: Kinds | None = None,
        advise: Advise | None = None,
        summary: Summary | None = None,
    ) -> Previewed | DomainError:
        """Plan `mutator`'s `request` on the published generation `generation` of this open's ledger and keep the plan
        (S0236; `app.workspaces.writes.WorkspacePreviews`): the kept plan, or the refusal. Blocking: it waits for the
        engine's job; run it on a worker thread (EP-25). A container built without its ledger or its previews is a
        wiring bug (`NoOpenedLedger`, `INTERNAL`). `ai`: an agent's or the assistant's propose, which waits behind at
        most one other's and is otherwise answered `BUSY` (`WorkspacePreviews`). `binding`: what the propose shows,
        bound into the plan's preview hash (S0238); `guard`: the reconciled-balance guard on the pinned generation
        (S0239); `kinds`: the accounts' kinds on it (S0256); `advise`: the propose's own advice (S2000)."""
        if self.ledger is None or self.previews is None:
            raise NoOpenedLedger(self.key)
        return self.previews.preview(
            self.key,
            self.ledger,
            generation,
            mutator,
            request,
            ai=ai,
            binding=binding,
            guard=guard,
            kinds=kinds,
            advise=advise,
            summary=summary,
        )

    def check_plan(
        self, generation: int, mutator: str, request: Mapping[str, object], *, ai: bool = False
    ) -> DomainError | None:
        """Plan `mutator`'s `request` on generation `generation` as `preview` does and **keep nothing** (S1074,
        `app.transactions.propose`'s search for the transaction an engine refusal names): None when the engine plans it,
        else its refusal. Blocking, as `preview`; `ai`: an AI caller's check takes the AI slot (S1074 fix round 3)."""
        if self.ledger is None or self.previews is None:
            raise NoOpenedLedger(self.key)
        return self.previews.check_plan(self.key, self.ledger, generation, mutator, request, ai=ai)

    def apply(
        self, plan_id: str, preview_hash: str, acknowledged: frozenset[str], applier: Caller
    ) -> Applied | DomainError:
        """Apply a kept plan of this open and wait for its save (S0238; `app.workspaces.applies.WorkspaceApplies`):
        the change's id and status, or the refusal. Blocking: run it on a worker thread (EP-25). A container built
        without its ledger or its applies is a wiring bug (`NoOpenedLedger`, `INTERNAL`)."""
        if self.ledger is None or self.applies is None:
            raise NoOpenedLedger(self.key)
        return self.applies.apply(self.key, self.ledger, plan_id, preview_hash, acknowledged, applier)

    def save_guard(self) -> SaveGuard:
        """The promotion guard's facts for this workspace (S1073, `changes.save_guard`; `WorkspaceApplies.save_guard`).
        A container built without its applies is a wiring bug (`NoOpenedLedger`)."""
        if self.applies is None:
            raise NoOpenedLedger(self.key)
        return self.applies.save_guard(self.key)

    def change_link(self, change_id: str) -> str | None:
        """The change's address in the window (`app.workspaces.applies.change_link`; S0253, D9), or None when the
        sidecar was told no UI origin."""
        if self.applies is None:
            raise NoOpenedLedger(self.key)
        return change_link(self.applies.ui_origin, self.key, change_id)

    def change(self, change_id: str) -> ChangeStatus | DomainError:
        """A change's status in this workspace's trail, or `CHANGE_NOT_FOUND` (S0238; blocking file reads: a worker
        thread)."""
        if self.applies is None:
            raise NoOpenedLedger(self.key)
        return self.applies.status(self.key, change_id)

    def release_plan(self, plan_id: str) -> PlanHeld:
        """A draft's plan given up, and whether a save of it may still land (S1013; `WorkspaceApplies.release_plan`)."""
        if self.applies is None:
            raise NoOpenedLedger(self.key)
        return self.applies.release_plan(self.key, plan_id)

    def changes(self, entry: str | None = None) -> tuple[Listed, ...] | DomainError:
        """Every change of this workspace's trail with its status (and whether it names `entry`, when asked), or
        `TRAIL_UNREADABLE` (S0240, `changes.list`; blocking file reads: a worker thread)."""
        if self.applies is None:
            raise NoOpenedLedger(self.key)
        return self.applies.listed(self.key, entry)

    def undo_scan(self, change_id: str) -> UndoScan | DomainError:
        """The trail's changes with the files an undo of `change_id` needs, or the list's refusal (S0267,
        `changes.propose_undo`; `WorkspaceApplies.undo_scan`; blocking file reads: a worker thread)."""
        if self.applies is None:
            raise NoOpenedLedger(self.key)
        return self.applies.undo_scan(self.key, change_id)

    def set_aside_damaged(self) -> int | DomainError:
        """Move every damaged change out of this workspace's trail and answer how many (S0240 round 3,
        `changes.set_aside_damaged`; blocking file calls: a worker thread)."""
        if self.applies is None:
            raise NoOpenedLedger(self.key)
        return self.applies.set_aside(self.key)

    def set_aside_count(self) -> int | None:
        """How many changes are set aside in this workspace's trail (None: cannot be told; S0240 round 3)."""
        if self.applies is None:
            raise NoOpenedLedger(self.key)
        return self.applies.set_aside_count(self.key)

    def mark_reviewed(self, change_ids: tuple[str, ...], reviewed: tuple[str, ...] = ()) -> ReviewMarks:
        """Mark the named changes of this workspace's trail reviewed, and count those `reviewed` already (S0254,
        `changes.mark_reviewed`; blocking file calls: a worker thread)."""
        if self.applies is None:
            raise NoOpenedLedger(self.key)
        return self.applies.mark_reviewed(self.key, change_ids, reviewed)

    def pinned(self) -> PinnedRead | MirrorUnavailable:
        """One read of the open workspace's mirror (S0230, the architecture read's T8): the generation `current.db`
        names, pinned once, its `meta` read once, and the floor raised once by its number; then its typed reads
        (`reader`) and user queries (`runner`, ADR-0016) read only that file. An operation reads through
        `OpContext.read()`, which keeps one per call; no operation adds a read method here. Blocking I/O: run it on a
        worker thread (EP-25)."""
        path = pin(self.mirror_dir)
        if isinstance(path, MirrorUnavailable):
            return path
        name = generation_name(path)
        if name is None:  # pragma: no cover (`pin` answers only a generation's path)
            return MirrorUnavailable("not_published", "the pinned path names no generation")
        reader = Reader(path)
        info = reader.info()
        if isinstance(info, MirrorUnavailable):
            return info
        number = generation_number(path)
        if number is not None:
            self.floors.seen(self.key, number)
        today = None if self.checks is None else self.civil_today()  # with no opened ledger there is no price_asof
        return PinnedRead(name, info, reader, QueryRunner(path, today=today))

    def check_version(self, on_start: Callable[[], None] | None = None) -> CheckAnswer:
        """The focus check (the module's docstring). Blocking: it waits for the engine's job; run it on a worker thread
        (EP-25), through `joined` so a burst of requests shares one (S0205 V1). `on_start` is told when its job
        starts."""
        ledger, checks = self.ledger, self.checks
        if ledger is None or ledger.lineage is None or checks is None:
            raise NoOpenedLedger(self.key)
        pinned = pin(self.mirror_dir)
        if isinstance(pinned, MirrorUnavailable):
            return pinned
        info = Reader(pinned).info()
        if isinstance(info, MirrorUnavailable):
            return info
        if stamp_root(info.fingerprint) is None:  # names no ledger: S0118 round 1 (RT-F1)
            return NoUsableStamp()  # another root is judged in the job, by identity (S0205 Q1)
        target = RebuildTarget(
            self.key, ledger.root, info.fingerprint, ledger.lineage, checks.app_local_data, self.floors.floor(self.key)
        )
        ticket = checks.jobs.submit(check_spec(self.key), check_work(target, checks.clock, on_start))
        if isinstance(ticket, Failed):
            return ticket.error
        out = ticket.wait()
        if isinstance(out, Failed):
            return out.error
        if out is None:  # pragma: no cover (no timeout: the ticket ends)
            return error(ErrorCode.INTERNAL)
        return self._checked(out.value)

    def _checked(self, value: object) -> Checked | NoUsableStamp | DomainError:
        match value:
            case Loaded(publish="published" | "fresh", number=int() as number, ledger_version=str() as version):
                self.floors.seen(self.key, number)
                return Checked(version)
            case Loaded():  # inexact, replaced, incomplete: one generic cause (IMP-0078)
                return error(ErrorCode.MIRROR_NOT_UPDATED, MirrorNotUpdatedDetails("not_prepared", None, None))
            case NotLoaded(why="other_ledger"):  # another file than the open's, by identity (S0205 Q1)
                return NoUsableStamp()
            case NotLoaded(why="changing"):
                return error(ErrorCode.LEDGER_CHANGING)
            case NotLoaded(why="paused"):
                return error(ErrorCode.WRITES_PAUSED, WritesPausedDetails("unfinished_save", None))
            case NotLoaded(why=why, path=path, line=line) if why in _REFUSALS:
                reason = cast("MirrorNotUpdatedReason", why)
                return error(ErrorCode.MIRROR_NOT_UPDATED, MirrorNotUpdatedDetails(reason, path, line))
            case _:  # an engine refusal, an answer that does not hold together: never a version (logged by the job)
                return error(ErrorCode.INTERNAL)


class SecondWorkspaceContainer(RuntimeError):
    """An open was told while a workspace container is held: two open workspaces (ADR-0063, INV-31)."""


class WorkspaceSlot:
    """The user container's one workspace container, kept in step with the open-workspace record as its listener
    (`app.workspaces.open_workspace.Listener`; the module's docstring)."""

    __slots__ = (
        "_answers",
        "_app_cache",
        "_applies",
        "_checks",
        "_current",
        "_floors",
        "_lock",
        "_previews",
        "_queues",
        "_secrets",
    )

    def __init__(
        self,
        app_cache: Path,
        floors: GenerationFloors,
        checks: Checks | None = None,
        previews: Previews | None = None,
        applies: Applies | None = None,
        *,
        queues: SessionQueues | None = None,
        answers: StageAnswers | None = None,
        secrets: SecretStore | None = None,
    ) -> None:
        """`checks`: how a focus check runs (S0205); `previews`: how a propose plans (S0236); `applies`: how an apply
        saves and a change's status is read (S0238). None (tests of the slot alone): its containers refuse them.
        `queues`, `answers` (S0307 fix round 1, RT-2, F9): the user container's, given to every open (a slot made
        alone makes its own)."""
        self._app_cache = app_cache
        self._floors = floors
        self._checks = checks
        self._previews = previews
        self._applies = applies
        self._current: WorkspaceContainer | None = None
        self._lock = threading.Lock()
        self._queues = queues if queues is not None else SessionQueues()  # one for every open (RT-2)
        self._answers = answers if answers is not None else StageAnswers()
        self._secrets = secrets  # S1506: the app's one secret store, given to every open

    def workspace(self, key: str) -> WorkspaceContainer | None:
        """The open workspace's container when `key` names it; None otherwise. Reads one reference: no wait."""
        current = self._current
        return current if current is not None and current.key == key else None

    def workspace_opened(self, key: str, ledger: OpenedLedger, /) -> None:
        with self._lock:
            if self._current is not None:
                raise SecondWorkspaceContainer(key)
            folder = mirror_dir(self._app_cache, key)
            self._current = WorkspaceContainer(
                WorkspaceKey(key),
                folder,
                self._floors,
                ledger,
                self._checks,
                previews=self._previews,
                applies=self._applies,
                queues=self._queues,
                answers=self._answers,
                secret_store=self._secrets,
            )

    def workspace_closing(self) -> None:
        pass  # the record stops serving first; the container stays until the close (Stay keeps it)

    def workspace_stayed(self) -> None:
        pass

    def workspace_closed(self) -> None:
        with self._lock:
            self._current = None


def same_open(slot: Callable[[str], WorkspaceContainer | None], admitted: WorkspaceContainer) -> bool:
    """Whether the open a request was admitted in is still the open one: the slot holds that very object."""
    return slot(admitted.key) is admitted
