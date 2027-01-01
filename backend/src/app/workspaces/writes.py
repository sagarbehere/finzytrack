"""The write contract's preview and confirm, the sidecar's use cases (S0117; ADR-0008 steps 4-7, ADR-0014, ADR-0059,
ADR-0063, ADR-0067, ADR-0068 D1; ARCHITECTURE.md §9.2 steps 3-4; `design/specs/engine-jobs.md` §2, §6.1, §11;
BL-0106). No route calls them yet: each mutator's slice adds its `…:preview` route, and the shared
`plans/{id}:confirm` comes with the first of them (roadmap M1b: no user-facing mutator).

**The owner's ownership rule** (2026-11-14, the S0117 brief), and where each part is held:
1. A confirm writes exactly the files and bytes of one plan this app's preview prepared, held in the `PlanStore`,
   never sent back by the client (`submit_preview` keeps the engine's plan; `submit_confirm` names it by id and saves
   its own texts).
2. Bound to its workspace and ledger state: found only in its workspace and for its root (`PLAN_EXPIRED` otherwise);
   expired, let go or dropped by a switch: `PLAN_EXPIRED`; already confirmed in this session:
   `PLAN_ALREADY_CONFIRMED` (S0117 round 1, red team RT-F2: never "did not save" for a change that may be saved);
   made on another mirror generation than the published one: `PREVIEW_STALE`, read inside the save's job (one job
   at a time, so no publish comes between that read and the save's gate); its fingerprint: the save's gate
   (engine-jobs §6.1 step 4). The plan is taken from the store when the save's job starts, so it is used once,
   whatever the save answers.
3. The confirm carries the preview's hash (`PREVIEW_STALE` otherwise); the acknowledgements must be exactly the new
   error keys the preview listed, as a set (`ACK_REQUIRED {error_keys}` otherwise; the plan stays for the user's Save
   anyway; acknowledgements where none is listed: `ACK_UNEXPECTED`). An accounting error never blocks (ADR-0067).
4. Every file as the preview found it: the save's gate (`LEDGER_EXTERNALLY_CHANGED`).
5. Never a file outside the plan or outside the ledger set, never an encrypted file: the save writes only the plan's
   files, and refuses a change that is not in the plan's fingerprint at its `pre` bytes (`ledger_engine.ledger.save`,
   before anything is written); `plan_problems`, at the preview (an engine answer that breaks it is never kept) and
   again at the confirm, refuses an encrypted file by name and a text that is not the one the preview checked.
   **The engine trusts the sidecar here** (S0161, M1b security red team F2): a save with no confinement (`confine`
   null) creates a file the plan names at `pre` null at any absolute path the fingerprint has absent or does not
   list (`save._check`); only a plan this app's preview made, whose files the engine's own `prepare` named, ever
   reaches it. That trust is stated for the promoted mutators (S0281, BL-0001): a preview plan never creates a file
   (each file's `pre` is a SHA-256, refused otherwise by the protocol's decoder); the engine's refusal of an
   unconfined create outside the root's folder comes before the first mutator whose plan creates one.
6. Until a mutator is promoted, its plans are confirmed only on test copies: `promotion_refusal`
   (`UNPROMOTED_MUTATOR_ON_REAL_LEDGER`), refusing by default.
7. "Saved" only once the save is durable, and "unchanged" only after a re-hash: the save's own (S0063).
An undo's plan (its binding names `undoes`) goes through the same checks (S0276, W2d, BL-0453, lifted S0267's refusal
of it): `changes.apply` records its `undoes` in the change's pending record (`app.workspaces.records`).
The order at the confirm: the plan, its hash, its files, the guard, then the acknowledgements, so the user is never
asked to Save anyway a change that would be refused anyway. Every refusal before the save's job writes
nothing; an exception in a step is not caught here (the edge answers `INTERNAL`, ARCHITECTURE §6.3) and queues
nothing; one inside the job before the save ends it `INTERNAL` (the scheduler's rule): each step fails closed (INV-22).

**The promotion guard** (ADR-0014). `PROMOTED` names the mutators the owner has cleared for real ledgers; it is code,
changed only with the owner's one-line approval quoted in the slice journal (ADR-0014 as amended on 2026-12-03), never a
setting or a request field: `txn.add` and `data.undo` since S0281, `balance.add` since S2001. Promotion lifts only the
refusal on a workspace with no test-copy mark: an unpromoted mutator's plan is confirmed only on a test copy
(`WriteTarget.copy`), and on a test copy every plan, promoted or not, is confirmed only when every file the plan writes,
resolved through links as the save resolves them (ADR-0008 step 5: a linked file is written at its real path), lies
inside the copy's folder as the mark recorded it. The sidecar never resolves that folder: the mark holds its real path
and identity, taken when the copy was made (S0117 round 2). A test copy's save is confined to that folder whatever the
mutator (S0281 round 1, V1, RT-F2).
**No workspace carries the mark yet:** the manifest's
format 1 has no such field (an unknown field written by hand is ignored, EP-14), and the mark comes with the test copy
(CAP-WS-TEST-COPY, M3), so no product code builds a `WriteTarget` with one, and every confirm of an unpromoted
mutator on a real workspace is refused. The target is built by the sidecar from its own state (the open workspace's
container, M2), never from a request. ADR-0014's second half, "and not in the file set of any non-copy workspace",
needs the registry and the mark: TODO(BL-0267). **The engine checks it when it writes** (S0117 rounds 1 and 2;
owner, 2026-11-14: "Go with (2), fix it now", then "3", `design/inbox/answered/20261114-test-copy-folder-identity.md`):
the guard looks when the confirm is
asked and the save runs later, so the save request carries the mark as recorded (`confinement`, one value, never
resolved here), and the engine's writer, after the gate and before its first write, opens the folder at the recorded
path (a link in it or above it refuses), checks the recorded identity (drive, file system, creation time: another
folder at the path refuses), and refuses a file that resolves outside it (`not_saved {outside_folder}`, nothing
written); its path guard then holds every folder written in until each write. Since round 3 (owner, 2026-11-14: "2",
`design/inbox/answered/20261114-test-copy-no-links.md`) a test copy's save follows no link at all: below the folder
the engine reaches every file from the folder's handle one name at a time, and a link on the way to a file it
writes refuses (links elsewhere in the copy are not looked at). A link or a
folder swapped in after the copy was made gains nothing. Limits: a folder reached through a macOS firmlink spelling is
not taken for its recorded real path (refused, fails closed); a folder's creation time can be set by a program, so the
identity tells folders apart by accident, not against a program that sets times on purpose (with no link followed,
that leads to no other folder); the copy job must never record a folder that holds or sits above a real ledger
(BL-0267).
"""

