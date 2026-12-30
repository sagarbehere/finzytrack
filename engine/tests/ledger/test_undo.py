"""The `data.undo` producer (`ledger.core.undo`; intent-table row `data.undo`; shared-layer §3.3; S0262), through the
write-safety contract (`contract.prepare`) as the preview runs it.

Every change here is made the way the product makes it: a producer's plan prepared by the contract, its candidate
texts written, and its record kept as the trail keeps it (`path`, `pre_sha`, `post_sha`, `splices`). The oracle of an
undo is the bytes before: undoing a change, or the last changes, gives exactly the bytes the files held before them
(INV-01); the D1 write corpus at the end runs every `load` case through it.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import hashlib
import random
import shutil
import tempfile
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest
from beancount import loader
from beancount.core import data, prices
from beancount.parser import parser
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from ledger_engine.ledger import contract, preview
from ledger_engine.ledger.core import semantic_diff as sd
from ledger_engine.ledger.core import source_edit as se
from ledger_engine.ledger.core import txn_add, undo
from ledger_engine.ledger.policy import DESKTOP
from tests.ledger import producer as pr
from tests.ledger.contract_support import CORPUS, LOAD_CASES, SUFFIXES, forget_plugins, pr_keyword
from tests.ledger.contract_support import corpus_requests as contract_requests
from tests.ledger.txn_add_support import corpus_requests as txn_requests

pytestmark = [pytest.mark.inv("INV-01"), pytest.mark.inv("INV-22"), pytest.mark.cap("CAP-DATA-UNDO")]

MAIN = (
    'option "operating_currency" "USD"\n'
    "2024-01-01 open Assets:Cash USD\n"
    "2024-01-01 open Expenses:Food USD\n"
    "2024-01-01 open Expenses:Fun USD\n"
    "2024-01-01 open Liabilities:Card USD\n"
    "\n"
    '2024-01-05 * "Shop" "lunch"\n'
    "  Expenses:Food  10.50 USD\n"
    "  Assets:Cash  -10.50 USD\n"
)


def dinner(day: int = 3, narration: str = "Dinner", amount: str = "45.00") -> dict[str, Any]:
    return {
        "date": f"2024-02-{day:02d}",
        "flag": "*",
        "payee": "Corner Bistro",
        "narration": narration,
        "tags": [],
        "links": [],
        "postings": [
            {"account": "Expenses:Food", "amount": amount, "commodity": "USD"},
            {"account": "Liabilities:Card", "amount": None, "commodity": None},
        ],
    }


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def cid(n: int) -> str:
    """A change id of the trail's shape (a uuid7's)."""
    return f"01938a5c-7e1b-7d2f-9a4e-{n:012x}"


@dataclasses.dataclass
class Ledger:
    """A ledger on disk whose changes are made as the product makes them, each kept as the trail records it."""

    folder: Path
    root: str
    files: dict[str, bytes]
    history: list[dict[str, Any]] = dataclasses.field(default_factory=lambda: list[dict[str, Any]]())
    states: list[dict[str, bytes]] = dataclasses.field(default_factory=lambda: list[dict[str, bytes]]())

    @classmethod
    def make(cls, tmp_path: Path, texts: Mapping[str, str | bytes] | None = None) -> Ledger:
        folder = tmp_path / "L"
        folder.mkdir()
        given = dict(texts or {"main.beancount": MAIN})
        for name, text in given.items():
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_bytes(text if isinstance(text, bytes) else text.encode())
        root = str(folder / "main.beancount")
        files = {str(folder / n): (folder / n).read_bytes() for n in given}
        return cls(folder, root, {root: files.pop(root), **files})

    def path(self, name: str = "main.beancount") -> str:
        return str(self.folder / name)

    def text(self, name: str = "main.beancount") -> str:
        return self.files[self.path(name)].decode("utf-8")

    def prepare(self, made: sd.Produced | se.Refusal) -> contract.Prepared | contract.Refused:
        assert isinstance(made, sd.Produced), made
        return contract.prepare(self.files, made, self.root, Counter(), DESKTOP)

    def save(self, prepared: contract.Prepared | contract.Refused, n: int) -> str:
        """Writes the candidate and records the change as change `n`; its id."""
        assert isinstance(prepared, contract.Prepared), prepared
        self.states.append(dict(self.files))
        change = cid(n)
        self.history.append(
            {
                "change_id": change,
                "files": [
                    {
                        "path": f.path,
                        "pre_sha": f.pre,
                        "post_sha": f.post,
                        "splices": [
                            {"start": s.start, "end": s.end, "old": s.old, "new": s.new, "at": s.at} for s in f.splices
                        ],
                    }
                    for f in prepared.files
                ],
            }
        )
        for f in prepared.files:
            self.write(f.path, f.text.encode("utf-8"))
        return change

    def write(self, path: str, data: bytes) -> None:
        self.files[path] = data
        Path(path).write_bytes(data)

    def add(self, n: int, request: dict[str, Any] | None = None) -> str:
        return self.save(self.prepare(txn_add.produce(se.Snapshot(self.files), request or dinner(), self.root)), n)

    def edit(self, n: int, requests: Sequence[pr.Request]) -> str:
        return self.save(self.prepare(pr.produce(se.Snapshot(self.files), requests)), n)

    def request(
        self, change: str, later: list[dict[str, Any]] | None = None, record: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Undo `change`: its record (or `record`), and every record after it (or `later`)."""
        i = next(k for k, h in enumerate(self.history) if h["change_id"] == change)
        return {"change": record or self.history[i], "later": self.history[i + 1 :] if later is None else later}

    def produce(
        self, change: str, later: list[dict[str, Any]] | None = None, record: dict[str, Any] | None = None
    ) -> sd.Produced | se.Refusal:
        return undo.produce(se.Snapshot(self.files), self.request(change, later, record), self.root)

    def undo(self, change: str, later: list[dict[str, Any]] | None = None) -> contract.Prepared:
        made = self.produce(change, later)
        assert isinstance(made, sd.Produced), made
        out = self.prepare(made)
        assert isinstance(out, contract.Prepared), out
        return out

    def after(self, prepared: contract.Prepared) -> dict[str, bytes]:
        return {**self.files, **{f.path: f.text.encode("utf-8") for f in prepared.files}}


def target(lg: Ledger, lineno: int, name: str = "main.beancount") -> se.Target:
    """The entry the parser finds on `lineno` of the file as it is now."""
    path = lg.path(name)
    entries, _, _ = parser.parse_string(lg.files[path].decode("utf-8"), path)
    entry = next(e for e in entries if e.meta["lineno"] == lineno)
    return se.Target(path, lineno, entry.date, pr_keyword(entry))


def line_of(lg: Ledger, fragment: str, name: str = "main.beancount") -> int:
    return next(i for i, line in enumerate(lg.text(name).split("\n"), 1) if fragment in line)


def refusal(made: sd.Produced | se.Refusal, reason: se.Reason) -> se.Refusal:
    assert isinstance(made, se.Refusal), made
    assert made.reason == reason, made
    return made


# ---- the file is at the change's post bytes -------------------------------------------------------------------------


def test_undoing_an_added_transaction_gives_the_bytes_before(tmp_path: Path) -> None:
    lg = Ledger.make(tmp_path)
    c = lg.add(1)
    made = lg.produce(c)
    assert isinstance(made, sd.Produced)
    assert [r.target.lineno for r in made.intent.removes] == [line_of(lg, "Corner Bistro")]
    assert made.intent.inserts == ()
    out = lg.prepare(made)
    assert isinstance(out, contract.Prepared)
    assert lg.after(out) == lg.states[0]


@pytest.mark.parametrize(
    "main",
    [
        MAIN.rstrip("\n"),  # no final newline: the insert ends the old last line first
        MAIN.replace("\n", "\r\n"),  # CRLF
        "﻿" + MAIN,  # a byte-order mark
        MAIN + "\n\n; trailing comment\n",
    ],
    ids=["no-final-newline", "crlf", "bom", "trailing-comment"],
)
def test_an_added_transaction_is_undone_to_the_exact_bytes_whatever_the_files_shape(tmp_path: Path, main: str) -> None:
    lg = Ledger.make(tmp_path, {"main.beancount": main})
    c = lg.add(1)
    assert lg.after(lg.undo(c)) == lg.states[0]
    d = lg.edit(2, [pr.DeleteReq(target(lg, 7))])  # and a delete is undone, its text put back as recorded
    assert lg.after(lg.undo(d)) == lg.states[1]


def test_a_replace_a_delete_and_a_token_edit_are_each_undone_exactly(tmp_path: Path) -> None:
    lg = Ledger.make(tmp_path)
    lunch = target(lg, 7)
    for n, req in enumerate(
        [
            [pr.ReplaceReq(lunch, '2024-01-05 * "Shop" "brunch"\n  Expenses:Food  11.50 USD\n  Assets:Cash\n')],
            [pr.TokenReq(target(lg, 7), 8, "Expenses:Food", "Expenses:Fun")],
            [pr.DeleteReq(target(lg, 7))],
        ],
        1,
    ):
        before = dict(lg.files)
        c = lg.edit(n, req)
        assert lg.after(lg.undo(c)) == before, n


def test_an_insert_routed_by_an_insert_entry_option_is_undone_exactly(tmp_path: Path) -> None:
    main = MAIN + '\n2000-01-01 custom "fava-option" "insert-entry" "Expenses:Food"\n; below the option\n'
    lg = Ledger.make(tmp_path, {"main.beancount": main})
    c = lg.add(1)
    assert lg.text().index("Corner Bistro") < lg.text().index("fava-option")
    assert lg.after(lg.undo(c)) == lg.states[0]


# ---- mapped through later changes -----------------------------------------------------------------------------------


def test_an_undo_is_mapped_through_later_changes_before_and_after_it(tmp_path: Path) -> None:
    lg = Ledger.make(tmp_path)
    c = lg.add(1)
    lg.add(2, dinner(day=4, narration="Lunch"))  # after it
    lg.edit(
        3,
        [
            pr.ReplaceReq(
                target(lg, 7), '2024-01-05 * "Shop" "a much longer lunch"\n  Expenses:Food  10.50 USD\n  Assets:Cash\n'
            )
        ],
    )  # before it, longer
    made = lg.produce(c)
    assert isinstance(made, sd.Produced)
    out = lg.prepare(made)
    assert isinstance(out, contract.Prepared)
    text = lg.after(out)[lg.root].decode()
    assert "Dinner" not in text
    assert "Lunch" in text
    assert "a much longer lunch" in text
    assert text == lg.text().replace(
        '\n2024-02-03 * "Corner Bistro" "Dinner"\n  Expenses:Food  45.00 USD\n  Liabilities:Card\n', "", 1
    )


def test_a_later_change_that_touched_the_undone_entry_is_refused_and_named(tmp_path: Path) -> None:
    lg = Ledger.make(tmp_path)
    c = lg.add(1)
    lg.add(2, dinner(day=4, narration="Lunch"))  # does not touch it
    d = lg.edit(
        3, [pr.TokenReq(target(lg, line_of(lg, "Dinner")), line_of(lg, "Dinner") + 1, "Expenses:Food", "Expenses:Fun")]
    )
    e = lg.edit(
        4,
        [pr.TokenReq(target(lg, line_of(lg, "Dinner")), line_of(lg, "Dinner") + 2, "Liabilities:Card", "Assets:Cash")],
    )
    made = refusal(lg.produce(c), se.Reason.TOUCHED_LATER)
    assert made.later == (d, e)
    assert made.path == lg.root


