"""The AI app keys' store: `agent_keys.json` in the app folder (S0323, BL-0518 K1a).

Spec: `design/specs/verticals/S-K-ai-app-keys.md` §3 ("The key", "Created", "Stored", "Fails closed", "Check", "Name",
"Revoke, level and limit changes"), the owner's picks of 2026-12-13 ("As recommended for Q1 to Q5": two levels, 60 an
hour by default), INV-22 (a safety check fails closed: whatever is not exactly our list admits no key), INV-17 (a newer
format is never rewritten), INV-10 (at most 50 keys and 64 KiB), INV-23 (the key is never kept). Each refusal sits
beside the case that must pass (EP-29).
"""

from __future__ import annotations

import errno
import json
import os
import sys
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast, override

import pytest

from app.domain.dates import civil_date
from app.platform.adapters.app_files import ReplaceFailedError, replace_app_file
from app.platform.adapters.app_folder import AppFolder
from app.platform.agent_keys import (
    KEY_PATTERN,
    KEYS_FILE,
    MAX_BYTES,
    MAX_KEYS,
    PER_HOUR_DEFAULT,
    AgentKeys,
    Blocked,
    Created,
    KeyEntry,
    KeysDamaged,
    KeysNewer,
    KeysShared,
    KeysUnreadable,
    Made,
    NotSaved,
    Refused,
    decode_keys,
    encode_keys,
    key_hash,
    parse_key,
    read_keys,
)
from app.platform.clock import FrozenClock

pytestmark = [pytest.mark.cap("CAP-MCP-KEYS"), pytest.mark.inv("INV-22")]

CLOCK = FrozenClock(datetime(2026, 12, 13, 10, 0, tzinfo=UTC))
HASH = "a" * 64


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    path = tmp_path / "local"
    path.mkdir()
    return path


def store(folder: Path, replace: Callable[[AppFolder, str, bytes], None] = replace_app_file) -> AgentKeys:
    return AgentKeys.load(AppFolder.of(folder), CLOCK, replace)


def created(outcome: object) -> Created:
    assert isinstance(outcome, Created), outcome
    return outcome


def row(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": "AAAAAAAAAAA",
        "name": "Tallyfox",
        "may": "change",
        "per_hour": 60,
        "created_at": "2026-12-13T10:00:00+00:00",
        "last_used_on": None,
        "last_seen_as": None,
        "revoked_at": None,
        "hash": HASH,
    }
    base.update(over)
    return base


def file_of(*rows: dict[str, Any], **top: Any) -> bytes:
    return json.dumps({"format": 1, "keys": list(rows), **top}).encode()


def replace_fails(replaced: bool, calls: list[bytes] | None = None) -> Callable[[AppFolder, str, bytes], None]:
    def replace(app: AppFolder, name: str, data: bytes) -> None:
        if calls is not None:
            calls.append(data)
        if replaced:
            replace_app_file(app, name, data)
        raise ReplaceFailedError(errno.EIO, replaced=replaced)

    return replace


# --- the key and its fingerprint ---


def test_a_created_key_has_the_designs_form_and_the_file_keeps_only_its_fingerprint(folder: Path) -> None:
    keys = store(folder)
    made = created(keys.create("Tallyfox", "read"))
    assert KEY_PATTERN.fullmatch(made.key)
    parsed = parse_key(made.key)
    assert parsed is not None
    key_id, secret = parsed
    assert made.entry.id == key_id
    assert made.entry.hash == key_hash(key_id, secret)
    text = (folder / KEYS_FILE).read_text()
    assert secret not in text
    assert made.key not in text
    assert made.entry.per_hour == PER_HOUR_DEFAULT == 60
    assert made.entry.created_at == CLOCK.at.isoformat()
    assert (made.entry.last_used_on, made.entry.last_seen_as, made.entry.revoked_at) == (None, None, None)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX mode bits")
def test_the_file_is_the_users_alone(folder: Path) -> None:
    created(store(folder).create("Tallyfox", "read"))
    assert (folder / KEYS_FILE).stat().st_mode & 0o777 == 0o600


def test_the_fingerprint_is_sha256_of_the_labelled_id_and_secret() -> None:
    import hashlib

    assert key_hash("AAAAAAAAAAA", "s" * 43) == hashlib.sha256(b"ftk-1\0AAAAAAAAAAA\0" + b"s" * 43).hexdigest()


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("ftk_" + "A" * 11 + "_" + "B" * 42, id="a short secret"),
        pytest.param("ftk_" + "A" * 11 + "_" + "B" * 44, id="a long secret"),
        pytest.param("ftk_" + "A" * 10 + "_" + "B" * 43, id="a short id"),
        pytest.param("ftx_" + "A" * 11 + "_" + "B" * 43, id="another prefix"),
        pytest.param("ftk_" + "A" * 11 + "_" + "B" * 42 + "=", id="padding"),
        pytest.param("ftk_" + "A" * 11 + "_" + "B" * 43 + "\n", id="a line break after"),
        pytest.param(" ftk_" + "A" * 11 + "_" + "B" * 43, id="a space before"),
        pytest.param("ftk_" + "A" * 11 + "_" + "B" * 42 + "é", id="not ASCII"),
        pytest.param("", id="empty"),
    ],
)
def test_anything_but_the_keys_form_is_no_key(text: str) -> None:
    assert parse_key(text) is None


def test_a_key_with_underscores_and_dashes_is_read_whole() -> None:
    assert parse_key("ftk_A_-A_-A_-A__" + "_-" * 21 + "B") == ("A_-A_-A_-A_", "_-" * 21 + "B")


# --- the check (wired into the gate by K1b) ---


def test_the_check_admits_the_key_and_refuses_a_wrong_secret_an_unknown_id_and_a_malformed_key(folder: Path) -> None:
    keys = store(folder)
    made = created(keys.create("Tallyfox", "change"))
    assert keys.check(made.key) == made.entry
    key_id, secret = parse_key(made.key) or ("", "")
    other = "A" if secret[0] != "A" else "B"
    assert keys.check(f"ftk_{key_id}_{other}{secret[1:]}") is None
    assert keys.check(f"ftk_{'Z' * 11 if key_id != 'Z' * 11 else 'Y' * 11}_{secret}") is None
    assert keys.check(made.key + "x") is None


