"""The one read-by-path port (`app.platform.file_read`; shared-layer §4.3; A-import B.3 "Reading a file by path";
BL-0498 part 4; S1500).

Spec: a file is named by its full path; the path must be absolute, name a regular file whose name ends in one of the
operation's extensions, and follow no link out of the file's own folder (a link inside it, and links among the parent
folders, are followed); each refusal says why with one word (`not_absolute`, `missing`, `not_a_file`, `link_out`,
`extension`, `unreadable`, `changed`), before the file is opened where it can be; the reader gets the bytes as they
are, and the read says their sha256; a file that changes while it is read is `changed`; nothing is written beside the
file.
"""

from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any, BinaryIO

import pytest

from app.platform.file_read import FileUnreadable, read_by_path

EXTENSIONS = frozenset({".ofx", ".qfx"})
DATA = b"OFXHEADER:100\r\nDATA:OFXSGML\r\n" + b"x" * 5000


def why(path: str, extensions: frozenset[str] = EXTENSIONS) -> str:
    with pytest.raises(FileUnreadable) as raised, read_by_path(path, extensions) as f:
        f.file.read()
    return raised.value.why


def test_a_regular_file_is_read_with_its_name_and_sha256(tmp_path: Path) -> None:
    p = tmp_path / "March.OFX"  # the extension is compared in any case
    p.write_bytes(DATA)
    before = sorted(tmp_path.iterdir())
    with read_by_path(str(p), EXTENSIONS) as f:
        assert f.file.read() == DATA
    assert (f.name, f.sha256, f.size) == ("March.OFX", hashlib.sha256(DATA).hexdigest(), len(DATA))
    assert sorted(tmp_path.iterdir()) == before  # nothing written beside it


def test_a_relative_path_is_refused(tmp_path: Path) -> None:
    (tmp_path / "a.ofx").write_bytes(DATA)
    assert why("a.ofx") == "not_absolute"
    assert why("./a.ofx") == "not_absolute"


def test_a_missing_file_and_a_missing_folder_are_missing(tmp_path: Path) -> None:
    assert why(str(tmp_path / "none.ofx")) == "missing"
    assert why(str(tmp_path / "no-folder" / "a.ofx")) == "missing"
    assert why(str(tmp_path / "a\x00.ofx")) == "missing"


def test_a_file_of_another_type_is_refused_before_it_is_opened(tmp_path: Path) -> None:
    p = tmp_path / "march.csv"
    p.write_bytes(DATA)
    assert why(str(p)) == "extension"
    assert why(str(tmp_path / "none.pdf")) == "extension"  # before it is even looked for
    assert why(str(tmp_path / "ofx")) == "extension"