def test_a_change_that_touched_a_later_changes_text_over_the_span_is_named_too(tmp_path: Path) -> None:
    """C renamed one account token of the lunch; L rewrote the whole lunch (over C's token); M then renamed another
    posting of L's text, outside C's token: undoing C needs L and M undone first, and both are named."""
    lg = Ledger.make(tmp_path)
    c = lg.edit(1, [pr.TokenReq(target(lg, 7), 8, "Expenses:Food", "Expenses:Fun")])
    brunch = '2024-01-05 * "Shop" "brunch"\n  Expenses:Fun  10.50 USD\n  Assets:Cash  -10.50 USD\n'
    later = lg.edit(2, [pr.ReplaceReq(target(lg, 7), brunch)])
    m = lg.edit(3, [pr.TokenReq(target(lg, 7), 9, "Assets:Cash", "Liabilities:Card")])
    assert refusal(lg.produce(c), se.Reason.TOUCHED_LATER).later == (later, m)


def test_a_delete_between_two_entries_with_no_blank_line_is_undone_exactly(tmp_path: Path) -> None:
    """The deleted `open` stood between two others with no blank line: its text goes back at the start of the next
    entry's line, which it does not touch."""
    lg = Ledger.make(tmp_path)
    d = lg.edit(1, [pr.DeleteReq(target(lg, 4))])
    out = lg.undo(d)
    assert [r.target.lineno for r in lg.produce(d).intent.removes] == []  # type: ignore[union-attr]
    assert lg.after(out) == lg.states[0]


def test_a_later_change_that_replaced_the_undone_entry_whole_is_refused(tmp_path: Path) -> None:
    lg = Ledger.make(tmp_path)
    c = lg.add(1)
    d = lg.edit(2, [pr.DeleteReq(target(lg, line_of(lg, "Dinner")))])
    assert refusal(lg.produce(c), se.Reason.TOUCHED_LATER).later == (d,)


def rename_dinner(lg: Ledger, n: int) -> str:
    line = line_of(lg, "Dinner")
    return lg.edit(n, [pr.TokenReq(target(lg, line), line + 1, "Expenses:Food", "Expenses:Fun")])


def test_once_the_later_change_is_undone_the_change_is_undone_with_the_pair_left_out(tmp_path: Path) -> None:
    """One change at a time, newest first (owner, 2026-12-07: "Undo once, no redo"): the rename is undone first; the
    rename and its undo cancel, so the sidecar leaves both out and the hashes still chain (exact)."""
    lg = Ledger.make(tmp_path)
    c = lg.add(1)
    d = rename_dinner(lg, 2)
    lg.save(lg.undo(d), 3)
    with_pair = refusal(lg.produce(c), se.Reason.TOUCHED_LATER)
    assert d in with_pair.later
    out = lg.undo(c, later=[])
    assert lg.after(out) == lg.states[0]


def test_undoing_the_changes_one_by_one_newest_first_gives_each_state_before(tmp_path: Path) -> None:
    lg = Ledger.make(tmp_path)
    ids = [lg.add(1), rename_dinner(lg, 2), lg.add(3, dinner(day=5, narration="Third"))]
    ids.append(lg.edit(4, [pr.DeleteReq(target(lg, 7))]))
    for k, change in enumerate(reversed(ids), 1):
        out = lg.undo(change, later=[])  # each newer change and its undo cancel: left out
        assert lg.after(out) == lg.states[len(ids) - k], k
        lg.save(out, 100 + k)


LUNCH = '2024-01-05 * "Shop" "lunch"\n  Expenses:Food  10.50 USD\n  Assets:Cash  -10.50 USD\n'


def test_a_delete_undone_after_an_addition_at_its_very_place_is_refused_as_a_tie(tmp_path: Path) -> None:
    """The deleted lunch was the file's last entry and a later add went to the end, the very place its text goes
    back: the request cannot tell an addition there from an undo's put-back of text that stood on either side, so the
    undo is refused `order_unknown` (ADR-0074 as amended, owner 2026-12-08: "Refuse every tie"). Undoing the addition
    first, newest first (the pair left out), then lets the delete be undone to the bytes before it."""
    lg = Ledger.make(tmp_path)
    d = lg.edit(1, [pr.DeleteReq(target(lg, 7))])
    a = lg.add(2, dinner(day=6, narration="Later"))
    assert refusal(lg.produce(d), se.Reason.ORDER_UNKNOWN).later == ()
    lg.save(lg.undo(a, later=[]), 3)
    assert lg.after(lg.undo(d, later=[])) == lg.states[0]


def test_a_delete_undone_after_an_addition_elsewhere_is_exact_and_answers_what_it_puts_back(tmp_path: Path) -> None:
    """The lunch is deleted from between the opens and a dinner; a later add goes to the end, away from its place: the
    undo is planned, the lunch back where it stood, the addition kept; a plan that only puts back answers its
    entries."""
    lg = Ledger.make(tmp_path)
    lg.add(1)
    d = lg.edit(2, [pr.DeleteReq(target(lg, 7))])
    lg.add(3, dinner(day=6, narration="Later"))
    out = lg.undo(d)
    text = lg.after(out)[lg.root].decode()
    assert text == lg.states[1][lg.root].decode() + lg.text()[len(lg.states[2][lg.root].decode()) :]
    assert out.entries is not None
    assert [e.narration for e in out.entries] == ["lunch"]


def test_an_edit_is_undone_exactly_after_an_addition_right_after_it(tmp_path: Path) -> None:
    """A replaced text stands in its own new text, so a later add right after it has a known side (not a tie): the
    lunch, replaced by a brunch, then a dinner added at the end, right after it; undoing the edit gives the lunch back
    with the dinner after it."""
    lg = Ledger.make(tmp_path)
    brunch = '2024-01-05 * "Shop" "brunch"\n  Expenses:Food  11.50 USD\n  Assets:Cash\n'
    c = lg.edit(1, [pr.ReplaceReq(target(lg, 7), brunch)])
    lg.add(2)
    assert lg.text().index(brunch) + len(brunch) == lg.text().index("\n2024-02-03")
    assert lg.after(lg.undo(c))[lg.root].decode() == lg.text().replace(brunch, LUNCH)


def test_identical_additions_are_never_refused_and_either_is_undone(tmp_path: Path) -> None:
    """ADR-0074's must-not, kept: adding an entry identical to another (the same dinner twice, side by side) is never
    refused, and undoing the older addition (its own text, not a put-back) is planned: one dinner is left."""
    lg = Ledger.make(tmp_path)
    c = lg.add(1)
    lg.add(2)
    assert lg.text().count('"Dinner"') == 2
    assert lg.after(lg.undo(c)) == lg.states[1]


def test_a_token_edit_is_undone_exactly_after_later_changes_to_other_entries(tmp_path: Path) -> None:
    """The lunch's `Expenses:Food` renamed, then a dinner added at the end and an `open` deleted: the rename's entry
    is untouched since, so the undo is exact (a part of an entry, held to its own entry's text)."""
    lg = Ledger.make(tmp_path)
    c = lg.edit(1, [pr.TokenReq(target(lg, 7), 8, "Expenses:Food", "Expenses:Fun")])
    lg.add(2)
    lg.edit(3, [pr.DeleteReq(target(lg, 4))])
    text = lg.after(lg.undo(c))[lg.root].decode()
    assert text == lg.text().replace("  Expenses:Fun  10.50", "  Expenses:Food  10.50")


def test_a_token_edit_is_refused_after_a_later_change_to_its_own_entry(tmp_path: Path) -> None:
    """A later rename of the lunch's other posting touched the rename's own entry: the later change is named, undo
    it first (a part of an entry goes back only into its entry as it stood; refuse when unsure)."""
    lg = Ledger.make(tmp_path)
    c = lg.edit(1, [pr.TokenReq(target(lg, 7), 8, "Expenses:Food", "Expenses:Fun")])
    d = lg.edit(2, [pr.TokenReq(target(lg, 7), 9, "Assets:Cash", "Liabilities:Card")])
    assert refusal(lg.produce(c), se.Reason.TOUCHED_LATER).later == (d,)
    lg.save(lg.undo(d, later=[]), 3)
    assert lg.after(lg.undo(c, later=[])) == lg.states[0]


ORDER = (
    'option "operating_currency" "USD"\n'
    "2024-01-01 open Assets:Cash USD\n"
    "2024-01-01 open Expenses:Food USD\n"
    "2024-01-01 open Assets:Bank USD\n"
)
TXNS = (
    'option "operating_currency" "USD"\n'
    "2024-01-01 open Assets:Cash USD\n"
    "2024-01-01 open Expenses:Food USD\n"
    "\n"
    '2024-01-05 * "Zed" "second-sorted first"\n'
    "  Expenses:Food  1.00 USD\n"
    "  Assets:Cash\n"
    '2024-01-05 * "Mid" "kept"\n'
    "  Expenses:Food  2.00 USD\n"
    "  Assets:Cash\n"
    '2024-01-05 * "Abe" "first-sorted last"\n'
    "  Expenses:Food  3.00 USD\n"
    "  Assets:Cash\n"
)


@pytest.mark.parametrize("lines", [(3, 4), (2, 3, 4)], ids=["two-in-descending-text-order", "three"])
def test_adjacent_deletes_are_undone_in_their_order(tmp_path: Path, lines: tuple[int, ...]) -> None:
    """Verifier V1 (round 1, High) and V2-2 (round 2): put-backs on one place come back in the change's recorded
    order, never sorted by their text: `open Expenses:Food` then `open Assets:Bank` is in descending text order, so a
    sort by text would swap them (a pair in ascending order would pass by coincidence)."""
    lg = Ledger.make(tmp_path, {"main.beancount": ORDER})
    c = lg.edit(1, [pr.DeleteReq(target(lg, n)) for n in lines])
    assert lg.after(lg.undo(c)) == lg.states[0]


def test_two_deletes_a_later_delete_brought_together_keep_their_order(tmp_path: Path) -> None:
    lg = Ledger.make(tmp_path, {"main.beancount": TXNS})
    c = lg.edit(1, [pr.DeleteReq(target(lg, 5)), pr.DeleteReq(target(lg, 11))])
    lg.edit(2, [pr.DeleteReq(target(lg, line_of(lg, '"Mid"')))])
    text = lg.after(lg.undo(c))[lg.root].decode()
    assert text == TXNS.replace('2024-01-05 * "Mid" "kept"\n  Expenses:Food  2.00 USD\n  Assets:Cash\n', "")


# ---- ties: a put-back whose place later changes wrote text at (ADR-0074 as amended, S0262 fix round 4) ---------------


BEAN_LOADER: Any = loader  # Beancount's loader and price map, untyped
BEAN_PRICES: Any = prices


def _results_of(entries: Any, errors: Any) -> tuple[object, ...]:
    booked = sorted(
        repr(e._replace(meta=None, postings=[p._replace(meta=None) for p in e.postings]))
        if isinstance(e, data.Transaction)
        else repr(e._replace(meta=None))
        for e in entries
    )
    price_map = BEAN_PRICES.build_price_map(entries)
    per_day = sorted((str(pair), tuple(BEAN_PRICES.get_all_prices(price_map, pair))) for pair in price_map)
    events = {(e.type, e.date): e.description for e in entries if isinstance(e, data.Event)}
    return booked, per_day, sorted(events.items()), sorted(type(e).__name__ for e in errors)


