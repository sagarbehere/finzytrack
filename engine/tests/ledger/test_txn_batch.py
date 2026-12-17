"""The `txn.batch` producer, part 1 (`ledger.core.txn_batch`; A-transactions TS2; S0330): the resolver
(`ledger.core.targets`, BL-0059, R2-T1), the transaction's own fields spliced into a whole-entry `Replace` (ADR-0009
and its amendment), the whole-entry-only rule (R2-T15, BL-0471 (2)), and the D1 write corpus against Beancount's own
loader.

A target is named as the window names it: `{id, content_hash}` and the key digest it read, taken from the `postings`
rows the mirror builds for the ledger (`tests/ledger/lookup.py`). Plans go through `contract.prepare` (steps 1-3:
every other entry and byte held).
"""

from __future__ import annotations

import dataclasses
import datetime
import shutil
from collections import Counter
from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import pytest
from beancount import loader
from beancount.core import data
from beancount.core.amount import Amount
from beancount.parser import parser

from ledger_engine.ledger import contract, preview
from ledger_engine.ledger.core import entry_keys, targets, txn_add, txn_batch, undo
from ledger_engine.ledger.core import entry_text as et
from ledger_engine.ledger.core import semantic_diff as sd
from ledger_engine.ledger.core import source_edit as se
from ledger_engine.ledger.grammar import AccountName
from ledger_engine.ledger.policy import DESKTOP
from tests.ledger.lookup import Mirror, mirror_of
from tests.ledger.test_contract import (
    CORPUS,
    LOAD_CASES,
    SUFFIXES,
    baseline,
    forget_plugins,
    oracle_new_errors,
    strip_entries,
)

pytestmark = [
    pytest.mark.inv("INV-01"),
    pytest.mark.inv("INV-02"),
    pytest.mark.inv("INV-21"),
    pytest.mark.inv("INV-22"),
]

HEAD = (
    'option "operating_currency" "USD"\n'
    "2024-01-01 open Assets:Cash USD\n"
    "2024-01-01 open Expenses:Food USD\n"
    "2024-01-01 open Liabilities:Card USD\n"
    "2024-01-01 open Assets:Broker\n"
    "\n"
)
LUNCH = (
    '2024-01-05 * "Shop"   "lunch" #food ^r1 ; paid cash\n'
    '  memo: "x"\n'
    "  ; a comment line\n"
    "  Expenses:Food    10.50 USD ; inline\n"
    "    pm: 2024-01-01\n"
    "  Assets:Cash  -10.50 USD\n"
)
DINNER = '2024-01-06 * "dinner"\n  Expenses:Food  20 USD\n  Liabilities:Card\n'
BUY = '2024-01-07 * "buy"\n  Assets:Broker  10 HOO {{100.50 USD, 2024-01-02, "lot"}} @@ 101 USD\n  Assets:Cash\n'
MAIN = HEAD + LUNCH + "\n" + DINNER + "\n" + BUY


@dataclasses.dataclass
class Ledger:
    folder: Path
    root: str
    files: dict[str, bytes]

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

    def mirror(self) -> Mirror:
        m = mirror_of(self.root, self.files)
        forget_plugins(self.folder)
        return m

    def target(self, narration: str, nth: int = 0) -> dict[str, str]:
        return self.mirror().target(narration, nth)

    def produce(self, *edits: dict[str, Any], lookup: targets.Lookup | None = None) -> sd.Produced | se.Refusal:
        found = lookup or self.mirror().lookup
        return txn_batch.produce(se.Snapshot(self.files), {"edits": list(edits)}, self.root, found)

    def prepare(self, *edits: dict[str, Any]) -> contract.Prepared:
        made = self.produce(*edits)
        assert isinstance(made, sd.Produced), made
        out = contract.prepare(self.files, made, self.root, baseline(self.root), DESKTOP)
        forget_plugins(self.folder)
        assert isinstance(out, contract.Prepared), out
        return out

    def after(self, *edits: dict[str, Any], name: str = "main.beancount") -> str:
        out = self.prepare(*edits)
        texts = {f.path: f.text for f in out.files}
        return texts.get(self.path(name), self.files[self.path(name)].decode())


def edit(lg: Ledger, who: str = "lunch", nth: int = 0, **fields: Any) -> dict[str, Any]:
    """An edit of the `nth` transaction whose narration is `who`."""
    return {"target": lg.target(who, nth), **fields}


def refusal(made: sd.Produced | se.Refusal, reason: se.Reason) -> se.Refusal:
    assert isinstance(made, se.Refusal), made
    assert made.reason == reason, made
    return made


def parsed(text: str, narration: str) -> data.Transaction:
    entries, errors, _ = parser.parse_string(text)
    assert not errors, errors
    return next(e for e in entries if isinstance(e, data.Transaction) and e.narration == narration)


# ---- the fields, spliced ------------------------------------------------------------------------------------------


def test_the_brief_example_changes_only_the_asked_tokens_and_lines(tmp_path: Path) -> None:
    lg = Ledger.make(tmp_path)
    new = lg.after(
        edit(
            lg,
            "lunch",
            narration="lunch with Ana",
            tags={"add": ["work"], "remove": ["food"]},
            meta=[{"set": "memo", "kind": "text", "value": "y"}],
        )
    )
    expected = LUNCH.replace('"lunch" #food ^r1', '"lunch with Ana" ^r1 #work').replace('memo: "x"', 'memo: "y"')
    assert new == HEAD + expected + "\n" + DINNER + "\n" + BUY


@pytest.mark.parametrize(
    ("fields", "old", "new"),
    [
        ({"date": "2024-01-04"}, "2024-01-05 *", "2024-01-04 *"),
        ({"flag": "!"}, "2024-01-05 *", "2024-01-05 !"),
        ({"payee": "Market"}, '"Shop"   "lunch"', '"Market"   "lunch"'),
        ({"payee": None}, '"Shop"   "lunch"', '"lunch"'),
        ({"payee": ""}, '"Shop"   "lunch"', '""   "lunch"'),
        ({"narration": 'say "hi" \\ é'}, '"lunch"', '"say \\"hi\\" \\\\ é"'),
        ({"tags": {"remove": ["food"]}}, " #food ^r1", " ^r1"),
        ({"tags": {"set": ["b", "a"]}}, "#food ^r1 ;", "^r1 #a #b ;"),
        ({"links": {"add": ["r2"], "remove": ["r1"]}}, "#food ^r1 ;", "#food ^r2 ;"),
        ({"meta": [{"remove": "memo"}]}, '  memo: "x"\n', ""),
        ({"meta": [{"set": "memo", "kind": "number", "value": "4.50"}]}, 'memo: "x"', "memo: 4.50"),
        (
            {"meta": [{"set": "note", "kind": "date", "value": "2024-02-01"}]},
            '  memo: "x"\n',
            '  memo: "x"\n  note: 2024-02-01\n',
        ),
    ],
)
def test_each_field_changes_only_its_own_characters(tmp_path: Path, fields: dict[str, Any], old: str, new: str) -> None:
    lg = Ledger.make(tmp_path)
    assert lg.after(edit(lg, **fields)) == MAIN.replace(old, new, 1)


def test_a_payee_is_written_before_a_lone_narration(tmp_path: Path) -> None:
    lg = Ledger.make(tmp_path)
    assert lg.after(edit(lg, "dinner", payee="Bistro")) == MAIN.replace('* "dinner"', '* "Bistro" "dinner"')


def test_a_new_key_takes_the_postings_indent_when_the_entry_has_no_metadata(tmp_path: Path) -> None:
    lg = Ledger.make(tmp_path, {"main.beancount": MAIN.replace("  Expenses:Food  20 USD", "\tExpenses:Food  20 USD")})
    new = lg.after(edit(lg, "dinner", meta=[{"set": "memo", "kind": "text", "value": "m"}]))
    assert '2024-01-06 * "dinner"\n\tmemo: "m"\n\tExpenses:Food  20 USD\n' in new


@pytest.mark.parametrize(
    ("kind", "value", "written", "read"),
    [
        ("text", 'a "q" \\ b', '"a \\"q\\" \\\\ b"', 'a "q" \\ b'),
        ("date", "2024-02-29", "2024-02-29", datetime.date(2024, 2, 29)),
        ("number", "-0.0100", "-0.0100", Decimal("-0.0100")),
        ("bool", "TRUE", "TRUE", True),
        ("account", "Expenses:Food", "Expenses:Food", "Expenses:Food"),
        ("commodity", "EUR", "EUR", "EUR"),
        ("amount", "10.50 EUR", "10.50 EUR", Amount(Decimal("10.50"), "EUR")),
    ],
)
def test_typed_values_are_written_and_read_back_by_type(
    tmp_path: Path, kind: str, value: str, written: str, read: object
) -> None:
    """The value each kind defines (V9: independent of the producer's own probe), its type and scale included."""
    lg = Ledger.make(tmp_path)
    new = lg.after(edit(lg, "dinner", meta=[{"set": "kk", "kind": kind, "value": value}]))
    assert f"  kk: {written}\n" in new
    got = parsed(new, "dinner").meta["kk"]
    assert type(got) is type(read)
    assert got == read
    if isinstance(read, Decimal):
        assert cast("Decimal", got).as_tuple() == read.as_tuple()
    if isinstance(read, Amount):
        assert cast("Amount", got).number.as_tuple() == read.number.as_tuple()  # pyright: ignore[reportOptionalMemberAccess]


def test_postings_costs_prices_and_comments_stay_byte_for_byte(tmp_path: Path) -> None:
    lg = Ledger.make(tmp_path)
    new = lg.after(edit(lg, "buy", narration="buy more", date="2024-01-08"))
    assert new == MAIN.replace('2024-01-07 * "buy"', '2024-01-08 * "buy more"')
    assert '{{100.50 USD, 2024-01-02, "lot"}} @@ 101 USD' in new


