"""`secrets.set` and `secrets.clear` (A-email-import B.3 row `secrets.*` and "Departures" (a), B.5 row "Secrets", B.6
"Credentials", T23; shared-layer §2.1 "Named departures", §2.8 "Named exemptions"; ADR-0021; INV-23; S1506 D2, D3).

Spec: a mailbox password is typed only in Finzytrack's window: the two operations are the window's alone (an AI app
and the built-in assistant do not see them; no MCP tool). They are addressed to the workspace whose rule needs the
password, so a password is saved in that workspace's file and nowhere else; once that workspace's open has ended the
call is refused before anything is written. The value is a `Secret` from the request on: no answer, refusal, log line,
stage answer book entry or request digest holds it (a digest of a password is a guessable hash). A repeat writes the
same value again (idempotent by its effect) and keeps no answer. Every value is invented (INV-23).
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

import pytest
from anyio import to_thread

from app.domain.errors import DomainError
from app.domain.text import Secret
from app.main import REGISTRY
from app.ops.dispatcher import Dispatcher
from app.ops.fields import request_digest
from app.platform.adapters.app_files import ReplaceFailedError
from app.platform.adapters.app_folder import AppFolder
from app.platform.adapters.secrets_file import SECRETS_FOLDER, SecretStore
from app.platform.callers import Caller
from app.platform.errors import ErrorCode
from app.platform.secrets import SignIn
from app.secrets.operations import ClearPassword, SetPassword
from app.workspaces.access import NotOpen, Open
from app.workspaces.containers import GenerationFloors, WorkspaceContainer
from tests.api.support import FakeContainer, FixedAccess, body, client, create_app
from tests.importing.session_support import uid
from tests.mcp.support import Agent
from tests.mcp.tools_support import tools
from tests.transactions.support import K

pytestmark = [pytest.mark.cap("CAP-WS-SECRETS"), pytest.mark.op("secrets.set"), pytest.mark.op("secrets.clear")]

PW = "pw-invented-for-the-window"
MAIL = {"server": "IMAP.Example.org", "port": 993, "user": "someone"}
NORMAL = SignIn("imap.example.org", 993, "someone")


class Everyone:
    def registered(self, key: str) -> bool:
        return True


class Rig:
    def __init__(self, tmp: Path, access: Any = None) -> None:
        folder = tmp / "app-local-data"
        folder.mkdir(mode=0o700)
        self.app = AppFolder.of(folder)
        self.store = SecretStore(self.app)
        self.container = FakeContainer(FixedAccess(access if access is not None else Open(K)))
        self.ws = WorkspaceContainer(K, str(tmp / "mirror"), GenerationFloors(Everyone()), secret_store=self.store)
        self.container.containers[K] = self.ws

    def post(self, name: str, payload: dict[str, Any]) -> Any:
        app = create_app(lambda: self.container)
        return client(app, raise_app_exceptions=False).request("POST", f"/api/w/{K}/ops/{name}", json=payload)

    def password(self) -> str | None:
        got = self.store.scope(K).password(NORMAL)
        return got.reveal() if isinstance(got, Secret) else None


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def set_payload(password: Any = PW, **kw: Any) -> dict[str, Any]:
    return {"request_id": uid(), "sign_in": MAIL, "password": password, **kw}


def test_the_window_saves_and_clears_a_password(rig: Rig) -> None:
    r = rig.post("secrets.set", set_payload())
    assert r.status_code == 200, r.text
    assert body(r)["data"] == {"state": "saved"}
    assert rig.password() == PW
    assert PW not in r.text
    assert (rig.app.path / SECRETS_FOLDER / f"{K}.env").exists()  # the admitted workspace's file
    r = rig.post("secrets.clear", {"request_id": uid(), "sign_in": MAIL})
    assert r.status_code == 200, r.text
    assert body(r)["data"] == {"state": "needed"}
    assert rig.password() is None


def test_a_repeat_writes_again_and_keeps_no_answer(rig: Rig) -> None:
    payload = set_payload()
    assert rig.post("secrets.set", payload).status_code == 200
    rig.store.scope(K).clear_password(NORMAL)
    again = rig.post("secrets.set", payload)
    assert again.status_code == 200, again.text
    assert body(again)["data"] == {"state": "saved"}
    assert rig.password() == PW  # written again: no first answer was kept to replay
    assert len(rig.ws.answers) == 0
    clear = {"request_id": uid(), "sign_in": MAIL}
    assert rig.post("secrets.clear", clear).status_code == 200
    assert rig.post("secrets.clear", clear).status_code == 200
    assert len(rig.ws.answers) == 0


def test_the_request_digest_leaves_the_value_out() -> None:
    rid = uid()
    one = SetPassword.model_validate({"request_id": rid, "sign_in": MAIL, "password": PW})
    two = SetPassword.model_validate({"request_id": rid, "sign_in": MAIL, "password": "pw-invented-other"})
    assert request_digest(one) == request_digest(two)
    for dumped in (one.model_dump(), one.model_dump(mode="json"), one.model_dump_json(), repr(one), str(one)):
        assert PW not in str(dumped)
    assert isinstance(one.password, Secret)
    assert one.password.reveal() == PW


def test_the_password_field_is_write_only_text_in_the_schema() -> None:
    field = SetPassword.model_json_schema()["properties"]["password"]
    assert field["type"] == "string"
    assert field.get("writeOnly") is True
    assert field.get("format") == "password"


@pytest.mark.parametrize(
    ("password", "where"),
    [
        pytest.param("p" * 1025, "/password", id="1025-chars-/password"),
        ("pw-with\na-line-break", "/password"),
        ("", "/password"),
    ],
)
def test_a_refused_value_is_never_echoed(rig: Rig, password: str, where: str) -> None:
    r = rig.post("secrets.set", set_payload(password))
    assert r.status_code == 422, r.text
    assert body(r)["error"]["code"] == ErrorCode.VALIDATION_FAILED
    assert [i["path"] for i in body(r)["error"]["issues"]] == [where]
    assert password not in r.text or password == ""
    assert "pw-with" not in r.text
    assert rig.password() is None


@pytest.mark.parametrize(
    "sign_in",
    [
        {"server": "imap example.org", "port": 993, "user": "someone"},
        {"server": "imap.example.org", "port": 0, "user": "someone"},
        {"server": "imap.example.org", "port": 993, "user": ""},
        {"server": "imap.example.org", "port": 993, "user": "some\none"},
        {"server": "imap.example.org", "port": 993},
    ],
)
def test_a_sign_in_out_of_form_is_refused_at_its_field(rig: Rig, sign_in: dict[str, Any]) -> None:
    r = rig.post("secrets.set", {"request_id": uid(), "sign_in": sign_in, "password": PW})
    assert r.status_code == 422, r.text
    assert all(i["path"].startswith("/sign_in") for i in body(r)["error"]["issues"])
    assert PW not in r.text
    assert not (rig.app.path / SECRETS_FOLDER).exists()


@pytest.mark.error_code("SIGN_INS_UNAVAILABLE")
def test_a_file_not_ours_is_not_saved_and_says_why(rig: Rig) -> None:
    folder = rig.app.path / SECRETS_FOLDER
    folder.mkdir(mode=0o700)
    (folder / f"{K}.env").write_bytes(b"not the format\n")
    r = rig.post("secrets.set", set_payload())
    assert r.status_code != 200
    error = body(r)["error"]
    assert error["code"] == ErrorCode.SIGN_INS_UNAVAILABLE
    assert error["details"] == {"why": "damaged"}
    assert (folder / f"{K}.env").read_bytes() == b"not the format\n"
    assert PW not in r.text


@pytest.mark.error_code("SIGN_IN_NOT_SAVED")
def test_a_failed_write_is_not_saved(rig: Rig) -> None:
    def failing(app: AppFolder, name: str, data: bytes, *, folder: str | None = None) -> None:
        raise ReplaceFailedError(5, replaced=False)

    rig.store.scope(K).set_password(NORMAL, Secret(PW))  # a password a clear would remove
    before = (rig.app.path / SECRETS_FOLDER / f"{K}.env").read_bytes()
    rig.ws = WorkspaceContainer(K, "mirror", GenerationFloors(Everyone()), secret_store=SecretStore(rig.app, failing))
    rig.container.containers[K] = rig.ws
    for name, payload in (
        ("secrets.set", set_payload("pw-invented-new")),
        ("secrets.clear", {"request_id": uid(), "sign_in": MAIL}),
    ):
        r = rig.post(name, payload)
        assert body(r)["error"]["code"] == ErrorCode.SIGN_IN_NOT_SAVED, name
        assert body(r)["error"]["retryable"] is True
        assert PW not in r.text
    assert (rig.app.path / SECRETS_FOLDER / f"{K}.env").read_bytes() == before


def test_set_for_a_workspace_not_open_is_refused(tmp_path: Path) -> None:
    rig = Rig(tmp_path, NotOpen(open_workspace=None, switching=True))
    r = rig.post("secrets.set", set_payload())
    assert body(r)["error"]["code"] == ErrorCode.WORKSPACE_NOT_OPEN
    assert not (rig.app.path / SECRETS_FOLDER).exists()


def _dispatch(rig: Rig, caller: Caller, name: str, payload: Any) -> Any:
    d = Dispatcher(REGISTRY, rig.container, to_thread.run_sync, strict=True)
    return asyncio.run(d.call(name, K, payload, caller))


@pytest.mark.parametrize(
    "caller",
    [Caller("assistant", conversation="chat-1"), Caller("agent", "tests-agent", key="testkey0001")],
)
def test_no_ai_caller_sees_them(rig: Rig, caller: Caller) -> None:
    rig.container.agents = True
    for name, payload in (("secrets.set", set_payload()), ("secrets.clear", {"request_id": uid(), "sign_in": MAIL})):
        with pytest.raises(DomainError) as e:
            _dispatch(rig, caller, name, payload)
        assert e.value.code == ErrorCode.OPERATION_UNKNOWN
    assert rig.password() is None


def test_no_secrets_tool(rig: Rig) -> None:
    rig.container.agents = True
    agent = Agent(create_app(lambda: rig.container, routers=()))
    assert not [name for name in tools(agent) if "secret" in name]
    answer = agent.rpc("tools/call", {"name": "secrets_set", "arguments": set_payload()})
    assert PW not in str(answer)
    assert rig.password() is None


def test_no_log_line_holds_a_secret(rig: Rig, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    rig.post("secrets.set", set_payload())
    rig.post("secrets.set", set_payload("p" * 1025))
    folder = rig.app.path / SECRETS_FOLDER
    (folder / f"{K}.env").write_bytes(b"not the format\n")
    rig.post("secrets.set", set_payload())
    rig.post("secrets.clear", {"request_id": uid(), "sign_in": MAIL})
    logged = repr(rig.container.log.lines) + caplog.text
    for text in (PW, "someone", "example.org", "p" * 64):
        assert text not in logged


def test_the_input_models_take_a_sign_in_and_a_secret() -> None:
    clear = ClearPassword.model_validate({"request_id": uid(), "sign_in": MAIL})
    assert clear.sign_in.server == "IMAP.Example.org"  # the normal form is the store's (`sign_in`)


# --- S1506 round 1 (F-1/RT-2, F-3, RT-4, F-4) -------------------------------------------------------------------------


@pytest.mark.parametrize("bad", [["pw-invented-in-a-list"], 12345, {"value": "pw-invented-in-a-dict"}, None, True])
def test_a_password_that_is_not_text_is_refused_at_its_field(rig: Rig, bad: Any) -> None:
    r = rig.post("secrets.set", {"request_id": uid(), "sign_in": MAIL, "password": bad})
    assert r.status_code == 422, r.text
    assert body(r)["error"]["code"] == ErrorCode.VALIDATION_FAILED
    assert [i["path"] for i in body(r)["error"]["issues"]] == ["/password"]
    assert "pw-invented-in-a" not in r.text


@pytest.mark.error_code("SIGN_INS_FULL")
def test_a_password_past_the_files_bound_is_refused_by_name(rig: Rig) -> None:
    from app.platform.secrets import MAX_ENTRIES

    scope = rig.store.scope(K)
    for n in range(MAX_ENTRIES):
        scope.set_password(SignIn("imap.example.org", 993, f"u{n}"), Secret("pw-invented"))
    before = (rig.app.path / SECRETS_FOLDER / f"{K}.env").read_bytes()
    r = rig.post("secrets.set", set_payload(sign_in={**MAIL, "user": "u-extra"}))
    error = body(r)["error"]
    assert (error["code"], error["retryable"], error["data_safe"]) == (ErrorCode.SIGN_INS_FULL, False, True)
    assert (rig.app.path / SECRETS_FOLDER / f"{K}.env").read_bytes() == before


def test_a_nested_hostile_line_is_damaged_over_the_api(rig: Rig) -> None:
    folder = rig.app.path / SECRETS_FOLDER
    folder.mkdir(mode=0o700)
    (folder / f"{K}.env").write_bytes(b"imap " + b"[" * 60000 + b"\n")
    for name, payload in (("secrets.set", set_payload()), ("secrets.clear", {"request_id": uid(), "sign_in": MAIL})):
        error = body(rig.post(name, payload))["error"]
        assert (error["code"], error["details"]) == (ErrorCode.SIGN_INS_UNAVAILABLE, {"why": "damaged"}), name


def test_the_request_id_says_a_repeat_runs_again() -> None:
    """F-4: these two keep no answer, so their `request_id` promises no first answer and no REQUEST_ID_REUSED."""
    for model in (SetPassword, ClearPassword):
        text = model.model_json_schema()["properties"]["request_id"]["description"]
        assert "runs again" in text
        assert "REQUEST_ID_REUSED" not in text
        assert "first answer comes back" not in text


def test_a_set_after_forget_removed_the_secrets_is_not_saved(rig: Rig) -> None:
    """RT-1: a call admitted before Forget, run after its removal, writes nothing back and says "Not saved"."""
    assert rig.post("secrets.set", set_payload()).status_code == 200
    assert rig.store.remove_workspace(K) is True
    for name, payload in (("secrets.set", set_payload()), ("secrets.clear", {"request_id": uid(), "sign_in": MAIL})):
        error = body(rig.post(name, payload))["error"]
        assert error["code"] == ErrorCode.SIGN_IN_NOT_SAVED, name
    assert not (rig.app.path / SECRETS_FOLDER / f"{K}.env").exists()