def test_the_check_reads_the_list_at_the_start(folder: Path) -> None:
    made = created(store(folder).create("Tallyfox", "read"))
    assert store(folder).check(made.key) == made.entry


def test_a_revoked_key_is_refused_at_once_and_forgets_its_fingerprint(folder: Path) -> None:
    keys = store(folder)
    made = created(keys.create("Tallyfox", "change"))
    outcome = keys.revoke(made.entry.id)
    assert isinstance(outcome, Made)
    assert outcome.entry is not None
    assert outcome.entry.revoked_at == CLOCK.at.isoformat()
    assert outcome.entry.hash is None
    assert keys.check(made.key) is None
    assert store(folder).check(made.key) is None  # and after a restart
    assert made.entry.hash is not None
    assert made.entry.hash not in (folder / KEYS_FILE).read_text()


# --- fails closed: the three cases ---


def test_no_file_is_the_empty_list_and_reading_writes_nothing(folder: Path) -> None:
    keys = store(folder)
    assert keys.state() == ()
    assert not (folder / KEYS_FILE).exists()


def test_a_list_of_ours_is_read(folder: Path) -> None:
    (folder / KEYS_FILE).write_bytes(file_of(row(), row(id="BBBBBBBBBBB", name="Other", revoked_at="x", hash=None)))
    state = store(folder).state()
    assert isinstance(state, tuple)
    assert [e.name for e in state] == ["Tallyfox", "Other"]


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(b"", id="empty"),
        pytest.param(b"{not json", id="not JSON"),
        pytest.param(b"\xef\xbb\xbf" + file_of(row()), id="a byte order mark"),
        pytest.param(b"\xff\xfe", id="not UTF-8"),
        pytest.param(b"[1]", id="a list"),
        pytest.param(json.dumps({"keys": []}).encode(), id="no format"),
        pytest.param(json.dumps({"format": "1", "keys": []}).encode(), id="a text format"),
        pytest.param(json.dumps({"format": 1.0, "keys": []}).encode(), id="a float format"),
        pytest.param(json.dumps({"format": True, "keys": []}).encode(), id="a boolean format"),
        pytest.param(json.dumps({"format": 0, "keys": []}).encode(), id="format 0"),
        pytest.param(json.dumps({"format": 1}).encode(), id="no keys"),
        pytest.param(file_of(other=1), id="another top field"),
        pytest.param(json.dumps({"format": 1, "keys": {}}).encode(), id="keys not a list"),
        pytest.param(file_of(1), id="an entry not an object"),  # type: ignore[arg-type]
        pytest.param(file_of({**row(), "extra": 1}), id="an extra field"),
        pytest.param(file_of({k: v for k, v in row().items() if k != "last_seen_as"}), id="a missing field"),
        pytest.param(file_of(row(id="A" * 10)), id="a short id"),
        pytest.param(file_of(row(id="A" * 10 + "!")), id="an id not base64url"),
        pytest.param(file_of(row(name="")), id="an empty name"),
        pytest.param(file_of(row(name="x" * 41)), id="a long name"),
        pytest.param(file_of(row(name=" Tallyfox")), id="a name with a space before"),
        pytest.param(file_of(row(name="Tally\nfox")), id="a name with a line break"),
        pytest.param(file_of(row(name=1)), id="a name not text"),
        pytest.param(file_of(row(may="propose")), id="a third level"),
        pytest.param(file_of(row(may="apply")), id="the old apply level"),
        pytest.param(file_of(row(per_hour=0)), id="a limit of 0"),
        pytest.param(file_of(row(per_hour=1001)), id="a limit over 1000"),
        pytest.param(file_of(row(per_hour=60.0)), id="a float limit"),
        pytest.param(file_of(row(per_hour=True)), id="a boolean limit"),
        pytest.param(file_of(row(created_at=None)), id="no creation time"),
        pytest.param(file_of(row(created_at="x" * 41)), id="a long creation time"),
        pytest.param(file_of(row(last_seen_as="x" * 101)), id="a long last seen as"),
        pytest.param(file_of(row(last_seen_as="Tallyföx")), id="a last seen as not ASCII"),
        pytest.param(file_of(row(hash=None)), id="an active key without its fingerprint"),
        pytest.param(file_of(row(hash="A" * 64)), id="an upper-case fingerprint"),
        pytest.param(file_of(row(hash="a" * 63)), id="a short fingerprint"),
        pytest.param(file_of(row(revoked_at="2026-12-13", hash=HASH)), id="a revoked key with its fingerprint"),
        pytest.param(file_of(row(), row(name="Other")), id="a doubled id"),
        pytest.param(file_of(row(), row(id="BBBBBBBBBBB", name="TALLYFOX")), id="a doubled name, case ignored"),
        pytest.param(file_of(*[row(id=f"{i:011d}", name=f"App {i}") for i in range(MAX_KEYS + 1)]), id="51 keys"),
        pytest.param(file_of(row(), padding="x" * MAX_BYTES), id="larger than 64 KiB"),
    ],
)
def test_whatever_is_not_exactly_format_1_is_damaged_admits_no_key_and_refuses_every_change(
    folder: Path, data: bytes
) -> None:
    (folder / KEYS_FILE).write_bytes(data)
    keys = store(folder)
    assert isinstance(keys.state(), KeysDamaged)
    assert keys.check("ftk_AAAAAAAAAAA_" + "B" * 43) is None
    assert keys.create("New", "read") == Refused("damaged")
    assert keys.change("AAAAAAAAAAA", name="New") == Refused("damaged")
    assert keys.revoke("AAAAAAAAAAA") == Refused("damaged")
    assert keys.remove("AAAAAAAAAAA") == Refused("damaged")
    assert (folder / KEYS_FILE).read_bytes() == data  # never rewritten


def test_fifty_keys_of_ours_are_read(folder: Path) -> None:
    (folder / KEYS_FILE).write_bytes(file_of(*[row(id=f"{i:011d}", name=f"App {i}") for i in range(MAX_KEYS)]))
    state = store(folder).state()
    assert isinstance(state, tuple)
    assert len(state) == MAX_KEYS


