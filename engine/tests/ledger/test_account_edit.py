"""The `account.edit` producer (`ledger.core.account_edit`; intent-table row `account.edit`; A-accounts AC2b; ADR-0009
and its amendment of 2026-11-28; ADR-0026; S0326), alone and through the write-safety contract (`contract.prepare`).

The oracle is Beancount: its parser reads every new text back (the edited entry's date, currencies, booking and
metadata, each value with its type), and on the D1 write corpus its own loader reads a written copy (its new errors,
the edited `open`, every other entry unchanged). Bytes are compared exactly: inside the edited entry every line the
request does not edit, and every byte outside it.
"""

from __future__ import annotations

import datetime
import shutil
from collections import Counter
from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from beancount import loader
from beancount.core import data
from beancount.parser import parser

from ledger_engine.ledger import contract, preview
from ledger_engine.ledger.core import (
    account_edit,
    balance_add,
    balance_edit,
    entry_keys,
    import_commit,
    txn_add,
    txn_batch,
    undo,
)
from ledger_engine.ledger.core import semantic_diff as sd
from ledger_engine.ledger.core import source_edit as se
from ledger_engine.ledger.policy import DESKTOP
from tests.ledger.contract_support import (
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
    pytest.mark.cap("CAP-ACCT-EDIT"),
]

CHECKING = "Assets:Bank:Checking"
OPEN_LINE = "2019-01-01 open Assets:Bank:Checking   EUR  ; the main account\n"
MAIN = (
    'option "operating_currency" "EUR"\n'
    "\n" + OPEN_LINE + "  ; opened at the branch\n"
    '  description:  "Daily account"\n'
    "  maturity_date: 2025-06-30   ; old spelling\n"
    '  interest-account: "Income:Interest"\n'
    "2019-01-01 open Income:Interest EUR\n"
    "2019-01-01 open Equity:Opening\n"
    "\n"
    '2019-01-05 * "Shop" "lunch"\n'
    "  Assets:Bank:Checking  -10.50 EUR\n"
    "  Equity:Opening\n"
    "\n"
    "2020-01-01 close Income:Interest  ; gone\n"
    '  reason: "moved"\n'
)


def write(tmp_path: Path, files: Mapping[str, str] | None = None, main: str = MAIN) -> tuple[str, dict[str, bytes]]:
    folder = tmp_path / "L"
    folder.mkdir()
    texts = {"main.beancount": main, **(files or {})}
    for name, text in texts.items():
        (folder / name).write_bytes(text.encode())
    root = str(folder / "main.beancount")
    return root, {str(folder / n): (folder / n).read_bytes() for n in texts}


def digest(current: Mapping[str, bytes], account: str = CHECKING, kind: type = data.Open) -> str:
    """The key digest the mirror stores for the account's `open` (or `close`): `entry_keys.parse_keys`, the mirror's
    own map, over Beancount's parse of each file."""
    found: list[str] = []
    for path, b in current.items():
        entries = parser.parse_string(b.decode(), path)[0]
        for (cls, _), got in entry_keys.parse_keys(entries, {}).items():
            if cls is kind and got is not None and got.names is not None and got.names[0] == account:
                found.append(got.digest)
    assert len(found) == 1, found
    return found[0]


def req(current: Mapping[str, bytes], **over: Any) -> dict[str, Any]:
    return {"account": CHECKING, "open": digest(current), **over}


def text_value(value: str) -> dict[str, Any]:
    return {"kind": "text", "value": value}


def setting(key: str, kind: str, value: str, spellings: list[str] | None = None) -> dict[str, Any]:
    item: dict[str, Any] = {"key": key, "kind": kind, "value": value}
    if spellings is not None:
        item["spellings"] = spellings
    return item


MATURITY = ["maturity-date", "maturity_date"]


def produce(root: str, current: Mapping[str, bytes], request: Mapping[str, Any]) -> sd.Produced | se.Refusal:
    return account_edit.produce(se.Snapshot(current), request, root)


def prepare(root: str, current: Mapping[str, bytes], request: Mapping[str, Any]) -> contract.Prepared:
    made = produce(root, current, request)
    assert isinstance(made, sd.Produced), made
    out = contract.prepare(current, made, root, baseline(root), DESKTOP)
    assert isinstance(out, contract.Prepared), out
    return out


def new_texts(root: str, current: Mapping[str, bytes], request: Mapping[str, Any]) -> dict[str, str]:
    return {f.path: f.text for f in prepare(root, current, request).files}


def refusal(made: sd.Produced | se.Refusal, reason: se.Reason) -> se.Refusal:
    assert isinstance(made, se.Refusal), made
    assert made.reason == reason, made
    return made


def edited_main(root: str, current: Mapping[str, bytes], request: Mapping[str, Any]) -> str:
    texts = new_texts(root, current, request)
    assert set(texts) == {root}, texts
    return texts[root]


# ---- the four must-not-pass cases ------------------------------------------------------------------------------------


def test_a_key_under_another_spelling_is_never_overwritten_by_default_nor_written_twice(tmp_path: Path) -> None:
    root, current = write(tmp_path)
    asked = req(current, set_meta=[setting("maturity-date", "date", "2025-07-31", MATURITY)])
    made = refusal(produce(root, current, asked), se.Reason.META_CONFLICT)
    assert "set_meta item 0" in made.detail
    assert "maturity" not in made.detail  # a key the user wrote is ledger data, never in a refusal's detail
    # The same value under the other spelling is no change: never a second spelling of the key.
    same = req(
        current,
        set_meta=[setting("maturity-date", "date", "2025-06-30", MATURITY)],
        add_bank_ids=["AB12"],
    )
    out = edited_main(root, current, same)
    assert "maturity-date" not in out
    assert "  maturity_date: 2025-06-30   ; old spelling\n" in out


def test_with_overwrite_the_value_changes_under_the_spelling_found_and_nothing_else(tmp_path: Path) -> None:
    root, current = write(tmp_path)
    asked = req(current, set_meta=[setting("maturity-date", "date", "2025-07-31", MATURITY)], overwrite=True)
    expected = MAIN.replace("  maturity_date: 2025-06-30   ;", "  maturity_date: 2025-07-31   ;")
    assert edited_main(root, current, asked) == expected


