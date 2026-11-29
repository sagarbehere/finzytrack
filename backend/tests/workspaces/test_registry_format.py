"""The registry's format, `workspaces.json` in the app-local-data folder (ADR-0017, ADR-0019, EP-14, INV-17; S0182,
BL-0337). Pure: bytes in, bytes out.

Written from the ADRs and the row: the registry is the machine-local list of workspaces, each with its registry key
(never its lineage id, ADR-0017: "confusing them is the costly mistake"), its folder deduplicated by canonical root
(`path_key`, engine-jobs §6.2), its lineage id, the external ledger's absolute path (only here, never in the folder),
and "last opened". A newer file is told apart before anything else is validated, read only when its `min_reader`
allows, and never written by this app (INV-17). A damaged file is refused with a reason (ADR-0019:
`APP_CONFIG_INVALID`). The golden fixtures in `corpora/app/registry/` are read by every reader of this format (EP-14).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from app.workspaces.access import WorkspaceKey
from app.workspaces.format.manifest import LineageId
from app.workspaces.format.registry import (
    FORMAT,
    MAX_REGISTRY_BYTES,
    REGISTRY_FILE,
    Place,
    Registry,
    RegistryInvalid,
    RegistryNewer,
    Row,
    empty_registry,
    encode_registry,
    find,
    forget,
    read_registry,
    recent,
    record_opened,
)

pytestmark = pytest.mark.cap("CAP-WS-REGISTRY")

FIXTURES = Path(__file__).resolve().parents[3] / "corpora" / "app" / "registry"
LINEAGE = LineageId("0192f3a4-5b6c-7d8e-9f00-a1b2c3d4e5f6")
AT = datetime(2026, 11, 29, 10, 0, tzinfo=UTC)
K1, K2, K3 = WorkspaceKey("000000000000000a"), WorkspaceKey("000000000000000b"), WorkspaceKey("ffffffffffffffff")


def row(key: str = K1, folder: str = "/srv/books/a", **fields: object) -> dict[str, object]:
    out: dict[str, object] = {
        "key": key,
        "folder": folder,
        "folder_key": folder.lower(),
        "lineage_id": LINEAGE,
        "ledger": None,
        "last_opened": "2026-11-28T09:30:00+00:00",
        "pinned": False,
        "name": None,
    }
    out.update(fields)
    return {k: v for k, v in out.items() if v != "<omit>"}


def file(*rows: dict[str, object], **top: object) -> bytes:
    doc: dict[str, object] = {"format": 1, "min_reader": 1, "workspaces": list(rows)}
    doc.update(top)
    return json.dumps({k: v for k, v in doc.items() if v != "<omit>"}).encode()


def place(folder: str = "/srv/books/a", lineage: str = LINEAGE, ledger: str | None = None) -> Place:
    return Place(folder=folder, folder_key=folder.lower(), lineage_id=LineageId(lineage), ledger=ledger)


# ---- golden fixtures ---------------------------------------------------------------------------------------------


def test_this_app_reads_and_writes_format_1_in_workspaces_json() -> None:
    assert FORMAT == 1
    assert REGISTRY_FILE == "workspaces.json"
    assert Registry(1, 1, ()) == empty_registry()
    assert empty_registry().writable


def test_a_v1_registry() -> None:
    reg = read_registry((FIXTURES / "v1.json").read_bytes())
    assert isinstance(reg, Registry)
    assert reg.writable
    assert reg.rows == (
        Row(
            key=K1,
            folder="/srv/books/household",
            folder_key="/srv/books/household",
            lineage_id=LINEAGE,
            ledger=None,
            last_opened=datetime(2026, 11, 28, 9, 30, tzinfo=UTC),
            pinned=True,
            name="Household",
        ),
        Row(
            key=K2,
            folder="/srv/books/Shop Books",
            folder_key="/srv/books/shop books",
            lineage_id=LineageId("0192f3a4-5b6c-7d8e-9f00-000000000002"),
            ledger="/srv/ledgers/shop/main.beancount",
            last_opened=datetime(2026, 11, 29, 18, 5, tzinfo=timezone(timedelta(hours=5, minutes=30))),
            pinned=False,
            name=None,
        ),
    )


@pytest.mark.inv("INV-17")
def test_a_newer_registry_this_app_may_read_is_read_and_not_writable() -> None:
    reg = read_registry((FIXTURES / "v2-readable.json").read_bytes())
    assert isinstance(reg, Registry)
    assert (reg.format, reg.min_reader) == (2, 1)
    assert [r.key for r in reg.rows] == [K1]
    assert not reg.writable
    with pytest.raises(ValueError, match="own format"):
        encode_registry(reg)


@pytest.mark.inv("INV-17")
def test_a_newer_registry_this_app_may_not_read_is_told_apart_before_validation() -> None:
    assert read_registry((FIXTURES / "v3-newer.json").read_bytes()) == RegistryNewer(3, 3)
    # Everything else may be anything: a newer app may change every other field.
    assert read_registry(b'{"format": 9, "min_reader": 2, "workspaces": "x"}') == RegistryNewer(9, 2)


def test_round_trip() -> None:
    reg = read_registry((FIXTURES / "v1.json").read_bytes())
    assert isinstance(reg, Registry)
    data = encode_registry(reg)
    assert read_registry(data) == reg
    assert data.endswith(b"}\n")
    assert len(data) <= MAX_REGISTRY_BYTES


# ---- a damaged file ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("data", "field", "reason"),
    [
        (b"\xff\xfe{}", None, "not-utf8"),
        (b"", None, "not-json"),  # a file a non-atomic writer left empty
        (b'{"format": 1, "min_reader": 1, "workspaces": [', None, "not-json"),  # torn
        (b'{"format": 1, "format": 1, "min_reader": 1, "workspaces": []}', None, "duplicate-key"),
        (b'{"format": 1, "min_reader": 1, "workspaces": [], "x": NaN}', None, "not-json"),
        (b"[]", None, "not-an-object"),
        (b'{"format": true, "min_reader": 1, "workspaces": []}', "format", "invalid"),
        (b'{"format": 0, "min_reader": 1, "workspaces": []}', "format", "invalid"),
        (b'{"format": 1, "min_reader": 2, "workspaces": []}', "min_reader", "invalid"),
        (b'{"format": 1, "workspaces": []}', "min_reader", "invalid"),
        (b'{"format": 1, "min_reader": 1}', "workspaces", "invalid"),
        (b'{"format": 1, "min_reader": 1, "workspaces": {}}', "workspaces", "invalid"),
    ],
)
def test_a_damaged_file_is_refused_with_its_reason(data: bytes, field: str | None, reason: str) -> None:
    assert read_registry(data) == RegistryInvalid(field, reason)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "bad",
    [
        {"key": "000000000000000A"},  # keys are lower case: one key, one spelling, on every file system
        {"key": "0192f3a4-5b6c-7d8e-9f00-a1b2c3d4e5f6"},  # a lineage id is not a registry key (ADR-0017)
        {"key": "../../etc"},
        {"folder": "relative/folder"},
        {"folder": ""},
        {"folder": "/srv/a\x00b"},
        {"folder_key": ""},
        {"folder_key": "<omit>"},
        {"lineage_id": "0192F3A4-5B6C-7D8E-9F00-A1B2C3D4E5F6"},
        {"ledger": "main.beancount"},
        {"last_opened": "2026-11-28T09:30:00"},  # no offset: not an instant
        {"last_opened": "yesterday"},
        {"last_opened": "<omit>"},
        {"pinned": "yes"},
        {"name": 5},
        {"surprise": "an unknown field: read, never written"},
    ],
)
def test_a_bad_row_is_refused_as_invalid_workspaces(bad: dict[str, Any]) -> None:
    got = read_registry(file(row(**bad)))
    if "surprise" in bad:  # read, so its keys resolve, but never written: a rewrite would drop it (RT-F1)
        assert isinstance(got, Registry)
        assert got.unknown_fields
        assert not got.writable
    else:
        assert got == RegistryInvalid("workspaces", "invalid")


def test_two_rows_with_one_key_or_one_folder_are_refused() -> None:
    assert read_registry(file(row(K1, "/srv/a"), row(K1, "/srv/b"))) == RegistryInvalid(
        "workspaces", "duplicate-workspace"
    )
    # one folder is one workspace per machine (ADR-0017), whatever its spelling: the path key decides
    assert read_registry(file(row(K1, "/srv/a"), row(K2, "/srv/A"))) == RegistryInvalid(
        "workspaces", "duplicate-workspace"
    )


def test_a_file_over_the_limit_is_refused_as_too_large() -> None:
    assert read_registry(b" " * (MAX_REGISTRY_BYTES + 1)) == RegistryInvalid(None, "too-large")


# ---- writing: only this app's own format (INV-17) ----------------------------------------------------------------


@pytest.mark.inv("INV-17")
@pytest.mark.parametrize(("fmt", "min_reader"), [(2, 1), (2, 2), (1, 0), (0, 0)])
def test_only_this_apps_own_format_is_encoded(fmt: int, min_reader: int) -> None:
    with pytest.raises(ValueError, match="own format"):
        encode_registry(Registry(fmt, min_reader, ()))


def test_a_bad_row_never_reaches_bytes() -> None:
    bad = Row(K1, "relative", "relative", LINEAGE, None, AT)
    with pytest.raises(ValueError):  # noqa: PT011 (the schema's own error)
        encode_registry(Registry(1, 1, (bad,)))


# ---- the pure operations -----------------------------------------------------------------------------------------


def test_an_open_of_a_new_folder_adds_a_row_with_the_new_key() -> None:
    reg, key = record_opened(empty_registry(), place("/srv/books/a"), AT, K1)
    assert key == K1
    assert reg.rows == (Row(K1, "/srv/books/a", "/srv/books/a", LINEAGE, None, AT),)
    reg2, key2 = record_opened(reg, place("/srv/books/b", ledger="/srv/l/main.beancount"), AT, K2)
    assert key2 == K2
    assert [r.key for r in reg2.rows] == [K1, K2]
    assert find(reg2, K2) == Row(K2, "/srv/books/b", "/srv/books/b", LINEAGE, "/srv/l/main.beancount", AT)
    assert find(reg2, K3) is None


def test_an_open_of_a_known_folder_keeps_its_key_and_updates_the_rest() -> None:
    first = Row(K1, "/srv/books/a", "/srv/books/a", LINEAGE, None, AT, pinned=True, name="Mine")
    later = AT + timedelta(days=1)
    other = "0192f3a4-5b6c-7d8e-9f00-000000000009"
    reg, key = record_opened(Registry(1, 1, (first,)), place("/srv/books/A", lineage=other), later, K2)
    assert key == K1  # deduplicated by the folder's path key; the new key is not used
    assert reg.rows == (Row(K1, "/srv/books/A", "/srv/books/a", LineageId(other), None, later, True, "Mine"),)


def test_the_new_key_must_be_new() -> None:
    reg, _ = record_opened(empty_registry(), place("/srv/books/a"), AT, K1)
    with pytest.raises(ValueError, match="already"):
        record_opened(reg, place("/srv/books/b"), AT, K1)


def test_last_opened_must_be_an_instant() -> None:
    with pytest.raises(ValueError, match="instant"):
        record_opened(empty_registry(), place(), datetime(2026, 11, 29, 10, 0), K1)  # noqa: DTZ001 (the case under test)


def test_forget_removes_only_that_row() -> None:
    reg, _ = record_opened(empty_registry(), place("/srv/books/a"), AT, K1)
    reg, _ = record_opened(reg, place("/srv/books/b"), AT, K2)
    assert [r.key for r in forget(reg, K1).rows] == [K2]
    assert forget(reg, K3) == reg


def test_recent_orders_by_last_opened_newest_first() -> None:
    reg, _ = record_opened(empty_registry(), place("/srv/a"), AT, K1)
    reg, _ = record_opened(reg, place("/srv/b"), AT + timedelta(hours=2), K2)
    reg, _ = record_opened(reg, place("/srv/c"), AT + timedelta(hours=1), K3)
    assert [r.key for r in recent(reg)] == [K2, K3, K1]


@pytest.mark.inv("INV-17")
def test_RT_F1_a_format_1_file_with_an_unknown_field_is_read_and_never_written() -> None:
    """S0182 round 1, red team RT-F1: a format-1 file holding a field format 1 does not have, at the top level or in
    a row, resolves its keys but is not writable, so no rewrite drops the field."""
    for data in (file(row(), settings={"keep": "me"}), file(row(colour="red"))):
        got = read_registry(data)
        assert isinstance(got, Registry)
        assert [r.key for r in got.rows] == [K1]
        assert got.unknown_fields
        assert not got.writable
        with pytest.raises(ValueError, match="own format"):
            encode_registry(got)
    known = read_registry(file(row()))
    assert isinstance(known, Registry)
    assert known.writable