def test_the_same_values_written_otherwise_are_no_change(tmp_path: Path) -> None:
    text = MAIN.replace("2024-01-06 * ", "2024/01/06 txn ")
    lg = Ledger.make(tmp_path, {"main.beancount": text})
    made = lg.produce(edit(lg, "dinner", date="2024-01-06", flag="*", payee=None, narration="dinner"))
    refusal(made, se.Reason.NOTHING_TO_CHANGE)


def test_a_number_at_another_scale_or_type_is_another_value(tmp_path: Path) -> None:
    text = MAIN.replace('  memo: "x"\n', '  memo: "x"\n  amt: 4.50\n')
    lg = Ledger.make(tmp_path, {"main.beancount": text})
    assert lg.after(edit(lg, meta=[{"set": "amt", "kind": "number", "value": "4.5"}])) == text.replace("4.50", "4.5")
    refusal(lg.produce(edit(lg, meta=[{"set": "amt", "kind": "number", "value": "4.50"}])), se.Reason.NOTHING_TO_CHANGE)


def test_adding_a_held_name_or_removing_an_absent_one_is_no_change(tmp_path: Path) -> None:
    lg = Ledger.make(tmp_path)
    refusal(lg.produce(edit(lg, tags={"add": ["food"], "remove": ["zz"]})), se.Reason.NOTHING_TO_CHANGE)
    refusal(lg.produce(edit(lg, meta=[{"remove": "absent"}])), se.Reason.NOTHING_TO_CHANGE)


def test_a_value_over_two_lines_is_removed_whole(tmp_path: Path) -> None:
    text = MAIN.replace('  memo: "x"\n', '  memo: "two\n   lines"\n')
    lg = Ledger.make(tmp_path, {"main.beancount": text})
    assert lg.after(edit(lg, meta=[{"remove": "memo"}])) == text.replace('  memo: "two\n   lines"\n', "")


@pytest.mark.parametrize("final", [True, False])
def test_crlf_and_no_final_newline_are_kept(tmp_path: Path, final: bool) -> None:
    text = MAIN.replace("\n", "\r\n")
    text = text if final else text.removesuffix("\r\n")
    lg = Ledger.make(tmp_path, {"main.beancount": text.encode()})
    new = lg.after(
        edit(lg, "buy", narration="sold", tags={"add": ["t"]}, meta=[{"set": "memo", "kind": "text", "value": "m"}])
    )
    assert new == text.replace('2024-01-07 * "buy"\r\n', '2024-01-07 * "sold" #t\r\n  memo: "m"\r\n')


def test_a_one_letter_commodity_in_a_crlf_file_is_refused(tmp_path: Path) -> None:
    """S0326 R2-4's shape: `E` before `\\r` is not a token, though `E` before `\\n` is; never left to the contract."""
    lg = Ledger.make(tmp_path, {"main.beancount": MAIN.replace("\n", "\r\n").encode()})
    made = lg.produce(edit(lg, "dinner", meta=[{"set": "kk", "kind": "commodity", "value": "E"}]))
    refusal(made, se.Reason.BAD_REQUEST)


def test_a_bare_line_end_in_a_crlf_file_is_refused(tmp_path: Path) -> None:
    text = MAIN.replace("\n", "\r\n").replace('"dinner"\r\n', '"dinner"\n')
    lg = Ledger.make(tmp_path, {"main.beancount": text.encode()})
    refusal(lg.produce(edit(lg, "dinner", narration="x")), se.Reason.NOT_EDITABLE)


@pytest.mark.parametrize(
    ("text", "shape"),
    [
        ('2024-01-06 * "d"\n* heading\n  kk: 1\n', et.UNPLACED),
        ('2024-01-06 * "d"\n* heading', et.TRAILING),
    ],
    ids=["skipped before a token", "skipped after the last"],
)
def test_text_the_lexer_skips_beyond_whitespace_and_comments_is_never_spliced(text: str, shape: str) -> None:
    """An org-mode heading line is skipped by Beancount's lexer; it cannot be inside an entry `locate` accepts, so the
    guard is tested alone (as S0326's)."""
    with pytest.raises(et.NotEditable, match=shape):
        et.lines(text)


def test_a_multi_line_narration_in_a_crlf_file_is_kept_when_another_field_changes(tmp_path: Path) -> None:
    text = MAIN.replace('* "dinner"\n', '* "din\n  ner"\n').replace("\n", "\r\n")
    lg = Ledger.make(tmp_path, {"main.beancount": text.encode()})
    new = lg.after(edit(lg, "din\r\n  ner", tags={"add": ["t"]}))
    assert new == text.replace('"din\r\n  ner"', '"din\r\n  ner" #t')


def test_several_edits_of_one_entry_compose_in_order_into_one_replace(tmp_path: Path) -> None:
    lg = Ledger.make(tmp_path)
    t = lg.target("lunch")
    made = lg.produce(
        {"target": t, "narration": "a", "tags": {"add": ["x"]}},
        {"target": t, "narration": "b", "tags": {"remove": ["x", "food"]}},
    )
    assert isinstance(made, sd.Produced), made
    assert len(made.plan.edits) == 1
    assert lg.after({"target": t, "narration": "a"}, {"target": t, "narration": "b"}) == MAIN.replace(
        '"lunch"', '"b"', 1
    )


def test_edits_of_two_entries_in_two_files(tmp_path: Path) -> None:
    lg = Ledger.make(
        tmp_path,
        {"main.beancount": HEAD + 'include "more.beancount"\n' + LUNCH, "more.beancount": DINNER},
    )
    out = lg.prepare(edit(lg, narration="L"), edit(lg, "dinner", narration="D"))
    texts = {f.path: f.text for f in out.files}
    assert texts == {
        lg.root: (HEAD + 'include "more.beancount"\n' + LUNCH).replace('"lunch"', '"L"'),
        lg.path("more.beancount"): DINNER.replace('"dinner"', '"D"'),
    }


# ---- the resolver -------------------------------------------------------------------------------------------------


def test_a_reference_no_transaction_has_is_refused_target_changed(tmp_path: Path) -> None:
    lg = Ledger.make(tmp_path)
    t = {**lg.target("lunch"), "content_hash": "0" * 64}
    refusal(lg.produce({"target": t, "narration": "x"}), se.Reason.TARGET_CHANGED)


def test_an_entry_changed_since_it_was_read_is_refused_target_changed(tmp_path: Path) -> None:
    """R2-T1: a tag added outside keeps the id and the content hash; only the key digest tells."""
    lg = Ledger.make(tmp_path)
    old = lg.target("lunch")
    lg.files[lg.root] = MAIN.replace("#food", "#food #other").encode()
    now = lg.target("lunch")
    assert (now["id"], now["content_hash"]) == (old["id"], old["content_hash"])
    refusal(lg.produce({"target": old, "narration": "x"}), se.Reason.TARGET_CHANGED)
    assert isinstance(lg.produce({"target": now, "narration": "x"}), sd.Produced)


def test_two_edits_of_one_entry_with_another_base_are_refused(tmp_path: Path) -> None:
    lg = Ledger.make(tmp_path)
    t = lg.target("lunch")
    stale = {**t, "base": "f" * 64}
    refusal(lg.produce({"target": t, "narration": "a"}, {"target": stale, "narration": "b"}), se.Reason.TARGET_CHANGED)


def test_a_legacy_id_copied_with_the_same_content_is_refused_target_ambiguous(tmp_path: Path) -> None:
    """BL-0059: two written entries share `(id, content_hash)`."""
    copy = DINNER.replace('"dinner"\n', '"dinner"\n  id: "7"\n')
    lg = Ledger.make(tmp_path, {"main.beancount": HEAD + copy + "\n" + copy.replace('"dinner"', '"dinner" #b')})
    t = lg.target("dinner")
    assert t["id"] == "7"
    refusal(lg.produce({"target": t, "narration": "x"}), se.Reason.TARGET_AMBIGUOUS)


def test_identical_twins_each_resolve_to_their_own_entry(tmp_path: Path) -> None:
    text = HEAD + DINNER + "\n" + DINNER
    lg = Ledger.make(tmp_path, {"main.beancount": text})
    first, second = lg.target("dinner", 0), lg.target("dinner", 1)
    assert second["id"] == first["id"] + "-1"
    assert lg.after({"target": second, "narration": "two"}) == HEAD + DINNER + "\n" + DINNER.replace(
        '"dinner"', '"two"'
    )
    assert lg.after({"target": first, "narration": "one"}) == HEAD + DINNER.replace('"dinner"', '"one"') + "\n" + DINNER


