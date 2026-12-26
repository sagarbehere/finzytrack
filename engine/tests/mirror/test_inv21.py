"""The mirror passes the INV-21 goldens (BL-0021; spec design/specs/mirror/inv21-goldens.md, README "Ids" and
"Metadata JSON"; ADR-0026, ADR-0048, ADR-0055).

`corpora/ledgers/inv21/goldens.json` holds, per case, every transaction in Beancount's order with its v0.4
TransactionId, its content hash (`sha256`, the `transaction_content_hash` column) and its metadata JSON (transaction
and each posting), taken from v0.2.2's own code and re-derived from the spec (S0022). Each case is copied to a temp
folder, loaded with the overlay load and built; the mirror's `postings` rows, posting by posting, must equal the
goldens. The goldens store `filename` relative to the case folder (their one normalization); the mirror stores the
absolute path, so the test makes it relative the same way before comparing. The metadata JSON is compared byte for
byte up to number spelling (S1024; owner, 2026-12-19: "Option 2" of
`design/inbox/answered/20261218-mirror-json-decimal-spelling.md`, whose option 2 reads "Write plain notation
everywhere and change INV-21's metadata comparison"): v0.2.2 wrote a Decimal as `str(Decimal)` (`"5E-9"`), the mirror
writes it plain (`"0.000000005"`), so each value the load holds as a Decimal is respelled plain in the golden, from
the golden's own text (`plain_numbers`); every other byte, a text that looks like a number included, is compared as
v0.2.2 wrote it. The `metadata-keys` case also pins every
other directive's metadata JSON; those with a table are compared with it.

The v0.2.2 install fixture (`corpora/workspaces/legacy/`, S0095): the folder a v0.2.2 install holds after its setup
wizard, made by v0.2.2's own seed code, with goldens from v0.2.2's code for each ledger root it holds. Opened in place
(the overlay load and the build of each root, as v0.4 opens a ledger), every posting and every directive with a
metadata column must equal them, and the install must be byte-identical afterwards. Seeded changes to the install's
ledger (an id, a hash input, a key renamed or dropped) must each be caught. The same goldens through Copy are
`tests/test_copy_v022_install.py` (macOS-only, as the copy's port).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
from collections.abc import Callable, Mapping
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, cast

import pytest

from .support import build_loaded, load_root, rows, write_ledger

pytestmark = pytest.mark.inv("INV-21")

REPO = Path(__file__).resolve().parents[3]
CORPUS = REPO / "corpora" / "ledgers" / "inv21"
GOLDENS: dict[str, Any] = json.loads((CORPUS / "goldens.json").read_text(encoding="utf-8"))
INSTALLS = REPO / "corpora" / "workspaces" / "legacy"
INSTALL_GOLDENS: dict[str, Any] = json.loads((INSTALLS / "goldens.json").read_text(encoding="utf-8"))["installs"]
# The directive types the metadata-keys case pins, the table and column that hold their metadata, and the order that
# matches the goldens' (file order). `commodities` is sorted by code and has rows for used, never declared codes (NULL
# metadata), so its declared rows are read in line order. A `close`'s metadata (its `reason`) is on its account's
# row since S0322 (the latest `close`; the case closes each account once).
DIRECTIVE_TABLES = {
    "Open": ("m_accounts", "metadata_json", "rowid"),
    "Commodity": ("m_commodities", "metadata_json", "json_extract(metadata_json, '$.lineno')"),
    "Close": ("m_accounts", "close_metadata_json", "rowid"),
}
# The install's ledgers hold these directive types too; each table's rows are in Beancount's entry order.
INSTALL_TABLES = DIRECTIVE_TABLES | {
    "Balance": ("m_balance_assertions", "metadata_json", "rowid"),
    "Pad": ("m_pad_directives", "metadata_json", "rowid"),
    "Custom": ("m_custom_directives", "metadata_json", "rowid"),
}
POSTINGS = (
    "SELECT transaction_id, transaction_content_hash, transaction_metadata_json, posting_metadata_json"
    " FROM postings ORDER BY posting_id"
)


def relative(text: str | None, root: str) -> str | None:
    """The goldens' normalization (inv21-goldens.md): `filename` relative to the case folder, with `/`."""
    if text is None:
        return None
    meta = json.loads(text)
    name = meta.get("filename")
    if isinstance(name, str) and name.startswith(root + os.sep):
        meta["filename"] = name[len(root) + 1 :].replace(os.sep, "/")
    return json.dumps(meta)


