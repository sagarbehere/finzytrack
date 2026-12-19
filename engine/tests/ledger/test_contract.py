"""The write-safety contract's prepare (S0116; ADR-0008 steps 1, 2, 2b, 3 as amended by ADR-0067 and ADR-0068;
ADR-0010; INV-01, INV-22): an edit plan and its intended change checked into a write plan, without writing.

Each step's refusal has a must-not-pass test, and each step fails closed: a fault injected into it (an exception, an
undecidable result) gives `Refused` naming the step, with nothing on disk changed (`test_contract_faults.py`, S0156).
A plan whose result is not the intended change is made here by doctoring what `apply_edits` returns (as a bug in the
primitives would), since the primitives themselves refuse such text before the contract sees it. The D1 write corpus
runs the test-only producer's edits through prepare at the end, against an oracle independent of prepare: Beancount's
own loader on a copy of the case with the candidate texts written.
"""

from __future__ import annotations

import dataclasses
import datetime
import hashlib
import os
import shutil
import sys
import tomllib
from collections import Counter
from collections.abc import Callable, Mapping
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from beancount import loader
from beancount.core import data
from beancount.core.amount import Amount
from beancount.parser import parser

from ledger_engine.kernel import ledger_set
from ledger_engine.ledger import contract, overlay
from ledger_engine.ledger import fingerprint as fp
from ledger_engine.ledger.core import entry_keys
from ledger_engine.ledger.core import semantic_diff as sd
from ledger_engine.ledger.core import source_edit as se
from ledger_engine.ledger.policy import DESKTOP
from ledger_engine.mirror.core import rows
from tests.ledger import producer as pr

pytestmark = [pytest.mark.inv("INV-01"), pytest.mark.inv("INV-22"), pytest.mark.inv("INV-03")]

D = datetime.date
CORPUS = Path(__file__).resolve().parents[3] / "corpora" / "ledgers" / "write"

MAIN = "".join(
    [
        'option "operating_currency" "USD"\n',  # 1
        "2024-01-01 open Assets:Cash USD\n",  # 2
        "2024-01-01 open Expenses:Food USD\n",  # 3
        "2024-01-01 open Assets:Bank USD\n",  # 4
        "\n",  # 5
        '2024-01-05 * "Shop" "lunch"\n',  # 6
        "  Expenses:Food  10.50 USD\n",  # 7
        "  Assets:Cash  -10.50 USD\n",  # 8
        "\n",  # 9
        '2024-01-06 * "Shop" "dinner"\n',  # 10
        "  Expenses:Food  4.00 USD\n",  # 11
        "  Assets:Cash\n",  # 12
        "\n",  # 13
        "; a comment\n",  # 14
        "2024-01-10 balance Assets:Cash  -14.50 USD\n",  # 15
    ]
)
LUNCH = se.Target("", 6, D(2024, 1, 5), "txn")
DINNER = se.Target("", 10, D(2024, 1, 6), "txn")


def at(target: se.Target, root: str) -> se.Target:
    return dataclasses.replace(target, path=root)


def ledger(tmp_path: Path, files: Mapping[str, str] | None = None) -> tuple[str, dict[str, bytes]]:
    """The ledger's files written under `tmp_path`, the root `main.beancount`; the snapshot of every file, by its
    absolute path, root first."""
    folder = tmp_path / "L"
    folder.mkdir()
    texts = {"main.beancount": MAIN, **(files or {})}
    for name, text in texts.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(text.encode())
    root = str(folder / "main.beancount")
    return root, {str(folder / n): (folder / n).read_bytes() for n in texts}


def baseline(root: str) -> Counter[str]:
    """The error keys of the disk as it is, as the published mirror holds them (`rows.error_rows` of the load)."""
    loaded = overlay.load(root, {}, DESKTOP)
    assert isinstance(loaded, overlay.Loaded), loaded
    return entry_keys.error_keys(rows.error_rows(loaded.reported))


