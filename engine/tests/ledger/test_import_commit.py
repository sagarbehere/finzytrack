"""The `import.commit` producer (`ledger.core.import_commit`; A-import I7; S1538; INV-14, BL-0014).

Every expectation comes from the spec (ADR-0026, ADR-0027, A-import B.2) and from Beancount: its own parse of the new
text, its own loader on a written copy for the errors a plan adds. Plans go through `contract.prepare`.
"""

from __future__ import annotations

import dataclasses
import datetime
import os
import shutil
import sys
from collections import Counter
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from beancount.core import data
from beancount.core.amount import Amount
from beancount.parser import parser

from ledger_engine.ledger import beancount_port as port
from ledger_engine.ledger import contract, overlay
from ledger_engine.ledger.core import entry_keys, undo
from ledger_engine.ledger.core import import_commit as ic
from ledger_engine.ledger.core import semantic_diff as sd
from ledger_engine.ledger.core import source_edit as se
from ledger_engine.ledger.policy import DESKTOP
from ledger_engine.mirror.core import rows
from tests.ledger.contract_support import (
    CORPUS,
    LOAD_CASES,
    SUFFIXES,
    baseline,
    forget_plugins,
    oracle_new_errors,
    strip_entries,
)
from tests.ledger.import_commit_support import BANK, CARD, FOOD, H1, H2, H3, draft, request
from tests.ledger.producers_property_support import record
from tests.ledger.txn_batch_support import Ledger

pytestmark = [
    pytest.mark.inv("INV-01"),
    pytest.mark.inv("INV-02"),
    pytest.mark.inv("INV-06"),
    pytest.mark.inv("INV-14"),
    pytest.mark.inv("INV-21"),
    pytest.mark.inv("INV-22"),
]

HEAD = (
    'option "operating_currency" "USD"\n'
    f"2024-01-01 open {BANK} USD\n"
    f"2024-01-01 open {CARD} USD\n"
    f"2024-01-01 open {FOOD} USD\n"
    "2024-01-01 open Assets:Transfer USD\n"
    "; my notes\n"
)
DUP = "~dup2"


def entry(*lines: str, account: str = BANK, head: str = '2024-01-05 * "old"') -> str:
    """A written transaction: `lines` under its first line, then a posting on `account`."""
    return "\n".join([head, *lines, f"  {account}  -1.00 USD", f"  {FOOD}  1.00 USD"]) + "\n"


def keyed(key: str, account: str = BANK) -> str:
    return f'2024-01-05 * "old"\n  {account}  -1.00 USD\n    import-key: "{key}"\n  {FOOD}  1.00 USD\n'


def make(tmp_path: Path, tail: str = "", **more: str) -> Ledger:
    files = {f"{n}.beancount": t for n, t in more.items()}
    includes = "".join(f'include "{n}"\n' for n in files)
    return Ledger.make(tmp_path, {"main.beancount": HEAD + includes + tail, **files})


def run(lg: Ledger, *drafts: ic.Draft) -> sd.Produced | se.Refusal:
    return ic.produce(se.Snapshot(lg.files), request(*drafts), lg.root)


def prepared(lg: Ledger, *drafts: ic.Draft) -> contract.Prepared:
    made = run(lg, *drafts)
    assert isinstance(made, sd.Produced), made
    out = contract.prepare(lg.files, made, lg.root, baseline(lg.root), DESKTOP, baseline_sums={})
    forget_plugins(lg.folder)
    assert isinstance(out, contract.Prepared), out
    return out


def refused(lg: Ledger, reason: str, at: int, *drafts: ic.Draft) -> se.Refusal:
    made = run(lg, *drafts)
    assert isinstance(made, se.Refusal), made
    assert made.reason == reason, made
    assert made.detail.startswith(f"drafts[{at}]: "), made
    return made


def after(lg: Ledger, *drafts: ic.Draft, name: str = "main.beancount") -> str:
    return {f.path: f.text for f in prepared(lg, *drafts).files}[lg.path(name)]


# ---- what is written ------------------------------------------------------------------------------------------------


