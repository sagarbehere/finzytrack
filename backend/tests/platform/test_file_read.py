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
