"""The `data.undo` producer (`ledger.core.undo`; intent-table row `data.undo`; shared-layer §3.3; S0262), through the
write-safety contract (`contract.prepare`) as the preview runs it.

Every change here is made the way the product makes it: a producer's plan prepared by the contract, its candidate
texts written, and its record kept as the trail keeps it (`path`, `pre_sha`, `post_sha`, `splices`). The oracle of an
undo is the bytes before: undoing a change, or the last changes, gives exactly the bytes the files held before them
(INV-01); the D1 write corpus at the end runs every `load` case through it.
"""

from __future__ import annotations

import dataclasses
import hashlib
import random
import shutil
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
from tests.ledger.test_contract import CORPUS, LOAD_CASES, SUFFIXES, forget_plugins, pr_keyword
from tests.ledger.test_contract import corpus_requests as contract_requests
from tests.ledger.test_txn_add import corpus_requests as txn_requests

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


def test_a_delete_undone_after_an_addition_at_the_same_place_puts_its_text_back_first(tmp_path: Path) -> None:
    """The deleted lunch was the file's last entry; a later add went to the end, the very place the lunch's text goes
    back: it goes back before the later text, where it stood."""
    lg = Ledger.make(tmp_path)
    d = lg.edit(1, [pr.DeleteReq(target(lg, 7))])
    lg.add(2, dinner(day=6, narration="Later"))
    out = lg.undo(d)
    text = lg.after(out)[lg.root].decode()
    assert text.count("lunch") == 1
    assert text.index("lunch") < text.index("Later")
    assert text.startswith(lg.states[0][lg.root].decode())
    assert out.entries is not None  # a plan that only puts entries back answers them
    assert [e.narration for e in out.entries] == ["lunch"]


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


# ---- an order the request cannot tell (red team RT2-1, round 2; ADR-0074) --------------------------------------------


BEAN_LOADER: Any = loader  # Beancount's loader and price map, untyped
BEAN_PRICES: Any = prices


def results(text: str) -> tuple[object, ...]:
    """Beancount's results of a ledger text with the file position left out, worked out from a full load (ADR-0074's
    independent check, never the producer's rule): every entry as booked, without its location (a lot a sale used
    changes its booked cost); each commodity pair's prices by day (the later one, where a day has two); each event
    type's value by day (the later one); the kinds of the errors. Two texts whose entries stand in another file order
    have equal results exactly when that order changes no number (running balances within a day aside)."""
    entries, errors, _ = BEAN_LOADER.load_string(text)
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


# Neighbouring entries X and Y, then Z. A FIFO sale takes the oldest lot, and of two lots of one day the one first in
# the file; Z holds a third lot of that day, so the sale books whatever is deleted.
ORDER_SHAPES: dict[str, tuple[str, str, str, str, bool]] = {
    # name: (head, X, Y, Z, safe by ADR-0074's allow-list)
    "different-dates": ("", '2024-01-06 note Assets:Cash "X"\n', '2024-01-07 note Assets:Cash "Y"\n', "", True),
    "different-kinds": ("", "2024-01-07 open Assets:Other USD\n", '2024-01-07 note Assets:Cash "Y"\n', "", True),
    "same-day-plain-transactions": ("", _meal("1.00"), _meal("2.00"), "", True),
    "identical-same-day-lots": ("", _lot("10.00"), _lot("10.00"), _lot("30.00", "third lot") + SALE, True),
    "same-day-lots": ("", _lot("10.00"), _lot("20.00"), _lot("30.00", "third lot") + SALE, False),
    "same-day-prices-of-one-pair": (
        "",
        "2024-01-07 price STK 10.00 USD\n",
        "2024-01-07 price STK 20.00 USD\n",
        "",
        False,
    ),
    "same-day-events-of-one-type": (
        "",
        '2024-01-07 event "city" "Paris"\n',
        '2024-01-07 event "city" "Rome"\n',
        "",
        False,
    ),
    "same-day-transactions-with-a-price": (
        'plugin "beancount.plugins.implicit_prices"\n',
        _priced("10.00"),
        _priced("20.00"),
        "",
        False,
    ),
}


def order_ledger(tmp_path: Path, shape: str) -> tuple[Ledger, str, str]:
    head, x, y, z, _ = ORDER_SHAPES[shape]
    text = head + ORDER_HEAD + x + y + z + '2024-01-10 note Assets:Cash "end"\n'
    return Ledger.make(tmp_path, {"main.beancount": text}), x, y


