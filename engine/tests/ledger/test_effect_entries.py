"""The entries every plan adds, removes or changes (protocol v6, S0268; BL-0401's engine half; shared-layer §2.4 item 1,
§3.3; `ledger_engine.ledger.core.effect.entries`), through the contract's prepare with a real published mirror as the
baseline (`mirror.build`, read back by `SqliteStore.booked`).

The list is exact or absent: exactly the plan's intended entries (never an untargeted copy, a neighbour or an entry
Beancount derives), each removed or changed entry with its values before from the baseline generation at its place, and
null when it cannot be told exactly (a non-transaction touched, a change the table does not show, an undo's removed and
added rows that show the same, no baseline rows; a list too large for the change's record is the protocol's and the
sidecar's, `test_preview_ops.py` and the backend's `test_records.py`): the owner's answers of 2026-12-08 (journal S0268,
policies 1 to 4). The D1 corpus runs at the end against Beancount's own loads of a copy before and after.
"""

from __future__ import annotations

import dataclasses
import datetime
import itertools
import shutil
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from beancount import loader
from beancount.core import data
from beancount.parser import parser

from ledger_engine.fs.this_os import for_this_os
from ledger_engine.kernel import booked as bk
from ledger_engine.kernel import values
from ledger_engine.ledger import contract, overlay
from ledger_engine.ledger.core import effect, entry_keys, txn_add, undo
from ledger_engine.ledger.core import semantic_diff as sd
from ledger_engine.ledger.core import source_edit as se
from ledger_engine.ledger.policy import DESKTOP
from ledger_engine.mirror.build import Built, build
from ledger_engine.mirror.store import SqliteStore
from tests.ledger import producer as pr
from tests.ledger.contract_support import (
    CORPUS,
    DINNER,
    LOAD_CASES,
    LUNCH,
    MAIN,
    SUFFIXES,
    at,
    baseline,
    forget_plugins,
)
from tests.mirror.support import STAMP, TODAY

pytestmark = [
    pytest.mark.inv("INV-01"),
    pytest.mark.inv("INV-02"),
    pytest.mark.inv("INV-22"),
    pytest.mark.inv("INV-32"),
]

D = datetime.date
Leg = effect.Leg
_dbs = itertools.count(1)


def ledger(tmp_path: Path, text: str = MAIN, files: Mapping[str, str] | None = None) -> tuple[str, dict[str, bytes]]:
    folder = tmp_path / f"L{next(_dbs)}"
    folder.mkdir()
    texts = {"main.beancount": text, **(files or {})}
    for name, body in texts.items():
        (folder / name).write_bytes(body.encode())
    root = str(folder / "main.beancount")
    return root, {str(folder / n): (folder / n).read_bytes() for n in texts if n.endswith(".beancount")}


def published(root: str, where: Path) -> Path:
    """The mirror generation of the disk as it is (the overlay load with no candidate, as the open publishes it)."""
    loaded = overlay.load(root, {}, DESKTOP)
    assert isinstance(loaded, overlay.Loaded), loaded
    where.mkdir(parents=True, exist_ok=True)
    out = where / f"gen-{next(_dbs)}.db"
    assert isinstance(build(loaded, str(out), TODAY, STAMP), Built)
    return out


def read_booked(db: Path, digests: frozenset[str]) -> bk.Baseline | None:
    with for_this_os().open_dir(str(db.parent)) as d:
        return SqliteStore().booked(d, db.name, digests)


def produced(current: Mapping[str, bytes], requests: list[pr.Request]) -> sd.Produced:
    out = pr.produce(se.Snapshot(current), requests)
    assert isinstance(out, sd.Produced), out
    return out


def listed(
    tmp_path: Path,
    root: str,
    current: Mapping[str, bytes],
    plan: list[pr.Request] | sd.Produced,
    *,
    doctor: Any = None,
) -> tuple[effect.Entry, ...] | None:
    """The entries prepare lists for the plan, with the baseline read from a real generation of the disk as it is
    (`doctor` may change what was read, as a bug in the read would)."""
    p = plan if isinstance(plan, sd.Produced) else produced(current, plan)
    folder = Path(root).parent
    db = published(root, tmp_path / f"cache{next(_dbs)}")
    forget_plugins(folder)
    booked = read_booked(db, effect.wanted(p.intent))
    if doctor is not None:
        booked = doctor(booked)
    out = contract.prepare(current, p, root, baseline(root), DESKTOP, booked=booked)
    forget_plugins(folder)
    assert isinstance(out, contract.Prepared), out
    return out.entries


def parsed_at(current: Mapping[str, bytes], path: str, line: int) -> data.Transaction:
    entries, _, _ = parser.parse_string(current[path].decode(), path)
    (found,) = [e for e in entries if e.meta["lineno"] == line]
    assert isinstance(found, data.Transaction)
    return found


def key_digest(current: Mapping[str, bytes], path: str, line: int) -> str:
    return entry_keys.digest(entry_keys.entry_key(parsed_at(current, path, line)))


def loaded_hash(root: str, path: str, line: int) -> str:
    """Independent of the mirror: Beancount's own loader, the one transaction at the place, its content hash."""
    entries, _, _ = loader.load_file(root)
    forget_plugins(Path(root).parent)
    (found,) = [
        e for e in entries if isinstance(e, data.Transaction) and (e.meta["filename"], e.meta["lineno"]) == (path, line)
    ]
    return values.content_hash(found)


LUNCH_LEGS = (Leg("Expenses:Food", "10.50", "USD"), Leg("Assets:Cash", "-10.50", "USD"))
LUNCH_TEXT = '2024-01-05 * "Shop" "lunch"\n  Expenses:Food  10.50 USD\n  Assets:Cash  -10.50 USD\n'


