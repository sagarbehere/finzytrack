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
from collections import Counter
from pathlib import Path
from typing import Any, cast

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


def test_a_written_document_with_a_users_lineno_0_is_taken_for_a_folder_document(tmp_path: Path) -> None:
    """The stated limit (README "Document source", `entry_keys`' location limit): a user's `lineno: 0` puts a written
    document at the folder documents' place. The near miss: `lineno: 1` keeps it `ledger`."""
    zero, _ = ledger(tmp_path / "z", OPENS + DOC + "  lineno: 0\n", files={"statement.pdf": "synthetic"})
    assert rows(zero, "SELECT source, key_digest FROM m_documents") == [("folder", None)]
    one_, _ = ledger(tmp_path / "o", OPENS + DOC + "  lineno: 1\n", files={"statement.pdf": "synthetic"})
    assert rows(one_, "SELECT source, key_digest IS NOT NULL FROM m_documents") == [("ledger", 1)]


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


REUSE = '''"""Test plugin (S0322 fix round 1, V1): entries that keep a written directive's metadata (its place). `mode`:
copy a note and a close to the other account, duplicate the note (or the close) as it is, copy the check to
another currency, or move the note to the other account or to the next day."""
import datetime

from beancount.core import amount, data
from beancount.core.number import D

__plugins__ = ["reuse"]


def reuse(entries, options_map, mode):
    out = []
    for e in entries:
        mine = isinstance(e, (data.Note, data.Close, data.Balance)) and e.account == "Assets:Bank:Sub"
        if mine and mode == "move" and isinstance(e, data.Note):
            out.append(e._replace(account="Assets:Bank"))
            continue
        if mine and mode == "redate" and isinstance(e, data.Note):
            out.append(e._replace(date=e.date + datetime.timedelta(days=1)))
            continue
        out.append(e)
        if mine and mode == "copy":
            out.append(e._replace(account="Assets:Bank"))
        elif mine and mode == "twin" and isinstance(e, data.Note):
            out.append(e._replace())
        elif mine and mode == "close_twin" and isinstance(e, data.Close):
            out.append(e._replace())
        elif mine and mode == "other_currency" and isinstance(e, data.Balance):
            out.append(e._replace(amount=amount.Amount(D("0"), "USD")))
    return out, []
'''
SUB = "2020-01-01 open Assets:Bank:Sub EUR\n"
SUB_NOTE = '2021-01-04 note Assets:Bank:Sub "called the bank"\n'
SUB_CLOSE = "2021-02-01 close Assets:Bank:Sub\n"
SUB_CHECK = "2021-01-03 balance Assets:Bank:Sub  0.00 EUR\n"


def reused(tmp_path: Path, mode: str, more: str = "") -> tuple[Any, Path]:
    return ledger(
        tmp_path,
        f'option "insert_pythonpath" "TRUE"\nplugin "s0322_reuse" "{mode}"\n'
        + OPENS
        + SUB
        + more
        + SUB_NOTE
        + SUB_CLOSE,
        files={"s0322_reuse.py": REUSE},
    )


def test_a_plugins_copy_that_keeps_the_written_meta_on_another_account_has_no_digest(tmp_path: Path) -> None:
    """V1: the copy stands at the written line's place but names another account, so it is not that line (its
    reference `{note, Assets:Bank, date, digest}` would name a line that says `Assets:Bank:Sub`); the written one
    keeps its digest. Also for a `close` (the accounts table)."""
    con, folder = reused(tmp_path, "copy")
    assert rows(con, "SELECT account, key_digest FROM m_notes ORDER BY account") == [
        ("Assets:Bank", None),
        ("Assets:Bank:Sub", key_of(SUB_NOTE, folder)),
    ]
    got = rows(con, "SELECT name, close_key_digest FROM m_accounts WHERE name LIKE 'Assets:Bank%' ORDER BY name")
    assert got == [("Assets:Bank", None), ("Assets:Bank:Sub", key_of(SUB_CLOSE, folder))]


