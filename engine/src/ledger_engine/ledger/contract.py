"""The write-safety contract's prepare: an edit plan checked into a write plan, writing nothing (ADR-0008 steps 1, 2,
2b and 3, as amended by ADR-0067 and ADR-0068; ADR-0010; ARCHITECTURE.md §9.2 step 3; S0116).

`prepare(current, produced, root, baseline, policy)` takes the bytes of the ledger's files now (`current`, by
absolute, normalized path; or the `source_edit.Snapshot` of them the producer planned on, whose parses of those bytes
are then reused: one parse of the edited file for the producer, the splice and step 1), an edit producer's plan
and intended change (`Produced`), the ledger's root, the baseline's error keys (`entry_keys.error_keys`, the digests of
the keys of the `ledger_errors` of the published mirror generation the plan was made on; the `preview` job reads it,
`ledger.preview`) and the workspace's `LoadPolicy`. In order:
- `apply`: the paths absolute and normalized (the load names files so; else `path_not_normal`), then
  `source_edit.apply_edits` (its refusals by their own names: a stale plan, a file outside the plan, overlaps, ...);
- `parse` (step 1), `diff` (step 2), `spans` (step 2b): `semantic_diff`. Each of these refuses: they are integrity
  checks, which always block (ADR-0067 decision 1);
- `load` (step 3): the overlay load of the ledger with the candidate texts in place of their files (`overlay.load`,
  ADR-0010). A load that cannot run (`LoadRefused`: an encrypted file, the policy, Beancount's own load raising)
  refuses with the load's reason;
- `errors` (step 3): the candidate's errors keyed as the baseline is (`rows.error_rows` of `Loaded.reported`: each
  entry serialised once however many errors name it, S1022), and the
  ones the baseline lacks (as a multiset: a second copy of an old error is new) are the preview's list, each with the
  account and date of the entry Beancount names in it, when that entry has them (a `balance` assertion's, for the
  guard of shared-layer §3.4; a transaction has no one account). **They never refuse** (ADR-0067 decision 2:
  integrity blocks, accounting advises): a failing balance assertion, a booking error, a plugin's error are listed,
  and the user may save anyway. In the same step, from the same load (protocol v3, S0235; `core.effect`): the plan's
  effect on every balance (`net_effect`, against `baseline_sums`, the baseline generation's postings summed; None when
  no sums are given, as in the contract's own tests) and the transactions it adds, removes or changes (`entries`,
  protocol v6, S0268: exact or None; a removed or changed entry's values before from `booked`, the baseline
  generation's booked transactions of `effect.wanted`'s digests, None when not read). A sum that would round, or
  entries found that are not the intended ones, refuse the step (INV-06, INV-22). Only for a producer that asks
  (`Produced.watch` not None: the balance checks' mutators, S1070), also what the plan's pads fill (`core.pads`); a
  fill it needs that Beancount's padding does not tell is refused by name (`FILLS_UNKNOWN`), and no other producer
  computes them, so their reading never blocks another write (broad review BR-8; ADR-0067).

**Every step fails closed** (INV-22): an exception in a step, or a load result that is neither `Loaded` nor
`LoadRefused`, is `Refused` naming the step (`fault`, `undecidable`); nothing here writes, so a refusal leaves the disk
as it was. The result is `Prepared`: per file its path, the SHA-256 of its bytes now and of the candidate's, and the
candidate text; the plan's fingerprint, `ledger_set.as_before` of the load's (`Loaded.fingerprint`: the bytes the
load parsed, each candidate at its bytes now, which the save's gate compares with the disk, engine-jobs §6.1 step 4);
the new errors; and the count of Beancount's errors in the candidate. No entry outlives the call (INV-10).
"""

from __future__ import annotations

import datetime
import hashlib
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, Literal, cast, get_args

from ledger_engine.fs.pathmodel import host
from ledger_engine.kernel import booked as bk
from ledger_engine.kernel import ledger_set, place, values
from ledger_engine.kernel.ledger_set import Fingerprint
from ledger_engine.ledger import beancount_port as port
from ledger_engine.ledger import overlay, precision
from ledger_engine.ledger.core import effect, entry_keys, pads
from ledger_engine.ledger.core import semantic_diff as sd
from ledger_engine.ledger.core import source_edit as se
from ledger_engine.ledger.policy import LoadPolicy
from ledger_engine.mirror.core import rows