def test_each_draft_is_written_as_it_is_with_its_key_on_the_anchor_posting(tmp_path: Path) -> None:
    """A-import I7's vectors include a line with a reference: the line's own element, then `upi`."""
    lg = make(tmp_path)
    upi = draft(
        (H1, "v1:upi:8841"),
        amount="-450.000",
        txn_date="2024-02-01",
        memo='UPI/"SWIGGY"\\8841',
        tags=("b", "a"),
        links=("trip",),
        flag="!",
    )
    salary = draft("v1:ofx:F-1", date="2024-02-01", amount="3000", payee=None, narration="", other="Assets:Transfer")
    assert after(lg, upi, salary) == (
        HEAD + '\n2024-02-01 * ""\n'
        f"  {BANK}  3000 USD\n"
        '    import-key: "v1:ofx:F-1"\n'
        "  Assets:Transfer  -3000 USD\n"
        '\n2024-02-03 ! "Cafe" "coffee" #a #b ^trip\n'
        "  txn-date: 2024-02-01\n"
        '  memo: "UPI/\\"SWIGGY\\"\\\\8841"\n'
        f"  {BANK}  -450.000 USD\n"
        f'    import-key: "{H1} v1:upi:8841"\n'
        f"  {FOOD}  450.000 USD\n"
    )


def test_beancount_reads_back_exactly_the_drafts_and_only_the_contracts_metadata(tmp_path: Path) -> None:
    lg = make(tmp_path)
    one = draft(
        (H1, "v1:neft:N/1"),
        txn_date="2024-02-02",
        memo="raw",
        others=(ic.Other(FOOD, "4.00", "USD"), ic.Other("Assets:Transfer", "0.50", "USD")),
    )
    entries = [e for e in parser.parse_string(after(lg, one))[0] if isinstance(e, data.Transaction)]
    (t,) = entries
    meta = {k: v for k, v in t.meta.items() if k not in entry_keys.LOCATION}
    assert meta == {"txn-date": datetime.date(2024, 2, 2), "memo": "raw"}
    legs = [
        (p.account, p.units, {k: v for k, v in (p.meta or {}).items() if k not in entry_keys.LOCATION})
        for p in t.postings
    ]
    assert legs == [
        (BANK, Amount(Decimal("-4.50"), "USD"), {"import-key": f"{H1} v1:neft:N/1"}),
        (FOOD, Amount(Decimal("4.00"), "USD"), {}),
        ("Assets:Transfer", Amount(Decimal("0.50"), "USD"), {}),
    ]


@pytest.mark.parametrize("ending", ["", "\n", "crlf"])
def test_every_old_byte_stays(tmp_path: Path, ending: str) -> None:
    """A file with no final newline, blank lines at its end, and CRLF line ends: the old bytes are the new text's
    start, the new lines in the file's own line ends."""
    text = (HEAD + "; the end").replace("\n", "\r\n") if ending == "crlf" else HEAD + "; the end" + ending
    lg = Ledger.make(tmp_path, {"main.beancount": text})
    got = after(lg, draft())
    assert got.startswith(text)
    assert ("\r\n" in got) == (ending == "crlf")
    if ending == "crlf":
        assert "\n" not in got.replace("\r\n", "")


def test_each_transaction_goes_to_its_routed_file_all_in_one_plan(tmp_path: Path) -> None:
    """Fava's `insert-entry` options route by account: the card's lines to one file, the bank's to another, the rest to
    the root's end; one plan holds the three files."""
    card = '2000-01-01 custom "fava-option" "insert-entry" "Liabilities:Card"\n; the card\'s end\n'
    bank = '; bank\n2000-01-01 custom "fava-option" "insert-entry" "Assets:Bank"\n'
    lg = make(tmp_path, card=card, bank=bank)
    other = draft(H3, account="Assets:Transfer")
    out = prepared(lg, draft(H1), draft(H2, account=CARD), other)
    texts = {Path(f.path).name: f.text for f in out.files}
    assert sorted(texts) == ["bank.beancount", "card.beancount", "main.beancount"]
    assert [H1 in texts["bank.beancount"], H2 in texts["card.beancount"], H3 in texts["main.beancount"]] == [True] * 3
    assert sum(t.count("import-key") for t in texts.values()) == 3
    assert texts["card.beancount"].endswith(card)


def test_one_draft_refused_plans_none_of_the_others(tmp_path: Path) -> None:
    lg = make(tmp_path, keyed(H2))
    refused(lg, "import_key_in_ledger", 1, draft(H1), draft(H2), draft(H3))


def test_no_draft_is_no_request(tmp_path: Path) -> None:
    made = run(make(tmp_path))
    assert isinstance(made, se.Refusal)
    assert made.reason == "bad_request"


# ---- already in the ledger (INV-14) ---------------------------------------------------------------------------------

UNIQUE = [H1, "v1:ofx:F-1", "v1:email:" + "a" * 32, "v1:emailh:" + "b" * 32]