PLUGIN_ADD = """from beancount.core import data
__plugins__ = ["add"]
def add(entries, options):
    t = next(e for e in entries if isinstance(e, data.Transaction))
    made = t._replace(meta={"filename": "<plugin>", "lineno": 0}, narration="made")
    return entries + [made], []
"""
PLUGIN_COPY = """from beancount.core import data
__plugins__ = ["copy"]
def copy(entries, options):
    t = next(e for e in entries if isinstance(e, data.Transaction))
    return entries + [t], []
"""
PLUGIN_RECUR = """from beancount.core import data
import datetime
__plugins__ = ["recur"]
def recur(entries, options):
    out = list(entries)
    t = next(e for e in entries if isinstance(e, data.Transaction))
    for k in (1, 2):
        out.append(t._replace(date=t.date + datetime.timedelta(days=31 * k), narration=f"lunch month {k}"))
    return out, []
"""
"""The verifier's V1 repro: a recurrence or forecast plugin's occurrences keep the source entry's `filename` and
`lineno`, so their rows name the written lunch's place and digest."""
PLUGIN_SHIFT = """from beancount.core import data
import datetime
__plugins__ = ["shift"]
def shift(entries, options):
    t = next(e for e in entries if isinstance(e, data.Transaction))
    return entries + [t._replace(date=t.date + datetime.timedelta(days=31))], []
"""
"""The red team's series shift (F3): an occurrence that keeps the source's narration and differs only by date."""
PLUGIN_REWRITE = """from beancount.core import data
__plugins__ = ["rewrite"]
def rewrite(entries, options):
    return [e._replace({field}) if isinstance(e, data.Transaction) and e.payee == "Shop" else e
            for e in entries], []
"""
"""A plugin that rewrites one field of the lunch in place (`field`: a `_replace` argument)."""
PLUGIN_DECORATE = """from beancount.core import data
__plugins__ = ["decorate"]
def decorate(entries, options):
    out = []
    for e in entries:
        if isinstance(e, data.Transaction):
            meta = {**e.meta, "auto": "k"}
            if "memo" in meta:
                meta["memo"] = "changed"
            e = e._replace(tags=(e.tags | {"auto"}) - {"food"}, links=e.links | {"doc1"}, meta=meta)
        out.append(e)
    return out, []
"""
"""The red team's F1 shape: a plugin that adds a tag, a link and a key to every transaction (keeping its place), and
also takes the lunch's written `#food` and changes its `memo`."""


def with_plugin(tmp_path: Path, name: str, source: str) -> Ledger:
    lg = Ledger.make(
        tmp_path,
        {"main.beancount": 'option "insert_pythonpath" "TRUE"\n' + f'plugin "{name}"\n' + MAIN, f"{name}.py": source},
    )
    lg.files = {p: b for p, b in lg.files.items() if p.endswith(".beancount")}
    return lg


def test_a_transaction_a_plugin_made_is_refused_not_editable(tmp_path: Path) -> None:
    """V3: the window's reference carries the row's own key digest, which is null for a transaction no written entry
    stands at; refused `target_not_editable`, as with any other base."""
    lg = with_plugin(tmp_path, "s0330add", PLUGIN_ADD)
    m = lg.mirror()
    t = m.target("made")
    assert t["base"] is None  # the row's real base
    refusal(lg.produce({"target": t, "narration": "x"}, lookup=m.lookup), se.Reason.NOT_EDITABLE)
    made = lg.produce({"target": {**t, "base": "0" * 64}, "narration": "x"}, lookup=m.lookup)
    refusal(made, se.Reason.NOT_EDITABLE)


def test_a_pads_transaction_with_its_null_base_is_refused_not_editable(tmp_path: Path) -> None:
    text = HEAD + "2024-01-02 pad Assets:Cash Equity:Opening\n2024-01-03 balance Assets:Cash 5 USD\n"
    text = text.replace(
        "2024-01-01 open Assets:Broker\n", "2024-01-01 open Assets:Broker\n2024-01-01 open Equity:Opening\n"
    )
    lg = Ledger.make(tmp_path, {"main.beancount": text})
    m = lg.mirror()
    (pad,) = {r["transaction_ordinal"]: r for r in m.rows if r["transaction_flag"] == "P"}.values()
    t = {"id": pad["transaction_id"], "content_hash": pad["transaction_content_hash"], "base": None}
    assert pad["transaction_key_digest"] is None
    refusal(lg.produce({"target": t, "narration": "x"}, lookup=m.lookup), se.Reason.NOT_EDITABLE)


def test_a_null_base_for_a_written_transaction_is_refused_target_changed(tmp_path: Path) -> None:
    lg = Ledger.make(tmp_path)
    refusal(lg.produce({"target": {**lg.target("lunch"), "base": None}, "narration": "x"}), se.Reason.TARGET_CHANGED)


def test_an_exact_copy_a_plugin_made_edits_its_source(tmp_path: Path) -> None:
    """The near miss of V1: an exact copy shows the written entry's fields, so it names that entry."""
    lg = with_plugin(tmp_path, "s0330copy", PLUGIN_COPY)
    m = lg.mirror()
    copy = m.target("lunch", 1)
    assert copy["id"] == m.target("lunch", 0)["id"] + "-1"
    made = lg.produce({"target": copy, "tags": {"add": ["seen"]}}, lookup=m.lookup)
    assert isinstance(made, sd.Produced), made
    ((r,),) = (made.plan.edits,)
    assert isinstance(r, se.Replace)
    assert r.text.startswith('2024-01-05 * "Shop"   "lunch" #food ^r1 #seen ; paid cash\n')


@pytest.mark.parametrize("field", [{"date": "2024-03-10"}, {"narration": "x"}, {"tags": {"add": ["t"]}}])
def test_editing_an_occurrence_a_plugin_made_never_edits_the_source_entry(
    tmp_path: Path, field: dict[str, Any]
) -> None:
    """V1 (the verifier's repro): B.2.4 "a plugin-generated target is refused"; editing "lunch month 2" must not move
    the written lunch (and so the whole series)."""
    lg = with_plugin(tmp_path, "s0330recur", PLUGIN_RECUR)
    m = lg.mirror()
    for shown in ("lunch month 2", "lunch"):  # the source's own row too (round 2, V2-1: every occurrence)
        made = lg.produce({"target": m.target(shown), **field}, lookup=m.lookup)
        assert refusal(made, se.Reason.NOT_EDITABLE).detail == targets.PLUGIN, shown
    assert isinstance(lg.produce({"target": m.target("dinner"), **field}, lookup=m.lookup), sd.Produced)


def test_an_occurrence_that_differs_only_by_date_is_refused_for_any_field(tmp_path: Path) -> None:
    """F3 (the red team's series shift): the occurrence keeps the narration, so a narration edit would pass a
    field-by-field rule and rename the whole series; the transaction is refused whole."""
    lg = with_plugin(tmp_path, "s0330shift", PLUGIN_SHIFT)
    m = lg.mirror()
    later = m.target("lunch", 1)
    for field in (
        {"narration": "Feb only"},
        {"date": "2024-02-20"},
        {"meta": [{"set": "kk", "kind": "text", "value": "v"}]},
    ):
        for target in (later, m.target("lunch", 0)):  # the first occurrence too (round 2, V2-1)
            made = lg.produce({"target": target, **field}, lookup=m.lookup)
            assert refusal(made, se.Reason.NOT_EDITABLE).detail == targets.PLUGIN, field
    assert isinstance(lg.produce({"target": m.target("dinner"), "narration": "n"}, lookup=m.lookup), sd.Produced)


PLUGIN_SERIES = """from beancount.core import data
from beancount.core.amount import Amount
import datetime
__plugins__ = ["series"]
def series(entries, options):
    out = []
    for e in entries:
        if isinstance(e, data.Transaction) and e.payee == "Shop":
            for k in range(3):
                p = e.postings
                if "{variant}" == "split":
                    p = [q._replace(units=Amount(q.units.number / 3, q.units.currency)) for q in p]
                out.append(e._replace(date=e.date + datetime.timedelta(days=31 * k), postings=p,
                                      tags=e.tags - {"food"}))
            continue
        out.append(e)
    return out, []
"""
"""The verifier's round-2 repro (V2-1): a recurrence or spread plugin replaces the written lunch with three
occurrences at its place; the first falls on the lunch's own date with its flag, payee and narration, and differs
only outside those four (the marker tag dropped, variant "tag"; the amount split, variant "split")."""


@pytest.mark.parametrize("variant", ["tag", "split"])
@pytest.mark.parametrize(
    "field", [{"date": "2024-01-20"}, {"narration": "January only"}, {"tags": {"add": ["t"]}}], ids=str
)
def test_the_first_occurrence_of_a_series_is_refused_like_the_others(
    tmp_path: Path, variant: str, field: dict[str, Any]
) -> None:
    """V2-1 (owner, 2026-12-14, option 2 of inbox 20261214-plugin-series-first-occurrence): the January row shows the
    written lunch's date, flag, payee and narration, but other loaded transactions stand at the lunch's place with
    another head, so every occurrence is refused, the first included. Before, its date edit was planned on the
    written lunch and passed the contract, moving all three occurrences."""
    lg = with_plugin(tmp_path, f"s0330series{variant}", PLUGIN_SERIES.replace("{variant}", variant))
    m = lg.mirror()
    first = m.target("lunch", 0)
    assert first["base"] is not None  # its row names the written lunch, as the later ones do
    for nth in (0, 1, 2):
        made = lg.produce({"target": m.target("lunch", nth), **field}, lookup=m.lookup)
        assert refusal(made, se.Reason.NOT_EDITABLE).detail == targets.PLUGIN, nth
    assert isinstance(lg.produce({"target": m.target("dinner"), **field}, lookup=m.lookup), sd.Produced)


def test_the_series_moves_contract_probe_is_now_refused_at_the_plan(tmp_path: Path) -> None:
    """The verifier's `test_probe_the_contract_accepts_the_series_move`: the January date edit, which passed
    `contract.prepare` and moved every occurrence, now never reaches the contract."""
    lg = with_plugin(tmp_path, "s0330seriesprobe", PLUGIN_SERIES.replace("{variant}", "tag"))
    m = lg.mirror()
    made = lg.produce({"target": m.target("lunch", 0), "date": "2024-01-20"}, lookup=m.lookup)
    assert refusal(made, se.Reason.NOT_EDITABLE).detail == targets.PLUGIN