def build_case(name: str, tmp_path: Path) -> tuple[sqlite3.Connection, str, Places]:
    folder = tmp_path / name
    shutil.copytree(CORPUS / name, folder)
    loaded = load_root(folder / "main.beancount")
    assert loaded.errors == []
    return build_loaded(loaded, tmp_path / f"{name}.db"), str(folder), places(loaded.entries, str(folder))


def as_text(value: Any) -> Any:
    """A golden metadata JSON as its text: the install goldens hold it parsed (one key per line for the privacy scan;
    `scripts/oracle/gen_inv21_goldens.py` checks that `json.dumps` gives back the text)."""
    return value if value is None or isinstance(value, str) else json.dumps(value)


# ---- the comparison up to number spelling (S1024; owner, 2026-12-19: "Option 2") ---------------------------------
Places = dict[tuple[str, str], list[Any]]
"""The loaded entries by kind and place, the goldens' `type` and `at` (`file:line`, the file relative to the root)."""


def places(entries: list[Any], root: str) -> Places:
    out: Places = {}
    for e in entries:
        name, line = e.meta.get("filename"), e.meta.get("lineno")
        if isinstance(name, str) and name.startswith(root + os.sep):
            at = f"{name[len(root) + 1 :].replace(os.sep, '/')}:{line}"
            out.setdefault((type(e).__name__, at), []).append(e)
    return out


def at_place(index: Places | None, kind: str, at: str) -> Any:
    """The one loaded entry of `kind` at `at`; None when there is none or more than one (nothing is respelled then,
    so the golden is compared as v0.2.2 wrote it)."""
    found = [] if index is None else index.get((kind, at), [])
    return found[0] if len(found) == 1 else None


def plain(golden: object, loaded: object) -> object:
    """`golden` (parsed v0.2.2 JSON) with each value that `loaded` (the load's value at the same key and position)
    holds as a Decimal written plain, when the golden's text is exactly that Decimal's `str`: `"5E-9"` becomes
    `"0.000000005"`, its value and scale kept. A text the load holds as text stays as written, and so does every key,
    order and nesting: a key added, dropped or renamed, or another shape, still differs."""
    if isinstance(loaded, Decimal) and isinstance(golden, str):
        try:
            number = Decimal(golden)
        except InvalidOperation:
            return golden
        return format(number, "f") if str(number) == golden else golden
    if isinstance(golden, dict) and isinstance(loaded, Mapping):
        found = cast("Mapping[str, Any]", loaded)
        return {k: plain(v, found.get(k)) for k, v in cast("dict[str, Any]", golden).items()}
    if isinstance(golden, list) and isinstance(loaded, list | tuple):  # an Amount, a list; never a set (no order)
        items, values = cast("list[Any]", golden), cast("list[Any] | tuple[Any, ...]", loaded)
        return [plain(g, values[i]) if i < len(values) else g for i, g in enumerate(items)]
    return cast("object", golden)  # any other value, or a shape the load does not share: kept as v0.2.2 wrote it


def plain_numbers(text: str | None, meta: Mapping[str, Any] | None) -> str | None:
    """A golden metadata JSON with the numbers of `meta` (the loaded entry's or posting's metadata) written plain;
    the text itself when nothing changes."""
    if text is None or meta is None:
        return text
    parsed: object = json.loads(text)
    respelled = plain(parsed, meta)
    return text if respelled == parsed else json.dumps(respelled)


def golden_postings(golden: dict[str, Any], index: Places | None = None) -> list[tuple[Any, ...]]:
    """The goldens' posting rows; with `index` (the case's load) its numbers written plain (`plain_numbers`)."""
    out: list[tuple[Any, ...]] = []
    for t in golden["transactions"]:
        entry = at_place(index, "Transaction", t["at"])
        postings: list[Any] = [] if entry is None else list(entry.postings)
        meta = as_text(t["metadata_json"])
        if entry is not None:
            meta = plain_numbers(meta, entry.meta)
        for i, p in enumerate(t["posting_metadata_json"]):
            pmeta = as_text(p)
            if i < len(postings):
                posting: Any = postings[i]
                pmeta = plain_numbers(pmeta, posting.meta)
            out.append((t["transaction_id"], t["sha256"], meta, pmeta))
    return out


