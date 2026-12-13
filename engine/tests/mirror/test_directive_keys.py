"""The mirror's account columns added by S0322 (A-accounts AC1a; surface.toml), one behaviour per test with its near
miss (EP-29). Ledgers are synthetic (INV-23), built in temp folders (INV-24).

- `key_digest` on `balance_assertions`, `pad_directives`, `notes`, `documents`, and `open_key_digest`,
  `close_key_digest` on `accounts`: `entry_keys.digest` of the key of the directive **as parsed**, found by its kind
  and place; NULL for an entry no parsed directive of its kind stands at (padding, a folder document, a plugin's),
  and for two parsed directives of one kind at one place. "Generated" is derived from it (JB-16).
- `accounts.close_metadata_json`: the latest `close`'s metadata (its `reason`, INV-21).
- `documents.source`: `ledger` for a written `document`, `folder` for one Beancount's documents step found, NULL for
  a plugin's.
- `commodities.display_precision`: Beancount's `dcontext`, most common fractional digits (L3-08).
- `ledger_profile.tolerance_multiplier`: Beancount's option, typed as decimal text (T7).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from ledger_engine.ledger import beancount_port as port
from ledger_engine.ledger import load_failure, overlay, rebuild
from ledger_engine.ledger.core import entry_keys
from ledger_engine.ledger.policy import DESKTOP
from ledger_engine.mirror.core import rows as row_builders
from ledger_engine.mirror.core import schema
from tests.ledger import parity
from tests.mirror import checksums

from .support import STAMP, TODAY, build_text, load_root, rows, write_ledger

pytestmark = [pytest.mark.inv("INV-02"), pytest.mark.inv("INV-21")]

OPENS = (
    '2020-01-01 open Assets:Bank EUR\n  number: "123"\n2020-01-01 open Equity:Opening\n2020-01-01 open Expenses:Food\n'
)
PAD = "2021-01-02 pad Assets:Bank Equity:Opening\n"
CHECK = "2021-01-03 balance Assets:Bank  100.00 EUR\n"
FAILING = "2021-01-04 balance Assets:Bank  101.00 EUR\n"
NOTE = '2021-01-04 note Assets:Bank "called the bank"\n'
DOC = '2021-01-04 document Assets:Bank "statement.pdf"\n'
CLOSE = '2021-02-01 close Assets:Bank\n  reason: "moved banks"\n'


def key_of(text: str, folder: Path) -> str:
    """The write side's key of the one directive `text` holds, parsed as a file of `folder` (a `document`'s path
    resolves beside it, as in the ledger)."""
    key = entry_keys.key_of_text(text, str(folder / "main.beancount"))
    assert key is not None
    return entry_keys.digest(key)


def ledger(tmp_path: Path, text: str, files: dict[str, str] | None = None) -> tuple[Any, Path]:
    folder = tmp_path / "ledger"
    return build_text(tmp_path, text, files=files), folder


# ---- key digests --------------------------------------------------------------------------------------------------


def test_each_directives_digest_is_the_key_of_its_line_as_written(tmp_path: Path) -> None:
    con, folder = ledger(tmp_path, OPENS + PAD + CHECK + NOTE + DOC + CLOSE, files={"statement.pdf": "synthetic"})
    assert rows(con, "SELECT key_digest FROM m_pad_directives") == [(key_of(PAD, folder),)]
    assert rows(con, "SELECT key_digest FROM m_balance_assertions") == [(key_of(CHECK, folder),)]
    assert rows(con, "SELECT key_digest FROM m_notes") == [(key_of(NOTE, folder),)]
    assert rows(con, "SELECT key_digest FROM m_documents") == [(key_of(DOC, folder),)]
    got = rows(con, "SELECT name, open_key_digest, close_key_digest FROM m_accounts ORDER BY name")
    bank_open = '2020-01-01 open Assets:Bank EUR\n  number: "123"\n'
    assert got[0] == ("Assets:Bank", key_of(bank_open, folder), key_of(CLOSE, folder))
    assert got[1] == ("Equity:Opening", key_of("2020-01-01 open Equity:Opening\n", folder), None)
    # The near miss: another spelling of the same check is another key (the write contract's entry key).
    assert key_of(CHECK.replace("100.00", "100.0"), folder) != key_of(CHECK, folder)


def test_a_failing_checks_digest_is_its_parse_not_the_entry_beancount_marked(tmp_path: Path) -> None:
    """Beancount's balance check sets `diff_amount` on the loaded entry of a check that fails: the digest is still the
    one of the line as written, so an edit that parses the line names it."""
    passing = "2021-01-03 balance Assets:Bank  0.00 EUR\n"
    con, folder = ledger(tmp_path, OPENS + passing + FAILING)
    got = rows(con, "SELECT amount_number, passed, key_digest FROM m_balance_assertions ORDER BY id")
    assert got == [("0.00", 1, key_of(passing, folder)), ("101.00", 0, key_of(FAILING, folder))]
    loaded = load_root(folder / "main.beancount")
    failed = [e for e in loaded.entries if isinstance(e, port.Balance) and e.diff_amount is not None]
    assert len(failed) == 1
    assert entry_keys.digest(entry_keys.entry_key(failed[0])) != key_of(FAILING, folder)  # the loaded entry's differs


def test_a_padding_transaction_never_takes_its_pads_digest(tmp_path: Path) -> None:
    """Beancount makes the padding transaction at the `pad`'s place: kinds are kept apart, so the pad has its digest
    and the padding transaction keeps none."""
    con, folder = ledger(tmp_path, OPENS + PAD + CHECK)
    assert rows(con, "SELECT key_digest FROM m_pad_directives") == [(key_of(PAD, folder),)]
    assert rows(con, "SELECT DISTINCT transaction_flag, transaction_key_digest FROM m_postings") == [("P", None)]


def test_a_folder_document_has_no_digest_and_is_marked_folder(tmp_path: Path) -> None:
    con, folder = ledger(
        tmp_path,
        'option "documents" "docs"\n' + OPENS + DOC,
        files={"statement.pdf": "synthetic", "docs/Assets/Bank/2021-01-05.found.pdf": "synthetic"},
    )
    got = rows(con, "SELECT date, source, key_digest FROM m_documents ORDER BY date")
    assert got == [("2021-01-04", "ledger", key_of(DOC, folder)), ("2021-01-05", "folder", None)]


PLUGIN = '''"""Test plugin (S0322): a note, a check and a document made by the plugin, at a place of its own, line 0
as Beancount's own plugins give (a folder document's line, at another file)."""
from beancount.core import data
from beancount.core.amount import Amount
from decimal import Decimal
import datetime, os

__plugins__ = ["extra"]


def extra(entries, options_map):
    meta = data.new_metadata("<s0322>", 0)
    day = datetime.date(2021, 1, 9)
    folder = os.path.dirname(options_map["filename"])
    return entries + [
        data.Note(meta, day, "Assets:Bank", "made by a plugin", None, None),
        data.Balance(meta, day, "Assets:Bank", Amount(Decimal("0"), "EUR"), None, None),
        data.Document(meta, day, "Assets:Bank", os.path.join(folder, "statement.pdf"), None, None),
    ], []
'''


def test_a_plugins_directives_have_no_digest_and_its_document_no_source(tmp_path: Path) -> None:
    con, folder = ledger(
        tmp_path,
        'option "insert_pythonpath" "TRUE"\nplugin "s0322_extra"\n' + OPENS + NOTE + DOC,
        files={"s0322_extra.py": PLUGIN, "statement.pdf": "synthetic"},
    )
    assert rows(con, "SELECT comment, key_digest FROM m_notes ORDER BY id") == [
        ("called the bank", key_of(NOTE, folder)),
        ("made by a plugin", None),
    ]
    assert rows(con, "SELECT key_digest FROM m_balance_assertions") == [(None,)]
    assert rows(con, "SELECT date, source, key_digest FROM m_documents ORDER BY id") == [
        ("2021-01-04", "ledger", key_of(DOC, folder)),
        ("2021-01-09", None, None),
    ]


def test_two_parsed_directives_of_one_kind_at_one_place_have_no_digest(tmp_path: Path) -> None:
    """A user's own `lineno:` metadata replaces the place the parser records (entry_keys' stated limit): two notes
    claiming one line cannot be told apart, so neither gets a digest; a note elsewhere keeps its own, and a check
    claiming the same line keeps its own (kinds apart)."""
    twin = '2021-01-05 note Assets:Bank "x"\n  lineno: 3\n'
    check = "2021-01-06 balance Assets:Bank  0 EUR\n  lineno: 3\n"
    con, folder = ledger(tmp_path, OPENS + twin + twin.replace('"x"', '"y"') + NOTE + check)
    got = rows(con, "SELECT comment, key_digest FROM m_notes ORDER BY comment")
    assert got == [("called the bank", key_of(NOTE, folder)), ("x", None), ("y", None)]
    assert rows(con, "SELECT key_digest FROM m_balance_assertions") == [(key_of(check, folder),)]


def test_the_earliest_open_and_the_latest_close_with_its_metadata(tmp_path: Path) -> None:
    """An account opened twice keeps its earliest `open` (as the table did) and closed twice its latest `close`:
    their digests and the close's metadata are of those same entries."""
    early = "2019-06-01 open Assets:Bank EUR\n"
    first_close = '2021-01-15 close Assets:Bank\n  reason: "first"\n'
    con, folder = ledger(tmp_path, OPENS + early + first_close + CLOSE)
    name, open_date, close_date, open_key, close_key, meta = rows(
        con,
        "SELECT name, open_date, close_date, open_key_digest, close_key_digest, close_metadata_json FROM m_accounts"
        " WHERE name = 'Assets:Bank'",
    )[0]
    assert (name, open_date, close_date) == ("Assets:Bank", "2019-06-01", "2021-02-01")
    assert open_key == key_of(early, folder)
    assert close_key == key_of(CLOSE, folder)
    assert json.loads(meta)["reason"] == "moved banks"
    assert rows(con, "SELECT close_metadata_json FROM r_accounts WHERE name = 'Equity:Opening'") == [(None,)]