def whole_results(files: Mapping[str, bytes], tmp: Path) -> tuple[object, ...]:
    """Beancount's results of the whole ledger (`main.beancount` with what it includes, written to a new folder in
    `tmp`), with the file position left out, worked out from a full load and never from the producer's rule: every
    entry as booked, without its location (a lot a sale used changes its booked cost); each commodity pair's prices
    by day; each event type's value by day; the kinds of the errors. Beancount sorts entries of one date and kind by
    line number alone, across files, so an order changed in one file can change a number another file's entry gives."""
    folder = Path(tempfile.mkdtemp(dir=tmp))
    for path, text in files.items():
        (folder / Path(path).name).write_bytes(text)
    entries, errors, _ = BEAN_LOADER.load_file(str(folder / "main.beancount"))
    return _results_of(entries, errors)


ORDER_HEAD = (
    'option "operating_currency" "USD"\n'
    'option "booking_method" "FIFO"\n'
    "2024-01-01 open Assets:Cash USD\n"
    "2024-01-01 open Assets:Stock STK\n"
    "2024-01-01 open Income:Gains USD\n"
    "2024-01-01 open Expenses:Food USD\n"
    "\n"
)
SALE = '2024-01-09 * "sell one"\n  Assets:Stock  -1 STK {}\n  Assets:Cash  25.00 USD\n  Income:Gains\n'


def _lot(cost: str, narration: str = "buy") -> str:
    return f'2024-01-07 * "{narration}"\n  Assets:Stock  1 STK {{{cost} USD}}\n  Assets:Cash  -{cost} USD\n'


def _meal(amount: str, at: str = "") -> str:
    return f'2024-01-07 * "meal {amount}"\n  Expenses:Food  {amount} USD{at}\n  Assets:Cash\n'


def _priced(amount: str) -> str:
    return f'2024-01-07 * "bought at {amount}"\n  Assets:Stock  1 STK @ {amount} USD\n  Assets:Cash\n'


# Neighbouring entries X and Y, then Z. Where the order is a number: a FIFO sale takes the oldest lot, and of two lots
# of one day the one first in the file (Z holds a third lot of that day, so the sale books whatever is deleted); the
# later of two prices of one pair on one day; the later of two events of one type on one day. Where it is not: other
# dates, other kinds, plain meals, identical lots. Every one is a tie when it is one.
ORDER_SHAPES: dict[str, tuple[str, str, str, str]] = {
    "different-dates": ("", '2024-01-06 note Assets:Cash "X"\n', '2024-01-07 note Assets:Cash "Y"\n', ""),
    "different-kinds": ("", "2024-01-07 open Assets:Other USD\n", '2024-01-07 note Assets:Cash "Y"\n', ""),
    "same-day-plain-transactions": ("", _meal("1.00"), _meal("2.00"), ""),
    "identical-same-day-lots": ("", _lot("10.00"), _lot("10.00"), _lot("30.00", "third lot") + SALE),
    "same-day-lots": ("", _lot("10.00"), _lot("20.00"), _lot("30.00", "third lot") + SALE),
    "same-day-prices-of-one-pair": ("", "2024-01-07 price STK 10.00 USD\n", "2024-01-07 price STK 20.00 USD\n", ""),
    "same-day-events-of-one-type": ("", '2024-01-07 event "city" "Paris"\n', '2024-01-07 event "city" "Rome"\n', ""),
    "same-day-transactions-with-a-price": (
        'plugin "beancount.plugins.implicit_prices"\n',
        _priced("10.00"),
        _priced("20.00"),
        "",
    ),
}


def order_ledger(tmp_path: Path, shape: str) -> tuple[Ledger, str, str]:
    head, x, y, z = ORDER_SHAPES[shape]
    text = head + ORDER_HEAD + x + y + z + '2024-01-10 note Assets:Cash "end"\n'
    return Ledger.make(tmp_path, {"main.beancount": text}), x, y


def tie(lg: Ledger, x: str, y: str, flow: str, name: str = "main.beancount") -> sd.Produced | se.Refusal:
    """The two ties of the options note `design/inbox/answered/20261208-undo-order-of-put-backs.md`, each ending in
    the undo whose put-back lands on the very place where a later undo put its own back. `oldest-first` (RT2-1):
    change 1 deletes X, change 2 deletes Y, undo 1, then undo 2 (its request holds undo 1's record). `later-sent`:
    change C deletes Y, a later K deletes X (just before it), K is undone, then C (its request holds K's and its
    undo's records). `shifted`: as `oldest-first`, with a change between undo 1 and undo 2 that lengthens an entry
    before both, so the tie is carried to the text now."""

    def gone(text: str) -> pr.Request:
        first = text.split("\n")[0]
        lines = lg.text(name).split("\n")
        return pr.DeleteReq(target(lg, next(i for i, t in enumerate(lines, 1) if t == first), name))

    if flow in {"oldest-first", "shifted"}:
        c1 = lg.edit(1, [gone(x)])
        c2 = lg.edit(2, [gone(y)])
        lg.save(lg.undo(c1), 3)
        if flow == "shifted":
            food = target(lg, line_of(lg, "open Expenses:Food"))
            longer = f'2024-01-01 open Expenses:Food USD\n  memo: "{"m" * 200}"\n'
            lg.edit(4, [pr.ReplaceReq(food, longer)])
            assert lg.text().index("memo:") < lg.text().index(x)
        return lg.produce(c2)
    c = lg.edit(1, [gone(y)])
    k = lg.edit(2, [gone(x)])
    lg.save(lg.undo(k), 3)
    return lg.produce(c)


FLOWS = ["oldest-first", "later-sent", "shifted"]


@pytest.mark.parametrize("flow", FLOWS)
@pytest.mark.parametrize("shape", ORDER_SHAPES)
def test_every_tie_is_refused_whatever_the_entries(tmp_path: Path, shape: str, flow: str) -> None:
    """ADR-0074 as amended (owner, 2026-12-08: "Refuse every tie"): a put-back on the very place where a later undo
    put its own back is refused `order_unknown`, nothing planned, for every pair of entries: same-day lots, prices,
    events and priced transactions, where the order is a number, and other dates, other kinds, plain meals and
    identical lots, where it is not (a refusal, never a wrong result)."""
    lg, x, y = order_ledger(tmp_path, shape)
    got = refusal(tie(lg, x, y, flow), se.Reason.ORDER_UNKNOWN)
    assert (got.path, got.later) == (lg.root, ())


@pytest.mark.parametrize("shape", ORDER_SHAPES)
def test_with_the_later_change_and_its_undo_left_out_the_put_back_is_exact(tmp_path: Path, shape: str) -> None:
    """The `later-sent` tie is gone when the sidecar leaves out the later change and its undo, next to each other in
    the chain (they cancel): nothing was written at the place since, and the file is the bytes before the change."""
    lg, x, y = order_ledger(tmp_path, shape)
    before = lg.files[lg.root]
    tie(lg, x, y, "later-sent")
    assert lg.after(lg.undo(lg.history[0]["change_id"], later=[]))[lg.root] == before


# The cross-file shapes of red team RT3-1 (round 3): Beancount sorts entries of one date and kind by line number
# alone, across files, so two entries of `other.beancount` put back in another order move a line number past an
# entry of `main.beancount`. (a) X a price of the day of main's price; Y a note of another date, long enough to move
# X's line past main's. (b) X a same-day transfer of the lot main buys; Y a same-day meal with metadata lines.
CROSS: dict[str, tuple[str, str, str]] = {
    "price-past-a-price-in-main": (
        'include "other.beancount"\n'
        "2024-01-01 open Assets:Cash USD\n"
        "2024-01-07 price STK 10.00 USD\n"
        "2024-01-01 commodity STK\n",
        "2024-01-07 price STK 20.00 USD\n",
        '2024-01-08 note Assets:Cash "Y"\n  memo: "1"\n  memb: "2"\n  memc: "3"\n  memd: "4"\n',
    ),
    "transfer-past-a-lot-in-main": (
        'include "other.beancount"\n'
        'option "booking_method" "FIFO"\n'
        '2024-01-07 * "buy at cost"\n  Assets:Stock  1 STK {10.00 USD}\n  Assets:Cash  -10.00 USD\n'
        "2024-01-01 open Assets:Cash\n2024-01-01 open Assets:Stock\n2024-01-01 open Expenses:Food\n"
        "2024-01-01 open Income:Other\n",
        '2024-01-07 * "gift out"\n  Assets:Stock  -1 STK\n  Income:Other  1 STK\n',
        '2024-01-07 * "meal"\n  Expenses:Food  1.00 USD\n  Assets:Cash  -1.00 USD\n  memo: "a"\n  memb: "b"\n',
    ),
}


@pytest.mark.parametrize("shape", CROSS)
def test_a_tie_in_an_included_file_is_refused_where_another_files_order_makes_it_a_number(
    tmp_path: Path, shape: str
) -> None:
    """Red team RT3-1 and verifier V3-2 (round 3): with the allow-list, X and Y (other dates, or plain same-day
    transactions) were put back in another order, and the whole ledger's price of the day, or whether the lot books,
    changed. Every tie is now refused, these included (the premise checked on the whole ledger)."""
    main, x, y = CROSS[shape]
    z = '2024-01-09 note Assets:Cash "Z"\n'
    lg = Ledger.make(tmp_path, {"main.beancount": main, "other.beancount": x + y + z})
    swapped = {**lg.files, lg.path("other.beancount"): (y + x + z).encode()}
    assert whole_results(swapped, tmp_path) != whole_results(lg.files, tmp_path)  # the premise: a number
    got = refusal(tie(lg, x, y, "oldest-first", "other.beancount"), se.Reason.ORDER_UNKNOWN)
    assert got.path == lg.path("other.beancount")


# ---- on bare records: each change's splices applied to the text before it, the hashes chained -----------------------


Z64 = "0" * 64
BARE = "/f"


def bare(change_id: str, splices: Sequence[undo.Splice]) -> dict[str, Any]:
    """A record of one file `/f` with these splices (hashes not read by the carry)."""
    rows = [{"start": s.start, "end": s.end, "old": s.old, "new": s.new, "at": at} for s, at in undo.with_at(splices)]
    return {"change_id": change_id, "files": [{"path": BARE, "pre_sha": Z64, "post_sha": Z64, "splices": rows}]}


def chained(text: str, changes: Sequence[tuple[str, Sequence[undo.Splice]]]) -> tuple[list[dict[str, Any]], str]:
    """Records of `/f` from `text`: each change's splices (in its old text) applied to the text before it, as the
    trail keeps them, with the hashes chained; the records and the text now."""
    records: list[dict[str, Any]] = []
    for change_id, splices in changes:
        parts: list[str] = []
        pos = 0
        for s in splices:
            assert text[s.start : s.end] == s.old, (change_id, s)
            parts += [text[pos : s.start], s.new]
            pos = s.end
        new = "".join([*parts, text[pos:]])
        record = bare(change_id, splices)
        record["files"][0].update(pre_sha=sha(text.encode()), post_sha=sha(new.encode()))
        records.append(record)
        text = new
    return records, text


def produce_bare(text: str, changes: Sequence[tuple[str, Sequence[undo.Splice]]], which: int = 0) -> str | se.Refusal:
    """The undo of change `which`, every one after it later: the text it plans, or its refusal."""
    records, now = chained(text, changes)
    snapshot = se.Snapshot({BARE: now.encode()})
    made = undo.produce(snapshot, {"change": records[which], "later": records[which + 1 :]}, BARE)
    if isinstance(made, se.Refusal):
        return made
    applied = se.apply_edits(snapshot, made.plan)
    assert isinstance(applied, se.Applied), applied
    return applied.files[BARE].decode() if BARE in applied.files else now