def golden_directive(d: dict[str, Any], index: Places) -> str | None:
    entry = at_place(index, d["type"], d["at"])
    text = as_text(d["metadata_json"])
    return text if entry is None else plain_numbers(text, entry.meta)


def mirror_postings(con: sqlite3.Connection, root: str) -> list[tuple[Any, ...]]:
    return [
        (tid, digest, relative(meta, root), relative(pmeta, root)) for tid, digest, meta, pmeta in rows(con, POSTINGS)
    ]


def first_difference(name: str, have: list[Any], want: list[Any]) -> list[str]:
    if have == want:
        return []
    first = next((i for i, (h, w) in enumerate(zip(have, want, strict=False)) if h != w), min(len(have), len(want)))
    return [f"{name}: row {first + 1}: {have[first : first + 1]} != {want[first : first + 1]}"]


def test_every_case_passes_its_goldens(tmp_path: Path) -> None:
    failures: list[str] = []
    postings = 0
    for name, golden in sorted(GOLDENS["cases"].items()):
        con, root, index = build_case(name, tmp_path)
        have = mirror_postings(con, root)
        postings += len(have)
        failures += first_difference(name, have, golden_postings(golden, index))
    assert failures == []
    assert len(GOLDENS["cases"]) == 12
    assert postings > 77  # 77 transactions, each with two or more postings


def test_the_directive_metadata_goldens(tmp_path: Path) -> None:
    golden = GOLDENS["cases"]["metadata-keys"]["directives"]
    assert {d["type"] for d in golden} == set(DIRECTIVE_TABLES)
    con, root, index = build_case("metadata-keys", tmp_path)
    for kind, (table, column, order) in DIRECTIVE_TABLES.items():
        want = [golden_directive(d, index) for d in golden if d["type"] == kind]
        sql = f"SELECT {column} FROM {table} WHERE {column} IS NOT NULL ORDER BY {order}"  # noqa: S608
        have = [relative(r[0], root) for r in rows(con, sql)]
        assert have == want, kind


def test_the_goldens_numbers_respelled_are_exactly_the_load_s_decimals(tmp_path: Path) -> None:
    """Not vacuous, and no wider than asked: across the 12 cases the respelling changes exactly the two
    `__tolerances__` of the 8-decimal BTC transactions in `source-account` (the only exponents v0.2.2 wrote there)."""
    changed: list[tuple[str, str, str]] = []
    for name, golden in sorted(GOLDENS["cases"].items()):
        _, _, index = build_case(name, tmp_path)
        for before, after in zip(golden_postings(golden), golden_postings(golden, index), strict=True):
            changed += [(name, b, a) for b, a in zip(before[2:], after[2:], strict=True) if b != a]
    pairs = {(n, json.loads(b)["__tolerances__"]["BTC"], json.loads(a)["__tolerances__"]["BTC"]) for n, b, a in changed}
    assert pairs == {("source-account", "5E-9", "0.000000005")}
    assert len({b for _, b, _ in changed}) == 2  # two transactions (each with its postings' rows)


# The comparison's must-not-pass side (EP-29): each mirror text below differs from v0.2.2's by more than the spelling
# of a number the ledger holds as a Decimal, so it must not equal the respelled golden.
GOLDEN_TOL = '{"filename": "main.beancount", "lineno": 7, "__tolerances__": {"BTC": "5E-9"}, "rate": "1E-8"}'
LOADED_TOL: dict[str, Any] = {
    "filename": "/x/main.beancount",
    "lineno": 7,
    "__tolerances__": {"BTC": Decimal("5E-9")},
    "rate": Decimal("1E-8"),
}


def test_a_number_the_ledger_holds_compares_by_value_and_scale() -> None:
    want = '{"filename": "main.beancount", "lineno": 7, "__tolerances__": {"BTC": "0.000000005"}, "rate": "0.00000001"}'
    assert plain_numbers(GOLDEN_TOL, LOADED_TOL) == want
    assert plain_numbers('{"a": ["1E+2", "USD"]}', {"a": (Decimal("1E+2"), "USD")}) == '{"a": ["100", "USD"]}'
    assert plain_numbers('{"a": "10.50"}', {"a": Decimal("10.50")}) == '{"a": "10.50"}'  # already plain: unchanged
    assert plain_numbers(None, LOADED_TOL) is None