from __future__ import annotations

import hashlib
import os
import posixpath
import sys
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Final

from app.domain.accounts import AccountKind
from app.domain.errors import DomainError
from app.mirror.files import generation_number, pin
from app.platform import windows_paths
from app.platform.clock import Clock
from app.platform.engine import PreviewDelta, PreviewEntry, PreviewError, PreviewPad, PreviewSplice
from app.platform.engine_jobs.preview import NotPrepared, Prepared, PreviewOrder, PreviewTarget
from app.platform.engine_jobs.preview import submit_preview as submit_preview_job
from app.platform.engine_jobs.rebuild import rebuild_submitter
from app.platform.engine_jobs.save import ChangeText, NotDone, SaveConfine, SaveRequest, save_spec, save_work
from app.platform.engine_jobs.scheduler import Done, EngineJobs, Failed, JobContext, JobTicket, Work, WorkResult
from app.platform.errors import (
    AckRequiredDetails,
    ContractStepDetails,
    EncryptedFileDetails,
    ErrorCode,
    UnpromotedDetails,
    error,
)
from app.platform.ids import Ids
from app.platform.plans import (
    NO_BINDING,
    Binding,
    BrokenBalance,
    PlanId,
    PlannedFile,
    PlanStore,
    PreviewHash,
    WritePlan,
    is_large,
    new_plan,
)
from app.platform.windows_paths import ordinal_upper
from app.workspaces.open_record import OpenedLedger
from app.workspaces.records import keeps_list, too_large

PROMOTED: Final[frozenset[str]] = frozenset({"txn.add", "data.undo", "balance.add"})
"""The mutators promoted for real ledgers (ADR-0014), by intent-table id, each on the owner's one line: `txn.add` and
`data.undo` (2026-12-09: "Promote (Recommended)"; S0281, shared-layer §8 W2e); `balance.add` (2026-12-17: "Clear
balance.add now (Recommended)"; S2001, after its old-app oracle comparison)."""

ENCRYPTED_SUFFIXES: Final = (".gpg", ".asc")
"""ADR-0059 (the engine's `kernel.paths.ENCRYPTED_SUFFIXES`, any case): never written."""