def test_no_byte_outside_the_open_changes_in_its_file_or_any_other(tmp_path: Path) -> None:
    other = '2019-01-01 open Assets:Other EUR\n  ofx-bank-id: "ZZ99"\n'
    root, current = write(
        tmp_path,
        {"other.beancount": other},
        MAIN.replace("\n\n2019-01-05", '\ninclude "other.beancount"\n\n2019-01-05'),
    )
    asked = req(current, add_bank_ids=["AB12"], set_meta=[setting("account-type", "text", "savings")])
    texts = new_texts(root, current, asked)
    assert set(texts) == {root}  # the other file is not in the plan
    old = current[root].decode()
    new = texts[root]
    start = old.index(OPEN_LINE)
    end = old.index("2019-01-01 open Income:Interest")
    assert new[:start] == old[:start]
    assert new.endswith(old[end:])
    assert new[start : len(new) - len(old) + end] == (
        old[start:end] + '  account-type: "savings"\n  ofx-bank-id: "AB12"\n'
    )


@pytest.mark.parametrize(
    "stale",
    ["edited since", "another account's open", "the close given as the open", "no such directive"],
)
def test_a_digest_no_open_of_the_account_has_is_refused_target_changed(stale: str, tmp_path: Path) -> None:
    root, current = write(tmp_path)
    held = digest(current)
    if stale == "edited since":
        (tmp_path / "x").mkdir()
        root, current = write(tmp_path / "x", main=MAIN.replace("Daily account", "Daily"))
    elif stale == "another account's open":
        held = digest(current, "Income:Interest")
    elif stale == "the close given as the open":
        held = digest(current, "Income:Interest", data.Close)
    else:
        held = "0" * 64
    account = "Income:Interest" if stale == "the close given as the open" else CHECKING
    asked = {"account": account, "open": held, "add_bank_ids": ["AB12"]}
    refusal(produce(root, current, asked), se.Reason.TARGET_CHANGED)


def test_one_open_written_twice_is_refused_target_ambiguous(tmp_path: Path) -> None:
    twice = MAIN.replace("\n\n2019-01-05", '\ninclude "copy.beancount"\n\n2019-01-05')
    block = MAIN[MAIN.index(OPEN_LINE) : MAIN.index("2019-01-01 open Income:Interest")]
    root, current = write(tmp_path, {"copy.beancount": block}, twice)
    found = [
        entry_keys.digest(entry_keys.entry_key(e))
        for p, b in current.items()
        for e in parser.parse_string(b.decode(), p)[0]
        if isinstance(e, data.Open) and e.account == CHECKING
    ]
    assert len(found) == 2
    assert found[0] == found[1]
    asked = {"account": CHECKING, "open": found[0], "add_bank_ids": ["AB12"]}
    refusal(produce(root, current, asked), se.Reason.TARGET_AMBIGUOUS)


# ---- inside the entry ------------------------------------------------------------------------------------------------


def test_comments_spacing_order_and_quoting_inside_the_entry_survive(tmp_path: Path) -> None:
    root, current = write(tmp_path)
    asked = req(
        current,
        # the same account, written quoted in the ledger, asked bare: one value to Beancount, so no change
        set_meta=[
            setting("interest-account", "account", "Income:Interest", ["interest-account", "interest_account"]),
            setting("account-type", "text", "savings"),
        ],
    )
    out = edited_main(root, current, asked)
    assert out == MAIN.replace(
        '  interest-account: "Income:Interest"\n',
        '  interest-account: "Income:Interest"\n  account-type: "savings"\n',
    )


def test_a_written_value_with_escapes_unicode_and_a_semicolon_is_read_in_place(tmp_path: Path) -> None:
    main = MAIN.replace('"Daily account"', '"Caf\u00e9 \\"main\\" ; not a comment \\\\"')
    root, current = write(tmp_path, main=main)
    out = edited_main(
        root, current, req(current, set_meta=[setting("maturity_date", "date", "2026-01-01")], overwrite=True)
    )
    assert out == main.replace("maturity_date: 2025-06-30", "maturity_date: 2026-01-01")


def test_a_new_key_takes_the_indent_of_the_entrys_first_key(tmp_path: Path) -> None:
    main = MAIN.replace("  description:", "    description:").replace("  maturity_date", "    maturity_date")
    main = main.replace('  interest-account: "Income', '    interest-account: "Income')
    root, current = write(tmp_path, main=main)
    out = edited_main(root, current, req(current, set_meta=[setting("account-type", "text", "savings")]))
    assert '    interest-account: "Income:Interest"\n    account-type: "savings"\n' in out


def test_a_new_key_takes_the_first_keys_indent_when_the_keys_differ(tmp_path: Path) -> None:
    """The first key's indent, not the last's (S0326 verifier r1 V7)."""
    main = MAIN.replace("  description:", "    description:").replace("  maturity_date", "   maturity_date")
    root, current = write(tmp_path, main=main)
    out = edited_main(root, current, req(current, set_meta=[setting("account-type", "text", "savings")]))
    assert out == main.replace(
        '  interest-account: "Income:Interest"\n',
        '  interest-account: "Income:Interest"\n    account-type: "savings"\n',
    )


def test_an_open_without_metadata_gets_its_first_key_on_the_next_line(tmp_path: Path) -> None:
    root, current = write(tmp_path)
    asked = {
        "account": "Equity:Opening",
        "open": digest(current, "Equity:Opening"),
        "set_meta": [setting("note", "text", "x")],
    }
    out = edited_main(root, current, asked)
    assert '2019-01-01 open Equity:Opening\n  note: "x"\n2019-01-01' not in out  # never glued to the next entry
    assert out == MAIN.replace("2019-01-01 open Equity:Opening\n", '2019-01-01 open Equity:Opening\n  note: "x"\n')


def test_crlf_line_endings_are_kept_and_the_new_line_takes_them(tmp_path: Path) -> None:
    main = MAIN.replace("\n", "\r\n")
    root, current = write(tmp_path, main=main)
    out = edited_main(root, current, req(current, add_bank_ids=["AB12"]))
    assert out == main.replace(
        '  interest-account: "Income:Interest"\r\n',
        '  interest-account: "Income:Interest"\r\n  ofx-bank-id: "AB12"\r\n',
    )