def test_a_plugin_that_moves_a_written_directive_to_another_account_or_date_leaves_it_no_digest(tmp_path: Path) -> None:
    moved, _ = reused(tmp_path / "m", "move")
    assert rows(moved, "SELECT account, key_digest FROM m_notes") == [("Assets:Bank", None)]
    redated, _ = reused(tmp_path / "d", "redate")
    assert rows(redated, "SELECT date, account, key_digest FROM m_notes") == [("2021-01-05", "Assets:Bank:Sub", None)]


def test_two_loaded_entries_that_both_match_a_written_line_have_no_digest(tmp_path: Path) -> None:
    """A plugin's exact copy (same account, date and place) cannot be told from the written entry: neither is named
    by the line. The near miss: the close the plugin leaves alone keeps its digest."""
    con, folder = reused(tmp_path, "twin")
    assert rows(con, "SELECT account, key_digest FROM m_notes") == [("Assets:Bank:Sub", None)] * 2
    got = rows(con, "SELECT close_key_digest FROM m_accounts WHERE name = 'Assets:Bank:Sub'")
    assert got == [(key_of(SUB_CLOSE, folder),)]


def test_a_close_twin_leaves_the_account_without_a_close_digest(tmp_path: Path) -> None:
    """The twin rule on the accounts table (S0322 verifier r2, R2-1): a plugin's exact copy of a `close` cannot be
    told from the written one, so the account has no close digest. The near miss: the note beside it keeps its own."""
    con, folder = reused(tmp_path, "close_twin")
    assert rows(con, "SELECT close_key_digest FROM m_accounts WHERE name = 'Assets:Bank:Sub'") == [(None,)]
    assert rows(con, "SELECT key_digest FROM m_notes") == [(key_of(SUB_NOTE, folder),)]


def test_a_copy_in_another_currency_nulls_the_written_check_too(tmp_path: Path) -> None:
    """The rule is "the only loaded entry that names the line's account and date", not only exact copies (R2-1): a
    plugin's check on the same account and date in another currency leaves both checks without a digest, and the note
    keeps its own. The near miss: without the plugin's copy, the written check keeps its digest."""
    con, folder = reused(tmp_path, "other_currency", SUB_CHECK)
    got = rows(con, "SELECT amount_currency, key_digest FROM m_balance_assertions ORDER BY amount_currency")
    assert got == [("EUR", None), ("USD", None)]
    assert rows(con, "SELECT key_digest FROM m_notes") == [(key_of(SUB_NOTE, folder),)]
    alone, alone_folder = reused(tmp_path / "alone", "none", SUB_CHECK)
    assert rows(alone, "SELECT key_digest FROM m_balance_assertions") == [(key_of(SUB_CHECK, alone_folder),)]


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


type Claim = tuple[type, object, object, object, object]
"""A loaded entry's kind, place (`filename`, `lineno`) and what its reference names besides the digest: its account
and its date (ISO)."""


def claims(loaded: overlay.Loaded) -> Counter[Claim]:
    """How many loaded entries of each keyed kind other than a transaction stand at each place with each account and
    date: a written line names a loaded entry only when that entry alone carries the line's account and date there."""
    kinds = (*KEYED_TABLES.values(), port.Open, port.Close)
    out: Counter[Claim] = Counter()
    for e in loaded.entries:
        if type(e) in kinds and e.meta:
            at = (e.meta.get("filename"), e.meta.get("lineno"))
            out[(type(e), *at, cast("Any", e).account, e.date.isoformat())] += 1
    return out


def expected(
    found: dict[tuple[type, str, int], list[port.Directive]],
    claimed: Counter[Claim],
    kind: type,
    meta: str | None,
    account: object,
    day: object,
) -> str | None:
    """The key of the one directive of `kind` the parser reads at the row's place, when it names the row's account and
    date and no other loaded entry of the kind there does too; else None (a plugin's entry, a folder document, a
    plugin's copy of a written line on another account, or a copy no one can tell from it)."""
    if meta is None:
        return None
    m = json.loads(meta)
    at = found.get((kind, m.get("filename"), m.get("lineno")), [])
    if len(at) != 1 or (cast("Any", at[0]).account, at[0].date.isoformat()) != (account, day):
        return None
    if claimed[(kind, m.get("filename"), m.get("lineno"), account, day)] != 1:
        return None
    return entry_keys.digest(entry_keys.entry_key(at[0]))