@pytest.mark.parametrize("key", UNIQUE)
@pytest.mark.parametrize("where", ["main", "included"])
def test_a_line_the_ledger_holds_on_its_account_is_refused(tmp_path: Path, key: str, where: str) -> None:
    """Whatever its date, amount and payee say: the ledger states the key (here another amount and date). The rent
    line of S1510 is refused too, never left out silently: kept, it is sent with a `~dup<n>`."""
    lg = make(tmp_path, keyed(key)) if where == "main" else make(tmp_path, old=keyed(key))
    refused(lg, "import_key_in_ledger", 0, draft(key))


def test_a_key_the_ledger_holds_among_others_is_refused(tmp_path: Path) -> None:
    """A link appends a line's elements to an entry's set (ADR-0026): a later element counts as the first does."""
    lg = make(tmp_path, keyed(f"v1:email:{'a' * 32}  {H1}"))
    refused(lg, "import_key_in_ledger", 0, draft(H1))


@pytest.mark.parametrize("gap", ["\t", "\n", "  \t "])
def test_a_key_after_any_white_space_counts(tmp_path: Path, gap: str) -> None:
    refused(make(tmp_path, keyed(f"{H2}{gap}{H1}")), "import_key_in_ledger", 0, draft(H1))


def test_a_key_on_any_posting_of_an_entry_counts(tmp_path: Path) -> None:
    """A hand edit may put the anchor posting last."""
    old = f'2024-01-05 * "old"\n  {FOOD}  1.00 USD\n  {BANK}  -1.00 USD\n    import-key: "{H1}"\n'
    refused(make(tmp_path, old), "import_key_in_ledger", 0, draft(H1))


def test_a_key_forced_with_a_free_number_is_written_beside_the_plain_one(tmp_path: Path) -> None:
    lg = make(tmp_path, keyed(H1))
    assert f'import-key: "{H1}{DUP}"' in after(lg, draft(H1 + DUP))


@pytest.mark.parametrize("n", [2, 9, 10, 27])
def test_a_number_already_taken_is_refused(tmp_path: Path, n: int) -> None:
    lg = make(tmp_path, keyed(H1) + "\n" + keyed(f"{H1}~dup{n}"))
    refused(lg, "import_key_in_ledger", 0, draft(f"{H1}~dup{n}"))
    assert isinstance(run(lg, draft(f"{H1}~dup{n + 1}")), sd.Produced)


def test_a_plain_key_is_not_its_numbered_one(tmp_path: Path) -> None:
    """ADR-0026: elements are compared with their suffix. The first line of a repeated bank id left out, the second
    kept: the plain one can still be imported."""
    assert isinstance(run(make(tmp_path, keyed(H1 + DUP)), draft(H1)), sd.Produced)


# Stated limits (the owner, 2027-01-02: warn before the save, never refuse; the warning is I8's, BL-1595). Each test
# holds what happens today and the error Beancount lists for it, so a change of either is seen.


def _listed(lg: Ledger) -> list[tuple[str, str | None, int | None]]:
    """The errors of the ledger as it is, as the mirror stores them: the type, the file's name and the line."""
    loaded = overlay.load(lg.root, {}, DESKTOP)
    assert isinstance(loaded, overlay.Loaded), loaded
    rows_ = rows.error_rows(loaded.reported).errors
    return [
        (str(kind), Path(str(path)).name, line if isinstance(line, int) else None)
        for _, path, line, _, kind, _ in rows_
    ]


@pytest.mark.parametrize("pattern", ["old.beancount", "years/*.beancount"])
def test_stated_limit_a_key_in_an_absent_file_is_not_seen(tmp_path: Path, pattern: str) -> None:
    """DS-F1: the `include` names a file that is not there, or a pattern that matches nothing. Beancount's error has no
    file and no line, and its type is a failed plugin's too; the load's stamp states the pattern."""
    lg = make(tmp_path, f'include "{pattern}"\n')
    assert isinstance(run(lg, draft(H1)), sd.Produced)
    assert _listed(lg) == [("LoadError", "<load>", 0)]
    loaded = overlay.load(lg.root, {}, DESKTOP)
    assert isinstance(loaded, overlay.Loaded)
    # the folder, then the pattern as the ledger writes it: on Windows its "/" stays
    assert loaded.fingerprint.globs == ((os.path.join(lg.folder, pattern), ()),)