PLUGIN_COPIES = """from beancount.core import data
__plugins__ = ["copies"]
def copies(entries, options):
    out = []
    for e in entries:
        out.append(e)
        if isinstance(e, data.Transaction) and e.payee == "Shop":
            out.extend([e, e])
    return out, []
"""
"""Near miss of V2-1: a plugin that re-emits the lunch unchanged, twice (exact copies at its place)."""


@pytest.mark.parametrize("nth", [0, 1, 2])
def test_exact_copies_at_one_place_each_edit_their_source(tmp_path: Path, nth: int) -> None:
    """Near miss: every loaded transaction at the lunch's place shows its head, so each, the first included, names the
    written lunch."""
    lg = with_plugin(tmp_path, "s0330copies", PLUGIN_COPIES)
    m = lg.mirror()
    made = lg.produce({"target": m.target("lunch", nth), "narration": "n"}, lookup=m.lookup)
    assert isinstance(made, sd.Produced), made
    ((r,),) = (made.plan.edits,)
    assert isinstance(r, se.Replace)
    assert r.text.startswith('2024-01-05 * "Shop"   "n" #food ^r1 ; paid cash\n')


def test_a_series_elsewhere_leaves_a_written_entry_with_no_plugin_rows_editable(tmp_path: Path) -> None:
    """Near miss: the series stands at the lunch's place; the dinner and the buy have no other loaded transaction at
    theirs, so they are edited (and twins of the dinner each at their own place, which share its key digest)."""
    text = 'option "insert_pythonpath" "TRUE"\nplugin "s0330seriestwins"\n' + MAIN + "\n" + DINNER
    lg = Ledger.make(
        tmp_path, {"main.beancount": text, "s0330seriestwins.py": PLUGIN_SERIES.replace("{variant}", "tag")}
    )
    lg.files = {p: b for p, b in lg.files.items() if p.endswith(".beancount")}
    m = lg.mirror()
    for target in (m.target("dinner", 0), m.target("dinner", 1), m.target("buy")):
        assert isinstance(lg.produce({"target": target, "narration": "n"}, lookup=m.lookup), sd.Produced), target


PLUGIN_FRESH = """from beancount.core import data
import datetime
__plugins__ = ["series"]
def series(entries, options):
    out = []
    for e in entries:
        out.append(e)
        if isinstance(e, data.Transaction) and e.payee == "Shop":
            for k in (1, 2):
                if "{variant}" == "lineno":
                    meta = dict(e.meta, lineno=0)
                else:
                    meta = data.new_metadata("<recur>", k)
                out.append(e._replace(date=e.date + datetime.timedelta(days=31 * k), meta=meta))
    return out, []
"""
"""The verifier's round-3 repro (V3-1): a series plugin keeps the written lunch at its place as the first occurrence
and gives the later occurrences fresh metadata (variant "lineno": the file kept, `lineno` 0; variant "foreign":
Beancount's own `new_metadata("<recur>", k)`), so no later occurrence stands at the lunch's place."""


@pytest.mark.parametrize("variant", ["lineno", "foreign"])
def test_stated_limit_a_series_whose_later_occurrences_leave_the_place_is_moved_by_its_first(
    tmp_path: Path, variant: str
) -> None:
    """STATED LIMIT (V3-1, BL-0623; A-transactions B.2.4 "As built", `targets`' docstring): nothing links the later
    occurrences to the written lunch, so the place rule cannot see them. They are refused (no written entry at their
    place), but the January row is the only transaction at the lunch's place and shows its head, so its date edit is
    planned on the written lunch, and saving it moves the whole series. This pins today's behaviour; TS3/TS5's change
    list ("this edits the written entry …") is to tell the user before saving. When BL-0623 changes the outcome, this
    test changes with it."""
    lg = with_plugin(tmp_path, f"s0330fresh{variant}", PLUGIN_FRESH.replace("{variant}", variant))
    m = lg.mirror()
    for nth in (1, 2):
        made = lg.produce({"target": m.target("lunch", nth), "narration": "x"}, lookup=m.lookup)
        assert refusal(made, se.Reason.NOT_EDITABLE), nth
    made = lg.produce({"target": m.target("lunch", 0), "date": "2024-01-20"}, lookup=m.lookup)
    assert isinstance(made, sd.Produced), made
    ((r,),) = (made.plan.edits,)
    assert isinstance(r, se.Replace)
    assert r.text.startswith('2024-01-20 * "Shop"   "lunch" #food ^r1 ; paid cash\n')


@pytest.mark.parametrize(
    ("field", "shown"),
    [
        ('payee="SHOP INC"', "lunch"),
        ('narration="LUNCH"', "LUNCH"),
        ('flag="!"', "lunch"),
        ("date=e.date.replace(day=4)", "lunch"),
    ],
    ids=["payee", "narration", "flag", "date"],
)
def test_a_transaction_a_plugin_rewrote_in_place_is_refused(tmp_path: Path, field: str, shown: str) -> None:
    lg = with_plugin(tmp_path, "s0330rewrite", PLUGIN_REWRITE.replace("{field}", field))
    m = lg.mirror()
    made = lg.produce({"target": m.target(shown), "tags": {"add": ["t"]}}, lookup=m.lookup)
    assert refusal(made, se.Reason.NOT_EDITABLE).detail == targets.PLUGIN
    assert isinstance(lg.produce({"target": m.target("dinner"), "narration": "n"}, lookup=m.lookup), sd.Produced)


@pytest.mark.parametrize(
    "fields",
    [
        {"tags": {"remove": ["auto"]}},
        {"links": {"remove": ["doc1"]}},
        {"meta": [{"remove": "auto"}]},
        {"meta": [{"set": "auto", "kind": "text", "value": "v"}]},
        {"meta": [{"set": "memo", "kind": "text", "value": "x"}]},
        {"meta": [{"remove": "memo"}]},
        {"tags": {"add": ["food"]}},
        {"tags": {"set": ["x"]}},
        {"links": {"set": ["r1"]}},
        {"narration": "n", "tags": {"remove": ["auto"]}},
    ],
    ids=[
        "a tag it adds removed",
        "a link it adds removed",
        "a key it adds removed",
        "a key it adds set",
        "a key it changes set back",
        "a key it changes removed",
        "a tag it takes added",
        "tags set without its tag",
        "links set without its link",
        "with another field",
    ],
)
def test_a_change_of_what_a_plugin_gives_is_refused_never_answered_already_as_asked(
    tmp_path: Path, fields: dict[str, Any]
) -> None:
    """F1: the user sees the loaded transaction; a change of a tag, link or key whose loaded state differs from the
    written one is refused (never `nothing_to_change`, never planned to be undone by the plugin)."""
    lg = with_plugin(tmp_path, "s0330decorate", PLUGIN_DECORATE)
    m = lg.mirror()
    made = lg.produce({"target": m.target("lunch"), **fields}, lookup=m.lookup)
    assert refusal(made, se.Reason.NOT_EDITABLE).detail == txn_batch.GIVEN


@pytest.mark.parametrize(
    ("fields", "head"),
    [
        ({"narration": "n"}, '"Shop"   "n" #food ^r1 ;'),
        ({"narration": "n", "tags": {"add": ["auto"]}}, '"Shop"   "n" #food ^r1 ;'),
        ({"narration": "n", "tags": {"remove": ["food"]}}, '"Shop"   "n" #food ^r1 ;'),
        ({"tags": {"set": ["auto", "x"]}}, '"Shop"   "lunch" #food ^r1 #x ;'),
        ({"links": {"set": ["doc1", "r1", "r2"]}}, '"Shop"   "lunch" #food ^r1 ^r2 ;'),
        ({"narration": "n", "meta": [{"remove": "gone"}]}, '"Shop"   "n" #food ^r1 ;'),
    ],
    ids=[
        "another field",
        "a tag it shows added",
        "a tag it hides removed",
        "a set keeping it",
        "links set",
        "absent key",
    ],
)
def test_a_change_that_leaves_what_a_plugin_gives_as_shown_edits_only_the_rest(
    tmp_path: Path, fields: dict[str, Any], head: str
) -> None:
    """F1's near misses: the plugin's tag, link and key stay unwritten, the written `#food` it hides stays written."""
    lg = with_plugin(tmp_path, "s0330decorate", PLUGIN_DECORATE)
    m = lg.mirror()
    made = lg.produce({"target": m.target("lunch"), **fields}, lookup=m.lookup)
    assert isinstance(made, sd.Produced), made
    ((r,),) = (made.plan.edits,)
    assert isinstance(r, se.Replace)
    assert r.text.startswith(f"2024-01-05 * {head} paid cash\n"), r.text
    assert "auto" not in r.text
    assert "doc1" not in r.text


def test_a_change_that_leaves_what_a_plugin_gives_as_shown_and_nothing_else_is_no_change(tmp_path: Path) -> None:
    lg = with_plugin(tmp_path, "s0330decorate", PLUGIN_DECORATE)
    m = lg.mirror()
    made = lg.produce({"target": m.target("lunch"), "tags": {"add": ["auto"], "remove": ["food"]}}, lookup=m.lookup)
    refusal(made, se.Reason.NOTHING_TO_CHANGE)


def test_a_lineno_key_never_moves_the_edit_to_another_entry(tmp_path: Path) -> None:
    """A user's `lineno:` on the lunch claims the dinner's line: the lunch cannot be named by its place, and an edit
    of the dinner, if planned, edits the dinner's own text only."""
    dinner_line = MAIN.split("\n").index('2024-01-06 * "dinner"') + 1
    text = MAIN.replace('  memo: "x"\n', f'  memo: "x"\n  lineno: {dinner_line}\n')
    lg = Ledger.make(tmp_path, {"main.beancount": text})
    refusal(lg.produce(edit(lg, "lunch", narration="x")), se.Reason.NOT_EDITABLE)
    made = lg.produce(edit(lg, "dinner", narration="x"))
    if isinstance(made, sd.Produced):
        ((r,),) = (made.plan.edits,)
        assert isinstance(r, se.Replace)
        assert r.text == DINNER.replace('"dinner"', '"x"')
        assert text[r.span.start : r.span.end] == DINNER
    else:
        assert made.reason in (se.Reason.NOT_EDITABLE, se.Reason.TARGET_CHANGED), made