def test_a_newer_format_is_never_rewritten(folder: Path) -> None:
    data = json.dumps({"format": 2, "keys": [], "more": 1}).encode()
    (folder / KEYS_FILE).write_bytes(data)
    keys = store(folder)
    assert keys.state() == KeysNewer(2)
    assert keys.create("New", "read") == Refused("newer")
    assert (folder / KEYS_FILE).read_bytes() == data


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX links")
def test_a_link_at_the_name_is_damaged_and_never_followed(folder: Path, tmp_path: Path) -> None:
    target = tmp_path / "elsewhere.json"
    target.write_bytes(file_of(row()))
    (folder / KEYS_FILE).symlink_to(target)
    keys = store(folder)
    assert isinstance(keys.state(), KeysDamaged)
    assert keys.create("New", "read") == Refused("damaged")
    assert target.read_bytes() == file_of(row())


def test_a_folder_at_the_name_is_damaged(folder: Path) -> None:
    (folder / KEYS_FILE).mkdir()
    assert isinstance(store(folder).state(), KeysDamaged)


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0, reason="POSIX mode bits")
def test_a_file_the_system_will_not_read_is_unreadable_and_refuses_every_change(folder: Path) -> None:
    path = folder / KEYS_FILE
    path.write_bytes(file_of(row()))
    path.chmod(0)
    try:
        keys = store(folder)
        assert isinstance(keys.state(), KeysUnreadable)
        assert keys.create("New", "read") == Refused("unreadable")
    finally:
        path.chmod(0o600)
    assert path.read_bytes() == file_of(row())


def test_encode_and_decode_agree() -> None:
    entries = (
        KeyEntry("AAAAAAAAAAA", "Tallyfox ✓", "read", 1, "t", None, None, None, HASH),
        KeyEntry("BBBBBBBBBBB", "Other", "change", 1000, "t", "2026-12-13", "Claude", "r", None),
    )
    assert decode_keys(encode_keys(entries)) == entries


# --- create: bounds and names ---


@pytest.mark.parametrize(
    ("name", "ok"),
    [
        pytest.param("T", True, id="one character"),
        pytest.param("x" * 40, True, id="40 characters"),
        pytest.param("Tallyfox ✓ 2", True, id="spaces and a symbol inside"),
        pytest.param("", False, id="empty"),
        pytest.param("x" * 41, False, id="41 characters"),
        pytest.param(" Tallyfox", False, id="a space before"),
        pytest.param("Tallyfox ", False, id="a space after"),
        pytest.param("Tally\tfox", False, id="a tab"),
        pytest.param("Tally\N{LINE SEPARATOR}fox", False, id="a line separator"),
        pytest.param("Tally\ud800fox", False, id="a lone surrogate"),
    ],
)
def test_a_name_is_1_to_40_printable_characters_with_no_space_at_either_end(folder: Path, name: str, ok: bool) -> None:
    outcome = store(folder).create(name, "read")
    if ok:
        assert created(outcome).entry.name == name
    else:
        assert outcome == Refused("name_invalid")
        assert not (folder / KEYS_FILE).exists()


def test_a_name_is_unique_ignoring_case_revoked_keys_included(folder: Path) -> None:
    keys = store(folder)
    made = created(keys.create("Tallyfox", "read"))
    assert keys.create("TALLYFOX", "read") == Refused("name_taken")
    assert isinstance(keys.revoke(made.entry.id), Made)
    assert keys.create("tallyfox", "read") == Refused("name_taken")
    assert isinstance(keys.remove(made.entry.id), Made)
    created(keys.create("tallyfox", "read"))


@pytest.mark.parametrize(("per_hour", "ok"), [(1, True), (1000, True), (0, False), (1001, False), (-5, False)])
def test_the_limit_is_1_to_1000(folder: Path, per_hour: int, ok: bool) -> None:
    outcome = store(folder).create("Tallyfox", "read", per_hour)
    assert isinstance(outcome, Created) is ok
    if not ok:
        assert outcome == Refused("per_hour")


def test_the_fifty_first_key_is_refused_revoked_ones_included(folder: Path) -> None:
    keys = store(folder)
    first = created(keys.create("App 0", "read"))
    for i in range(1, MAX_KEYS):
        created(keys.create(f"App {i}", "read"))
    assert isinstance(keys.revoke(first.entry.id), Made)
    assert keys.create("One more", "read") == Refused("full")
    assert isinstance(keys.remove(first.entry.id), Made)
    created(keys.create("One more", "read"))
    assert len((folder / KEYS_FILE).read_bytes()) <= MAX_BYTES


def test_a_new_id_is_drawn_again_while_it_is_taken(folder: Path) -> None:
    draws = iter([b"\0" * 8, b"s" * 32, b"\0" * 8, b"\1" * 8, b"t" * 32])
    keys = AgentKeys.load(AppFolder.of(folder), CLOCK, random=lambda n: next(draws))
    a = created(keys.create("A", "read"))
    b = created(keys.create("B", "read"))
    assert a.entry.id != b.entry.id


# --- change, revoke, remove ---


def test_a_change_renames_and_sets_the_level_and_limit_and_survives_a_restart(folder: Path) -> None:
    keys = store(folder)
    made = created(keys.create("Tallyfox", "read"))
    outcome = keys.change(made.entry.id, name="Ledgerbot", may="change", per_hour=10)
    assert isinstance(outcome, Made)
    assert outcome.entry is not None
    assert (outcome.entry.name, outcome.entry.may, outcome.entry.per_hour) == ("Ledgerbot", "change", 10)
    assert store(folder).check(made.key) == outcome.entry
    assert keys.check(made.key) == outcome.entry


def test_a_change_keeps_its_own_name_in_another_case(folder: Path) -> None:
    keys = store(folder)
    made = created(keys.create("Tallyfox", "read"))
    assert isinstance(keys.change(made.entry.id, name="TallyFox"), Made)


def test_a_change_is_refused_for_an_unknown_or_revoked_key_or_a_taken_name(folder: Path) -> None:
    keys = store(folder)
    a = created(keys.create("A", "read"))
    created(keys.create("B", "read"))
    assert keys.change("ZZZZZZZZZZZ", name="C") == Refused("unknown")
    assert keys.change(a.entry.id, name="b") == Refused("name_taken")
    assert keys.change(a.entry.id, per_hour=0) == Refused("per_hour")
    assert keys.change(a.entry.id, name=" A") == Refused("name_invalid")
    assert isinstance(keys.revoke(a.entry.id), Made)
    assert keys.change(a.entry.id, name="C") == Refused("revoked")
    assert keys.revoke(a.entry.id) == Refused("revoked")
    assert keys.revoke("ZZZZZZZZZZZ") == Refused("unknown")