@dataclass(frozen=True, slots=True)
class CopyMark:
    """The workspace is a test copy (CAP-WS-TEST-COPY): the folder it was copied into, as the copy recorded it when it
    made the folder (S0117 round 2; owner, 2026-11-14: "3"): its real path and its identity, the engine's journal
    folder identity (S0089): the drive's volume UUID, the file system's type name, the folder's `born` (its creation
    time in ns; on Windows' NTFS and ReFS its file ID, never the creation time: S0128, S0129). The sidecar records
    what the engine's copy reports and never computes it.
    Defined now; the test copy's job fills it (BL-0267, M3)."""

    path: str
    volume: str
    fs_type: str
    born: int


@dataclass(frozen=True, slots=True)
class WriteTarget:
    """The open workspace a change is for, as the sidecar knows it (never from a request): its registry key, the
    ledger's root, its lineage id, the app's machine-local and cache folders, and its test-copy mark (None: a real
    workspace; no workspace has one before M3)."""

    workspace: str
    root: str
    lineage: str
    app_local_data: Path
    app_cache: Path
    copy: CopyMark | None = None


def mirror_generation(target: WriteTarget) -> int | None:
    """The number of the workspace's published mirror generation now (`current.db`, publish.md §7), or None."""
    pinned = pin(str(target.app_cache / "workspaces" / target.workspace / "mirror"))
    return generation_number(pinned) if isinstance(pinned, str) else None


@dataclass(frozen=True, slots=True)
class WriteServices:
    """What the use cases need from the user container: the engine jobs, the plan store, the clock, the ids, this
    session's id (the save's record names, engine-jobs §6.5) and how to read the published generation."""

    jobs: EngineJobs
    plans: PlanStore
    clock: Clock
    ids: Ids
    session: str
    published_generation: Callable[[WriteTarget], int | None] = mirror_generation


@dataclass(frozen=True, slots=True)
class Previewed:
    """A kept plan, as the preview answers it (ARCHITECTURE §4.2's `WritePlan`): its id and hash, the files with their
    new texts, the new errors (listed, never a refusal: ADR-0067), Beancount's error count of the candidate, and the
    large files for the tip."""

    plan_id: PlanId
    preview_hash: PreviewHash
    files: tuple[PlannedFile, ...]
    new_errors: tuple[PreviewError, ...]
    errors: int
    large_files: tuple[str, ...] = ()
    """The files the plan writes that are larger than `plans.LARGE_FILE_BYTES` now or after the change (S0120): the
    preview shows the tip to split them (`save_text.large_file_tip`). Paths only: never logged (INV-23)."""
    splices: tuple[tuple[PreviewSplice, ...], ...] = ()
    """Protocol v3 (S0235): the splices made in each file, in the order of `files` (the diff's source, BL-0400)."""
    net_effect: tuple[PreviewDelta, ...] = ()
    """Protocol v3: how much each balance the plan moves changes (`app.platform.engine.PreviewDelta`)."""
    entries: tuple[PreviewEntry, ...] | None = None
    """Protocol v3: the transactions the plan adds, or None when it does anything else (exact or absent)."""
    breaks_reconciled: tuple[BrokenBalance, ...] | None = None
    """The reconciled balances the plan breaks (S0239; the guard's, bound in the plan), or None: made with no guard."""
    expires_at: datetime | None = None
    """The latest the store keeps the plan (`PlanStore.expires_at`; S0236, the `Proposal`'s)."""
    pads: tuple[PreviewPad, ...] = ()
    """Protocol v7 (S2000): what the plan's pads fill (what `advise` was asked with)."""


# -- rule 5: the plan's own files -------------------------------------------------------------------------------------


def _check_failed() -> DomainError:
    return error(ErrorCode.WRITE_REFUSED_CHECK_FAILED, ContractStepDetails("files"))


