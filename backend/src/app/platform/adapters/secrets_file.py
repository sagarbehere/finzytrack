"""The per-workspace secrets file, behind `SecretResolver` (A-email-import B.2 "Secrets", B.4, B.5 row "Secrets", B.7
"Secrets"; ADR-0021 with its amendments of 2026-12-17 and 2026-12-19; L-Workspaces B.2 "Forget's secrets file";
ARCHITECTURE.md §2.3 port table; INV-22, INV-23, INV-25; S1506).

**Where:** `<app_local_data>/secrets/<key>.env`, one file per workspace, its format `app.platform.secrets`'s. The app
folder is the user's own and private (`app_folder.prepare`, 0700); the `secrets` folder is made 0700 and each file 0600
(`app_files.replace_app_file`: a whole new file renamed over the old one, both synced; never through a link). Nothing
of it is in the workspace folder, so copying or syncing a workspace never copies a password (INV-27, INV-30).
`app.env`, the AI provider's key and request headers (ADR-0021; L-assistant §B.7; S1508), lives in the same folder,
under the same lock and the same reads and replaces, with entries of its own (`app.platform.secrets.parse_app`):
`SecretStore.app()` is its only door (`AppSecrets`); no workspace scope can name it, since a scope's file is named by a
workspace key only (16 lower-case hex digits, `KEY_PATTERN`), never `app`, and Forget's removal names a key too.

**Scopes** (ADR-0021: "Rules see only their workspace's scope"): `SecretStore.scope(key)` is one workspace's
`WorkspaceSecrets`; it reads and writes only `<key>.env`. The workspace container hands the open workspace's scope to
its operations (`WorkspaceContainer.secrets`), keyed by the admitted key, so a call admitted before a switch writes
its own workspace's file, never the next one's.

**Reads** are per call, never cached (B.2): `password`, `named`, `status` and `listing` read the file now. None means
nothing kept for it; `Unavailable(why)` means the file cannot be used (INV-22: never an empty value, so the rule that
needs it is disabled; ADR-0021). The read is `read_app_file(..., private=True)`: never through a link, only a regular
file, and (POSIX) refused when another account may change it (`shared`, as the AI app keys, S0323).

**Changes** (`set_password`, `clear_password`) run under the store's one lock (one store per app folder per process,
built by the composition root): the file is read, parsed, changed and written whole, so two changes at once never undo
each other. A file that cannot be used is never written (`NotSaved(why)`): no change replaces a damaged, newer,
unreadable or shared file, so nothing a newer build or the user wrote is lost (refuse first). A replace that failed
before its rename is `NotSaved("write_failed")` (the old bytes stand); one that failed only at the folder's sync has
the new file in place and is `Saved` (as S0182 and S0323).

**`remove_workspace(key)`** (L-Workspaces WS9: Forget; ADR-0021 amendment of 2026-12-19; INV-25 as amended): removes
`secrets/<key>.env` of that well-formed key, then a crash's leftover temporary `<key>.env.part` (round 1, RT-1), each by
its exact name, as an entry (a link itself, never its target), each tried whatever the other did, under the same lock,
then syncs the folder (F-5), then raises the first failure (round 2, R2-1; owner, 2026-12-20: "Small fix (Rec.)"):
`OSError` (a link or a file at the `secrets` folder's name: `NotAFileError`; a folder at either name: the system's
error). True when it removed either, False when nothing was there. Forget logs that and goes on (its
design). From the moment it starts, no change of that key writes again in this run (`NotSaved("removed")`), so a call
admitted before Forget never writes the file back; a forgotten folder opened again gets a new key (ADR-0021 amendment
of 2026-12-19). **A change past the file's bound** (`MAX_ENTRIES`, `MAX_BYTES`) is `NotSaved("full")`, nothing
written (F-3).

**Nothing here logs** (INV-23): no value, name, server or user name reaches a log through this module.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Callable
from typing import Final, Literal

from app.domain.text import Secret
from app.platform.adapters.app_files import (
    NotAFileError,
    ReplaceFailedError,
    SharedFileError,
    read_app_file,
    remove_app_file,
    replace_app_file,
    temp_name,
)
from app.platform.adapters.app_folder import AppFolder
from app.platform.secrets import (
    MAX_BYTES,
    AppEntries,
    Cleared,
    Damaged,
    Entries,
    Listing,
    Newer,
    NotSaved,
    Saved,
    SignIn,
    TooLarge,
    Unavailable,
    encode,
    encode_app,
    parse,
    parse_app,
)

__all__ = ["APP_FILE", "SECRETS_FOLDER", "AppSecrets", "Replace", "SecretStore", "WorkspaceSecrets"]

SECRETS_FOLDER: Final = "secrets"
APP_FILE: Final = "app.env"
"""The AI provider's key and request headers (S1508): never a workspace scope's file, whose name is a workspace key."""
_KEY: Final = re.compile(r"[0-9a-f]{16}")  # `app.workspaces.format.registry.KEY_PATTERN` (a test holds them equal)

type Replace = Callable[..., None]
"""`replace_app_file`'s shape: `(app, name, data, *, folder)`; a test passes one that fails."""


def _name(key: str) -> str:
    if _KEY.fullmatch(key) is None:
        msg = "not a workspace key"
        raise ValueError(msg)
    return f"{key}.env"