type Step = Literal["plan", "apply", "parse", "diff", "spans", "load", "errors"]
"""Where a preview stopped: `plan` is the edit producer's refusal (the `preview` job's, before prepare); the rest are
prepare's steps, in order."""
STEPS: Final = frozenset(get_args(Step.__value__))
FILLS_UNKNOWN: Final = "fills_unknown"
"""Step `errors`' refusal of a fill the producer asked for whose check Beancount's padding does not tell
(`core.pads.FillsUnknown`; S1070)."""

type Load = Callable[[str, Mapping[str, bytes], LoadPolicy], overlay.LoadResult]


@dataclass(frozen=True, slots=True)
class Refused:
    """Not prepared: `step` and its `reason` (`fault`: the step raised, `detail` the exception's class; `undecidable`:
    no result it could read), what it is about when there is one (a file; for a load, the plugin or folder the
    load refused, `LoadRefused.subject`), a detail without ledger content, and the line when known (a load
    Beancount failed on, `LoadRefused.line`)."""

    step: Step
    reason: str
    path: str | None
    detail: str
    line: int | None = None
    later: tuple[str, ...] = ()
    """An undo's `touched_later` refusal at `plan` only: the later changes it names (`source_edit.Refusal.later`)."""


@dataclass(frozen=True, slots=True)
class PlannedFile:
    """A file the plan writes: its path, the SHA-256 of its bytes now and of its new text, the text, the size of its
    bytes now (S0120: the large-file tip), and the splices made in it (`Applied.splices`: code points of the decoded
    texts; protocol v3, S0235)."""

    path: str
    pre: str
    post: str
    text: str
    pre_size: int
    splices: tuple[se.Splice, ...] = ()


@dataclass(frozen=True, slots=True)
class BalanceOff:
    """A failed balance assertion's numbers (protocol v4, S0239; shared-layer §3.4): the assertion's own amount
    (`expected`), the balance Beancount computed for it (`actual`: the account and its children, at the start of the
    assertion's day) and their commodity, in the mirror's notation (`values.number`). Example: `2024-01-10 balance
    Assets:Cash -14.50 USD` after a 5.00 USD cash payment on 2024-01-07 is `(-14.50, -19.50, USD)`. `actual` is None
    when Beancount's 28 digits may have rounded the numbers (`precision.may_be_rounded` of the amount, the difference
    or the balance: S0239 round 1, finance F1): never a rounded number; `expected` still names the assertion."""

    expected: str
    actual: str | None
    commodity: str


@dataclass(frozen=True, slots=True)
class NewError:
    """An error the candidate has and the baseline lacks: its key's digest (`entry_keys.digest`), Beancount's type
    name and message, where Beancount puts it, and the account and date of the entry it names, when that entry has
    them (protocol v3, S0235); for a failed balance assertion, its numbers (`BalanceOff`, protocol v4, S0239), else
    None."""

    key: str
    type: str
    message: str
    path: str | None
    line: int | None
    account: str | None = None
    date: datetime.date | None = None
    balance: BalanceOff | None = None


@dataclass(frozen=True, slots=True)
class Prepared:
    files: tuple[PlannedFile, ...]
    fingerprint: Fingerprint
    new_errors: tuple[NewError, ...]
    errors: int
    net_effect: tuple[effect.Delta, ...] | None = None
    entries: tuple[effect.Entry, ...] | None = None
    pads: tuple[pads.Fill, ...] = ()
    """What the plan's pads fill, and what older pads fill of the checks it inserts (`core.pads`; S2000 round 3)."""


class _Stop(Exception):
    def __init__(self, refused: Refused) -> None:
        super().__init__(refused.reason)
        self.refused = refused


def _step[T](step: Step, run: Callable[[], T]) -> T:
    """Run one step; any exception in it is a refusal naming the step (INV-22)."""
    try:
        return run()
    except _Stop:
        raise
    except Exception as e:
        raise _Stop(Refused(step, "fault", None, type(e).__name__)) from e


def _refuse(step: Step, refusal: se.Refusal | sd.Refusal) -> _Stop:
    return _Stop(Refused(step, str(refusal.reason), refusal.path, refusal.detail))


