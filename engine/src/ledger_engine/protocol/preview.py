"""The preview's op on the protocol (S0116; `design/specs/engine-jobs.md` §2's `preview`, §5.1, §7): plain data in and
out of `ledger_engine.ledger.preview`. The server answers it only in an engine that holds the engine lock: it reads
ledger files, the mirror and the journals (engine/CLAUDE.md: a new op that reads ledger or journal files sets
`OpSpec.needs_engine_lock`), so no save of ours runs beside it. It writes nothing, so it does not check the app
folder's identity (`writes_app_folder` stays false, as for the `open`).

- `preview` (`preview.run`): the published generation `generation` as the baseline, the ledger's files read, the
  mutator's producer, the contract's prepare, the re-check. A `not_fresh` answer whose generation has a stamp of this
  ledger carries it in `fingerprint`, the hint for the rebuild the sidecar queues (S0118, BL-0255). It runs the
  ledger's plugins: the sidecar retires its engine after it. `app_local_data` must be the folder of this engine's
  lock (as for the save).

Any `OSError` (a ledger file that cannot be read) reaches the server as `engine.internal`: the preview did not run to
a result.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final, Protocol

from pydantic import TypeAdapter, ValidationError

from ledger_engine.fs.pathmodel import host
from ledger_engine.fs.this_os import for_this_os
from ledger_engine.kernel.ledger_set import encode
from ledger_engine.ledger import contract, preview
from ledger_engine.ledger.core import effect, import_commit
from ledger_engine.protocol.messages import (
    AnyPreviewEntry,
    ImportCommitRequest,
    Message,
    PreviewBalance,
    PreviewChangedEntry,
    PreviewDelta,
    PreviewEntry,
    PreviewError,
    PreviewFile,
    PreviewOld,
    PreviewPad,
    PreviewParams,
    PreviewPosting,
    PreviewResult,
    PreviewSplice,
)
from ledger_engine.protocol.rebuild import Publisher
from ledger_engine.protocol.recovery import BadParamsError, app_local_data_of
from ledger_engine.protocol.save import app_cache_of, engine_build

TABLE: Final = "engine.preview"
TYPE_CHARS: Final = 128  # `PreviewError.type`
TABLE_VERSION: Final = 7  # 1 (S0116): the baseline, the producer, the contract's prepare, the re-check; 2 (S0118):
# a `not_fresh` answer carries the generation's stamp of this ledger as the rebuild's hint; 3 (S0192 round 1, F1): a
# load's `reason` by its protocol name (`LOAD_REASONS`), in the answer and the decision alike; 4 (S0235): the plan's
# effect (protocol v3), its counts in the decision (`net_effect`, `entries`: how many, never what); 5 (S0262): how many
# later changes an undo's refusal names (`later`); 6 (S0268): `entries` counts the removed and changed entries too
# (protocol v6), still how many, never what; 7 (S2000 round 3): how many fills the plan's pads make (`pads`,
# protocol v7), never what
MAX_LIST_BYTES: Final = 32 * 1024 * 1024
"""The largest list of entries a preview sends, measured as it is sent (its JSON in UTF-8); over it `entries` is null,
never a cut list (owner, 2026-12-08, policy 3; S0268 round 1, F5: bytes, not a number of entries). The change's
record (the sidecar's `trail.MAX_RECORD_BYTES`, the same 32 MiB) could never hold a larger one, so it is never built
into the answer, whose line guard (`MAX_LINE_BYTES`, 256 MiB) stays far away. The sidecar then keeps the list only
while the change's whole record fits (`app.workspaces.records`)."""
_LIST: Final = TypeAdapter(list[AnyPreviewEntry])
LOAD_REASONS: Final[dict[str, str]] = {
    "encrypted": "encrypted",
    "not-reached": "not_reached",
    "read-refused": "read_refused",
    "plugin-refused": "plugin_refused",
    "pythonpath-refused": "pythonpath_refused",
    "documents-refused": "documents_refused",
    "number-failed": "number_failed",
    "beancount-failed": "beancount_failed",
}
"""The load's refusals (`overlay.RefusalReason`) by their protocol names, as the open's and the rebuild's (`REFUSAL`):
lower-case words joined by `_`, which the sidecar's decision log writes as themselves (engine-jobs §12)."""


class PreviewJob(Publisher, Protocol):
    def progress(self, phase: preview.Phase) -> None: ...


def _abs(path: str | None) -> str | None:
    """A path the answer may name (`AbsPath`): a refusal's subject can be a plugin's name, which is not one."""
    return path if path is not None and host().is_absolute(path) else None


def _line(line: int | None) -> int | None:
    """A line the answer may name: Beancount and its plugins put some errors at line 0 or -1 (no line; S0116 round 1,
    F1), which are listed without one, never a reason to fail the answer."""
    return line if line is not None and line >= 1 else None


def _detail(r: contract.Refused) -> str:
    """The detail, led by the refusal's subject when it is not a path the answer can name (a plugin's name)."""
    if r.path is not None and _abs(r.path) is None:
        return f"{r.path}: {r.detail}"
    return r.detail


def _file(f: contract.PlannedFile) -> PreviewFile:
    splices = [PreviewSplice(start=s.start, end=s.end, old=s.old, new=s.new, at=s.at) for s in f.splices]
    return PreviewFile(path=f.path, pre=f.pre, post=f.post, text=f.text, pre_size=f.pre_size, splices=splices)


def _postings(legs: tuple[effect.Leg, ...]) -> list[PreviewPosting]:
    return [PreviewPosting(account=p.account, amount=p.amount, commodity=p.commodity) for p in legs]


def _old(o: effect.Old) -> PreviewOld:
    return PreviewOld(
        changed=list(o.changed),  # pyright: ignore[reportArgumentType] (`effect.FIELDS`, the protocol's `OldField`)
        date=None if o.date is None else o.date.isoformat(),
        flag=o.flag,
        payee=o.payee,
        narration=o.narration,
        tags=None if o.tags is None else list(o.tags),
        links=None if o.links is None else list(o.links),
        postings=None if o.postings is None else _postings(o.postings),
    )


def _entry(e: effect.Entry) -> PreviewEntry | PreviewChangedEntry:
    """A listed entry on the protocol (version 6): `old` exactly for a changed entry (else a fault of ours, INV-22)."""
    if (e.change == "changed") != (e.old is not None):
        msg = "an entry's values before do not go with what the plan does to it"
        raise ValueError(msg)
    if e.old is not None:
        return PreviewChangedEntry(
            change="changed",
            key_digest=e.key_digest,
            content_hash=e.content_hash,
            date=e.date.isoformat(),
            flag=e.flag,
            payee=e.payee,
            narration=e.narration,
            tags=list(e.tags),
            links=list(e.links),
            postings=_postings(e.postings),
            old=_old(e.old),
        )
    return PreviewEntry(
        change="removed" if e.change == "removed" else "added",
        key_digest=e.key_digest,
        content_hash=e.content_hash,
        date=e.date.isoformat(),
        flag=e.flag,
        payee=e.payee,
        narration=e.narration,
        tags=list(e.tags),
        links=list(e.links),
        postings=_postings(e.postings),
        old=None,
    )


def _effect(p: contract.Prepared) -> tuple[list[PreviewDelta], list[PreviewEntry | PreviewChangedEntry] | None]:
    """A prepared plan's effect (version 3). The preview always gives prepare the generation's balances, so a plan
    without its `net_effect` is a fault of ours, never answered as "no change" (INV-22). A list over `MAX_LIST_BYTES`
    is null."""
    if p.net_effect is None:
        msg = "a prepared plan without its net effect"
        raise ValueError(msg)
    net = [PreviewDelta(account=d.account, commodity=d.commodity, delta=d.delta) for d in p.net_effect]
    if p.entries is None:
        return net, None
    entries = [_entry(e) for e in p.entries]
    return net, entries if len(_LIST.dump_json(entries)) <= MAX_LIST_BYTES else None


def result_of(a: preview.Answer) -> PreviewResult:
    p, r = a.prepared, a.refused
    net, entries = ([], None) if p is None else _effect(p)
    return PreviewResult(
        outcome=a.outcome,
        files=[] if p is None else [_file(f) for f in p.files],
        fingerprint=encode(p.fingerprint).decode("ascii")
        if p is not None
        else (None if a.hint is None else encode(a.hint).decode("ascii")),
        new_errors=[]
        if p is None
        else [
            PreviewError(
                key=e.key,
                type=e.type[:TYPE_CHARS],
                message=e.message,
                path=_abs(e.path),
                line=_line(e.line),
                account=e.account or None,
                date=None if e.date is None else e.date.isoformat(),
                balance=None
                if e.balance is None
                else PreviewBalance(
                    expected=e.balance.expected, actual=e.balance.actual, commodity=e.balance.commodity
                ),
            )
            for e in p.new_errors
        ],
        errors=0 if p is None else p.errors,
        step=None if r is None else r.step,
        reason=None if r is None else LOAD_REASONS.get(r.reason, r.reason),
        path=None if r is None else _abs(r.path),
        detail=None if r is None else _detail(r),
        line=None if r is None else _line(r.line),
        stale=a.stale,
        net_effect=net,
        entries=entries,
        later=[] if r is None else list(r.later),
        pads=[]
        if p is None
        else [
            PreviewPad(
                pad_date=f.pad_date.isoformat(),
                account=f.account,
                source=f.source,
                amount=f.amount,
                commodity=f.commodity,
                check_account=f.check_account,
                check_date=f.check_date.isoformat(),
                new_pad=f.new_pad,
                new_check=f.new_check,
            )
            for f in p.pads
        ],
    )


def import_request(r: ImportCommitRequest) -> import_commit.Request:
    """The wire's model as the core's plain value (the core imports no pydantic), field by field."""
    return import_commit.Request(
        tuple(
            import_commit.Draft(
                date=d.date,
                txn_date=d.txn_date,
                flag=d.flag,
                payee=d.payee,
                narration=d.narration,
                memo=d.memo,
                tags=tuple(d.tags),
                links=tuple(d.links),
                anchor=import_commit.Anchor(
                    account=d.anchor.account,
                    amount=d.anchor.amount,
                    currency=d.anchor.currency,
                    keys=tuple(d.anchor.keys),
                ),
                others=tuple(
                    import_commit.Other(account=o.account, amount=o.amount, currency=o.currency) for o in d.others
                ),
            )
            for d in r.drafts
        )
    )


def request_of(params: PreviewParams) -> preview.Request:
    """The mutator's request: read by its model when it has one (`messages.MUTATOR_REQUESTS`), else as sent. A request
    its model refuses is the sidecar's fault, `protocol.invalid_params`; the message names fields, never
    their values."""
    if params.mutator != import_commit.MUTATOR:
        return params.request
    try:
        return import_request(ImportCommitRequest.model_validate(params.request))
    except ValidationError as e:
        where = "; ".join(f"params.request.{'.'.join(map(str, x['loc']))}: {x['type']}" for x in e.errors()[:5])
        raise BadParamsError(where) from e


def run(params: Message, ctx: PreviewJob) -> Message:
    assert isinstance(params, PreviewParams)  # noqa: S101 (the handler's own params model)
    if params.workspace_key in (".", ".."):
        msg = "params.workspace_key: not a folder name"
        raise BadParamsError(msg)
    request = request_of(params)
    fs = for_this_os()
    where = preview.Where(
        app_cache=app_cache_of(ctx),
        workspace_key=params.workspace_key,
        app_local_data=app_local_data_of(fs, params.app_local_data, ctx),
        lineage=params.lineage,
        engine_build=engine_build(),
    )
    a = preview.run(preview.Ports(fs=fs), params.root, params.generation, params.mutator, request, where, ctx)
    out = result_of(a)
    inputs = {
        "files": len(out.files),
        "new_errors": len(out.new_errors),
        "errors": out.errors,
        "step": out.step,
        "reason": out.reason,
        "stale": out.stale,
        "net_effect": len(out.net_effect),
        "entries": None if out.entries is None else len(out.entries),
        "later": len(out.later),
        "pads": len(out.pads),
    }
    ctx.decide(TABLE, TABLE_VERSION, inputs, a.outcome)
    return out


PREVIEW_HANDLERS: Final[dict[str, Callable[[Message, PreviewJob], Message]]] = {"preview": run}