def tie(lg: Ledger, x: str, y: str, flow: str) -> sd.Produced | se.Refusal:
    """The two ties of the options note `design/inbox/answered/20261208-undo-order-of-put-backs.md`, each ending in
    the undo whose put-back lands on the very place where a later undo put its own back. `oldest-first` (RT2-1):
    change 1 deletes X, change 2 deletes Y, undo 1, then undo 2 (its request holds undo 1's record). `later-sent`:
    change C deletes Y, a later K deletes X (just before it), K is undone, then C (its request holds K's and its
    undo's records). `shifted`: as `oldest-first`, with a change between undo 1 and undo 2 that lengthens an entry
    before both, so the tied text is carried to the text now."""

    def gone(text: str) -> pr.Request:
        first = text.split("\n")[0]
        lines = lg.text().split("\n")
        return pr.DeleteReq(target(lg, next(i for i, t in enumerate(lines, 1) if t == first)))

    if flow in {"oldest-first", "shifted"}:
        c1 = lg.edit(1, [gone(x)])
        c2 = lg.edit(2, [gone(y)])
        lg.save(lg.undo(c1), 3)
        if flow == "shifted":
            food = target(lg, line_of(lg, "open Expenses:Food"))
            longer = f'2024-01-01 open Expenses:Food USD\n  memo: "{"m" * 200}"\n'  # longer than the tied text
            lg.edit(4, [pr.ReplaceReq(food, longer)])
            assert lg.text().index("memo:") < lg.text().index(x)
        return lg.produce(c2)
    c = lg.edit(1, [gone(y)])
    k = lg.edit(2, [gone(x)])
    lg.save(lg.undo(k), 3)
    return lg.produce(c)


FLOWS = ["oldest-first", "later-sent", "shifted"]


@pytest.mark.parametrize("flow", FLOWS)
@pytest.mark.parametrize("shape", [s for s, v in ORDER_SHAPES.items() if not v[4]])
def test_an_order_the_request_cannot_tell_is_refused_where_it_could_change_a_number(
    tmp_path: Path, shape: str, flow: str
) -> None:
    """Same-day lots (which lot a FIFO sale takes), two prices of one pair on one day, two events of one type on one
    day, same-day transactions with a price (the implicit-prices plugin makes each a price): Y put back before X
    could change a number, so the undo is refused `order_unknown`, nothing planned (ADR-0074)."""
    lg, x, y = order_ledger(tmp_path, shape)
    before = lg.text()
    assert results(before.replace(x + y, y + x)) != results(before)  # the premise: here the order is a number
    got = refusal(tie(lg, x, y, flow), se.Reason.ORDER_UNKNOWN)
    assert (got.path, got.later) == (lg.root, ())


@pytest.mark.parametrize("flow", FLOWS)
@pytest.mark.parametrize("shape", [s for s, v in ORDER_SHAPES.items() if v[4]])
def test_an_order_the_request_cannot_tell_is_planned_where_no_number_can_change(
    tmp_path: Path, shape: str, flow: str
) -> None:
    """Entries of different dates or kinds, same-day transactions without a cost or price, identical entries: the
    put-back goes first, as before this rule, so Y may come back before X; Beancount's results are those before (the
    independent check), and identical entries give the bytes before (ADR-0074)."""
    lg, x, y = order_ledger(tmp_path, shape)
    made = tie(lg, x, y, flow)
    assert isinstance(made, sd.Produced), made
    now = lg.text()  # X stands where Y goes back; Y stood after it
    assert now.count(x) == 1
    out = lg.prepare(made)
    assert isinstance(out, contract.Prepared), out
    text = lg.after(out)[lg.root].decode()
    assert text == now.replace(x, y + x)  # the placement, stated: the put-back first
    assert results(text) == results(now.replace(x, x + y))
    assert (text == now.replace(x, x + y)) is (x == y)


def test_a_put_back_on_the_place_of_a_later_addition_is_held_to_the_same_rule(tmp_path: Path) -> None:
    """A later addition at the very place a deleted entry goes back is a tie too (the request cannot tell an addition
    from an undo's put-back): a same-day lot deleted, then a same-day lot added where it stood, is refused; a plain
    same-day meal in its place is planned, the deleted text first."""
    (tmp_path / "1").mkdir()
    (tmp_path / "2").mkdir()
    lg = Ledger.make(tmp_path / "1", {"main.beancount": ORDER_HEAD + _lot("10.00")})
    d = lg.edit(1, [pr.DeleteReq(target(lg, line_of(lg, '"buy"')))])
    lg.edit(2, [pr.InsertReq(_lot("20.00", "later lot"), lg.root)])
    assert lg.text().endswith(_lot("20.00", "later lot"))
    refusal(lg.produce(d), se.Reason.ORDER_UNKNOWN)
    lg2 = Ledger.make(tmp_path / "2", {"main.beancount": ORDER_HEAD + _meal("1.00")})
    d2 = lg2.edit(1, [pr.DeleteReq(target(lg2, line_of(lg2, '"meal 1.00"')))])
    lg2.edit(2, [pr.InsertReq(_meal("2.00"), lg2.root)])
    text = lg2.after(lg2.undo(d2))[lg2.root].decode()
    assert text.startswith(ORDER_HEAD + _meal("1.00"))
    assert text.endswith(_meal("2.00"))