def test_a_crlf_file_with_a_value_over_two_lines_is_edited(tmp_path: Path) -> None:
    """Beancount reads the string's line end as written (`\\r\\n` in the file); the read-back of the `\\n` text compares
    with its own reading of that text (S0326 red team L1)."""
    two_lines = MAIN.replace('  description:  "Daily account"\n', '  description:  "Daily\n    account"\n')
    main = two_lines.replace("\n", "\r\n")
    root, current = write(tmp_path, main=main)
    out = edited_main(root, current, req(current, add_bank_ids=["AB12"]))
    assert out == main.replace(
        '  interest-account: "Income:Interest"\r\n',
        '  interest-account: "Income:Interest"\r\n  ofx-bank-id: "AB12"\r\n',
    )


@pytest.mark.parametrize(
    "over",
    [{"set_meta": [setting("new-key", "commodity", "E")]}, {"currencies": ["E"]}],
    ids=["a value", "the currency list"],
)
def test_a_one_letter_currency_in_a_crlf_file_is_refused_for_its_own_reason(
    over: dict[str, Any], tmp_path: Path
) -> None:
    """Beancount's lexer reads `E` before `\\n` as a currency but not before `\\r`: the read-back of the `\\n` text
    passes, the text in the file's line ends does not parse (S0326 verifier r2 R2-4). Refused, nothing planned."""
    main = f'2019-01-01 open {CHECKING} EUR\r\n  description: "d"\r\n'
    root, current = write(tmp_path, main=main)
    made = refusal(produce(root, current, req(current, **over)), se.Reason.BAD_REQUEST)
    assert made.detail == "Beancount does not read the text in the file's line endings as one entry", made.detail


def test_mixed_line_endings_in_the_entry_are_refused(tmp_path: Path) -> None:
    main = MAIN.replace('"Daily account"\n', '"Daily account"\r\n')
    root, current = write(tmp_path, main=main)
    refusal(produce(root, current, req(current, add_bank_ids=["AB12"])), se.Reason.NOT_EDITABLE)


def test_a_bare_line_end_in_a_crlf_file_is_refused(tmp_path: Path) -> None:
    main = MAIN.replace("\n", "\r\n").replace('"Daily account"\r\n', '"Daily account"\n')
    root, current = write(tmp_path, main=main)
    refusal(produce(root, current, req(current, add_bank_ids=["AB12"])), se.Reason.NOT_EDITABLE)


@pytest.mark.parametrize(
    ("text", "shape"),
    [
        ("2019-01-01 open Assets:A\n* heading\n  kk: 1\n", account_edit.UNPLACED),
        ("2019-01-01 open Assets:A\n* heading", account_edit.TRAILING),
    ],
    ids=["skipped before a token", "skipped after the last"],
)
def test_text_the_lexer_skips_beyond_whitespace_and_comments_is_never_spliced(text: str, shape: str) -> None:
    """Every character between two tokens is whitespace or a comment, or no token is placed (an org-mode heading line
    is skipped by Beancount's lexer: it cannot be inside an entry `locate` accepts, so this guard is tested alone)."""
    with pytest.raises(account_edit.NotEditable, match=shape):
        account_edit.tokens(text)


def test_a_file_without_a_final_newline_stays_without_one(tmp_path: Path) -> None:
    main = '2019-01-01 open Assets:Bank:Checking EUR\n  description: "x"'
    root, current = write(tmp_path, main=main)
    out = edited_main(root, current, req(current, add_bank_ids=["AB12"]))
    assert out == main + '\n  ofx-bank-id: "AB12"'


def test_a_value_spanning_lines_is_replaced_whole_and_its_neighbours_kept(tmp_path: Path) -> None:
    main = MAIN.replace('  description:  "Daily account"\n', '  description:  "Daily\n   account"  ; two lines\n')
    root, current = write(tmp_path, main=main)
    asked = req(current, set_meta=[setting("description", "text", "One line")], overwrite=True)
    out = edited_main(root, current, asked)
    assert out == main.replace('"Daily\n   account"  ; two lines', '"One line"  ; two lines')
    removed = edited_main(root, current, req(current, remove_meta=["description"]))
    assert removed == main.replace('  description:  "Daily\n   account"  ; two lines\n', "")


def test_a_key_with_no_value_gets_one_with_overwrite(tmp_path: Path) -> None:
    main = MAIN.replace('  description:  "Daily account"\n', "  description:\n")
    root, current = write(tmp_path, main=main)
    refusal(
        produce(root, current, req(current, set_meta=[setting("description", "text", "x")])),
        se.Reason.META_CONFLICT,
    )
    out = edited_main(root, current, req(current, set_meta=[setting("description", "text", "x")], overwrite=True))
    assert out == main.replace("  description:\n", '  description: "x"\n')


def test_a_key_written_twice_in_the_entry_is_not_edited(tmp_path: Path) -> None:
    main = MAIN.replace('  description:  "Daily account"\n', '  description:  "Daily account"\n  description: "B"\n')
    root, current = write(tmp_path, main=main)
    refusal(
        produce(root, current, req(current, set_meta=[setting("description", "text", "C")], overwrite=True)),
        se.Reason.NOT_EDITABLE,
    )
    refusal(produce(root, current, req(current, remove_meta=["description"])), se.Reason.NOT_EDITABLE)
    # A key the edit does not touch may be written twice: it passes through.
    out = edited_main(root, current, req(current, add_bank_ids=["AB12"]))
    assert '  description:  "Daily account"\n  description: "B"\n' in out


# ---- spellings -------------------------------------------------------------------------------------------------------


def test_a_new_key_is_written_under_the_given_spelling(tmp_path: Path) -> None:
    main = MAIN.replace("  maturity_date: 2025-06-30   ; old spelling\n", "")
    root, current = write(tmp_path, main=main)
    out = edited_main(root, current, req(current, set_meta=[setting("maturity-date", "date", "2025-07-31", MATURITY)]))
    assert "  maturity-date: 2025-07-31\n" in out
    assert "maturity_date" not in out


def test_two_spellings_present_are_refused_unless_the_edit_removes_one(tmp_path: Path) -> None:
    main = MAIN.replace(
        "  maturity_date: 2025-06-30   ; old spelling\n",
        "  maturity_date: 2025-06-30   ; old spelling\n  maturity-date: 2025-07-31\n",
    )
    root, current = write(tmp_path, main=main)
    both = setting("maturity-date", "date", "2025-07-31", MATURITY)
    made = refusal(produce(root, current, req(current, set_meta=[both])), se.Reason.BAD_REQUEST)
    assert "two spellings" in made.detail
    keep_one = req(current, set_meta=[both], remove_meta=["maturity_date"])
    out = edited_main(root, current, keep_one)
    assert out == main.replace("  maturity_date: 2025-06-30   ; old spelling\n", "")