def test_existing_transaction_digests_are_unchanged(tmp_path: Path) -> None:
    lunch = '2021-05-10 * "Cafe" "lunch"\n  Expenses:Food  10.50 EUR\n  Assets:Bank\n'
    con, folder = ledger(tmp_path, OPENS + NOTE + lunch)
    assert rows(con, "SELECT DISTINCT transaction_key_digest FROM m_postings") == [(key_of(lunch, folder),)]


def test_the_open_and_the_rebuild_find_the_same_keys_for_every_kind(tmp_path: Path) -> None:
    root = write_ledger(
        tmp_path / "l",
        OPENS + 'include "more.beancount"\n' + PAD + CHECK + NOTE + CLOSE,
        {"more.beancount": '2021-01-05 note Assets:Bank "more"\n'},
    )
    opened = load_root(root)
    keys: dict[Any, Any] = {}
    rebuild._real_load(str(root), [], keys)  # pyright: ignore[reportPrivateUsage]
    kinds = sorted(kind.__name__ for kind, _ in opened.keys)
    assert kinds == ["Balance", "Close", "Note", "Note", "Open", "Open", "Open", "Pad"]
    assert keys == opened.keys


# ---- the corpus oracle --------------------------------------------------------------------------------------------

KEYED_TABLES = {
    "balance_assertions": port.Balance,
    "pad_directives": port.Pad,
    "notes": port.Note,
    "documents": port.Document,
}