@pytest.mark.parametrize(
    ("old", "new", "kind", "at"),
    [
        ("-1.00 USD", "-1.00 USD USD", "ParserSyntaxError", "-1.00 USD USD"),  # the whole entry is not read
        ("2024-01-05", "2024-02-31", "LexerError", "2024-02-31"),
        ("    import-key", "foo\n    import-key", "LexerError", "foo"),
        ("    import-key", "\n    import-key", "ParserSyntaxError", "    import-key"),  # a blank line ends the entry
    ],
)
def test_stated_limit_a_key_in_text_beancount_does_not_read_is_not_seen(
    tmp_path: Path, old: str, new: str, kind: str, at: str
) -> None:
    """DS-F2: Beancount's error names the file and the line, by a type no accounting error has."""
    text = keyed(H1)
    assert old in text
    lg = make(tmp_path, text.replace(old, new))
    assert isinstance(run(lg, draft(H1)), sd.Produced)
    line = lg.files[lg.root].decode().split(at)[0].count("\n") + 1
    assert (kind, "main.beancount", line) in _listed(lg)


def test_stated_limit_a_second_key_line_is_not_seen(tmp_path: Path) -> None:
    """V-1: Beancount keeps a posting's first `import-key` line, and an entry's first `ofx_id` line."""
    two = keyed(H2).replace(f'    import-key: "{H2}"\n', f'    import-key: "{H2}"\n    import-key: "{H1}"\n')
    lg = make(tmp_path, two)
    refused(lg, "import_key_in_ledger", 0, draft(H2))
    assert isinstance(run(lg, draft(H1)), sd.Produced)
    assert [kind for kind, *_ in _listed(lg)] == ["ParserError"]
    lg.files[lg.root] = (HEAD + entry('  ofx_id: "F-1"', '  ofx_id: "F-2"', f'  source_account: "{BANK}"')).encode()
    refused(lg, "import_key_in_ledger", 0, draft("v1:ofx:F-1"))
    assert isinstance(run(lg, draft("v1:ofx:F-2")), sd.Produced)


def test_stated_limit_a_key_whose_posting_was_moved_is_not_seen(tmp_path: Path) -> None:
    """V-2: an import saved, its anchor posting then moved to another account by hand."""
    lg = make(tmp_path)
    saved = after(lg, draft(H1))
    lg.files[lg.root] = saved.encode()
    refused(lg, "import_key_in_ledger", 0, draft(H1))
    lg.files[lg.root] = saved.replace(f"  {BANK}  -4.50", f"  {BANK}:Joint  -4.50").encode()
    assert isinstance(run(lg, draft(H1)), sd.Produced)


def test_the_same_key_on_another_account_is_planned(tmp_path: Path) -> None:
    """Nothing states that it is the same line: an `h:` key names no account. Sub-accounts and parents are others."""
    for account in (CARD, "Assets:Bank:Checking:Joint", "Assets:Bank"):
        folder = tmp_path / account.replace(":", "_")
        folder.mkdir()
        assert isinstance(run(make(folder, keyed(H1, account)), draft(H1)), sd.Produced), account


def test_a_bank_reference_two_lines_share_is_planned(tmp_path: Path) -> None:
    """ADR-0026 (amendment of 2026-12-17, item 3): a payment and its reversal carry one reference, in the ledger or in
    the request; only the line's own element tells it. Must not pass: the reversal refused."""
    lg = make(tmp_path, keyed(f"{H3} v1:upi:77"))
    out = prepared(lg, draft((H1, "v1:upi:77")), draft((H2, "v1:upi:77"), amount="4.50"))
    assert out.entries is not None
    assert len(out.entries) == 2


def test_a_taken_number_on_a_reference_is_refused(tmp_path: Path) -> None:
    lg = make(tmp_path, keyed(f"{H3} v1:upi:77{DUP}"))
    refused(lg, "import_key_in_ledger", 0, draft((H1, f"v1:upi:77{DUP}")))
    twice = [draft((h, f"v1:upi:78{DUP}")) for h in (H1, H2)]
    refused(lg, "import_key_twice", 1, *twice)


def test_two_drafts_of_one_request_with_one_key_are_refused(tmp_path: Path) -> None:
    lg = make(tmp_path)
    refused(lg, "import_key_twice", 2, draft(H1), draft(H2), draft(H1, amount="-9.00", date="2024-03-09"))
    refused(lg, "import_key_twice", 1, draft(H1 + DUP), draft(H1 + DUP))


def test_two_drafts_with_one_key_on_two_accounts_or_numbered_apart_are_planned(tmp_path: Path) -> None:
    assert isinstance(run(make(tmp_path), draft(H1), draft(H1, account=CARD), draft(H1 + DUP)), sd.Produced)


def test_a_key_on_the_transaction_itself_names_no_account(tmp_path: Path) -> None:
    """ADR-0026: the key stands on a posting, "never on the transaction"."""
    assert isinstance(run(make(tmp_path, entry(f'  import-key: "{H1}"')), draft(H1)), sd.Produced)