def test_only_a_revoked_key_is_removed(folder: Path) -> None:
    keys = store(folder)
    made = created(keys.create("Tallyfox", "read"))
    assert keys.remove(made.entry.id) == Refused("not_revoked")
    assert keys.remove("ZZZZZZZZZZZ") == Refused("unknown")
    assert isinstance(keys.revoke(made.entry.id), Made)
    assert keys.remove(made.entry.id) == Made(None)
    assert store(folder).state() == ()


# --- in memory first; the outcome follows the bytes ---


def test_a_check_during_a_revokes_write_is_refused(folder: Path) -> None:
    seen: list[object] = []
    keys: AgentKeys | None = None
    key = ""

    def replace(app: AppFolder, name: str, data: bytes) -> None:
        if keys is not None and key:
            seen.append(keys.check(key))
        replace_app_file(app, name, data)

    keys = store(folder, replace)
    made = created(keys.create("Tallyfox", "change"))
    key = made.key
    seen.clear()
    assert isinstance(keys.revoke(made.entry.id), Made)
    assert seen == [None]


def test_a_check_during_a_lowering_write_sees_the_lower_level_and_limit(folder: Path) -> None:
    seen: list[KeyEntry | None] = []
    holder: dict[str, Any] = {}

    def replace(app: AppFolder, name: str, data: bytes) -> None:
        if "key" in holder:
            seen.append(holder["keys"].check(holder["key"]))
        replace_app_file(app, name, data)

    keys = store(folder, replace)
    holder["keys"] = keys
    made = created(keys.create("Tallyfox", "change", 60))
    holder["key"] = made.key
    assert isinstance(keys.change(made.entry.id, may="read", per_hour=100), Made)
    assert seen[-1] is not None
    assert (seen[-1].may, seen[-1].per_hour) == ("read", 60)  # the lower of old and new while it is written
    assert isinstance(keys.change(made.entry.id, may="change", per_hour=10), Made)
    assert seen[-1] is not None
    assert (seen[-1].may, seen[-1].per_hour) == ("read", 10)  # a raise holds only once written


def revoke(keys: AgentKeys, key_id: str) -> object:
    return keys.revoke(key_id)


def lower(keys: AgentKeys, key_id: str) -> object:
    return keys.change(key_id, may="read")


def raise_(keys: AgentKeys, key_id: str) -> object:
    return keys.change(key_id, may="change", per_hour=1000)


def rename(keys: AgentKeys, key_id: str) -> object:
    return keys.change(key_id, name="Renamed")


@pytest.mark.parametrize(
    "act",
    [
        pytest.param(revoke, id="revoke"),
        pytest.param(lower, id="a lower level"),
        pytest.param(raise_, id="a raise"),
        pytest.param(rename, id="a rename"),
    ],
)
def test_a_change_whose_write_failed_keeps_the_old_file_and_blocks_the_key_until_a_restart(
    folder: Path, act: Callable[[AgentKeys, str], object]
) -> None:
    created(store(folder).create("Tallyfox", "change"))
    before = (folder / KEYS_FILE).read_bytes()
    keys = store(folder, replace_fails(replaced=False))
    state = keys.state()
    assert isinstance(state, tuple)
    entry = state[0]
    outcome = act(keys, entry.id)
    assert outcome == Blocked(entry, errno.EIO)
    assert keys.blocked(entry.id)
    assert keys.state() == state  # the list as on disk
    assert (folder / KEYS_FILE).read_bytes() == before
    assert not store(folder).blocked(entry.id)  # a restart reads the file again


def test_a_blocked_key_is_refused_by_the_check(folder: Path) -> None:
    made = created(store(folder).create("Tallyfox", "change"))
    keys = store(folder, replace_fails(replaced=False))
    assert keys.check(made.key) == made.entry
    assert isinstance(keys.change(made.entry.id, may="change", per_hour=1000), Blocked)
    assert keys.check(made.key) is None
    assert store(folder).check(made.key) == made.entry  # it may connect again after a restart


# --- the dispatcher's check again by id (S1006, BL-0552) ---


def test_admits_answers_whether_the_list_admits_the_key_now_by_its_id(folder: Path) -> None:
    """`admits` (the dispatcher's re-check, in memory): a listed key with its fingerprint, not blocked. Must not pass:
    a revoked, removed, blocked or unknown id admitted."""
    keys = store(folder)
    made = created(keys.create("Tallyfox", "change"))
    other = created(keys.create("Ledger helper", "read"))
    assert keys.admits(made.entry.id)
    assert keys.admits(other.entry.id)
    assert not keys.admits("Z" * 11)
    assert not keys.admits(made.key)  # the whole key is not an id
    assert isinstance(keys.revoke(made.entry.id), Made)
    assert not keys.admits(made.entry.id)
    assert keys.admits(other.entry.id)
    assert isinstance(keys.remove(made.entry.id), Made)
    assert not keys.admits(made.entry.id)
    blocking = store(folder, replace_fails(replaced=False))
    assert blocking.admits(other.entry.id)
    assert isinstance(blocking.change(other.entry.id, name="Renamed"), Blocked)
    assert not blocking.admits(other.entry.id)


def test_admits_during_a_revokes_write_is_false(folder: Path) -> None:
    """In memory first, as `check`: while a revoke is written the key is no longer admitted."""
    seen: list[bool] = []
    holder: dict[str, Any] = {}

    def replace(app: AppFolder, name: str, data: bytes) -> None:
        if "id" in holder:
            seen.append(holder["keys"].admits(holder["id"]))
        replace_app_file(app, name, data)

    keys = store(folder, replace)
    holder["keys"] = keys
    made = created(keys.create("Tallyfox", "change"))
    holder["id"] = made.entry.id
    assert isinstance(keys.revoke(made.entry.id), Made)
    assert seen == [False]


def test_admits_on_a_list_that_is_not_ours_is_false(folder: Path) -> None:
    (folder / KEYS_FILE).write_bytes(b"not json")
    assert not store(folder).admits("Z" * 11)