@pytest.mark.parametrize(
    ("put", "beside", "safe"),
    [
        (_lot("1.00"), _lot("1.00"), True),  # identical texts
        (_lot("1.00") + _lot("2.00"), _lot("1.00") + _lot("2.00"), True),  # identical texts of two entries
        ("\n" + _lot("1.00"), _lot("1.00") + "\n", True),  # identical entries, the texts not
        ('2024-01-06 note Assets:Cash "a"\n', '2024-01-07 note Assets:Cash "b"\n', True),  # dates
        ("2024-01-07 balance Assets:Cash 0 USD\n", '2024-01-07 note Assets:Cash "b"\n', True),  # sort ranks
        (_meal("1.00"), _meal("2.00"), True),  # plain transactions
        ("; a comment\n", _lot("1.00"), True),  # no entry put back
        ('2024-01-07 note Assets:Cash "a"\n', '2024-01-07 note Assets:Cash "b"\n', False),  # not on the list
        ("2024-01-07 price STK 1 USD\n", _meal("2.00"), False),  # a price and a transaction: one rank
        (_meal("1.00"), _lot("2.00"), False),  # the one beside holds a cost
        (_lot("2.00"), _meal("1.00"), False),  # the put-back holds a cost
        (_meal("1.00", " @ 1.00 USD"), _meal("2.00"), False),  # the put-back holds a price
        (_meal("2.00"), _meal("1.00", " @ 1.00 USD"), False),  # the one beside holds a price
        (_meal("1.00") + _lot("3.00"), _meal("2.00"), False),  # every pair is held, the second put-back entry too
        (_meal("2.00"), _meal("1.00") + _lot("3.00"), False),  # and the second entry beside
    ],
)
def test_two_texts_on_one_place_are_apart_only_by_the_allow_list(put: str, beside: str, safe: bool) -> None:
    """ADR-0074's allow-list, clause by clause: `put` goes back at the start of the text now, `beside`."""
    assert undo._order_safe("/f", beside, 0, len(beside), put, 1) is safe  # pyright: ignore[reportPrivateUsage]


def test_a_put_back_that_shares_an_entry_with_the_text_beside_it_is_refused() -> None:
    """A posting line put back next to another posting line of one entry: the order of two texts in one entry is not
    an order of entries, so it is refused even for a plain same-day transaction (the entry is identical to itself)."""
    now = '2024-01-07 * "m"\n  Expenses:Food  1.00 USD\n  Assets:Cash\n'
    a = now.index("  Expenses:Food")
    tail = now.index("  Assets:Cash")
    assert not undo._order_safe("/f", now, a, tail, "  Expenses:Food  2.00 USD\n", 1)  # pyright: ignore[reportPrivateUsage]


def test_identical_texts_from_two_later_inserts_are_held_entry_by_entry() -> None:
    """The identical-texts clause holds only for text one later insert put there: the original "P P Q Q" (Y the middle
    "P Q"); change C deleted Y, K1 deleted the first P, K2 the last Q, K2 then K1 were undone at C's very place.
    Undoing C puts "P Q" before "P Q": "P Q P Q", where the bytes were "P P Q Q". With P and Q same-day lots that is
    a lot order, so it is refused (on bare records; the hashes are not read here)."""
    p, q = _lot("10.00"), _lot("20.00")
    y = p + q
    c = [undo.Splice(len(p), len(p) + len(y), y, "")]  # P Y Q -> P Q
    k1 = [undo.Splice(0, len(p), p, "")]  # -> Q
    k2 = [undo.Splice(0, len(q), q, "")]  # -> ""
    u2 = [undo.Splice(0, 0, "", q)]  # -> Q
    u1 = [undo.Splice(0, 0, "", p)]  # -> P Q
    later = [bare(n, s) for n, s in (("k1", k1), ("k2", k2), ("u2", u2), ("u1", u1))]
    r = undo.request_of({"change": bare("c", c), "later": later})
    assert isinstance(r, undo.Request)
    got = undo._mapped(r.change, r.later, "/f", p + q)  # pyright: ignore[reportPrivateUsage]
    assert isinstance(got, se.Refusal)
    assert got.reason == se.Reason.ORDER_UNKNOWN
    # One insert of the same text: "Y Y", C deleted the first, K the second, K undone; either side, the same bytes.
    gone = [undo.Splice(0, len(y), y, "")]
    back = [undo.Splice(0, 0, "", y)]
    one = undo.request_of({"change": bare("c", gone), "later": [bare("k", gone), bare("u", back)]})
    assert isinstance(one, undo.Request)
    planned = undo._mapped(one.change, one.later, "/f", y)  # pyright: ignore[reportPrivateUsage]
    assert isinstance(planned, undo._Working)  # pyright: ignore[reportPrivateUsage]
    assert planned.text() == y + y


