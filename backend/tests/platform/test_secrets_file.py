"""The per-workspace secret store (`app.platform.adapters.secrets_file`; A-email-import B.2 "Secrets", B.5 row
"Secrets", B.7 "Secrets", ER7; ADR-0021 with its amendments of 2026-12-17 and 2026-12-19; L-Workspaces B.2 "Forget's
secrets file"; INV-22, INV-23, INV-25; S1506).

Written from the requirement: each workspace's secrets live in the app folder, `secrets/<key>.env`, owner-only, read
per call and never cached. A workspace's scope reads only its own file, never another's and never the app's own
`app.env`. A change replaces the file whole (never torn), leaves every other file byte-identical, and a failure before
the new file is in place leaves the old bytes. Changing a rule's sign-in drops nothing (T12): the old sign-in's password
is found again when the rule goes back. Fail closed (INV-22): a file or folder that is not exactly ours (a link,
damaged, newer, unreadable, changeable by another account) refuses every change and resolves nothing.
`remove_workspace(key)` removes exactly `secrets/<key>.env` of a well-formed key, as an entry (a link itself, never
its target). Every folder is the test's own (INV-24); every value is invented (INV-23).
"""

from __future__ import annotations

import errno
import os
import stat
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from app.domain.text import Secret
from app.platform.adapters.app_files import ReplaceFailedError, replace_app_file
from app.platform.adapters.app_folder import AppFolder
from app.platform.adapters.secrets_file import SECRETS_FOLDER, SecretStore
from app.platform.secrets import (
    MAX_ENTRIES,
    Cleared,
    Damaged,
    Listing,
    NotSaved,
    Saved,
    SignIn,
    Unavailable,
    parse,
    sign_in,
)

pytestmark = [pytest.mark.cap("CAP-WS-SECRETS")]
posix_only = pytest.mark.skipif(sys.platform == "win32", reason="POSIX modes and links (the Windows form: S1506 D8)")

A = "0123456789abcdef"
B = "fedcba9876543210"  # privacy-scan: allow secret-entropy (an invented workspace key)
MAIL = SignIn("imap.example.org", 993, "someone")
MOVED = SignIn("imap.example.net", 993, "someone")
PW = "pw-invented-one"
PW2 = "pw-invented-two"


@pytest.fixture
def app(tmp_path: Path) -> AppFolder:
    folder = tmp_path / "app-local-data"
    folder.mkdir(mode=0o700)
    return AppFolder.of(folder)


@pytest.fixture
def store(app: AppFolder) -> SecretStore:
    return SecretStore(app)


def folder_of(app: AppFolder) -> Path:
    return app.path / SECRETS_FOLDER


def snapshot(root: Path) -> dict[str, bytes | str]:
    """Every entry under `root` with its bytes (a link: its target's text)."""
    out: dict[str, bytes | str] = {}
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        for name in dirnames + filenames:
            p = Path(dirpath) / name
            rel = p.relative_to(root).as_posix()  # one separator on every OS (CI on S1506's landing, Windows)
            if p.is_symlink():
                out[rel] = "link:" + os.readlink(p)
            elif p.is_file():
                out[rel] = p.read_bytes()
            else:
                out[rel] = "folder"
    return out


def saved(store: SecretStore, key: str, s: SignIn, value: str) -> None:
    assert store.scope(key).set_password(s, Secret(value)) == Saved()


def found(store: SecretStore, key: str, s: SignIn) -> str | Unavailable | None:
    got = store.scope(key).password(s)
    return got.reveal() if isinstance(got, Secret) else got


# --- what is kept and where -------------------------------------------------------------------------------------------


def test_a_password_is_kept_and_found_by_its_sign_in(store: SecretStore) -> None:
    assert found(store, A, MAIL) is None
    assert store.scope(A).status(MAIL) == "needed"
    saved(store, A, MAIL, PW)
    assert found(store, A, MAIL) == PW
    assert store.scope(A).status(MAIL) == "saved"
    assert found(store, A, MOVED) is None