def test_rows_that_cannot_be_read_refuse_and_plan_nothing(tmp_path: Path) -> None:
    lg = Ledger.make(tmp_path)
    t = lg.target("lunch")
    refusal(lg.produce({"target": t, "narration": "x"}, lookup=lambda _: None), se.Reason.TARGETS_UNREAD)


def test_a_place_in_a_file_the_snapshot_does_not_hold_is_not_editable(tmp_path: Path) -> None:
    lg = Ledger.make(tmp_path)
    t = lg.target("lunch")
    found = targets.Found(1, t["base"], (str(tmp_path / "elsewhere.beancount"), 7), SHOWN)
    ref = targets.Ref(t["id"], t["content_hash"])
    made = lg.produce({"target": t, "narration": "x"}, lookup=lambda _: {ref: (found,)})
    refusal(made, se.Reason.NOT_EDITABLE)


def test_an_entry_in_an_encrypted_file_is_not_editable(tmp_path: Path) -> None:
    lg = Ledger.make(tmp_path)
    t = lg.target("lunch")
    gpg = str(tmp_path / "L" / "secret.beancount.gpg")
    lg.files[gpg] = b"not read"
    found = targets.Found(1, t["base"], (gpg, 7), SHOWN)
    ref = targets.Ref(t["id"], t["content_hash"])
    refusal(lg.produce({"target": t, "narration": "x"}, lookup=lambda _: {ref: (found,)}), se.Reason.NOT_EDITABLE)


SHOWN = targets.Shown("2024-01-05", "*", "Shop", "lunch", frozenset({"food"}), frozenset({"r1"}), {"memo": "x"})
"""The lunch as the rows show it (the fakes' rows below are refused before it is compared)."""


def _fake(ref: dict[str, str], found: targets.Found) -> targets.Lookup:
    key = targets.Ref(ref["id"], ref["content_hash"])
    return lambda _: {key: (found,)}


def test_rows_whose_digest_is_not_the_base_refuse_even_when_the_text_is_the_base(tmp_path: Path) -> None:
    """The generation's rows and the caller's base must agree (the rows name another state of the entry)."""
    lg = Ledger.make(tmp_path)
    t = lg.target("lunch")
    line = MAIN.split("\n").index('2024-01-05 * "Shop"   "lunch" #food ^r1 ; paid cash') + 1
    found = targets.Found(1, "f" * 64, (lg.root, line), SHOWN)
    refusal(lg.produce({"target": t, "narration": "x"}, lookup=_fake(t, found)), se.Reason.TARGET_CHANGED)


def test_rows_that_name_the_base_refuse_when_the_text_at_their_place_is_another_entry(tmp_path: Path) -> None:
    """The text at the rows' place must be the entry the caller read: here the dinner's line, not the lunch."""
    lg = Ledger.make(tmp_path)
    t = lg.target("lunch")
    dinner = MAIN.split("\n").index('2024-01-06 * "dinner"') + 1
    found = targets.Found(1, t["base"], (lg.root, dinner), SHOWN)
    refusal(lg.produce({"target": t, "narration": "x"}, lookup=_fake(t, found)), se.Reason.TARGET_CHANGED)


def test_a_line_only_a_lineno_key_claims_is_not_editable(tmp_path: Path) -> None:
    """A user's `lineno: 999` puts the lunch at line 999 in the file's parse; rows naming that place refuse."""
    text = MAIN.replace('  memo: "x"\n', '  memo: "x"\n  lineno: 999\n')
    lg = Ledger.make(tmp_path, {"main.beancount": text})
    entries, _, _ = parser.parse_string(text, lg.root)
    lunch = next(e for e in entries if isinstance(e, data.Transaction) and e.narration == "lunch")
    digest = entry_keys.digest(entry_keys.entry_key(lunch))
    ref = {"id": "x", "content_hash": "a" * 64, "base": digest}
    found = targets.Found(1, digest, (lg.root, 999), SHOWN)
    refusal(lg.produce({"target": ref, "narration": "y"}, lookup=_fake(ref, found)), se.Reason.NOT_EDITABLE)


def test_a_key_written_twice_on_one_entry_is_beancounts_error_and_refused(tmp_path: Path) -> None:
    text = MAIN.replace('  memo: "x"\n', '  memo: "x"\n  memo: "y"\n')
    lg = Ledger.make(tmp_path, {"main.beancount": text})
    refusal(lg.produce(edit(lg, meta=[{"set": "memo", "kind": "text", "value": "z"}])), se.Reason.NOT_WHOLE)


def test_found_of_rows_groups_by_ordinal_and_skips_other_shapes() -> None:
    ref = targets.Ref("i", "h" * 64)
    f = ("2024-01-05", "*", None, "n", '["t"]', "[]", "Assets:A", "1.50", "USD", 0)
    meta = '{"filename": "/f", "lineno": 3, "k": 1}'
    rows = [
        ("i", "h" * 64, 2, "d", meta, *f),
        ("i", "h" * 64, 2, "d", meta, *f[:6], "Assets:B", None, None, None),
        ("i", "h" * 64, 1, None, None, *f),
        ("j", "h" * 64, 5, "d", meta, *f),
        ("i", "h" * 64, "x", "d", "{}", *f),
        ("i", "h" * 64, 4, "d", '{"filename": "/f", "lineno": "3"}', *f),
        ("i", "h" * 64, 6, "d", meta, "2024-01-05", "*", None, None, '["t"]', "[]"),
        ("i", "h" * 64, 7, "d", meta, "2024-01-05", "*", None, "n", '["t", 1]', "[]"),
        ("i", "h" * 64, 8, "d", "[1]", *f),
        ("i", "h" * 64, 9, "d", meta, "2024-01-05", "*", None, "n", "[", "[]"),
        ("i", "h" * 64, 10, "d", meta, *f[:-1]),
        ("i", "h" * 64, 11, "d", meta, *f[:7], "x", "USD", 0),  # a posting's number that cannot be read
        ("i", "h" * 64, 11, "d", meta, *f),
        ("i", "h" * 64, 12, "d", meta, *f[:6], 5, "1", "USD", 0),  # an account that is not text
        ("i", "h" * 64, 13, "d", meta, *f[:9], "0"),  # an index that is not an integer
    ]
    leg = targets.ShownPosting(0, "Assets:A", Decimal("1.50"), "USD")
    shown = targets.Shown(
        "2024-01-05",
        "*",
        None,
        "n",
        frozenset({"t"}),
        frozenset(),
        {"filename": "/f", "lineno": 3, "k": 1},
        (leg,),
    )
    assert targets.found_of_rows(rows, [ref]) == {
        ref: (
            targets.Found(1, None, None, dataclasses.replace(shown, meta={})),
            targets.Found(
                2,
                "d",
                ("/f", 3),
                dataclasses.replace(shown, postings=(leg, targets.ShownPosting(None, "Assets:B", None, None))),
            ),
            targets.Found(4, "d", None, dataclasses.replace(shown, meta={"filename": "/f", "lineno": "3"})),
            targets.Found(5, "d", ("/f", 3), shown),  # another reference at the place the reference names (V2-1)
            targets.Found(6, "d", ("/f", 3), None),
            targets.Found(7, "d", ("/f", 3), None),
            targets.Found(8, "d", None, None),
            targets.Found(9, "d", ("/f", 3), None),
            targets.Found(10, "d", ("/f", 3), None),
            targets.Found(11, "d", ("/f", 3), None),
            targets.Found(12, "d", ("/f", 3), None),
            targets.Found(13, "d", ("/f", 3), None),
        )
    }


def test_found_of_rows_adds_every_other_transaction_at_a_named_place() -> None:
    """V2-1: a reference's rows, then every other loaded transaction standing at the written place they name (the same
    key digest and place), in the load's order; never one at another place with the same digest (twins), nor one whose
    digest is none (no written entry, or a place two parsed entries claim)."""
    ref = targets.Ref("i", "h" * 64)
    leg = ("Assets:A", "1", "USD", 0)
    f = ("2024-01-05", "*", None, "n", "[]", "[]", *leg)
    g = ("2024-02-05", "*", None, "n", "[]", "[]", *leg)
    at3 = '{"filename": "/f", "lineno": 3}'
    rows = [
        ("j", "k" * 64, 1, "d", at3, *g),  # another reference at the place: added
        ("i", "h" * 64, 2, "d", at3, *f),  # the reference's own
        ("t", "h" * 64, 3, "d", '{"filename": "/f", "lineno": 9}', *f),  # the same digest at another place
        ("u", "u" * 64, 4, None, at3, *g),  # no written entry named
        ("v", "v" * 64, 5, "e", at3, *g),  # another digest
        ("w", "w" * 64, 6, "d", '{"filename": "/g", "lineno": 3}', *g),  # another file
        ("x", "x" * 64, 7, "d", at3, "2024-03-05", "*", None, None, "[]", "[]", *leg),  # unreadable shown: as None
    ]
    shown = targets.Shown(
        "2024-01-05",
        "*",
        None,
        "n",
        frozenset(),
        frozenset(),
        {"filename": "/f", "lineno": 3},
        (targets.ShownPosting(0, "Assets:A", Decimal("1"), "USD"),),
    )
    assert targets.found_of_rows(rows, [ref]) == {
        ref: (
            targets.Found(1, "d", ("/f", 3), dataclasses.replace(shown, date="2024-02-05")),
            targets.Found(2, "d", ("/f", 3), shown),
            targets.Found(7, "d", ("/f", 3), None),
        )
    }
    assert targets.found_of_rows(rows[2:3], [targets.Ref("t", "h" * 64)]) == {
        targets.Ref("t", "h" * 64): (
            targets.Found(3, "d", ("/f", 9), dataclasses.replace(shown, meta={"filename": "/f", "lineno": 9})),
        )
    }