@pytest.mark.parametrize(
    "mirror",
    [
        # another value
        '{"filename": "main.beancount", "lineno": 7, "__tolerances__": {"BTC": "0.000000006"}, "rate": "0.00000001"}',
        # the same value with another scale
        '{"filename": "main.beancount", "lineno": 7, "__tolerances__": {"BTC": "0.0000000050"}, "rate": "0.00000001"}',
        # v0.2.2's spelling (the mirror must write plain)
        '{"filename": "main.beancount", "lineno": 7, "__tolerances__": {"BTC": "5E-9"}, "rate": "1E-8"}',
        # a JSON number in place of the text
        '{"filename": "main.beancount", "lineno": 7, "__tolerances__": {"BTC": 0.000000005}, "rate": "0.00000001"}',
        # a key added
        '{"filename": "main.beancount", "lineno": 7, "__tolerances__": {"BTC": "0.000000005"}, "rate": "0.00000001",'
        ' "x": "1"}',
        # a key dropped
        '{"filename": "main.beancount", "lineno": 7, "__tolerances__": {"BTC": "0.000000005"}}',
        # a key renamed
        '{"filename": "main.beancount", "lineno": 7, "__tolerances__": {"BTC": "0.000000005"}, "Rate": "0.00000001"}',
        # another nesting
        '{"filename": "main.beancount", "lineno": 7, "__tolerances__": "0.000000005", "rate": "0.00000001"}',
        # another key order
        '{"filename": "main.beancount", "lineno": 7, "rate": "0.00000001", "__tolerances__": {"BTC": "0.000000005"}}',
    ],
)
def test_the_comparison_refuses_anything_but_the_spelling(mirror: str) -> None:
    assert mirror != plain_numbers(GOLDEN_TOL, LOADED_TOL)


def test_a_text_the_ledger_holds_is_compared_as_written() -> None:
    """A value the user wrote as text (`code: "5E-9"`) is a string in the load: never respelled, so a mirror that
    rewrote it as a number's plain text differs (Option 2: "a string the user wrote as `"5E-9"` still has to match
    byte for byte")."""
    golden = '{"code": "5E-9", "n": "7"}'
    assert plain_numbers(golden, {"code": "5E-9", "n": "7"}) == golden
    assert plain_numbers(golden, {"code": "5E-9", "n": "7"}) != '{"code": "0.000000005", "n": "7"}'
    # A golden text that is not exactly the Decimal's `str` is never respelled either.
    assert plain_numbers('{"a": "5e-9"}', {"a": Decimal("5E-9")}) == '{"a": "5e-9"}'
    assert plain_numbers('{"a": "x"}', {"a": Decimal("5E-9")}) == '{"a": "x"}'
    # A load with no entry at the golden's place respells nothing.
    assert at_place({}, "Transaction", "main.beancount:7") is None
    assert at_place({("Transaction", "m:7"): [1, 2]}, "Transaction", "m:7") is None


def test_the_respelled_golden_keeps_v022_s_value_not_the_load_s() -> None:
    """Verifier F-1 (S1024 round 1): the respelling takes the number from the golden's own text, so a load whose
    number drifted from what v0.2.2 wrote still fails INV-21 (respelled from the load, it would pass)."""
    golden = '{"__tolerances__": {"BTC": "5E-9"}}'
    drifted = {"__tolerances__": {"BTC": Decimal("5E-10")}}
    assert plain_numbers(golden, drifted) == '{"__tolerances__": {"BTC": "0.000000005"}}'


def v022_json(meta: Mapping[str, Any], root: str) -> str:
    """v0.2.2's metadata JSON for the plain values this test's ledger holds (a Decimal as `str(Decimal)`), with the
    goldens' one normalization (`filename` relative to the root)."""
    out = {k: str(v) if isinstance(v, Decimal) else v for k, v in meta.items()}
    out["filename"] = os.path.relpath(out["filename"], root).replace(os.sep, "/")
    return json.dumps(out)