def test_a_spelling_set_and_removed_in_one_request_is_refused(tmp_path: Path) -> None:
    root, current = write(tmp_path)
    # The key the entry holds, removed and set again: an overwrite the request did not ask for.
    present = req(current, set_meta=[setting("maturity_date", "date", "2025-07-31")], remove_meta=["maturity_date"])
    refusal(produce(root, current, present), se.Reason.BAD_REQUEST)
    asked = req(
        current, set_meta=[setting("maturity-date", "date", "2025-07-31", MATURITY)], remove_meta=["maturity-date"]
    )
    refusal(produce(root, current, asked), se.Reason.BAD_REQUEST)


def test_a_key_is_never_renamed_from_one_spelling_to_another(tmp_path: Path) -> None:
    """INV-21 (c): only the consented cleanup renames a key (BL-0232). Removing the one spelling the entry carries and
    setting the key under another is a rename, refused; "Keep one" (both carried) stays allowed (S0326 verifier r1
    V4, tightened)."""
    root, current = write(tmp_path)
    renamed = req(
        current, set_meta=[setting("maturity-date", "date", "2025-06-30", MATURITY)], remove_meta=["maturity_date"]
    )
    made = refusal(produce(root, current, renamed), se.Reason.BAD_REQUEST)
    assert "rename" in made.detail
    renamed["overwrite"] = True
    refusal(produce(root, current, renamed), se.Reason.BAD_REQUEST)


@pytest.mark.parametrize("spellings", [None, ["maturity-date"]], ids=["spellings omitted", "only the new spelling"])
def test_the_rename_refusal_sees_only_the_spellings_the_request_lists(
    spellings: list[str] | None, tmp_path: Path
) -> None:
    """A stated limit (S0326 verifier r2 R2-3): the engine knows no registry, so a request that leaves the old spelling
    out of `spellings` renames the key. The refusal is AC3's to guarantee: it always sends `app.domain.account_keys`'
    spellings (A-accounts AC3)."""
    root, current = write(tmp_path)
    asked = req(
        current, set_meta=[setting("maturity-date", "date", "2025-06-30", spellings)], remove_meta=["maturity_date"]
    )
    out = edited_main(root, current, asked)
    assert out == MAIN.replace("  maturity_date: 2025-06-30   ; old spelling\n", "").replace(
        '  interest-account: "Income:Interest"\n',
        '  interest-account: "Income:Interest"\n  maturity-date: 2025-06-30\n',
    )


@pytest.mark.parametrize(
    "spellings",
    [["maturity_date"], ["maturity-date", "maturity-date"], ["maturity-date", "Maturity"], []],
    ids=["key not among them", "twice", "not a key", "empty"],
)
def test_spellings_must_name_the_key_once_each_and_be_keys(spellings: list[str], tmp_path: Path) -> None:
    root, current = write(tmp_path)
    asked = req(current, set_meta=[setting("maturity-date", "date", "2025-07-31", spellings)])
    refusal(produce(root, current, asked), se.Reason.BAD_REQUEST)


def test_two_items_may_not_share_a_spelling(tmp_path: Path) -> None:
    root, current = write(tmp_path)
    asked = req(
        current,
        set_meta=[
            setting("maturity-date", "date", "2025-07-31", MATURITY),
            setting("maturity_date", "date", "2025-08-31"),
        ],
    )
    refusal(produce(root, current, asked), se.Reason.BAD_REQUEST)


# ---- typed values ----------------------------------------------------------------------------------------------------

TYPED: list[tuple[str, str, str, object]] = [
    ("text", 'a "quoted" \\ value', '"a \\"quoted\\" \\\\ value"', 'a "quoted" \\ value'),
    ("text", "4.50%", '"4.50%"', "4.50%"),
    ("date", "2027-03-31", "2027-03-31", datetime.date(2027, 3, 31)),
    ("number", "4.50", "4.50", Decimal("4.50")),
    ("number", "-12", "-12", Decimal("-12")),
    ("bool", "TRUE", "TRUE", True),
    ("bool", "FALSE", "FALSE", False),
    ("account", "Income:Interest", "Income:Interest", "Income:Interest"),
    ("commodity", "EUR", "EUR", "EUR"),
]


@pytest.mark.parametrize(("kind", "value", "written", "read"), TYPED, ids=[f"{k}:{v}" for k, v, _, _ in TYPED])
def test_a_typed_value_is_written_as_beancount_reads_it(
    kind: str, value: str, written: str, read: object, tmp_path: Path
) -> None:
    root, current = write(tmp_path)
    out = edited_main(root, current, req(current, set_meta=[setting("new-key", kind, value)]))
    assert f"  new-key: {written}\n" in out
    (opened,) = [e for e in parser.parse_string(out, root)[0] if isinstance(e, data.Open) and e.account == CHECKING]
    got = opened.meta["new-key"]
    assert type(got) is type(read)
    assert got == read
    if isinstance(got, Decimal):
        assert got.as_tuple() == Decimal(value).as_tuple()


BAD_VALUES: list[tuple[str, str]] = [
    ("date", "2027-02-30"),
    ("date", "27-03-31"),
    ("number", "1e5"),
    ("number", "1,000"),
    ("number", "-0"),
    ("number", "+4"),
    ("bool", "true"),
    ("account", "my bank"),
    ("account", "Income:Interest‍"),
    ("commodity", "E U R"),
    ("text", "two\nlines"),
    ("text", "bidi ‮ text"),
    ("text", "x" * 1001),
    ("color", "red"),
    ("commodity", "TRUE"),  # Beancount reads a bool
    ("commodity", "NULL"),  # and nothing
    ("account", "2020-01-01"),  # and a date
    ("commodity", "#tag"),  # and the text after the hash
    ("account", "EUR"),  # a currency, not an account (S0326 verifier r1 V2)
    ("commodity", "Assets:Bank:Checking"),  # an account, not a currency
    ("account", "Assets"),  # a root alone is no account
]