def test_the_sql_read_finds_what_the_mirrors_rows_give(tmp_path: Path) -> None:
    """`SqliteStore.referenced` on a real generation answers each reference as `found_of_rows` over all the rows does,
    the other transactions at its place included (V2-1: the series' later occurrences, found by key digest)."""
    from ledger_engine.fs.this_os import for_this_os
    from ledger_engine.ledger import overlay
    from ledger_engine.mirror.build import Built, build
    from ledger_engine.mirror.store import SqliteStore
    from tests.mirror.support import STAMP, TODAY

    lg = with_plugin(tmp_path, "s0330seriessql", PLUGIN_SERIES.replace("{variant}", "tag"))
    loaded = overlay.load(lg.root, {}, DESKTOP)
    assert isinstance(loaded, overlay.Loaded), loaded
    forget_plugins(lg.folder)
    m = lg.mirror()
    db = tmp_path / "gen-1.db"
    assert isinstance(build(loaded, str(db), TODAY, STAMP), Built)
    refs = {targets.Ref(r["transaction_id"], r["transaction_content_hash"]) for r in m.rows}
    first = m.target("lunch", 0)
    asked = [targets.Ref(first["id"], first["content_hash"])]
    with for_this_os().open_dir(str(tmp_path)) as d:
        assert SqliteStore().referenced(d, db.name, asked) == m.lookup(asked)
        assert SqliteStore().referenced(d, db.name, refs) == m.lookup(refs)
    got = m.lookup(asked)
    assert got is not None
    assert len(got[asked[0]]) == 3  # the January row and the two later occurrences


def test_a_row_at_the_place_whose_shown_fields_cannot_be_read_refuses(tmp_path: Path) -> None:
    """INV-22: another loaded transaction at the entry's place that cannot be read refuses, never passes unseen."""
    lg = Ledger.make(tmp_path)
    t = lg.target("lunch")
    line = MAIN.split("\n").index('2024-01-05 * "Shop"   "lunch" #food ^r1 ; paid cash') + 1
    key = targets.Ref(t["id"], t["content_hash"])
    own = targets.Found(1, t["base"], (lg.root, line), SHOWN)
    other = targets.Found(2, t["base"], (lg.root, line), None)
    made = lg.produce({"target": t, "narration": "x"}, lookup=lambda _: {key: (own, other)})
    refusal(made, se.Reason.TARGETS_UNREAD)


def test_a_set_that_shows_a_tag_the_plugin_hides_is_refused(tmp_path: Path) -> None:
    """V2-3 (the verifier's mutant killer): `Plugged.allows`'s `set` branch must hold the names the plugin hides; a
    `set` naming `#food`, which the plugin takes away, would be planned with `#food` still hidden."""
    lg = with_plugin(tmp_path, "s0330decorateset", PLUGIN_DECORATE)
    m = lg.mirror()
    made = lg.produce(
        {"target": m.target("lunch"), "narration": "n", "tags": {"set": ["auto", "food", "x"]}}, lookup=m.lookup
    )
    assert refusal(made, se.Reason.NOT_EDITABLE).detail == txn_batch.GIVEN


def test_a_row_whose_shown_fields_cannot_be_read_refuses_and_plans_nothing(tmp_path: Path) -> None:
    lg = Ledger.make(tmp_path)
    t = lg.target("lunch")
    line = MAIN.split("\n").index('2024-01-05 * "Shop"   "lunch" #food ^r1 ; paid cash') + 1
    found = targets.Found(1, t["base"], (lg.root, line), None)
    refusal(lg.produce({"target": t, "narration": "x"}, lookup=_fake(t, found)), se.Reason.TARGETS_UNREAD)


# ---- refusals -----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("key", sorted(txn_batch.IDENTITY_KEYS))
def test_an_identity_key_is_never_set_or_removed(tmp_path: Path, key: str) -> None:
    lg = Ledger.make(tmp_path)
    refusal(lg.produce(edit(lg, meta=[{"set": key, "kind": "text", "value": "v"}])), se.Reason.IDENTITY_KEY)
    refusal(lg.produce(edit(lg, meta=[{"remove": key}])), se.Reason.IDENTITY_KEY)


def test_an_identity_key_already_on_the_entry_passes_through_byte_for_byte(tmp_path: Path) -> None:
    text = MAIN.replace('  memo: "x"\n', '  memo: "x"\n  import-key: "k1 k2"\n  id: 42\n')
    lg = Ledger.make(tmp_path, {"main.beancount": text})
    assert lg.after(edit(lg, narration="n")) == text.replace('"lunch"', '"n"', 1)


BAD: list[tuple[str, dict[str, Any]]] = [
    ("no field", {}),
    ("an unknown field", {"amount": "1"}),
    ("a bad date", {"date": "2024-02-30"}),
    ("a date of another shape", {"date": "2024/02/01"}),
    ("a flag Beancount does not read", {"flag": "x"}),
    ("a two-character flag", {"flag": "**"}),
    ("a payee with a line break", {"payee": "a\nb"}),
    ("a narration with a bidi override", {"narration": "a‮b"}),
    ("a null narration", {"narration": None}),
    ("a tag of another alphabet", {"tags": {"add": ["a b"]}}),
    ("a tag twice", {"tags": {"add": ["a", "a"]}}),
    ("a tag added and removed", {"tags": {"add": ["a"], "remove": ["a"]}}),
    ("set with add", {"tags": {"set": ["a"], "add": ["b"]}}),
    ("tags not an object", {"links": ["a"]}),
    ("a key Beancount does not read", {"meta": [{"set": "K", "kind": "text", "value": "v"}]}),
    ("a one-letter key", {"meta": [{"set": "k", "kind": "text", "value": "v"}]}),
    ("a location key", {"meta": [{"set": "lineno", "kind": "number", "value": "1"}]}),
    ("a key set and removed", {"meta": [{"set": "kk", "kind": "text", "value": "v"}, {"remove": "kk"}]}),
    ("an unknown kind", {"meta": [{"set": "kk", "kind": "list", "value": "v"}]}),
    ("a number that is not plain", {"meta": [{"set": "kk", "kind": "number", "value": "1e3"}]}),
    ("a negative zero", {"meta": [{"set": "kk", "kind": "number", "value": "-0"}]}),
    ("a bool that is not TRUE or FALSE", {"meta": [{"set": "kk", "kind": "bool", "value": "true"}]}),
    ("a commodity that is not one", {"meta": [{"set": "kk", "kind": "commodity", "value": "Assets:Cash"}]}),
    ("a commodity Beancount reads as true", {"meta": [{"set": "kk", "kind": "commodity", "value": "TRUE"}]}),
    ("a commodity Beancount reads as none", {"meta": [{"set": "kk", "kind": "commodity", "value": "NULL"}]}),
    ("an account that is not one", {"meta": [{"set": "kk", "kind": "account", "value": "EUR"}]}),
    ("an account under an unknown root", {"meta": [{"set": "kk", "kind": "account", "value": "Foo:Bar"}]}),
    ("an amount without a commodity", {"meta": [{"set": "kk", "kind": "amount", "value": "10"}]}),
    ("a date value of another shape", {"meta": [{"set": "kk", "kind": "date", "value": "2024/01/01"}]}),
    ("a text value with a control", {"meta": [{"set": "kk", "kind": "text", "value": "a\x07"}]}),
]


@pytest.mark.parametrize(("why", "fields"), BAD, ids=[b[0] for b in BAD])
def test_a_request_that_is_not_an_edit_is_refused_and_nothing_planned(
    tmp_path: Path, why: str, fields: dict[str, Any]
) -> None:
    lg = Ledger.make(tmp_path)
    refusal(lg.produce(edit(lg, **fields)), se.Reason.BAD_REQUEST)


@pytest.mark.parametrize(
    "request_",
    [
        {},
        {"edits": []},
        {"edits": "x"},
        {"edits": [{"target": {"id": "1", "content_hash": "a" * 64}, "narration": "x"}]},
        {"edits": [{"target": {"id": 1, "content_hash": "a" * 64, "base": "b" * 64}, "narration": "x"}]},
        {"edits": [{"target": {"id": "1", "content_hash": "A" * 64, "base": "b" * 64}, "narration": "x"}]},
        {"edits": [{"target": {"id": "1", "content_hash": "a" * 64, "base": "zz"}, "narration": "x"}]},
        {"edits": [{"target": {"id": "1", "content_hash": "a" * 64, "base": 5}, "narration": "x"}]},
        {"edits": [{"narration": "x"}]},
        {"edits": [], "more": 1},
    ],
)
def test_a_request_of_another_shape_is_refused(tmp_path: Path, request_: dict[str, Any]) -> None:
    lg = Ledger.make(tmp_path)
    made = txn_batch.produce(se.Snapshot(lg.files), request_, lg.root, lambda _: {})
    refusal(made, se.Reason.BAD_REQUEST)