# ---- the carry, on bare records (verifier V2-3, round 2) ------------------------------------------------------------


Z64 = "0" * 64


def bare(change_id: str, splices: Sequence[undo.Splice]) -> dict[str, Any]:
    """A record of one file `/f` with these splices (hashes not read by the carry)."""
    rows = [{"start": s.start, "end": s.end, "old": s.old, "new": s.new, "at": at} for s, at in undo.with_at(splices)]
    return {"change_id": change_id, "files": [{"path": "/f", "pre_sha": Z64, "post_sha": Z64, "splices": rows}]}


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
    """Random changes; one change undone: refused naming only later changes, or planned (the contract held it);
    then every change undone one at a time, newest first, each newer change and its undo left out: each gives the
    bytes before it."""
    rnd = random.Random(seed)  # noqa: S311 (a test's own choices)
    lg = Ledger.make(tmp_path_factory.mktemp("m"))
    ids = [random_change(lg, rnd, n) for n in range(1, count + 1)]
    one = rnd.randrange(count)
    made = lg.produce(ids[one])
    if isinstance(made, se.Refusal):
        assert made.reason == se.Reason.TOUCHED_LATER, made
        assert made.later
        assert set(made.later) <= set(ids[one + 1 :])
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


@settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(seed=st.integers(0, 2**32 - 1), count=st.integers(3, 12))
def test_model_undos_as_changes_on_neighbouring_deletes_are_exact_safe_or_refused(
    tmp_path_factory: pytest.TempPathFactory, seed: int, count: int
) -> None:
    """Neighbouring entries of every shape of ADR-0074 (same-day lots, prices, events, plain and priced transactions,
    notes, duplicates) deleted one by one, mostly next to the last one deleted, and undone as changes in random order,
    often oldest first (the sidecar's `later`): every undo is the oracle's bytes exactly, or an order-only difference
    with Beancount's results unchanged (`results`, the independent check), or refused; never another order."""
    rnd = random.Random(seed)  # noqa: S311 (a test's own choices)
    run = "".join(rnd.choice(NEIGHBOURS) for _ in range(rnd.randint(3, 7)))
    head = 'plugin "beancount.plugins.implicit_prices"\n' + ORDER_HEAD
    lg = Ledger.make(tmp_path_factory.mktemp("o"), {"main.beancount": head + run + SALE})
    oracle = Tagged(lg.text())
    ids: list[str] = []
    undoes: dict[str, str] = {}
    last = 0
    for n in range(1, count + 1):
        open_ = [c for c in ids if c not in undoes.values()]
        if open_ and rnd.random() < 0.5:
            change = open_[0] if rnd.random() < 0.5 else rnd.choice(open_)
            made = undo.produce(
                se.Snapshot(lg.files),
                {"change": lg.request(change)["change"], "later": later_of(lg, undoes, change)},
                lg.root,
            )
            if isinstance(made, se.Refusal):
                assert made.reason in {se.Reason.ORDER_UNKNOWN, se.Reason.TOUCHED_LATER}, made
                continue
            before = oracle.text()
            undoes[lg.save(lg.prepare(made), n)] = change
            oracle.revert(change, lg.history[-1]["change_id"])
            got = lg.text()
            if got != oracle.text():  # an order-only difference: allowed only where no number changes
                assert sorted(got.splitlines()) == sorted(oracle.text().splitlines()), (before, got)
                assert results(got) == results(oracle.text()), got
                return  # the oracle no longer tells the bytes of what follows
            continue
        entries = [e for e in parser.parse_string(lg.text(), lg.root)[0] if not isinstance(e, data.Open)]
        if not entries:
            continue
        near = min(entries, key=lambda e: abs(int(e.meta["lineno"]) - last))
        e = near if rnd.random() < 0.7 else rnd.choice(entries)
        last = int(e.meta["lineno"])
        ids.append(lg.edit(n, [pr.DeleteReq(se.Target(lg.root, int(e.meta["lineno"]), e.date, pr_keyword(e)))]))
        oracle.apply(ids[-1], lg.history[-1]["files"][0]["splices"])
        assert oracle.text() == lg.text()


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