# The v0.3 ids (INV-21). The hashed vector: printf '%s' 'F 1' | sha256sum | cut -c1-32
HASHED = "v1:ofx:89f125c95a00512d422fda9039b246c8"
UMLAUT = "v1:ofx:a190b074c70ec22834325042041dd9d7"  # of "Ä/1" in UTF-8, as `test_match_keys.py` freezes it
EMPTY = "v1:ofx:e3b0c44298fc1c149afbf4c8996fb924"  # of no bytes: what a line with an empty id is keyed by


@pytest.mark.parametrize(
    ("lines", "key"),
    [
        (['  ofx_id: "F-1"'], "v1:ofx:F-1"),
        (['  external_id: "F-1"', '  external_id_type: "OFX"'], "v1:ofx:F-1"),
        (['  external_id: "F-1"', '  external_id_type: " ofx "'], "v1:ofx:F-1"),
        (['  ofx_id: "F 1"'], HASHED),
        (['  ofx_id: "Ä/1"'], UMLAUT),
    ],
)
def test_a_line_v03_imported_is_refused_on_the_account_its_entry_states(
    tmp_path: Path, lines: list[str], key: str
) -> None:
    lg = make(tmp_path, entry(*lines, f'  source_account: "{BANK}"'))
    refused(lg, "import_key_in_ledger", 0, draft(key))
    assert isinstance(run(lg, draft(key + DUP)), sd.Produced)
    assert isinstance(run(lg, draft(key, account=CARD)), sd.Produced)


@pytest.mark.parametrize(
    "lines",
    [
        ['  ofx_id: "F-1"'],  # no account stated
        ['  ofx_id: "F-1"', f'  source_account: "{CARD}"'],  # another account's
        ['  external_id: "F-1"', '  external_id_type: "UPI"', f'  source_account: "{BANK}"'],  # a reference
        ['  external_id: "F-1"', f'  source_account: "{BANK}"'],  # of no stated type
    ],
)
def test_a_v03_id_whose_line_is_not_stated_is_planned(tmp_path: Path, lines: list[str]) -> None:
    assert isinstance(run(make(tmp_path, entry(*lines)), draft("v1:ofx:F-1")), sd.Produced)


def test_a_v03_id_stated_for_an_account_the_entry_is_no_longer_on_is_planned(tmp_path: Path) -> None:
    """`source_account` is never rewritten when a posting is moved: then nothing says whose line it is."""
    lg = make(tmp_path, entry('  ofx_id: "F-1"', f'  source_account: "{BANK}"', account=CARD))
    assert isinstance(run(lg, draft("v1:ofx:F-1")), sd.Produced)


def test_an_entry_with_both_v03_ids_holds_both(tmp_path: Path) -> None:
    both = ['  ofx_id: "F-1"', '  external_id: "F-2"', '  external_id_type: "OFX"', f'  source_account: "{BANK}"']
    lg = make(tmp_path, entry(*both))
    for key in ("v1:ofx:F-1", "v1:ofx:F-2"):
        refused(lg, "import_key_in_ledger", 0, draft(key))


def test_a_v03_id_stated_for_an_account_whose_child_the_entry_is_on_is_planned(tmp_path: Path) -> None:
    lg = make(tmp_path, entry('  ofx_id: "F-1"', f'  source_account: "{BANK}"', account=f"{BANK}:Joint"))
    assert isinstance(run(lg, draft("v1:ofx:F-1")), sd.Produced)


def test_an_empty_v03_id_is_no_id(tmp_path: Path) -> None:
    lg = make(tmp_path, entry('  ofx_id: ""', f'  source_account: "{BANK}"'))
    assert isinstance(run(lg, draft(EMPTY)), sd.Produced)


def test_a_ledger_file_that_cannot_be_read_refuses(tmp_path: Path) -> None:
    """INV-22: it may hold any key, so it is never taken for holding none."""
    lg = make(tmp_path)
    lg.files[lg.path("latin.beancount")] = b'2024-01-05 * "caf\xe9"\n'
    for made in (ic.held(se.Snapshot(lg.files), {BANK}), run(lg, draft())):
        assert isinstance(made, se.Refusal)
        assert made.reason == "not_utf8"


# ---- the draft itself -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "others",
    [
        (),
        (ic.Other(None, "4.50", "USD"),),
        (ic.Other(FOOD, None, "USD"),),
        (ic.Other(FOOD, None, None),),
        (ic.Other(FOOD, "4.50", None),),
        (ic.Other(FOOD, "4.00", "USD"), ic.Other(None, "0.50", "USD")),
    ],
)
def test_a_draft_that_is_not_complete_is_refused(tmp_path: Path, others: tuple[ic.Other, ...]) -> None:
    """BL-1570 (owner: "A"): an amount left empty is never written for Beancount to fill in."""
    refused(make(tmp_path), "draft_incomplete", 1, draft(H1), draft(H2, others=others))


