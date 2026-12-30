"""An AI app is its key, never its name, at lane/import's four caller sites (BL-1007; S1006's K1c, `Caller.same`;
merged in S1504): a key renamed between two calls is the same caller at `SessionStore.earlier` (a create's retry
answers its first answer, never a second import), at `import.parse_file`'s own-session check (`_room`), at
`import.drafts.list`'s owner check, and at the creation turn (`_parse_queue`: one turn per key, as the count). Must not
pass: owners compared with `==`/`!=` (the name is part of the value) or a turn keyed by the name. INV-23: every name,
path and id is invented."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from typing import override

import pytest

from app.platform.agent_keys import KeyEntry
from app.platform.callers import Caller
from tests.api.support import AGENT_KEY_ID, FakeKeys, body
from tests.importing.parse_file_support import ACCOUNTS, LEDGER, LINES, META, ofx, write
from tests.importing.session_support import SessionRig, uid
from tests.mcp.support import data_of
from tests.transactions.support import K

pytestmark = [pytest.mark.op("import.parse_file"), pytest.mark.op("import.drafts.list")]


@dataclass
class RenamedKeys(FakeKeys):
    """The test key under the name the user gave it since (the key's id unchanged)."""

    @override
    def in_force(self, key_id: str) -> KeyEntry | None:
        entry = super().in_force(key_id)
        return None if entry is None else replace(entry, name="Renamed")


@pytest.fixture
def rig(tmp_path: Path) -> SessionRig:
    return SessionRig(tmp_path, LEDGER, ACCOUNTS, META)


def _sessions(rig: SessionRig) -> set[str]:
    return {p.name for p in rig.sessions_dir.iterdir() if p.is_dir()} if rig.sessions_dir.exists() else set()


def test_a_creates_retry_after_the_key_was_renamed_answers_its_first_answer(rig: SessionRig, tmp_path: Path) -> None:
    """`SessionStore.earlier` (the first answer was lost; the user renamed the key before the app's retry, and the file
    is gone since): the retry answers the first import, never `FILE_UNREADABLE` and never a second import."""
    path = write(tmp_path, ofx(*LINES))
    payload = {"workspace": K, "request_id": uid(), "file": {"path": path}}
    first = data_of(rig.agent().call("import_parse_file", payload))
    made = _sessions(rig)
    rig.container.keys = RenamedKeys()
    Path(path).unlink()  # only the first answer can answer now: the file is not read again (S1500)
    again = data_of(rig.agent().call("import_parse_file", payload))
    assert again["session_id"] == first["session_id"]
    assert _sessions(rig) == made


def test_a_renamed_key_adds_a_file_to_its_own_import(rig: SessionRig, tmp_path: Path) -> None:
    """`_room`: the session made under the key's old name is the key's own; a second file is added to it."""
    first = data_of(
        rig.agent().call(
            "import_parse_file", {"workspace": K, "request_id": uid(), "file": {"path": write(tmp_path, ofx(*LINES))}}
        )
    )
    rig.container.keys = RenamedKeys()
    more = ofx(*LINES, acct="CHK-0042", end="20260317")
    added = data_of(
        rig.agent().call(
            "import_parse_file",
            {
                "workspace": K,
                "request_id": uid(),
                "session_id": first["session_id"],
                "file": {"path": write(tmp_path, more, "b.ofx")},
            },
        )
    )
    assert added["session_id"] == first["session_id"]
    assert added["session_revision"] > first["session_revision"]


def test_a_renamed_key_lists_the_drafts_of_its_own_import(rig: SessionRig, tmp_path: Path) -> None:
    """`import.drafts.list`: the import the key made under its old name lists its drafts to the key renamed."""
    first = data_of(
        rig.agent().call(
            "import_parse_file", {"workspace": K, "request_id": uid(), "file": {"path": write(tmp_path, ofx(*LINES))}}
        )
    )
    rig.container.keys = RenamedKeys()
    page = data_of(rig.agent().call("import_drafts_list", {"workspace": K, "session_id": first["session_id"]}))
    assert page["total"] == len(LINES)


def test_the_creation_turn_is_the_keys_whatever_its_name() -> None:
    """`_parse_queue`: two creates of one key under two names (a rename mid-create) take one turn, as the store's
    count goes by key; two keys of one name take two."""
    from app.importing.operations import ParseFile, _parse_queue  # pyright: ignore[reportPrivateUsage]

    inp = ParseFile.model_validate({"request_id": uid(), "file": {"path": "/x/march.ofx"}})
    before = _parse_queue(Caller("agent", "Tests", None, AGENT_KEY_ID), inp)
    after = _parse_queue(Caller("agent", "Renamed", None, AGENT_KEY_ID), inp)
    other = _parse_queue(Caller("agent", "Tests", None, "otherkey002"), inp)
    assert before == after
    assert before != other


@pytest.mark.error_code("FILE_UNREADABLE")
def test_a_request_id_of_another_caller_does_not_answer_its_import(rig: SessionRig, tmp_path: Path) -> None:
    """`SessionStore.earlier`'s owner check against another caller (S1504 verifier F-1): the window reusing an AI app's
    create request id, after the file is gone, is told the file cannot be read, never answered the AI app's import.
    Must not pass: an `earlier` that skips its owner check."""
    path = write(tmp_path, ofx(*LINES))
    request_id = uid()
    theirs = data_of(
        rig.agent().call("import_parse_file", {"workspace": K, "request_id": request_id, "file": {"path": path}})
    )
    Path(path).unlink()  # only `earlier` could answer now
    got = body(rig.post("import.parse_file", {"request_id": request_id, "file": {"path": path}}))
    assert got["error"]["code"] == "FILE_UNREADABLE", got
    assert theirs["session_id"] not in str(got)