def test_a_create_or_remove_whose_write_failed_changed_nothing(folder: Path) -> None:
    keys = store(folder, replace_fails(replaced=False))
    assert keys.create("Tallyfox", "read") == NotSaved(errno.EIO)
    assert keys.state() == ()
    assert not (folder / KEYS_FILE).exists()
    made = created(store(folder).create("Tallyfox", "read"))
    revoked = store(folder)
    assert isinstance(revoked.revoke(made.entry.id), Made)
    failing = store(folder, replace_fails(replaced=False))
    assert failing.remove(made.entry.id) == NotSaved(errno.EIO)
    state = failing.state()
    assert isinstance(state, tuple)
    assert [e.id for e in state] == [made.entry.id]


def test_a_write_that_failed_only_at_the_folders_sync_is_answered_as_made(folder: Path) -> None:
    keys = store(folder, replace_fails(replaced=True))
    made = created(keys.create("Tallyfox", "change"))
    assert keys.check(made.key) == made.entry
    outcome = keys.revoke(made.entry.id)
    assert isinstance(outcome, Made)
    assert not keys.blocked(made.entry.id)
    assert keys.check(made.key) is None
    after = store(folder).state()
    assert isinstance(after, tuple)
    assert after[0].revoked


def test_two_creates_at_once_both_land(folder: Path) -> None:
    keys = store(folder)
    barrier = threading.Barrier(8)
    out: list[object] = []

    def one(i: int) -> None:
        barrier.wait()
        out.append(keys.create(f"App {i}", "read"))

    threads = [threading.Thread(target=one, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert all(isinstance(o, Created) for o in out)
    state = read_keys(AppFolder.of(folder))
    assert isinstance(state, tuple)
    assert len(state) == 8


# --- S0323 round 1 (verifier V-3..V-7, red team RT-1, RT-3, RT-5, RT-6) ---


def test_a_list_of_ours_padded_past_64_kib_is_damaged(folder: Path) -> None:
    """V-3 (INV-10, design §3 "64 KiB"): format 1 in every other way, so only the size bound refuses it (the read
    keeps 64 KiB + 1 bytes, whose start still parses)."""
    data = file_of(row()) + b" " * MAX_BYTES
    (folder / KEYS_FILE).write_bytes(data)
    keys = store(folder)
    assert keys.state() == KeysDamaged("too large")
    assert keys.check("ftk_AAAAAAAAAAA_" + "B" * 43) is None
    assert (folder / KEYS_FILE).read_bytes() == data


def test_a_newer_list_over_64_kib_is_newer_not_damaged(folder: Path) -> None:
    """V-7 (INV-17): a newer build's list over our bound is told as newer, so it is never offered "Start a new list…"
    (BL-0550); a format-1 or unlabelled big file stays damaged (must not pass as newer)."""
    newer = json.dumps({"format": 2, "keys": []}).encode() + b" " * MAX_BYTES
    assert decode_keys(newer) == KeysNewer(2)
    assert decode_keys(file_of(row()) + b" " * MAX_BYTES) == KeysDamaged("too large")
    assert decode_keys(b'{"keys": [], "format": 1}' + b" " * MAX_BYTES) == KeysDamaged("too large")
    (folder / KEYS_FILE).write_bytes(newer)
    keys = store(folder)
    assert keys.state() == KeysNewer(2)
    assert keys.create("New", "read") == Refused("newer")
    assert (folder / KEYS_FILE).read_bytes() == newer


@pytest.mark.parametrize(
    "head",
    [
        pytest.param({"defaults": {"per_hour": 60}, "format": 2, "keys": []}, id="a member sorted before format"),
        pytest.param({"app": "x", "format": 3, "keys": [{"format": 1}]}, id="format beside a nested one"),
        pytest.param({"a": 'say "format": 1, ok', "format": 2}, id="a value holding the word"),
        pytest.param({"a": 'one " mark', "format": 2}, id="a value holding an escaped quote"),
    ],
)
def test_a_newer_list_over_64_kib_is_newer_wherever_format_stands(head: dict[str, object]) -> None:
    """V2-3 (INV-17, BL-0550): the encoder sorts members (`sort_keys=True`), so a later format's member named before
    "format" comes first; the newer list is still told as newer."""
    data = json.dumps(head, sort_keys=True).encode() + b" " * MAX_BYTES
    assert data.index(b'"format"') > 1, "format is not the first member"
    assert decode_keys(data) == KeysNewer(cast("int", head["format"]))


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(b'{"keys": [{"format": 2}]}', id="format only inside a nested object"),
        pytest.param(b'{"note": "\\"format\\": 2", "keys": []}', id="format only inside a string"),
        pytest.param(b'{"note": "' + b"x" * (MAX_BYTES + 10) + b'", "format": 2}', id="format past the bound"),
        pytest.param(b'[{"format": 2}]', id="not an object"),
        pytest.param(b'not JSON {"format": 2}', id="an object after other bytes"),
        pytest.param(b'{"keys": [], "format": "2"}', id="format not an integer"),
        pytest.param(b'{"keys": []} {"format": 2}', id="format after the object closed"),
    ],
)
def test_a_list_over_64_kib_without_a_newer_top_level_format_is_damaged(data: bytes) -> None:
    """Must not pass as newer: a `format` that is not the list's own member above 1, within the bytes read."""
    assert decode_keys(data + b" " * MAX_BYTES) == KeysDamaged("too large")


def test_a_member_named_twice_is_damaged() -> None:
    """RT-6: JSON keeps the last of two members with one name; format 1 is exact, so the file is not ours."""
    entry = json.dumps(row())
    assert decode_keys(f'{{"format": 1, "keys": [{entry}], "keys": []}}'.encode()) == KeysDamaged("not JSON")
    doubled_field = entry[:-1] + ', "may": "read"}'
    assert decode_keys(f'{{"format": 1, "keys": [{doubled_field}]}}'.encode()) == KeysDamaged("not JSON")
    assert isinstance(decode_keys(f'{{"format": 1, "keys": [{entry}]}}'.encode()), tuple)


