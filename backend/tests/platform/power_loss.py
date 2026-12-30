"""A model of a power loss for the session store's tests (S1515 fix round 1, the data-safety red team's): what a disk
keeps is only what was synced. A file's bytes are kept once the file is synced, a name (made, renamed or removed) once
its folder is synced; anything else may or may not be there.

`Disk` records the file calls of `app.platform.adapters.session_files` under a folder; at each of them it keeps what
the disk holds (`states`), so a test can lay out what a power loss there leaves (`lay`), or go on in a new process whose
earlier writes were never synced (`Disk` made from a state).
"""

from __future__ import annotations

import contextlib
import copy
import errno
import os
import shutil
from collections.abc import Generator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from app.platform.adapters import session_files

LOSSES = [(names, content) for names in (False, True) for content in (False, True)]
"""What a power loss may leave: the names not synced lost or kept, and the bytes not synced lost or kept."""


@dataclass(eq=False)
class Node:
    """A file (its bytes now and as last synced) or a folder (its names now and as last synced)."""

    folder: bool
    now: bytes = b""
    synced: bytes = b""
    names: dict[str, Node] = field(default_factory=lambda: {})
    synced_names: dict[str, Node] = field(default_factory=lambda: {})


def _adopted(path: Path) -> Node:
    """What is at `path`, all of it synced."""
    if not path.is_dir():
        data = path.read_bytes()
        return Node(False, data, data)
    names = {p.name: _adopted(p) for p in path.iterdir()}
    return Node(True, names=names, synced_names=dict(names))


def lay(node: Node, to: Path, *, names: bool, content: bool) -> Path:
    """`node` written out at `to`: with the names and the bytes that were not synced, or without."""
    if node.folder:
        to.mkdir(parents=True)
        for name, child in (node.names if names else node.synced_names).items():
            lay(child, to / name, names=names, content=content)
    else:
        to.write_bytes(node.now if content else node.synced)
    return to


class Disk:
    """The folder `base` and what of it is synced: all of it, or as `root` (a state of another disk laid out there)."""

    def __init__(self, base: Path, root: Node | None = None) -> None:
        self.base = base
        self.root = _adopted(base) if root is None else copy.deepcopy(root)
        self.states: list[Node] = []
        self.syncs = 0
        self._fds: dict[int, Node] = {}

    def _parts(self, path: Any) -> tuple[str, ...] | None:
        try:
            return Path(path).relative_to(self.base).parts
        except (TypeError, ValueError):
            return None

    def _at(self, parts: tuple[str, ...]) -> Node:
        node = self.root
        for part in parts:
            node = node.names[part]
        return node

    def _refresh(self, node: Node, path: Path) -> None:
        if node.folder:
            for name, child in node.names.items():
                self._refresh(child, path / name)
        else:
            node.now = path.read_bytes()

    def state(self) -> Node:
        self._refresh(self.root, self.base)
        return copy.deepcopy(self.root)

    def _keep(self) -> None:
        self.states.append(self.state())

    @contextlib.contextmanager
    def recording(self, monkeypatch: pytest.MonkeyPatch, fail_sync: int | None = None) -> Generator[None]:
        """The calls inside recorded; the sync number `fail_sync` (from 1) fails, nothing synced by it."""
        real_open, real_write, real_sync = os.open, os.write, session_files.full_sync
        real_folder, real_unlink, real_mkdir = session_files.sync_folder, os.unlink, os.mkdir
        real_tree: Any = shutil.rmtree

        def opened(path: Any, flags: int, mode: int = 0o777, **more: Any) -> int:
            parts = self._parts(path)
            new = parts is not None and bool(flags & os.O_CREAT) and not os.path.lexists(path)
            fd = real_open(path, flags, mode, **more)
            if parts is not None:
                if new:
                    self._at(parts[:-1]).names[parts[-1]] = Node(False)
                with contextlib.suppress(KeyError):
                    self._fds[fd] = self._at(parts)
            return fd

        def moved(real: Any) -> Any:
            def wrapped(source: Any, target: Any, **more: Any) -> None:
                old, new = self._parts(source), self._parts(target)
                self._keep()
                real(source, target, **more)
                if old is not None and new is not None:
                    self._at(new[:-1]).names[new[-1]] = self._at(old[:-1]).names.pop(old[-1])
                    self._keep()

            return wrapped

        def unlinked(path: Any, **more: Any) -> None:
            parts = self._parts(path)
            if parts is not None and os.path.lexists(path):
                self._keep()
                self._at(parts[:-1]).names.pop(parts[-1])
            real_unlink(path, **more)

        def tree_removed(path: Any, **more: Any) -> None:
            self._keep()
            real_tree(path, **more)
            parts = self._parts(path)
            if parts is not None:
                self._at(parts[:-1]).names.pop(parts[-1])

        def made(path: Any, mode: int = 0o777, **more: Any) -> None:
            real_mkdir(path, mode, **more)
            parts = self._parts(path)
            if parts:
                self._at(parts[:-1]).names[parts[-1]] = Node(True)

        def half(fd: int, data: Any) -> int:
            self._keep()
            return real_write(fd, data[: (len(data) + 1) // 2])  # the caller's loop writes the rest

        def refused() -> None:
            self._keep()
            self.syncs += 1
            if self.syncs == fail_sync:
                raise OSError(errno.EIO, "sync")

        def synced(fd: int) -> None:
            refused()
            real_sync(fd)
            node = self._fds[fd]
            node.synced = node.now  # `refused` has just read it
            self._keep()

        def folder_synced(path: Path) -> None:
            refused()
            real_folder(path)
            parts = self._parts(path)
            if parts is not None:
                node = self._at(parts)
                node.synced_names = dict(node.names)
            self._keep()

        with monkeypatch.context() as m:
            m.setattr(os, "open", opened)
            m.setattr(os, "write", half)
            m.setattr(os, "rename", moved(os.rename))
            m.setattr(os, "replace", moved(os.replace))
            m.setattr(os, "unlink", unlinked)
            m.setattr(os, "mkdir", made)
            m.setattr(shutil, "rmtree", tree_removed)
            m.setattr(session_files, "full_sync", synced)
            m.setattr(session_files, "sync_folder", folder_synced)
            yield
        self._keep()