def written(tmp_path: Path, root: str, files: Sequence[contract.PlannedFile]) -> tuple[str, dict[str, bytes]]:
    """The candidate written over a copy of the ledger's folder; its root and snapshot."""
    src = Path(root).parent
    dst = tmp_path / f"W{next(_dbs)}"
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__"))
    for f in files:
        (dst / Path(f.path).relative_to(src)).write_bytes(f.text.encode())
    new_root = str(dst / Path(root).name)
    current = {str(p): p.read_bytes() for p in sorted(dst.rglob("*")) if p.is_file() and p.name.endswith(SUFFIXES)}
    current = {new_root: current.pop(new_root), **current}
    return new_root, current


def record(old_root: str, new_root: str, files: Sequence[contract.PlannedFile], change_id: str) -> dict[str, Any]:
    """The trail's record of a saved plan, as W2c sends it to the undo (`core.undo`'s request), with the paths of
    the copy it was written to."""
    src, dst = Path(old_root).parent, Path(new_root).parent
    return {
        "change_id": change_id,
        "files": [
            {
                "path": str(dst / Path(f.path).relative_to(src)),
                "pre_sha": f.pre,
                "post_sha": f.post,
                "splices": [
                    {"start": s.start, "end": s.end, "old": s.old, "new": s.new, "at": s.at} for s in f.splices
                ],
            }
            for f in files
        ],
    }


def prepared(root: str, current: Mapping[str, bytes], plan: sd.Produced) -> contract.Prepared:
    out = contract.prepare(current, plan, root, baseline(root), DESKTOP)
    forget_plugins(Path(root).parent)
    assert isinstance(out, contract.Prepared), out
    return out


def undo_of(
    tmp_path: Path, root: str, current: Mapping[str, bytes], plan: sd.Produced
) -> tuple[str, dict[str, bytes], sd.Produced]:
    """The plan saved (written to a copy), then the undo of it planned on that copy: its root, snapshot and plan."""
    done = prepared(root, current, plan)
    new_root, now = written(tmp_path, root, done.files)
    made = undo.produce(se.Snapshot(now), {"change": record(root, new_root, done.files, "c1"), "later": []}, new_root)
    assert isinstance(made, sd.Produced), made
    return new_root, now, made


# ---- removed --------------------------------------------------------------------------------------------------------


def test_a_delete_lists_the_removed_transaction_as_the_mirror_booked_it(tmp_path: Path) -> None:
    """The dinner's cash leg is left out in the text: the list shows the amount Beancount filled in (-4.00 USD), the
    mirror's content hash, and the digest of its key before."""
    root, current = ledger(tmp_path)
    out = listed(tmp_path, root, current, [pr.DeleteReq(at(DINNER, root))])
    assert out == (
        effect.Entry(
            change="removed",
            key_digest=key_digest(current, root, 10),
            content_hash=loaded_hash(root, root, 10),
            date=D(2024, 1, 6),
            flag="*",
            payee="Shop",
            narration="dinner",
            tags=(),
            links=(),
            postings=(Leg("Expenses:Food", "4.00", "USD"), Leg("Assets:Cash", "-4.00", "USD")),
            old=None,
        ),
    )


def test_of_two_identical_transactions_the_removed_one_is_read_at_its_own_place(tmp_path: Path) -> None:
    """Must not pass: the old values of another entry with the same text. Both copies have one key digest; the read
    is doctored so the kept copy's row carries another hash, as a mirror would if the two differed only in what the
    key leaves out: the deleted one's place decides."""
    root, current = ledger(tmp_path, MAIN + "\n" + LUNCH_TEXT)
    lines = [
        e.meta["lineno"]
        for e in parser.parse_string(current[root].decode(), root)[0]
        if isinstance(e, data.Transaction)
    ]
    assert sorted(lines) == [6, 10, 17]

    def mark_the_copy(found: bk.Baseline | None) -> bk.Baseline | None:
        assert found is not None
        return {
            k: tuple(
                dataclasses.replace(b, content_hash="f" * 64) if b.place is not None and b.place.line == 6 else b
                for b in v
            )
            for k, v in found.items()
        }

    out = listed(
        tmp_path, root, current, [pr.DeleteReq(se.Target(root, 17, D(2024, 1, 5), "txn"))], doctor=mark_the_copy
    )
    assert out is not None
    (e,) = out
    assert (e.change, e.content_hash, e.postings) == ("removed", loaded_hash(root, root, 17), LUNCH_LEGS)
    out = listed(tmp_path, root, current, [pr.DeleteReq(at(LUNCH, root))], doctor=mark_the_copy)
    assert out is not None
    assert [e.content_hash for e in out] == ["f" * 64]


def test_a_booked_transaction_without_beancounts_own_place_is_never_the_entry(tmp_path: Path) -> None:
    """S1019 (the one decoder's place rule): a booked transaction whose metadata holds no text file and integer line
    (a user's `lineno:` line, a plugin's value: `BookedTxn.place` None) stands at no written place, so the removed
    entry is shown as written, with no hash. Must not pass: its booked values and hash taken as the entry's."""
    root, current = ledger(tmp_path, MAIN)

    def no_place(found: bk.Baseline | None) -> bk.Baseline | None:
        assert found is not None
        return {
            k: tuple(dataclasses.replace(b, place=None, content_hash="f" * 64) for b in v) for k, v in found.items()
        }

    out = listed(tmp_path, root, current, [pr.DeleteReq(at(LUNCH, root))], doctor=no_place)
    assert out is not None
    (e,) = out
    assert (e.change, e.content_hash) == ("removed", None)
    out = listed(tmp_path, root, current, [pr.DeleteReq(at(LUNCH, root))])
    assert out is not None
    assert [e.content_hash for e in out] == [loaded_hash(root, root, at(LUNCH, root).lineno)]