@pytest.mark.parametrize(
    "keys",
    [
        (),
        ("",),
        ("v1:upi:1",),  # a reference first
        (H1, H2),
        (H1, "v1:ofx:F"),  # two elements unique to a line
        (H1, "v1:upi:1", "v1:upi:2"),
        (H1, "v1:upi:1", "v1:upi:1"),
        ("v2:h:" + "1" * 16,),
        ("v1:brk:1",),
        ("v1:auth:1",),
        ("v1:cas:1",),
        (H1, "v1:brk:1"),
        ("v1:h:" + "1" * 15,),
        ("v1:h:" + "1" * 17,),
        ("v1:h:" + "A" * 16,),
        ("v1:email:" + "1" * 31,),
        ("v1:emailh:" + "g" * 32,),
        ("v1:ofx:",),
        ("v1:ofx:a b",),
        ("v1:ofx:a\n",),
        ("v1:ofx:é",),
        (f"{H1} {H2}",),
        (H1 + "~dup",),
        (H1 + "~dup0",),
        (H1 + "~dup1",),
        (H1 + "~dup02",),
        (H1 + "~dup2~dup3",),
        (H1 + "~dup٣",),
    ],
)
def test_keys_of_another_shape_are_refused(tmp_path: Path, keys: tuple[str, ...]) -> None:
    assert "keys are" in refused(make(tmp_path), "bad_request", 0, draft(keys)).detail


@pytest.mark.parametrize("ref", ["F-1", "a/b.c_D", "0"])
@pytest.mark.parametrize("dup", ["", "~dup2", "~dup10", "~dup123"])
def test_keys_of_the_frozen_shape_are_written_as_given(tmp_path: Path, ref: str, dup: str) -> None:
    keys = (f"v1:ofx:{ref}{dup}", "v1:imps:1", "v1:rrn:2", f"v1:neft:3{dup}", "v1:upi:4")
    assert f'import-key: "{" ".join(keys)}"' in after(make(tmp_path), draft(keys))


@pytest.mark.parametrize(
    "over",
    [
        {"txn_date": "2024-02-03"},  # the date itself: written only when it is another (ADR-0026)
        {"txn_date": "2024-02-30"},
        {"memo": ""},
        {"memo": "two\nlines"},
        {"date": "2024-2-3"},
        {"narration": "a\u202eb"},
        {"payee": "a\x00"},
        {"flag": "**"},
        {"tags": ("a b",)},
        {"tags": ("a", "a")},
        {"anchor": ic.Anchor(BANK, "-4,50", "USD", (H1,))},
        {"anchor": ic.Anchor(BANK, "-0.00", "USD", (H1,))},
        {"anchor": ic.Anchor("Nope", "-4.50", "USD", (H1,))},
        {"anchor": ic.Anchor(BANK, "-4.50", "usd", (H1,))},
        {"others": (ic.Other(FOOD, "1+1", "USD"),)},
        {"others": (ic.Other(FOOD, "4.50", "USD @ 2 EUR"),)},
    ],
)
def test_a_value_beancount_would_read_otherwise_is_refused(tmp_path: Path, over: dict[str, Any]) -> None:
    refused(make(tmp_path), "bad_request", 0, draft(**over))


# ---- accounting is listed, never refused (ADR-0067) -----------------------------------------------------------------


def test_what_beancount_finds_wrong_is_listed_and_planned(tmp_path: Path) -> None:
    """A check of the anchor account the import breaks, a line before the account's `open`, one after its `close`, and
    a draft that does not balance: each planned, its error as Beancount's own loader gives it."""
    tail = (
        "2024-01-01 open Assets:Old USD\n"
        "2024-03-01 close Assets:Old\n"
        f"2024-02-10 balance {BANK}  0 USD\n"
        "2024-02-10 balance Assets:Transfer  0 USD\n"
    )
    lg = make(tmp_path, tail)
    out = prepared(
        lg,
        draft(H1),
        draft(H1, account=CARD, date="2023-12-31"),
        draft(H1, account="Assets:Old", date="2024-03-02"),
        draft(H2, account=CARD, others=(ic.Other(FOOD, "4.49", "USD"),)),
    )
    kinds = Counter(e.type for e in out.new_errors)
    assert kinds == {"BalanceError": 1, "ValidationError": kinds["ValidationError"]}
    messages = [e.message for e in out.new_errors]
    assert sum("does not balance" in m for m in messages) == 1
    assert sum("inactive account" in m for m in messages) >= 2
    (off,) = [e for e in out.new_errors if e.type == "BalanceError"]
    assert (off.account, off.balance) == (BANK, contract.BalanceOff("0", "-4.50", "USD"))
    files = {f.path: f.text for f in out.files}
    assert strip_entries(out.new_errors) == oracle_new_errors(lg.folder, tmp_path / "errors", files)