def plan_problems(plan: WritePlan) -> DomainError | None:
    """Rule 5, the part only the sidecar can check: None when the plan writes at least one file, none of them
    encrypted by its name (`ENCRYPTED_FILE_NOT_EDITABLE`), and each text the one the preview checked (its SHA-256 is
    the plan's `post`: the save receives only the text); else `WRITE_REFUSED_CHECK_FAILED {files}`. The rest of rule 5
    is the engine save's, before anything is written, and is not repeated here: every change must be in the plan's
    fingerprint at its `pre` bytes, by an absolute normal path, each once (`ledger.save` refuses the plan otherwise:
    `INTERNAL`, a bug, since only our own preview makes plans), and a name that resolves to an encrypted file is
    refused at its step 0. A file the save would create is not possible here: the engine's preview edits only files of
    the generation it read (S0116), so every planned file has its `pre`."""
    if not plan.files:
        return _check_failed()
    for f in plan.files:
        if f.path.lower().endswith(ENCRYPTED_SUFFIXES):
            return error(ErrorCode.ENCRYPTED_FILE_NOT_EDITABLE, EncryptedFileDetails(f.path))
    for f in plan.files:
        if _sha256(f.text) != f.post:
            return _check_failed()
    return None


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# -- rule 6: the promotion guard --------------------------------------------------------------------------------------


def _where_written(path: str) -> str:
    """Where the save would write `path`, resolved through links as the save resolves an unconfined path: the file's own
    real path, or for a file (or folders) it creates, its deepest existing folder's real path followed by the names it
    makes (S0117 round 4, red team overflow: a created file was judged as if missing, and refused). A resolution that
    fails raises `OSError` (the caller refuses). A `..` name below the deepest existing folder stays in the result as
    written, so the result is not where the save writes it: `is_inside` refuses any `..` (S0161)."""
    head, tail = path, list[str]()
    while not os.path.lexists(head):
        head, name = os.path.split(head)
        if not name:
            raise FileNotFoundError(path)
        tail.insert(0, name)
    return os.path.join(os.path.realpath(head, strict=True), *tail)


def is_inside(folder: str, path: str, platform: str = sys.platform) -> bool:
    """Whether `path` is `folder` or lies below it (rule 6's look, INV-22: the guard refuses, never folds).

    On Windows by the engine's own rule (`app.platform.windows_paths`, its twin of `ledger_engine.fs.pathmodel`;
    S0131 round 2, the owner, 2026-11-18: "Full rule now"): both split into a root and names, the root compared
    without case and every name exactly, the long-path prefix a spelling of the same place. A path that is not an
    absolute Windows path, an incomplete root (`\\\\?\\C:` is a root; `\\\\nas` has no share) or a device path is never
    inside, and neither is anything under a folder that is a root itself (a copy's folder is never a drive or a share;
    the engine refuses one). On macOS and Linux: an absolute path with no `..` name (the engine's `change_path` refuses
    one too; S0161, M1b security red team F1), compared component by component. Before S0131 the POSIX rule ran on
    Windows too, where no file was ever inside (BL-0295)."""
    if platform == "win32":
        f, p = windows_paths.split(folder), windows_paths.split(path)
        if f is None or p is None or len(f) < 2:
            return False
        return ordinal_upper(f[0]) == ordinal_upper(p[0]) and p[1 : len(f)] == f[1:]
    if not (folder.startswith("/") and path.startswith("/")) or ".." in (folder + "/" + path).split("/"):
        return False  # a `..` name, as on Windows: `_where_written` keeps one below a folder not made yet (S0161)
    return posixpath.commonpath([folder, path]) == folder


def promotion_refusal(plan: WritePlan, target: WriteTarget) -> DomainError | None:
    """Rule 6, the early look (the module's docstring): on a workspace with no test-copy mark, None when the mutator
    is promoted; on a test copy, whatever the mutator (S0281 round 1, V1, RT-F2: promotion lifts only the refusal on
    an unmarked workspace, never a copy's confinement), None when every file of the plan, resolved through links
    (where the save writes it), lies inside the copy's folder at the mark's recorded path (never resolved here: S0117
    round 2); else `UNPROMOTED_MUTATOR_ON_REAL_LEDGER`. A resolution that fails (a missing file, a loop) refuses
    (INV-22). The engine checks it again when it writes."""
    refused = error(ErrorCode.UNPROMOTED_MUTATOR_ON_REAL_LEDGER, UnpromotedDetails(plan.mutator))
    if target.copy is None:
        return None if plan.mutator in PROMOTED else refused
    folder = target.copy.path
    try:
        for f in plan.files:
            if not is_inside(folder, _where_written(f.path)):
                return refused
    except (OSError, ValueError):
        return refused
    return None


# -- the preview ------------------------------------------------------------------------------------------------------