def check_digests(loaded: overlay.Loaded, case: str, counts: dict[str, int]) -> None:
    """The oracle on one load: each row's digest against the key of the directive Beancount's parser reads at the
    row's own place (its metadata's `filename` and `lineno`) when that directive names the row's account and date and
    no other loaded entry there does too; and no written line is named by two rows of its kind."""
    found, claimed = parsed_by_place(loaded), claims(loaded)
    made = row_builders.table_rows(loaded.entries, loaded.reported, loaded.options, TODAY, STAMP, loaded.keys)
    for table, kind in KEYED_TABLES.items():
        names = [c.name for c in schema.BY_NAME[table].columns]
        meta_at, key_at = names.index("metadata_json"), names.index("key_digest")
        account_at, date_at = names.index("account"), names.index("date")
        named: Counter[object] = Counter()
        for row in made[table]:
            want = expected(found, claimed, kind, row[meta_at], row[account_at], row[date_at])  # pyright: ignore[reportArgumentType]
            assert row[key_at] == want, (case, table, row)
            if row[key_at] is not None:
                m = json.loads(str(row[meta_at]))
                named[(m["filename"], m["lineno"])] += 1
            counts["rows"] += 1
            counts["keyed" if want is not None else "generated"] += 1
        assert all(n == 1 for n in named.values()), (case, table, named)
    names = [c.name for c in schema.BY_NAME["accounts"].columns]
    for row in made["accounts"]:
        got = dict(zip(names, row, strict=True))
        want_open = expected(found, claimed, port.Open, got["metadata_json"], got["name"], got["open_date"])  # pyright: ignore[reportArgumentType]
        want_close = expected(
            found,
            claimed,
            port.Close,
            got["close_metadata_json"],  # pyright: ignore[reportArgumentType]
            got["name"],
            got["close_date"],
        )
        assert got["open_key_digest"] == want_open, (case, row)
        assert got["close_key_digest"] == want_close, (case, row)
        for meta, want in ((got["metadata_json"], want_open), (got["close_metadata_json"], want_close)):
            if meta is not None:  # an account opened or closed by an entry (not only named by a posting)
                counts["keyed" if want is not None else "generated"] += 1
        counts["rows"] += 1


def test_every_digest_on_every_corpus_root_is_the_key_of_the_parsed_directive_at_its_place(tmp_path: Path) -> None:
    """The oracle (`check_digests`) on every corpus root that loads."""
    counts = {"rows": 0, "keyed": 0, "generated": 0, "roots": 0}
    for r in checksums.roots(tmp_path):
        checksums.forget_copied_modules()
        with parity.fresh_plugins(r.folder):
            loaded = overlay.load(str(r.root), {}, DESKTOP)
        if not isinstance(loaded, overlay.Loaded):
            continue
        check_digests(loaded, r.case, counts)
        counts["roots"] += 1
    assert counts["roots"] >= 40, counts
    assert counts["keyed"] >= 100, counts
    assert counts["generated"] >= 1, counts  # the documents cases' folder documents


@pytest.mark.parametrize("mode", ["copy", "move", "redate", "twin", "close_twin", "other_currency"])
def test_the_oracle_sees_a_plugins_entry_that_keeps_a_written_directives_place(tmp_path: Path, mode: str) -> None:
    """The oracle's own near miss (V1): no corpus root has a plugin that reuses a written directive's metadata, so
    the oracle is run on the shapes of it (a note, a close and a check; R2-1); it found the plugin's copy "expected"
    when it looked by place only."""
    _, folder = reused(tmp_path, mode, SUB_CHECK)
    counts = {"rows": 0, "keyed": 0, "generated": 0}
    check_digests(load_root(folder / "main.beancount"), mode, counts)
    assert counts["generated"] >= 1, counts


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
        ('option "tolerance_multiplier" "-0.5"\n', "-0.5"),  # Beancount takes a negative one; kept as set (V3)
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