def test_a_revoke_whose_write_failed_can_be_tried_again_and_holds_after_a_restart(folder: Path) -> None:
    """V-4 (design §3 "… Try again."): the file still holds the active key, so a second revoke is written."""
    fail = {"on": False}

    def replace(app: AppFolder, name: str, data: bytes) -> None:
        if fail["on"]:
            raise ReplaceFailedError(errno.EIO, replaced=False)
        replace_app_file(app, name, data)

    keys = store(folder, replace)
    made = created(keys.create("Tallyfox", "change"))
    fail["on"] = True
    assert isinstance(keys.revoke(made.entry.id), Blocked)
    fail["on"] = False
    again = keys.revoke(made.entry.id)
    assert isinstance(again, Made), again
    assert store(folder).check(made.key) is None  # revoked after a restart too


def test_a_change_that_changes_nothing_writes_nothing(folder: Path) -> None:
    """V-5: an empty change (or the values the key has) answers the key as it is; a failing write is never tried, so
    it can never block the key."""
    made = created(store(folder).create("Tallyfox", "change"))
    calls: list[bytes] = []
    keys = store(folder, replace_fails(replaced=False, calls=calls))
    assert keys.change(made.entry.id) == Made(made.entry)
    assert keys.change(made.entry.id, name="Tallyfox", may="change", per_hour=60) == Made(made.entry)
    assert calls == []
    assert not keys.blocked(made.entry.id)
    assert isinstance(keys.change(made.entry.id, per_hour=59), Blocked)  # must not pass: a real change is written
    assert len(calls) == 1


def test_a_removed_key_leaves_the_blocked_set(folder: Path) -> None:
    """V-6 (INV-10, the state registry: the blocked set holds at most the list's ids)."""
    fail = {"on": False}

    def replace(app: AppFolder, name: str, data: bytes) -> None:
        if fail["on"]:
            raise ReplaceFailedError(errno.EIO, replaced=False)
        replace_app_file(app, name, data)

    keys = store(folder, replace)
    made = created(keys.create("Tallyfox", "change"))
    fail["on"] = True
    assert isinstance(keys.revoke(made.entry.id), Blocked)
    fail["on"] = False
    assert isinstance(keys.revoke(made.entry.id), Made)
    assert keys.blocked(made.entry.id)  # blocked until the restart, revoked now too
    assert keys.remove(made.entry.id) == Made(None)
    assert not keys.blocked(made.entry.id)
    assert keys.state() == ()


def test_the_key_and_its_fingerprint_are_kept_out_of_every_repr(folder: Path) -> None:
    """RT-3: a repr, an f-string or an assertion's diff never shows the key."""
    made = created(store(folder).create("Tallyfox", "read"))
    parsed = parse_key(made.key)
    assert parsed is not None
    for text in (repr(made), f"{made}", repr(made.entry), str(Made(made.entry))):
        assert made.key not in text
        assert parsed[1] not in text
        assert HASH not in text
        assert made.entry.hash is not None
        assert made.entry.hash not in text
    assert "Tallyfox" in repr(made)  # must not pass: the rest is still shown


@pytest.mark.parametrize(
    ("first", "second", "taken"),
    [
        pytest.param("Café", "Cafe\u0301", True, id="NFC and NFD"),
        pytest.param("Tallyfox", "\uff34allyfox", True, id="a fullwidth letter"),
        pytest.param("Tallyfox", "TALLYFOX", True, id="case"),
        pytest.param("Straße", "STRASSE", True, id="case folded"),
        pytest.param("\u0390", "\u03aa\u0301", True, id="one name only after folding twice (V2-4)"),
        pytest.param("Tallyfox", "\u0422allyfox", False, id="a Cyrillic look-alike (a stated limit)"),
        pytest.param("Tallyfox", "Tallyfox 2", False, id="another name"),
    ],
)
def test_names_are_compared_in_nfkc_case_folded_form(folder: Path, first: str, second: str, taken: bool) -> None:
    """RT-5: two spellings of one name are one name; look-alikes of another script stay a stated limit."""
    keys = store(folder)
    created(keys.create(first, "read"))
    outcome = keys.create(second, "read")
    assert (outcome == Refused("name_taken")) is taken
    if not taken:
        created(outcome)