@pytest.mark.parametrize("change", [{"flag": None}, {"date": "2024-01-05T00:00:00"}])
def test_a_booked_transaction_a_plugin_gave_no_flag_or_a_date_time_lists_no_entries(
    tmp_path: Path, change: dict[str, object]
) -> None:
    """S1019 V-2: the mirror writes a plugin's NULL flag and a date-time's ISO text, so the one decoder reads them;
    the list cannot show such a transaction (`Entry` has a flag and a date) and is absent, as when the preview's
    former decoder failed the whole read on them. Must not pass: a list, or a raise."""
    root, current = ledger(tmp_path, MAIN)

    def plugin_made(found: bk.Baseline | None) -> bk.Baseline | None:
        assert found is not None
        return {k: tuple(dataclasses.replace(b, **change) for b in v) for k, v in found.items()}

    assert listed(tmp_path, root, current, [pr.DeleteReq(at(LUNCH, root))], doctor=plugin_made) is None
    assert listed(tmp_path, root, current, [pr.DeleteReq(at(LUNCH, root))]) is not None


DROP_DINNER = """from beancount.core import data
__plugins__ = ["drop"]
def drop(entries, options):
    return [e for e in entries if not (isinstance(e, data.Transaction) and e.narration == "dinner")], []
"""
COPY_DINNER = """from beancount.core import data
__plugins__ = ["copy"]
def copy(entries, options):
    out = []
    for e in entries:
        out.append(e)
        if isinstance(e, data.Transaction) and e.narration == "dinner":
            out.append(e._replace(payee="Copy"))
    return out, []
"""


@pytest.mark.parametrize(("name", "source"), [("s0268drop", DROP_DINNER), ("s0268copy", COPY_DINNER)])
def test_a_removed_transaction_a_plugin_dropped_or_copied_is_shown_as_written_with_no_hash(
    tmp_path: Path, name: str, source: str
) -> None:
    """No single loaded transaction stands at the place in the baseline: the parsed postings (the cash amount left
    out stays None) and no content hash, as `added` does for a new entry."""
    body = 'option "insert_pythonpath" "TRUE"\n' + f'plugin "{name}"\n' + MAIN
    root, current = ledger(tmp_path, body, {f"{name}.py": source})
    out = listed(tmp_path, root, current, [pr.DeleteReq(se.Target(root, 12, D(2024, 1, 6), "txn"))])
    assert out is not None
    (e,) = out
    assert (e.change, e.content_hash, e.payee) == ("removed", None, "Shop")
    assert e.postings == (Leg("Expenses:Food", "4.00", "USD"), Leg("Assets:Cash", None, None))


def test_a_removed_transaction_in_a_pushtag_region_carries_the_pushed_tag(tmp_path: Path) -> None:
    taxi = 'pushtag #trip\n2024-01-07 * "Cab" "taxi"\n  Expenses:Food  3 USD\n  Assets:Cash\npoptag #trip\n'
    root, current = ledger(tmp_path, MAIN + "\n" + taxi)
    out = listed(tmp_path, root, current, [pr.DeleteReq(se.Target(root, 18, D(2024, 1, 7), "txn"))])
    assert out is not None
    (e,) = out
    assert (e.change, e.narration, e.tags) == ("removed", "taxi", ("trip",))


# ---- changed --------------------------------------------------------------------------------------------------------


def test_a_replace_lists_one_changed_entry_naming_exactly_the_fields_that_differ(tmp_path: Path) -> None:
    root, current = ledger(tmp_path)
    brunch = LUNCH_TEXT.replace('"lunch"', '"brunch"')
    out = listed(tmp_path, root, current, [pr.ReplaceReq(at(LUNCH, root), brunch)])
    assert out is not None
    (e,) = out
    after = MAIN.replace('"lunch"', '"brunch"').encode()
    assert (e.change, e.narration, e.postings) == ("changed", "brunch", LUNCH_LEGS)
    assert e.key_digest == entry_keys.digest(entry_keys.entry_key(parsed_at({root: after}, root, 6)))
    assert e.content_hash is not None
    assert len(e.content_hash) == 64
    assert e.old == effect.Old(changed=("narration",), narration="lunch")


def test_a_payee_that_becomes_none_is_named_with_its_value_before(tmp_path: Path) -> None:
    root, current = ledger(tmp_path)
    out = listed(tmp_path, root, current, [pr.ReplaceReq(at(LUNCH, root), LUNCH_TEXT.replace('"Shop" ', ""))])
    assert out is not None
    (e,) = out
    assert (e.change, e.payee, e.old) == ("changed", None, effect.Old(changed=("payee",), payee="Shop"))


def test_a_token_edit_lists_the_postings_before(tmp_path: Path) -> None:
    root, current = ledger(tmp_path)
    out = listed(tmp_path, root, current, [pr.TokenReq(at(LUNCH, root), 7, "Expenses:Food", "Assets:Bank")])
    assert out is not None
    (e,) = out
    assert e.change == "changed"
    assert e.postings == (Leg("Assets:Bank", "10.50", "USD"), Leg("Assets:Cash", "-10.50", "USD"))
    assert e.old == effect.Old(changed=("postings",), postings=LUNCH_LEGS)


def test_two_token_edits_in_one_entry_are_one_changed_entry(tmp_path: Path) -> None:
    root, current = ledger(tmp_path)
    requests: list[pr.Request] = [
        pr.TokenReq(at(LUNCH, root), 7, "Expenses:Food", "Assets:Bank"),
        pr.TokenReq(at(LUNCH, root), 8, "Assets:Cash", "Expenses:Food"),
    ]
    out = listed(tmp_path, root, current, requests)
    assert out is not None
    (e,) = out
    assert e.postings == (Leg("Assets:Bank", "10.50", "USD"), Leg("Expenses:Food", "-10.50", "USD"))
    assert e.old == effect.Old(changed=("postings",), postings=LUNCH_LEGS)