type Guard = Callable[[tuple[PreviewError, ...]], tuple[BrokenBalance, ...] | DomainError]
"""The reconciled-balance guard an operation hands the preview (S0239; `app.ops.guard.breaks_reconciled` bound to the
reader of the generation it pinned, the preview's baseline): the balances the new errors break, or the refusal of a
baseline that cannot be read. This layer never imports the rule (`app.ops` is above it)."""

type Advise = Callable[[tuple[PreviewPad, ...]], tuple[PreviewError, ...] | DomainError]
"""A propose's own advice on its plan (S2000; owner, 2026-12-16: "Advice, 'Save anyway?' (Recommended)", "Ask
Beancount, then refuse/advise (Recommended)" and, round 3, "Warn from Beancount's own pad entries (Recommended)"):
given what the plan's pads fill in the engine's load of the plan (protocol v7, `PreviewPad`), Finzytrack's advice
(each `PreviewError.advice` true), listed after the engine's new errors so its key is bound in the hash and the apply
asks for it as for any new error; or a refusal, which keeps no plan (a pad that would fill a security)."""

type Kinds = Callable[[tuple[str, ...]], tuple[tuple[str, AccountKind], ...] | DomainError]
"""The accounts' kinds an operation hands the preview (S0256; the mirror of the generation it pinned, as the guard's):
for the names asked, each one's canonical kind (ADR-0024) by name, a name of no known kind left out, or the refusal of
a mirror that cannot be read. Kept in the plan for the trail's record."""

type Summary = Callable[[tuple[PreviewEntry, ...] | None], str]
"""A propose's summary from the entries the kept plan lists (S1013 round 1, V1: what the engine changes, never what
was asked), bound into the plan's hash in place of `Binding.summary`."""


def submit_preview(
    services: WriteServices,
    target: WriteTarget,
    generation: int,
    mutator: str,
    request: Mapping[str, object],
    binding: Binding = NO_BINDING,
    guard: Guard | None = None,
    kinds: Kinds | None = None,
    advise: Advise | None = None,
    summary: Summary | None = None,
) -> JobTicket | Failed:
    """Queue the preview of `mutator`'s `request`, resolved on the published generation `generation`. Its value is
    `Previewed` (the plan kept in the store) or `NotPrepared(error)` (`app.platform.engine_jobs.preview`; an engine
    plan that breaks rule 5 is `NotPrepared` too, and never kept). `binding`: what the propose shows beside the files
    (its operation, proposer, reason and summary, S0238); the engine's net effect and entries join it here, so the
    preview hash binds every one (shared-layer §2.4 item 2); the entries only while the record the apply would write
    with them fits (`app.workspaces.records.keeps_list`; S0268 round 1, F5), else none; a plan whose record passes
    the bound even without them is refused, `CHANGE_TOO_LARGE` (an undo's `UNDO_TOO_LARGE`), and not kept
    (`records.too_large`; S1060, BL-1137). `guard` (S0239): run on the
    engine's new errors before the plan is kept, its list bound in the plan; its refusal keeps no plan; with none the
    plan's list is None ("not checked", never answered as a `Proposal`). `kinds` (S0256): run after the guard on the
    accounts of the net effect and of the broken balances, its answer kept beside the plan (`WritePlan.account_kinds`)
    with the new errors' texts; its refusal keeps no plan; with none no kind is kept. `advise` (S2000): run on what the
    plan's pads fill (protocol v7), its advice listed after the engine's new errors (`Advise`); its refusal keeps no
    plan. `summary` (S1013 round 1): the summary made from the entries the kept plan lists (with none,
    `binding.summary`)."""

    def keep(prepared: Prepared) -> Previewed | NotPrepared:
        breaks = None if guard is None else guard(prepared.new_errors)  # Beancount's errors only
        if isinstance(breaks, DomainError):
            return NotPrepared(breaks)
        advice = () if advise is None else advise(prepared.pads)
        if isinstance(advice, DomainError):
            return NotPrepared(advice)
        new_errors = (*prepared.new_errors, *advice)  # the propose's advice, acknowledged as the errors are (S2000)
        names = tuple(sorted({d.account for d in prepared.net_effect} | {b.account for b in breaks or ()}))
        kept_kinds = () if kinds is None else kinds(names)
        if isinstance(kept_kinds, DomainError):
            return NotPrepared(kept_kinds)
        files = tuple(PlannedFile(f.path, f.pre, f.post, f.text, f.splices) for f in prepared.files)
        plan_id = PlanId(services.ids.new_id())
        made_at = services.clock.now()

        def made(entries: tuple[PreviewEntry, ...] | None) -> WritePlan:
            return new_plan(
                plan_id=plan_id,
                workspace=target.workspace,
                root=target.root,
                mutator=mutator,
                generation=generation,
                fingerprint=prepared.fingerprint,
                files=files,
                new_error_keys=tuple(e.key for e in new_errors),
                made_at=made_at,
                binding=Binding(
                    op=binding.op,
                    proposer=binding.proposer,
                    reason=binding.reason,
                    summary=binding.summary if summary is None else summary(entries),
                    net_effect=prepared.net_effect,  # the engine's: never the caller's
                    entries=entries,
                    source_files=binding.source_files,
                    breaks_reconciled=breaks,
                    undoes=binding.undoes,  # S0267; kept in both builds, with the list and without (BL-0401's trap)
                    undoing=binding.undoing,
                    review_reasons=binding.review_reasons,  # S1013 round 1: the reasons the propose bound
                ),
                new_errors=new_errors,
                account_kinds=kept_kinds,
            )

        plan = made(prepared.entries)
        if not keeps_list(plan, target.lineage):  # S0268 round 1, F5: the save never fails because of the list
            plan = made(None)
        problem = plan_problems(plan)
        if problem is not None:
            return NotPrepared(problem)
        if plan.binding.entries is None and too_large(plan, target.lineage):  # a kept list was measured to fit
            too_large_code = ErrorCode.UNDO_TOO_LARGE if plan.binding.undoes else ErrorCode.CHANGE_TOO_LARGE
            return NotPrepared(error(too_large_code))  # S1060 (BL-1137): refused here, not after review
        services.plans.add(plan)
        large = tuple(f.path for f in prepared.files if is_large(f.pre_size, f.text))
        return Previewed(
            plan.plan_id,
            plan.preview_hash,
            files,
            new_errors,
            prepared.errors,
            large,
            tuple(f.splices for f in prepared.files),
            prepared.net_effect,
            plan.binding.entries,
            breaks,
            services.plans.expires_at(plan),
            prepared.pads,
        )

    where = PreviewTarget(target.workspace, target.root, target.lineage, target.app_local_data)
    return submit_preview_job(
        services.jobs, where, PreviewOrder(generation, mutator, request), keep, clock=services.clock
    )