@pytest.mark.parametrize(("kind", "value"), BAD_VALUES, ids=[f"{k}:{v[:12]!r}" for k, v in BAD_VALUES])
def test_a_value_that_is_not_its_kind_is_refused_and_nothing_planned(kind: str, value: str, tmp_path: Path) -> None:
    root, current = write(tmp_path)
    refusal(produce(root, current, req(current, set_meta=[setting("new-key", kind, value)])), se.Reason.BAD_REQUEST)


def test_a_one_letter_key_is_refused_as_beancount_reads_none(tmp_path: Path) -> None:
    root, current = write(tmp_path)
    refusal(produce(root, current, req(current, set_meta=[setting("k", "text", "x")])), se.Reason.BAD_REQUEST)


def test_the_same_number_written_at_another_scale_or_another_type_is_another_value(tmp_path: Path) -> None:
    main = MAIN.replace(
        '  description:  "Daily account"\n', '  description:  "Daily account"\n  rate: 4.5\n  count: 1\n'
    )
    root, current = write(tmp_path, main=main)
    for item in (setting("rate", "number", "4.50"), setting("count", "bool", "TRUE")):
        refusal(produce(root, current, req(current, set_meta=[item])), se.Reason.META_CONFLICT)
    out = edited_main(root, current, req(current, set_meta=[setting("rate", "number", "4.50")], overwrite=True))
    assert "  rate: 4.50\n" in out


def test_an_account_value_is_an_account_under_the_ledgers_own_roots(tmp_path: Path) -> None:
    """The ledger renames its assets root: `Assets:Bank` names no account root of this ledger (S0326 verifier r1 V2)."""
    main = 'option "name_assets" "Aktiva"\n' + MAIN
    main = main.replace("2019-01-01 open Assets:Bank:Checking", "2019-01-01 open Aktiva:Bank:Checking")
    main = main.replace("  Assets:Bank:Checking  -10.50 EUR", "  Aktiva:Bank:Checking  -10.50 EUR")
    root, current = write(tmp_path, main=main)
    asked = {
        "account": "Income:Interest",
        "open": digest(current, "Income:Interest"),
        "set_meta": [setting("paid-to", "account", "Assets:Bank:Checking")],
    }
    refusal(produce(root, current, asked), se.Reason.BAD_REQUEST)


def test_an_account_under_a_root_beancount_does_not_know_is_refused_by_the_read_back(tmp_path: Path) -> None:
    root, current = write(tmp_path)
    asked = req(current, set_meta=[setting("new-key", "account", "income:lower")])
    refusal(produce(root, current, asked), se.Reason.BAD_REQUEST)


# ---- keys the edit never touches -------------------------------------------------------------------------------------

PROTECTED = ["id", "transaction_id", "import-key", "external_id", "external_id_type", "ofx_id", "source_account"]


@pytest.mark.parametrize("key", PROTECTED)
def test_an_identity_key_is_never_set_or_removed(key: str, tmp_path: Path) -> None:
    main = MAIN.replace('  description:  "Daily account"\n', f'  description:  "Daily account"\n  {key}: "k1"\n')
    root, current = write(tmp_path, main=main)
    refusal(produce(root, current, req(current, remove_meta=[key])), se.Reason.IDENTITY_KEY)
    asked = req(current, set_meta=[setting(key, "text", "k2")], overwrite=True)
    refusal(produce(root, current, asked), se.Reason.IDENTITY_KEY)
    asked = req(current, set_meta=[setting("other", "text", "k2", ["other", key])], overwrite=True)
    refusal(produce(root, current, asked), se.Reason.IDENTITY_KEY)


@pytest.mark.parametrize("key", ["filename", "lineno"])
def test_a_location_key_is_never_set_or_removed(key: str, tmp_path: Path) -> None:
    root, current = write(tmp_path)
    refusal(produce(root, current, req(current, set_meta=[setting(key, "text", "x")])), se.Reason.BAD_REQUEST)
    refusal(produce(root, current, req(current, remove_meta=[key])), se.Reason.BAD_REQUEST)


def test_a_location_key_the_user_wrote_is_never_removed(tmp_path: Path) -> None:
    main = MAIN.replace('  description:  "Daily account"\n', '  description:  "Daily account"\n  filename: "x"\n')
    root, current = write(tmp_path, main=main)
    (opened,) = [e for e in parser.parse_string(main, root)[0] if isinstance(e, data.Open) and e.account == CHECKING]
    asked = {"account": CHECKING, "open": entry_keys.digest(entry_keys.entry_key(opened)), "remove_meta": ["filename"]}
    refusal(produce(root, current, asked), se.Reason.BAD_REQUEST)


def test_the_bank_id_set_is_written_only_through_its_lists(tmp_path: Path) -> None:
    root, current = write(tmp_path)
    refusal(
        produce(root, current, req(current, set_meta=[setting("ofx-bank-id", "text", "AB12")])), se.Reason.BAD_REQUEST
    )
    refusal(produce(root, current, req(current, remove_meta=["ofx-bank-id"])), se.Reason.BAD_REQUEST)


def test_removing_a_key_the_entry_lacks_is_refused(tmp_path: Path) -> None:
    root, current = write(tmp_path)
    refusal(produce(root, current, req(current, remove_meta=["account-type"])), se.Reason.BAD_REQUEST)


def test_removing_a_key_takes_its_line_and_keeps_the_others(tmp_path: Path) -> None:
    root, current = write(tmp_path)
    out = edited_main(root, current, req(current, remove_meta=["maturity_date"]))
    assert out == MAIN.replace("  maturity_date: 2025-06-30   ; old spelling\n", "")


# ---- the bank-id set -------------------------------------------------------------------------------------------------

WITH_IDS = MAIN.replace(
    '  description:  "Daily account"\n', '  description:  "Daily account"\n  ofx-bank-id: "AB12  CD34"\n'
)


def test_ids_are_appended_with_the_written_ones_kept_as_written(tmp_path: Path) -> None:
    root, current = write(tmp_path, main=WITH_IDS)
    out = edited_main(root, current, req(current, add_bank_ids=["EF56", "CD34", "GH78"]))
    assert out == WITH_IDS.replace('"AB12  CD34"', '"AB12  CD34 EF56 GH78"')


def test_an_id_already_held_is_no_change(tmp_path: Path) -> None:
    root, current = write(tmp_path, main=WITH_IDS)
    refusal(produce(root, current, req(current, add_bank_ids=["CD34"])), se.Reason.NOTHING_TO_CHANGE)