def bare_refusal(got: str | se.Refusal, reason: se.Reason) -> se.Refusal:
    assert isinstance(got, se.Refusal), got
    assert got.reason == reason, got
    return got


def _gone(at: int, text: str) -> undo.Splice:
    return undo.Splice(at, at + len(text), text, "")


def _put(at: int, text: str) -> undo.Splice:
    return undo.Splice(at, at, "", text)


H = ORDER_HEAD
R = '2024-01-10 note Assets:Cash "end"\n'


def test_v3_1_an_insert_after_an_earlier_put_back_at_the_place_is_a_tie_too() -> None:
    """Verifier V3-1 (round 3, High): file H X D R. K deletes X, C deletes D, K is undone (X back at C's place), then
    W is added right after X, at the end of what was written at the place. D before or after W is the day's price:
    refused `order_unknown`, as W added at the very place is."""
    x = '2024-01-05 * "earlier meal"\n  Expenses:Food  3.00 USD\n  Assets:Cash\n'
    d, w = "2024-01-07 price STK 10.00 USD\n", "2024-01-07 price STK 20.00 USD\n"
    n = len(H)
    flow = [("k", [_gone(n, x)]), ("c", [_gone(n, d)]), ("uk", [_put(n, x)]), ("w", [_put(n + len(x), w)])]
    got = produce_bare(H + x + d + R, flow, which=1)
    bare_refusal(got, se.Reason.ORDER_UNKNOWN)
    at_place = produce_bare(H + d + R, [("c", [_gone(n, d)]), ("w", [_put(n, w)])])
    bare_refusal(at_place, se.Reason.ORDER_UNKNOWN)


def test_v3_4_text_written_at_the_place_that_holds_no_entry_is_a_tie_too() -> None:
    """Verifier V3-4 (round 3): a later change wrote `pushtag #trip` at the place of the deleted meal; whether the
    meal goes back after it decides its tag. Refused like every tie, whatever the text holds."""
    m = _meal("1.00")
    got = produce_bare(H + m + R, [("c", [_gone(len(H), m)]), ("t", [_put(len(H), "pushtag #trip\n")])])
    bare_refusal(got, se.Reason.ORDER_UNKNOWN)


def test_identical_put_backs_on_one_place_are_refused_too() -> None:
    """With the allow-list gone, two identical texts on one place are a tie like any other (ADR-0074 as amended:
    a refusal, never a wrong result). "Y Y": C deleted the first, K the second, K undone; and "P Y Q" with Y = "P Q",
    C deleting Y, K1 the first P, K2 the last Q, both undone at C's very place."""
    y = _lot("10.00") + _lot("20.00")
    one = produce_bare(y + y, [("k", [_gone(0, y)]), ("c", [_gone(0, y)]), ("u", [_put(0, y)])], which=1)
    bare_refusal(one, se.Reason.ORDER_UNKNOWN)
    p, q = _lot("10.00"), _lot("20.00")
    flow = [
        ("c", [_gone(len(p), y)]),
        ("k1", [_gone(0, p)]),
        ("k2", [_gone(0, q)]),
        ("u2", [_put(0, q)]),
        ("u1", [_put(0, p)]),
    ]
    two = produce_bare(p + y + q, flow)
    bare_refusal(two, se.Reason.ORDER_UNKNOWN)


def test_a_later_delete_beside_the_place_is_not_a_tie_and_the_put_back_is_exact() -> None:
    """A later delete writes no text: X D Y, C deletes D, K deletes X just before it and L deletes Y just after it;
    undoing C puts D back between what stood around them, exactly."""
    x, d, y = _meal("1.00"), _meal("2.00"), _meal("3.00")
    n = len(H)
    flow = [("c", [_gone(n + len(x), d)]), ("k", [_gone(n, x)]), ("l", [_gone(n, y)])]
    assert produce_bare(H + x + d + y + R, flow) == H + d + R


@pytest.mark.parametrize("side", ["before", "after"])
def test_a_later_replace_that_starts_or_ends_at_the_place_is_a_tie(side: str) -> None:
    """A later splice that replaces a range ending (or starting) at a deleted text's place writes text there: its new
    text may hold an undo's put-back of text that stood beside the deleted one (an undo's edits are joined into one
    run), so the side cannot be told: refused."""
    x, d, y = _meal("1.00"), _meal("2.00"), _meal("3.00")
    n = len(H)
    edit = (
        [undo.Splice(n, n + len(x), x, _meal("1.50"))]
        if side == "before"
        else [undo.Splice(n + len(x), n + len(x) + len(y), y, _meal("3.50"))]
    )
    got = produce_bare(H + x + d + y + R, [("c", [_gone(n + len(x), d)]), ("e", edit)])
    bare_refusal(got, se.Reason.ORDER_UNKNOWN)


# A part of an entry put back (verifier V3-3, red team RT3-2, round 3): a posting line goes back into whatever entry
# stands before its place; only its own entry, untouched since, makes that exact.
_T_HEAD = '2024-01-06 * "t"\n  Expenses:Food  2.00 USD\n'
_P = "  Assets:Cash  -2.00 USD\n"
_E = '2024-01-05 * "e"\n  Expenses:Food  1.00 USD\n  Assets:Cash\n'


def test_v3_3_a_posting_line_whose_entry_was_deleted_since_is_refused_naming_the_delete() -> None:
    """C deleted the posting line P of T; D then deleted T's other lines, a range ending at P's place. P would go
    back into E, the entry before: D is named (`touched_later`), undo it first."""
    n = len(H) + len(_E)
    flow = [("c", [_gone(n + len(_T_HEAD), _P)]), ("d", [_gone(n, _T_HEAD)])]
    got = produce_bare(H + _E + _T_HEAD + _P + R, flow)
    assert bare_refusal(got, se.Reason.TOUCHED_LATER).later == ("d",)


_AT_P = len(H + _E + _T_HEAD)
_E_FOOD = len(H) + _E.index("Expenses:Food")
_T_FOOD = len(H + _E) + _T_HEAD.index("Expenses:Food")


@pytest.mark.parametrize(
    ("later", "named"),
    [
        ([("m", [_put(len(H), '2024-01-04 note Assets:Cash "m"\n')])], ()),
        ([("e", [undo.Splice(_E_FOOD, _E_FOOD + 13, "Expenses:Food", "Assets:Cash")])], ()),
        ([("t", [undo.Splice(_T_FOOD, _T_FOOD + 13, "Expenses:Food", "Assets:Cash")])], ("t",)),
        ([("r", [undo.Splice(len(H + _E), _AT_P, _T_HEAD, _T_HEAD.replace("2.00", "2.50"))])], ("r",)),
        (  # its entry, then a change before it that moves it: every later change is read back to C's text
            [
                ("t", [undo.Splice(_T_FOOD, _T_FOOD + 13, "Expenses:Food", "Assets:Cash")]),
                ("m", [_put(len(H), '2024-01-04 note Assets:Cash "m"\n')]),
            ],
            ("t",),
        ),
        ([("b", [_put(len(H + _E), '2024-01-06 note Assets:Cash "b"\n')])], ("b",)),  # closed at its start too
    ],
    ids=[
        "a-change-elsewhere",
        "a-change-to-another-entry",
        "a-token-of-its-entry",
        "its-entry-replaced",
        "its-entry-then-a-change-before-it",
        "an-entry-added-right-before-it",
    ],
)
def test_a_part_of_an_entry_goes_back_only_into_its_own_entry_untouched_since(
    later: list[tuple[str, list[undo.Splice]]], named: tuple[str, ...]
) -> None:
    """C deleted T's last posting line P (as an edit of M4 may): with a later change elsewhere, or to another entry,
    P goes back exactly (the later change alone on the text before C); with a later change to T itself (a token, or
    T replaced: a range ending at P's place), that change is named, undo it first (red team RT3-2: never into a
    changed or another entry)."""
    text = H + _E + _T_HEAD + _P + R
    got = produce_bare(text, [("c", [_gone(_AT_P, _P)]), *later])
    if named:
        assert bare_refusal(got, se.Reason.TOUCHED_LATER).later == named
        return
    assert got == chained(text, later)[1]  # every later splice lies before P: the same places without C


def test_a_posting_line_added_into_an_entry_deleted_since_is_refused_naming_the_delete() -> None:
    """The text now side of the rule (part of an entry "of the snapshot"): C added a posting line P at T's end; D then
    deleted T's other lines, so P now stands in E. Undoing C would take P out of E, which never held it: D is named."""
    flow = [("c", [_put(_AT_P, _P)]), ("d", [_gone(len(H + _E), _T_HEAD)])]
    got = produce_bare(H + _E + _T_HEAD + R, flow)
    assert bare_refusal(got, se.Reason.TOUCHED_LATER).later == ("d",)


def test_a_part_of_an_entry_at_its_start_is_held_to_its_entry_too() -> None:
    """C rewrote T's first line only (a part that begins at the entry's start and ends inside it); a later rename in
    T's posting is named (the rule holds whichever end of the span is inside the entry)."""
    line = '2024-01-06 * "t"\n'
    c = ("c", [undo.Splice(len(H + _E), len(H + _E) + len(line), line, line.replace('"t"', '"t2"'))])
    food = _T_FOOD + 1  # the posting moved by the longer first line
    t = ("t", [undo.Splice(food, food + 13, "Expenses:Food", "Assets:Cash")])
    got = produce_bare(H + _E + _T_HEAD + _P + R, [c, t])
    assert bare_refusal(got, se.Reason.TOUCHED_LATER).later == ("t",)


def test_the_put_back_is_read_at_its_place_in_the_result_after_the_changes_other_put_backs() -> None:
    """C deleted a long note X near the top and the posting line P of T; a later rename in T's first posting is named:
    P's place in the result is read after X is back (an X longer than E and T's first lines would otherwise hide it)."""
    x = '2024-01-02 note Assets:Cash "x"\n' + "".join(f'  m{k}: "{"v" * 20}"\n' for k in range(8))
    text = H + x + _E + _T_HEAD + _P + R
    c = ("c", [_gone(len(H), x), _gone(len(H + x + _E + _T_HEAD), _P)])
    t = ("t", [undo.Splice(_T_FOOD, _T_FOOD + 13, "Expenses:Food", "Assets:Cash")])
    got = produce_bare(text, [c, t])
    assert bare_refusal(got, se.Reason.TOUCHED_LATER).later == ("t",)


def test_every_later_change_its_entry_reaches_back_to_is_named() -> None:
    """C deleted T's last posting line; L1 renamed E's account; L2 then rewrote E and T's first line as one run: L2
    touched T, and reading back over L2's range reaches L1's text, so both are named (as for the span itself)."""
    line = '2024-01-06 * "t"\n'
    l1 = ("l1", [undo.Splice(_E_FOOD, _E_FOOD + 13, "Expenses:Food", "Assets:Cash")])
    e1 = _E.replace("Expenses:Food", "Assets:Cash")
    l2 = ("l2", [undo.Splice(len(H), len(H + e1) + len(line), e1 + line, e1.replace("1.00", "1.50") + line)])
    got = produce_bare(H + _E + _T_HEAD + _P + R, [("c", [_gone(_AT_P, _P)]), l1, l2])
    assert bare_refusal(got, se.Reason.TOUCHED_LATER).later == ("l1", "l2")