def test_a_change_the_table_does_not_show_gives_no_list(tmp_path: Path) -> None:
    """Policy 4 (owner, 2026-12-08: "No list, say so"): metadata only; never a changed row naming no field."""
    root, current = ledger(tmp_path)
    memo = LUNCH_TEXT.replace('"lunch"\n', '"lunch"\n  memo: "s0268"\n')
    assert listed(tmp_path, root, current, [pr.ReplaceReq(at(LUNCH, root), memo)]) is None


# ---- added, and plans that mix them ---------------------------------------------------------------------------------


def test_a_txn_add_lists_its_entry_as_added(tmp_path: Path) -> None:
    root, current = ledger(tmp_path)
    request = {
        "date": "2024-02-03",
        "flag": "*",
        "payee": None,
        "narration": "Dinner",
        "tags": [],
        "links": [],
        "postings": [
            {"account": "Expenses:Food", "amount": "45.00", "commodity": "USD"},
            {"account": "Assets:Cash", "amount": None, "commodity": None},
        ],
    }
    made = txn_add.produce(se.Snapshot(current), request, root)
    assert isinstance(made, sd.Produced), made
    out = listed(tmp_path, root, current, made)
    assert out is not None
    (e,) = out
    assert (e.change, e.old, e.narration) == ("added", None, "Dinner")
    assert e.postings == (Leg("Expenses:Food", "45.00", "USD"), Leg("Assets:Cash", "-45.00", "USD"))


def test_a_plan_mixing_them_lists_each_once_by_file_then_line(tmp_path: Path) -> None:
    """The lunch changed (line 6 after), the dinner removed (line 10 before), a new entry at the end; the entry next
    to the deleted one and the balance after it are not listed."""
    root, current = ledger(tmp_path)
    new = '2024-02-01 * "Market" "fruit"\n  Expenses:Food  2.00 USD\n  Assets:Cash  -2.00 USD\n'
    requests: list[pr.Request] = [
        pr.InsertReq(new, root),
        pr.DeleteReq(at(DINNER, root)),
        pr.TokenReq(at(LUNCH, root), 7, "Expenses:Food", "Assets:Bank"),
    ]
    out = listed(tmp_path, root, current, requests)
    assert out is not None
    assert [(e.change, e.narration) for e in out] == [("changed", "lunch"), ("removed", "dinner"), ("added", "fruit")]


def test_entries_in_two_files_are_listed_by_file(tmp_path: Path) -> None:
    other = '2024-01-01 open Assets:Other\n\n2024-01-08 * "Bank" "fee"\n  Assets:Other  -1 USD\n  Expenses:Food\n'
    root, current = ledger(tmp_path, MAIN + 'include "a.beancount"\n', {"a.beancount": other})
    inc = str(Path(root).parent / "a.beancount")
    requests: list[pr.Request] = [
        pr.DeleteReq(se.Target(inc, 3, D(2024, 1, 8), "txn")),
        pr.DeleteReq(at(DINNER, root)),
    ]
    out = listed(tmp_path, root, current, requests)
    assert out is not None
    assert [e.narration for e in out] == ["fee", "dinner"]  # "/…/a.beancount" sorts before "/…/main.beancount"


# ---- no list: never a partial one ------------------------------------------------------------------------------------


def _delete_balance(root: str) -> pr.Request:
    return pr.DeleteReq(se.Target(root, 15, D(2024, 1, 10), "balance"))


def _replace_open(root: str) -> pr.Request:
    return pr.ReplaceReq(se.Target(root, 2, D(2024, 1, 1), "open"), '2024-01-01 open Assets:Cash USD\n  memo: "x"\n')


def _insert_note(root: str) -> pr.Request:
    return pr.InsertReq('2024-02-01 note Assets:Cash "s0268"\n', root)


def unread(_: bk.Baseline | None) -> bk.Baseline | None:
    """The baseline's rows could not be read."""
    return None


@pytest.mark.parametrize(
    "request_of",
    [_delete_balance, _replace_open, _insert_note],
    ids=["delete-balance", "replace-open", "insert-note"],
)
def test_a_plan_touching_an_entry_that_is_not_a_transaction_gives_no_list(
    tmp_path: Path, request_of: Callable[[str], pr.Request]
) -> None:
    """Policy 1 (owner, 2026-12-08: "No list, say so"), with a transaction in the same plan: never a cut list."""
    root, current = ledger(tmp_path)
    assert listed(tmp_path, root, current, [request_of(root), pr.DeleteReq(at(DINNER, root))]) is None


def test_without_the_baselines_rows_a_removal_gives_no_list_and_an_addition_still_does(tmp_path: Path) -> None:
    root, current = ledger(tmp_path)
    assert listed(tmp_path, root, current, [pr.DeleteReq(at(DINNER, root))], doctor=unread) is None
    new = LUNCH_TEXT.replace("05", "07")
    out = listed(tmp_path, root, current, [pr.InsertReq(new, root)], doctor=unread)
    assert out is not None
    assert [e.change for e in out] == ["added"]


def test_the_digests_read_are_the_plans_removed_and_changed_entries_only(tmp_path: Path) -> None:
    root, current = ledger(tmp_path)
    p = produced(
        current,
        [
            pr.DeleteReq(at(DINNER, root)),
            pr.TokenReq(at(LUNCH, root), 7, "Expenses:Food", "Assets:Bank"),
            pr.InsertReq(LUNCH_TEXT.replace("05", "07"), root),
        ],
    )
    assert effect.wanted(p.intent) == {key_digest(current, root, 10), key_digest(current, root, 6)}