def _opens(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Every path the port opens from now on."""
    from app.platform import file_read

    opened: list[str] = []
    real = os.open

    def spy(path: str, flags: int, mode: int = 0o777) -> int:
        opened.append(os.fspath(path))
        return real(path, flags, mode)

    monkeypatch.setattr(file_read.os, "open", spy)
    return opened


def test_a_folder_is_not_a_file_and_is_never_opened(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "dir.ofx").mkdir()
    opened = _opens(monkeypatch)
    assert why(str(tmp_path / "dir.ofx")) == "not_a_file"
    assert opened == []  # V-5: refused from its look, before any open


@pytest.mark.skipif(sys.platform == "win32", reason="no FIFO on Windows")
def test_a_fifo_is_not_a_file_and_is_never_opened(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # V-5: opening a FIFO, even without waiting, releases a writer blocked on it; it is refused from its look
    fifo = tmp_path / "pipe.ofx"
    if sys.platform != "win32":  # the mark skips it there; this tells the type checker
        os.mkfifo(fifo)
    opened = _opens(monkeypatch)
    assert why(str(fifo)) == "not_a_file"
    assert opened == []


@pytest.mark.skipif(sys.platform == "win32", reason="no FIFO on Windows")
def test_a_fifo_put_in_place_after_the_look_does_not_hold_the_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # the race the final open's O_NONBLOCK and fstat guard: a regular file when looked at, a FIFO when opened
    from app.platform import file_read

    fifo = tmp_path / "pipe.ofx"
    if sys.platform != "win32":
        os.mkfifo(fifo)
    regular = os.stat(__file__)

    def as_if_regular(_path: str) -> os.stat_result:  # as if the look had seen a regular file
        return regular

    monkeypatch.setattr(file_read, "_look", as_if_regular)
    assert why(str(fifo)) == "not_a_file"


@pytest.mark.skipif(sys.platform == "win32", reason="links need a privilege on Windows")
def test_a_link_inside_its_folder_is_read(tmp_path: Path) -> None:
    (tmp_path / "real.ofx").write_bytes(DATA)
    (tmp_path / "link.ofx").symlink_to("real.ofx")
    with read_by_path(str(tmp_path / "link.ofx"), EXTENSIONS) as f:
        assert f.file.read() == DATA
    assert f.name == "link.ofx"


@pytest.mark.skipif(sys.platform == "win32", reason="links need a privilege on Windows")
def test_a_link_out_of_its_folder_is_refused(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.ofx").write_bytes(DATA)
    inside = tmp_path / "inside"
    inside.mkdir()
    (inside / "march.ofx").symlink_to(outside / "secret.ofx")
    assert why(str(inside / "march.ofx")) == "link_out"
    # a chain whose first step stays in the folder and whose last leaves it
    (inside / "hop.ofx").symlink_to("march.ofx")
    assert why(str(inside / "hop.ofx")) == "link_out"
    # a link to a folder's file below it is out of the file's folder too
    (inside / "sub").mkdir()
    (inside / "sub" / "deep.ofx").write_bytes(DATA)
    (inside / "down.ofx").symlink_to("sub/deep.ofx")
    assert why(str(inside / "down.ofx")) == "link_out"


@pytest.mark.skipif(sys.platform == "win32", reason="links need a privilege on Windows")
def test_a_link_put_in_place_after_the_look_is_not_followed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # the race the final open guards: the name was a file when looked at, and a link out when opened
    from app.platform import file_read

    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.ofx").write_bytes(DATA)
    (tmp_path / "march.ofx").symlink_to(outside / "secret.ofx")

    def as_if_a_file(path: str) -> str:  # as if the look had seen a regular file
        return path

    monkeypatch.setattr(file_read, "_target", as_if_a_file)
    assert why(str(tmp_path / "march.ofx")) == "link_out"


@pytest.mark.skipif(sys.platform == "win32", reason="links need a privilege on Windows")
def test_a_link_inside_its_folder_named_in_another_case_is_read(tmp_path: Path) -> None:
    # V-6: on a file system that ignores case (macOS by default) the folder may be typed in another case; the link's
    # folder is compared by identity, not by spelling
    real = tmp_path / "Downloads"
    real.mkdir()
    (real / "real.ofx").write_bytes(DATA)
    (real / "link.ofx").symlink_to(real / "real.ofx")  # an absolute link into its very folder
    other = tmp_path / "DOWNLOADS" / "link.ofx"
    if not other.exists():
        pytest.skip("this file system tells case apart")
    with read_by_path(str(other), EXTENSIONS) as f:
        assert f.file.read() == DATA


@pytest.mark.skipif(sys.platform == "win32", reason="links need a privilege on Windows")
def test_a_link_to_a_file_of_another_type_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # S1500 security red team RS-4: the extension rule holds for the link's final target too, before it is opened
    (tmp_path / "notes.txt").write_bytes(DATA)
    (tmp_path / "march.ofx").symlink_to("notes.txt")
    (tmp_path / "hop.ofx").symlink_to("march.ofx")
    opened = _opens(monkeypatch)
    assert why(str(tmp_path / "march.ofx")) == "extension"
    assert why(str(tmp_path / "hop.ofx")) == "extension"  # a chain: its last name counts
    assert opened == []
    (tmp_path / "real.QFX").write_bytes(DATA)
    (tmp_path / "april.ofx").symlink_to("real.QFX")  # another of the operation's types, in any case
    with read_by_path(str(tmp_path / "april.ofx"), EXTENSIONS) as f:
        assert f.file.read() == DATA


@pytest.mark.parametrize(
    "path",
    [
        "\\\\attacker.example\\s\\a.ofx",  # a network share (UNC): the stat alone would connect to it
        "//attacker.example/s/a.ofx",
        "\\\\?\\UNC\\attacker\\s\\a.ofx",  # the long-path prefix
        "\\\\?\\C:\\Users\\me\\a.ofx",
        "\\\\.\\pipe\\x.ofx",  # a device: a named pipe
        "\\\\attacker@SSL@443\\dav\\a.ofx",  # WebDAV
        "\\/attacker/s/a.ofx",
        "C:\\Users\\me\\a.txt:b.ofx",  # an alternate data stream of another file
        "C:\\Users\\me\\a.ofx:stream.ofx",
        "C:\\Users\\me\\NUL.ofx",  # a reserved device name, with any extension
        "C:\\Users\\me\\NUL.tar.ofx",  # its first part counts (verifier V3-4's device-last-dot)
        "C:\\Users\\me\\com1.ofx",
        "C:\\Users\\me\\Con .ofx",
    ],
)
def test_a_windows_network_device_or_stream_path_is_refused_before_any_system_call(
    path: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # S1500 security red team RS-2: on Windows such a path is "absolute", and touching it can send the user's
    # credentials to another host or open a device; it is refused from its text alone
    from app.platform import file_read

    monkeypatch.setattr(file_read, "_windows", lambda: True)
    touched: list[str] = []

    def no_call(*args: object, **kwargs: object) -> object:
        touched.append(str(args[0]))
        raise AssertionError

    for name in ("lstat", "stat", "open"):
        monkeypatch.setattr(file_read.os, name, no_call)
    assert why(path) == "not_local"
    assert touched == []


@pytest.mark.parametrize("path", ["C:\\Users\\me\\march.ofx", "Z:\\statements\\march.ofx", "D:/x/con-ed.ofx"])
def test_a_windows_drive_path_is_not_refused_as_not_local(path: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.platform import file_read

    monkeypatch.setattr(file_read, "_windows", lambda: True)
    assert why(path) != "not_local"  # a mapped network drive is the user's own choice


@pytest.mark.skipif(sys.platform == "win32", reason="a colon is no character of a name on Windows")
def test_a_colon_is_a_character_of_a_name_on_posix(tmp_path: Path) -> None:
    # the Windows rule is Windows's: on macOS and Linux a colon is a character of a name
    p = tmp_path / "a:b.ofx"
    p.write_bytes(DATA)
    with read_by_path(str(p), EXTENSIONS) as f:
        assert f.file.read() == DATA


@pytest.mark.skipif(sys.platform == "win32", reason="links need a privilege on Windows")
def test_a_dangling_link_is_missing(tmp_path: Path) -> None:
    (tmp_path / "gone.ofx").symlink_to("nowhere.ofx")
    assert why(str(tmp_path / "gone.ofx")) == "missing"


@pytest.mark.skipif(sys.platform == "win32", reason="links need a privilege on Windows")
def test_a_linked_parent_folder_is_followed(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    (real / "march.ofx").write_bytes(DATA)
    (tmp_path / "alias").symlink_to(real)
    with read_by_path(str(tmp_path / "alias" / "march.ofx"), EXTENSIONS) as f:
        assert f.file.read() == DATA


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0, reason="permissions need a non-root POSIX user")
def test_a_file_without_read_permission_is_unreadable(tmp_path: Path) -> None:
    p = tmp_path / "locked.ofx"
    p.write_bytes(DATA)
    p.chmod(0)
    try:
        assert why(str(p)) == "unreadable"
    finally:
        p.chmod(0o600)


def test_a_file_that_changes_while_it_is_read_is_changed(tmp_path: Path) -> None:
    p = tmp_path / "march.ofx"
    p.write_bytes(DATA)

    def read_while_it_grows() -> None:
        with read_by_path(str(p), EXTENSIONS) as f:
            f.file.read()
            with p.open("ab") as more:
                more.write(b"more")

    with pytest.raises(FileUnreadable) as raised:
        read_while_it_grows()
    assert raised.value.why == "changed"


# --- the operation's head check (S1500 security red team RS-1) --------------------------------------------------------


def test_the_head_check_runs_before_the_file_is_hashed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.platform import file_read

    p = tmp_path / "march.ofx"
    p.write_bytes(DATA)
    hashed: list[int] = []
    real = hashlib.sha256

    def spy() -> Any:
        hashed.append(1)
        return real()

    monkeypatch.setattr(file_read, "hashlib", SimpleNamespace(sha256=spy))  # the port's own hashlib only

    class NotOurs(Exception):
        pass

    def refuse(file: BinaryIO) -> None:
        assert file.read(4) == DATA[:4]
        raise NotOurs

    with pytest.raises(NotOurs), read_by_path(str(p), EXTENSIONS, head=refuse):
        pass
    assert hashed == []  # refused from its head: no hash pass, no whole read

    def peek(file: BinaryIO) -> None:
        file.read(100)

    with read_by_path(str(p), EXTENSIONS, head=peek) as f:
        assert f.file.read() == DATA  # the reader starts at the file's start
    assert (f.sha256, hashed) == (real(DATA).hexdigest(), [1])  # the hash is of the whole file


def test_a_head_check_whose_read_fails_is_unreadable(tmp_path: Path) -> None:
    # V3-4: an I/O error while the head is read is the port's `unreadable`, never another exception
    p = tmp_path / "march.ofx"
    p.write_bytes(DATA)

    def broken(_file: BinaryIO) -> None:
        raise OSError(5, "I/O error")

    with pytest.raises(FileUnreadable) as raised, read_by_path(str(p), EXTENSIONS, head=broken):
        pass
    assert raised.value.why == "unreadable"


@pytest.mark.skipif(sys.platform == "win32", reason="the link texts here are Windows paths written on POSIX")
@pytest.mark.parametrize(
    "target",
    [
        "\\\\attacker.example\\s\\a.ofx",
        "//attacker.example/s/a.ofx",
        "\\\\?\\UNC\\attacker\\s\\a.ofx",
        "\\??\\UNC\\attacker\\s\\a.ofx",
        "\\\\.\\pipe\\x.ofx",
        "C:\\Users\\me\\a.txt:b.ofx",
    ],
)
def test_a_windows_link_to_a_share_is_refused_from_its_text_before_it_is_resolved(
    tmp_path: Path, target: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # verifier Q-1: on Windows, resolving a link opens its target, so a planted link to a share would contact the host
    # before `link_out`; the link's text is put to the same rule first
    from app.platform import file_read

    (tmp_path / "march.ofx").symlink_to(target)
    monkeypatch.setattr(file_read, "_windows", lambda: True)
    resolved: list[str] = []

    def no_realpath(path: str, **_kw: object) -> str:
        resolved.append(path)
        raise AssertionError

    monkeypatch.setattr(file_read.os.path, "realpath", no_realpath)
    assert why(str(tmp_path / "march.ofx")) == "not_local"
    assert resolved == []


@pytest.mark.skipif(sys.platform == "win32", reason="the link texts here are Windows paths written on POSIX")
@pytest.mark.parametrize("target", ["C:\\Users\\me\\real.ofx", "\\\\?\\C:\\Users\\me\\real.ofx", "real.ofx"])
def test_a_windows_link_to_a_drive_path_is_not_refused_as_not_local(
    tmp_path: Path, target: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.platform import file_read

    (tmp_path / "march.ofx").symlink_to(target)
    monkeypatch.setattr(file_read, "_windows", lambda: True)
    assert why(str(tmp_path / "march.ofx")) != "not_local"


def _chain(tmp: Path, hops: int, last: str) -> Path:
    """`march.ofx` -> `h1` -> ... -> `h{hops-1}` -> `last`: `hops` links in all, relative texts."""
    names = ["march.ofx", *[f"h{i}" for i in range(1, hops)]]
    for here, there in zip(names, [*names[1:], last], strict=True):
        (tmp / here).symlink_to(there)
    return tmp / "march.ofx"


@pytest.mark.skipif(sys.platform == "win32", reason="the link texts here are Windows paths written on POSIX")
@pytest.mark.parametrize("hops", [1, 2, 3, 40, 41, 63])
def test_a_chain_of_links_ending_at_a_share_is_refused_before_the_resolve(
    tmp_path: Path, hops: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    # verifier V4-2, V4-4 (its probe `test_v4_links.py`): every link of the chain, up to Windows's own 63, is read
    from app.platform import file_read

    p = _chain(tmp_path, hops, "\\\\attacker.example\\s\\a.ofx")
    monkeypatch.setattr(file_read, "_windows", lambda: True)
    resolved: list[str] = []

    def no_realpath(path: str, **_kw: object) -> str:
        resolved.append(path)
        raise AssertionError

    monkeypatch.setattr(file_read.os.path, "realpath", no_realpath)
    assert (why(str(p)), resolved) == ("not_local", [])


@pytest.mark.skipif(sys.platform == "win32", reason="links need a privilege on Windows")
def test_a_chain_of_links_longer_than_windows_follows_is_refused_never_resolved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # V4-2: the text check never stops silently and hands the rest of a chain to the resolve
    from app.platform import file_read

    (tmp_path / "real.ofx").write_bytes(DATA)
    p = _chain(tmp_path, 64, "real.ofx")
    monkeypatch.setattr(file_read, "_windows", lambda: True)
    resolved: list[str] = []

    def no_realpath(path: str, **_kw: object) -> str:
        resolved.append(path)
        raise AssertionError

    monkeypatch.setattr(file_read.os.path, "realpath", no_realpath)
    assert (why(str(p)), resolved) == ("link_out", [])


@pytest.mark.skipif(sys.platform == "win32", reason="links need a privilege on Windows")
def test_a_short_chain_of_links_in_its_folder_is_read_on_windows_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.platform import file_read

    (tmp_path / "real.ofx").write_bytes(DATA)
    p = _chain(tmp_path, 3, "real.ofx")
    monkeypatch.setattr(file_read, "_windows", lambda: True)
    with read_by_path(str(p), EXTENSIONS) as f:
        assert f.file.read() == DATA


def test_a_file_is_read_on_windows_where_set_blocking_refuses_a_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # S1501 (CI on 22295f3f): Windows's `os.set_blocking` serves pipes only and refuses a file (WinError 87); the
    # Windows open sets no O_NONBLOCK, so nothing is reset there
    from app.platform import file_read

    p = tmp_path / "march.ofx"
    p.write_bytes(DATA)

    def pipes_only(fd: int, blocking: bool) -> None:
        """Windows: the parameter is incorrect (a file is no pipe)."""
        raise OSError(22, "The parameter is incorrect")

    monkeypatch.setattr(file_read, "_windows", lambda: True)
    monkeypatch.setattr(file_read.os, "set_blocking", pipes_only, raising=False)
    with read_by_path(str(p), EXTENSIONS) as f:
        assert f.file.read() == DATA
    assert f.sha256 == hashlib.sha256(DATA).hexdigest()


@pytest.mark.skipif(sys.platform == "win32", reason="Windows: get_blocking refuses a file")
def test_the_file_handed_to_the_reader_blocks(tmp_path: Path) -> None:  # @regression-guard (S1501)
    # the open's O_NONBLOCK (a FIFO swapped in never holds the open) is cleared once the file is known regular: a file
    # system that honours it on a file would otherwise end a read short (S1501)
    p = tmp_path / "march.ofx"
    p.write_bytes(DATA)
    with read_by_path(str(p), EXTENSIONS) as f:
        assert os.get_blocking(f.file.fileno())