def test_an_account_under_a_root_the_ledger_renamed_never_lands(tmp_path: Path) -> None:
    """Stated limit (BL-0402): refused by the builder, or a default root the ledger renamed by the contract's parse."""
    lg = Ledger.make(tmp_path, {"main.beancount": 'option "name_assets" "Vermoegen"\n2024-01-01 open Vermoegen:Bank\n'})
    refused(lg, "bad_request", 0, draft(account="Vermoegen:Bank"))
    made = run(lg, draft())
    assert isinstance(made, sd.Produced)
    out = contract.prepare(lg.files, made, lg.root, baseline(lg.root), DESKTOP)
    assert isinstance(out, contract.Refused)
    assert out.step == "parse"


# ---- undo, and the commit again -------------------------------------------------------------------------------------


def test_an_import_is_undone_whole_and_can_be_committed_again(tmp_path: Path) -> None:
    """One import over three files and, in one, two places: one `data.undo` gives every byte back; while it stands it
    cannot be committed again, undone it can, to the same bytes."""
    card = '2000-01-01 custom "fava-option" "insert-entry" "Liabilities:Card"\n'
    bank = card.replace(CARD, "Assets:Bank") + "; between\n" + card.replace(CARD, "Assets:Transfer")
    lg = make(tmp_path, card=card, bank=bank)
    drafts = [
        draft(H1),
        draft(H2, other="Assets:Transfer", date="2024-02-09"),
        draft(H1, account=CARD),
        draft(H1, account="Assets:Transfer"),
        draft(H1, account="Assets:Nowhere"),
    ]
    out = prepared(lg, *drafts)
    assert len(out.files) == 3
    before = dict(lg.files)
    saved = {**before, **{f.path: f.text.encode() for f in out.files}}
    lg.files = saved
    refused(lg, "import_key_in_ledger", 0, *drafts)
    made = undo.produce(se.Snapshot(saved), {"change": record("c" * 32, out), "later": []}, lg.root)
    assert isinstance(made, sd.Produced), made
    back = contract.prepare(saved, made, lg.root, Counter(), DESKTOP)
    assert isinstance(back, contract.Prepared), back
    lg.files = {**saved, **{f.path: f.text.encode() for f in back.files}}
    assert lg.files == before
    assert {f.path: f.text for f in prepared(lg, *drafts).files} == {f.path: f.text for f in out.files}


# ---- cost (EP-33: counted, never timed) -----------------------------------------------------------------------------


def _no_load(*_: object) -> overlay.LoadResult:
    return overlay.LoadRefused("encrypted", "")


def _steps(call: Callable[[], object], monkeypatch: pytest.MonkeyPatch) -> tuple[int, int]:
    """What `call` costs, counted: the Python calls, branches and loop turns it makes (`sys.monitoring`), and the bytes
    it gives Beancount's parser and lexer. Cannot see: work inside one call of C other than those."""
    given = 0

    def metered(real: Callable[..., Any]) -> Callable[..., Any]:
        def run_(text: Any, *args: Any, **kw: Any) -> Any:
            nonlocal given
            given += len(text)
            return real(text, *args, **kw)

        return run_

    for name in ("parse_string", "lex", "written_numbers"):
        monkeypatch.setattr(port, name, metered(getattr(port, name)))
    mon, count = sys.monitoring, 0

    def seen(*_: object) -> None:
        nonlocal count
        count += 1

    tool = mon.PROFILER_ID
    mon.use_tool_id(tool, "s1538")
    events = (mon.events.PY_START, mon.events.JUMP, mon.events.BRANCH)
    try:
        for e in events:
            mon.register_callback(tool, e, seen)
        mon.set_events(tool, events[0] | events[1] | events[2])
        call()
    finally:
        mon.set_events(tool, 0)
        mon.free_tool_id(tool)
        monkeypatch.undo()
    return count, given