def prepare(
    current: Mapping[str, bytes] | se.Snapshot,
    produced: sd.Produced,
    root: str,
    baseline: Counter[str],
    policy: LoadPolicy,
    *,
    load: Load = overlay.load,
    baseline_sums: bk.Sums | None = None,
    booked: bk.Baseline | None = None,
) -> Prepared | Refused:
    """The module's docstring: steps `apply` to `errors`, each failing closed."""
    try:
        snapshot = current if isinstance(current, se.Snapshot) else se.Snapshot(current)
        return _prepare(snapshot, produced, root, baseline, policy, load, baseline_sums, booked)
    except _Stop as stop:
        return stop.refused


def _normal(path: str) -> bool:
    """Absolute and in its normal form by the engine's path model (`fs.pathmodel.host()`: POSIX's rules on macOS and
    Linux, as `os.path` there; Windows' there; S0133, BL-0282)."""
    m = host()
    return m.is_absolute(path) and m.normpath(path) == path


def _apply(current: se.Snapshot, plan: se.EditPlan) -> se.Applied:
    odd = sorted(p for p in [*plan.snapshot, *plan.files] if not _normal(p))
    if odd:
        raise _Stop(Refused("apply", "path_not_normal", odd[0], "a ledger path must be absolute and normalized"))
    applied = se.apply_edits(current, plan)
    if isinstance(applied, se.Refusal):
        raise _refuse("apply", applied)
    return applied


def _prepare(
    current: se.Snapshot,
    produced: sd.Produced,
    root: str,
    baseline: Counter[str],
    policy: LoadPolicy,
    load: Load,
    baseline_sums: bk.Sums | None,
    booked: bk.Baseline | None,
) -> Prepared:
    plan, intent = produced.plan, produced.intent
    applied = _step("apply", lambda: _apply(current, plan))
    old = current

    parses = _step("parse", lambda: sd.parse(old, applied.files))
    if isinstance(parses, sd.Refusal):
        raise _refuse("parse", parses)
    refusal = _step("diff", lambda: sd.diff(parses, plan, intent))
    if refusal is not None:
        raise _refuse("diff", refusal)
    refusal = _step("spans", lambda: sd.outside_spans(old, applied, plan))
    if refusal is not None:
        raise _refuse("spans", refusal)

    loaded = _step("load", lambda: load(root, dict(applied.files), policy))
    if isinstance(loaded, overlay.LoadRefused):
        raise _Stop(Refused("load", loaded.reason, loaded.subject, "the load of the candidate cannot run", loaded.line))
    if not isinstance(loaded, overlay.Loaded):  # pyright: ignore[reportUnnecessaryIsInstance] (INV-22: a load
        # that answers anything else is undecidable, never taken for a pass)
        raise _Stop(Refused("load", "undecidable", None, type(loaded).__name__))
    found = loaded

    reported = found.reported

    def errors() -> tuple[tuple[NewError, ...], Fingerprint, int]:
        placed = _assertions(found.entries)
        new = tuple(
            NewError(
                key,
                str(kind),
                str(message),
                None if path is None else str(path),
                line if isinstance(line, int) else None,
                *_about(reported[int(str(n)) - 1]),
                _off(reported[int(str(n)) - 1], placed) if kind == "BalanceError" else None,
            )
            for key, (n, path, line, message, kind, _) in entry_keys.new_errors(rows.error_rows(reported), baseline)
        )
        pre = {p: current.hashes[p] for p in applied.files}
        return new, ledger_set.as_before(found.fingerprint, pre), len(found.errors)

    def plan_effect() -> tuple[tuple[effect.Delta, ...] | None, tuple[effect.Entry, ...] | None]:
        net = None
        if baseline_sums is not None:
            net = effect.net_effect(baseline_sums, effect.sums_of_entries(found.entries))
        return net, effect.entries(intent, plan, parses, applied, found.entries, booked)

    new_errors, fingerprint, count = _step("errors", errors)
    net_effect, entries = _step("errors", plan_effect)
    watch = produced.watch
    fills = () if watch is None else _step("errors", lambda: _fills(found.entries, applied, watch))
    files = tuple(
        PlannedFile(
            p,
            current.hashes[p],
            hashlib.sha256(applied.files[p]).hexdigest(),
            applied.files[p].decode("utf-8"),
            len(current.files[p]),
            tuple(applied.splices.get(p, ())),
        )
        for p in sorted(applied.files)
    )
    return Prepared(files, fingerprint, new_errors, count, net_effect, entries, fills)