def test_one_tied_put_back_refuses_the_whole_change(tmp_path: Path) -> None:
    """C deleted an `open` near the top and the lunch, the file's last entry; a later add went to the end, the lunch's
    very place. The `open` is not tied, the lunch is: the undo is refused (`order_unknown`)."""
    lg = Ledger.make(tmp_path)
    c = lg.edit(1, [pr.DeleteReq(target(lg, 4)), pr.DeleteReq(target(lg, 7))])
    lg.add(2)
    assert refusal(lg.produce(c), se.Reason.ORDER_UNKNOWN).later == ()


# ---- the carry, on bare records (verifier V2-3, round 2) ------------------------------------------------------------


def test_a_later_insert_at_the_start_of_a_span_goes_before_it_untouched() -> None:
    """Only a point at an empty span's very place goes after it; at a span's start, a later insert shifts the span
    and does not touch it (kills the mutant that drops `a < b` from `_before`)."""
    assert undo._carried(5, 8, [undo.Splice(5, 5, "", "XY")]) == (7, 10, False)  # pyright: ignore[reportPrivateUsage]


def test_a_later_change_that_touches_the_grown_span_at_its_last_character_is_named() -> None:
    """C wrote "bcd" into "aXe"; D made its "c" "CCCC", so the span grows to "bCCCCd"; E then changed that span's last
    character: both are named (kills the mutant that carries the span without the touching splices' growth)."""
    c = [undo.Splice(1, 2, "X", "bcd")]  # "aXe" -> "abcde"
    d = [undo.Splice(2, 3, "c", "CCCC")]  # -> "abCCCCde"
    e = [undo.Splice(6, 7, "d", "D")]  # -> "abCCCCDe"
    r = undo.request_of({"change": bare("c", c), "later": [bare("d", d), bare("e", e)]})
    assert isinstance(r, undo.Request)
    got = undo._mapped(r.change, r.later, "/f", "abCCCCDe")  # pyright: ignore[reportPrivateUsage]
    assert isinstance(got, se.Refusal)
    assert (got.reason, got.later) == (se.Reason.TOUCHED_LATER, ("d", "e"))


# ---- an outside edit: refused (owner, 2026-12-08: "No fallback") -----------------------------------------------------


def outside(lg: Ledger, change: str, name: str = "main.beancount") -> None:
    path = lg.path(name)
    lg.write(path, lg.files[path].decode().replace(MAIN[:34], MAIN[:34] + change, 1).encode())


def test_after_an_outside_edit_the_undo_is_refused_as_changed_outside(tmp_path: Path) -> None:
    lg = Ledger.make(tmp_path)
    c = lg.add(1)
    outside(lg, "; an edit made in another editor\n")
    assert refusal(lg.produce(c), se.Reason.CHANGED_OUTSIDE).path == lg.root


def test_an_outside_edit_between_the_change_and_a_later_one_is_refused_as_changed_outside(tmp_path: Path) -> None:
    """The red team's A13: the later records still chain to the file now, but not to the change."""
    lg = Ledger.make(tmp_path)
    c = lg.add(1)
    outside(lg, "; outside\n")
    lg.edit(2, [pr.DeleteReq(target(lg, line_of(lg, "Dinner")))])
    lg.add(3)
    refusal(lg.produce(c), se.Reason.CHANGED_OUTSIDE)


def test_an_outside_edit_after_the_last_later_change_is_refused_as_changed_outside(tmp_path: Path) -> None:
    lg = Ledger.make(tmp_path)
    c = lg.add(1)
    lg.add(2, dinner(day=4, narration="Second"))
    outside(lg, "; outside\n")
    refusal(lg.produce(c), se.Reason.CHANGED_OUTSIDE)


INJECTED = '\n2024-02-04 * "Injected" "not in the ledger before"\n  Expenses:Food  999.00 USD\n  Assets:Cash\n'


def claims_it_replaced(record: dict[str, Any], old: str) -> dict[str, Any]:
    """The record with its first file's first splice claiming it replaced `old` (an insert made a replace), its shape
    still valid: the range as long as `old`, its place in the new text unchanged (a damaged or hand-edited record)."""
    f = record["files"][0]
    s = f["splices"][0]
    assert s["old"] == ""
    return {**record, "files": [{**f, "splices": [{**s, "end": s["start"] + len(old), "old": old}, *f["splices"][1:]]}]}


def test_s0281_rt_f1_a_change_whose_old_text_never_stood_there_is_changed_outside_never_planned(
    tmp_path: Path,
) -> None:
    """S0281 red team RT-F1 (c to a): the hashes chained only forward, so a record of the right shape whose `old`
    text is not what the file held put that text back, and the undo was planned, prepared and would read "undone".
    The chain is now walked back too: the text now with the change's splices undone must hash to its `pre_sha`.
    Must not pass: planned, or refused for any other reason."""
    lg = Ledger.make(tmp_path)
    c = lg.add(1)
    record = claims_it_replaced(lg.history[0], INJECTED)
    assert refusal(lg.produce(c, later=[], record=record), se.Reason.CHANGED_OUTSIDE).path == lg.root


def test_s0281_rt_f1_a_later_record_whose_old_text_never_stood_there_is_changed_outside(tmp_path: Path) -> None:
    """The same walk through the later records, newest first: a later change (here one that touches nothing of the
    change's) whose recorded `old` text is wrong breaks the chain back, so its record no longer tells the file's past.
    Must not pass: planned (the untampered request is, below)."""
    lg = Ledger.make(tmp_path)
    c = lg.add(1)
    lg.add(2, dinner(day=4, narration="Second"))
    assert isinstance(lg.produce(c), sd.Produced)
    later = [claims_it_replaced(lg.history[1], INJECTED)]
    assert refusal(lg.produce(c, later=later), se.Reason.CHANGED_OUTSIDE).path == lg.root


LONE = "\ud800"  # a lone surrogate: JSON's escape carries one, no UTF-8 file can hold it


def with_text(record: dict[str, Any], key: str, text: str) -> dict[str, Any]:
    """The record with its first file's first splice's `key` ("old" or "new") replaced by `text`, of the same length
    (its shape otherwise valid: the range as long as `old`, its place in the new text unchanged)."""
    f = record["files"][0]
    s = f["splices"][0]
    end = s["start"] + len(text) if key == "old" else s["end"]
    return {**record, "files": [{**f, "splices": [{**s, key: text, "end": end}, *f["splices"][1:]]}]}


def test_s0297_f1_a_lone_surrogate_in_the_changes_own_old_text_is_a_request_fault_never_raised(
    tmp_path: Path,
) -> None:
    """S0281 round 2, verifier F1 (BL-0490): a record whose `old` holds a lone surrogate raised `UnicodeEncodeError`
    in `_undone` (the change's own text put back, then encoded). No file can hold that text and no save records one,
    so the request does not hold together: `bad_request`, from the request's shape check, before any walk (S0297 D1).
    Must not pass: raised, planned, or refused for another reason."""
    lg = Ledger.make(tmp_path)
    c = lg.add(1)
    record = claims_it_replaced(lg.history[0], "x" + LONE)
    made = refusal(lg.produce(c, later=[], record=record), se.Reason.BAD_REQUEST)
    assert "UTF-8" in made.detail


def test_s0297_f1_a_lone_surrogate_in_a_later_records_old_text_is_a_request_fault_never_raised(
    tmp_path: Path,
) -> None:
    """The same in a later record (it raised in `_rewound`, the later record's text put back while the chain is
    walked back). Must not pass: raised, planned (the untampered request is), or another reason."""
    lg = Ledger.make(tmp_path)
    c = lg.add(1)
    lg.add(2, dinner(day=4, narration="Second"))
    assert isinstance(lg.produce(c), sd.Produced)
    later = [claims_it_replaced(lg.history[1], LONE)]
    made = refusal(lg.produce(c, later=later), se.Reason.BAD_REQUEST)
    assert "UTF-8" in made.detail


@pytest.mark.parametrize("which", ["change", "later"])
def test_s0297_f1_a_lone_surrogate_in_a_new_text_is_the_same_request_fault(tmp_path: Path, which: str) -> None:
    """A `new` text no file can hold is refused by the same check (it was refused only later, as text that does not
    stand in the file). Must not pass: another detail, or planned."""
    lg = Ledger.make(tmp_path)
    c = lg.add(1)
    lg.add(2, dinner(day=4, narration="Second"))
    first, second = lg.history[0], lg.history[1]
    if which == "change":
        new = first["files"][0]["splices"][0]["new"]
        made = lg.produce(c, record=with_text(first, "new", new[:-1] + LONE))
    else:
        new = second["files"][0]["splices"][0]["new"]
        made = lg.produce(c, later=[with_text(second, "new", new[:-1] + LONE)])
    assert "UTF-8" in refusal(made, se.Reason.BAD_REQUEST).detail


def test_s0297_text_beyond_ascii_and_beyond_the_bmp_is_undone_exactly(tmp_path: Path) -> None:
    """@regression-guard (held on the base): the check refuses only a lone surrogate; accented text, CJK and an emoji
    outside the Basic Multilingual Plane (one code point here; JSON writes it as a surrogate pair) undo exactly."""
    lg = Ledger.make(tmp_path)
    c = lg.add(1, dinner(narration="Dîner 晚饭 \U0001f35c"))
    lg.add(2, dinner(day=4, narration="Déjeuner \U0001f96a"))
    before = lg.states[0]
    assert "\U0001f35c" in lg.history[0]["files"][0]["splices"][0]["new"]
    lg.save(lg.undo(cid(2), later=[]), 3)
    lg.save(lg.undo(c, later=[]), 4)  # the second and its undo leave the bytes after the first: the chain holds
    assert lg.files == before


def test_a_last_post_sha_that_is_not_the_file_now_is_changed_outside(tmp_path: Path) -> None:
    lg = Ledger.make(tmp_path)
    c = lg.add(1)
    record = dict(lg.history[0], files=[dict(lg.history[0]["files"][0], post_sha="0" * 64)])
    refusal(lg.produce(c, record=record), se.Reason.CHANGED_OUTSIDE)


def test_an_outside_edit_between_two_later_changes_is_refused_as_changed_outside(tmp_path: Path) -> None:
    """Verifier V2-1 (round 2): C and D saved, the file edited outside, then E saved: the trail's own records break
    between D and E. Every break of the chain is an outside edit to the user (owner, 2026-12-08: "No fallback")."""
    lg = Ledger.make(tmp_path)
    c = lg.add(1)
    lg.add(2, dinner(day=4, narration="Second"))
    lg.write(lg.root, (lg.text() + "; an edit made in another editor\n").encode())
    lg.add(3, dinner(day=5, narration="Third"))
    refusal(lg.produce(c), se.Reason.CHANGED_OUTSIDE)


def test_later_records_that_do_not_chain_among_themselves_are_refused_as_changed_outside(tmp_path: Path) -> None:
    """RT-4 and V2-1: later records out of order, one missing between them, or a later change left out while its undo
    is sent: the records cannot tell these from an outside edit, so each is `changed_outside`, never a plan (a request
    the sidecar built wrong is W2c's fault, for W2c's tests: BL-0452)."""
    lg = Ledger.make(tmp_path)
    c = lg.add(1)
    lg.add(2, dinner(day=4, narration="Second"))
    lg.add(3, dinner(day=5, narration="Third"))
    lg.add(4, dinner(day=6, narration="Fourth"))
    second, third, fourth = lg.history[1:4]
    refusal(lg.produce(c, later=[third, second, fourth]), se.Reason.CHANGED_OUTSIDE)
    refusal(lg.produce(c, later=[second, fourth]), se.Reason.CHANGED_OUTSIDE)
    assert isinstance(lg.produce(c, later=[second, third, fourth]), sd.Produced)
    lg.save(lg.undo(cid(4), later=[]), 5)
    refusal(lg.produce(c, later=[second, third, lg.history[4]]), se.Reason.CHANGED_OUTSIDE)  # the fourth left out