class SecretStore:
    """The app folder's secrets (the module's docstring). One per app folder per process."""

    __slots__ = ("_app", "_lock", "_removed", "_replace")

    def __init__(self, app: AppFolder, replace: Replace = replace_app_file) -> None:
        self._app = app
        self._replace = replace
        self._lock = threading.Lock()
        self._removed: set[str] = set()  # the file names `remove_workspace` removed in this run (round 1, RT-1)

    def scope(self, key: str) -> WorkspaceSecrets:
        """The workspace `key`'s secrets; `ValueError` for anything but a workspace key."""
        return WorkspaceSecrets(self, _name(key))

    def remove_workspace(self, key: str) -> bool:
        """Remove the workspace `key`'s secrets file (the module's docstring); `ValueError` for anything but a
        workspace key."""
        name = _name(key)
        with self._lock:
            self._removed.add(name)  # first: no write of this key after this call starts, even if the removal fails
            # round 2 (R2-1; owner, 2026-12-20: "Small fix (Rec.)"): the password file first, then the temporary,
            # each tried whatever the other did; the second call syncs the folder; then the first error is raised
            failed: OSError | None = None
            removed = False
            for entry, sync in ((name, False), (temp_name(name), True)):
                try:
                    removed = remove_app_file(self._app, entry, folder=SECRETS_FOLDER, sync=sync) or removed
                except OSError as e:
                    failed = failed or e
            if failed is not None:
                raise failed
            return removed

    def app(self) -> AppSecrets:
        """`app.env`, the AI provider's key and request headers (the module's docstring)."""
        return AppSecrets(self)

    def read_file(self, name: str) -> Entries | Unavailable:
        return self.read_parsed(name, parse)

    def read_parsed[E](self, name: str, parser: Callable[[bytes], E | Damaged | Newer]) -> E | Unavailable:
        try:
            data = read_app_file(self._app, name, MAX_BYTES + 1, private=True, folder=SECRETS_FOLDER)
        except NotAFileError:
            return Unavailable("damaged")
        except SharedFileError:
            return Unavailable("shared")
        except OSError:
            return Unavailable("unreadable")
        match parser(data or b""):
            case Damaged():
                return Unavailable("damaged")
            case Newer():
                return Unavailable("newer")
            case entries:
                return entries

    def change_file(self, name: str, change: Callable[[Entries], Entries | None]) -> Entries | NotSaved:
        """The file's entries changed by `change` (None: no change, nothing written) and written whole, under the lock;
        answers the entries before the change."""
        return self.change_parsed(name, change, parse, encode)

    def change_parsed[E](
        self,
        name: str,
        change: Callable[[E], E | None],
        parser: Callable[[bytes], E | Damaged | Newer],
        encoder: Callable[[E], bytes],
    ) -> E | NotSaved:
        with self._lock:
            if name in self._removed:
                return NotSaved("removed")
            before = self.read_parsed(name, parser)
            if isinstance(before, Unavailable):
                return NotSaved(before.why)
            after = change(before)
            if after is None:
                return before
            try:
                data = encoder(after)
            except TooLarge:
                return NotSaved("full")
            try:
                self._replace(self._app, name, data, folder=SECRETS_FOLDER)
            except ReplaceFailedError as e:
                if not e.replaced:
                    return NotSaved("write_failed")
            return before


class WorkspaceSecrets:
    """One workspace's secrets (`SecretResolver`; the module's docstring)."""

    __slots__ = ("_name", "_store")

    def __init__(self, store: SecretStore, name: str) -> None:
        self._store = store
        self._name = name

    def password(self, sign_in: SignIn, /) -> Secret | Unavailable | None:
        """The password kept for exactly this sign-in."""
        entries = self._store.read_file(self._name)
        return entries if isinstance(entries, Unavailable) else entries.passwords.get(sign_in)

    def named(self, name: str, /) -> Secret | Unavailable | None:
        """The `${NAME}` secret `name`."""
        entries = self._store.read_file(self._name)
        return entries if isinstance(entries, Unavailable) else entries.names.get(name)

    def status(self, sign_in: SignIn, /) -> Literal["saved", "needed"] | Unavailable:
        """Whether a password is kept for this sign-in; never its value."""
        got = self.password(sign_in)
        if isinstance(got, Unavailable):
            return got
        return "needed" if got is None else "saved"

    def listing(self) -> Listing | Unavailable:
        """The sign-ins and names kept, sorted; never a value."""
        entries = self._store.read_file(self._name)
        if isinstance(entries, Unavailable):
            return entries
        return Listing(tuple(sorted(entries.passwords)), tuple(sorted(entries.names)))

    def set_password(self, sign_in: SignIn, secret: Secret, /) -> Saved | NotSaved:
        """Keep `secret` as this sign-in's password (every other entry unchanged)."""

        def change(e: Entries) -> Entries | None:
            return Entries(e.names, {**e.passwords, sign_in: secret})

        done = self._store.change_file(self._name, change)
        return done if isinstance(done, NotSaved) else Saved()

    def clear_password(self, sign_in: SignIn, /) -> Cleared | NotSaved:
        """Remove this sign-in's password (every other entry unchanged)."""

        def change(e: Entries) -> Entries | None:
            if sign_in not in e.passwords:
                return None
            return Entries(e.names, {k: v for k, v in e.passwords.items() if k != sign_in})

        done = self._store.change_file(self._name, change)
        return done if isinstance(done, NotSaved) else Cleared(was_there=sign_in in done.passwords)


class AppSecrets:
    """`app.env` (the module's docstring): read per call, changed whole under the store's lock."""

    __slots__ = ("_store",)

    def __init__(self, store: SecretStore) -> None:
        self._store = store

    def entries(self) -> AppEntries | Unavailable:
        """What the file holds now (`Unavailable` when it cannot be used: nothing in it is then sent)."""
        return self._store.read_parsed(APP_FILE, parse_app)  # the store's own file access

    def change(self, change: Callable[[AppEntries], AppEntries | None]) -> AppEntries | NotSaved:
        """The entries changed by `change` (None: nothing written) and written whole; answers the entries before."""
        return self._store.change_parsed(APP_FILE, change, parse_app, encode_app)