@posix_only
def test_the_folder_and_the_file_are_owner_only(store: SecretStore, app: AppFolder) -> None:
    saved(store, A, MAIL, PW)
    assert stat.S_IMODE(folder_of(app).stat().st_mode) == 0o700
    assert stat.S_IMODE((folder_of(app) / f"{A}.env").stat().st_mode) == 0o600


def test_a_change_leaves_every_other_file_byte_identical(store: SecretStore, app: AppFolder) -> None:
    saved(store, B, MAIL, PW2)
    (app.path / "workspaces.json").write_bytes(b'{"format": 1}\n')
    (folder_of(app) / "app.env").write_bytes(b'AI_KEY="ai-invented"\n')
    before = snapshot(app.path)
    saved(store, A, MAIL, PW)
    assert store.scope(A).clear_password(MAIL) == Cleared(was_there=True)
    after = snapshot(app.path)
    del after[f"{SECRETS_FOLDER}/{A}.env"]
    assert after == before


def test_a_change_to_one_sign_in_keeps_the_others(store: SecretStore) -> None:
    saved(store, A, MAIL, PW)
    saved(store, A, MOVED, PW2)
    saved(store, A, MAIL, "pw-invented-new")
    assert (found(store, A, MAIL), found(store, A, MOVED)) == ("pw-invented-new", PW2)
    assert store.scope(A).clear_password(MOVED) == Cleared(was_there=True)
    assert (found(store, A, MAIL), found(store, A, MOVED)) == ("pw-invented-new", None)
    assert store.scope(A).clear_password(MOVED) == Cleared(was_there=False)


def test_rules_on_one_sign_in_share_its_password(store: SecretStore) -> None:
    """Q16: four alert rules that read one mailbox, each with the server written its own way, find one password, and a
    change made for one of them is the change for all."""
    spellings = ["imap.example.org", "IMAP.example.org", "imap.example.org.", "Imap.Example.Org"]
    rules = [r for s in spellings if (r := sign_in(s, 993, "someone")) is not None]
    assert rules == [MAIL] * 4
    saved(store, A, rules[2], PW)
    assert [found(store, A, r) for r in rules] == [PW] * 4
    saved(store, A, rules[0], PW2)
    assert [found(store, A, r) for r in rules] == [PW2] * 4


def test_a_rule_moved_to_another_server_and_back_drops_nothing(store: SecretStore) -> None:
    """T12: the rule's sign-in changes, nothing is renamed or dropped; Undo of the move finds the old password."""
    saved(store, A, MAIL, PW)
    assert found(store, A, MOVED) is None  # the moved rule needs its password
    assert found(store, A, MAIL) == PW  # Undo: found again
    assert store.scope(A).listing() == Listing(sign_ins=(MAIL,), names=())


def test_names_resolve_by_name_and_the_listing_has_no_value(store: SecretStore, app: AppFolder) -> None:
    folder_of(app).mkdir(mode=0o700)
    (folder_of(app) / f"{A}.env").write_bytes(b'IMAP_USER="someone"\nimap ["imap.example.org",993,"someone"]="pw-x"\n')
    got = store.scope(A).named("IMAP_USER")
    assert isinstance(got, Secret)
    assert got.reveal() == "someone"
    assert store.scope(A).named("OTHER") is None
    listing = store.scope(A).listing()
    assert listing == Listing(sign_ins=(MAIL,), names=("IMAP_USER",))
    assert "pw-x" not in repr(listing)
    saved(store, A, MOVED, PW)  # a change keeps the names
    assert store.scope(A).listing() == Listing(sign_ins=(MOVED, MAIL), names=("IMAP_USER",))


def test_every_read_is_of_the_file_now(store: SecretStore, app: AppFolder) -> None:
    saved(store, A, MAIL, PW)
    path = folder_of(app) / f"{A}.env"
    path.write_bytes(path.read_bytes().replace(PW.encode(), b"pw-changed-by-hand"))
    assert found(store, A, MAIL) == "pw-changed-by-hand"
    path.unlink()
    assert found(store, A, MAIL) is None


