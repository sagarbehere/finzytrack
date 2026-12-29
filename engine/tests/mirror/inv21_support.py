"""Helpers other test modules use, moved out of `tests.mirror.test_inv21` (S1063): a test module never imports another
(`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, cast

from .support import rows

REPO = Path(__file__).resolve().parents[3]


CORPUS = REPO / "corpora" / "ledgers" / "inv21"


INSTALLS = REPO / "corpora" / "workspaces" / "legacy"


INSTALL_GOLDENS: dict[str, Any] = json.loads((INSTALLS / "goldens.json").read_text(encoding="utf-8"))["installs"]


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


def as_text(value: Any) -> Any:
    """A golden metadata JSON as its text: the install goldens hold it parsed (one key per line for the privacy scan;
    `scripts/oracle/gen_inv21_goldens.py` checks that `json.dumps` gives back the text)."""
    return value if value is None or isinstance(value, str) else json.dumps(value)


# ---- the comparison up to number spelling (S1024; owner, 2026-12-19: "Option 2") ---------------------------------
Places = dict[tuple[str, str], list[Any]]
"""The loaded entries by kind and place, the goldens' `type` and `at` (`file:line`, the file relative to the root)."""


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


def mirror_postings(con: sqlite3.Connection, root: str) -> list[tuple[Any, ...]]:
    return [
        (tid, digest, relative(meta, root), relative(pmeta, root)) for tid, digest, meta, pmeta in rows(con, POSTINGS)
    ]


def first_difference(name: str, have: list[Any], want: list[Any]) -> list[str]:
    if have == want:
        return []
    first = next((i for i, (h, w) in enumerate(zip(have, want, strict=False)) if h != w), min(len(have), len(want)))
    return [f"{name}: row {first + 1}: {have[first : first + 1]} != {want[first : first + 1]}"]


def snapshot(folder: Path) -> dict[str, str]:
    """Every entry under `folder`: a file's SHA-256, a folder's marker."""
    return {
        p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else "dir"
        for p in sorted(folder.rglob("*"))
    }


def copy_install(tmp_path: Path, name: str = "v022-fresh") -> Path:
    """The fixture copied to `tmp_path` as the install it is: the repository ignores every folder named `data`
    (INV-23), so the fixture stores the install's `data/` as `_data/` (`scripts/oracle/gen_v022_install.py`)."""
    install = tmp_path / name
    shutil.copytree(INSTALLS / name, install)
    (install / "_data").rename(install / "data")
    (tmp_path / "out").mkdir()
    return install