def test_a_pair_left_out_that_does_not_cancel_is_refused_never_planned(tmp_path: Path) -> None:
    """The cancel-pair must-not-pass: a later change left out without its undo (or with something that does not put
    its bytes back) breaks the chain, so the undo is refused."""
    lg = Ledger.make(tmp_path)
    c = lg.add(1)
    lg.add(2, dinner(day=4, narration="Second"))  # not undone: leaving it out is not a cancelling pair
    refusal(lg.produce(c, later=[]), se.Reason.CHANGED_OUTSIDE)


# ---- round 4 (S0262): what is left to the contract, a later rename, which refusal wins -------------------------------

R4_OPENS = (
    'option "operating_currency" "USD"\n2024-01-01 open Assets:Cash USD\n2024-01-01 open Expenses:Food USD\n'
    '2024-01-01 open Expenses:Fun USD\n2024-01-01 open Liabilities:Card USD\ninclude "other.beancount"\n'
)
R4_T = '2024-01-05 * "e23"\n  Expenses:Food  58.00 USD\n'
R4_P = "  Assets:Cash\n"
R4_T0 = '2024-01-07 * "t"\n  Expenses:Fun  5.00 USD\n  Liabilities:Card'
R4_E = "  Expenses:Food  10.00 USD\n  Assets:Cash\n"


@pytest.mark.parametrize(
    ("before", "entry", "line", "after"),
    [
        ('2024-01-07 note Assets:Cash "n21"\n', R4_T, R4_P, ""),
        ('2024-01-07 note Assets:Cash "n21"\n', R4_T, R4_P, R),
        ("pushtag #trip\n", R4_T, R4_P, ""),
        ("pushtag #trip\n", R4_T, R4_P, R),
        ("", R4_T, R4_P, ""),
        ("", R4_T, R4_P, R),
        ("; a comment\n", R4_T, R4_P, ""),
        ("; a comment\n", R4_T, R4_P, R),
        ('2024-01-07 * "a\nsecond"\n' + R4_E, R4_T0 + "\n", "  Expenses:Fun  3.00 USD\n", R),
        ('2024-01-07 * "a"\n' + R4_E, R4_T0, "\n  Expenses:Fun  3.00 USD", ""),
    ],
    ids=[
        "note-before-at-end",
        "note-before-entry-after",
        "pushtag-before-at-end",
        "pushtag-before-entry-after",
        "file-start-at-end",
        "file-start-entry-after",
        "comment-before-at-end",
        "comment-before-entry-after",
        "multi-line-narration-before",
        "no-final-newline",
    ],
)
def test_a_posting_line_whose_entry_was_deleted_is_never_written_where_no_entry_reads_before_it(
    tmp_path: Path, before: str, entry: str, line: str, after: str
) -> None:
    """Verifier V4-1, red team RT4-1 (round 4; a stated limit, BL-0471): C deleted the last posting line of an entry,
    D then deleted the entry's other lines. Where the line's place holds no entry Beancount reads at it (a note
    Beancount drops when a posting line follows it, a pushtag, a comment, the file's start), or Fava's span of the
    entry before stops short of the place (a narration over two lines), or the file has no final newline, the
    part-of-an-entry rule finds no entry to hold the line to and names no change, so the producer may plan the orphan
    line. The must-not: the contract then refuses it, nothing is written (never `Prepared`). Today the user is not
    told `touched_later` ("undo D first"); BL-0471 is that."""
    n = len(before)
    records, now = chained(
        before + entry + line + after, [("c", [_gone(n + len(entry), line)]), ("d", [_gone(n, entry)])]
    )
    lg = Ledger.make(tmp_path, {"main.beancount": R4_OPENS, "other.beancount": now})
    for r in records:
        r["files"][0]["path"] = lg.path("other.beancount")
    made = undo.produce(se.Snapshot(lg.files), {"change": records[0], "later": records[1:]}, lg.root)
    if isinstance(made, se.Refusal):
        assert (made.reason, made.later) == (se.Reason.TOUCHED_LATER, ("d",)), made
        return
    assert isinstance(contract.prepare(lg.files, made, lg.root, Counter(), DESKTOP), contract.Refused)


def r4_meal(n: str) -> str:
    return f'2024-01-0{n} * "meal {n}"\n  Expenses:Food  {n}.00 USD\n  Assets:Cash\n'


@pytest.mark.parametrize("which", ["2", "4"], ids=["the-entry-before", "the-entry-after"])
def test_a_delete_undone_after_an_edit_of_its_neighbour_with_no_blank_lines_is_refused_as_a_tie(
    tmp_path: Path, which: str
) -> None:
    """Verifier V4-2 (round 4; ADR-0074's "What a user meets", BL-0468): entries without blank lines between them; C
    deletes meal 3, a later change edits the entry right beside it (its Replace is the entry's whole span, which starts
    or ends at the deleted text's place), so undoing C is a tie: refused `order_unknown`, though here either order
    would be right. Newest first works: undo the edit, then C, to the bytes before C."""
    text = R4_OPENS.replace('include "other.beancount"\n', "") + r4_meal("2") + r4_meal("3") + r4_meal("4") + R
    lg = Ledger.make(tmp_path, {"main.beancount": text})
    c = lg.edit(1, [pr.DeleteReq(target(lg, line_of(lg, '"meal 3"')))])
    old = r4_meal(which)
    e = lg.edit(2, [pr.ReplaceReq(target(lg, line_of(lg, old.split("\n")[0])), old.replace(".00 USD", ".50 USD"))])
    assert refusal(lg.produce(c), se.Reason.ORDER_UNKNOWN).later == ()
    lg.save(lg.undo(e, later=[]), 3)
    assert lg.after(lg.undo(c, later=[])) == lg.states[0]


RENAMED = (
    'option "operating_currency" "USD"\n2024-01-01 open Assets:Cash USD\n2024-01-01 open Expenses:Food USD\n\n'
    '2024-01-05 * "lunch"\n  Expenses:Food  10.00 USD\n  Assets:Cash\n\n'
    '2024-01-06 * "dinner"\n  Expenses:Food  45.00 USD\n  Assets:Cash\n\n'
    '2024-01-09 note Assets:Cash "end"\n'
)


def test_a_delete_undone_after_a_later_rename_puts_the_text_back_as_it_was_and_lists_the_new_error(
    tmp_path: Path,
) -> None:
    """Red team RT4-2 (round 4), as the owner decided (2026-12-08, in session: "Exact text + visible error (Cheapest,
    Recommended)"; ADR-0074's amendment): C deletes the dinner on Expenses:Food; a later change renames Expenses:Food
    to Expenses:Meals (its open and the lunch); undoing C puts back exactly the deleted text, on the old name, like
    git revert, and the preview lists the new error on that account (advice: "Save anyway?"), never silent."""
    lg = Ledger.make(tmp_path, {"main.beancount": RENAMED})
    c = lg.edit(1, [pr.DeleteReq(target(lg, line_of(lg, '"dinner"')))])
    o, lunch = line_of(lg, "open Expenses:Food"), line_of(lg, '"lunch"')
    lg.edit(
        2,
        [
            pr.TokenReq(target(lg, o), o, "Expenses:Food", "Expenses:Meals"),
            pr.TokenReq(target(lg, lunch), lunch + 1, "Expenses:Food", "Expenses:Meals"),
        ],
    )
    made = lg.produce(c)
    assert isinstance(made, sd.Produced), made
    out = lg.prepare(made)
    assert isinstance(out, contract.Prepared), out
    head, dinner_on_food = RENAMED.split('2024-01-06 * "dinner"')
    assert lg.after(out)[lg.root].decode() == head.replace("Expenses:Food", "Expenses:Meals") + (
        '2024-01-06 * "dinner"' + dinner_on_food
    )
    assert [(e.type, e.line, e.date, "unknown account 'Expenses:Food'" in e.message) for e in out.new_errors] == [
        ("ValidationError", 9, dt.date(2024, 1, 6), True)
    ], out.new_errors


def test_v4_3_touched_later_wins_over_a_tie_in_another_file() -> None:
    """Verifier V4-3 (round 4): across files, `produce` answers `touched_later` (what to undo first) before
    `order_unknown` ("Undo it by hand"). File a: C deleted a note, L wrote a note at its very place (a tie); file b: C
    added a note, L edited it (touched). The refusal names L (it kills the mutant `tied-after-touched-order`)."""
    a, b = "/f/a.beancount", "/f/b.beancount"
    note = '2024-01-07 note Assets:Cash "x"\n'
    a1, b1 = "", note
    a2, b2 = '2024-01-08 note Assets:Cash "y"\n', note.replace('"x"', '"z"')

    def record(change_id: str, files: Sequence[tuple[str, str, str, Sequence[undo.Splice]]]) -> dict[str, Any]:
        return {
            "change_id": change_id,
            "files": [
                {
                    "path": path,
                    "pre_sha": sha(pre.encode()),
                    "post_sha": sha(post.encode()),
                    "splices": [
                        {"start": s.start, "end": s.end, "old": s.old, "new": s.new, "at": at}
                        for s, at in undo.with_at(splices)
                    ],
                }
                for path, pre, post, splices in files
            ],
        }

    c = record("c", [(a, note, a1, [_gone(0, note)]), (b, "", b1, [_put(0, note)])])
    later = record("l", [(a, a1, a2, [_put(0, a2)]), (b, b1, b2, [undo.Splice(28, 31, '"x"', '"z"')])])
    got = undo.produce(se.Snapshot({a: a2.encode(), b: b2.encode()}), {"change": c, "later": [later]}, a)
    assert isinstance(got, se.Refusal), got
    assert (got.reason, got.later) == (se.Reason.TOUCHED_LATER, ("l",))


# ---- several files --------------------------------------------------------------------------------------------------


OTHER = "2024-01-01 open Assets:Bank USD\n"


def two_files(tmp_path: Path) -> Ledger:
    return Ledger.make(tmp_path, {"main.beancount": MAIN + 'include "other.beancount"\n', "other.beancount": OTHER})


def test_a_change_to_two_files_is_undone_in_both(tmp_path: Path) -> None:
    lg = two_files(tmp_path)
    c = lg.edit(
        1,
        [
            pr.InsertReq('2024-03-01 note Assets:Cash "in main"\n', lg.root),
            pr.InsertReq('2024-03-02 note Assets:Bank "in other"\n', lg.path("other.beancount")),
        ],
    )
    assert len(lg.history[0]["files"]) == 2
    out = lg.undo(c)
    assert lg.after(out) == lg.states[0]


def test_an_outside_edit_of_one_file_refuses_the_undo_of_a_change_to_two(tmp_path: Path) -> None:
    lg = two_files(tmp_path)
    c = lg.edit(
        1,
        [
            pr.InsertReq('2024-03-01 note Assets:Cash "in main"\n', lg.root),
            pr.InsertReq('2024-03-02 note Assets:Bank "in other"\n', lg.path("other.beancount")),
        ],
    )
    other = lg.path("other.beancount")
    lg.write(other, ("; outside\n" + lg.files[other].decode()).encode())
    assert refusal(lg.produce(c), se.Reason.CHANGED_OUTSIDE).path == other