# --- scopes -----------------------------------------------------------------------------------------------------------


def test_a_workspace_scope_never_reads_another_workspace(store: SecretStore, app: AppFolder) -> None:
    saved(store, B, MAIL, PW2)
    (folder_of(app) / "app.env").write_bytes(b'AI_KEY="ai-invented"\nIMAP_USER="x"\n')
    assert found(store, A, MAIL) is None
    assert store.scope(A).named("AI_KEY") is None
    assert store.scope(A).named("IMAP_USER") is None
    assert store.scope(A).listing() == Listing(sign_ins=(), names=())


@pytest.mark.parametrize(
    "key",
    [
        "app",
        "../app",
        "0123456789ABCDEF",
        "0123456789abcde",
        "0123456789abcdef0",  # privacy-scan: allow secret-entropy (an invented key)
        "",
        "a/b",
    ],
)
def test_only_a_workspace_key_names_a_scope(store: SecretStore, key: str) -> None:
    with pytest.raises(ValueError, match="key"):
        store.scope(key)
    with pytest.raises(ValueError, match="key"):
        store.remove_workspace(key)


# --- fail closed ------------------------------------------------------------------------------------------------------


def _file(app: AppFolder, key: str, data: bytes) -> Path:
    folder_of(app).mkdir(mode=0o700, exist_ok=True)
    path = folder_of(app) / f"{key}.env"
    path.write_bytes(data)
    return path


@pytest.mark.parametrize(
    ("data", "why"),
    [
        (b"not the format\n", "damaged"),
        (b"# finzytrack-secrets format 2\nX\n", "newer"),
        (b'A="1"\nA="2"\n', "damaged"),
    ],
)
def test_a_file_not_ours_refuses_every_change_and_resolves_nothing(
    store: SecretStore, app: AppFolder, data: bytes, why: str
) -> None:
    path = _file(app, A, data)
    scope = store.scope(A)
    assert scope.password(MAIL) == Unavailable(why)  # type: ignore[arg-type]
    assert scope.named("A") == Unavailable(why)  # type: ignore[arg-type]
    assert scope.status(MAIL) == Unavailable(why)  # type: ignore[arg-type]
    assert scope.listing() == Unavailable(why)  # type: ignore[arg-type]
    assert scope.set_password(MAIL, Secret(PW)) == NotSaved(why)  # type: ignore[arg-type]
    assert scope.clear_password(MAIL) == NotSaved(why)  # type: ignore[arg-type]
    assert path.read_bytes() == data
    assert sorted(p.name for p in folder_of(app).iterdir()) == [f"{A}.env"]  # no temporary left


@posix_only
def test_a_file_another_account_may_change_is_refused(store: SecretStore, app: AppFolder) -> None:
    saved(store, A, MAIL, PW)
    path = folder_of(app) / f"{A}.env"
    path.chmod(0o666)
    before = path.read_bytes()
    assert found(store, A, MAIL) == Unavailable("shared")
    assert store.scope(A).set_password(MAIL, Secret(PW2)) == NotSaved("shared")
    assert path.read_bytes() == before


@posix_only
@pytest.mark.skipif(getattr(os, "geteuid", lambda: 1)() == 0, reason="root reads any file")
def test_an_unreadable_file_is_unreadable(store: SecretStore, app: AppFolder) -> None:
    saved(store, A, MAIL, PW)
    path = folder_of(app) / f"{A}.env"
    path.chmod(0o000)
    try:
        assert found(store, A, MAIL) == Unavailable("unreadable")
        assert store.scope(A).set_password(MAIL, Secret(PW2)) == NotSaved("unreadable")
    finally:
        path.chmod(0o600)
    assert found(store, A, MAIL) == PW