def tree(folder: Path) -> dict[str, bytes]:
    return {str(p): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


def produced(current: Mapping[str, bytes], requests: list[pr.Request]) -> sd.Produced:
    out = pr.produce(se.Snapshot(current), requests)
    assert isinstance(out, sd.Produced), out
    return out


def prep(
    root: str,
    current: Mapping[str, bytes],
    requests: list[pr.Request] | sd.Produced,
    base: Counter[str] | None = None,
    **kw: Any,
) -> contract.Prepared | contract.Refused:
    p = requests if isinstance(requests, sd.Produced) else produced(current, requests)
    return contract.prepare(current, p, root, baseline(root) if base is None else base, DESKTOP, **kw)


def ok(result: contract.Prepared | contract.Refused) -> contract.Prepared:
    assert isinstance(result, contract.Prepared), result
    return result


def refused(result: contract.Prepared | contract.Refused, step: contract.Step, reason: str) -> contract.Refused:
    assert isinstance(result, contract.Refused), result
    assert (result.step, result.reason) == (step, reason), result
    return result


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


# ---- a plan that passes ---------------------------------------------------------------------------------------------


def test_a_replace_is_prepared_with_its_texts_hashes_and_the_fingerprint_the_save_checks(tmp_path: Path) -> None:
    root, current = ledger(tmp_path)
    before = tree(tmp_path)
    new = '2024-01-05 * "Shop" "lunch"\n  memo: "s0116"\n  Expenses:Food  10.50 USD\n  Assets:Cash  -10.50 USD\n'
    out = ok(prep(root, current, [pr.ReplaceReq(at(LUNCH, root), new)]))
    expected = MAIN.replace(
        '2024-01-05 * "Shop" "lunch"\n  Expenses:Food  10.50 USD\n  Assets:Cash  -10.50 USD\n', new
    ).encode()
    old = '2024-01-05 * "Shop" "lunch"\n  Expenses:Food  10.50 USD\n  Assets:Cash  -10.50 USD\n'
    at_ = MAIN.index(old)
    splice = se.Splice(at_, at_ + len(old), old, new, at_)  # protocol v3 (S0235): the splice made, in code points
    assert out.files == (
        contract.PlannedFile(root, sha(current[root]), sha(expected), expected.decode(), len(current[root]), (splice,)),
    )
    assert out.new_errors == ()
    assert out.errors == 0
    # The plan's fingerprint is `as_before` of the load's: the disk as the load read it, each candidate at its pre
    # bytes (engine-jobs §6.1 step 4), so the disk as it is now observes equal.
    assert dict(out.fingerprint.files)[root] == ledger_set.Content(sha(current[root]))
    assert fp.observe(out.fingerprint.ledger_set) == out.fingerprint
    assert tree(tmp_path) == before  # nothing written


def test_an_insert_a_delete_and_a_token_edit_in_one_plan_are_prepared(tmp_path: Path) -> None:
    root, current = ledger(tmp_path)
    requests: list[pr.Request] = [
        pr.InsertReq('2024-02-01 * "Bank" "fee"\n  Expenses:Food  1.00 USD\n  Assets:Bank\n', root),
        pr.DeleteReq(at(DINNER, root)),
        pr.TokenReq(at(LUNCH, root), 8, "Assets:Cash", "Assets:Bank"),
    ]
    out = ok(prep(root, current, requests))
    text = out.files[0].text
    assert '"dinner"' not in text
    assert "  Assets:Bank  -10.50 USD\n" in text
    assert text.endswith('\n2024-02-01 * "Bank" "fee"\n  Expenses:Food  1.00 USD\n  Assets:Bank\n')
    # The balance of Assets:Cash is now 0, not -14.50: an accounting error the preview lists, never a refusal.
    assert [e.type for e in out.new_errors] == ["BalanceError"]


# ---- every step fails closed: `test_contract_faults.py` (INV-22's per-step fault test; S0156) ----------------------


# ---- step 2: the semantic diff is the intended change --------------------------------------------------------------


def doctor(monkeypatch: pytest.MonkeyPatch, change: Callable[[str], str]) -> None:
    """`apply_edits` as a bug in it would answer: the planned result with `change` made to each new text, the splices
    as recorded (so the hashes agree with the bytes; only the text differs from what the edits make)."""
    real = se.apply_edits

    def doctored(snap: se.Snapshot, plan: se.EditPlan) -> se.Applied | se.Refusal:
        a = real(snap, plan)
        assert isinstance(a, se.Applied), a
        files = {p: change(b.decode()).encode() for p, b in a.files.items()}
        return se.Applied(files, a.before, {p: sha(b) for p, b in files.items()}, a.splices)

    monkeypatch.setattr(se, "apply_edits", doctored)


def DELETE_DINNER(root: str) -> list[pr.Request]:
    return [pr.DeleteReq(at(DINNER, root))]


NOT_INTENDED: list[tuple[Callable[[str], str], str]] = [
    # An untargeted entry changed (the lunch's amount), an untargeted entry removed, one added, two swapped.
    (lambda t: t.replace("10.50 USD", "10.51 USD"), "not_intended_change"),
    (lambda t: t.replace("2024-01-01 open Assets:Bank USD\n", ""), "not_intended_change"),
    (lambda t: t + "2024-03-01 open Assets:Extra\n", "not_intended_change"),
    (
        lambda t: t.replace(
            "2024-01-01 open Assets:Cash USD\n2024-01-01 open Expenses:Food USD\n",
            "2024-01-01 open Expenses:Food USD\n2024-01-01 open Assets:Cash USD\n",
        ),
        "not_intended_change",
    ),
    # A change of an untargeted entry that keeps its value but not its decimals: 4.00 is not 4.0.
    (lambda t: t.replace("-14.50 USD", "-14.5 USD"), "not_intended_change"),
    # Options, plugins and includes are never changed.
    (lambda t: 'option "title" "Mine"\n' + t, "options_changed"),
    (lambda t: t + 'plugin "beancount.plugins.implicit_prices"\n', "options_changed"),
    (lambda t: t + 'include "other.beancount"\n', "options_changed"),
    # A parser error in the text Finzytrack wrote blocks (step 1; ADR-0067's one exception).
    (lambda t: t + '2024-03-01 * "unterminated\n', "parse_error"),
    (lambda t: t + "2024-03-01 open nope\n", "parse_error"),
]


@pytest.mark.parametrize(("change", "reason"), NOT_INTENDED)
def test_a_result_that_is_not_the_intended_change_is_refused(
    change: Callable[[str], str], reason: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, current = ledger(tmp_path)
    base = baseline(root)
    p = produced(current, DELETE_DINNER(root))
    doctor(monkeypatch, change)
    step: contract.Step = "parse" if reason == "parse_error" else "diff"
    refused(contract.prepare(current, p, root, base, DESKTOP), step, reason)


def test_a_targeted_set_that_differs_from_the_intent_is_refused(tmp_path: Path) -> None:
    root, current = ledger(tmp_path)
    base = baseline(root)
    fee = '2024-02-01 * "Bank" "fee"\n  Expenses:Food  1.00 USD\n  Assets:Bank\n'
    p = produced(current, [pr.InsertReq(fee, root), pr.DeleteReq(at(DINNER, root))])
    intent = p.intent
    other = entry_keys.key_of_text('2024-02-01 * "Bank" "fee"\n  Expenses:Food  2.00 USD\n  Assets:Bank\n', root)
    assert other is not None
    cases: dict[str, sd.IntendedChange] = {
        # An extra entry in the result: the intent inserts nothing.
        "extra": dataclasses.replace(intent, inserts=()),
        # A missing entry: the intent inserts two, the plan one.
        "missing": dataclasses.replace(intent, inserts=intent.inserts * 2),
        # A different entry: the intent inserts the fee at 2.00, the plan at 1.00.
        "different": dataclasses.replace(intent, inserts=(sd.Insertion(root, other),)),
        # The intent removes nothing; the plan deletes the dinner.
        "untargeted delete": dataclasses.replace(intent, removes=()),
    }
    for name, changed in cases.items():
        out = contract.prepare(current, sd.Produced(p.plan, changed), root, base, DESKTOP)
        assert isinstance(out, contract.Refused), name
        assert out.step == "diff", (name, out)
        assert out.reason in ("not_intended_change", "edits_not_intent"), (name, out)


OTHER = "2024-01-01 open Assets:Other\n\n; the other file\n2024-01-02 open Assets:More\n"


def two_files(tmp_path: Path) -> tuple[str, str, dict[str, bytes]]:
    root, current = ledger(tmp_path, {"main.beancount": MAIN + 'include "other.beancount"\n', "other.beancount": OTHER})
    other = str(Path(root).parent / "other.beancount")
    return root, other, current


def test_an_intended_change_in_a_file_the_plan_does_not_change_is_refused(tmp_path: Path) -> None:
    """The intent inserts into the root (the plan does) and into the other file (the plan does not)."""
    root, other, current = two_files(tmp_path)
    p = produced(current, [pr.InsertReq("2024-03-01 open Assets:New\n", root)])
    also = entry_keys.key_of_text("2024-03-01 open Assets:Elsewhere\n", other)
    assert also is not None
    intent = dataclasses.replace(p.intent, inserts=(*p.intent.inserts, sd.Insertion(other, also)))
    out = contract.prepare(current, sd.Produced(p.plan, intent), root, baseline(root), DESKTOP)
    refused(out, "diff", "not_intended_change")


def test_an_intent_that_names_one_entry_twice_is_refused(tmp_path: Path) -> None:
    root, current = ledger(tmp_path)
    p = produced(current, DELETE_DINNER(root))
    twice = dataclasses.replace(p.intent, removes=p.intent.removes * 2)
    refused(
        contract.prepare(current, sd.Produced(p.plan, twice), root, baseline(root), DESKTOP), "diff", "edits_not_intent"
    )


def test_a_second_matching_entry_is_not_the_target(tmp_path: Path) -> None:
    """Two identical entries; the intent removes the first, the plan deletes the second: refused, though the entries
    left are the same as the intended result's."""
    twice = '2024-01-20 * "Shop" "tea"\n  Expenses:Food  1.00 USD\n  Assets:Cash\n'
    root, current = ledger(tmp_path, {})
    text = MAIN + "\n" + twice + "\n" + twice
    Path(root).write_text(text)
    current = {root: text.encode()}
    first, second = se.Target(root, 17, D(2024, 1, 20), "txn"), se.Target(root, 21, D(2024, 1, 20), "txn")
    p_second = produced(current, [pr.DeleteReq(second)])
    p_first = produced(current, [pr.DeleteReq(first)])
    out = contract.prepare(current, sd.Produced(p_second.plan, p_first.intent), root, baseline(root), DESKTOP)
    refused(out, "diff", "edits_not_intent")
    ok(contract.prepare(current, p_first, root, baseline(root), DESKTOP))  # the same intent with its own plan passes


def test_a_target_that_is_not_the_intended_entry_is_refused(tmp_path: Path) -> None:
    root, current = ledger(tmp_path)
    p = produced(current, DELETE_DINNER(root))
    lunch = parser.parse_string(current[root].decode(), root)[0][3]
    assert isinstance(lunch, data.Transaction)
    wrong = sd.IntendedChange((), (), (sd.Removal(at(DINNER, root), entry_keys.entry_key(lunch)),))
    refused(
        contract.prepare(current, sd.Produced(p.plan, wrong), root, baseline(root), DESKTOP),
        "diff",
        "target_not_intended",
    )


def test_a_plugin_generated_or_glob_included_entry_in_the_intent_is_refused(tmp_path: Path) -> None:
    """The intent names an entry the text does not hold at that place: a price `implicit_prices` makes at load, or an
    entry of a file a glob includes, named as if it were in the root."""
    case = tmp_path / "implicit-prices"
    shutil.copytree(CORPUS / "implicit-prices", case)
    root = str(case / "main.beancount")
    current = {root: Path(root).read_bytes()}
    loaded = overlay.load(root, {}, DESKTOP)
    assert isinstance(loaded, overlay.Loaded)
    generated = next(e for e in loaded.entries if isinstance(e, data.Price) and e.meta["filename"] == root)
    txn = next(e for e in parser.parse_string(current[root].decode(), root)[0] if isinstance(e, data.Transaction))
    target = se.Target(root, txn.meta["lineno"], txn.date, "txn")
    p = produced(current, [pr.DeleteReq(target)])
    as_price = sd.IntendedChange((), (), (sd.Removal(target, entry_keys.entry_key(generated)),))
    refused(
        contract.prepare(current, sd.Produced(p.plan, as_price), root, baseline(root), DESKTOP),
        "diff",
        "target_not_intended",
    )

    case = tmp_path / "includes"
    shutil.copytree(CORPUS / "includes", case)
    root = str(case / "main.beancount")
    included = str(case / "years" / "2024.beancount")
    current = {root: Path(root).read_bytes(), included: Path(included).read_bytes()}
    entry = parser.parse_string(current[included].decode(), included)[0][0]
    target = se.Target(included, entry.meta["lineno"], entry.date, "txn")
    p = produced(current, [pr.DeleteReq(target)])
    in_root = sd.IntendedChange(
        (), (), (sd.Removal(dataclasses.replace(target, path=root), entry_keys.entry_key(entry)),)
    )
    out = contract.prepare(current, sd.Produced(p.plan, in_root), root, baseline(root), DESKTOP)
    assert isinstance(out, contract.Refused)
    assert (out.step, out.reason) in (("diff", "edits_not_intent"), ("diff", "not_intended_change")), out


# ---- step 2b: bytes outside the planned spans ----------------------------------------------------------------------


OUTSIDE: list[Callable[[str], str]] = [
    lambda t: t.replace("; a comment\n", "; a comment, changed\n"),  # a comment
    lambda t: t.replace("\n\n; a comment", "\n  \n; a comment"),  # whitespace on a blank line
    lambda t: t.replace("; a comment\n", "; a comment\r\n"),  # a line ending
    lambda t: t.replace("open Assets:Bank USD\n", "open Assets:Bank   USD\n"),  # spaces inside an entry
]


@pytest.mark.parametrize("change", OUTSIDE)
def test_a_candidate_that_differs_outside_the_planned_spans_is_refused(
    change: Callable[[str], str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, current = ledger(tmp_path)
    base = baseline(root)
    p = produced(current, DELETE_DINNER(root))
    doctor(monkeypatch, change)
    refused(contract.prepare(current, p, root, base, DESKTOP), "spans", "outside_spans_changed")


def test_a_candidate_for_a_file_the_plan_does_not_edit_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`apply_edits` answers a second file whose entries are the same and whose comment changed: step 2 sees no entry
    change there, step 2b refuses it."""
    root, other, current = two_files(tmp_path)
    base = baseline(root)
    p = produced(current, DELETE_DINNER(root))
    real = se.apply_edits

    def extra(snap: se.Snapshot, plan: se.EditPlan) -> se.Applied | se.Refusal:
        a = real(snap, plan)
        assert isinstance(a, se.Applied)
        changed = current[other].replace(b"; the other file", b"; changed").decode().encode()
        files = {**a.files, other: changed}
        return se.Applied(files, {**a.before, other: sha(current[other])}, {**a.after, other: sha(changed)}, a.splices)

    monkeypatch.setattr(se, "apply_edits", extra)
    refused(contract.prepare(current, p, root, base, DESKTOP), "spans", "outside_spans_changed")


def spliced(monkeypatch: pytest.MonkeyPatch, change: Callable[[str], str]) -> None:
    """`apply_edits` as a bug inside a span would answer: each splice's new text changed by `change`, the candidate,
    its hash and its record all agreeing with it (so only the plan's own texts can tell)."""
    real = se.apply_edits

    def inside(snap: se.Snapshot, plan: se.EditPlan) -> se.Applied | se.Refusal:
        a = real(snap, plan)
        assert isinstance(a, se.Applied)
        files: dict[str, bytes] = {}
        splices: dict[str, tuple[se.Splice, ...]] = {}
        for path, made in a.splices.items():
            old = snap.files[path].decode()
            parts: list[str] = []
            pos = 0
            out: list[se.Splice] = []
            for sp in sorted(made, key=lambda x: x.start):
                new = change(sp.new)
                parts += [old[pos : sp.start], new]
                pos = sp.end
                out.append(dataclasses.replace(sp, new=new))
            parts.append(old[pos:])
            files[path] = "".join(parts).encode()
            splices[path] = tuple(out)
        return se.Applied(files, a.before, {p: sha(b) for p, b in files.items()}, splices)

    monkeypatch.setattr(se, "apply_edits", inside)


LUNCH_MEMO = '2024-01-05 * "Shop" "lunch"\n  memo: "x"\n  Expenses:Food  10.50 USD\n  Assets:Cash  -10.50 USD\n'
FEE = '2024-02-01 * "Bank" "fee"\n  Expenses:Food  1.00 USD\n  Assets:Bank\n'
INSIDE: list[tuple[str, Callable[[str], str]]] = [
    ("replace", lambda t: t + "; not planned\n"),  # a comment added after the replaced entry
    ("replace", lambda t: t.replace('  memo: "x"\n', '  memo: "x"\n  ; not planned\n')),  # inside it
    ("replace", lambda t: t.replace("\n", "  \n", 1)),  # trailing whitespace on its first line
    ("insert", lambda t: t + "\n"),  # an extra blank line after the inserted entry
    ("insert", lambda t: t.replace("\n2024", "\n; not planned\n2024")),  # a comment before it
    ("token", lambda t: t + " "),  # a space after the new account
]


@pytest.mark.parametrize(("kind", "change"), INSIDE)
def test_a_span_whose_text_is_not_the_planned_text_is_refused(
    kind: str, change: Callable[[str], str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S0116 round 1 F2: the text inside each span is held to the plan's own text (the replace's, the token, the
    insert's with its separators), not to `apply_edits`' record; a comment or whitespace a bug adds there keeps every
    entry the same, so only step 2b can see it."""
    root, current = ledger(tmp_path)
    base = baseline(root)
    requests: dict[str, list[pr.Request]] = {
        "replace": [pr.ReplaceReq(at(LUNCH, root), LUNCH_MEMO)],
        "insert": [pr.InsertReq(FEE, root)],
        "token": [pr.TokenReq(at(LUNCH, root), 8, "Assets:Cash", "Assets:Bank")],
    }
    p = produced(current, requests[kind])
    ok(contract.prepare(current, p, root, base, DESKTOP))
    spliced(monkeypatch, change)
    refused(contract.prepare(current, p, root, base, DESKTOP), "spans", "outside_spans_changed")


def test_a_replaced_text_in_another_line_ending_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A CRLF file: the replaced entry written with LF line ends is not the plan's text."""
    root, current = ledger(tmp_path, {"main.beancount": MAIN.replace("\n", "\r\n")})
    base = baseline(root)
    p = produced(current, [pr.ReplaceReq(at(LUNCH, root), LUNCH_MEMO)])
    assert "\r\n" in ok(contract.prepare(current, p, root, base, DESKTOP)).files[0].text
    spliced(monkeypatch, lambda t: t.replace("\r\n", "\n"))
    refused(contract.prepare(current, p, root, base, DESKTOP), "spans", "outside_spans_changed")


def test_a_recorded_hash_that_is_not_the_candidate_s_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S0116 round 1 F3: the plan's `post` is the hash of the text it ships; a record that says otherwise refuses."""
    root, current = ledger(tmp_path)
    base = baseline(root)
    p = produced(current, DELETE_DINNER(root))
    out = ok(contract.prepare(current, p, root, base, DESKTOP))
    assert out.files[0].post == sha(out.files[0].text.encode())
    real = se.apply_edits

    def wrong_after(snap: se.Snapshot, plan: se.EditPlan) -> se.Applied | se.Refusal:
        a = real(snap, plan)
        assert isinstance(a, se.Applied)
        return se.Applied(a.files, a.before, dict.fromkeys(a.after, "0" * 64), a.splices)

    monkeypatch.setattr(se, "apply_edits", wrong_after)
    refused(contract.prepare(current, p, root, base, DESKTOP), "spans", "outside_spans_changed")


META_PAIRS = [("  xx: Assets:Foo\n", '  xx: "Assets:Foo"\n'), ("  xx: USD\n", '  xx: "USD"\n')]


@pytest.mark.parametrize(("written", "other"), META_PAIRS + [(b, a) for a, b in META_PAIRS])
def test_a_metadata_value_s_spelling_is_held_by_the_bytes(
    written: str, other: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S0116 round 1 F4: Beancount parses `xx: Assets:Foo` and `xx: "Assets:Foo"` (and `USD`, `"USD"`) to one string,
    so no key from the parse tells them apart (`test_entry_keys.py`); a change between them is refused by step 2b,
    in an untargeted entry and inside a replaced one, both ways."""
    text = MAIN + written  # on the balance assertion, the last entry
    root, current = ledger(tmp_path, {"main.beancount": text})
    base = baseline(root)
    p = produced(current, DELETE_DINNER(root))
    doctor(monkeypatch, lambda t: t.replace(written, other))
    refused(contract.prepare(current, p, root, base, DESKTOP), "spans", "outside_spans_changed")
    monkeypatch.undo()
    lunch = LUNCH_MEMO.replace('  memo: "x"\n', written)
    p = produced(current, [pr.ReplaceReq(at(LUNCH, root), lunch)])
    spliced(monkeypatch, lambda t: t.replace(written, other))
    refused(contract.prepare(current, p, root, base, DESKTOP), "spans", "outside_spans_changed")


def test_a_splice_outside_the_planned_spans_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The splices `apply_edits` reports are held to the plan's own spans, not trusted."""
    root, current = ledger(tmp_path)
    base = baseline(root)
    p = produced(current, DELETE_DINNER(root))
    real = se.apply_edits

    def shifted(snap: se.Snapshot, plan: se.EditPlan) -> se.Applied | se.Refusal:
        a = real(snap, plan)
        assert isinstance(a, se.Applied)
        s = a.splices[root][0]
        moved = se.Splice(s.start - 1, s.end, current[root].decode()[s.start - 1 : s.end], "\n", s.at - 1)
        return se.Applied(a.files, a.before, a.after, {root: (moved,)})

    monkeypatch.setattr(se, "apply_edits", shifted)
    refused(contract.prepare(current, p, root, base, DESKTOP), "spans", "outside_spans_changed")


# ---- step 3: the overlay load and the error keys --------------------------------------------------------------------


def test_a_failing_balance_assertion_is_listed_with_its_key_and_never_refuses(tmp_path: Path) -> None:
    root, current = ledger(tmp_path)
    out = ok(prep(root, current, [pr.InsertReq("2024-01-20 balance Assets:Cash  0.00 USD\n", root)]))
    assert [(e.type, e.path, e.line) for e in out.new_errors] == [("BalanceError", root, 17)]
    assert "Balance failed for 'Assets:Cash'" in out.new_errors[0].message
    assert len(out.new_errors[0].key) == 64
    assert out.errors == 1


SNACK = '2024-01-07 * "Shop" "snack"\n  Expenses:Food  5.00 USD\n  Assets:Cash  -5.00 USD\n'


def test_a_payment_dated_before_a_passing_assertion_carries_beancounts_numbers(tmp_path: Path) -> None:
    """S0239 (shared-layer §3.4; protocol v4): the assertion of -14.50 USD on 2024-01-10 passes; a 5.00 USD snack paid
    in cash on 2024-01-07 makes the balance -19.50 USD there. The new error carries the assertion's own amount, the
    balance Beancount computed and the commodity, in the mirror's notation."""
    root, current = ledger(tmp_path)
    out = ok(prep(root, current, [pr.InsertReq(SNACK, root)]))
    [e] = out.new_errors
    assert (e.type, e.account, e.date) == ("BalanceError", "Assets:Cash", D(2024, 1, 10))
    assert e.balance == contract.BalanceOff(expected="-14.50", actual="-19.50", commodity="USD")


def test_a_new_failing_assertion_carries_its_numbers_too(tmp_path: Path) -> None:
    """The engine reports the numbers of every failed assertion; whether it was reconciled before is the guard's
    (`app.ops.guard`, against the baseline)."""
    root, current = ledger(tmp_path)
    out = ok(prep(root, current, [pr.InsertReq("2024-01-20 balance Assets:Cash  0.00 USD\n", root)]))
    [e] = out.new_errors
    assert e.balance == contract.BalanceOff(expected="0.00", actual="-14.50", commodity="USD")


def test_a_parent_accounts_assertion_carries_its_subtree_balance(tmp_path: Path) -> None:
    """Beancount checks an assertion on `Assets:Cash` against the account and every child: 2.00 USD put in a
    sub-account moves it from -14.50 to -12.50."""
    text = MAIN + "2024-01-01 open Assets:Cash:Coins USD\n2024-01-12 balance Assets:Cash  -14.50 USD\n"
    root, current = ledger(tmp_path, {"main.beancount": text})
    coins = '2024-01-11 * "Bank" "coins"\n  Assets:Cash:Coins  2.00 USD\n  Assets:Bank  -2.00 USD\n'
    out = ok(prep(root, current, [pr.InsertReq(coins, root)]))
    [e] = out.new_errors
    assert (e.account, e.date) == ("Assets:Cash", D(2024, 1, 12))
    assert e.balance == contract.BalanceOff(expected="-14.50", actual="-12.50", commodity="USD")


def test_only_the_same_assertions_failing_copy_gives_its_numbers(tmp_path: Path) -> None:
    """A plugin may leave another failing assertion at the assertion's place (its metadata copied): only the copy that
    is the same assertion (account, date, amount) gives the numbers, never a mix of two."""
    root, current = ledger(tmp_path)

    def load(r: str, c: Mapping[str, bytes], policy: Any) -> overlay.LoadResult:
        out = overlay.load(r, c, policy)
        assert isinstance(out, overlay.Loaded), out
        [failing] = [e for e in out.entries if isinstance(e, data.Balance) and e.diff_amount is not None]
        other = failing._replace(amount=Amount(Decimal("1.00"), "USD"), diff_amount=Amount(Decimal("-15.50"), "USD"))
        return dataclasses.replace(out, entries=[*out.entries, other])

    out = ok(prep(root, current, [pr.InsertReq(SNACK, root)], load=load))
    [e] = out.new_errors
    assert e.balance == contract.BalanceOff(expected="-14.50", actual="-19.50", commodity="USD")


def test_copies_of_one_assertion_that_disagree_give_no_numbers(tmp_path: Path) -> None:
    """Two failing copies of the same assertion at its place with different differences (a plugin's): which is the
    balance cannot be told, so the error carries no numbers (the guard then lists nothing for it; it is still a new
    error to acknowledge)."""
    root, current = ledger(tmp_path)

    def load(r: str, c: Mapping[str, bytes], policy: Any) -> overlay.LoadResult:
        out = overlay.load(r, c, policy)
        assert isinstance(out, overlay.Loaded), out
        [failing] = [e for e in out.entries if isinstance(e, data.Balance) and e.diff_amount is not None]
        return dataclasses.replace(
            out, entries=[*out.entries, failing._replace(diff_amount=Amount(Decimal("-1"), "USD"))]
        )

    out = ok(prep(root, current, [pr.InsertReq(SNACK, root)], load=load))
    [e] = out.new_errors
    assert e.balance is None


BIG = "1234567890123456789012345678.99"  # 30 significant digits: past Beancount's 28


@pytest.mark.parametrize(
    ("text", "assertion", "expected"),
    [
        pytest.param(
            "",
            "2024-01-20 balance Assets:Cash  0." + "0" * 62 + "1 USD\n",
            "0." + "0" * 62 + "1",
            id="an amount of 63 decimal places: Beancount's difference is cut",
        ),
        pytest.param(
            '2024-01-02 * "Fund"\n  Assets:Bank  ' + BIG + " USD\n  Expenses:Food  -" + BIG + " USD\n",
            "2024-01-31 balance Assets:Bank  " + BIG + " USD\n",
            BIG,
            id="a 30-digit balance: Beancount's running sum is cut (finance F1)",
        ),
    ],
)
def test_numbers_beancount_may_have_rounded_are_withheld_never_shown_rounded(
    tmp_path: Path, text: str, assertion: str, expected: str
) -> None:
    """S0239 round 1 (finance red team F1, INV-06): Beancount computes the balance and its difference in its 28-digit
    context, so with 28 digits or more they may be rounded (a 60.00 payment would show "off by -59.99"). The error
    keeps the assertion's amount, which names it for the guard, and carries no balance: never a rounded number."""
    root, current = ledger(tmp_path, {"main.beancount": MAIN + text + assertion})
    payment = '2024-01-10 * "Shop" "rent"\n  Expenses:Food  60.00 USD\n  Assets:Bank  -60.00 USD\n'
    out = ok(prep(root, current, [pr.InsertReq(payment if text else SNACK, root)]))
    [e] = [n for n in out.new_errors if n.balance is not None and n.balance.expected == expected]
    assert e.balance == contract.BalanceOff(expected=expected, actual=None, commodity="USD")


def test_28_digits_are_enough_to_withhold_the_numbers(tmp_path: Path) -> None:
    """A balance of 28 significant digits: Beancount rounds the 60.01 payment's result (…507.79 becomes …507.8), so
    28 digits, not only more, withhold the numbers (S0239 round 1)."""
    big = "123456789012345678901234567.8"  # 28 significant digits
    fund = '2024-01-02 * "Fund"\n  Assets:Bank  ' + big + " USD\n  Expenses:Food  -" + big + " USD\n"
    root, current = ledger(
        tmp_path, {"main.beancount": MAIN + fund + "2024-01-31 balance Assets:Bank  " + big + " USD\n"}
    )
    rent = '2024-01-10 * "Shop" "rent"\n  Expenses:Food  60.01 USD\n  Assets:Bank  -60.01 USD\n'
    out = ok(prep(root, current, [pr.InsertReq(rent, root)]))
    [e] = [n for n in out.new_errors if n.account == "Assets:Bank"]
    assert e.balance == contract.BalanceOff(expected=big, actual=None, commodity="USD")


def test_27_digits_are_shown_exactly(tmp_path: Path) -> None:
    """S0239 round 2 (finance F-R2-2; must pass beside the 28-digit cases): a reconciled balance of 27 significant
    digits and a 60.00 payment are below Beancount's 28, so the numbers are exact and shown."""
    big = "1234567890123456789012345.67"  # 27 significant digits
    fund = '2024-01-02 * "Fund"\n  Assets:Bank  ' + big + " USD\n  Expenses:Food  -" + big + " USD\n"
    root, current = ledger(
        tmp_path, {"main.beancount": MAIN + fund + "2024-01-31 balance Assets:Bank  " + big + " USD\n"}
    )
    rent = '2024-01-10 * "Shop" "rent"\n  Expenses:Food  60.00 USD\n  Assets:Bank  -60.00 USD\n'
    out = ok(prep(root, current, [pr.InsertReq(rent, root)]))
    [e] = [n for n in out.new_errors if n.account == "Assets:Bank"]
    assert e.balance == contract.BalanceOff(expected=big, actual="1234567890123456789012285.67", commodity="USD")


PEAK = "".join(
    [
        'option "operating_currency" "USD"\n',
        "2024-01-01 open Assets:Cash\n",
        "2024-01-01 open Expenses:Food\n",
        "2024-01-01 open Equity:Open\n",
        '2024-01-02 * "fund"\n  Assets:Cash  1234567890123456789012345678.99 USD\n',
        "  Equity:Open  -1234567890123456789012345678.99 USD\n",
        '2024-01-02 * "x"\n  Expenses:Food  0.01 USD\n  Assets:Cash  -0.01 USD\n',
        '2024-01-03 * "x"\n  Expenses:Food  1234567890123456789012345600 USD\n',
        "  Assets:Cash  -1234567890123456789012345600 USD\n",
        "2024-01-31 balance Assets:Cash 78.98 ~ 0.05 USD\n",
    ]
)


def test_a_running_sum_that_passed_28_digits_gives_beancounts_rounded_balance(tmp_path: Path) -> None:
    """Stated limit, pinned (S0239 round 2, finance F-R2-1; the orchestrator's ruling: kept, BL-0408): the cash went
    past 28 digits and came back to 78.98; Beancount's running sum lost the cent there, so the balance it reports
    after a 10.00 payment is its rounded one, and the numbers are short enough to be shown. A fix (a running-sum check)
    changes this expected output on purpose."""
    root, current = ledger(tmp_path, {"main.beancount": PEAK})
    pay = '2024-01-20 * "x"\n  Expenses:Food  10.00 USD\n  Assets:Cash  -10.00 USD\n'
    out = ok(prep(root, current, [pr.InsertReq(pay, root)]))
    [e] = [n for n in out.new_errors if n.account == "Assets:Cash"]
    # the true balance is 68.98 (off by -10.00); Beancount's running sum rounded 1234…678.98 to 1234…679.0
    assert e.balance == contract.BalanceOff(expected="78.98", actual="69.00", commodity="USD")


def with_difference(diff: str) -> Callable[[str, Mapping[str, bytes], Any], overlay.LoadResult]:
    """The candidate's load with the failing assertion's difference replaced by `diff` (Beancount's field), to reach
    each digit check on its own."""

    def load(r: str, c: Mapping[str, bytes], policy: Any) -> overlay.LoadResult:
        out = overlay.load(r, c, policy)
        assert isinstance(out, overlay.Loaded), out
        entries = [
            e._replace(diff_amount=Amount(Decimal(diff), "USD"))
            if isinstance(e, data.Balance) and e.diff_amount is not None
            else e
            for e in out.entries
        ]
        return dataclasses.replace(out, entries=entries)

    return load


@pytest.mark.parametrize(
    ("diff", "why"),
    [
        pytest.param("14.49999999999999999999999999", "a 28-digit difference whose sum is short", id="the difference"),
        pytest.param("1E+30", "a 1-digit difference whose sum has 31 digits", id="the balance"),
    ],
)
def test_each_number_with_28_digits_withholds_them(tmp_path: Path, diff: str, why: str) -> None:
    """The amount (-14.50), Beancount's difference and the balance are each asked: a difference that may be rounded
    withholds the numbers even when the balance it gives is short, and a balance with 28 digits or more does too."""
    root, current = ledger(tmp_path)
    out = ok(prep(root, current, [pr.InsertReq(SNACK, root)], load=with_difference(diff)))
    [e] = out.new_errors
    assert e.balance == contract.BalanceOff(expected="-14.50", actual=None, commodity="USD"), why


def test_an_assertion_in_a_currency_its_account_does_not_take_carries_its_numbers_on_both_errors(
    tmp_path: Path,
) -> None:
    """S0239 round 1 (verifier V4): Beancount reports the currency and still checks the amount (0 EUR held against
    5.00 EUR asserted), so both of the assertion's errors carry its numbers; the guard lists it once."""
    root, current = ledger(tmp_path)
    out = ok(prep(root, current, [pr.InsertReq("2024-01-20 balance Assets:Bank  5.00 EUR\n", root)]))
    assert sorted(e.message.split(":")[0] for e in out.new_errors) == [
        "Balance failed for 'Assets",
        "Invalid currency 'EUR' for Balance directive",
    ]
    assert {e.balance for e in out.new_errors} == {contract.BalanceOff(expected="5.00", actual="0.00", commodity="EUR")}


BROKER = "".join(
    [
        "2024-01-01 open Assets:Broker\n",
        "2024-01-01 open Assets:Pay USD\n",
        '2024-01-02 * "buy"\n',
        "  Assets:Broker  1 HOO {10 USD}\n",
        "  Assets:Pay\n",
    ]
)
SELL = '2024-01-03 * "sell"\n  Assets:Broker  -1 HOO {11 USD}\n  Assets:Pay\n'


def test_a_booking_error_is_listed_and_never_refuses(tmp_path: Path) -> None:
    root, current = ledger(tmp_path, {"main.beancount": BROKER})
    out = ok(prep(root, current, [pr.InsertReq(SELL, root)]))
    assert [e.type for e in out.new_errors] == ["ReductionError"]
    assert out.new_errors[0].balance is None  # only a failed balance assertion carries numbers (S0239)


def test_a_plugin_error_is_listed_and_never_refuses(tmp_path: Path) -> None:
    text = 'plugin "beancount.plugins.check_commodity"\n2024-01-01 commodity USD\n' + MAIN.split("\n", 1)[1]
    root, current = ledger(tmp_path, {"main.beancount": text})
    out = ok(
        prep(root, current, [pr.InsertReq('2024-02-01 * "x"\n  Assets:Cash  1 EUR\n  Assets:Bank  -1 EUR\n', root)])
    )
    assert "CheckCommodityError" in [e.type for e in out.new_errors]


def test_an_old_error_is_not_new_after_a_splice_shifts_its_line(tmp_path: Path) -> None:
    """A failing assertion and a booking error (whose message holds the posting's line) are in the baseline; a replace
    above them adds a line, so both move down one line, and neither is new."""
    text = BROKER + SELL + "2024-01-10 balance Assets:Pay  5 USD\n"
    root, current = ledger(tmp_path, {"main.beancount": text})
    base = baseline(root)
    loaded = overlay.load(root, {}, DESKTOP)
    assert isinstance(loaded, overlay.Loaded), loaded
    assert sorted(type(e).__name__ for e in loaded.reported) == ["BalanceError", "ReductionError"]
    assert sum(base.values()) == 2  # the keys are digests since S1022: one each
    buy = se.Target(root, 3, D(2024, 1, 2), "txn")
    out = ok(
        prep(
            root,
            current,
            [pr.ReplaceReq(buy, '2024-01-02 * "buy"\n  memo: "x"\n  Assets:Broker  1 HOO {10 USD}\n  Assets:Pay\n')],
            base,
        )
    )
    assert out.new_errors == ()
    assert out.errors == 2


def test_a_second_copy_of_an_old_error_is_new(tmp_path: Path) -> None:
    text = MAIN + "2024-01-11 balance Assets:Cash  1.00 USD\n"
    root, current = ledger(tmp_path, {"main.beancount": text})
    out = ok(prep(root, current, [pr.InsertReq("2024-01-11 balance Assets:Cash  1.00 USD\n", root)]))
    assert [e.type for e in out.new_errors] == ["BalanceError"]


def test_a_load_refusal_keeps_its_subject_and_its_line(tmp_path: Path) -> None:
    """S0116 round 1 F5: what the load refused (a plugin's name, a file) and the line Beancount failed on."""
    root, current = ledger(tmp_path)

    def failed(r: str, c: Mapping[str, bytes], policy: object) -> overlay.LoadResult:
        return overlay.LoadRefused("beancount-failed", "my_plugin", 7)

    out = refused(prep(root, current, DELETE_DINNER(root), load=failed), "load", "beancount-failed")
    assert (out.path, out.line) == ("my_plugin", 7)


def test_a_load_that_cannot_run_refuses(tmp_path: Path) -> None:
    root, current = ledger(tmp_path, {"main.beancount": MAIN + 'include "secret.beancount.gpg"\n'})
    (Path(root).parent / "secret.beancount.gpg").write_bytes(b"not read: an encrypted file is never decrypted\n")
    out = prep(root, current, DELETE_DINNER(root), base=Counter())
    refused(out, "load", "encrypted")


def test_a_path_that_is_not_absolute_and_normal_is_refused(tmp_path: Path) -> None:
    root, current = ledger(tmp_path)
    odd = root.replace(f"{os.sep}L{os.sep}", f"{os.sep}L{os.sep}.{os.sep}")  # this OS's separator
    assert odd != root
    p = produced({odd: current[root]}, [pr.DeleteReq(at(DINNER, odd))])
    refused(contract.prepare({odd: current[root]}, p, root, baseline(root), DESKTOP), "apply", "path_not_normal")


# ---- the D1 write corpus --------------------------------------------------------------------------------------------

CASES: dict[str, Any] = tomllib.loads((CORPUS / "cases.toml").read_text("utf-8"))
LOAD_CASES = sorted(k for k, v in CASES.items() if v["expect"] == "load")
SUFFIXES = (".beancount", ".bean")


def corpus_requests(case_dir: Path, current: Mapping[str, bytes]) -> list[tuple[str, list[pr.Request]]]:
    """Per case, three producer runs: a note inserted on the first account opened in the root (routed as Fava would,
    else at the root's end), the last entry of the last file deleted, and the first transaction's first posting
    renamed to its second posting's account (where the case has a transaction with two postings)."""
    root = str(case_dir / "main.beancount")
    entries = {p: parser.parse_string(b.decode(), p)[0] for p, b in current.items()}
    out: list[tuple[str, list[pr.Request]]] = []
    opened = next(e for es in entries.values() for e in es if isinstance(e, data.Open))
    out.append(("insert", [pr.InsertReq(f'2099-01-01 note {opened.account} "s0116"\n', root)]))
    last_file = next(p for p in reversed(list(entries)) if entries[p])
    last = entries[last_file][-1]
    assert last.meta is not None
    out.append(("delete", [pr.DeleteReq(se.Target(last_file, int(last.meta["lineno"]), last.date, pr_keyword(last)))]))
    for path, es in entries.items():
        txn = next((e for e in es if isinstance(e, data.Transaction) and len(e.postings) >= 2), None)
        if txn is None or txn.postings[0].account == txn.postings[1].account:
            continue
        first = txn.postings[0]
        assert first.meta is not None
        target = se.Target(path, int(txn.meta["lineno"]), txn.date, "txn")
        line = int(first.meta["lineno"])
        out.append(("token", [pr.TokenReq(target, line, first.account, txn.postings[1].account)]))
        break
    return out


KEYWORDS: dict[type, se.Keyword] = {
    data.Transaction: "txn",
    data.Open: "open",
    data.Close: "close",
    data.Balance: "balance",
    data.Pad: "pad",
    data.Note: "note",
    data.Document: "document",
    data.Price: "price",
    data.Event: "event",
    data.Query: "query",
    data.Custom: "custom",
    data.Commodity: "commodity",
}


def pr_keyword(entry: data.Directive) -> se.Keyword:
    return KEYWORDS[type(entry)]


def forget_plugins(folder: Path) -> None:
    """As a fresh engine would start (engine/CLAUDE.md: one load with plugins per process)."""
    for name, module in list(sys.modules.items()):
        file = getattr(module, "__file__", None)
        if isinstance(file, str) and Path(file).resolve().is_relative_to(folder.resolve()):
            del sys.modules[name]


def oracle_new_errors(case_dir: Path, written: Path, files: Mapping[str, str]) -> Counter[str]:
    """Independent of prepare: the case copied again, the candidate texts written into the copy, Beancount's own
    loader on it, its errors keyed and compared with Beancount's own loader on the case as it is."""
    shutil.copytree(case_dir, written)
    for path, text in files.items():
        (written / Path(path).relative_to(case_dir)).write_bytes(text.encode())
    forget_plugins(case_dir)
    old = loader.load_file(str(case_dir / "main.beancount"))
    forget_plugins(case_dir)
    new = loader.load_file(str(written / "main.beancount"))
    forget_plugins(written)

    # The copy's paths are another folder's: keyed as if they were the case's own; the entries left out (a `document`
    # entry holds the copy's path).
    def plain(made: rows.ErrorRows) -> rows.ErrorRows:
        out: list[rows.Row] = []
        for _, path, line, message, kind, _ in made.errors:
            here = None if path is None else str(path).replace(str(written), str(case_dir))
            out.append((0, here, line, str(message).replace(str(written), str(case_dir)), kind, None))
        return rows.ErrorRows(out, [])

    after = entry_keys.error_keys(plain(rows.error_rows(new[1])))
    return after - entry_keys.error_keys(plain(rows.error_rows(old[1])))


def strip_entries(errors: tuple[contract.NewError, ...]) -> Counter[str]:
    """The new errors keyed as `oracle_new_errors` keys them (the entry left out: the oracle's copy holds other
    paths in its `document` entries)."""
    return entry_keys.error_keys(rows.ErrorRows([(0, e.path, e.line, e.message, e.type, None) for e in errors], []))


def corpus_case(case: str, tmp_path: Path) -> int:
    case_dir = tmp_path / "case"
    shutil.copytree(CORPUS / case, case_dir, ignore=shutil.ignore_patterns("__pycache__"))
    current = {str(p): p.read_bytes() for p in sorted(case_dir.rglob("*")) if p.is_file() and p.name.endswith(SUFFIXES)}
    root = str(case_dir / "main.beancount")
    count = 0
    for name, requests in corpus_requests(case_dir, current):
        forget_plugins(case_dir)
        base = baseline(root)
        forget_plugins(case_dir)
        out = prep(root, current, requests, base)
        assert isinstance(out, contract.Prepared), (case, name, out)
        expected = oracle_new_errors(case_dir, tmp_path / f"{name}-written", {f.path: f.text for f in out.files})
        assert strip_entries(out.new_errors) == expected, (case, name)
        count += 1
    return count


def test_the_d1_corpus_edits_are_prepared_with_the_new_errors_beancount_reports(
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    """Every `load` case of the D1 write corpus (no parametrize: a case cannot be switched off by an empty list); the
    counts are the population recorded in the S0116 journal's Hand-off."""
    failures: list[str] = []
    runs = 0
    for case in LOAD_CASES:
        try:
            runs += corpus_case(case, tmp_path_factory.mktemp(case))
        except AssertionError as e:
            failures.append(f"{case}: {e}")
    assert failures == []
    assert (len(LOAD_CASES), runs) == (17, 48)