def test_a_posting_s_and_a_directive_s_numbers_are_respelled_from_their_own_metadata(tmp_path: Path) -> None:
    """Verifier F-2 (S1024 round 1): a Decimal on a posting is respelled from that posting's metadata (the
    transaction holds no such key), and one on a directive from that directive's; goldens made as v0.2.2 writes them
    must then equal the mirror's rows, and are not equal before the respelling (not vacuous)."""
    folder = tmp_path / "case"
    text = (
        "2024-01-01 open Assets:A\n  limit: 0.00000001\n2024-01-01 open Assets:B\n"
        '2024-01-02 * "x"\n  Assets:A  1 USD\n    rate: 0.00000001\n  Assets:B  -1 USD\n'
    )
    loaded = load_root(write_ledger(folder, text))
    assert loaded.errors == []
    root = str(folder)
    index = places(loaded.entries, root)
    txn: Any = next(e for e in loaded.entries if type(e).__name__ == "Transaction")
    assert "rate" not in txn.meta  # only the posting holds it
    golden: dict[str, Any] = {
        "transactions": [
            {
                "at": f"main.beancount:{txn.meta['lineno']}",
                "transaction_id": None,
                "sha256": None,
                "metadata_json": v022_json(txn.meta, root),
                "posting_metadata_json": [v022_json(p.meta, root) for p in txn.postings],
            }
        ]
    }
    con = build_loaded(loaded, tmp_path / "case.db")
    have = [(m, p) for _, _, m, p in mirror_postings(con, root)]
    want = [(m, p) for _, _, m, p in golden_postings(golden, index)]
    assert have == want
    assert '"rate": "0.00000001"' in want[0][1]
    assert [(m, p) for _, _, m, p in golden_postings(golden)] != have  # v0.2.2's `1E-8` without the respelling
    opened: Any = next(e for e in loaded.entries if type(e).__name__ == "Open" and "limit" in e.meta)
    directive = {
        "type": "Open",
        "at": f"main.beancount:{opened.meta['lineno']}",
        "metadata_json": v022_json(opened.meta, root),
    }
    sql = "SELECT metadata_json FROM m_accounts WHERE name = 'Assets:A'"
    mirror = relative(rows(con, sql)[0][0], root)
    assert mirror == golden_directive(directive, index)
    assert '"limit": "0.00000001"' in (mirror or "")
    assert mirror != directive["metadata_json"]
    con.close()


# ---- the v0.2.2 install fixture (S0095) ----------------------------------------------------------------------------


def snapshot(folder: Path) -> dict[str, str]:
    """Every entry under `folder`: a file's SHA-256, a folder's marker."""
    return {
        p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else "dir"
        for p in sorted(folder.rglob("*"))
    }


def install_failures(install: Path, golden: dict[str, Any], out: Path) -> list[str]:
    """Each ledger root of `install`, opened in place (the overlay load, then the build into `out`), against its
    goldens: every posting's TransactionId, content hash and metadata JSON, and every directive's metadata JSON."""
    failures: list[str] = []
    root = str(install)
    for rel, want in sorted(golden["roots"].items()):
        loaded = load_root(install / rel)
        failures += [f"{rel}: load error {e}" for e in loaded.errors]
        con = build_loaded(loaded, out / (rel.replace("/", "_") + ".db"))
        index = places(loaded.entries, root)
        failures += first_difference(rel, mirror_postings(con, root), golden_postings(want, index))
        kinds = {d["type"] for d in want["directives"]}
        failures += [f"{rel}: no table holds the metadata of {k}" for k in sorted(kinds - set(INSTALL_TABLES))]
        for kind, (table, column, order) in INSTALL_TABLES.items():
            expected = [golden_directive(d, index) for d in want["directives"] if d["type"] == kind]
            sql = f"SELECT {column} FROM {table} WHERE {column} IS NOT NULL ORDER BY {order}"  # noqa: S608
            failures += first_difference(f"{rel} {kind}", [relative(r[0], root) for r in rows(con, sql)], expected)
        con.close()
    return failures


def copy_install(tmp_path: Path, name: str = "v022-fresh") -> Path:
    """The fixture copied to `tmp_path` as the install it is: the repository ignores every folder named `data`
    (INV-23), so the fixture stores the install's `data/` as `_data/` (`scripts/oracle/gen_v022_install.py`)."""
    install = tmp_path / name
    shutil.copytree(INSTALLS / name, install)
    (install / "_data").rename(install / "data")
    (tmp_path / "out").mkdir()
    return install