def test_removing_ids_keeps_the_others_in_their_order_and_the_last_takes_the_line(tmp_path: Path) -> None:
    three = WITH_IDS.replace('"AB12  CD34"', '"AB12 CD34 EF56"')
    root, current = write(tmp_path, main=three)
    assert edited_main(root, current, req(current, remove_bank_ids=["CD34"])) == three.replace(
        '"AB12 CD34 EF56"', '"AB12 EF56"'
    )
    gone = edited_main(root, current, req(current, remove_bank_ids=["CD34", "AB12", "EF56"]))
    assert gone == MAIN


@pytest.mark.parametrize(
    ("add", "remove"),
    [([], ["ZZ00"]), (["AB12"], ["AB12"]), (["has space"], []), (['q"uote'], []), ([""], []), (["A", "A"], [])],
    ids=["remove absent", "add and remove", "space", "quote", "empty", "twice"],
)
def test_a_bank_id_request_that_is_not_a_set_change_is_refused(
    add: list[str], remove: list[str], tmp_path: Path
) -> None:
    root, current = write(tmp_path, main=WITH_IDS)
    asked = req(current, add_bank_ids=add, remove_bank_ids=remove)
    refusal(produce(root, current, asked), se.Reason.BAD_REQUEST)


def test_a_bank_id_value_that_is_not_text_is_not_edited(tmp_path: Path) -> None:
    main = MAIN.replace('  description:  "Daily account"\n', '  description:  "Daily account"\n  ofx-bank-id: 1234\n')
    root, current = write(tmp_path, main=main)
    refusal(produce(root, current, req(current, add_bank_ids=["AB12"])), se.Reason.NOT_EDITABLE)


# ---- the open's own line, and the close ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("over", "line"),
    [
        ({"currencies": ["EUR", "GBP"]}, "2019-01-01 open Assets:Bank:Checking   EUR,GBP  ; the main account\n"),
        ({"currencies": ["GBP"]}, "2019-01-01 open Assets:Bank:Checking   GBP  ; the main account\n"),
        ({"currencies": []}, "2019-01-01 open Assets:Bank:Checking  ; the main account\n"),
        ({"booking": "FIFO"}, '2019-01-01 open Assets:Bank:Checking   EUR "FIFO"  ; the main account\n'),
        ({"currencies": [], "booking": "FIFO"}, '2019-01-01 open Assets:Bank:Checking "FIFO"  ; the main account\n'),
        ({"open_date": "2018-12-01"}, "2018-12-01 open Assets:Bank:Checking   EUR  ; the main account\n"),
    ],
    ids=["add a currency", "replace", "any currency", "booking", "booking, any currency", "open date"],
)
def test_the_open_line_changes_only_where_asked(over: dict[str, Any], line: str, tmp_path: Path) -> None:
    root, current = write(tmp_path)
    assert edited_main(root, current, req(current, **over)) == MAIN.replace(OPEN_LINE, line)


def test_a_booking_method_is_changed_or_removed_and_a_currency_list_keeps_its_separator(tmp_path: Path) -> None:
    line = '2019-01-01 open Assets:Bank:Checking   EUR, USD   "FIFO"  ; the main account\n'
    main = MAIN.replace(OPEN_LINE, line)
    root, current = write(tmp_path, main=main)
    assert edited_main(root, current, req(current, booking="LIFO")) == main.replace('"FIFO"', '"LIFO"')
    assert edited_main(root, current, req(current, booking=None)) == main.replace('   "FIFO"', "")
    assert edited_main(root, current, req(current, currencies=["EUR", "USD", "GBP"])) == main.replace(
        "EUR, USD", "EUR, USD, GBP"
    )


def test_currencies_on_an_open_that_names_none(tmp_path: Path) -> None:
    root, current = write(tmp_path)
    asked = {"account": "Equity:Opening", "open": digest(current, "Equity:Opening"), "currencies": ["EUR", "USD"]}
    assert edited_main(root, current, asked) == MAIN.replace(
        "2019-01-01 open Equity:Opening\n", "2019-01-01 open Equity:Opening EUR,USD\n"
    )


@pytest.mark.parametrize(
    "over",
    [
        {"booking": "NOPE"},
        {"booking": "fifo"},
        {"booking": 'FIFO" ; x'},
        {"booking": ""},
        {"currencies": ["EUR", "EUR"]},
        {"currencies": ["eur"]},
        {"currencies": "EUR"},
    ],
    ids=["unknown method", "lower case", "a quote", "empty", "a currency twice", "not a currency", "not a list"],
)
def test_a_head_change_beancount_does_not_read_as_asked_is_refused(over: dict[str, Any], tmp_path: Path) -> None:
    root, current = write(tmp_path)
    refusal(produce(root, current, req(current, **over)), se.Reason.BAD_REQUEST)


def test_the_close_date_of_a_closed_account(tmp_path: Path) -> None:
    root, current = write(tmp_path)
    asked = {
        "account": "Income:Interest",
        "open": digest(current, "Income:Interest"),
        "close": digest(current, "Income:Interest", data.Close),
        "close_date": "2021-03-31",
    }
    out = edited_main(root, current, asked)
    assert out == MAIN.replace(
        "2020-01-01 close Income:Interest  ; gone\n", "2021-03-31 close Income:Interest  ; gone\n"
    )


def test_a_close_date_needs_the_close_and_a_stale_close_is_refused(tmp_path: Path) -> None:
    root, current = write(tmp_path)
    opened = digest(current, "Income:Interest")
    refusal(
        produce(root, current, {"account": "Income:Interest", "open": opened, "close_date": "2021-03-31"}),
        se.Reason.BAD_REQUEST,
    )
    refusal(
        produce(
            root, current, {"account": "Income:Interest", "open": opened, "close": opened, "close_date": "2021-03-31"}
        ),
        se.Reason.TARGET_CHANGED,
    )


def test_an_open_and_its_close_in_two_files_are_both_planned(tmp_path: Path) -> None:
    closing = '2020-01-01 close Income:Interest  ; gone\n  reason: "moved"\n'
    main = MAIN.replace(closing, 'include "closed.beancount"\n')
    root, current = write(tmp_path, {"closed.beancount": closing}, main)
    asked = {
        "account": "Income:Interest",
        "open": digest(current, "Income:Interest"),
        "close": digest(current, "Income:Interest", data.Close),
        "close_date": "2021-03-31",
        "open_date": "2018-01-01",
    }
    texts = new_texts(root, current, asked)
    assert texts[root] == main.replace("2019-01-01 open Income:Interest", "2018-01-01 open Income:Interest")
    assert texts[str(Path(root).parent / "closed.beancount")] == closing.replace("2020-01-01", "2021-03-31")