def _fills(entries: Sequence[port.Directive], applied: se.Applied, watch: frozenset[str]) -> tuple[pads.Fill, ...]:
    """What the plan's pads fill (`pads.plan_fills`), for a producer that asks (`Produced.watch` not None: the balance
    checks' mutators; S1070, broad review BR-8): a fill it needs and cannot tell is refused by name,
    `fills_unknown`, never a fault."""
    texts = {p: b.decode("utf-8") for p, b in applied.files.items()}
    try:
        heads = pads.entry_heads(texts, pads.inserted_lines(texts, applied.splices))
        return pads.plan_fills(entries, heads, watch)
    except pads.FillsUnknown as unknown:
        raise _Stop(Refused("errors", FILLS_UNKNOWN, None, str(unknown))) from unknown


def _about(error: object) -> tuple[str | None, datetime.date | None]:
    """The account and date of the entry a Beancount error names, when it names one that has them (a `balance`,
    `open`, `close`, `pad`, `note` or `document` entry has an account; a transaction has none)."""
    entry = getattr(error, "entry", None)
    account = getattr(entry, "account", None)
    date = getattr(entry, "date", None)
    return (
        account if isinstance(account, str) else None,
        date if isinstance(date, datetime.date) and not isinstance(date, datetime.datetime) else None,
    )


def _assertions(entries: Sequence[port.Directive]) -> dict[tuple[str, int], list[port.Balance]]:
    """The candidate load's balance assertions by their place. Beancount's balance check replaces each failing
    assertion by a copy with `diff_amount` set (its balance minus the assertion's amount; the field the mirror's
    `balance_assertions.diff_number` reads), keeping its metadata; a passing one keeps `diff_amount` None."""
    out: dict[tuple[str, int], list[port.Balance]] = {}
    for entry in entries:
        if isinstance(entry, port.Balance):
            at = place.location(entry.meta)
            if at is not None:
                out.setdefault(at, []).append(entry)
    return out


def _off(error: object, placed: Mapping[tuple[str, int], list[port.Balance]]) -> BalanceOff | None:
    """The numbers of the assertion a `BalanceError` names (`BalanceOff`): Beancount's error names the assertion as
    written, and its failing copy in the load (same place, account, date and amount) carries the difference. None
    when the error names no assertion, the assertion did not fail its amount (no copy has a difference), or its
    failing copies disagree (a plugin made several). Beancount checks the amount of an assertion in a currency its
    account does not declare too, so that error and the amount's both carry the numbers when the amount fails (the
    guard lists the assertion once). `actual` is the amount plus Beancount's difference, added exactly (INV-06), and
    None when the amount, the difference or the balance has 28 digits or more (`precision.may_be_rounded`):
    Beancount's running balance and its difference are computed in its 28-digit context, so they may be rounded
    there (S0239 round 1, F1; BL-0408's class). Stated limit: a balance whose running sum passed 28 digits earlier
    and came back below them is Beancount's rounded one."""
    entry = getattr(error, "entry", None)
    if not isinstance(entry, port.Balance):
        return None
    at = place.location(entry.meta)
    if at is None:
        return None
    copies = [
        e
        for e in placed.get(at, ())
        if (e.account, e.date, e.amount.number, e.amount.currency)
        == (entry.account, entry.date, entry.amount.number, entry.amount.currency)
    ]
    diffs = {(d.number, d.currency) for e in copies if (d := e.diff_amount) is not None}
    if len(diffs) != 1:
        return None
    [(diff, currency)] = diffs
    expected = entry.amount.number
    if currency != entry.amount.currency or not isinstance(diff, Decimal) or not isinstance(expected, Decimal):
        return None
    shown = cast("str", values.number(expected))
    if precision.may_be_rounded(expected) or precision.may_be_rounded(diff):
        return BalanceOff(shown, None, entry.amount.currency)
    try:
        actual = values.EXACT.add(expected, diff)
    except values.ROUNDING:  # more than 64 digits: more than 28, so it may be rounded anyway
        return BalanceOff(shown, None, entry.amount.currency)
    return BalanceOff(shown, None if precision.may_be_rounded(actual) else values.number(actual), entry.amount.currency)