def test_a_change_to_another_file_in_the_history_is_not_a_later_change_here(tmp_path: Path) -> None:
    lg = two_files(tmp_path)
    c = lg.add(1)
    lg.edit(2, [pr.InsertReq('2024-03-02 note Assets:Bank "in other"\n', lg.path("other.beancount"))])
    text = lg.after(lg.undo(c))[lg.root]
    assert text == lg.states[0][lg.root]


# ---- what does not hold together is refused -------------------------------------------------------------------------


def test_an_inverse_whose_removed_text_is_already_gone_is_refused(tmp_path: Path) -> None:
    """BL-0451's must-not-pass (S0261 round 1, RT-4): an undo the trail cannot see (set aside as damaged) already took
    the dinner out; the undo of the add, asked again, must not take out anything else."""
    lg = Ledger.make(tmp_path)
    c = lg.add(1)
    lg.save(lg.undo(c), 2)
    refusal(lg.produce(c, later=[]), se.Reason.CHANGED_OUTSIDE)  # the undo's record was set aside


def test_an_inverse_whose_put_back_text_is_already_there_is_refused(tmp_path: Path) -> None:
    """The same must-not-pass, the other way: a change the trail cannot see already put the deleted lunch back;
    undoing the delete must not put in a second lunch."""
    lg = Ledger.make(tmp_path)
    d = lg.edit(1, [pr.DeleteReq(target(lg, 7))])
    lg.save(lg.undo(d), 2)
    assert lg.text().count("lunch") == 1
    refusal(lg.produce(d, later=[]), se.Reason.CHANGED_OUTSIDE)  # that change's record was set aside


def test_a_file_no_longer_in_the_ledger_is_refused(tmp_path: Path) -> None:
    lg = Ledger.make(tmp_path)
    c = lg.add(1)
    record = dict(lg.history[0], files=[dict(lg.history[0]["files"][0], path=lg.path("gone.beancount"))])
    refusal(lg.produce(c, record=record), se.Reason.MISSING_FILE)


def test_records_that_chain_by_hash_but_not_by_text_are_refused(tmp_path: Path) -> None:
    lg = Ledger.make(tmp_path)
    c = lg.add(1)
    f = lg.history[0]["files"][0]
    s = dict(f["splices"][0], new=f["splices"][0]["new"].replace("Dinner", "Dinnor"))
    record = dict(lg.history[0], files=[dict(f, splices=[s])])
    refusal(lg.produce(c, record=record), se.Reason.BAD_REQUEST)


def test_an_encrypted_or_undecodable_file_is_refused(tmp_path: Path) -> None:
    lg = Ledger.make(tmp_path)
    c = lg.add(1)
    lg.files[lg.root] = lg.files[lg.root] + b"\xff"
    refusal(lg.produce(c), se.Reason.NOT_UTF8)


def bad_requests(lg: Ledger) -> list[tuple[str, Any]]:
    rec, later = lg.history[0], lg.history[1]
    f = rec["files"][0]
    s = f["splices"][0]

    def with_splices(*splices: dict[str, Any]) -> dict[str, Any]:
        return {"change": dict(rec, files=[dict(f, splices=list(splices))]), "later": []}

    return [
        ("not an object", []),
        ("a key missing", {"change": rec}),
        ("a key more", {"change": rec, "later": [], "more": 1}),
        ("the change not an object", {"change": [rec], "later": []}),
        ("later not a list", {"change": rec, "later": later}),
        ("the change named again in later", {"change": rec, "later": [rec]}),
        ("a later change twice", {"change": rec, "later": [later, later]}),
        ("an id of another shape", {"change": dict(rec, change_id="Not-An-Id"), "later": []}),
        ("a later id of another shape", {"change": rec, "later": [dict(later, change_id="X")]}),
        ("a change with no file", {"change": dict(rec, files=[]), "later": []}),
        ("a file twice in a change", {"change": dict(rec, files=[f, f]), "later": []}),
        ("a sha of another shape", {"change": dict(rec, files=[dict(f, pre_sha="X")]), "later": []}),
        ("a splice key missing", with_splices({k: v for k, v in s.items() if k != "at"})),
        ("a negative start", with_splices(dict(s, start=-1, end=-1))),
        ("a boolean position", with_splices(dict(s, start=True))),
        ("end before start", with_splices(dict(s, start=s["start"] + 1))),
        ("old not as long as its range", with_splices(dict(s, old="x"))),
        ("at not the splice's own", with_splices(dict(s, at=s["at"] + 1))),
        ("overlapping splices", with_splices(s, s)),
        (
            "splices out of order",
            with_splices(dict(s, start=5, end=5, at=5), dict(s, start=0, end=0, at=len(s["new"]))),
        ),
        ("text that is not text", with_splices(dict(s, new=5))),
    ]


def test_a_request_that_does_not_hold_together_is_refused(tmp_path: Path) -> None:
    lg = Ledger.make(tmp_path)
    lg.add(1)
    lg.add(2, dinner(day=4, narration="Lunch"))
    for why, request in bad_requests(lg):
        out = undo.produce(se.Snapshot(lg.files), request, lg.root)
        assert isinstance(out, se.Refusal), why
        assert out.reason == se.Reason.BAD_REQUEST, (why, out)


def test_the_good_request_beside_the_bad_ones_is_planned(tmp_path: Path) -> None:
    lg = Ledger.make(tmp_path)
    lg.add(1)
    lg.add(2, dinner(day=4, narration="Lunch"))
    assert isinstance(undo.produce(se.Snapshot(lg.files), lg.request(cid(1)), lg.root), sd.Produced)


# ---- the primitives' new edit, held by the contract like every other ------------------------------------------------


def restore_plan(lg: Ledger, edit: se.Restore) -> sd.Produced:
    snap = se.Snapshot(lg.files)
    return sd.Produced(se.EditPlan.of(snap, {edit.path}, (edit,)), sd.IntendedChange())


def test_a_restore_whose_range_does_not_hold_its_old_text_is_refused(tmp_path: Path) -> None:
    lg = Ledger.make(tmp_path)
    c = lg.add(1)
    made = lg.produce(c)
    assert isinstance(made, sd.Produced)
    (edit,) = made.plan.edits
    assert isinstance(edit, se.Restore)
    out = se.apply_edits(
        se.Snapshot(lg.files),
        dataclasses.replace(made.plan, edits=(dataclasses.replace(edit, old=edit.old.replace("Dinner", "Dinnor")),)),
    )
    assert isinstance(out, se.Refusal)
    assert out.reason == se.Reason.NOT_LOCATED
    shifted = dataclasses.replace(edit, start=edit.start - 1, end=edit.end - 1)
    out = se.apply_edits(se.Snapshot(lg.files), dataclasses.replace(made.plan, edits=(shifted,)))
    assert isinstance(out, se.Refusal)
    assert out.reason == se.Reason.NOT_LOCATED


def test_a_restore_whose_targets_are_not_the_entries_it_touches_is_refused(tmp_path: Path) -> None:
    lg = Ledger.make(tmp_path)
    c = lg.add(1)
    made = lg.produce(c)
    assert isinstance(made, sd.Produced)
    (edit,) = made.plan.edits
    assert isinstance(edit, se.Restore)
    for targets in [(), (*edit.targets, target(lg, 7))]:
        out = se.apply_edits(
            se.Snapshot(lg.files), dataclasses.replace(made.plan, edits=(dataclasses.replace(edit, targets=targets),))
        )
        assert isinstance(out, se.Refusal), targets
        assert out.reason == se.Reason.NOT_LOCATED


@pytest.mark.parametrize(
    "line", ['include "other.beancount"\n', "pushtag #x\n", 'option "title" "x"\n', 'plugin "p"\n']
)
def test_a_restore_that_would_write_a_file_level_line_is_refused(tmp_path: Path, line: str) -> None:
    lg = Ledger.make(tmp_path)
    end = len(lg.text())
    edit = se.Restore(lg.root, sha(lg.files[lg.root]), end, end, "", line, ())
    out = se.apply_edits(se.Snapshot(lg.files), restore_plan(lg, edit).plan)
    assert isinstance(out, se.Refusal)
    assert out.reason == se.Reason.FORBIDDEN_LINE


def test_a_restore_that_changes_an_entry_the_intent_does_not_name_is_refused_by_the_diff(tmp_path: Path) -> None:
    lg = Ledger.make(tmp_path)
    start = lg.text().index("10.50 USD\n  Assets")
    lunch = target(lg, 7)
    edit = se.Restore(lg.root, sha(lg.files[lg.root]), start, start + 5, "10.50", "10.51", (lunch,))
    out = lg.prepare(restore_plan(lg, edit))  # the intent names no removal: the diff refuses
    assert isinstance(out, contract.Refused)
    assert (out.step, out.reason) == ("diff", "edits_not_intent")


# ---- the preview's table --------------------------------------------------------------------------------------------


def test_data_undo_is_a_shipped_producer() -> None:
    assert preview.PRODUCERS[undo.MUTATOR] is undo.produce
    assert undo.MUTATOR == "data.undo"


# ---- a model: random changes, then one undone, then each undone newest first ----------------------------------------


NOTES = ("Assets:Cash", "Expenses:Food", "Expenses:Fun", "Liabilities:Card")


def random_change(lg: Ledger, rnd: random.Random, n: int) -> str:
    kind = rnd.choice(["add", "add", "note", "token", "delete", "deletes"])
    entries = [e for e in parser.parse_string(lg.text(), lg.root)[0] if isinstance(e, data.Transaction)]
    if kind == "deletes" and len(entries) >= 2:  # V3: a change of two or more deletes, often adjacent
        chosen = rnd.sample(entries, rnd.randint(2, min(3, len(entries))))
        return lg.edit(n, [pr.DeleteReq(se.Target(lg.root, int(t.meta["lineno"]), t.date, "txn")) for t in chosen])
    if kind == "deletes":
        kind = "add"
    if kind == "add" or not entries:
        return lg.add(n, dinner(day=rnd.randint(1, 28), narration=f"n{n}", amount=f"{rnd.randint(1, 99)}.00"))
    if kind == "note":
        return lg.edit(
            n, [pr.InsertReq(f'2024-03-{rnd.randint(1, 28):02d} note {rnd.choice(NOTES)} "n{n}"\n', lg.root)]
        )
    txn = rnd.choice(entries)
    t = se.Target(lg.root, int(txn.meta["lineno"]), txn.date, "txn")
    if kind == "delete":
        return lg.edit(n, [pr.DeleteReq(t)])
    p = rnd.choice(txn.postings)
    new = rnd.choice([a for a in NOTES if a != p.account])
    assert p.meta is not None
    return lg.edit(n, [pr.TokenReq(t, int(str(p.meta["lineno"])), p.account, new)])


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(seed=st.integers(0, 2**32 - 1), count=st.integers(1, 8))
def test_model_undoing_one_change_or_each_newest_first_holds(
    tmp_path_factory: pytest.TempPathFactory, seed: int, count: int
) -> None:
    """Random changes; one change undone: refused naming only later changes, or as a tie, or planned (the contract
    held it);
    then every change undone one at a time, newest first, each newer change and its undo left out: each gives the
    bytes before it."""
    rnd = random.Random(seed)  # noqa: S311 (a test's own choices)
    lg = Ledger.make(tmp_path_factory.mktemp("m"))
    ids = [random_change(lg, rnd, n) for n in range(1, count + 1)]
    one = rnd.randrange(count)
    made = lg.produce(ids[one])
    if isinstance(made, se.Refusal) and made.reason == se.Reason.TOUCHED_LATER:
        assert made.later
        assert set(made.later) <= set(ids[one + 1 :])
    elif isinstance(made, se.Refusal):  # a tie: a deleted entry's place a later change wrote at (ADR-0074)
        assert (made.reason, made.later) == (se.Reason.ORDER_UNKNOWN, ()), made
    else:
        assert isinstance(lg.prepare(made), contract.Prepared)
    for k, change in enumerate(reversed(ids), 1):
        out = lg.undo(change, later=[])
        assert lg.after(out) == lg.states[count - k], k
        lg.save(out, 100 + k)