@dataclass(frozen=True, slots=True)
class WorkspacePreviews:
    """How an operation's propose plans a change in the open workspace (S0236; shared-layer §2.4 item 1): the user
    container's write services and the app's folders, which the composition root gives each open workspace's container
    (`app.workspaces.containers.WorkspaceContainer.preview`). The target is built here from the sidecar's own state,
    never from a request, with no test-copy mark (none exists before M3): a propose writes nothing either way.

    **At most one AI preview at a time** (S0236 round 1, security red team SR-F1; shared-layer §4.2): the engine runs
    one job at a time, so agents proposing in a loop would keep the window's jobs waiting behind theirs (four agents at
    54k entries held the focus check about 18 s). An agent's or the assistant's preview takes `ai_slot` without waiting;
    while another AI preview is queued or running it answers `BUSY` (retryable) at once, with nothing queued, so the
    window waits behind at most one AI preview. The window's own previews never take the slot."""

    services: WriteServices
    app_local_data: Path
    app_cache: Path
    ai_slot: threading.Lock = field(default_factory=threading.Lock, compare=False)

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
    ) -> Previewed | DomainError:
        """Queue the preview on `generation` and wait for it (blocking: a worker thread, EP-25): the kept plan, or the
        refusal (`NotPrepared`'s, the queue's, `BUSY` for an AI caller while another AI preview runs, or `INTERNAL` for
        an answer that is neither). `binding`: what the propose shows, bound into the plan's hash (S0238); `guard`: the
        reconciled-balance guard (S0239, `submit_preview`); `kinds`: the accounts' kinds (S0256, `submit_preview`);
        `advise`: the propose's own advice (S2000, `submit_preview`)."""
        if ledger.lineage is None:
            return error(ErrorCode.INTERNAL)  # an open without a lineage serves no write (a wiring bug, fail closed)
        if not ai:
            return self._preview(
                key, ledger.root, ledger.lineage, generation, mutator, request, binding, guard, kinds, advise, summary
            )
        if not self.ai_slot.acquire(blocking=False):
            return error(ErrorCode.BUSY)
        try:
            return self._preview(
                key, ledger.root, ledger.lineage, generation, mutator, request, binding, guard, kinds, advise, summary
            )
        finally:
            self.ai_slot.release()

    def check_plan(
        self,
        key: str,
        ledger: OpenedLedger,
        generation: int,
        mutator: str,
        request: Mapping[str, object],
        *,
        ai: bool = False,
    ) -> DomainError | None:
        """Queue the preview on `generation`, wait for it and **keep no plan** (S1074 fix round 2: the propose's
        search for the transaction an engine refusal names, `app.transactions.propose`): None when the engine plans the
        request, else the refusal (`NotPrepared`'s, the queue's, or `INTERNAL` for an answer that is neither). The
        plan store is never touched, so a search never pushes out a plan the user reviews. `ai`: an AI caller's check
        takes the AI slot as its preview does (S1074 fix round 3, V3-1): `BUSY` at once while another AI preview
        runs."""
        if ledger.lineage is None:
            return error(ErrorCode.INTERNAL)  # an open without a lineage serves no write (a wiring bug, fail closed)
        if not ai:
            return self._check_plan(key, ledger.lineage, ledger.root, generation, mutator, request)
        if not self.ai_slot.acquire(blocking=False):
            return error(ErrorCode.BUSY)
        try:
            return self._check_plan(key, ledger.lineage, ledger.root, generation, mutator, request)
        finally:
            self.ai_slot.release()

    def _check_plan(
        self, key: str, lineage: str, root: str, generation: int, mutator: str, request: Mapping[str, object]
    ) -> DomainError | None:
        where = PreviewTarget(key, root, lineage, self.app_local_data)
        ticket = submit_preview_job(
            self.services.jobs, where, PreviewOrder(generation, mutator, request), clock=self.services.clock
        )
        if isinstance(ticket, Failed):
            return ticket.error
        match ticket.wait():
            case Failed(error=refused):
                return refused
            case Done(value=NotPrepared(error=refused)):
                return refused
            case Done(value=Prepared()):
                return None
            case _:  # no outcome, or a value of another kind: a bug of ours (INV-22)
                return error(ErrorCode.INTERNAL)

    def _preview(
        self,
        key: str,
        root: str,
        lineage: str,
        generation: int,
        mutator: str,
        request: Mapping[str, object],
        binding: Binding,
        guard: Guard | None,
        kinds: Kinds | None = None,
        advise: Advise | None = None,
        summary: Summary | None = None,
    ) -> Previewed | DomainError:
        target = WriteTarget(key, root, lineage, self.app_local_data, self.app_cache)
        ticket = submit_preview(
            self.services, target, generation, mutator, request, binding, guard, kinds, advise, summary
        )
        if isinstance(ticket, Failed):
            return ticket.error
        out = ticket.wait()
        match out:
            case Failed(error=refused):
                return refused
            case Done(value=Previewed() as kept):
                return kept
            case Done(value=NotPrepared(error=refused)):
                return refused
            case _:  # no outcome, or a value of another kind: a bug of ours (INV-22)
                return error(ErrorCode.INTERNAL)