def test_found_new_entries_that_are_not_the_intents_raise(tmp_path: Path) -> None:
    """INV-22: the contract's step refuses (`errors`, `fault`) rather than list another entry."""
    root, current = ledger(tmp_path)
    p = produced(current, [pr.InsertReq(LUNCH_TEXT.replace("05", "07"), root)])
    wrong = sd.IntendedChange(inserts=(sd.Insertion(root, entry_keys.entry_key(parsed_at(current, root, 6))),))
    out = contract.prepare(current, p, root, baseline(root), DESKTOP, booked={})
    assert isinstance(out, contract.Prepared)
    applied = se.apply_edits(current, p.plan)
    assert isinstance(applied, se.Applied)
    parses = sd.parse(se.Snapshot(current), applied.files)
    assert isinstance(parses, sd.Parses)
    loaded = overlay.load(root, dict(applied.files), DESKTOP)
    assert isinstance(loaded, overlay.Loaded)
    with pytest.raises(ValueError, match="not the intended"):
        effect.entries(wrong, p.plan, parses, applied, loaded.entries, {})


def test_a_changed_entry_found_that_is_not_the_intents_raises(tmp_path: Path) -> None:
    """INV-22, the replacement's side (self-mutation `replace-one-loose`): the entry its own splices touch must hold
    the intent's new key, else the step refuses rather than list another entry as changed."""
    root, current = ledger(tmp_path)
    p = produced(current, [pr.TokenReq(at(LUNCH, root), 7, "Expenses:Food", "Assets:Bank")])
    (r,) = p.intent.replaces
    wrong = sd.IntendedChange(replaces=(dataclasses.replace(r, new=r.old),))
    applied = se.apply_edits(current, p.plan)
    assert isinstance(applied, se.Applied)
    parses = sd.parse(se.Snapshot(current), applied.files)
    assert isinstance(parses, sd.Parses)
    loaded = overlay.load(root, dict(applied.files), DESKTOP)
    assert isinstance(loaded, overlay.Loaded)
    booked = read_booked(published(root, tmp_path / "cache-r"), frozenset({entry_keys.digest(r.old)}))
    assert effect.entries(p.intent, p.plan, parses, applied, loaded.entries, booked) is not None
    with pytest.raises(ValueError, match="not the intended"):
        effect.entries(wrong, p.plan, parses, applied, loaded.entries, booked)


def test_the_protocol_never_answers_an_entry_whose_values_before_do_not_go_with_its_change() -> None:
    """INV-22 (self-mutation `entry-old-mismatch-allowed`): a changed entry without `old` would otherwise go out as
    an added one, and an added one with `old` would lose it; the op raises (`engine.internal`) instead."""
    from ledger_engine.protocol import preview as op

    legs = (Leg("Expenses:Food", "1", "USD"),)
    base = effect.Entry("changed", "a" * 64, None, D(2024, 1, 5), "*", None, "x", (), (), legs, None)
    for bad in [base, dataclasses.replace(base, change="added", old=effect.Old(("narration",), narration="y"))]:
        with pytest.raises(ValueError, match="do not go with"):
            op._entry(bad)  # pyright: ignore[reportPrivateUsage]
    good = op._entry(dataclasses.replace(base, change="removed"))  # pyright: ignore[reportPrivateUsage]
    assert (good.change, good.old) == ("removed", None)


# ---- undo (policy 2: removed and added rows) -------------------------------------------------------------------------


def test_the_undo_of_an_added_transaction_lists_it_removed(tmp_path: Path) -> None:
    root, current = ledger(tmp_path)
    new = '2024-02-01 * "Market" "fruit"\n  Expenses:Food  2.00 USD\n  Assets:Cash\n'
    new_root, now, made = undo_of(tmp_path, root, current, produced(current, [pr.InsertReq(new, root)]))
    out = listed(tmp_path, new_root, now, made)
    assert out is not None
    (e,) = out
    assert (e.change, e.narration, e.old) == ("removed", "fruit", None)
    assert e.postings == (Leg("Expenses:Food", "2.00", "USD"), Leg("Assets:Cash", "-2.00", "USD"))
    assert e.content_hash is not None


def test_the_undo_of_a_delete_lists_it_added(tmp_path: Path) -> None:
    root, current = ledger(tmp_path)
    new_root, now, made = undo_of(tmp_path, root, current, produced(current, [pr.DeleteReq(at(DINNER, root))]))
    out = listed(tmp_path, new_root, now, made)
    assert out is not None
    assert [(e.change, e.narration) for e in out] == [("added", "dinner")]


def test_the_undo_of_a_token_edit_lists_a_removed_and_an_added_row(tmp_path: Path) -> None:
    root, current = ledger(tmp_path)
    edit = produced(current, [pr.TokenReq(at(LUNCH, root), 7, "Expenses:Food", "Assets:Bank")])
    new_root, now, made = undo_of(tmp_path, root, current, edit)
    out = listed(tmp_path, new_root, now, made)
    assert out is not None
    assert [(e.change, e.postings[0].account) for e in out] == [("removed", "Assets:Bank"), ("added", "Expenses:Food")]


# ---- round 1 (verifier F1, F2, F4; red team RT-1) --------------------------------------------------------------------


def test_the_undo_of_an_edit_no_listed_field_shows_gives_no_list(tmp_path: Path) -> None:
    """Round 1, F1 (owner, 2026-12-08, policy 4: an edit that changes only what the table does not show gives no list):
    the edit gives none, and so does its undo, whose removed and added rows would show the same transaction."""
    root, current = ledger(tmp_path)
    memo = LUNCH_TEXT.replace('"lunch"\n', '"lunch"\n  memo: "s0268"\n')
    edit = produced(current, [pr.ReplaceReq(at(LUNCH, root), memo)])
    assert listed(tmp_path, root, current, edit) is None
    new_root, now, made = undo_of(tmp_path, root, current, edit)
    assert listed(tmp_path, new_root, now, made) is None