@posix_only
def test_a_link_at_the_file_is_never_read_or_written_through(
    store: SecretStore, app: AppFolder, tmp_path: Path
) -> None:
    target = tmp_path / "elsewhere.env"
    target.write_bytes(b'imap ["imap.example.org",993,"someone"]="pw-planted"\n')
    folder_of(app).mkdir(mode=0o700)
    (folder_of(app) / f"{A}.env").symlink_to(target)
    assert found(store, A, MAIL) == Unavailable("damaged")
    assert store.scope(A).set_password(MAIL, Secret(PW)) == NotSaved("damaged")
    assert target.read_bytes() == b'imap ["imap.example.org",993,"someone"]="pw-planted"\n'
    assert (folder_of(app) / f"{A}.env").is_symlink()


@posix_only
def test_a_link_at_the_folder_is_never_entered(store: SecretStore, app: AppFolder, tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / f"{A}.env").write_bytes(b'imap ["imap.example.org",993,"someone"]="pw-planted"\n')
    folder_of(app).symlink_to(elsewhere, target_is_directory=True)
    before = snapshot(elsewhere)
    assert found(store, A, MAIL) == Unavailable("damaged")
    assert store.scope(A).set_password(MAIL, Secret(PW)) == NotSaved("damaged")
    assert store.scope(B).set_password(MAIL, Secret(PW)) == NotSaved("damaged")
    with pytest.raises(OSError):  # noqa: PT011 (the system's own error: a link at the folder)
        store.remove_workspace(A)
    assert snapshot(elsewhere) == before


def test_a_folder_at_the_files_name_is_damaged(store: SecretStore, app: AppFolder) -> None:
    (folder_of(app) / f"{A}.env").mkdir(parents=True)
    assert found(store, A, MAIL) == Unavailable("damaged")
    assert store.scope(A).set_password(MAIL, Secret(PW)) == NotSaved("damaged")


# --- failures of the write --------------------------------------------------------------------------------------------


def _failing(replaced: bool) -> Callable[..., None]:
    def replace(app: AppFolder, name: str, data: bytes, *, folder: str | None = None) -> None:
        if replaced:
            replace_app_file(app, name, data, folder=folder)
        raise ReplaceFailedError(errno.EIO, replaced=replaced)

    return replace


def test_a_failed_replace_keeps_the_old_bytes(app: AppFolder) -> None:
    saved(SecretStore(app), A, MAIL, PW)
    before = snapshot(app.path)
    store = SecretStore(app, replace=_failing(replaced=False))
    assert store.scope(A).set_password(MAIL, Secret(PW2)) == NotSaved("write_failed")
    assert store.scope(A).clear_password(MAIL) == NotSaved("write_failed")
    assert snapshot(app.path) == before
    assert found(store, A, MAIL) == PW


def test_a_failed_folder_sync_is_answered_saved(app: AppFolder) -> None:
    """The new file is in place; whether it survives a power loss is not known (as S0182 and S0323)."""
    store = SecretStore(app, replace=_failing(replaced=True))
    assert store.scope(A).set_password(MAIL, Secret(PW)) == Saved()
    assert found(store, A, MAIL) == PW


def test_two_writers_keep_both(app: AppFolder) -> None:
    """Two sign-ins saved at once: one lock around each read, change and replace, so neither undoes the other."""
    entered, release = threading.Event(), threading.Event()

    def slow(app_: AppFolder, name: str, data: bytes, *, folder: str | None = None) -> None:
        if not entered.is_set():
            entered.set()
            assert release.wait(10)
        replace_app_file(app_, name, data, folder=folder)

    store = SecretStore(app, replace=slow)
    first = threading.Thread(target=saved, args=(store, A, MAIL, PW))
    first.start()
    assert entered.wait(10)
    second = threading.Thread(target=saved, args=(store, A, MOVED, PW2))
    second.start()
    second.join(0.2)
    assert second.is_alive()  # waits for the first writer's replace
    release.set()
    first.join(10)
    second.join(10)
    assert (found(store, A, MAIL), found(store, A, MOVED)) == (PW, PW2)