# -- the confirm ------------------------------------------------------------------------------------------------------


def _refused(code: ErrorCode, details: object | None = None) -> NotDone:
    return NotDone(error(code, details))


def confirm_checks(
    services: WriteServices,
    target: WriteTarget,
    plan_id: str,
    preview_hash: str,
    *,
    acknowledged: frozenset[str],
) -> WritePlan | NotDone:
    """The confirm's checks before the queue (the module's docstring, in its order: the plan, its root, its hash, its
    files, the guard, the acknowledgements): the plan when every one passes, else `NotDone(error)`. Nothing is queued
    or changed (S0238: `changes.apply` runs them as they are)."""
    plan = services.plans.find(target.workspace, plan_id)
    if plan is None:
        return _refused(plan_gone(services, target, plan_id))
    if plan.root != target.root:
        return _refused(ErrorCode.PLAN_EXPIRED)
    if plan.preview_hash != preview_hash:
        return _refused(ErrorCode.PREVIEW_STALE)
    problem = plan_problems(plan)
    if problem is None:
        problem = promotion_refusal(plan, target)
    if problem is not None:
        return NotDone(problem)
    listed = tuple(dict.fromkeys(plan.new_error_keys))
    if acknowledged and not listed:
        return _refused(ErrorCode.ACK_UNEXPECTED)
    if acknowledged != frozenset(listed):
        return _refused(ErrorCode.ACK_REQUIRED, AckRequiredDetails(error_keys=listed))
    return plan


