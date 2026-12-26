"""Canonical entry keys and error keys (S0116; ADR-0008 steps 2 and 3): what moves with a splice is left out, what
the user wrote is kept."""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

from beancount import loader
from beancount.parser import parser

from ledger_engine.ledger import beancount_port as port
from ledger_engine.ledger.core import entry_keys
from ledger_engine.ledger.overlay import Loaded, load
from ledger_engine.ledger.policy import DESKTOP
from ledger_engine.mirror.core import rows
from tests.ledger import parity
from tests.mirror.support import errors_before

TXN = '2024-01-05 * "Shop" "lunch" #t ^l\n  memo: "x"\n  Expenses:Food  10.50 USD\n  Assets:Cash\n'


def key(text: str, path: str = "/l/main.bean") -> str:
    entries, errors, _ = parser.parse_string(text, path)
    assert not errors
    assert len(entries) == 1
    return entry_keys.entry_key(entries[0])


def test_an_entry_s_key_leaves_out_its_line_and_keeps_its_text() -> None:
    assert key(TXN) == key("\n\n; moved down\n" + TXN)
    assert key(TXN) == entry_keys.key_of_text(TXN, "/l/main.bean")
    for changed in (
        TXN.replace("10.50", "10.5"),  # the same number, other decimals
        TXN.replace("*", "!"),
        TXN.replace("#t", "#u"),
        TXN.replace('memo: "x"', 'memo: "y"'),
        TXN.replace("  Assets:Cash\n", "  Assets:Bank\n"),
        TXN.replace('"Shop" "lunch"', '"lunch"'),
        TXN.replace("#t ^l", "#t #u ^l"),
    ):
        assert key(changed) != key(TXN), changed


def test_key_of_text_is_none_unless_the_text_is_one_entry() -> None:
    assert entry_keys.key_of_text(TXN + TXN, "/l/main.bean") is None
    assert entry_keys.key_of_text("2024-01-05 open nope\n", "/l/main.bean") is None
    assert entry_keys.key_of_text("; nothing\n", "/l/main.bean") is None


LEDGER = (
    "2024-01-01 open Assets:Broker\n"
    "2024-01-01 open Assets:Pay USD\n"
    '2024-01-02 * "buy"\n'
    "  Assets:Broker  1 HOO {10 USD}\n"
    "  Assets:Pay\n"
    '2024-01-03 * "sell"\n'
    "  Assets:Broker  -1 HOO {11 USD}\n"
    "  Assets:Pay\n"
    "2024-01-10 balance Assets:Pay  5 USD\n"
)


def error_keys(text: str) -> list[str]:
    _, errors, _ = loader.load_string(text)
    return sorted(entry_keys.error_digests(rows.error_rows(errors)))


def digest_of(row: rows.Row) -> str:
    """The key digest of one `ledger_errors` row (`id, source_file, line_number, message, error_type, entry_id`)
    that names no entry."""
    return entry_keys.error_digests(rows.ErrorRows([row], []))[0]


def test_an_error_s_key_leaves_out_locations_even_inside_its_message() -> None:
    """The booking error prints its posting, `'lineno': 7` with it; moved down three lines it is the same error."""
    _, errors, _ = loader.load_string(LEDGER)
    assert any("'lineno': 7" in e.message for e in errors)
    assert error_keys(LEDGER) == error_keys("\n\n\n" + LEDGER)
    assert len(error_keys(LEDGER)) == 2


def test_an_error_s_key_changes_with_its_type_entry_or_message() -> None:
    base = error_keys(LEDGER)
    assert error_keys(LEDGER.replace("5 USD", "6 USD")) != base  # the message and the entry
    assert error_keys(LEDGER.replace('"sell"', '"sold"')) != base  # the entry only
    made = rows.error_rows(loader.load_string(LEDGER)[1])
    row = made.errors[0]
    other = rows.ErrorRows([row, (*row[:4], "OtherError", row[5])], made.entries)
    first, second = entry_keys.error_digests(other)
    assert first != second