# --- remove_workspace -------------------------------------------------------------------------------------------------


def test_remove_workspace_removes_exactly_its_file(store: SecretStore, app: AppFolder) -> None:
    saved(store, A, MAIL, PW)
    saved(store, B, MAIL, PW2)
    (folder_of(app) / "app.env").write_bytes(b'AI_KEY="ai-invented"\n')
    (app.path / "workspaces.json").write_bytes(b'{"format": 1}\n')
    before = snapshot(app.path)
    assert store.remove_workspace(A) is True
    after = snapshot(app.path)
    assert after == {k: v for k, v in before.items() if k != f"{SECRETS_FOLDER}/{A}.env"}
    assert found(store, A, MAIL) is None
    assert store.remove_workspace(A) is False  # nothing there


def test_remove_workspace_with_no_folder_is_nothing_there(store: SecretStore, app: AppFolder) -> None:
    assert store.remove_workspace(A) is False
    assert not folder_of(app).exists()


@posix_only
def test_remove_workspace_removes_a_link_itself_never_its_target(
    store: SecretStore, app: AppFolder, tmp_path: Path
) -> None:
    target = tmp_path / "elsewhere.env"
    target.write_bytes(b"kept\n")
    folder_of(app).mkdir(mode=0o700)
    (folder_of(app) / f"{A}.env").symlink_to(target)
    assert store.remove_workspace(A) is True
    assert not (folder_of(app) / f"{A}.env").is_symlink()
    assert target.read_bytes() == b"kept\n"


def test_remove_workspace_failure_raises_and_touches_nothing_else(store: SecretStore, app: AppFolder) -> None:
    saved(store, B, MAIL, PW2)
    (folder_of(app) / f"{A}.env").mkdir()  # a folder at the name: not removed
    (folder_of(app) / f"{A}.env" / "inside").write_bytes(b"x")
    before = snapshot(app.path)
    with pytest.raises(OSError):  # noqa: PT011 (the system's own error)
        store.remove_workspace(A)
    assert snapshot(app.path) == before


def test_remove_and_set_are_serialised(app: AppFolder) -> None:
    entered, release = threading.Event(), threading.Event()

    def slow(app_: AppFolder, name: str, data: bytes, *, folder: str | None = None) -> None:
        entered.set()
        assert release.wait(10)
        replace_app_file(app_, name, data, folder=folder)

    store = SecretStore(app, replace=slow)
    writer = threading.Thread(target=saved, args=(store, A, MAIL, PW))
    writer.start()
    assert entered.wait(10)
    removed: list[bool] = []
    remover = threading.Thread(target=lambda: removed.append(store.remove_workspace(A)))
    remover.start()
    remover.join(0.2)
    assert remover.is_alive()  # waits for the write
    release.set()
    writer.join(10)
    remover.join(10)
    assert removed == [True]
    assert found(store, A, MAIL) is None


def test_the_store_knows_a_workspace_key_as_the_registry_does() -> None:
    from app.platform.adapters.secrets_file import _KEY  # pyright: ignore[reportPrivateUsage]
    from app.workspaces.format.registry import KEY_PATTERN

    assert f"^{_KEY.pattern}$" == KEY_PATTERN


# --- S1506 round 1 (RT-1, F-5, F-3) -----------------------------------------------------------------------------------


def test_remove_workspace_also_removes_a_crash_leftover_temporary(store: SecretStore, app: AppFolder) -> None:
    """RT-1: a write that died before its rename leaves `<key>.env.part`; Forget removes it too, by its exact name."""
    saved(store, A, MAIL, PW)
    saved(store, B, MAIL, PW2)
    (folder_of(app) / f"{A}.env.part").write_bytes(b'imap ["imap.example.org",993,"someone"]="pw-half"\n')
    (folder_of(app) / f"{B}.env.part").write_bytes(b"other key's leftover\n")
    assert store.remove_workspace(A) is True
    assert sorted(p.name for p in folder_of(app).iterdir()) == [f"{B}.env", f"{B}.env.part"]