@pytest.mark.parametrize(
    ("text", "fields"),
    [
        (MAIN.replace('  memo: "x"\n', '  memo: "x"\n  #onaline\n'), {"tags": {"remove": ["onaline"]}}),
        ("pushtag #trip\n" + MAIN + "poptag #trip\n", {"tags": {"remove": ["trip"]}}),
        ('pushmeta trip: "x"\n' + MAIN + "popmeta trip:\n", {"meta": [{"remove": "trip"}]}),
    ],
    ids=["a tag on a line of its own", "a pushed tag", "a pushed key"],
)
def test_a_name_or_key_not_written_where_the_splice_reaches_is_refused_first(
    tmp_path: Path, text: str, fields: dict[str, Any]
) -> None:
    lg = Ledger.make(tmp_path, {"main.beancount": text})
    refusal(lg.produce(edit(lg, **fields)), se.Reason.NOT_EDITABLE)


@pytest.mark.parametrize(
    ("text", "fields"),
    [
        ("pushtag #food\n" + MAIN + "poptag #food\n", {"tags": {"remove": ["food"]}}),
        ('pushmeta memo: "pushed"\n' + MAIN + "popmeta memo:\n", {"meta": [{"remove": "memo"}]}),
        ("pushtag #food\n" + MAIN + "poptag #food\n", {"tags": {"set": ["x"]}}),
    ],
    ids=["a tag", "a key", "a tag by a whole set"],
)
def test_a_name_or_key_written_and_also_pushed_is_refused_first_when_removed(
    tmp_path: Path, text: str, fields: dict[str, Any]
) -> None:
    """V4 (F4): the push would keep it; refused before planning, never left to the contract's diff."""
    lg = Ledger.make(tmp_path, {"main.beancount": text})
    assert refusal(lg.produce(edit(lg, **fields)), se.Reason.NOT_EDITABLE).detail.endswith(txn_batch.PUSHED_TOO)


def test_a_written_name_is_removed_when_a_push_elsewhere_does_not_cover_it(tmp_path: Path) -> None:
    text = "pushtag #food\n" + HEAD + "poptag #food\n" + MAIN.removeprefix(HEAD)
    lg = Ledger.make(tmp_path, {"main.beancount": text})
    new = lg.after(edit(lg, tags={"remove": ["food"]}, meta=[{"remove": "memo"}]))
    assert new == text.replace(" #food ^r1", " ^r1").replace('  memo: "x"\n', "")


PUSHES = (
    HEAD
    + "pushtag #a\n"
    + "".join(f'2024-02-{d:02} * "t{d}" #a #x\n  memo: "m"\n  Expenses:Food  1 USD\n  Assets:Cash\n\n' for d in (1, 2))
    + 'pushmeta memo: "p"\npushtag #b\n'
    + "".join(f'2024-02-{d:02} * "t{d}" #b #x\n  memo: "m"\n  Expenses:Food  1 USD\n  Assets:Cash\n\n' for d in (3, 4))
    + "poptag #a\npopmeta memo:\n"
    + "".join(
        f'2024-02-{d:02} * "t{d}" #a #b #x\n  memo: "m"\n  Expenses:Food  1 USD\n  Assets:Cash\n\n' for d in (5, 6)
    )
    + "poptag #b\n"
    + "".join(f'2024-02-{d:02} * "t{d}" #b #x\n  memo: "m"\n  Expenses:Food  1 USD\n  Assets:Cash\n' for d in (7,))
)
"""A file whose entries stand in every push state: #a; #a and #b with a pushed memo; #b only; none."""


def test_the_push_probe_of_many_lines_reads_as_one_probe_per_line(tmp_path: Path) -> None:
    """V2-2: `source_edit.pushed` with `among` probes every line in one parse; each answer is the one a probe of that
    line alone gives (a fresh snapshot each), in every push state."""
    lg = Ledger.make(tmp_path, {"main.beancount": PUSHES})
    entries, errors, _ = parser.parse_string(PUSHES, lg.root)
    assert not errors, errors
    lines = [e.meta["lineno"] for e in entries if isinstance(e, data.Transaction)]
    assert len(lines) == 7
    alone = {n: se.pushed(se.Snapshot(lg.files), lg.root, n) for n in lines}
    shared = se.Snapshot(lg.files)
    together = {n: se.pushed(shared, lg.root, n, among=lines) for n in reversed(lines)}
    assert together == alone
    answers = {n: a for n, a in alone.items() if not isinstance(a, se.Refusal)}
    assert {n: (sorted(t), sorted(k)) for n, (t, k) in answers.items()} == {
        lines[0]: (["a"], []),
        lines[1]: (["a"], []),
        lines[2]: (["a", "b"], ["memo"]),
        lines[3]: (["a", "b"], ["memo"]),
        lines[4]: (["b"], []),
        lines[5]: (["b"], []),
        lines[6]: ([], []),
    }


def test_a_line_the_parser_cannot_tell_from_the_probe_or_the_file_lacks_refuses(tmp_path: Path) -> None:
    """The probe's answer is the one transaction shaped as the probe at its line: an entry written exactly as the probe
    whose `lineno:` key claims that line makes two, refused (`insert_in_push_region`), never one of them taken; a
    later entry's `lineno:` key that is not probe-shaped changes nothing; a line the file lacks refuses."""
    lg = Ledger.make(tmp_path, {"main.beancount": PUSHES})
    entries, _, _ = parser.parse_string(PUSHES, lg.root)
    line = next(e.meta["lineno"] for e in entries if isinstance(e, data.Transaction) and e.narration == "t3")
    same = PUSHES.replace("poptag #b\n", f'poptag #b\n1970-01-01 txn "probe"\n  lineno: {line}\n', 1)
    other = PUSHES.replace("poptag #b\n", f'poptag #b\n1970-01-01 txn "other"\n  lineno: {line}\n', 1)
    for text, want in ((same, None), (other, (["a", "b"], ["memo"]))):
        path = str(tmp_path / "L" / "main.beancount")
        got = se.pushed(se.Snapshot({path: text.encode()}), path, line)
        if want is None:
            refusal_of_push(got)
        else:
            assert not isinstance(got, se.Refusal), got
            assert (sorted(got[0]), sorted(got[1])) == want
    refusal_of_push(se.pushed(se.Snapshot(lg.files), lg.root, 10_000))


def refusal_of_push(got: object) -> None:
    assert isinstance(got, se.Refusal), got
    assert got.reason is se.Reason.PUSH_REGION, got


def test_a_bulk_removal_near_a_push_probes_each_file_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """V2-2 (verifier round 2, Medium): removing a tag from many entries of a file holding `pushtag` parses the file's
    text for the probes once, never once per entry (which made a bulk removal quadratic); the outcome is unchanged:
    the entries outside the push lose `#x`, the ones a push gives `#x` too are refused."""
    lg = Ledger.make(tmp_path, {"main.beancount": PUSHES})
    probes: list[int] = []
    real = se.port.parse_string

    def counting(text: bytes, *args: Any, **kwargs: Any) -> Any:
        if b'"probe"' in text:
            probes.append(1)
        return real(text, *args, **kwargs)

    monkeypatch.setattr(se.port, "parse_string", counting)
    m = lg.mirror()
    names = [f"t{d}" for d in range(1, 8)]
    made = lg.produce(*({"target": m.target(n), "tags": {"remove": ["x"]}} for n in names), lookup=m.lookup)
    assert isinstance(made, sd.Produced), made
    assert len(made.plan.edits) == 7
    assert len(probes) == 1, probes
    probes.clear()
    pushed_x = PUSHES.replace("pushtag #b\n", "pushtag #b\npushtag #x\n").replace(
        "poptag #b\n", "poptag #x\npoptag #b\n"
    )
    (tmp_path / "two").mkdir()
    lg2 = Ledger.make(tmp_path / "two", {"main.beancount": pushed_x})
    m2 = lg2.mirror()
    made = lg2.produce(*({"target": m2.target(n), "tags": {"remove": ["x"]}} for n in names), lookup=m2.lookup)
    assert refusal(made, se.Reason.NOT_EDITABLE).detail.endswith(txn_batch.PUSHED_TOO)
    assert len(probes) == 1, probes


@pytest.mark.parametrize("key", ["document", "document1", "documents"])
def test_a_document_key_is_never_set_or_removed_here(tmp_path: Path, key: str) -> None:
    """Q1: a `document*` key is an attach or a detach, `doc.txn-attach`'s (TS29), with its own gate."""
    lg = Ledger.make(tmp_path)
    for op in ({"set": key, "kind": "text", "value": "a.pdf"}, {"remove": key}):
        made = lg.produce(edit(lg, "dinner", meta=[op]))
        assert refusal(made, se.Reason.BAD_REQUEST).detail == txn_batch.DOCUMENT_RULE


def test_inside_a_pushtag_region_other_fields_are_edited_and_the_pushed_tag_stays_unwritten(tmp_path: Path) -> None:
    text = "pushtag #trip\n" + MAIN + "poptag #trip\n"
    lg = Ledger.make(tmp_path, {"main.beancount": text})
    assert lg.after(edit(lg, narration="n", tags={"add": ["trip", "x"]})) == text.replace(
        '"lunch" #food ^r1', '"lunch" #food ^r1 #x'
    ).replace('"lunch"', '"n"', 1)


def test_inside_a_pushmeta_region_a_key_is_set_and_written_on_the_entry(tmp_path: Path) -> None:
    text = 'pushmeta trip: "x"\n' + MAIN + "popmeta trip:\n"
    lg = Ledger.make(tmp_path, {"main.beancount": text})
    new = lg.after(edit(lg, "dinner", meta=[{"set": "trip", "kind": "text", "value": "y"}]))
    assert new == text.replace('* "dinner"\n', '* "dinner"\n  trip: "y"\n')