def parsed_by_place(loaded: overlay.Loaded) -> dict[tuple[type, str, int], list[port.Directive]]:
    """Every file the load read, parsed again by Beancount's parser one file at a time (not the mirror's map): each
    directive by its kind and place."""
    out: dict[tuple[type, str, int], list[port.Directive]] = {}
    for name in loaded.options["include"]:
        entries, _, _ = port.parse_string(Path(name).read_bytes(), name)
        for e in entries:
            out.setdefault((type(e), e.meta["filename"], e.meta["lineno"]), []).append(e)
    return out


def expected(found: dict[tuple[type, str, int], list[port.Directive]], kind: type, meta: str | None) -> str | None:
    if meta is None:
        return None
    m = json.loads(meta)
    at = found.get((kind, m.get("filename"), m.get("lineno")), [])
    return entry_keys.digest(entry_keys.entry_key(at[0])) if len(at) == 1 else None


def test_every_digest_on_every_corpus_root_is_the_key_of_the_parsed_directive_at_its_place(tmp_path: Path) -> None:
    """The oracle: each row's digest against the key of the directive Beancount's parser reads at the row's own place
    (its metadata's `filename` and `lineno`), on every corpus root that loads."""
    counts = {"rows": 0, "keyed": 0, "generated": 0, "roots": 0}
    for r in checksums.roots(tmp_path):
        checksums.forget_copied_modules()
        with parity.fresh_plugins(r.folder):
            loaded = overlay.load(str(r.root), {}, DESKTOP)
        if not isinstance(loaded, overlay.Loaded):
            continue
        found = parsed_by_place(loaded)
        made = row_builders.table_rows(loaded.entries, loaded.reported, loaded.options, TODAY, STAMP, loaded.keys)
        for table, kind in KEYED_TABLES.items():
            names = [c.name for c in schema.BY_NAME[table].columns]
            meta_at, key_at = names.index("metadata_json"), names.index("key_digest")
            for row in made[table]:
                want = expected(found, kind, row[meta_at])  # pyright: ignore[reportArgumentType]
                assert row[key_at] == want, (r.case, table, row)
                counts["rows"] += 1
                counts["keyed" if want is not None else "generated"] += 1
        names = [c.name for c in schema.BY_NAME["accounts"].columns]
        for row in made["accounts"]:
            got = dict(zip(names, row, strict=True))
            assert got["open_key_digest"] == expected(found, port.Open, got["metadata_json"]), (r.case, row)  # pyright: ignore[reportArgumentType]
            assert got["close_key_digest"] == expected(found, port.Close, got["close_metadata_json"]), (r.case, row)  # pyright: ignore[reportArgumentType]
            counts["rows"] += 1
        counts["roots"] += 1
    assert counts["roots"] >= 40, counts
    assert counts["keyed"] >= 100, counts
    assert counts["generated"] >= 1, counts  # the documents cases' folder documents