def test_a_file_and_line_in_a_message_are_left_out_for_the_error_s_own_file() -> None:
    row = (1, "/l/main.bean", 3, "bad at /l/main.bean:3 here", "PluginError", None)
    moved = (1, "/l/main.bean", 9, "bad at /l/main.bean:9 here", "PluginError", None)
    other = (1, "/l/main.bean", 9, "bad at /l/other.bean:9 here", "PluginError", None)
    assert digest_of(row) == digest_of(moved)
    assert digest_of(row) != digest_of(other)


def test_tags_and_links_count_as_sets() -> None:
    assert key(TXN.replace("#t ^l", "#t #u ^l")) == key(TXN.replace("#t ^l", "#u #t ^l"))


def test_what_the_parser_does_not_tell_apart_has_one_key() -> None:
    """A metadata value written as an account or a currency, or as a string, is one string to Beancount: one key.
    Step 2b holds those bytes (`test_contract.py::test_a_metadata_value_s_spelling_is_held_by_the_bytes`)."""
    for bare, quoted in (("Assets:Foo", '"Assets:Foo"'), ("USD", '"USD"')):
        a = "2024-01-01 open Assets:Cash\n  xx: " + bare + "\n"
        b = "2024-01-01 open Assets:Cash\n  xx: " + quoted + "\n"
        assert key(a) == key(b)


def test_a_payee_written_as_empty_is_not_no_payee() -> None:
    """S0116 round 1 F4: Beancount's printer writes both as `* "lunch"`; the parse holds `""` and None."""
    assert key(TXN.replace('"Shop" "lunch"', '"" "lunch"')) != key(TXN.replace('"Shop" "lunch"', '"lunch"'))


BACKSLASH_PATHS = (
    "/l/a\\x41b/main.bean",  # `\x` with hex digits: re's replacement syntax rejects it ("bad escape")
    "/l/a\\1/main.bean",  # a group reference
    "/l/a\\Users/main.bean",  # `\U`
    "/l/a\\new/main.bean",  # `\n`: re rewrote it to a newline
    "/l/a\\\\b/main.bean",  # `\\`: re rewrote it to one backslash
    "C:\\Books\\x\\1\\new\\main.bean",  # a Windows path holds several of them
)


def test_a_path_holding_backslashes_is_left_out_of_its_message_as_written() -> None:
    """BL-0282 (1), S0127 verifier F6: the error's file is text to match, never `re.sub`'s replacement syntax. With
    a location in the message it becomes `<path>:_`, the path kept exactly; without one the message is unchanged.
    Before S0133, `\\x`, `\\1` and `\\U` raised `re.PatternError` (the contract refused `fault`), and `\\n` and `\\\\`
    were rewritten."""
    for p in BACKSLASH_PATHS:
        assert entry_keys.message_without_locations(f"bad at {p}:3 here", p) == f"bad at {p}:_ here", p
        assert entry_keys.message_without_locations("bad here", p) == "bad here", p
        assert entry_keys.message_without_locations(f"{p}:3 and {p}:12", p) == f"{p}:_ and {p}:_", p
        row = (1, p, 3, f"bad at {p}:3 here", "PluginError", None)
        moved = (1, p, 9, f"bad at {p}:9 here", "PluginError", None)
        other = (1, p, 9, f"bad at {p}x:9 here", "PluginError", None)
        assert digest_of(row) == digest_of(moved), p
        assert digest_of(row) != digest_of(other), p


# ---- S1022: each entry once, the same digests -------------------------------------------------------------------


def _without_location_before(value: Any) -> Any:
    """`entry_keys._without_location` at f50f4a64 (the oracle's own copy)."""
    if isinstance(value, dict):
        return {k: _without_location_before(v) for k, v in value.items() if k not in ("filename", "lineno")}  # pyright: ignore[reportUnknownVariableType]
    if isinstance(value, list):
        return [_without_location_before(v) for v in value]  # pyright: ignore[reportUnknownVariableType]
    return value