def submit_confirm(
    services: WriteServices,
    target: WriteTarget,
    plan_id: str,
    preview_hash: str,
    *,
    acknowledged: frozenset[str],
) -> JobTicket | Failed | NotDone:
    """Confirm a kept plan (the module's docstring): `NotDone(error)` for a refusal before the queue, `Failed` when
    the queue refuses the job, else the save job's ticket, whose value is the save's (`Saved` or `NotDone`)."""
    plan = confirm_checks(services, target, plan_id, preview_hash, acknowledged=acknowledged)
    if isinstance(plan, NotDone):
        return plan
    confine = confinement(plan, target)
    return services.jobs.submit(save_spec(target.workspace), _confirm_work(services, target, plan, confine))


def plan_gone(services: WriteServices, target: WriteTarget, plan_id: str) -> ErrorCode:
    """Rule 2 and the truth of "not saved" (S0117 rounds 1 to 3, red team RT-F2, RT2-F2, verifier V-R3-5): a plan this
    session saw confirmed is `PLAN_ALREADY_CONFIRMED`; one let go unconfirmed (expired, pushed out, dropped by a
    switch) or another workspace's is `PLAN_EXPIRED` (preview again); an id the store does not know (an earlier run of
    the app, or long ago) is `PLAN_UNKNOWN`, whose words ask the user to check the ledger first (`changes.apply` first
    looks such a plan up in the activity trail: `app.workspaces.applies`, step 2b)."""
    match services.plans.fate(target.workspace, plan_id):
        case "used":
            return ErrorCode.PLAN_ALREADY_CONFIRMED
        case "gone":
            return ErrorCode.PLAN_EXPIRED
        case "unknown":
            return ErrorCode.PLAN_UNKNOWN


def confinement(plan: WritePlan, target: WriteTarget) -> SaveConfine | None:
    """What the engine's save must stay in (S0117 rounds 1 and 2; owner, 2026-11-14: "Go with (2), fix it now", then
    "3"), for a plan `promotion_refusal` let through: on a test copy, every mutator's save, promoted or not, is
    confined to the copy's folder exactly as its mark recorded it (path and identity, the same value the guard read;
    nothing resolved here), which the engine's writer checks after the gate (S0281 round 1, V1, RT-F2: else a link to
    a real ledger swapped into the copy would be written through, S0117's RT-F1); on a workspace with no mark, only a
    promoted mutator's save gets here, not confined (None: a real ledger may include files outside its root's folder,
    and its plan's fingerprint is the gate's to check)."""
    if target.copy is None:
        if plan.mutator not in PROMOTED:  # `promotion_refusal` refused it: never reached
            msg = "an unpromoted mutator's plan without a test copy reached the save"
            raise ValueError(msg)
        return None
    m = target.copy
    return SaveConfine(m.path, m.volume, m.fs_type, m.born)


def save_request(
    services: WriteServices, target: WriteTarget, plan: WritePlan, confine: SaveConfine | None
) -> SaveRequest:
    """The engine's save request for a confirmed plan: exactly its files and texts (rule 1)."""
    return SaveRequest(
        session=services.session,
        workspace_key=target.workspace,
        lineage=target.lineage,
        root=plan.root,
        changes=tuple(ChangeText(f.path, f.pre, f.text) for f in plan.files),
        fingerprint=plan.fingerprint,
        app_local_data=target.app_local_data,
        confine=confine,
    )


def _confirm_work(services: WriteServices, target: WriteTarget, plan: WritePlan, confine: SaveConfine | None) -> Work:
    request = save_request(services, target, plan, confine)

    # §6.1 step 10 (ADR-0068 D1) and the gate's `mirror_stale` (BL-0255), as `save.submit_save` queues it
    save = save_work(request, queue_rebuild=rebuild_submitter(services.jobs, target.workspace, services.clock))

    def work(ctx: JobContext) -> WorkResult:
        if services.plans.take(target.workspace, plan.plan_id) is not plan:  # used, expired, let go or dropped
            return WorkResult(_refused(plan_gone(services, target, plan.plan_id)), ran_user_code=False)
        if services.published_generation(target) != plan.generation:
            return WorkResult(_refused(ErrorCode.PREVIEW_STALE), ran_user_code=False)
        return save(ctx)

    return work