# ---- the request's shape ---------------------------------------------------------------------------------------------


def test_a_request_that_is_not_an_edit_is_refused(tmp_path: Path) -> None:
    root, current = write(tmp_path)
    good = req(current, add_bank_ids=["AB12"])
    bad: list[dict[str, Any]] = [
        {**good, "colour": "red"},
        {k: v for k, v in good.items() if k != "open"},
        {**good, "open": "ABC"},
        {**good, "account": "Assets:Bank:Checking‍"},
        {**good, "open_date": "2019-02-30"},
        {**good, "overwrite": "yes"},
        {**good, "set_meta": {"key": "x"}},
        {**good, "set_meta": [{"key": "x", "kind": "text"}]},
        {**good, "set_meta": [{"key": "x", "kind": "text", "value": "y", "extra": 1}]},
        {**good, "remove_meta": ["Not-A-Key"]},
        {**good, "close": digest(current, "Income:Interest", data.Close)},  # a close with no close date
    ]
    for asked in bad:
        refusal(produce(root, current, asked), se.Reason.BAD_REQUEST)


def test_nothing_to_change_is_refused_with_its_own_reason(tmp_path: Path) -> None:
    root, current = write(tmp_path)
    refusal(produce(root, current, req(current)), se.Reason.NOTHING_TO_CHANGE)
    refusal(produce(root, current, req(current, currencies=["EUR"])), se.Reason.NOTHING_TO_CHANGE)
    refusal(produce(root, current, req(current, open_date="2019-01-01")), se.Reason.NOTHING_TO_CHANGE)


def test_the_same_open_date_written_another_way_is_no_change(tmp_path: Path) -> None:
    """The date is compared as Beancount reads it, so `2019/01/01` stays as written (S0326 verifier r1 V1)."""
    main = MAIN.replace("2019-01-01 open Assets:Bank:Checking", "2019/01/01 open Assets:Bank:Checking")
    root, current = write(tmp_path, main=main)
    refusal(produce(root, current, req(current, open_date="2019-01-01")), se.Reason.NOTHING_TO_CHANGE)
    out = edited_main(root, current, req(current, open_date="2019-01-01", add_bank_ids=["AB12"]))
    assert out == main.replace(
        '  interest-account: "Income:Interest"\n', '  interest-account: "Income:Interest"\n  ofx-bank-id: "AB12"\n'
    )
    out = edited_main(root, current, req(current, open_date="2018-12-31"))
    assert out == main.replace("2019/01/01 open Assets:Bank:Checking", "2018-12-31 open Assets:Bank:Checking")


def test_an_open_under_a_renamed_root_is_refused_before_any_effect(tmp_path: Path) -> None:
    """A stated limit (BL-0402): the entry's text is read alone with Beancount's default root names."""
    main = 'option "name_assets" "Aktiva"\n2019-01-01 open Aktiva:Bank EUR\n'
    root, current = write(tmp_path, main=main)
    asked = {"account": "Aktiva:Bank", "open": digest(current, "Aktiva:Bank"), "add_bank_ids": ["AB12"]}
    refusal(produce(root, current, asked), se.Reason.NOT_WHOLE)


def test_an_account_value_under_a_renamed_root_is_refused_by_the_read_back(tmp_path: Path) -> None:
    """A stated limit (BL-0402; S0326 verifier r2 R2-2): `Aktiva:Bank` is an account of this ledger and passes the check
    under its roots, but the read-back reads the entry alone with the default roots."""
    main = 'option "name_assets" "Aktiva"\n2019-01-01 open Aktiva:Bank EUR\n2019-01-01 open Income:Interest EUR\n'
    root, current = write(tmp_path, main=main)
    asked = {
        "account": "Income:Interest",
        "open": digest(current, "Income:Interest"),
        "set_meta": [setting("paid-to", "account", "Aktiva:Bank")],
    }
    made = refusal(produce(root, current, asked), se.Reason.BAD_REQUEST)
    assert made.detail == "Beancount does not read the text as the requested edit", made.detail


LINENO_SHAPES = [
    # the target carries a `lineno:` key naming another account's open (S0326 verifier r1 V3)
    "2019-01-01 open Assets:Bank:Checking EUR\n  lineno: 4\n\n"
    '2019-01-01 open Assets:Bank:Savings EUR\n  description: "savings"\n',
    # the other open carries a `lineno:` key naming the target's own line (S0326 red team M1)
    "2019-01-01 open Assets:Bank:Checking EUR\n\n2019-01-01 open Assets:Bank:Savings EUR\n  lineno: 1\n",
    # both carry one, each naming the other's line, under one account (red team M1, `attacks4.py`)
    "2019-01-01 open Assets:Bank:Checking USD\n  lineno: 3\n2019-01-01 open Assets:Bank:Checking EUR\n  lineno: 1\n",
]


@pytest.mark.parametrize("main", LINENO_SHAPES, ids=["on the target", "on another open", "swapped"])
def test_a_lineno_key_the_user_wrote_never_moves_the_edit_to_another_entry(main: str, tmp_path: Path) -> None:
    """T32: the edit is the entry its digest found, or nothing: a user's `lineno:` key overrides Beancount's own line
    number, so such an entry is not edited (`target_not_editable`)."""
    root, current = write(tmp_path, main=main)
    for e in parser.parse_string(main, root)[0]:
        if not (isinstance(e, data.Open) and e.account == CHECKING):
            continue
        asked = {"account": CHECKING, "open": entry_keys.digest(entry_keys.entry_key(e)), "add_bank_ids": ["AB12"]}
        refusal(produce(root, current, asked), se.Reason.NOT_EDITABLE)


def test_a_file_that_is_not_utf8_refuses_rather_than_hiding_a_second_open(tmp_path: Path) -> None:
    root, current = write(tmp_path)
    asked = req(current, add_bank_ids=["AB12"])
    current = {**current, str(Path(root).parent / "bad.beancount"): b"\xff\xfe Assets:Bank:Checking open"}
    refusal(produce(root, current, asked), se.Reason.NOT_UTF8)