class Tagged:
    """An oracle of an undo's bytes independent of the producer (the data-safety red team's, S0262 round 2): every
    character the file ever held, with the change that wrote it and the change that removed it; a removed character
    keeps its place, so undoing a change brings its removed characters back exactly where they stood (and a later
    insert at a removed character's place goes after it, as the producer puts a put-back first)."""

    def __init__(self, text: str) -> None:
        self.items: list[list[str | None]] = [[ch, None, None] for ch in text]

    def _alive(self) -> list[int]:
        return [i for i, it in enumerate(self.items) if it[2] is None]

    def text(self) -> str:
        return "".join(str(it[0]) for it in self.items if it[2] is None)

    def apply(self, change: str, splices: Sequence[Mapping[str, Any]]) -> None:
        for s in sorted(splices, key=lambda s: s["start"], reverse=True):
            alive, start, end = self._alive(), int(s["start"]), int(s["end"])
            pos: int
            if start < end:
                pos = alive[start]
                for k in alive[start:end]:
                    self.items[k][2] = change
            else:
                pos = alive[start - 1] + 1 if start > 0 else 0
                while pos < len(self.items) and self.items[pos][2] is not None:
                    pos += 1
            self.items[pos:pos] = [[ch, change, None] for ch in s["new"]]

    def revert(self, change: str, by: str) -> None:
        for it in self.items:
            if it[1] == change and it[2] is None:
                it[2] = by
            elif it[2] == change:
                it[2] = None


def later_of(lg: Ledger, undoes: Mapping[str, str], change: str) -> list[dict[str, Any]]:
    """W2c's `later`: every record after the change, a later change and the undo that follows it directly left out."""
    i = next(k for k, h in enumerate(lg.history) if h["change_id"] == change)
    stack: list[dict[str, Any]] = []
    for h in lg.history[i + 1 :]:
        if stack and undoes.get(h["change_id"]) == stack[-1]["change_id"]:
            stack.pop()
        else:
            stack.append(h)
    return stack


NEIGHBOURS = (
    _lot("10.00"),
    _lot("20.00"),
    _lot("10.00"),
    _meal("1.00"),
    _meal("2.00"),
    _priced("10.00"),
    "2024-01-07 price STK 10.00 USD\n",
    "2024-01-07 price STK 20.00 USD\n",
    '2024-01-07 event "city" "Paris"\n',
    '2024-01-07 event "city" "Rome"\n',
    '2024-01-06 note Assets:Cash "a"\n',
    '2024-01-07 note Assets:Cash "b"\n',
)
MODEL_FILES = ("main.beancount", "other.beancount")


def model_change(lg: Ledger, rnd: random.Random, n: int, near: dict[str, int]) -> str:
    """A change of the two-file model: delete one entry, or one in each file, mostly next to the last one deleted
    there; add an entry at a file's end (where a deleted entry may have stood); or rename a posting's account."""
    kind = rnd.choice(["delete", "delete", "deletes", "add", "add", "token"])
    found: dict[str, list[Any]] = {}
    for name in MODEL_FILES:
        entries = parser.parse_string(lg.text(name), lg.path(name))[0]
        found[name] = [e for e in entries if not isinstance(e, data.Open)]

    def pick(name: str) -> se.Target:
        near_one = min(found[name], key=lambda e: abs(int(e.meta["lineno"]) - near[name]))
        e = near_one if rnd.random() < 0.7 else rnd.choice(found[name])
        near[name] = int(e.meta["lineno"])
        return se.Target(lg.path(name), int(e.meta["lineno"]), e.date, pr_keyword(e))

    if kind in {"delete", "deletes"}:
        names = [name for name in MODEL_FILES if found[name]]
        if kind == "deletes" and len(names) == 2:
            return lg.edit(n, [pr.DeleteReq(pick(name)) for name in names])
        if names:
            return lg.edit(n, [pr.DeleteReq(pick(rnd.choice(names)))])
    if kind == "token":
        name = rnd.choice(MODEL_FILES)
        txns = [e for e in found[name] if isinstance(e, data.Transaction)]
        plain = [(t, p) for t in txns for p in t.postings if p.account in {"Assets:Cash", "Expenses:Food"}]
        if plain:
            t, p = rnd.choice(plain)
            new = "Expenses:Food" if p.account == "Assets:Cash" else "Assets:Cash"
            target_ = se.Target(lg.path(name), int(t.meta["lineno"]), t.date, "txn")
            assert p.meta is not None
            return lg.edit(n, [pr.TokenReq(target_, int(str(p.meta["lineno"])), p.account, new)])
    name = rnd.choice(MODEL_FILES)
    return lg.edit(n, [pr.InsertReq(rnd.choice(NEIGHBOURS), lg.path(name))])


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(seed=st.integers(0, 2**32 - 1), count=st.integers(3, 12))
def test_model_two_files_every_undo_is_exact_or_refused(
    tmp_path_factory: pytest.TempPathFactory, seed: int, count: int
) -> None:
    """A ledger of two files (main and the file it includes), entries of every shape ADR-0074 names (same-day lots,
    prices, events, plain and priced transactions, notes, duplicates); changes that delete one entry or one in each
    file, add an entry at a file's end, or rename an account; undos made as changes, in random order and often oldest
    first (the sidecar's `later`). Every undo is the oracle's bytes exactly in each file, with Beancount's results of
    the whole ledger the oracle's, or it is refused (`order_unknown`, `touched_later`), and an undo with no later
    change to its files is never refused. No order-only outcome exists (ADR-0074 as amended)."""
    rnd = random.Random(seed)  # noqa: S311 (a test's own choices)
    tmp = tmp_path_factory.mktemp("w")

    def run() -> str:
        return "".join(rnd.choice(NEIGHBOURS) for _ in range(rnd.randint(2, 5)))

    head = 'plugin "beancount.plugins.implicit_prices"\n' + ORDER_HEAD + 'include "other.beancount"\n'
    lg = Ledger.make(tmp, {"main.beancount": head + run() + SALE, "other.beancount": run()})
    oracle = {lg.path(name): Tagged(lg.text(name)) for name in MODEL_FILES}
    ids: list[str] = []
    undoes: dict[str, str] = {}
    near: dict[str, int] = dict.fromkeys(MODEL_FILES, 0)
    for n in range(1, count + 1):
        open_ = [c for c in ids if c not in undoes.values()]
        if open_ and rnd.random() < 0.45:
            change = open_[0] if rnd.random() < 0.5 else rnd.choice(open_)
            record = lg.request(change)["change"]
            later = later_of(lg, undoes, change)
            made = undo.produce(se.Snapshot(lg.files), {"change": record, "later": later}, lg.root)
            if isinstance(made, se.Refusal):
                assert made.reason in {se.Reason.ORDER_UNKNOWN, se.Reason.TOUCHED_LATER}, made
                mine = {f["path"] for f in record["files"]}
                assert any(f["path"] in mine for h in later for f in h["files"]), made  # newest first: never refused
                continue
            undoes[lg.save(lg.prepare(made), n)] = change
            for tagged in oracle.values():
                tagged.revert(change, lg.history[-1]["change_id"])
            expected = {path: tagged.text().encode() for path, tagged in oracle.items()}
            assert whole_results(lg.files, tmp) == whole_results(expected, tmp)  # no number changed
            assert lg.files == expected  # and no order: the bytes exactly
            continue
        made_change = model_change(lg, rnd, n, near)
        ids.append(made_change)
        for f in lg.history[-1]["files"]:
            oracle[f["path"]].apply(made_change, f["splices"])
        assert lg.files == {path: tagged.text().encode() for path, tagged in oracle.items()}


# ---- the D1 write corpus: every load case, each change saved then undone, gives the case's bytes ---------------------


CORPUS_RUNS = 82  # 17 cases: two txn.add additions each, the contract's insert and delete each, 14 token edits


def corpus_case(case: str, tmp_path: Path) -> int:
    case_dir = tmp_path / "case"
    shutil.copytree(CORPUS / case, case_dir, ignore=shutil.ignore_patterns("__pycache__"))
    current = {str(p): p.read_bytes() for p in sorted(case_dir.rglob("*")) if p.is_file() and p.name.endswith(SUFFIXES)}
    root = str(case_dir / "main.beancount")
    current = {root: current.pop(root), **current}
    produced: list[tuple[str, sd.Produced | se.Refusal]] = [
        (name, txn_add.produce(se.Snapshot(current), request, root)) for name, request in txn_requests(current)
    ]
    produced += [(name, pr.produce(se.Snapshot(current), reqs)) for name, reqs in contract_requests(case_dir, current)]
    count = 0
    for name, made in produced:
        assert isinstance(made, sd.Produced), (case, name, made)
        forget_plugins(case_dir)
        saved = contract.prepare(current, made, root, Counter(), DESKTOP)
        forget_plugins(case_dir)
        assert isinstance(saved, contract.Prepared), (case, name, saved)
        after = {**current, **{f.path: f.text.encode("utf-8") for f in saved.files}}
        for path, b in after.items():
            Path(path).write_bytes(b)
        record = {
            "change_id": cid(1),
            "files": [
                {
                    "path": f.path,
                    "pre_sha": f.pre,
                    "post_sha": f.post,
                    "splices": [
                        {"start": s.start, "end": s.end, "old": s.old, "new": s.new, "at": s.at} for s in f.splices
                    ],
                }
                for f in saved.files
            ],
        }
        inverse = undo.produce(se.Snapshot(after), {"change": record, "later": []}, root)
        assert isinstance(inverse, sd.Produced), (case, name, inverse)
        undone = contract.prepare(after, inverse, root, Counter(), DESKTOP)
        forget_plugins(case_dir)
        assert isinstance(undone, contract.Prepared), (case, name, undone)
        assert {**after, **{f.path: f.text.encode("utf-8") for f in undone.files}} == current, (case, name)
        for path, b in current.items():
            Path(path).write_bytes(b)
        count += 1
    return count


def test_the_d1_corpus_changes_are_undone_to_the_cases_bytes(tmp_path_factory: pytest.TempPathFactory) -> None:
    """Every `load` case (no parametrize: a case cannot be switched off by an empty list): txn.add's two additions and
    the contract's insert, delete and token edit, each saved then undone; the counts are recorded in the journal."""
    failures: list[str] = []
    runs = 0
    for case in LOAD_CASES:
        try:
            runs += corpus_case(case, tmp_path_factory.mktemp(case))
        except AssertionError as e:
            failures.append(f"{case}: {e}")
    assert failures == []
    assert (len(LOAD_CASES), runs) == (17, CORPUS_RUNS)