def key_before(row: tuple[Any, ...]) -> str:
    """The key text `entry_keys.error_key` made at f50f4a64 from a row of before (`errors_before`): type, entry
    without locations, message without locations, as one JSON text."""
    _, source_file, _, message, entry_json, error_type = row
    entry = None if entry_json is None else _without_location_before(json.loads(str(entry_json), parse_float=Decimal))
    text = entry_keys.message_without_locations(str(message), None if source_file is None else str(source_file))
    return json.dumps([str(error_type), entry, text], sort_keys=True, ensure_ascii=False, default=str)


def digests_before(errors: list[port.BeancountError]) -> list[str]:
    return [hashlib.sha256(key_before(r).encode()).hexdigest() for r in errors_before(errors)]


SEVERAL = (
    'option "operating_currency" "USD"\n'
    "2024-01-01 open Assets:Cash USD\n"
    "2024-01-01 open Expenses:Food USD\n"
    '2023-12-01 * "early \u00e9" #t\n'  # before the opens: each posting an error, then the currencies
    '  memo: "x"\n'
    "  Expenses:Food  1 ZZZ\n"
    "  Assets:Cash  -1 ZZZ\n"
    "  Expenses:Food  2 ZZZ\n"
    "  Assets:Cash  -2 ZZZ\n"
    '2024-02-01 * "off"\n'
    "  Expenses:Food  3 USD\n"
    "  Assets:Cash  -2 USD\n"
    "2024-03-01 balance Assets:Cash  7 USD\n"
)


def test_s1022_error_digests_are_the_digests_of_the_old_keys(tmp_path: Path) -> None:
    """D3: each error's digest is the SHA-256 of the key text the old `error_key` built, though no key text is built
    now: over a ledger whose one entry draws errors of several types and messages (dates before the opens, a
    commodity not allowed), an unbalanced transaction, a failing balance, the booking errors with locations in
    their messages (`LEDGER`), and every case of the parity corpus that loads (plugins, includes, documents, errors
    without entries)."""
    ledgers = [loader.load_string(SEVERAL)[1], loader.load_string(LEDGER)[1]]
    kinds = {type(e).__name__ for e in ledgers[0]}
    assert len(ledgers[0]) >= 8, len(ledgers[0])
    assert len(kinds) >= 2, kinds
    for case in parity.corpus_cases(tmp_path / "parity"):
        with parity.fresh_plugins(case.folder):
            loaded = load(str(case.root), {}, DESKTOP)
        if isinstance(loaded, Loaded):
            ledgers.append(list(loaded.reported))
    total = 0
    for errors in ledgers:
        assert entry_keys.error_digests(rows.error_rows(errors)) == digests_before(errors)
        total += len(errors)
    assert (len(ledgers), total) == (10, 52)  # the two above and the 8 parity cases that load


def test_s1022_one_entry_s_errors_differ_by_type_and_message() -> None:
    """The per-(type, entry) hash state (D3) is copied for each error, never shared: two errors about one entry with
    other messages, or another type, have other digests; two with the same type and message have one."""
    errors = loader.load_string(SEVERAL)[1]
    made = rows.error_rows(errors)
    entry_ids = [r[5] for r in made.errors]
    first = max(entry_ids, key=entry_ids.count)  # the transaction dated before the opens
    assert first is not None
    assert entry_ids.count(first) >= 4
    one_entry = [r for r in made.errors if r[5] == first]
    assert len({r[3] for r in one_entry}) >= 2  # several messages about the one entry
    same = [*one_entry, one_entry[0]]
    digests = entry_keys.error_digests(rows.ErrorRows(same, made.entries))
    assert digests[-1] == digests[0]
    assert len(set(digests)) == len({(r[4], r[3]) for r in one_entry})
    swapped = [(*one_entry[0][:4], "OtherError", first), one_entry[0]]
    a, b = entry_keys.error_digests(rows.ErrorRows(swapped, made.entries))
    assert a != b
