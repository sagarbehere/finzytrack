"""The open's op on the protocol (`ledger_engine.protocol.opening`; `design/specs/engine-jobs.md` §2's `open`, §5.1,
§7; S0088, BL-0152), on the real file system (macOS, fresh `tmp_path` folders): `open` loads the ledger at `root` with
the overlay load and publishes its mirror under the cache folder the engine was started with; it is answered only by
an engine that holds the engine lock."""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

import pytest

from ledger_engine.ledger import opening
from ledger_engine.ledger.handles import DriveKind
from ledger_engine.protocol.server import Engine
from tests.mirror.publish_support import current_in
from tests.test_save_ops import Channel, engine, request

pytestmark = [
    pytest.mark.inv("INV-05"),
]

MAIN = b'option "operating_currency" "USD"\n2026-01-01 open Assets:Cash\n2026-01-01 open Expenses:Food\n'


@pytest.fixture
def ws(tmp_path: Path) -> tuple[Path, Path, dict[str, Any]]:
    led = tmp_path / "L"
    led.mkdir()
    main = led / "main.bean"
    main.write_bytes(MAIN)
    ald = tmp_path / "app"
    (ald / "locks").mkdir(parents=True)
    (tmp_path / "cache").mkdir()
    params: dict[str, Any] = {
        "root": str(main),
        "app_local_data": str(ald),
        "workspace_key": "k1",
        "lineage": "lin1",
        "floor": 0,
        "today": "2026-11-08",
        "built_at": "2026-11-08T10:00:00+05:30",
    }
    return main, ald, params


def call(ald: Path | None, params: dict[str, Any]) -> dict[str, Any]:
    events = Channel(2, proceed=False)
    reply = json.loads(engine(ald).handle(request("open", params, 2), events))
    reply["events"] = [m.get("phase") for m in events.sent]
    return reply


def test_the_open_loads_and_publishes_through_the_protocol(ws: tuple[Path, Path, dict[str, Any]]) -> None:
    main, ald, params = ws
    before = sorted(str(p) for p in main.parent.rglob("*"))
    reply = call(ald, params)
    assert reply["ok"], reply
    result = reply["result"]
    assert (result["outcome"], result["errors"], result["publish"], result["number"]) == ("loaded", 0, "published", 1)
    assert result["entries"] > 0
    assert (result["refused"], result["refusal"], result["line"]) == (None, None, None)
    assert reply["events"] == ["reading"]
    assert (reply["decision"]["table"], reply["decision"]["version"]) == ("engine.open", 6)
    mirror = ald.parent / "cache" / "workspaces" / "k1" / "mirror"
    name = current_in(mirror)
    assert name is not None
    con = sqlite3.connect(f"{(mirror / name).as_uri()}?mode=ro", uri=True)
    try:
        accounts = {a for (a,) in con.execute("SELECT name FROM r_accounts")}
        facts = dict(con.execute("SELECT key, value FROM m_meta").fetchall())
    finally:
        con.close()
    assert "Expenses:Food" in accounts
    assert facts["ledger_version"] == result["ledger_version"]
    again = call(ald, params)["result"]
    assert (again["outcome"], again["publish"], again["number"]) == ("fresh", "fresh", 1)
    assert sorted(str(p) for p in main.parent.rglob("*")) == before  # nothing written beside the ledger


def test_an_open_journal_is_paused(ws: tuple[Path, Path, dict[str, Any]]) -> None:
    _, ald, params = ws
    journal = ald / "local" / "k1" / "journal"
    journal.mkdir(parents=True)
    (journal / "s1-j1.open").write_bytes(b"{}")
    result = call(ald, params)["result"]
    assert (result["outcome"], result["publish"], result["number"]) == ("paused", None, None)


def test_an_encrypted_include_is_refused_with_its_file(ws: tuple[Path, Path, dict[str, Any]]) -> None:
    main, ald, params = ws
    (main.parent / "secret.bean.gpg").write_bytes(b"\x85\x01not really")
    main.write_bytes(MAIN + b'include "secret.bean.gpg"\n')
    result = call(ald, params)["result"]
    assert (result["outcome"], result["refused"], result["publish"]) == (
        "refused",
        str(main.parent / "secret.bean.gpg"),
        None,
    )


def test_an_encrypted_root_is_refused_with_its_file(ws: tuple[Path, Path, dict[str, Any]]) -> None:
    """@regression-guard (S0094: held on the base, pinned for BL-0003): ADR-0059, the root itself encrypted is
    refused and named, nothing published."""
    main, ald, params = ws
    secret = main.parent / "main.bean.gpg"
    secret.write_bytes(b"\x85\x01not really")
    result = call(ald, {**params, "root": str(secret)})["result"]
    assert (result["outcome"], result["refused"], result["publish"]) == ("refused", str(secret), None)


def test_no_open_runs_in_an_engine_without_the_engine_lock(ws: tuple[Path, Path, dict[str, Any]]) -> None:
    _, _, params = ws
    assert call(None, params)["error"]["key"] == "engine.no_engine_lock"


@pytest.mark.parametrize(
    "bad",
    [
        {"root": "relative"},
        {"app_local_data": "/elsewhere"},  # not the folder of this engine's lock
        {"app_cache": "/elsewhere"},  # no request names the cache folder
        {"fingerprint": "{}"},  # the open finds the ledger set itself
        {"workspace_key": ".."},
        {"workspace_key": "a/b"},
        {"floor": -1},
        {"today": "08/11/2026"},
        {"built_at": "yesterday"},
    ],
)
def test_malformed_params_are_refused(ws: tuple[Path, Path, dict[str, Any]], bad: dict[str, Any]) -> None:
    _, ald, params = ws
    reply = call(ald, {**params, **bad})
    assert not reply["ok"], reply
    assert reply["error"]["key"] == "protocol.invalid_params"


