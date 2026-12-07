"""Settling a change a crash left `unknown`, at open, after recovery (S0259, BL-0423; `design/specs/shared-layer.md`
§3.2; owner, 2026-12-07, in session: "Journal entry (Recommended)"; INV-22, INV-32, INV-13; ADR-0054).

A change whose pending record has no outcome record is one a stop cut off (the process, the engine or the computer
stopped during its save) or one whose ending could not tell (an `unknown` ending writes no outcome record since S0259,
S0244's F-C: a record is created once, so an `unknown` one could never be settled). At the next open of its
workspace, after recover-all has finished or undone every unfinished save (INV-32), `TrailSettler` asks each such
change's **save's own journal entry**, named by the record's `journal_tag` `<session>-<job>`, through the engine's
`save_outcome` (engine-jobs §6.6, the reading the save job itself makes after an engine death; the sidecar reads no
journal, ADR-0054), and writes the outcome record the entry proves (`journal_settles`):

- `.closed` (the save finished): `applied`;
- `.resolved` (its rollback or recovery undid it): `not_applied` with `CHANGE_NOT_SAVED`, the code the save job
  records for the same answer;
- no entry, or a `.part` (it never started writing; recover-all removes a `.part`): `not_applied` only when **no later
  change exists** (`Unsettled.followed`) **and the engine found every file of the change at its bytes before**
  (`save_outcome`'s re-hash, `unchanged`). The engine keeps the newest 16 entries of each kind
  (`core.history.KEEP`; S0244's F-E), so with later saves an entry may be gone, and "no entry" then proves nothing; a
  change set aside may be a later one (its place is not read), so a set-aside folder that holds a change, or cannot
  be told, counts too. An entry or the whole journal folder removed from outside after the save finished also reads
  "no entry" (round 1, the red team's RT-2), with the files at their bytes after, so the files must agree;
- `.open`, `.kept` (recovery kept the save unfinished), an entry that cannot be read, or an entry of the save's name in
  a state this build does not know (a newer app's; the engine reads it `unknown`, round 1, RT-1): stays `unknown`.

The entry describes the save itself, so an outside edit made since (allowed while Finzytrack is closed, ADR-0063
amendment) cannot make it lie: the files never decide (the owner's choice over S0244's S1, which compared each file
with the change's hashes and could say "not saved" for a saved change put back by `git restore`; the answered note
`design/inbox/answered/20261207-settling-evidence.md`); they only hold back a "not saved" that a missing entry alone
would say. A retried save (S0244's F-D) is told truthfully: the
cut-off one is settled at the open before the retry exists, and each save has its own entry.

**Which changes:** a readable pending record (format 1 or 2; a newer build's is never settled) with no outcome record
of any kind, whose change this session's memory does not hold in flight (`queued`, `started`, `pending`) or ended
with a status it told (an ended `unknown` is settled: an engine death in a session that went on, then a Reopen), whose
journal name the engine takes (`[a-z0-9_]{1,64}` on both sides of the first `-`), and which names at least one file.
**Nothing is settled from a trail not read whole** (a record that cannot be read, damaged or for a reason that may
pass, an outcome alone; logged `not_whole`) or one whose folder cannot be listed (`unreadable`), as the trim
(S0244): no "later change" is ever judged from part of the trail.

**Where it runs** (`app.platform.engine_jobs.opening`, `Settle`): inside the open job, once the open's key is known
and has passed the block check, before the engine's `open`: that engine has run no user code yet, and the open job
runs inside the boot's or the switch's window, after recover-all and before any job of the workspace, so no save
races it. The scan and the engine's answers hold no lock; each write holds the trail's lock (`ChangeMemory.records`)
and reads the change again first, so an outcome is never made over one written meanwhile or beside a pending record
gone meanwhile (an outcome alone would be damage). The writer creates the record once (an existing name refuses).

**Failures** never settle on a guess: an engine refusal or an answer that breaks the protocol leaves that change
`unknown` and the next is asked; a write that fails is logged (`failed`, the errno's name) and that change stays
`unknown`; any other exception is a bug of ours, logged `internal`; none of them refuses the open. **An engine failure**
(a death, a protocol violation) stops settling, and the job's engine is lost, so that open ends with it (a waited-for
read whose engine died is `ENGINE_STOPPED` with Try again, engine-jobs §5.3; round 1, the verifier's F1): the
workspace is then remembered for the session (`ChangeMemory.stop_settling`), so its next open, the Try again
included, settles nothing and opens, and a death that repeats there never keeps it closed. The call is sent uncounted
(no stop toward the client's restart bound). A Cancel or a quit is no failure of settling.

**Every save of a change has its trail record** (the premise of "no later change"; the verifier's round 1): the
save job is queued only by `WorkspaceApplies.apply`, after its pending record, and by `writes.submit_confirm`, which
no product module calls (`test_every_save_job_the_product_queues_is_an_apply_with_its_trail_record`). A new save path
writes its pending record first, or "no entry" would settle a change a later, unrecorded save followed.

Lines are counts and reasons only (INV-23): `trail.settled {applied, not_applied, left}` when a change was asked,
`trail.not_settled {why, errno}`.

Stated limits: a change whose entry the engine's history trim removed before the next open (16 or more later saves:
only after an engine death in a session that went on saving) stays `unknown`, and so does one recovery kept
unfinished (`.kept`); a change set aside, or one beside a set-aside change, with no entry stays `unknown`; a save that
never reached its journal stays `unknown` when its files were edited since (outside, while closed) or cannot be read;
after an engine failure while settling, that open ends with Try again once and the workspace's changes stay `unknown`
until the next start; an entry removed from outside together with every file put back at its bytes before (two edits
of Finzytrack's own app folder and the ledger, ADR-0062) would still read "not saved"; an entry named `<name>.<a>.<b>`
is not read as the save's (the engine's `journal.parse_file_name` shape); a second Finzytrack on the same app folder
is refused at its start (the instance lock), and a newer build's records are never settled.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from app.platform.clock import Clock
from app.platform.engine import EngineFailure, EngineRefusal, RecordSeen
from app.platform.engine_jobs.scheduler import JobContext
from app.platform.engine_protocol import Violation, decode_save_outcome
from app.platform.errors import ErrorCode
from app.platform.observability.events import TRAIL_NOT_SETTLED, TRAIL_SETTLED
from app.platform.trail import (
    Newer,
    OutcomeRecord,
    PendingRecord,
    RecordedFile,
    ScannedChange,
    Settled,
    TrailStore,
    TrailUnavailableError,
    Unreadable,
    damaged,
    is_passing,
)
from app.workspaces.applies import ChangeMemory, Phase

__all__ = ["SettleFacts", "TrailSettler", "Unsettled", "journal_settles", "settle_facts", "unsettled"]

JOURNAL_PART: Final = re.compile(r"[a-z0-9_]{1,64}")
"""A session or a job part of a save's journal name, as the engine's protocol takes it (`SessionId`, `JobName`)."""


def journal_settles(record: RecordSeen, *, followed: bool, unchanged: bool | None) -> tuple[Settled, str | None] | None:
    """The outcome a save's journal entry proves (the module's docstring), or None when it proves none (`unknown`).
    `followed`: a later change may exist, so a missing entry may be one the engine's history trim removed;
    `unchanged`: the engine found every file of the change at its bytes before (`save_outcome`'s re-hash), which a
    missing entry needs too (S0259 round 1, RT-2: an entry or a journal folder removed from outside, its save
    finished, leaves the files at their bytes after)."""
    match record:
        case "closed":
            return "applied", None
        case "resolved":
            return "not_applied", ErrorCode.CHANGE_NOT_SAVED
        case "none" | "part" if not followed and unchanged is True:
            return "not_applied", ErrorCode.CHANGE_NOT_SAVED
        case _:
            return None


@dataclass(frozen=True, slots=True)
class SettleFacts:
    """What settling needs of one scanned change, so the scan holds no record: its place (None unless its pending
    record reads, in a known format or a newer one's envelope), whether it was read whole, and for a readable pending
    record with no outcome record its files and its save's journal name (else None)."""

    change_id: str
    seq: int | None
    whole: bool
    files: tuple[RecordedFile, ...] | None
    tag: str | None


def settle_facts(c: ScannedChange) -> SettleFacts:
    """`c` as settling sees it (`SettleFacts`)."""
    whole = not (is_passing(c.pending) or is_passing(c.outcome) or damaged(c))
    if not whole:
        return SettleFacts(c.change_id, None, False, None, None)
    if isinstance(c.pending, PendingRecord):
        alone = c.outcome is None
        files, tag = (c.pending.files, c.pending.journal_tag) if alone else (None, None)
        return SettleFacts(c.change_id, c.pending.seq, True, files, tag)
    seq = c.pending.seq if isinstance(c.pending, Newer) else None
    return SettleFacts(c.change_id, seq, True, None, None)


@dataclass(frozen=True, slots=True)
class Unsettled:
    """A change to ask its save's journal entry: its id, its save's session and job, its files (the engine's
    `save_outcome` takes them with their hashes before), and whether a later change may exist (`followed`)."""

    change_id: str
    session: str
    job: str
    files: tuple[RecordedFile, ...]
    followed: bool


type Seen = Callable[[str], tuple[Phase, Settled | None, str | None] | None]


def _journal_name(tag: str) -> tuple[str, str] | None:
    session, sep, job = tag.partition("-")
    if not sep or JOURNAL_PART.fullmatch(session) is None or JOURNAL_PART.fullmatch(job) is None:
        return None
    return session, job


def _settleable(seen: tuple[Phase, Settled | None, str | None] | None) -> bool:
    """Not in flight in this session, and not ended with a status the memory tells (an ended `unknown` is asked)."""
    return seen is None or (seen[0] == "ended" and seen[1] == "unknown")


def unsettled(facts: Sequence[SettleFacts], seen: Seen, set_aside: int | None) -> tuple[Unsettled, ...] | None:
    """The changes to ask, in their place's order (the module's "Which changes"); None when a change was not read
    whole (nothing is settled then). `seen`: this session's memory of a change; `set_aside`: how many changes the
    set-aside folder holds (None: cannot be told)."""
    if not all(f.whole for f in facts):
        return None
    places = [f.seq for f in facts if f.seq is not None]
    out: list[Unsettled] = []
    for f in sorted(facts, key=lambda f: (f.seq or 0, f.change_id)):
        if f.files is None or f.tag is None or f.seq is None or not f.files or not _settleable(seen(f.change_id)):
            continue
        name = _journal_name(f.tag)
        if name is None:
            continue
        followed = set_aside != 0 or any(p > f.seq for p in places)
        out.append(Unsettled(f.change_id, name[0], name[1], f.files, followed))
    return tuple(out)


@dataclass(frozen=True, slots=True)
class TrailSettler:
    """The open's settling of a workspace's trail (the module's docstring; `app.platform.engine_jobs.opening.Settle`):
    the trail, this session's change memory (its lock is the trail's), the clock of the outcome's time and the app's
    machine-local folder the engine reads the journal under."""

    trail: TrailStore
    memory: ChangeMemory
    clock: Clock
    app_local_data: Path

    def __call__(self, ctx: JobContext, key: str) -> None:
        """Settle what the trail of `key` proves (the module's docstring); never raises."""
        try:
            self._settle(ctx, key)
        except Exception:  # noqa: BLE001 (a bug of ours: nothing more is settled, the open goes on; INV-22)
            ctx.log(TRAIL_NOT_SETTLED, why="internal")

    def _settle(self, ctx: JobContext, key: str) -> None:
        if not self.memory.settles(key):
            return  # round 1 (F1): an engine failure here this session ended an open; this one opens unsettled
        read = self.trail.scan(key, settle_facts)
        if isinstance(read, Unreadable):
            ctx.log(TRAIL_NOT_SETTLED, why="unreadable")
            return
        todo = unsettled(read, lambda c: self.memory.get(key, c), self._set_aside(key, read))
        if todo is None:
            ctx.log(TRAIL_NOT_SETTLED, why="not_whole")
            return
        if not todo:
            return
        counts = {"applied": 0, "not_applied": 0}
        left = 0
        for n, u in enumerate(todo):
            # uncounted: a death here is no stop toward the client's bound (round 1, F1), as the rebuild's
            answer = ctx.call("save_outcome", self._params(key, u), counted=False)
            if isinstance(answer, EngineFailure):
                # round 1 (F1): the job's engine is lost, so this open ends with it (a death of an open's engine is
                # `ENGINE_STOPPED` with Try again, engine-jobs §5.3); the workspace's next opens this session settle
                # nothing, so a death that repeats here never keeps it from opening
                if answer.kind not in ("cancelled", "closed"):  # a Cancel or a quit is no failure of settling
                    self.memory.stop_settling(key)
                ctx.log(TRAIL_NOT_SETTLED, why="engine")
                left += len(todo) - n
                break
            facts = None if isinstance(answer, EngineRefusal) else decode_save_outcome(answer)
            settled = (
                None
                if facts is None or isinstance(facts, Violation)
                else journal_settles(facts.record, followed=u.followed, unchanged=facts.unchanged)
            )
            if settled is None or not self._write(ctx, key, u.change_id, settled):
                left += 1
                continue
            counts[settled[0]] += 1
        ctx.log(TRAIL_SETTLED, applied=counts["applied"], not_applied=counts["not_applied"], left=left)

    def _set_aside(self, key: str, read: Sequence[SettleFacts]) -> int | None:
        """How many changes the set-aside holds, asked only when a change may be settled (one listing less at most
        opens)."""
        if not any(f.files for f in read):
            return 0
        return self.trail.set_aside_count(key)

    def _params(self, key: str, u: Unsettled) -> dict[str, object]:
        return {
            "app_local_data": str(self.app_local_data),
            "workspace_key": key,
            "session": u.session,
            "job": u.job,
            "targets": [{"path": f.path, "pre": f.pre_sha} for f in u.files],
        }

    def _write(self, ctx: JobContext, key: str, change_id: str, settled: tuple[Settled, str | None]) -> bool:
        """The outcome record, under the trail's lock, only beside the change's pending record and where no outcome
        is (read again first); True when it was written."""
        with self.memory.records():
            now = self.trail.read(key, change_id)
            if not isinstance(now.pending, PendingRecord) or now.outcome is not None:
                return False
            try:
                self.trail.write_outcome(key, OutcomeRecord(change_id, self.clock.now(), settled[0], settled[1]))
            except TrailUnavailableError as e:
                ctx.log(TRAIL_NOT_SETTLED, why="failed", errno=e.errno_name.lower())
                return False
        return True
