"""The reconciled-balance guard (S0239; `design/specs/shared-layer.md` §3.4, §10 A's T4; ADR-0073 decision 3: "A change
that breaks a reconciled balance (a statement's balance assertion) is flagged in the trail and the app").

**What it means.** A `balance` assertion records what a statement said an account held on a day; while it passes, the
books match the statement there, within the assertion's tolerance ("reconciled"). A change that makes such an
assertion fail breaks that agreement. Example: `2026-11-30 balance Assets:Checking 4210.00 EUR` passes; a 60.00 EUR
payment from Checking dated 2026-11-20 makes Checking hold 4150.00 EUR on 2026-11-30, so the review says "Checking at
the end of 2026-11-30: the statement says 4,210.00 (your ledger agreed); after this change your ledger has 4,150.00: to
agree, it would need +60.00 EUR" (S0306; `off_by` is after minus statement, -60.00 here).

**The rule** (`breaks_reconciled`, pure but for the lookup it is given): a new error of the preview is a broken
reconciled balance when it is a `BalanceError` carrying a failed assertion's numbers (the engine's, protocol v4:
`PreviewError.balance`) and that same assertion (date, account, amount as written, commodity) stood in the baseline
generation **and passed there** (`passed_before`: the mirror's `m_balance_assertions.passed`, Beancount's own verdict).
The baseline is the preview's own generation: the operation binds `passed_before` to the reader of the generation it
pinned, and the engine refuses to plan on any other (`stale`). So an assertion that already failed before, or one the
change adds, is never "broken by" it. Each row carries the error's key, which the apply must acknowledge as any new
error's (ADR-0067: advice, never a block), the assertion's account, date and commodity, `expected` (its amount),
`actual` (the balance after the change, Beancount's) and `off_by` = `actual - expected`, in `Decimal` with no rounding
(INV-06). One row per assertion, in the new errors' order. When the engine withholds the balance (Beancount's 28 digits
may have rounded it: S0239 round 1, finance F1) the assertion is still listed, with no numbers; its new error still
needs acknowledging.

**Fails closed** (INV-22; S0238's rule: a read error is its own outcome, never "absent"): a baseline that cannot be read
answers `MIRROR_UNAVAILABLE` (the propose is refused, try again), never an empty list, which would claim "breaks
nothing"; numbers that are not plain decimals raise (a bug of ours: the protocol's codec checked them).

**Stated limits** (§3.4): a `pad` before the assertion absorbs a change to the balance it pads, so the assertion keeps
passing and nothing is flagged (the changed pad shows in the diff and in `net_effect`); two assertions alike in date,
account, amount and commodity that differ only in an explicit tolerance are one assertion here (it counts as passed
before when either passed); an assertion that passed its amount but had another `BalanceError` of its own before (a
currency its account does not declare) counts as reconciled; a balance whose running sum passed Beancount's 28 digits
earlier and came back below them is Beancount's rounded one (BL-0408's class).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from app.domain.accounts import KINDS, AccountKind
from app.domain.errors import DomainError
from app.domain.money import exact_context, plain
from app.mirror.files import MirrorUnavailable
from app.mirror.listing import Assertion
from app.ops.context import unavailable
from app.platform.engine import PreviewBalance, PreviewError
from app.platform.errors import ErrorCode, MirrorUnavailableDetails, error
from app.platform.plans import BrokenBalance

__all__ = ["KindsOf", "PassedBefore", "account_kinds", "breaks_reconciled"]

type PassedBefore = Callable[[Sequence[Assertion]], frozenset[Assertion] | MirrorUnavailable]
"""Which of the given assertions stood in the baseline generation and passed there (`app.mirror.reader.Reader.
passed_assertions` of the operation's pinned read)."""

type KindsOf = Callable[[Sequence[str]], dict[str, str] | MirrorUnavailable]
"""The canonical kind of each named account the baseline generation has (`app.mirror.reader.Reader.account_kinds` of
the operation's pinned read; S0256)."""

BALANCE_ERROR = "BalanceError"


def _failed(e: PreviewError) -> tuple[Assertion, PreviewBalance] | None:
    """The failed assertion a new error names, with its numbers; None for any other error."""
    b = e.balance
    if e.type != BALANCE_ERROR or b is None or e.account is None or e.date is None:
        return None
    return Assertion(e.date, e.account, b.expected, b.commodity), b


def breaks_reconciled(
    new_errors: Sequence[PreviewError], passed_before: PassedBefore
) -> tuple[BrokenBalance, ...] | DomainError:
    """The module's docstring: the reconciled balances the new errors break, or `MIRROR_UNAVAILABLE` when the baseline
    cannot be read. The baseline is asked only when a new error is a failed assertion with its numbers."""
    failed = [(e.key, f) for e in new_errors if (f := _failed(e)) is not None]
    if not failed:
        return ()
    passed = passed_before([a for _, (a, _) in failed])
    if isinstance(passed, MirrorUnavailable):
        return error(ErrorCode.MIRROR_UNAVAILABLE, MirrorUnavailableDetails(unavailable(passed).answer))
    exact = exact_context()
    out: list[BrokenBalance] = []
    seen: set[Assertion] = set()
    for key, (a, b) in failed:
        if a not in passed or a in seen:
            continue
        seen.add(a)
        if b.actual is None:  # Beancount's 28 digits may have rounded them: listed with no numbers (F1)
            out.append(BrokenBalance(key, a.account, a.date, a.commodity, None, None, None))
            continue
        actual = exact.create_decimal(b.actual)  # exact: the protocol's plain-notation text (`_plain_number`)
        expected = exact.create_decimal(b.expected)  # exact: the same
        off_by = exact.subtract(actual, expected)
        out.append(BrokenBalance(key, a.account, a.date, a.commodity, b.expected, b.actual, plain(off_by)))
    return tuple(out)


def account_kinds(names: Sequence[str], kinds_of: KindsOf) -> tuple[tuple[str, AccountKind], ...] | DomainError:
    """The kinds a plan keeps for the trail's record (S0256; ADR-0024: the mirror's, never from a name): each of `names`
    the baseline has with one of the five kinds, by name; `MIRROR_UNAVAILABLE` when the baseline cannot be read, as the
    guard's (never an empty answer, which the record would keep as "no kind known")."""
    found = kinds_of(names)
    if isinstance(found, MirrorUnavailable):
        return error(ErrorCode.MIRROR_UNAVAILABLE, MirrorUnavailableDetails(unavailable(found).answer))
    kept: list[tuple[str, AccountKind]] = [(n, k) for n, k in found.items() if k in KINDS]
    return tuple(sorted(kept))