def test_the_undo_of_an_edit_a_listed_field_shows_keeps_its_removed_and_added_rows(tmp_path: Path) -> None:
    """Must not pass (round 1, F1): only a pair that shows the same in every field is left out; a narration edit's
    undo lists both rows."""
    root, current = ledger(tmp_path)
    edit = produced(current, [pr.ReplaceReq(at(LUNCH, root), LUNCH_TEXT.replace('"lunch"', '"brunch"'))])
    new_root, now, made = undo_of(tmp_path, root, current, edit)
    out = listed(tmp_path, new_root, now, made)
    assert out is not None
    assert [(e.change, e.narration) for e in out] == [("removed", "brunch"), ("added", "lunch")]


def lunch() -> effect.Shown:
    legs = (Leg("Expenses:Food", "1", "USD"), Leg("Assets:Cash", None, None))
    return effect.Shown(D(2024, 1, 5), "*", "Shop", "lunch", ("t",), ("l",), legs)


OTHER: dict[str, object] = {
    "date": D(2024, 1, 6),
    "flag": "!",
    "payee": None,
    "narration": "brunch",
    "tags": (),
    "links": ("m",),
    "postings": (Leg("Expenses:Food", "1", "EUR"), Leg("Assets:Cash", None, None)),
}


def seen(shown: effect.Shown, booked: effect.Shown | None = None) -> effect.Seen:
    return effect.Seen("a" * 64, shown, booked, None if booked is None else "c" * 64)


def test_every_shown_field_is_compared_by_the_pairing() -> None:
    assert set(OTHER) == set(effect.FIELDS)


@pytest.mark.parametrize("field", effect.FIELDS)
def test_a_removed_and_an_added_entry_pair_up_only_when_every_shown_field_is_equal(field: str) -> None:
    """Round 1, F1, the pairing exactly: some removed and some added entry equal in all of `FIELDS`, compared like for
    like (`effect.like_for_like`); a pair that differs in any one field never pairs."""
    s = lunch()
    other = dataclasses.replace(s, **{field: OTHER[field]})
    elsewhere = dataclasses.replace(s, narration="elsewhere")
    assert effect.shows_the_same(removed=[seen(s)], added=[seen(s)])
    assert not effect.shows_the_same(removed=[seen(s)], added=[seen(other)])
    assert not effect.shows_the_same(removed=[seen(s, s)], added=[seen(other, other)])
    assert not effect.shows_the_same(removed=[seen(other), seen(s)], added=[seen(elsewhere)])
    assert effect.shows_the_same(removed=[seen(other), seen(s)], added=[seen(elsewhere), seen(s)])
    assert not effect.shows_the_same(removed=[seen(s)], added=[])
    assert not effect.shows_the_same(removed=[], added=[seen(s)])


def test_the_pairing_compares_like_for_like() -> None:
    """Both booked: the booked values; either one written only: both as written (round 1, RT-1's rule)."""
    s = lunch()
    filled = dataclasses.replace(s, postings=(Leg("Expenses:Food", "1", "USD"), Leg("Assets:Cash", "-1", "USD")))
    other = dataclasses.replace(s, narration="brunch")
    assert effect.shows_the_same(removed=[seen(s, filled)], added=[seen(s)])
    assert effect.shows_the_same(removed=[seen(s)], added=[seen(s, filled)])
    assert effect.shows_the_same(removed=[seen(other, filled)], added=[seen(s, filled)])
    assert not effect.shows_the_same(removed=[seen(s, filled)], added=[seen(s, other)])
    assert not effect.shows_the_same(removed=[seen(s, filled)], added=[seen(other)])
    assert effect.like_for_like(seen(s, filled), seen(other)) == (s, other)
    assert effect.like_for_like(seen(s, filled), seen(other, other)) == (filled, other)


@pytest.mark.parametrize(
    ("new_text", "want"),
    [
        (
            LUNCH_TEXT.replace("2024-01-05 *", "2024-01-05 !"),
            effect.Old(("flag", "narration"), flag="*", narration="lunch"),
        ),
        (LUNCH_TEXT.replace('"lunch"', '"lunch" ^r1'), effect.Old(("narration", "links"), narration="lunch", links=())),
        (LUNCH_TEXT.replace('"lunch"', '"lunch" #t1'), effect.Old(("narration", "tags"), narration="lunch", tags=())),
    ],
    ids=["flag", "links", "tags"],
)
def test_old_changed_names_flag_links_and_tags(tmp_path: Path, new_text: str, want: effect.Old) -> None:
    """Round 1, F2 (the verifier's; kills E12, E14; passes on the hand-off head): every field of `FIELDS`, not only
    narration, payee and postings. The narration changes too, so a field left out shows as a wrong `old`, not as
    None."""
    root, current = ledger(tmp_path)
    out = listed(tmp_path, root, current, [pr.ReplaceReq(at(LUNCH, root), new_text.replace('"lunch"', '"lunch2"', 1))])
    assert out is not None
    (e,) = out
    assert e.old == want


def test_a_replace_without_the_baselines_rows_gives_no_list(tmp_path: Path) -> None:
    """Round 1, F2 (the verifier's; kills E4; passes on the hand-off head): null when the plan replaces and the
    baseline's rows were not read, as for a removal."""
    root, current = ledger(tmp_path)
    token = pr.TokenReq(at(LUNCH, root), 7, "Expenses:Food", "Assets:Bank")
    assert listed(tmp_path, root, current, [token], doctor=unread) is None


