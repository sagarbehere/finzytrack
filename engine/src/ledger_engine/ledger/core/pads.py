"""What a plan's pads fill, read from Beancount's own load of the plan (S2000 fix round 3; owner, 2026-12-16: "Warn
from Beancount's own pad entries (Recommended)" and "Refuse, same as a new pad (Recommended)").

Beancount's `pad` (`beancount.ops.pad`) stays active on its account until the account's next `pad`, and fills the next
failing check of every commodity on the account and the accounts under it, whichever entry a plan inserted. For each
fill it adds a padding transaction (flag `P`) dated the pad's day, whose meta is the pad's (`filename`, `lineno`) and
whose two postings (the pad's account, then its source) carry the check's meta. So the load answers exactly which pad
fills which check, by how much: a sum of balances cannot (a fill that moves from an older pad to a new one with the
same source nets to zero, red team RF2-1).

**A plan's fills** (`plan_fills`) are the padding transactions of the candidate's load whose pad, or whose check, lies
on a line the plan inserted: a new pad's fills (of its own checks, and of any later check it now fills), and an older
pad's fills of a new check (a check proposed with no pad, on an account whose older pad is still active, verifier
X1). Each `Fill` says the pad's date, account and source, the amount and commodity added to the pad's account (plain
notation, `values.number`), the check's account and date, and which of the two the plan inserted. The sidecar decides
what to refuse or advise from them (`app.accounts.checks`).

**Watched accounts** (S2006, `balance.edit` and `balance.delete`): a check edited, moved or deleted, or a pad kept
when its check goes, can make a pad the plan never touched fill another check (Beancount's pad is used up by the first
check of each commodity after it, passing or not, so taking that check away hands the pad on to the next). The
producer names the check's account and every account above it (the only pads whose walk the check is in), and every
fill of a pad on one of them is reported; the sidecar compares them with the generation's own padding (Beancount's
result before the change) to find what changed.

**Read from one reader** (`kernel.padding`, S1070): each padding transaction's pad and check by what Beancount states
on it. A fill the plan needs (its pad or its check inserted, or its pad's account watched) whose check that reader
cannot tell (two checks share its place, or none stands there) raises `FillsUnknown`, which the contract refuses by
name (`fills_unknown`), never a fault and never a guess. The plan's own pads and checks are the loaded ones whose place
(`kernel.place.Place.of`, a text file and an `int` line) is a line where an entry the plan wrote begins
(`entry_heads`); the plan writes none whose place a metadata line overrides (`balance.add` writes no metadata;
`balance.edit` and `balance.delete` refuse a target whose line a `lineno:` key claims, `target_not_editable`). An
older entry whose `filename:` line claims such a line (Beancount's own `int` line in another file) is seen, not
guessed: two loaded pads or checks at one of the plan's places make every fill there unknown (fix round 1, red team
RT1-3). A `lineno:` claim is a `Decimal`, never a `Place.of` place, so it is not counted there: a claimed check is
caught as a check not told (two checks at one place key); a claimed pad alike in day, account and source is one of
the padding's pads, and its fill is the same. A padding a plugin reshaped (`padding.Padding.exact` False:
reordered, added or removed postings; verifier round 2, V2-3) is refused wherever the plan needs it: what it fills is
not what Beancount stated, so it is never dropped or understated. A claim of a line inside the plan's entry (a
metadata line) is no entry's start and is not read as the plan's.

Stated limit (verifier round 5, V5-1; owner, 2027-01-01: "2", BL-1198): the plan's own pad is told through the pads
the reader names for its padding. When a plugin re-dates that padding onto the day of an older pad whose `lineno:`
line claims the plan's pad's line, the reader names the older pad, so the plan's pad reads as not inserted and its
fill may be dropped. It needs both a plugin that changes padding dates and a `lineno:` claim of the plan's line.

**Asked for only by the producers that read them** (S1070, broad review BR-8): `semantic_diff.Produced.watch`
None (every mutator but the balance checks') computes none.
"""

from __future__ import annotations

import datetime
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import cast

from ledger_engine.kernel import padding, place, values
from ledger_engine.ledger import beancount_port as port
from ledger_engine.ledger.core import source_edit as se

__all__ = ["Fill", "FillsUnknown", "entry_heads", "inserted_lines", "plan_fills"]