def test_an_engine_started_without_its_cache_folder_publishes_nothing(ws: tuple[Path, Path, dict[str, Any]]) -> None:
    _, ald, params = ws
    e = Engine(engine_lock_held=str(ald / "locks" / "engine.lock"))
    assert json.loads(e.handle(b'{"v":6,"id":0,"op":"handshake","params":{}}'))["ok"]
    reply = json.loads(e.handle(request("open", params, 2), Channel(2, proceed=False)))
    assert reply["error"]["key"] == "protocol.invalid_params"
    assert not (ald.parent / "cache" / "workspaces").exists()


def test_a_ledger_beancount_cannot_load_is_refused_through_the_protocol(ws: tuple[Path, Path, dict[str, Any]]) -> None:
    main, ald, params = ws
    main.write_bytes(
        MAIN + b'2026-01-02 * "Coins"\n  Assets:Cash  12345678901.123456789012345678 ETH\n  Expenses:Food\n'
    )
    reply = call(ald, params)
    assert reply["ok"], reply  # a refusal of the ledger, never `engine.internal`
    result = reply["result"]
    assert (result["outcome"], result["refusal"], result["refused"], result["line"]) == (
        "refused",
        "number_failed",
        str(main),
        4,
    )
    assert (result["publish"], result["number"]) == (None, None)
    assert reply["decision"]["inputs"]["refusal"] == result["refusal"]  # S0192 round 1, F1: the result's own name


def on_a_share(monkeypatch: pytest.MonkeyPatch, folder: Path) -> None:
    """The adapter answers `remote()` True for `folder` and every folder in it, as Windows' answers for a network
    share there, and its own answer elsewhere (S0134). On macOS and Linux, whose adapters never answer True (owner,
    2026-11-19: "Windows only (Recommended)"), this tests the ops' handling of the refusal only."""
    from ledger_engine.fs.this_os import for_this_os

    with for_this_os().open_dir(str(folder)) as h:
        cls = type(h)
    real = cls.remote

    def remote(self: Any) -> bool | None:
        p = Path(self.path()).resolve()
        return p == folder or folder in p.parents or real(self)

    monkeypatch.setattr(cls, "remote", remote)


def tree(folder: Path) -> list[str]:
    return sorted(str(p.relative_to(folder)) for p in folder.rglob("*"))


def test_a_cache_folder_on_a_network_share_refuses_the_open_by_name(
    ws: tuple[Path, Path, dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """S0134 (owner, 2026-11-19: "Ok. Option 1 for Bl-0298."): the open refuses a cache folder on a network share
    before any effect, a named refusal (`cache_on_share`, the folder named), never `engine.internal`; its decision
    says why, content-free."""
    import os

    _, ald, params = ws
    cache = (ald.parent / "cache").resolve()
    on_a_share(monkeypatch, cache)
    before = tree(cache)
    reply = call(ald, params)
    assert reply["ok"], reply
    result = reply["result"]
    assert (result["outcome"], result["refusal"], result["publish"], result["line"]) == (
        "refused",
        "cache_on_share",
        None,
        None,
    )
    assert os.path.samefile(result["refused"], cache)
    assert reply["events"] == []  # nothing loaded
    assert tree(cache) == before
    assert reply["decision"]["inputs"]["refusal"] == result["refusal"]  # S0192 round 1, F1: the result's own name
    assert str(cache) not in json.dumps(reply["decision"])  # INV-23: the folder is never in the decision


def test_S0212_the_answer_tells_the_kinds_of_drive_of_the_ledgers_folders(
    ws: tuple[Path, Path, dict[str, Any]],
) -> None:
    """BL-0166: the open's answer carries `drives`, the kinds a save there writes best effort on (`best_effort`,
    `network_share`), never a path; a regular disk (APFS, ext4) carries none, and every Windows drive is best effort
    (`handles.DriveKind`; S0247: this test had asserted the macOS answer on Windows too). Every answer has the field;
    a refusal's is empty."""
    main, ald, params = ws
    local = ["best_effort"] if sys.platform == "win32" else []
    result = call(ald, params)["result"]
    assert result["drives"] == local
    assert call(ald, params)["result"]["drives"] == local  # fresh
    main.write_bytes(MAIN + b'include "secret.bean.gpg"\n')
    (main.parent / "secret.bean.gpg").write_bytes(b"\x85\x01not really")
    refused = call(ald, params)["result"]
    assert (refused["outcome"], refused["drives"]) == ("refused", [])


def test_S0212_the_answer_carries_the_kinds_the_open_found(
    ws: tuple[Path, Path, dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The op passes the open's kinds on, by their protocol words (no drive without the swap is at hand here, so the
    open's own look answers as one: `ledger/test_open.py` holds the look itself)."""
    _, ald, params = ws

    def found(_fs: object, _set: object) -> tuple[DriveKind, ...]:
        return (DriveKind.BEST_EFFORT, DriveKind.NETWORK_SHARE)

    monkeypatch.setattr(opening, "drives_of", found)
    result = call(ald, params)["result"]
    assert (result["outcome"], result["drives"]) == ("loaded", ["best_effort", "network_share"])
