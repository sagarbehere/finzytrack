"""Recover-all's ops on the protocol (`ledger_engine.protocol.recovery`; `design/specs/engine-jobs.md` §5.1, §8.1,
§11; S0062), on the real file system (macOS, fresh `tmp_path` folders).

From the spec and BL-0151's row: recover-all's listing and tries run "inside an engine (which holds the lock first)":
an engine that does not hold the engine lock answers none of these ops and touches nothing; an engine whose lock
another process holds (an engine of an earlier session) answers its handshake but not a recovery op until that
process lets the lock go; the ops list, try, keep and delete as `ledger.recover_all` does, only inside the app's own
journal folders.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

import pytest

from ledger_engine.ledger.writer import Change, Commit, Landed, durable_commit
from ledger_engine.protocol.server import Engine
from tests.clock_tick import wait_past_a_tick
from tests.fs.real_volume import app_identity, app_identity_text
from tests.windows_pending import FLOCK_HOLDER

pytestmark = pytest.mark.inv("INV-32")

DEADLINE = 15.0
PRE = b"2026-01-01 open Assets:A\n"
POST = b"2026-01-01 open Assets:A\n2026-01-02 *\n"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def journalled(ald: Path) -> tuple[Path, Path, str]:
    """A save landed on disk, its record renamed back to `.open`: a crash right before the close (every file at post,
    temps removed; §6.6's `.open` row, "up to every file replaced and read back, the close not yet durable"). Returns
    the ledger file, the journal folder (canonical) and the record's name."""
    ledger = ald.parent / "L"
    ledger.mkdir()
    (ledger / "main.bean").write_bytes(PRE)
    jd = ald / "local" / "k1" / "journal"
    bd = ald / "local" / "k1" / "backups"
    jd.mkdir(parents=True)
    bd.mkdir(parents=True)
    from ledger_engine.fs.this_os import for_this_os

    commit = Commit(
        session="s1",
        job="j7",
        workspace_key="k1",
        lineage="lin1",
        engine_build="b1",
        changes=(Change(str(ledger / "main.bean"), sha(PRE), POST), Change(str(ledger / "prices.bean"), None, b"p\n")),
        journal_dir=str(jd),
        backups_dir=str(bd),
    )
    assert isinstance(durable_commit(for_this_os(), commit), Landed)
    os.rename(jd / "s1-j7.closed", jd / "s1-j7.open")
    return ledger, Path(os.path.realpath(jd)), "s1-j7"


class Rig:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.rid = 0
        assert self.send("handshake", {})["ok"]

    def send(self, op: str, params: dict[str, Any]) -> dict[str, Any]:
        self.rid += 1
        line = json.dumps({"v": 7, "id": self.rid, "op": op, "params": params}).encode()
        return json.loads(self.engine.handle(line))


def folder_id(ald: Path) -> str:
    return app_identity_text(ald)


def held(ald: Path) -> Engine:
    """An engine that took the engine lock `<ald>/locks/engine.lock` (as `--engine-lock` names it)."""
    # the app folder's identity at the start (S0102, BL-0244; with its creation time on Linux, BL-0262)
    return Engine(engine_lock_held=str(ald / "locks" / "engine.lock"), app_folder_id=app_identity(ald))


@pytest.fixture
def ald(tmp_path: Path) -> Path:
    path = tmp_path / "app"
    path.mkdir()
    return path


def test_no_recovery_op_runs_in_an_engine_without_the_engine_lock(ald: Path) -> None:
    _, jd, name = journalled(ald)
    (jd / "s0-j1.part").write_bytes(b"torn")
    rig = Rig(Engine())
    for op, params in (
        ("recover_list", {"app_local_data": str(ald)}),
        ("recover_try", {"app_local_data": str(ald), "journal_dir": str(jd), "name": name}),
        ("recover_act", {"app_local_data": str(ald), "journal_dir": str(jd), "name": name, "action": "keep"}),
    ):
        reply = rig.send(op, params)
        assert not reply["ok"], reply
        assert reply["error"]["key"] == "engine.no_engine_lock"
    assert sorted(p.name for p in jd.iterdir()) == ["s0-j1.part", "s1-j7.open"], "an op without the lock touched files"


def test_the_listing_removes_a_part_and_names_each_open_journal(ald: Path) -> None:
    ledger, jd, name = journalled(ald)
    (jd / "s0-j1.part").write_bytes(b"torn")
    reply = Rig(held(ald)).send("recover_list", {"app_local_data": str(ald)})
    assert reply["ok"], reply
    result = reply["result"]
    assert result["parts_removed"] == 1
    assert result["unlisted"] == []
    [j] = result["journals"]
    assert (j["journal_dir"], j["name"], j["readable"], j["workspace_key"], j["lineage"]) == (
        str(jd),
        name,
        True,
        "k1",
        "lin1",
    )
    assert {(f["path"].rpartition(os.sep)[2], f["created"]) for f in j["files"]} == {
        ("main.bean", False),
        ("prices.bean", True),
    }
    assert not (jd / "s0-j1.part").exists()
    assert (ledger / "main.bean").read_bytes() == POST, "the listing wrote a ledger file"


def test_a_try_stops_at_the_created_path_with_what_stands_there_then_delete_it_and_retry_resolves(ald: Path) -> None:
    ledger, jd, name = journalled(ald)
    rig = Rig(held(ald))
    base = {"app_local_data": str(ald), "journal_dir": str(jd), "name": name}
    first = rig.send("recover_try", base)
    assert first["ok"], first
    out = first["result"]
    assert (out["outcome"], out["cause"]) == ("stopped", "created_path_taken")
    assert first["decision"] == {
        "table": "engine.recovery",
        "version": 3,
        "inputs": {"cause": "created_path_taken"},
        "output": "stopped",
    }
    seen = {i["path"].rpartition(os.sep)[2]: i for i in out["inspection"]}
    assert seen["prices.bean"]["now"] == {"kind": "file", "sha256": sha(b"p\n"), "size": 2}
    assert seen["prices.bean"]["backup"] is None, "S0071 r2: a created file has no backup"
    assert seen["main.bean"]["backup"] == os.path.join(
        os.path.realpath(ald), "local", "k1", "backups", name, "0-main.bean"
    ), "S0090: the backup's path"
    assert (ledger / "main.bean").read_bytes() == PRE, "the other file was not undone"
    wrong = rig.send("recover_act", {**base, "action": "delete_created", "file": out["path"], "sha256": sha(b"x")})
    assert wrong["result"]["outcome"] == "refused"
    assert wrong["result"]["reason"] == "changed"
    assert (ledger / "prices.bean").exists()
    done = rig.send("recover_act", {**base, "action": "delete_created", "file": out["path"], "sha256": sha(b"p\n")})
    assert done["result"] == {"outcome": "done", "reason": None, "path": None, "detail": None, "errno": None}
    assert not (ledger / "prices.bean").exists()
    again = rig.send("recover_try", base)
    assert again["result"]["outcome"] == "resolved", again
    assert sorted(p.name for p in jd.iterdir()) == ["s1-j7.resolved"]


def test_keep_and_delete_the_kept_copy_on_the_real_disk(ald: Path) -> None:
    ledger, jd, name = journalled(ald)
    kept = ledger / "main.bean.kept-s1-j7"
    kept.write_bytes(b"the editor's\n")
    rig = Rig(held(ald))
    base = {"app_local_data": str(ald), "journal_dir": str(jd), "name": name}
    out = rig.send("recover_try", base)["result"]
    assert (out["outcome"], out["cause"]) == ("stopped", "kept_copy")
    main = next(i for i in out["inspection"] if i["path"].endswith(os.sep + "main.bean"))
    assert [(k["name"], k["seen"]["sha256"]) for k in main["kept"]] == [(kept.name, sha(b"the editor's\n"))]
    act = {**base, "action": "delete_kept", "file": main["path"], "kept": kept.name, "sha256": sha(b"the editor's\n")}
    assert rig.send("recover_act", act)["result"]["outcome"] == "done"
    assert not kept.exists()
    keep = rig.send("recover_act", {**base, "action": "keep"})
    assert keep["result"]["outcome"] == "done", keep
    assert sorted(p.name for p in jd.iterdir()) == ["s1-j7.kept"]
    assert (ledger / "main.bean").read_bytes() == POST, "Keep wrote a ledger file"


@pytest.mark.parametrize(
    "params",
    [
        {"action": "delete_kept", "file": "/x/main.bean", "sha256": "0" * 64},  # no `kept`
        {"action": "delete_created", "file": "/x/prices.bean"},  # no `sha256`
        {"action": "delete_created", "sha256": "0" * 64},  # no `file`
    ],
)
def test_an_action_without_what_it_needs_is_refused(ald: Path, params: dict[str, Any]) -> None:
    _, jd, name = journalled(ald)
    reply = Rig(held(ald)).send(
        "recover_act", {"app_local_data": str(ald), "journal_dir": str(jd), "name": name, **params}
    )
    assert not reply["ok"]
    assert reply["error"]["key"] == "protocol.invalid_params"


@pytest.mark.parametrize("where", ["ledger", "local", "key", "other_app"])
def test_no_op_works_in_a_folder_that_is_not_one_of_the_apps_journals(ald: Path, tmp_path: Path, where: str) -> None:
    ledger, jd, name = journalled(ald)
    other = tmp_path / "other" / "local" / "k1" / "journal"
    other.mkdir(parents=True)
    (other / f"{name}.open").write_bytes((jd / f"{name}.open").read_bytes())
    folder = {
        "ledger": str(ledger),
        "local": str(jd.parent.parent),
        "key": str(jd.parent),
        "other_app": str(other),
    }[where]
    rig = Rig(held(ald))
    for op, extra in (("recover_try", {}), ("recover_act", {"action": "keep"})):
        reply = rig.send(op, {"app_local_data": str(ald), "journal_dir": folder, "name": name, **extra})
        assert not reply["ok"], reply
        assert reply["error"]["key"] == "protocol.invalid_params"
    assert (other / f"{name}.open").exists()
    assert (jd / f"{name}.open").exists()
    assert (ledger / "main.bean").read_bytes() == POST


def test_no_op_works_in_an_app_folder_other_than_the_engine_locks(ald: Path, tmp_path: Path) -> None:
    """Red team r1 R1-2: the app's machine-local folder is the one the engine lock lives under, whatever the request
    names: another tree laid out as the app's is refused before anything there is read, made or removed."""
    other = tmp_path / "elsewhere" / "app"
    other.mkdir(parents=True)
    ledger, jd, name = journalled(other)
    (jd / "s0-j1.part").write_bytes(b"torn")
    rig = Rig(held(ald))
    base = {"app_local_data": str(other), "journal_dir": str(jd), "name": name}
    for op, params in (
        ("recover_list", {"app_local_data": str(other)}),
        ("recover_try", base),
        ("recover_act", {**base, "action": "keep"}),
        (
            "recover_act",
            {**base, "action": "delete_created", "file": str(ledger / "prices.bean"), "sha256": sha(b"p\n")},
        ),
    ):
        reply = rig.send(op, params)
        assert not reply["ok"], reply
        assert reply["error"]["key"] == "protocol.invalid_params", reply
    assert sorted(p.name for p in jd.iterdir()) == ["s0-j1.part", "s1-j7.open"]
    assert (ledger / "prices.bean").read_bytes() == b"p\n"
    assert not (other / "locks").exists(), "a lock folder was made in the other tree"


@pytest.mark.parametrize("spelling", ["missing", "dot_dot", "relative"])
def test_an_app_folder_that_does_not_resolve_is_refused(ald: Path, spelling: str) -> None:
    """Mutant `e-ald-unresolved-accepted`: a folder that is not there, or a spelling that cannot be resolved, is not
    the engine lock's folder."""
    journalled(ald)
    given = {"missing": str(ald / "gone"), "dot_dot": f"{ald}/../{ald.name}", "relative": "app"}[spelling]
    reply = Rig(held(ald)).send("recover_list", {"app_local_data": given})
    assert not reply["ok"], reply
    assert reply["error"]["key"] == "protocol.invalid_params", reply


def test_the_app_folder_named_through_a_link_is_the_engine_locks(ald: Path, tmp_path: Path) -> None:
    """Both are resolved before they are compared: the same folder by another spelling is accepted."""
    _, jd, _ = journalled(ald)
    (jd / "s0-j1.part").write_bytes(b"torn")
    link = tmp_path / "app-link"
    link.symlink_to(ald, target_is_directory=True)
    reply = Rig(held(ald)).send("recover_list", {"app_local_data": str(link)})
    assert reply["ok"], reply
    assert reply["result"]["parts_removed"] == 1


@pytest.mark.parametrize("link", ["key", "journal"])
def test_a_try_through_a_linked_key_or_journal_folder_is_refused_path_moved(ald: Path, link: str) -> None:
    """Red team r1 R1-1: a key folder (or a journal folder) in `local/` that is a link to another key's journal
    resolves elsewhere; the try and its inspection open the folder through the path guard, so they stop
    (`path_moved`) and touch nothing there."""
    ledger, jd, name = journalled(ald)
    local = jd.parent.parent
    if link == "key":
        (local / "evil").symlink_to(local / "k1", target_is_directory=True)
    else:
        (local / "evil").mkdir()
        (local / "evil" / "journal").symlink_to(jd, target_is_directory=True)
    rig = Rig(held(ald))
    out = rig.send(
        "recover_try", {"app_local_data": str(ald), "journal_dir": str(local / "evil" / "journal"), "name": name}
    )
    assert out["ok"], out
    result = out["result"]
    assert (result["outcome"], result["cause"], result["inspection"]) == ("stopped", "path_moved", None), result
    assert sorted(p.name for p in jd.iterdir()) == ["s1-j7.open"]
    assert (ledger / "main.bean").read_bytes() == POST, "a try through a link undid the other key's save"
    assert (ledger / "prices.bean").exists()


def test_the_listing_names_a_linked_journal_folder_holding_an_open_record_and_writes_nothing_through_it(
    ald: Path, tmp_path: Path
) -> None:
    """S0077 (BL-0193), on the real disk through the op: the journal folder moved away and a link put in its place.
    The listing reads no record through the link and removes no `.part` there; it names the link (`linked`), which
    blocks every open until the real folder is back."""
    ledger, jd, name = journalled(ald)
    (jd / "s0-j1.part").write_bytes(b"torn")
    link = ald / "local" / "k1" / "journal"
    moved = tmp_path / "elsewhere"
    os.rename(link, moved)
    link.symlink_to(moved, target_is_directory=True)
    reply = Rig(held(ald)).send("recover_list", {"app_local_data": str(ald)})
    assert reply["ok"], reply
    result = reply["result"]
    assert (result["journals"], result["parts_removed"]) == ([], 0)
    [u] = result["unlisted"]
    assert (u["folder"].endswith(os.path.join(os.sep, "local", "k1", "journal")), u["errno"], u["linked"]) == (
        True,
        None,
        True,
    )
    assert sorted(p.name for p in moved.iterdir()) == ["s0-j1.part", f"{name}.open"]
    assert (ledger / "main.bean").read_bytes() == POST


def test_the_listing_names_a_linked_backups_folder_beside_an_open_record_and_lists_no_try(
    ald: Path, tmp_path: Path
) -> None:
    """S0077 red team M1, on the real disk: the backups moved away and a link put in their place. The try would stop
    `backup_bad` with the backups whole; the listing instead names the link and lists no journal to try."""
    ledger, _, _ = journalled(ald)
    bd = ald / "local" / "k1" / "backups"
    moved = tmp_path / "elsewhere_b"
    os.rename(bd, moved)
    bd.symlink_to(moved, target_is_directory=True)
    reply = Rig(held(ald)).send("recover_list", {"app_local_data": str(ald)})
    assert reply["ok"], reply
    result = reply["result"]
    assert result["journals"] == []
    [u] = result["unlisted"]
    assert (u["folder"].endswith(os.path.join(os.sep, "local", "k1", "backups")), u["errno"], u["linked"]) == (
        True,
        None,
        True,
    )
    assert (ledger / "main.bean").read_bytes() == POST


# -- the gap: an engine whose lock another process holds ---------------------------------------------------------


class Replies:
    def __init__(self, proc: subprocess.Popen[bytes]) -> None:
        self._lines: list[dict[str, Any]] = []
        self._got = threading.Condition()
        assert proc.stdout is not None
        threading.Thread(target=self._pump, args=(proc.stdout,), daemon=True).start()

    def _pump(self, out: Any) -> None:
        for line in out:
            with self._got:
                self._lines.append(json.loads(line))
                self._got.notify_all()

    def wait(self, n: int, timeout: float = DEADLINE) -> bool:
        with self._got:
            return self._got.wait_for(lambda: len(self._lines) >= n, timeout)

    def __getitem__(self, i: int) -> dict[str, Any]:
        return self._lines[i]


def test_the_listing_waits_for_an_earlier_sessions_engine_to_let_the_engine_lock_go(ald: Path) -> None:
    """BL-0151's gap: the sidecar's own wait can miss an engine of an earlier session between its handshake reply and
    its `flock`. Recovery runs in an engine that takes the lock before it reads its next request, so while another
    process holds the lock the listing is not answered and the `.part` is still there; once it lets go, the listing
    runs."""
    if sys.platform == "win32":
        raise pytest.skip.Exception(FLOCK_HOLDER)
    import fcntl  # POSIX only

    _, jd, _ = journalled(ald)
    (jd / "s0-j1.part").write_bytes(b"torn")
    lock = ald / "locks" / "engine.lock"
    lock.parent.mkdir(exist_ok=True)
    fd = os.open(lock, os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)  # an engine of an earlier session holds it
    proc = subprocess.Popen(  # noqa: S603 (this interpreter running the engine under test)
        [sys.executable, "-I", "-m", "ledger_engine", "--engine-lock", str(lock), "--app-folder-id", folder_id(ald)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    try:
        replies = Replies(proc)
        assert proc.stdin is not None
        for rid, op, params in ((1, "handshake", {}), (2, "recover_list", {"app_local_data": str(ald)})):
            proc.stdin.write(json.dumps({"v": 7, "id": rid, "op": op, "params": params}).encode() + b"\n")
        proc.stdin.flush()
        assert replies.wait(1), "the handshake was not answered"
        assert replies[0]["ok"]
        assert not replies.wait(2, timeout=1.0), "the listing ran while another process held the engine lock"
        assert (jd / "s0-j1.part").exists(), "the `.part` was removed while another process held the engine lock"
        os.close(fd)  # the earlier engine ends
        fd = -1
        assert replies.wait(2), "the listing was not answered once the lock was free"
        assert replies[1]["ok"], replies[1]
        assert replies[1]["result"]["parts_removed"] == 1
        assert not (jd / "s0-j1.part").exists()
    finally:
        if fd >= 0:
            os.close(fd)
        proc.kill()
        proc.wait()


# -- S0102 (BL-0244; owner, 2026-11-11: "BL-0244 slice in M1a (Recommended)"): the app folder's identity from start --


def test_S0102_each_recovery_op_in_a_replaced_app_folder_is_refused_and_writes_nothing(tmp_path: Path) -> None:
    ald = tmp_path / "app"
    ald.mkdir()
    _, jd, name = journalled(ald)
    rig = Rig(held(ald))
    os.rename(ald, tmp_path / "moved")  # the folder (journals and all) moved away; an empty one put in its place
    ald.mkdir()
    for op, params in (
        ("recover_list", {"app_local_data": str(ald)}),
        ("recover_try", {"app_local_data": str(ald), "journal_dir": str(jd), "name": name}),
        ("recover_act", {"app_local_data": str(ald), "journal_dir": str(jd), "name": name, "action": "keep"}),
    ):
        reply = rig.send(op, params)
        assert not reply["ok"], (op, reply)
        assert reply["error"]["key"] == "engine.app_folder_missing", (op, reply)
    assert os.listdir(ald) == []
    moved = tmp_path / "moved" / "local" / "k1" / "journal"
    assert sorted(p.name for p in moved.iterdir()) == ["s1-j7.open"], "a recovery op wrote in the moved folder"


def test_S0102_the_recovery_ops_in_the_app_folder_of_their_start_run(tmp_path: Path) -> None:
    """Must pass: the listing runs in the folder of the start."""
    ald = tmp_path / "app"
    ald.mkdir()
    journalled(ald)
    reply = Rig(held(ald)).send("recover_list", {"app_local_data": str(ald)})
    assert reply["ok"], reply


def _outcome(rig: Rig, ald: Path, ledger: Path) -> dict[str, Any]:
    params = {
        "app_local_data": str(ald),
        "workspace_key": "k1",
        "session": "s1",
        "job": "j7",
        "targets": [{"path": str(ledger / "main.bean"), "pre": sha(PRE)}],
    }
    return rig.send("save_outcome", params)


def test_S0102_r1_the_outcome_in_a_replaced_app_folder_is_refused(tmp_path: Path) -> None:
    """Round 1, verifier F1 (V2): the save's engine died after its `.open` record; the app folder, record and all, is
    moved away and an empty one put in its place. The outcome syncs and reads the journal folder: in the replacement it
    would find no record and the sidecar would say "not saved", which is false. Refused instead."""
    ald = tmp_path / "app"
    ald.mkdir()
    ledger, _, _ = journalled(ald)
    rig = Rig(held(ald))
    os.rename(ald, tmp_path / "moved")
    (ald / "local" / "k1" / "journal").mkdir(parents=True)
    reply = _outcome(rig, ald, ledger)
    assert not reply["ok"], reply
    assert reply["error"]["key"] == "engine.app_folder_missing"


def test_S0102_r1_the_outcome_in_the_app_folder_of_its_start_reads_the_record(tmp_path: Path) -> None:
    """Must pass: the folder of the start answers with its record."""
    ald = tmp_path / "app"
    ald.mkdir()
    ledger, _, _ = journalled(ald)
    reply = _outcome(Rig(held(ald)), ald, ledger)
    assert reply["ok"], reply
    assert reply["result"]["record"] == "open"


def test_S0102_r1_a_replaced_folder_whose_identity_cannot_be_read_is_refused(tmp_path: Path) -> None:
    """Round 1, verifier V1 and red team F6: a folder put in place of the app folder that may be searched and written
    but not read (0300): its descriptor cannot be opened, so its identity cannot be judged. Fail closed: refused, and
    the `.part` in it is left alone (the check used to let it through and the listing removed it). On Windows the
    folder denies listing to everyone (`icacls`, S0128 round 1, verifier F3): the adapter opens it for traversal only
    and reads its identity there, which is another folder's, so the outcome is the same."""
    ald = tmp_path / "app"
    ald.mkdir()
    start = app_identity(ald)
    rig = Rig(held(ald))
    shutil.rmtree(ald)
    wait_past_a_tick()
    jd = ald / "local" / "k1" / "journal"
    jd.mkdir(parents=True)
    (jd / "s9-j1.part").write_bytes(b"x")
    unreadable = ["icacls", str(ald), "/deny", "*S-1-1-0:(RD)"]
    readable = ["icacls", str(ald), "/remove:d", "*S-1-1-0"]
    if sys.platform == "win32":
        subprocess.run(unreadable, check=True, capture_output=True)  # noqa: S603 (the system's own tool)
        with pytest.raises(PermissionError):
            os.listdir(ald)
        from ledger_engine.fs.this_os import for_this_os

        with for_this_os().open_dir(str(ald)) as d:  # pinned: traversal only, its identity still read
            assert d.identity() != start[:2]
    else:
        os.chmod(ald, 0o300)
    try:
        reply = rig.send("recover_list", {"app_local_data": str(ald)})
    finally:
        if sys.platform == "win32":
            subprocess.run(readable, check=True, capture_output=True)  # noqa: S603
        else:
            os.chmod(ald, 0o700)
    assert not reply["ok"], reply
    assert reply["error"]["key"] == "engine.app_folder_missing"
    assert os.listdir(jd) == ["s9-j1.part"]