def test_of_two_files_with_one_transaction_at_one_line_the_removed_one_is_read_in_its_own_file(tmp_path: Path) -> None:
    """Round 1, F4 (kills E1, the place by line only; passes on the hand-off head): the same transaction at the same
        line of two files has one key digest (and one content hash); the removed one is read at its own file's place, so
    exactly one booked transaction stands there and it is shown booked, with its hash."""
    root, current = ledger(tmp_path, MAIN + 'include "other.beancount"\n', {"other.beancount": "\n" * 5 + LUNCH_TEXT})
    other_path = str(Path(root).parent / "other.beancount")
    assert key_digest(current, root, 6) == key_digest(current, other_path, 6)
    out = listed(tmp_path, root, current, [pr.DeleteReq(at(LUNCH, root))])
    assert out is not None
    (e,) = out
    assert e.content_hash is not None  # read at its own place: the other file's copy is never a second candidate
    assert (e.change, e.content_hash) == ("removed", loaded_hash(root, root, 6))


COPY_DUP = """from beancount.core import data
__plugins__ = ["copy"]
def copy(entries, options):
    out = []
    for e in entries:
        out.append(e)
        if isinstance(e, data.Transaction) and "dup" in (e.narration or ""):
            out.append(e._replace(payee="Copy"))
    return out, []
"""


@pytest.mark.parametrize("dup_before", [False, True], ids=["copied-after", "copied-before"])
def test_a_changed_entry_is_compared_like_for_like(tmp_path: Path, dup_before: bool) -> None:
    """Round 1, RT-1 (the red team's a5, and its mirror image): only the narration changes in the text, but a plugin
    copies the entry on one side, so one side has a single booked transaction (the cash leg filled in, -4.00) and the
    other only the parse (the cash leg None). Both sides are then read as written: `old` names the narration only,
    and the entry is shown as written, with no hash."""
    body = 'option "insert_pythonpath" "TRUE"\nplugin "s0268dup"\n' + MAIN.replace(
        '"dinner"', '"dinner dup"' if dup_before else '"dinner"'
    )
    root, current = ledger(tmp_path, body, {"s0268dup.py": COPY_DUP})
    line = 12
    old = '"dinner dup"' if dup_before else '"dinner"'
    new = '"dinner two"' if dup_before else '"dinner dup"'
    text = '2024-01-06 * "Shop" ' + new + "\n  Expenses:Food  4.00 USD\n  Assets:Cash\n"
    assert old in current[root].decode()
    out = listed(tmp_path, root, current, [pr.ReplaceReq(se.Target(root, line, D(2024, 1, 6), "txn"), text)])
    assert out is not None
    (e,) = out
    assert e.old == effect.Old(("narration",), narration=old.strip('"'))
    assert (e.content_hash, e.postings) == (None, (Leg("Expenses:Food", "4.00", "USD"), Leg("Assets:Cash", None, None)))


# ---- the D1 corpus ---------------------------------------------------------------------------------------------------

type View = tuple[Any, ...]
RUNS = 102
"""The population recorded in the journal's Hand-off: 17 cases, 17 inserts, 14 deletes, 14 token edits, 12 replaces,
and the 45 undos of the first three."""