def test_a_list_holding_one_name_twice_in_nfkc_form_is_damaged() -> None:
    data = file_of(row(name="Café"), row(id="BBBBBBBBBBB", name="Cafe\u0301"))
    assert decode_keys(data) == KeysDamaged("a doubled name")


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX mode bits (Windows: a stated limit)")
@pytest.mark.parametrize("mode", [0o620, 0o602, 0o660, 0o666])
def test_a_key_file_others_may_write_admits_no_key_and_is_never_rewritten(folder: Path, mode: int) -> None:
    """RT-1: a fingerprint another user account could have planted admits nothing; the user fixes the mode."""
    path = folder / KEYS_FILE
    path.write_bytes(file_of(row(hash=key_hash("AAAAAAAAAAA", "S" * 43))))
    path.chmod(mode)
    keys = store(folder)
    assert keys.state() == KeysShared()
    assert keys.check("ftk_AAAAAAAAAAA_" + "S" * 43) is None
    assert keys.create("New", "read") == Refused("shared")
    assert keys.revoke("AAAAAAAAAAA") == Refused("shared")
    assert path.read_bytes() == file_of(row(hash=key_hash("AAAAAAAAAAA", "S" * 43)))
    assert path.stat().st_mode & 0o777 == mode


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX owners")
def test_a_key_file_of_another_user_account_admits_no_key(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """RT-1: a test cannot `chown`, so the file is ours and Finzytrack is told it runs as another account."""
    if sys.platform == "win32":
        pytest.skip("POSIX owners")
    path = folder / KEYS_FILE
    path.write_bytes(file_of(row(hash=key_hash("AAAAAAAAAAA", "S" * 43))))
    path.chmod(0o600)
    me = os.geteuid()
    monkeypatch.setattr(os, "geteuid", lambda: me + 1)
    keys = store(folder)
    assert keys.state() == KeysShared()
    assert keys.check("ftk_AAAAAAAAAAA_" + "S" * 43) is None


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX mode bits")
@pytest.mark.parametrize("mode", [0o600, 0o640, 0o644, 0o400])
def test_a_key_file_of_the_user_that_only_the_user_may_write_is_read(folder: Path, mode: int) -> None:
    """Must pass beside RT-1's refusals: what others may read is not judged (the file holds fingerprints only, and
    the app folder is the user's)."""
    path = folder / KEYS_FILE
    path.write_bytes(file_of(row(hash=key_hash("AAAAAAAAAAA", "S" * 43))))
    path.chmod(mode)
    keys = store(folder)
    assert isinstance(keys.state(), tuple)
    entry = keys.check("ftk_AAAAAAAAAAA_" + "S" * 43)
    assert entry is not None
    assert entry.id == "AAAAAAAAAAA"
    path.chmod(0o600)


# --- S0331 (K1b): last used and "last seen as" (design §3: kept in memory on each admitted call; written only when the
# day changes; a failed write never fails the call) ---


class Moving:
    """A clock the test moves."""

    def __init__(self, at: datetime) -> None:
        self.at = at

    def now(self) -> datetime:
        return self.at


def used_store(
    folder: Path, replace: Callable[[AppFolder, str, bytes], None] = replace_app_file
) -> tuple[AgentKeys, Moving, str]:
    clock = Moving(datetime(2026, 12, 14, 5, 0, tzinfo=UTC))  # 21:00 the day before in Los Angeles (the tests' zone)
    keys = AgentKeys.load(AppFolder.of(folder), clock, replace)
    made = created(keys.create("Tallyfox", "change"))
    return keys, clock, made.entry.id


def on_disk(folder: Path) -> list[dict[str, Any]]:
    return cast("list[dict[str, Any]]", json.loads((folder / KEYS_FILE).read_text(encoding="utf-8"))["keys"])


def test_a_use_asks_for_a_write_once_a_civil_day(folder: Path) -> None:
    keys, clock, key_id = used_store(folder)
    day = civil_date(clock.at).isoformat()
    assert day == "2026-12-13"  # the civil day in Los Angeles, never the UTC day (INV-07)
    assert keys.note_use(key_id, "Tallyfox Desktop") is True
    assert keys.note_use(key_id, "Tallyfox Desktop") is False  # asked already today
    assert keys.save_uses() is True
    assert keys.note_use(key_id, None) is False  # the file holds today
    assert (on_disk(folder)[0]["last_used_on"], on_disk(folder)[0]["last_seen_as"]) == (day, "Tallyfox Desktop")
    clock.at += timedelta(days=1)
    assert keys.note_use(key_id, None) is True
    assert keys.save_uses() is True
    assert (on_disk(folder)[0]["last_used_on"], on_disk(folder)[0]["last_seen_as"]) == (
        "2026-12-14",
        "Tallyfox Desktop",
    )


def test_a_use_shows_at_once_and_its_name_is_the_last_one_claimed(folder: Path) -> None:
    keys, _, key_id = used_store(folder)
    keys.note_use(key_id, "First")
    keys.note_use(key_id, None)
    (entry,) = cast("tuple[KeyEntry, ...]", keys.state())
    assert (entry.last_used_on, entry.last_seen_as) == ("2026-12-13", "First")
    keys.note_use(key_id, "Second")
    assert cast("tuple[KeyEntry, ...]", keys.state())[0].last_seen_as == "Second"
    assert on_disk(folder)[0]["last_used_on"] is None  # in memory only until `save_uses`


@pytest.mark.parametrize("claimed", ["", "x" * 101, "Café", "tab\there", "line\nbreak"])
def test_a_claimed_name_the_file_could_not_hold_is_not_kept(folder: Path, claimed: str) -> None:
    keys, _, key_id = used_store(folder)
    keys.note_use(key_id, "Kept")
    keys.note_use(key_id, claimed)
    assert cast("tuple[KeyEntry, ...]", keys.state())[0].last_seen_as == "Kept"
    assert keys.save_uses() is True
    assert cast("tuple[KeyEntry, ...]", decode_keys((folder / KEYS_FILE).read_bytes()))[0].last_seen_as == "Kept"


def test_a_use_write_never_undoes_a_revoke_or_a_lower_limit(folder: Path) -> None:
    keys, _, key_id = used_store(folder)
    assert keys.note_use(key_id, "App") is True
    assert isinstance(keys.change(key_id, per_hour=5, may="read"), Made)
    assert isinstance(keys.revoke(key_id), Made)
    assert keys.save_uses() is True
    (row_,) = on_disk(folder)
    assert (row_["revoked_at"], row_["hash"], row_["per_hour"], row_["may"]) == (CLOCK_14, None, 5, "read")
    assert row_["last_used_on"] == "2026-12-13"  # the revoke's own write carried the use


CLOCK_14 = datetime(2026, 12, 14, 5, 0, tzinfo=UTC).isoformat()


def test_every_change_writes_the_latest_uses(folder: Path) -> None:
    keys, _, key_id = used_store(folder)
    keys.note_use(key_id, "App")
    assert isinstance(keys.change(key_id, name="Renamed"), Made)
    (row_,) = on_disk(folder)
    assert (row_["name"], row_["last_used_on"], row_["last_seen_as"]) == ("Renamed", "2026-12-13", "App")


def test_a_failed_use_write_changes_nothing_and_is_not_asked_again_that_day(folder: Path) -> None:
    calls: list[bytes] = []
    failing = [False]

    def replace(app: AppFolder, name: str, data: bytes) -> None:
        calls.append(data)
        if failing[0]:
            raise ReplaceFailedError(errno.EIO, replaced=False)
        replace_app_file(app, name, data)

    keys, _, key_id = used_store(folder, replace)
    before = (folder / KEYS_FILE).read_bytes()
    failing[0] = True
    assert keys.note_use(key_id, "App") is True
    assert keys.save_uses() is False
    assert (folder / KEYS_FILE).read_bytes() == before
    assert keys.note_use(key_id, "App") is False
    assert not keys.blocked(key_id)
    assert cast("tuple[KeyEntry, ...]", keys.state())[0].last_used_on == "2026-12-13"  # still shown


def test_a_use_write_after_its_rename_is_held_as_written(folder: Path) -> None:
    keys, _, key_id = used_store(folder, replace_fails(replaced=True))
    keys.note_use(key_id, "App")
    assert keys.save_uses() is True
    assert on_disk(folder)[0]["last_used_on"] == "2026-12-13"


def test_a_use_write_with_nothing_new_writes_nothing(folder: Path) -> None:
    calls: list[bytes] = []
    keys = AgentKeys.load(AppFolder.of(folder), CLOCK, replace_fails(replaced=True, calls=calls))
    assert keys.save_uses() is True
    assert calls == []


@pytest.mark.parametrize("damage", [b"not json", json.dumps({"format": 2, "keys": []}).encode()])
def test_a_list_that_is_not_ours_is_never_written_for_a_use(folder: Path, damage: bytes) -> None:
    (folder / KEYS_FILE).write_bytes(damage)
    keys = store(folder)
    assert keys.note_use("AAAAAAAAAAA", "App") is False
    assert keys.save_uses() is False
    assert (folder / KEYS_FILE).read_bytes() == damage


def test_a_removed_keys_uses_are_forgotten_and_an_unlisted_id_notes_nothing(folder: Path) -> None:
    keys, _, key_id = used_store(folder)
    keys.note_use(key_id, "App")
    assert isinstance(keys.revoke(key_id), Made)
    assert isinstance(keys.remove(key_id), Made)
    assert keys.note_use(key_id, "App") is False
    assert keys.note_use("ZZZZZZZZZZZ", "App") is False
    assert keys.state() == ()
    kept = created(keys.create("Tallyfox", "read"))
    assert cast("tuple[KeyEntry, ...]", keys.state())[0].last_used_on is None
    assert kept.entry.last_seen_as is None


def test_a_use_write_waiting_for_a_revokes_write_writes_the_revoke_too(folder: Path) -> None:
    """A use write asked while a revoke is being written waits for the store's lock and starts from the list the revoke
    published, never from one read before it (which would put the revoked key's fingerprint back)."""
    revoking = threading.Event()
    waiting: list[threading.Thread] = []

    def replace(app: AppFolder, name: str, data: bytes) -> None:
        if b'"revoked_at": null' not in data and not waiting:  # the revoke's own write
            revoking.set()
            later = threading.Thread(target=keys.save_uses)
            waiting.append(later)
            later.start()
            threading.Event().wait(0.3)  # the use write has read what it would read before the lock, if anything
        replace_app_file(app, name, data)

    keys, _, key_id = used_store(folder, replace)
    keys.note_use(key_id, "App")
    assert isinstance(keys.revoke(key_id), Made)
    assert revoking.is_set()
    waiting[0].join(30)
    (row_,) = on_disk(folder)
    assert (row_["revoked_at"] is not None, row_["hash"]) == (True, None)
    assert cast("tuple[KeyEntry, ...]", keys.state())[0].revoked


def test_a_use_write_that_read_the_list_before_a_revoke_never_undoes_it(folder: Path) -> None:
    """S0331 round 1 (V-1): the use write takes the store's lock before it reads the list, so a revoke asked while it
    writes waits for it and is written last. Without the lock the use write would read the list before the revoke
    published and write it after, putting the revoked key's fingerprint back in the file and in memory."""
    use_read = threading.Event()
    revoked = threading.Event()

    def replace(app: AppFolder, name: str, data: bytes) -> None:
        if threading.current_thread().name == "uses":
            use_read.set()  # the use write has its list
            revoked.wait(1)  # without the lock the revoke publishes here; with it, the revoke waits for this write
        replace_app_file(app, name, data)

    keys = AgentKeys.load(AppFolder.of(folder), Moving(datetime(2026, 12, 14, 5, 0, tzinfo=UTC)), replace)
    made = created(keys.create("Tallyfox", "change"))
    key_id = made.entry.id
    assert keys.check(made.key) is not None
    keys.note_use(key_id, "App")
    uses = threading.Thread(target=keys.save_uses, name="uses")
    uses.start()
    assert use_read.wait(10)

    def revoke() -> None:
        assert isinstance(keys.revoke(key_id), Made)
        revoked.set()

    revoking = threading.Thread(target=revoke)
    revoking.start()
    uses.join(30)
    revoking.join(30)
    (entry,) = cast("tuple[KeyEntry, ...]", decode_keys((folder / KEYS_FILE).read_bytes()))
    assert (entry.revoked, entry.hash) == (True, None), "the use write put the revoked key back"
    assert cast("tuple[KeyEntry, ...]", keys.state())[0].revoked
    assert keys.check(made.key) is None


def test_a_use_noted_while_a_write_publishes_is_kept(folder: Path) -> None:
    """S0331 round 1 (V-2, RT-6): the event loop may note a use while a worker publishes a write (which prunes the uses
    to the listed keys); the use is kept. The thread switch is made at the exact point a GIL switch can fall: a key id
    whose hash, read while the publish walks the uses, has the loop note another key's use and waits for it a while."""
    keys, _, a = used_store(folder)
    b = created(keys.create("Second", "read")).entry.id
    noted = threading.Event()
    loop: list[threading.Thread] = []

    class Switch(str):
        __slots__ = ()

        @override
        def __hash__(self) -> int:
            if not loop and threading.current_thread().name == "worker":
                loop.append(threading.Thread(target=lambda: (keys.note_use(b, "B app"), noted.set())))
                loop[0].start()
                noted.wait(0.5)  # unlocked: the loop's note lands inside the publish; locked: it waits for it
            return str.__hash__(self)

        @override
        def __eq__(self, other: object) -> bool:
            return str.__eq__(self, other)

    assert keys.note_use(Switch(a), "A app") is True
    worker = threading.Thread(target=keys.save_uses, name="worker")
    worker.start()
    worker.join(30)
    assert loop
    loop[0].join(30)
    by_id = {e.id: e for e in cast("tuple[KeyEntry, ...]", keys.state())}
    assert by_id[b].last_used_on == "2026-12-13", "B's use, noted during the publish, was lost"


def test_the_uses_in_memory_hold_only_listed_keys(folder: Path) -> None:
    """S0331 round 1 (V-3; INV-10): the uses noted in memory are bounded by the list; a removed key's are dropped."""
    keys, _, key_id = used_store(folder)
    other = created(keys.create("Second", "read")).entry.id
    assert keys.note_use(key_id, "App") is True
    assert keys.note_use(other, "Other") is True
    assert isinstance(keys.revoke(key_id), Made)
    assert isinstance(keys.remove(key_id), Made)
    assert set(keys._uses) == {other}  # pyright: ignore[reportPrivateUsage] (the bound is on the memory itself)
    assert set(keys._asked) == {other}  # pyright: ignore[reportPrivateUsage]