@pytest.mark.parametrize("routed", [False, True])
def test_the_cost_grows_with_the_drafts_and_with_the_ledger(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, routed: bool
) -> None:
    """Drafts doubled twice over a ledger of as many keyed entries: what 4n adds over 2n is twice what 2n adds over n
    when the cost is linear, four times when it is quadratic. The producer and the contract's steps before the load
    (the load is Beancount's own, of the whole ledger once)."""

    def cost(n: int) -> tuple[int, int]:
        folder = tmp_path / str(n)
        folder.mkdir()
        old = "\n".join(keyed(f"v1:ofx:old{i:06}") for i in range(n))
        option = '2000-01-01 custom "fava-option" "insert-entry" "Assets:Bank"\n'
        lg = make(folder, old + "\n", **({"bank": option} if routed else {}))
        drafts = [draft(f"v1:ofx:new{i:06}", narration=f"n{i:06}") for i in range(n)]

        def call() -> None:
            snapshot = se.Snapshot(lg.files)
            made = ic.produce(snapshot, request(*drafts), lg.root)
            assert isinstance(made, sd.Produced), made
            out = contract.prepare(snapshot, made, lg.root, Counter(), DESKTOP, load=_no_load)
            assert isinstance(out, contract.Refused), out
            assert out.step == "load", out

        return _steps(call, monkeypatch)

    cost(5)  # the first call's imports and caches are no size's cost
    small, middle, large = cost(50), cost(100), cost(200)
    for i, what in enumerate(("steps", "bytes")):
        growth = (large[i] - middle[i]) / (middle[i] - small[i])
        assert 1.9 <= growth <= 2.1, (what, small, middle, large)


# ---- the D1 write corpus ------------------------------------------------------------------------------------------


def _corpus_case(case: str, tmp_path: Path) -> str:
    """Each case: an import of two lines on the accounts of its first transaction (or first two opens), against
    Beancount's own parse and loader."""
    case_dir = tmp_path / "case"
    shutil.copytree(CORPUS / case, case_dir, ignore=shutil.ignore_patterns("__pycache__"))
    suffixes = (*SUFFIXES, ".asc")
    current = {str(p): p.read_bytes() for p in sorted(case_dir.rglob("*")) if p.is_file() and p.suffix in suffixes}
    root = str(case_dir / "main.beancount")
    current = {root: current.pop(root), **current}
    entries = [e for p, b in current.items() for e in parser.parse_string(b.decode(), p)[0]]
    used = [p.account for e in entries if isinstance(e, data.Transaction) for p in e.postings]
    names = list(dict.fromkeys([*used, *(e.account for e in entries if isinstance(e, data.Open))]))
    if len(names) < 2:
        return "one account"
    drafts = [
        draft(H1, account=names[0], other=names[1], date="2099-01-01"),
        draft((H2, "v1:upi:1"), account=names[1], other=names[0], date="1999-01-01", memo="raw"),
    ]
    made = ic.produce(se.Snapshot(current), request(*drafts), root)
    if isinstance(made, se.Refusal):
        return str(made.reason)
    base = baseline(root)
    forget_plugins(case_dir)
    out = contract.prepare(current, made, root, base, DESKTOP)
    forget_plugins(case_dir)
    assert isinstance(out, contract.Prepared), out
    files = {f.path: f.text for f in out.files}
    assert strip_entries(out.new_errors) == oracle_new_errors(case_dir, tmp_path / "errors", files)
    added: Counter[str] = Counter()
    for p, b in current.items():
        old = Counter(entry_keys.entry_key(e) for e in parser.parse_string(b.decode(), p)[0])
        new = Counter(entry_keys.entry_key(e) for e in parser.parse_string(files.get(p, b.decode()), p)[0])
        assert not old - new
        added += new - old
    assert sum(added.values()) == 2
    return "added"


def test_the_d1_corpus_takes_an_import_as_beancount_reads_it(tmp_path_factory: pytest.TempPathFactory) -> None:
    """Every `load` case of the D1 write corpus; each is named, so none falls out unseen. `asc-plain` holds an
    `.asc` file, which no producer reads (ADR-0059): every add to such a ledger is refused (`txn.add`'s too)."""
    outcomes: dict[str, str] = {}
    for case in LOAD_CASES:
        outcomes[case] = _corpus_case(case, tmp_path_factory.mktemp(case))
    assert outcomes == {**dict.fromkeys(LOAD_CASES, "added"), "asc-plain": "encrypted_file"}


def test_the_request_is_a_value(tmp_path: Path) -> None:
    """The producer changes nothing it was given: one request planned twice gives one plan."""
    lg = make(tmp_path)
    r = request(draft(H1), draft(H2))
    plans = [ic.produce(se.Snapshot(lg.files), r, lg.root) for _ in range(2)]
    assert plans[0] == plans[1]
    assert dataclasses.is_dataclass(r)