def test_display_precision_on_every_corpus_root_is_beancounts_most_common(tmp_path: Path) -> None:
    compared = 0
    for r in checksums.roots(tmp_path):
        checksums.forget_copied_modules()
        with parity.fresh_plugins(r.folder):
            loaded = overlay.load(str(r.root), {}, DESKTOP)
        if not isinstance(loaded, overlay.Loaded):
            continue
        made = row_builders.table_rows(loaded.entries, loaded.reported, loaded.options, TODAY, STAMP, loaded.keys)
        names = [c.name for c in schema.BY_NAME["commodities"].columns]
        for row in made["commodities"]:
            got = dict(zip(names, row, strict=True))
            seen = port.display_precision(loaded.options, str(got["code"]))
            assert got["display_precision"] == (None if seen is None else seen.most_common), (r.case, row)
            compared += 1
    assert compared >= 80, compared  # 84 codes on 46 roots at S0322


def test_the_rebuild_finds_the_same_keys_on_every_corpus_root(tmp_path: Path) -> None:
    compared = directives = 0
    for r in checksums.roots(tmp_path):
        checksums.forget_copied_modules()
        with parity.fresh_plugins(r.folder):
            opened = overlay.load(str(r.root), {}, DESKTOP)
            if not isinstance(opened, overlay.Loaded):
                continue
            keys: dict[Any, Any] = {}
            try:
                rebuild._real_load(str(r.root), [], keys)  # pyright: ignore[reportPrivateUsage]
            except Exception as e:  # Beancount's own load raising on the root: the rebuild refuses it
                if not (isinstance(e, port.EncryptedFileMet) or load_failure.beancounts(e)):
                    raise
                continue
        assert keys == opened.keys, r.case
        compared += 1
        directives += sum(
            1 for kind, _ in opened.keys if kind in KEYED_TABLES.values() or kind in (port.Open, port.Close)
        )
    assert compared >= 40, compared
    assert directives >= 300, directives  # keys of kinds other than transactions, compared too