def test_remove_workspace_of_a_leftover_alone_answers_removed(store: SecretStore, app: AppFolder) -> None:
    folder_of(app).mkdir(mode=0o700)
    (folder_of(app) / f"{A}.env.part").write_bytes(b"half\n")
    assert store.remove_workspace(A) is True
    assert list(folder_of(app).iterdir()) == []


@posix_only
def test_remove_workspace_removes_a_link_at_the_temporarys_name_itself(
    store: SecretStore, app: AppFolder, tmp_path: Path
) -> None:
    target = tmp_path / "elsewhere.part"
    target.write_bytes(b"kept\n")
    folder_of(app).mkdir(mode=0o700)
    (folder_of(app) / f"{A}.env.part").symlink_to(target)
    assert store.remove_workspace(A) is True
    assert target.read_bytes() == b"kept\n"
    assert list(folder_of(app).iterdir()) == []


def test_a_write_after_remove_workspace_is_refused(store: SecretStore, app: AppFolder) -> None:
    """RT-1, F-5: a call admitted before Forget, whose write comes after it, never writes the file back."""
    saved(store, A, MAIL, PW)
    late = store.scope(A)  # taken before the removal, as an admitted call's
    assert store.remove_workspace(A) is True
    assert late.set_password(MOVED, Secret(PW2)) == NotSaved("removed")
    assert store.scope(A).set_password(MAIL, Secret(PW2)) == NotSaved("removed")
    assert late.clear_password(MAIL) == NotSaved("removed")
    assert not (folder_of(app) / f"{A}.env").exists()
    assert found(store, A, MAIL) is None
    saved(store, B, MAIL, PW2)  # other workspaces write on


def test_remove_workspace_syncs_the_folder(app: AppFolder, monkeypatch: pytest.MonkeyPatch) -> None:
    """F-5: the removal is made durable (the folder synced after its entries are gone)."""
    from app.platform.adapters import app_files

    store = SecretStore(app)
    saved(store, A, MAIL, PW)
    synced: list[object] = []
    if sys.platform == "win32":  # Windows flushes the folder's handle (`windows_files.flush`), never `full_sync`
        from app.platform.adapters import windows_files

        real_flush = windows_files.flush

        def flushing(*args: Any) -> None:
            synced.append(args[1])
            real_flush(*args)

        monkeypatch.setattr(windows_files, "flush", flushing)
    else:
        real = app_files.full_sync

        def recording(fd: int) -> None:
            synced.append(fd)
            real(fd)

        monkeypatch.setattr(app_files, "full_sync", recording)
    assert store.remove_workspace(A) is True
    assert synced, "no folder sync after the removal"


def test_a_change_past_the_entries_bound_is_full_and_writes_nothing(store: SecretStore, app: AppFolder) -> None:
    """F-3: the 257th sign-in is refused by name, nothing written."""
    for n in range(MAX_ENTRIES):
        saved(store, A, SignIn("imap.example.org", 993, f"u{n}"), PW)
    before = (folder_of(app) / f"{A}.env").read_bytes()
    assert store.scope(A).set_password(SignIn("imap.example.org", 993, "u-extra"), Secret(PW)) == NotSaved("full")
    assert (folder_of(app) / f"{A}.env").read_bytes() == before
    saved(store, A, SignIn("imap.example.org", 993, "u0"), PW2)  # a change of a kept one still fits


def test_a_change_past_the_bytes_bound_is_full_and_writes_nothing(store: SecretStore, app: AppFolder) -> None:
    big = Secret("\U0001f600" * 1024)  # 12 bytes each once escaped
    answers = [store.scope(A).set_password(SignIn("imap.example.org", 993, f"u{n}"), big) for n in range(8)]
    assert answers[:5] == [Saved()] * 5
    assert NotSaved("full") in answers
    assert parse((folder_of(app) / f"{A}.env").read_bytes()) != Damaged()