def test_mixed_line_endings_in_the_entry_are_refused(tmp_path: Path) -> None:
    text = MAIN.replace('* "dinner"\n', '* "dinner"\r\n')
    lg = Ledger.make(tmp_path, {"main.beancount": text.encode()})
    refusal(lg.produce(edit(lg, "dinner", narration="x")), se.Reason.NOT_EDITABLE)


# ---- whole-entry edits only (R2-T15; BL-0471 (2)'s must-not-pass) -------------------------------------------------


def test_every_plan_the_producer_returns_is_whole_entry_edits(tmp_path: Path) -> None:
    lg = Ledger.make(tmp_path)
    made = lg.produce(edit(lg, narration="a"), edit(lg, "buy", date="2024-01-09"))
    assert isinstance(made, sd.Produced), made
    snapshot = se.Snapshot(lg.files)
    assert txn_batch.whole_entry_only(snapshot, made.plan) is None
    for e in made.plan.edits:
        assert isinstance(e, se.Replace)
        assert se.locate(snapshot, e.span.target) == e.span


def _narrowed(lg: Ledger, how: str) -> se.EditPlan:
    snapshot = se.Snapshot(lg.files)
    lunch = lg.files[lg.root].decode().split("\n").index('2024-01-05 * "Shop"   "lunch" #food ^r1 ; paid cash') + 1
    dinner = lg.files[lg.root].decode().split("\n").index('2024-01-06 * "dinner"') + 1
    a = se.locate(snapshot, se.Target(lg.root, lunch, datetime.date(2024, 1, 5), "txn"))
    b = se.locate(snapshot, se.Target(lg.root, dinner, datetime.date(2024, 1, 6), "txn"))
    assert isinstance(a, se.Span)
    assert isinstance(b, se.Span)
    edits: list[se.Edit]
    match how:
        case "token":
            token = se.replace_token(
                snapshot, a, lunch + 5, AccountName("Assets:Cash"), AccountName("Liabilities:Card")
            )
            assert isinstance(token, se.ReplaceToken), token
            edits = [token]
        case "narrowed replace":
            edits = [se.Replace(dataclasses.replace(a, start=a.start + 1), LUNCH[1:])]
        case "narrowed delete":
            edits = [se.Delete(dataclasses.replace(a, end=a.end - 1))]
        case "joined":
            edits = [se.Replace(dataclasses.replace(a, stop=b.stop, end=b.end), DINNER)]
        case _:
            edits = [se.Restore(lg.root, snapshot.hashes[lg.root], a.start, a.start + 10, LUNCH[:10], "x", ())]
    return se.EditPlan.of(snapshot, {lg.root}, edits)


@pytest.mark.parametrize("how", ["token", "narrowed replace", "narrowed delete", "joined", "restore"])
def test_must_not_pass_an_edit_narrower_than_its_entry_or_joining_two(tmp_path: Path, how: str) -> None:
    """BL-0471 (2): the undo's tie rule needs every recorded splice to be its producer's whole edit range."""
    lg = Ledger.make(tmp_path)
    got = txn_batch.whole_entry_only(se.Snapshot(lg.files), _narrowed(lg, how))
    assert got is not None
    assert got.reason is se.Reason.NOT_WHOLE, got


def test_whole_entry_edits_and_inserts_pass_the_check(tmp_path: Path) -> None:
    lg = Ledger.make(tmp_path)
    snapshot = se.Snapshot(lg.files)
    lunch = MAIN.split("\n").index('2024-01-05 * "Shop"   "lunch" #food ^r1 ; paid cash') + 1
    a = se.locate(snapshot, se.Target(lg.root, lunch, datetime.date(2024, 1, 5), "txn"))
    assert isinstance(a, se.Span)
    insert = se.route_insert(snapshot, DINNER, lg.root)
    assert isinstance(insert, se.Insert)
    plan = se.EditPlan.of(snapshot, {lg.root}, [se.Delete(a), insert])
    assert txn_batch.whole_entry_only(snapshot, plan) is None


# ---- the registry and the undo -------------------------------------------------------------------------------------


def test_the_shipped_producers_are_exactly_the_built_mutators() -> None:
    assert {
        "txn.add": txn_add.produce,
        "data.undo": undo.produce,
        "txn.batch": preview.Resolving(txn_batch.produce),
    } == preview.PRODUCERS


def test_a_saved_edit_is_undone_to_the_exact_bytes(tmp_path: Path) -> None:
    lg = Ledger.make(tmp_path)
    out = lg.prepare(edit(lg, narration="n", meta=[{"remove": "memo"}]))
    record = {
        "change_id": "c" * 32,
        "files": [
            {
                "path": f.path,
                "pre_sha": f.pre,
                "post_sha": f.post,
                "splices": [
                    {"start": s.start, "end": s.end, "old": s.old, "new": s.new, "at": s.at} for s in f.splices
                ],
            }
            for f in out.files
        ],
    }
    after = {**lg.files, **{f.path: f.text.encode() for f in out.files}}
    made = undo.produce(se.Snapshot(after), {"change": record, "later": []}, lg.root)
    assert isinstance(made, sd.Produced), made
    back = contract.prepare(after, made, lg.root, Counter(), DESKTOP)
    assert isinstance(back, contract.Prepared), back
    assert {f.path: f.text.encode() for f in back.files} == {lg.root: lg.files[lg.root]}


# ---- the D1 write corpus ------------------------------------------------------------------------------------------


def first_written(current: Mapping[str, bytes]) -> tuple[str, data.Transaction] | None:
    """The case's first transaction in the root's include order, as written (a file's parse)."""
    for path, b in current.items():
        for e in parser.parse_string(b.decode(), path)[0]:
            if isinstance(e, data.Transaction):
                return path, e
    return None


def corpus_case(case: str, tmp_path: Path) -> str:
    """`edited` when the case's first written transaction was edited and checked against Beancount; `none` when the
    case has no transaction; `not editable` when it is in a file Finzytrack does not edit (an `.asc` name, ADR-0059)
    and the producer refuses it so (counted, never skipped silently)."""
    case_dir = tmp_path / "case"
    shutil.copytree(CORPUS / case, case_dir, ignore=shutil.ignore_patterns("__pycache__"))
    suffixes = (*SUFFIXES, ".asc")  # every file the load reads (the stamp's set)
    current = {str(p): p.read_bytes() for p in sorted(case_dir.rglob("*")) if p.is_file() and p.name.endswith(suffixes)}
    root = str(case_dir / "main.beancount")
    current = {root: current.pop(root), **current}
    found = first_written(current)
    forget_plugins(case_dir)
    m = mirror_of(root, {p: b for p, b in current.items() if not p.endswith(".asc")})  # the overlay reads it
    forget_plugins(case_dir)
    if found is None:
        return "none"
    path, written = found
    digest = entry_keys.digest(entry_keys.entry_key(written))
    rows = [r for r in m.rows if r["transaction_key_digest"] == digest]
    assert rows, case
    target = {"id": rows[0]["transaction_id"], "content_hash": rows[0]["transaction_content_hash"], "base": digest}
    request = {
        "edits": [
            {
                "target": target,
                "narration": "s0330 edited",
                "tags": {"add": ["s0330"]},
                "meta": [{"set": "s0330-note", "kind": "text", "value": "n"}],
            }
        ]
    }
    made = txn_batch.produce(se.Snapshot(current), request, root, m.lookup)
    if path.endswith(".asc"):
        assert isinstance(made, se.Refusal), (case, made)
        assert made.reason is se.Reason.NOT_EDITABLE, (case, made)
        return "not editable"
    assert isinstance(made, sd.Produced), (case, made)
    base = baseline(root)
    forget_plugins(case_dir)
    out = contract.prepare(current, made, root, base, DESKTOP)
    forget_plugins(case_dir)
    assert isinstance(out, contract.Prepared), (case, out)
    files = {f.path: f.text for f in out.files}
    assert set(files) == {path}, case
    assert strip_entries(out.new_errors) == oracle_new_errors(case_dir, tmp_path / "errors", files), case
    old_entries = parser.parse_string(current[path].decode(), path)[0]
    new_entries = parser.parse_string(files[path], path)[0]
    old_keys = Counter(entry_keys.entry_key(e) for e in old_entries) - Counter([entry_keys.entry_key(written)])
    edited = [e for e in new_entries if isinstance(e, data.Transaction) and e.narration == "s0330 edited"]
    assert len(edited) == 1, case
    (e,) = edited
    assert "s0330" in e.tags, case
    assert e.meta["s0330-note"] == "n", case
    assert [p._replace(meta=None) for p in e.postings] == [p._replace(meta=None) for p in written.postings], case
    assert Counter(entry_keys.entry_key(x) for x in new_entries if x is not e) == old_keys, case
    loaded = loader.load_file(str((tmp_path / "errors") / Path(root).relative_to(case_dir)))
    forget_plugins(tmp_path / "errors")
    assert any(isinstance(x, data.Transaction) and x.narration == "s0330 edited" for x in loaded[0]), case
    return "edited"


def test_the_d1_corpus_first_transactions_are_edited_as_beancount_reads_them(
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    """Every `load` case of the D1 write corpus (no parametrize: a case cannot be switched off by an empty list); the
    counts are the population recorded in the S0330 journal's Hand-off."""
    failures: list[str] = []
    outcomes: Counter[str] = Counter()
    for case in LOAD_CASES:
        try:
            outcomes[corpus_case(case, tmp_path_factory.mktemp(case))] += 1
        except AssertionError as err:
            failures.append(f"{case}: {err}")
    assert failures == []
    assert len(LOAD_CASES) == 17
    assert outcomes == {"edited": 14, "none": 2, "not editable": 1}  # asc-plain; documents, duplicate-include