# ---- display precision and the ledger profile ---------------------------------------------------------------------


def test_display_precision_is_the_most_common_number_of_decimals(tmp_path: Path) -> None:
    con, _ = ledger(
        tmp_path,
        "2020-01-01 commodity GBP\n"
        + OPENS
        + '2021-01-01 * "a"\n  Expenses:Food  1.5 EUR\n  Assets:Bank  -1.50 EUR\n'
        + '2021-01-02 * "b"\n  Expenses:Food  2.25 EUR\n  Assets:Bank  -2.25 EUR\n'
        + '2021-01-03 * "c"\n  Expenses:Food  0.125 EUR\n  Assets:Bank  -0.125 EUR\n',
    )
    # Decimals written: one with 1, three with 2, two with 3: the most common is 2 (the most is 3).
    assert rows(con, "SELECT code, display_precision FROM r_commodities ORDER BY code") == [("EUR", 2), ("GBP", None)]


def test_the_display_precision_option_wins(tmp_path: Path) -> None:
    con, _ = ledger(
        tmp_path,
        'option "display_precision" "EUR:0.001"\n'
        + OPENS
        + '2021-01-01 * "a"\n  Expenses:Food  1.50 EUR\n  Assets:Bank  -1.50 EUR\n',
    )
    assert rows(con, "SELECT code, display_precision FROM r_commodities") == [("EUR", 3)]


@pytest.mark.parametrize(
    ("option", "want"),
    [
        ("", "0.5"),
        ('option "tolerance_multiplier" "0.6"\n', "0.6"),
        ('option "inferred_tolerance_multiplier" "0.7"\n', "0.7"),  # Beancount's deprecated alias
        ('option "tolerance_multiplier" "1E-1"\n', "0.1"),  # plain notation, never an exponent
    ],
)
def test_the_tolerance_multiplier_is_beancounts_option(tmp_path: Path, option: str, want: str) -> None:
    con, _ = ledger(tmp_path, option + OPENS)
    assert rows(con, "SELECT tolerance_multiplier FROM r_ledger_profile") == [(want,)]


SETTER = '''"""Test plugin (S0322): sets the tolerance multiplier to a value of its own."""
__plugins__ = ["setter"]


def setter(entries, options_map, config):
    options_map["tolerance_multiplier"] = eval(config)
    return entries, []
'''


@pytest.mark.parametrize(
    ("value", "want"),
    [
        ("2", "2"),
        ("'x'", None),
        ("True", None),
        ("0.25", None),
        ("__import__('decimal').Decimal('NaN')", None),
        ("__import__('decimal').Decimal('0.75')", "0.75"),
    ],
)
def test_a_multiplier_a_plugin_sets_is_kept_only_when_it_is_a_whole_or_decimal_number(
    tmp_path: Path, value: str, want: str | None
) -> None:
    """Beancount multiplies by it: an int works, anything else is no multiplier the mirror can state (a float is not
    a Decimal; Beancount's own check then fails on a check with decimals)."""
    con, _ = ledger(
        tmp_path,
        f'option "insert_pythonpath" "TRUE"\nplugin "s0322_setter" "{value}"\n' + OPENS,
        files={"s0322_setter.py": SETTER},
    )
    assert rows(con, "SELECT tolerance_multiplier FROM r_ledger_profile") == [(want,)]