def test_a_v022_install_opened_in_place_passes_its_goldens_and_stays_untouched(tmp_path: Path) -> None:
    """@regression-guard (S0095): with the fixture present it holds on the base 6f374bab (the build has passed the
    goldens since S0050); it fails there without the fixture. It pins the build against a whole v0.2.2 install."""
    assert sorted(INSTALL_GOLDENS) == ["v022-fresh"]
    install = copy_install(tmp_path)
    before = snapshot(install)
    golden = INSTALL_GOLDENS["v022-fresh"]
    assert golden["configured_root"] in golden["roots"]
    assert install_failures(install, golden, tmp_path / "out") == []
    assert snapshot(install) == before, "opening a v0.2.2 install writes nothing there (INV-21 (b), INV-30)"
    assert (install / "data" / ".write.lock").read_bytes() == b"", "v0.2.2's empty lock file, left as it is"
    # Not vacuous: the roots hold transactions with v0.2.2's ids and keys, and directives with metadata.
    postings = sum(len(golden_postings(r)) for r in golden["roots"].values())
    assert postings == 46
    assert sum(len(r["directives"]) for r in golden["roots"].values()) == 50


JAN = "data/ledgers/fake-multi/2026/jan.beancount"
FIRST_ID = '  id: "019fa1ed-2026-7001-8000-000000000001"\n'
FIRST_SOURCE = (
    FIRST_ID
    + '  content_hash: "11cc11cc11cc11cc11cc11cc11cc11cc11cc11cc11cc11cc11cc11cc11cc11cc"\n'
    + ('  source_account: "Assets:Bank:Checking"\n')
)
# Seeded changes to the install's ledger (EP-29): each changes what INV-21 keeps (the id, a hash input, a key), so the
# goldens must catch it. Each is (file, old text, new text), the old text found exactly once.
SEEDS: dict[str, tuple[str, str, str]] = {
    "an id changed": (JAN, FIRST_ID, FIRST_ID.replace("0001", "0009")),
    "the hash input's source account": (JAN, FIRST_SOURCE, FIRST_SOURCE.replace("Checking", "Savings")),
    "the hash input's amount": (
        JAN,
        "  Assets:Bank:Checking   5000.00 USD\n  Income:Salary         -5000.00 USD\n",
        "  Assets:Bank:Checking   5000.01 USD\n  Income:Salary         -5000.01 USD\n",
    ),
    "a key renamed": (JAN, FIRST_SOURCE, FIRST_SOURCE.replace("source_account", "source-account")),
    "a key dropped": (JAN, '  content_hash: "11cc11cc11cc11cc11cc11cc11cc11cc11cc11cc11cc11cc11cc11cc11cc11cc"\n', ""),
    "a key added": (JAN, FIRST_ID, FIRST_ID + '  stmt_ref: "x"\n'),
    "a key added on an open": (
        "data/ledgers/one.beancount",
        "1970-01-01 open Assets:Cash                EUR\n",
        '1970-01-01 open Assets:Cash                EUR\n  account_number: "1"\n',
    ),
}


def test_every_seed_is_run() -> None:
    # The parametrize list is a literal (an INV-21 enforcement file may not build it: scripts/check_invariants.py).
    marks: list[pytest.Mark] = vars(test_each_seeded_change_to_the_install_is_caught)["pytestmark"]
    assert [sorted(m.args[1]) for m in marks if m.name == "parametrize"] == [sorted(SEEDS)]


def seeded(path: Path, old: str, new: str) -> Callable[[], None]:
    def apply() -> None:
        text = path.read_text(encoding="utf-8")
        assert text.count(old) == 1, old
        path.write_text(text.replace(old, new), encoding="utf-8")

    return apply


@pytest.mark.parametrize(
    "seed",
    [
        "a key added",
        "a key added on an open",
        "a key dropped",
        "a key renamed",
        "an id changed",
        "the hash input's amount",
        "the hash input's source account",
    ],
)
def test_each_seeded_change_to_the_install_is_caught(tmp_path: Path, seed: str) -> None:
    """The must-not-pass side of the test above (EP-29)."""
    rel, old, new = SEEDS[seed]
    install = copy_install(tmp_path)
    seeded(install / rel, old, new)()
    assert install_failures(install, INSTALL_GOLDENS["v022-fresh"], tmp_path / "out") != []