def test_the_shipped_producers_include_account_edit() -> None:
    assert preview.PRODUCERS[account_edit.MUTATOR] is account_edit.produce
    assert {
        "txn.add": txn_add.produce,
        "data.undo": undo.produce,
        "txn.batch": preview.Resolving(txn_batch.produce),
        "account.edit": account_edit.produce,
        "balance.add": balance_add.produce,
        "balance.edit": balance_edit.produce_edit,  # S2006
        "balance.delete": balance_edit.produce_delete,
        "import.commit": preview.Typed(import_commit.produce),  # S1538
    } == preview.PRODUCERS


def test_the_intent_names_the_open_by_its_old_and_new_keys(tmp_path: Path) -> None:
    root, current = write(tmp_path)
    made = produce(root, current, req(current, add_bank_ids=["AB12"]))
    assert isinstance(made, sd.Produced)
    (r,) = made.intent.replaces
    assert entry_keys.digest(r.old) == digest(current)
    assert (r.target.path, r.target.lineno, r.target.keyword) == (root, 3, "open")
    assert made.intent.inserts == ()
    assert made.intent.removes == ()


def test_an_undo_of_the_edit_restores_the_bytes(tmp_path: Path) -> None:
    root, current = write(tmp_path)
    made = produce(root, current, req(current, add_bank_ids=["AB12"], currencies=["EUR", "GBP"]))
    assert isinstance(made, sd.Produced)
    applied = se.apply_edits(current, made.plan)
    assert isinstance(applied, se.Applied)
    back = se.revert({**current, **applied.files}, applied)
    assert back == {root: current[root]}


# ---- the D1 write corpus ---------------------------------------------------------------------------------------------


def first_open(current: Mapping[str, bytes]) -> tuple[str, data.Open]:
    for path, b in current.items():
        for e in parser.parse_string(b.decode(), path)[0]:
            if isinstance(e, data.Open):
                return path, e
    pytest.fail("the case opens no account")


def corpus_case(case: str, tmp_path: Path) -> int:
    case_dir = tmp_path / "case"
    shutil.copytree(CORPUS / case, case_dir, ignore=shutil.ignore_patterns("__pycache__"))
    current = {str(p): p.read_bytes() for p in sorted(case_dir.rglob("*")) if p.is_file() and p.name.endswith(SUFFIXES)}
    root = str(case_dir / "main.beancount")
    current = {root: current.pop(root), **current}
    path, opened = first_open(current)
    key = entry_keys.entry_key(opened)
    asked = {
        "account": opened.account,
        "open": entry_keys.digest(key),
        "set_meta": [{"key": "s0326-note", "kind": "text", "value": "corpus"}],
        "add_bank_ids": ["S0326"],
    }
    forget_plugins(case_dir)
    base = baseline(root)
    forget_plugins(case_dir)
    made = account_edit.produce(se.Snapshot(current), asked, root)
    assert isinstance(made, sd.Produced), (case, made)
    out = contract.prepare(current, made, root, base, DESKTOP)
    assert isinstance(out, contract.Prepared), (case, out)
    files = {f.path: f.text for f in out.files}
    assert set(files) == {path}, case
    expected = oracle_new_errors(case_dir, tmp_path / "errors", files)
    assert strip_entries(out.new_errors) == expected, case
    # Beancount's own parse of the written file: the open with exactly the two keys added, every other entry's key
    # unchanged (as a multiset: location-free).
    old_keys = Counter(entry_keys.entry_key(e) for e in parser.parse_string(current[path].decode(), path)[0])
    new_entries = parser.parse_string(files[path], path)[0]
    new_keys = Counter(entry_keys.entry_key(e) for e in new_entries)
    assert old_keys - new_keys == Counter({key: 1}), case
    (added,) = (new_keys - old_keys).elements()
    (edited,) = [e for e in new_entries if entry_keys.entry_key(e) == added]
    assert isinstance(edited, data.Open), case
    assert edited.account == opened.account, case
    meta = {k: v for k, v in edited.meta.items() if k not in entry_keys.LOCATION}
    old_meta = {k: v for k, v in opened.meta.items() if k not in entry_keys.LOCATION}
    ids = f"{old_meta['ofx-bank-id']} S0326" if "ofx-bank-id" in old_meta else "S0326"
    assert meta == {**old_meta, "s0326-note": "corpus", "ofx-bank-id": ids}, case
    assert (edited.date, edited.currencies, edited.booking) == (opened.date, opened.currencies, opened.booking), case
    # Outside the open's lines, the file is byte for byte the same.
    old_text = current[path].decode()
    lineno = int(opened.meta["lineno"])
    lines = old_text.splitlines(keepends=True)
    stop = lineno  # Fava's span: the open's line and the indented, non-blank lines after it
    while stop < len(lines) and lines[stop].strip() and lines[stop][0].isspace():
        stop += 1
    head, tail = "".join(lines[: lineno - 1]), "".join(lines[stop:])
    assert files[path].startswith(head), case
    assert files[path].endswith(tail), case
    assert len(files[path]) > len(head) + len(tail), case
    # Beancount's loader reads the written copy with the same open.
    copy = tmp_path / "written"
    shutil.copytree(case_dir, copy)
    for p, t in files.items():
        (copy / Path(p).relative_to(case_dir)).write_bytes(t.encode())
    forget_plugins(case_dir)
    loaded = loader.load_file(str(copy / "main.beancount"))[0]
    forget_plugins(copy)
    found = [e for e in loaded if isinstance(e, data.Open) and e.account == opened.account and e.meta.get("s0326-note")]
    assert len(found) == 1, case
    return 1


def test_the_d1_corpus_edits_match_beancounts_parse_and_errors(tmp_path_factory: pytest.TempPathFactory) -> None:
    """Every `load` case of the D1 write corpus (no parametrize: a case cannot be switched off by an empty list); the
    counts are the population recorded in the S0326 journal's Hand-off."""
    failures: list[str] = []
    runs = 0
    for case in LOAD_CASES:
        try:
            runs += corpus_case(case, tmp_path_factory.mktemp(case))
        except AssertionError as e:
            failures.append(f"{case}: {e}")
    assert failures == []
    assert (len(LOAD_CASES), runs) == (17, 17)
