"""Helpers for the mirror tests: load a synthetic ledger with the overlay load, build its mirror into a temp folder
and read it back with plain `sqlite3`, as an outside tool would (INV-23: synthetic data only; INV-24: temp dirs)."""

from __future__ import annotations

import json
import sqlite3
from datetime import date
from pathlib import Path
from typing import Any

from ledger_engine.kernel import values
from ledger_engine.ledger import beancount_port as port
from ledger_engine.ledger.overlay import Loaded, load
from ledger_engine.ledger.policy import DESKTOP
from ledger_engine.mirror.build import BuildFailed, Built, Stamp, build

TODAY = date(2026, 10, 28)
STAMP = Stamp(
    ledger_version="7:5f3a",
    fingerprint='{"root": "main.beancount"}',
    built_at="2026-10-28T09:30:00+05:30",
    engine_build="test build",
    published_by="rebuild",
)


def write_ledger(folder: Path, text: str, files: dict[str, str] | None = None) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    root = folder / "main.beancount"
    root.write_text(text, encoding="utf-8")
    for name, body in (files or {}).items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(body, encoding="utf-8")
    return root


def load_root(root: Path) -> Loaded:
    result = load(str(root), {}, DESKTOP)
    assert isinstance(result, Loaded), result
    return result


def build_loaded(loaded: Loaded, out: Path, today: date = TODAY) -> sqlite3.Connection:
    result = build(loaded, str(out), today, STAMP)
    assert isinstance(result, Built), result
    return sqlite3.connect(f"file:{out}?mode=ro", uri=True)


def build_text(
    tmp_path: Path, text: str, today: date = TODAY, files: dict[str, str] | None = None
) -> sqlite3.Connection:
    """The mirror of a ledger written as `text` (and `files` beside it), as of `today`."""
    loaded = load_root(write_ledger(tmp_path / "ledger", text, files))
    return build_loaded(loaded, tmp_path / "mirror.db", today)


def try_build(tmp_path: Path, text: str, today: date = TODAY) -> Built | BuildFailed:
    loaded = load_root(write_ledger(tmp_path / "ledger", text))
    return build(loaded, str(tmp_path / "mirror.db"), today, STAMP)


def rows(con: sqlite3.Connection, sql: str, *params: Any) -> list[tuple[Any, ...]]:
    return [tuple(r) for r in con.execute(sql, params).fetchall()]


def one(con: sqlite3.Connection, sql: str, *params: Any) -> tuple[Any, ...]:
    found = rows(con, sql, *params)
    assert len(found) == 1, found
    return found[0]


def errors_before(errors: list[port.BeancountError]) -> list[tuple[Any, ...]]:
    """`r_ledger_errors`' rows (`id, source_file, line_number, message, entry_json, error_type`) as the mirror wrote
    them before S1022 (`rows.error_rows` at f50f4a64): one row per error, its entry serialised into it. The oracle of
    the view's rows and of the error keys' digests (S1022)."""
    out: list[tuple[Any, ...]] = []
    for n, error in enumerate(errors, start=1):
        source = error.source
        filename = None if not source else source.get("filename")
        lineno = None if not source else source.get("lineno")
        entry = error.entry
        out.append(
            (
                n,
                None if filename is None else str(filename),
                None if lineno is None else int(lineno),
                str(error.message),
                None if entry is None else json.dumps(values.json_value(entry)),
                type(error).__name__,
            )
        )
    return out