def _quoted(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def corpus_plans(root: str, current: Mapping[str, bytes]) -> list[tuple[str, list[pr.Request]]]:
    """Per case: a transaction inserted (on the first account opened in the root, routed as Fava would), the last
    transaction deleted, the first two-posting transaction's first posting renamed to its second's account, and the
    first transaction whose narration stands alone in quotes on its line given another narration (one with no tags or
    metadata: a whole-entry replace inside a `pushtag` or `pushmeta` region would print the entry as written, whose key
    is not the one the region gives it, the test producer's limit, source_edit's callers' duty, BL-0265)."""
    entries = {p: parser.parse_string(b.decode(), p)[0] for p, b in current.items()}
    opened = next(e for es in entries.values() for e in es if isinstance(e, data.Open))
    a = opened.account
    out: list[tuple[str, list[pr.Request]]] = [
        ("insert", [pr.InsertReq(f'2099-01-01 * "s0268"\n  {a}  1.00 S0268X\n  {a}  -1.00 S0268X\n', root)])
    ]
    txns = [(p, e) for p, es in entries.items() for e in es if isinstance(e, data.Transaction)]
    if txns:
        path, last = txns[-1]
        out.append(("delete", [pr.DeleteReq(se.Target(path, int(last.meta["lineno"]), last.date, "txn"))]))
    for path, t in txns:
        if len(t.postings) >= 2 and t.postings[0].account != t.postings[1].account:
            first = t.postings[0]
            assert first.meta is not None
            target = se.Target(path, int(t.meta["lineno"]), t.date, "txn")
            out.append(
                ("token", [pr.TokenReq(target, int(first.meta["lineno"]), first.account, t.postings[1].account)])
            )
            break
    texts = {p: b.decode() for p, b in current.items()}
    for path, t in txns:
        line = texts[path].split("\n")[int(t.meta["lineno"]) - 1]
        plain = not t.tags and set(t.meta) <= {"filename", "lineno"}  # a push region's text is not the entry as read
        if plain and t.narration and line.count(_quoted(t.narration)) == 1 and "\r" not in texts[path]:
            target = se.Target(path, int(t.meta["lineno"]), t.date, "txn")
            span = se.locate(se.Snapshot(current), target)
            assert isinstance(span, se.Span), span
            old = texts[path][span.start : span.end]
            new = old.replace(_quoted(t.narration), _quoted(t.narration + " s0268"), 1)
            out.append(("replace", [pr.ReplaceReq(target, new if new.endswith("\n") else new + "\n")]))
            break
    return out


def _view(t: data.Transaction, booked: data.Transaction | None) -> View:
    shown = booked or t
    legs: list[tuple[str, str | None, str | None]] = []
    for p in shown.postings:
        number = getattr(p.units, "number", None)
        currency = getattr(p.units, "currency", None)
        ok = isinstance(number, Decimal) and isinstance(currency, str)
        legs.append((p.account, format(number, "f") if ok else None, currency if ok else None))
    return (
        shown.date,
        shown.flag,
        shown.payee,
        shown.narration or "",
        tuple(sorted(shown.tags or ())),
        tuple(sorted(shown.links or ())),
        tuple(legs),
    )


type Side = Counter[tuple[str, View, str | None]]


def oracle_side(root: str, current: Mapping[str, bytes]) -> Side:
    """Beancount's parse and load of the copy at `root` (independent of prepare and of the mirror): every transaction
    by its key's digest, its fields as the load booked it at its place (its parse when no single loaded one stands
    there), and its content hash (None then)."""
    loaded, _, _ = loader.load_file(root)
    forget_plugins(Path(root).parent)
    at_place: dict[tuple[str, int], list[data.Transaction]] = {}
    for e in loaded:
        if isinstance(e, data.Transaction) and e.meta and "filename" in e.meta:
            at_place.setdefault((str(e.meta["filename"]), int(e.meta["lineno"])), []).append(e)
    out: Side = Counter()
    for path, text in current.items():
        for e in parser.parse_string(text.decode(), path)[0]:
            if isinstance(e, data.Transaction):
                booked = at_place.get((path, int(e.meta["lineno"])), [])
                one = booked[0] if len(booked) == 1 else None
                digest = entry_keys.digest(entry_keys.entry_key(e))
                out[(digest, _view(e, one), None if one is None else values.content_hash(one))] += 1
    return out


def _entry_view(e: effect.Entry, old: bool = False) -> View:
    o = e.old if old else None

    def pick(name: str) -> Any:
        return getattr(o, name) if o is not None and name in o.changed else getattr(e, name)

    return (
        pick("date"),
        pick("flag"),
        pick("payee"),
        pick("narration"),
        tuple(pick("tags")),
        tuple(pick("links")),
        tuple((p.account, p.amount, p.commodity) for p in pick("postings")),
    )


def _digests(side: Side) -> Counter[str]:
    return Counter(d for d, _, _ in side.elements())


def check_against_oracle(where: str, before: Side, after: Side, found: tuple[effect.Entry, ...] | None) -> None:
    """By key: the transactions in before and not after are exactly the removed and the changed (before); after and
    not before exactly the added and the changed (after). Each listed entry's fields and hash are the oracle's at its
    place; a changed entry's values before are those of a transaction gone, and each field it names differs."""
    assert found is not None, where
    gone, came = _digests(before) - _digests(after), _digests(after) - _digests(before)
    removed = [e for e in found if e.change == "removed"]
    changed = [e for e in found if e.change == "changed"]
    added = [e for e in found if e.change == "added"]
    assert not Counter(e.key_digest for e in removed) - gone, where
    assert gone.total() == len(removed) + len(changed), where
    assert Counter(e.key_digest for e in [*added, *changed]) == came, where
    for e in removed:
        assert (e.key_digest, _entry_view(e), e.content_hash) in before, where
    for e in [*added, *changed]:
        assert (e.key_digest, _entry_view(e), e.content_hash) in after, where
    left = gone - Counter(e.key_digest for e in removed)
    olds = Counter(v for d, v, _ in before.elements() if d in left)
    for e in changed:
        assert e.old is not None, where
        assert e.old.changed, where
        assert olds[_entry_view(e, old=True)] > 0, where
        now, then = _entry_view(e), _entry_view(e, old=True)
        assert all(now[i] != then[i] for i, f in enumerate(effect.FIELDS) if f in e.old.changed), where
        assert all(now[i] == then[i] for i, f in enumerate(effect.FIELDS) if f not in e.old.changed), where


def corpus_case(case: str, tmp_path: Path) -> int:
    case_dir = tmp_path / "case"
    shutil.copytree(CORPUS / case, case_dir, ignore=shutil.ignore_patterns("__pycache__"))
    root = str(case_dir / "main.beancount")
    current = {str(p): p.read_bytes() for p in sorted(case_dir.rglob("*")) if p.is_file() and p.name.endswith(SUFFIXES)}
    current = {root: current.pop(root), **current}
    before = oracle_side(root, current)
    runs = 0
    for name, requests in corpus_plans(root, current):
        p = produced(current, requests)
        out = listed(tmp_path, root, current, p)
        done = prepared(root, current, p)
        new_root, now = written(tmp_path, root, done.files)
        after = oracle_side(new_root, now)
        check_against_oracle(f"{case} {name}", before, after, out)
        runs += 1
        if name == "replace":
            continue
        change = record(root, new_root, done.files, "c1")
        back_plan = undo.produce(se.Snapshot(now), {"change": change, "later": []}, new_root)
        assert isinstance(back_plan, sd.Produced), (case, name, back_plan)
        back = listed(tmp_path, new_root, now, back_plan)
        undone = prepared(new_root, now, back_plan)
        final_root, final = written(tmp_path, new_root, undone.files)
        check_against_oracle(f"{case} undo {name}", after, oracle_side(final_root, final), back)
        runs += 1
    return runs


def test_the_d1_corpus_lists_exactly_what_beancount_sees_removed_changed_and_added(
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    """Every `load` case of the D1 write corpus (no parametrize: a case cannot be switched off by an empty list),
    each with an insert, a delete, a token edit and a replace, and the undo of the first three; the counts are the
    population recorded in the S0268 journal's Hand-off."""
    failures: list[str] = []
    runs = 0
    for case in LOAD_CASES:
        try:
            runs += corpus_case(case, tmp_path_factory.mktemp(case))
        except AssertionError as e:
            failures.append(f"{case}: {e}")
    assert failures == []
    assert (len(LOAD_CASES), runs) == (17, RUNS)