class FillsUnknown(Exception):  # an answer, not a fault: the contract refuses it by name
    """A fill the plan needs whose check Beancount's padding does not tell (the module's docstring)."""


type Place = tuple[str, int]


@dataclass(frozen=True, slots=True)
class Fill:
    """One padding transaction of the plan's load (the module's docstring)."""

    pad_date: datetime.date
    account: str
    source: str
    amount: str
    commodity: str
    check_account: str
    check_date: datetime.date
    new_pad: bool
    new_check: bool


def inserted_lines(after: Mapping[str, str], splices: Mapping[str, Sequence[se.Splice]]) -> frozenset[Place]:
    """Every `(path, line)` (1-based) of the candidate texts that a splice's new entries cover: from the first
    character after the splice's leading line breaks to its last before the trailing ones. An append to a file with no
    final newline begins inside the old last line (its splice is `"\n\n<entry>"`), so that line, never the plan's, is
    not counted (finance red team RF3-1, RF3-2, S2000 round 4); nor is the existing line after an insert."""
    out: set[Place] = set()
    for path, made in splices.items():
        text = after[path]
        for s in made:
            body = s.new.strip("\r\n")  # the entries' own text: never the line breaks around them (RF3-1)
            if not body:
                continue
            start = s.at + len(s.new) - len(s.new.lstrip("\r\n"))
            first = text.count("\n", 0, start) + 1
            out.update((path, n) for n in range(first, first + body.count("\n") + 1))
    return frozenset(out)


def _place(meta: object) -> Place | None:
    if not isinstance(meta, Mapping):
        return None
    at = place.Place.of(cast("place.Meta", meta))  # Beancount's own place (`kernel.place`, S1019)
    return None if at is None else (at.path, at.line)


def entry_heads(after: Mapping[str, str], lines: frozenset[Place]) -> frozenset[Place]:
    """The lines of `lines` that begin a dated entry in the candidate texts (a digit in the first column): where
    Beancount places each entry the plan wrote (its first line), never a metadata or comment line inside one (fix
    round 1, red team RT1-3)."""
    split = {path: text.split("\n") for path, text in after.items() if any(p == path for p, _ in lines)}
    return frozenset(
        (path, n) for path, n in lines if 0 < n <= len(split.get(path, ())) and split[path][n - 1][:1].isdigit()
    )


def plan_fills(
    entries: Iterable[port.Directive], inserted: frozenset[Place], watch: frozenset[str] = frozenset()
) -> tuple[Fill, ...]:
    """The plan's fills (the module's docstring), in the load's order; with `watch`, also every fill of a pad on one of
    those accounts, whatever the plan inserted. `inserted`: where the plan's entries begin (`entry_heads`). Raises
    `FillsUnknown` for a fill it needs and cannot tell: its check not told, or a place of the plan's that two loaded
    pads or checks claim (an older one's `filename:` or `lineno:` line naming the line the plan wrote)."""
    loaded = list(entries)
    claims = Counter(
        at for e in loaded if isinstance(e, port.Pad | port.Balance) and (at := _place(e.meta)) in inserted
    )
    shared = {at for at, n in claims.items() if n > 1}
    out: list[Fill] = []
    for p in padding.read(loaded):
        into = p.into
        pad_places = {_place(q.meta) for q in p.pads}
        check_places = {_place(c.meta) for c in p.checks}
        new_pad = bool(pad_places & inserted)
        new_check = bool(check_places & inserted)
        mine = p.pads if p.exact else p.placed  # a reshaped padding: every pad at its place (V4-1)
        watched = {q.account for q in mine} & watch  # the pads on a watched account (S2006's M4), never a source
        if not (new_pad or new_check or watched):
            continue
        check = p.check
        if not p.exact or check is None or (pad_places | check_places) & shared:
            msg = (
                "which check a pad fills is not told: two entries share its place, no check stands there, or the"
                " padding is not in Beancount's shape"
            )
            raise FillsUnknown(msg)
        units = into.units
        if units is None:
            msg = "a pad's padding posting without its units"
            raise ValueError(msg)
        out.append(
            Fill(
                p.transaction.date,
                into.account,
                p.transaction.postings[1].account,
                str(values.number(units.number)),
                str(units.currency),
                check.account,
                check.date,
                new_pad,
                new_check,
            )
        )
    return tuple(out)