# --- S1506 round 2 (R2-1, R2-2, R2-3) ---------------------------------------------------------------------------------


def test_a_folder_at_the_temporarys_name_never_keeps_the_password_file(store: SecretStore, app: AppFolder) -> None:
    """R2-1 (owner, 2026-12-20: "Small fix (Rec.)"): the password file is removed first, then the temporary, each tried
    whatever the other did; then the folder is synced and the first error raised."""
    saved(store, A, MAIL, PW)
    (folder_of(app) / f"{A}.env.part").mkdir()
    with pytest.raises(OSError):  # noqa: PT011 (the system's own error: a folder at the temporary's name)
        store.remove_workspace(A)
    assert not (folder_of(app) / f"{A}.env").exists()
    assert found(store, A, MAIL) is None


def test_a_folder_at_the_files_name_still_lets_the_temporary_go(store: SecretStore, app: AppFolder) -> None:
    (folder_of(app) / f"{A}.env").mkdir(parents=True)
    (folder_of(app) / f"{A}.env.part").write_bytes(b"half\n")
    with pytest.raises(OSError):  # noqa: PT011
        store.remove_workspace(A)
    assert not (folder_of(app) / f"{A}.env.part").exists()


def test_a_key_is_refused_from_the_start_of_a_removal_that_fails(store: SecretStore, app: AppFolder) -> None:
    """R2-2: no write of the key after `remove_workspace` starts, even when the removal raises."""
    saved(store, A, MAIL, PW)
    late = store.scope(A)
    (folder_of(app) / f"{A}.env.part").mkdir()
    with pytest.raises(OSError):  # noqa: PT011
        store.remove_workspace(A)
    assert late.set_password(MAIL, Secret(PW2)) == NotSaved("removed")
    assert not (folder_of(app) / f"{A}.env").exists()


@posix_only
@pytest.mark.parametrize("there", [True, False])
def test_the_folder_is_synced_after_both_removals(app: AppFolder, monkeypatch: pytest.MonkeyPatch, there: bool) -> None:
    """R2-3: the sync comes after both entries are gone, and also when nothing was there."""
    from app.platform.adapters import app_files

    store = SecretStore(app)
    if there:
        saved(store, A, MAIL, PW)
        (folder_of(app) / f"{A}.env.part").write_bytes(b"half\n")
    else:
        folder_of(app).mkdir(mode=0o700)
    events: list[str] = []
    real_sync, real_unlink = app_files.full_sync, os.unlink

    def sync(fd: int) -> None:
        events.append("sync")
        real_sync(fd)

    def unlink(path: str, *, dir_fd: int | None = None) -> None:
        events.append(f"unlink {path}")
        real_unlink(path, dir_fd=dir_fd)

    monkeypatch.setattr(app_files, "full_sync", sync)
    monkeypatch.setattr(os, "unlink", unlink)
    assert store.remove_workspace(A) is there
    assert events == [f"unlink {A}.env", f"unlink {A}.env.part", "sync"]


@posix_only
def test_the_folder_is_synced_when_the_temporarys_removal_fails(
    app: AppFolder, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R2-1, R2-3: the password file's removal is made durable even when the temporary's removal then fails."""
    from app.platform.adapters import app_files

    store = SecretStore(app)
    saved(store, A, MAIL, PW)
    (folder_of(app) / f"{A}.env.part").mkdir()
    synced: list[int] = []
    real = app_files.full_sync

    def sync(fd: int) -> None:
        synced.append(fd)
        real(fd)

    monkeypatch.setattr(app_files, "full_sync", sync)
    with pytest.raises(OSError):  # noqa: PT011
        store.remove_workspace(A)
    assert len(synced) == 1
    assert not (folder_of(app) / f"{A}.env").exists()
