"""The AI provider's operations, through the API (S1508; L-assistant §A.3.1 "AI Assistant", §B.4 rows `ai.provider.*`,
§B.5, §B.6, §B.7, T10, T14, T17; ADR-0021 and its amendment of 2026-12-19).

Spec: the window sets the provider up (preset, address, model, Advanced), saves the key and the request headers for
the address saved now, tests the connection and lists the models. The key and headers are saved with the address's
origin and sent only there; a change of address to another origin asks whether to remove or keep them, and nothing
is written or sent until it is answered. No answer, refusal or log line holds a key or header value; `get` shows
"saved" and the names only. Only the window sees these operations. A scripted provider stands in for the network
(`tests/platform/llm_fakes.py`). Every value is invented (INV-23).
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from anyio import to_thread

from app.domain.errors import DomainError
from app.domain.text import Secret
from app.main import REGISTRY
from app.ops.dispatcher import Dispatcher
from app.platform.adapters.app_files import ReplaceFailedError
from app.platform.adapters.app_folder import AppFolder
from app.platform.adapters.llm import PydanticAiLlm
from app.platform.adapters.secrets_file import APP_FILE, SECRETS_FOLDER, SecretStore
from app.platform.ai_provider import FILE, AiProvider
from app.platform.callers import Caller
from app.platform.errors import ErrorCode
from app.platform.origin import Origin
from app.platform.secrets import AppEntries, encode_app
from app.workspaces.access import Unknown
from tests.api.support import FakeContainer, FixedAccess, body, client, create_app
from tests.importing.session_support import uid
from tests.mcp.support import Agent
from tests.mcp.tools_support import tools
from tests.platform.llm_fakes import Call, Provider, Reply

NAMES = (
    "ai.provider.get",
    "ai.provider.set",
    "ai.provider.key.set",
    "ai.provider.key.clear",
    "ai.provider.header.set",
    "ai.provider.header.clear",
    "ai.provider.test",
    "ai.provider.models",
)
pytestmark = [
    pytest.mark.cap("CAP-AI-PROVIDERS"),
    pytest.mark.cap("CAP-SET-AI"),
    pytest.mark.inv("INV-23"),
    pytest.mark.op("ai.provider.get"),
    pytest.mark.op("ai.provider.set"),
    pytest.mark.op("ai.provider.key.set"),
    pytest.mark.op("ai.provider.key.clear"),
    pytest.mark.op("ai.provider.header.set"),
    pytest.mark.op("ai.provider.header.clear"),
    pytest.mark.op("ai.provider.test"),
    pytest.mark.op("ai.provider.models"),
]

KEY = "sk-invented-key-for-the-window"  # privacy-scan: allow secret (an invented key)
CF = "cf-invented-header-secret"  # privacy-scan: allow secret (an invented header value)
ADDRESS = "https://ai.example.test/v1"
HERE = Origin("https", "ai.example.test", 443)
OTHER = "https://other.example.test/v1"
THERE = Origin("https", "other.example.test", 443)


class Rig:
    def __init__(self, tmp: Path) -> None:
        folder = tmp / "app-local-data"
        folder.mkdir(mode=0o700)
        self.app = AppFolder.of(folder)
        self.store = SecretStore(self.app)
        self.provider = Provider("openai", [])
        self.llm = PydanticAiLlm(transport=self.provider.transport)
        self.ai = AiProvider(self.app, self.store.app(), self.llm)
        self.container = FakeContainer(FixedAccess(Unknown()), ai=self.ai)

    def call(self, name: str, payload: dict[str, Any] | None = None) -> Any:
        app = create_app(lambda: self.container)
        c = client(app, raise_app_exceptions=False)
        if name in ("ai.provider.get",):
            return c.get(f"/api/ops/{name}")
        payload = dict(payload) if payload is not None else {}
        if name == "ai.provider.set" and "expected_fingerprint" not in payload:  # the section opened just now (T28)
            payload["expected_fingerprint"] = body(c.get("/api/ops/ai.provider.get"))["data"]["fingerprint"]
        return c.request("POST", f"/api/ops/{name}", json=payload)

    def ok(self, name: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        r = self.call(name, payload)
        assert r.status_code == 200, r.text
        return body(r)["data"]

    def code(self, name: str, payload: dict[str, Any] | None = None) -> str:
        r = self.call(name, payload)
        assert r.status_code >= 400, r.text
        return body(r)["error"]["code"]

    def setup(self, address: str | None = ADDRESS, preset: str = "other", **kw: Any) -> dict[str, Any]:
        payload: dict[str, Any] = {"request_id": uid(), "preset": preset, "model": "test-model", **kw}
        if address is not None:
            payload["address"] = address
        return self.ok("ai.provider.set", payload)

    def entries(self) -> AppEntries:
        got = self.store.app().entries()
        assert isinstance(got, AppEntries)
        return got

    def reply(self, *replies: Reply) -> None:
        self.provider.replies.extend(replies)


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def key_payload(key: str = KEY) -> dict[str, Any]:
    return {"request_id": uid(), "key": key}


def header_payload(name: str = "CF-Access-Client-Secret", value: str = CF) -> dict[str, Any]:
    return {"request_id": uid(), "name": name, "value": value}


# --- set up, get ---


def test_not_set_up_at_first(rig: Rig) -> None:
    got = rig.ok("ai.provider.get")
    assert got["preset"] is None
    assert got["has_key"] is False
    assert got["header_names"] == []
    assert [p["id"] for p in got["presets"]] == ["anthropic", "openai", "lm_studio", "ollama", "other"]
    assert got["presets"][2]["address"] == "http://127.0.0.1:1234/v1"


@pytest.mark.error_code("AI_NOT_SET_UP")
def test_nothing_is_called_before_it_is_set_up(rig: Rig) -> None:
    assert rig.code("ai.provider.test", {"request_id": uid()}) == "AI_NOT_SET_UP"
    assert rig.code("ai.provider.models") == "AI_NOT_SET_UP"
    assert rig.code("ai.provider.key.set", key_payload()) == "AI_NOT_SET_UP"
    rig.setup(model=None)
    assert rig.code("ai.provider.test", {"request_id": uid()}) == "AI_NOT_SET_UP"  # no model yet
    assert rig.provider.seen == []


def test_a_preset_fills_its_address_and_defaults(rig: Rig) -> None:
    got = rig.setup(address=None, preset="anthropic", model="claude-test")
    assert got["address"] == "https://api.anthropic.com"
    assert got["advanced"] == {"temperature": 0.1, "answer_tokens": 8192, "steps": 12, "wait": 120, "extra": {}}
    got = rig.setup(address=None, preset="ollama", secrets=None)
    assert got["address"] == "http://127.0.0.1:11434/v1"
    assert got["advanced"]["answer_tokens"] is None
    saved = json.loads((rig.app.path / FILE).read_text())
    assert saved["format"] == 1
    assert saved["address"] == "http://127.0.0.1:11434/v1"


@pytest.mark.error_code("VALIDATION_FAILED")
def test_other_needs_its_address(rig: Rig) -> None:
    r = rig.call("ai.provider.set", {"request_id": uid(), "preset": "other", "model": "m"})
    assert r.status_code == 422
    assert not (rig.app.path / FILE).exists()


@pytest.mark.error_code("PROVIDER_URL_INSECURE")
@pytest.mark.parametrize(
    "address",
    [
        "http://ai.example.test/v1",
        "http://192.168.1.20:1234/v1",
        "https://user:pw@ai.example.test/v1",  # privacy-scan: allow secret-entropy (invented)
        "ftp://ai.example.test",
        "https://ai.example.test/v1?key=x",
    ],
)
def test_an_address_that_may_not_be_used_is_refused_at_save(rig: Rig, address: str) -> None:
    assert rig.code("ai.provider.set", {"request_id": uid(), "preset": "other", "address": address}) == (
        "PROVIDER_URL_INSECURE"
    )
    assert not (rig.app.path / FILE).exists()


def test_plain_http_to_this_computer_is_saved(rig: Rig) -> None:
    assert rig.setup("http://localhost:1234/v1")["address"] == "http://localhost:1234/v1"


@pytest.mark.parametrize(
    "advanced",
    [
        {"temperature": 2.5},
        {"steps": 0},
        {"wait": 5},
        {"answer_tokens": 100},
        {"extra": {"temperature": 1}},
        {"extra": {"X-Api-Key": "planted"}},
        {"extra": {"x_header": 1}},
        {"extra": {"model": "other"}},
        {"extra": {"deep": [[[[[[[[[1]]]]]]]]]}},
        {"extra": {"big": "x" * 5000}},
    ],
)
def test_advanced_settings_out_of_range_are_refused(rig: Rig, advanced: dict[str, Any]) -> None:
    r = rig.call("ai.provider.set", {"request_id": uid(), "preset": "other", "address": ADDRESS, "advanced": advanced})
    assert r.status_code == 422, r.text
    assert not (rig.app.path / FILE).exists()


# --- the key and request headers ---


def test_the_key_is_saved_for_the_address_and_never_shown_back(rig: Rig) -> None:
    rig.setup()
    got = rig.ok("ai.provider.key.set", key_payload())
    assert got["has_key"] is True
    assert rig.entries().credentials(HERE).key == Secret(KEY)
    got = rig.ok("ai.provider.header.set", header_payload())
    assert got["header_names"] == ["cf-access-client-secret"]
    for r in (rig.call("ai.provider.get"), rig.call("ai.provider.key.set", key_payload())):
        assert KEY not in r.text
        assert CF not in r.text
    assert KEY not in (rig.app.path / FILE).read_text()  # the settings file never holds a secret
    got = rig.ok("ai.provider.key.clear", {"request_id": uid()})
    assert got["has_key"] is False
    assert got["header_names"] == ["cf-access-client-secret"]  # the key alone was removed
    got = rig.ok("ai.provider.header.clear", {"request_id": uid(), "name": "cf-access-CLIENT-secret"})
    assert got["header_names"] == []
    assert rig.entries().origins() == frozenset()


@pytest.mark.error_code("VALIDATION_FAILED")
@pytest.mark.parametrize(
    "bad", ["has space\n", " lead", "tab\there", "é-not-ascii", "", pytest.param("k" * 1025, id="1025-chars")]
)
def test_a_key_that_cannot_be_sent_is_refused_and_never_echoed(rig: Rig, bad: str) -> None:
    rig.setup()
    r = rig.call("ai.provider.key.set", key_payload(bad))
    assert r.status_code == 422
    if bad.strip():
        assert bad not in r.text
    assert rig.entries().origins() == frozenset()


@pytest.mark.error_code("HEADER_NAME_INVALID")
@pytest.mark.parametrize("name", ["Host", "Authorization", "x-api-key", "Content-Length", "Proxy-Authorization", "a b"])
def test_a_header_name_finzytrack_sets_itself_is_refused(rig: Rig, name: str) -> None:
    rig.setup()
    assert rig.code("ai.provider.header.set", header_payload(name)) == "HEADER_NAME_INVALID"
    assert rig.entries().origins() == frozenset()


@pytest.mark.error_code("AI_HEADERS_FULL")
def test_at_most_sixteen_request_headers(rig: Rig) -> None:
    rig.setup()
    for i in range(16):
        rig.ok("ai.provider.header.set", header_payload(f"x-h{i}", "v"))
    assert rig.code("ai.provider.header.set", header_payload("x-h16", "v")) == "AI_HEADERS_FULL"
    rig.ok("ai.provider.header.set", header_payload("X-H3", "replaced"))  # a name already there is replaced
    assert len(rig.entries().header_names(HERE)) == 16


# --- the address-change question (T14) ---


@pytest.mark.error_code("AI_ADDRESS_QUESTION")
def test_a_new_address_asks_and_saves_nothing_until_answered(rig: Rig) -> None:
    rig.setup()
    rig.ok("ai.provider.key.set", key_payload())
    rig.ok("ai.provider.header.set", header_payload())
    before = (rig.app.path / FILE).read_bytes()
    r = rig.call("ai.provider.set", {"request_id": uid(), "preset": "other", "address": OTHER, "model": "m"})
    assert body(r)["error"]["code"] == "AI_ADDRESS_QUESTION"
    assert body(r)["error"]["details"] == {
        "host": "other.example.test",
        "saved_for": "ai.example.test",
        "can_keep": True,
    }
    assert (rig.app.path / FILE).read_bytes() == before
    assert rig.entries().origins() == {HERE}


def test_the_same_origin_asks_nothing(rig: Rig) -> None:
    rig.setup()
    rig.ok("ai.provider.key.set", key_payload())
    got = rig.setup("https://AI.example.test:443/v2/")  # another path, the same origin
    assert got["has_key"] is True


@pytest.mark.parametrize("address", ["http://127.0.0.1:1234/v1", "https://ai.example.test:8443/v1", OTHER])
def test_remove_drops_the_key_and_headers(rig: Rig, address: str) -> None:
    rig.setup()
    rig.ok("ai.provider.key.set", key_payload())
    rig.ok("ai.provider.header.set", header_payload())
    got = rig.setup(address, secrets="remove")
    assert got["address"] == address
    assert got["has_key"] is False
    assert got["header_names"] == []
    assert got["elsewhere"] is None
    assert rig.entries().origins() == frozenset()


def test_keep_moves_the_key_and_headers_to_the_new_address(rig: Rig) -> None:
    rig.setup()
    rig.ok("ai.provider.key.set", key_payload())
    rig.ok("ai.provider.header.set", header_payload())
    got = rig.setup(OTHER, secrets="keep")
    assert got["has_key"] is True
    assert got["header_names"] == ["cf-access-client-secret"]
    assert rig.entries().origins() == {THERE}
    assert rig.entries().credentials(THERE).key == Secret(KEY)


@pytest.mark.error_code("AI_KEY_NOT_MOVED")
def test_a_failed_move_leaves_the_key_with_the_old_address_and_nothing_is_sent(rig: Rig) -> None:
    rig.setup()
    rig.ok("ai.provider.key.set", key_payload())
    real = rig.store._replace  # pyright: ignore[reportPrivateUsage]

    def failing(*args: Any, **kw: Any) -> None:
        raise ReplaceFailedError(None, replaced=False)

    rig.store._replace = failing  # pyright: ignore[reportPrivateUsage]
    r = rig.call(
        "ai.provider.set", {"request_id": uid(), "preset": "other", "address": OTHER, "model": "m", "secrets": "keep"}
    )
    assert body(r)["error"]["code"] == "AI_KEY_NOT_MOVED"
    rig.store._replace = real  # pyright: ignore[reportPrivateUsage]
    got = rig.ok("ai.provider.get")
    assert got["address"] == OTHER  # the address was saved
    assert got["has_key"] is False
    assert got["elsewhere"] == "ai.example.test"  # the question is open again
    assert rig.entries().origins() == {HERE}
    rig.reply(Reply(text="never"))
    assert rig.code("ai.provider.test", {"request_id": uid()}) == "AI_ADDRESS_QUESTION"
    assert rig.code("ai.provider.models") == "AI_ADDRESS_QUESTION"
    assert rig.code("ai.provider.key.set", key_payload()) == "AI_ADDRESS_QUESTION"
    assert rig.provider.seen == []
    got = rig.setup(OTHER, secrets="keep")  # answered again: settled
    assert got["elsewhere"] is None
    assert got["has_key"] is True


def test_a_key_saved_by_hand_for_another_origin_blocks_every_call(rig: Rig) -> None:
    rig.setup()
    path = rig.app.path / SECRETS_FOLDER / APP_FILE
    path.parent.mkdir(mode=0o700)
    path.write_bytes(encode_app(AppEntries({THERE: Secret(KEY)}, {})))
    path.chmod(0o600)
    rig.reply(Reply(text="never"))
    assert rig.code("ai.provider.test", {"request_id": uid()}) == "AI_ADDRESS_QUESTION"
    assert rig.code("ai.provider.models") == "AI_ADDRESS_QUESTION"
    assert rig.provider.seen == []
    assert rig.ok("ai.provider.get")["elsewhere"] == "other.example.test"


def test_the_key_source_gives_only_the_saved_origins_credentials(rig: Rig) -> None:
    rig.setup()
    rig.ok("ai.provider.key.set", key_payload())
    rig.ok("ai.provider.header.set", header_payload())
    ready = rig.ai.ready()
    got = ready.key(HERE)
    assert got.key == Secret(KEY)
    assert [n for n, _ in got.headers] == ["cf-access-client-secret"]
    for elsewhere in (THERE, Origin("http", "ai.example.test", 80), Origin("https", "ai.example.test", 444)):
        with pytest.raises(Exception, match=r"^$"):  # the KeySource's refusal (the adapter: `key_unreadable`)
            ready.key(elsewhere)
    path = rig.app.path / SECRETS_FOLDER / APP_FILE
    path.write_bytes(encode_app(AppEntries({HERE: Secret(KEY), THERE: Secret("x")}, {})))  # a hand edit since
    with pytest.raises(Exception, match=r"^$"):
        ready.key(HERE)


# --- test connection and the models list ---


def test_test_connection_records_the_caps_for_the_saved_model(rig: Rig) -> None:
    rig.setup()
    rig.ok("ai.provider.key.set", key_payload())
    rig.ok("ai.provider.header.set", header_payload())
    rig.reply(Reply(calls=(Call("final_result", {"ok": True}, "c1"),)), Reply(text="red"))
    got = rig.ok("ai.provider.test", {"request_id": uid()})
    assert got["tools"] is True
    assert got["images"] is True
    assert got["recorded"] is True
    assert rig.ok("ai.provider.get")["caps"] == {"tools": True, "images": True}
    for seen in rig.provider.seen:
        assert seen.url.startswith(ADDRESS)
        assert seen.headers["authorization"] == f"Bearer {KEY}"
        assert seen.headers["cf-access-client-secret"] == CF
    assert rig.setup()["caps"] == {"tools": True, "images": True}  # the same model keeps them
    assert rig.setup(model="another-model")["caps"] is None


def test_caps_of_a_model_changed_meanwhile_are_not_recorded(rig: Rig) -> None:
    rig.setup()
    real = rig.provider.handle
    calls = {"n": 0}

    async def handle(request: Any) -> Any:
        calls["n"] += 1
        if calls["n"] == 2:  # another window saves another model while the test runs
            await to_thread.run_sync(rig.ai.save, _with_model(rig, "changed"), None)
        return await real(request)

    rig.provider.handle = handle
    rig.reply(Reply(status=400, body=b"{}"), Reply(text="OK"), Reply(text="blue"))
    got = rig.ok("ai.provider.test", {"request_id": uid()})
    assert got["recorded"] is False
    state = rig.ok("ai.provider.get")
    assert state["model"] == "changed"
    assert state["caps"] is None


def _with_model(rig: Rig, model: str) -> Any:
    from dataclasses import replace

    settings = rig.ai.state().settings
    assert settings is not None
    return replace(settings, model=model)


@pytest.mark.error_code("AI_FAILED")
def test_a_failed_test_says_why_in_fixed_words(rig: Rig) -> None:
    rig.setup()
    rig.ok("ai.provider.key.set", key_payload())
    rig.reply(Reply(status=401, body=json.dumps({"error": {"message": f"bad key {KEY}"}}).encode()))
    r = rig.call("ai.provider.test", {"request_id": uid()})
    err = body(r)["error"]
    assert err["code"] == "AI_FAILED"
    assert err["details"] == {"why": "key_refused", "words": "The AI service did not answer: it refused the key."}
    assert KEY not in r.text
    assert rig.ok("ai.provider.get")["caps"] is None


def test_a_test_that_waits_past_the_wait_times_out(rig: Rig) -> None:
    rig.setup(advanced={"wait": 10})
    rig.reply(Reply(hang="before"))
    import app.platform.ai_provider as module

    real = module._call  # pyright: ignore[reportPrivateUsage]
    module._call = lambda call, wait: real(call, 0.3)  # type: ignore[assignment]
    try:
        r = rig.call("ai.provider.test", {"request_id": uid()})
    finally:
        module._call = real  # pyright: ignore[reportPrivateUsage]
    assert body(r)["error"]["details"]["why"] == "timed_out"


def test_the_models_list(rig: Rig) -> None:
    rig.setup(model=None)
    rig.ok("ai.provider.key.set", key_payload())
    listing = {
        "object": "list",
        "data": [
            {"id": "b-model", "object": "model", "created": 0},
            {"id": "a-model", "object": "model", "created": 0},
        ],
    }
    rig.reply(Reply(body=json.dumps(listing).encode(), headers={"content-type": "application/json"}))
    got = rig.ok("ai.provider.models")
    assert got == {"models": ["a-model", "b-model"]}
    assert rig.provider.seen[0].url == "https://ai.example.test/v1/models"
    assert rig.provider.seen[0].method == "GET"


# --- the files ---


@pytest.mark.error_code("AI_SETTINGS_UNAVAILABLE")
def test_a_newer_settings_file_is_never_rewritten(rig: Rig) -> None:
    newer = b'{"format": 2, "anything": true}\n'
    (rig.app.path / FILE).write_bytes(newer)
    assert rig.ok("ai.provider.get")["problem"] == "newer"
    r = rig.call("ai.provider.set", {"request_id": uid(), "preset": "other", "address": ADDRESS})
    assert body(r)["error"] == {**body(r)["error"], "code": "AI_SETTINGS_UNAVAILABLE", "details": {"why": "newer"}}
    assert (rig.app.path / FILE).read_bytes() == newer
    assert rig.code("ai.provider.test", {"request_id": uid()}) == "AI_NOT_SET_UP"


def test_a_damaged_settings_file_is_not_set_up_and_the_next_save_replaces_it(rig: Rig) -> None:
    (rig.app.path / FILE).write_bytes(b'{"format": 1, "preset": "other", "address": "http://ai.example.test"}')
    assert rig.ok("ai.provider.get")["problem"] == "damaged"
    assert rig.code("ai.provider.models") == "AI_NOT_SET_UP"
    assert rig.setup()["problem"] is None


@pytest.mark.error_code("AI_SETTINGS_NOT_SAVED")
def test_a_failed_settings_write_changes_nothing(rig: Rig) -> None:
    def failing(*args: Any, **kw: Any) -> None:
        raise ReplaceFailedError(None, replaced=False)

    rig.ai._replace = failing  # pyright: ignore[reportPrivateUsage]
    assert rig.code("ai.provider.set", {"request_id": uid(), "preset": "other", "address": ADDRESS}) == (
        "AI_SETTINGS_NOT_SAVED"
    )
    assert not (rig.app.path / FILE).exists()


@pytest.mark.error_code("AI_KEYS_UNAVAILABLE")
def test_a_keys_file_not_ours_is_never_rewritten_and_nothing_is_sent(rig: Rig) -> None:
    rig.setup()
    path = rig.app.path / SECRETS_FOLDER / APP_FILE
    path.parent.mkdir(mode=0o700)
    path.write_bytes(b"not the format\n")
    path.chmod(0o600)
    assert rig.ok("ai.provider.get")["keys_problem"] == "damaged"
    assert rig.code("ai.provider.key.set", key_payload()) == "AI_KEYS_UNAVAILABLE"
    assert rig.code("ai.provider.test", {"request_id": uid()}) == "AI_KEYS_UNAVAILABLE"
    assert path.read_bytes() == b"not the format\n"
    assert rig.provider.seen == []


@pytest.mark.error_code("AI_KEY_NOT_SAVED")
def test_a_failed_key_write_changes_nothing(rig: Rig) -> None:
    rig.setup()

    def failing(*args: Any, **kw: Any) -> None:
        raise ReplaceFailedError(None, replaced=False)

    rig.store._replace = failing  # pyright: ignore[reportPrivateUsage]
    assert rig.code("ai.provider.key.set", key_payload()) == "AI_KEY_NOT_SAVED"
    assert not (rig.app.path / SECRETS_FOLDER / APP_FILE).exists()


# --- the window's alone; silent ---


def _dispatch(rig: Rig, caller: Caller, name: str, payload: Any) -> Any:
    d = Dispatcher(REGISTRY, rig.container, to_thread.run_sync, strict=True)
    return asyncio.run(d.call(name, None, payload, caller))


@pytest.mark.parametrize(
    "caller", [Caller("assistant", conversation="chat-1"), Caller("agent", "tests-agent", key="testkey0001")]
)
def test_no_ai_caller_sees_them(rig: Rig, caller: Caller) -> None:
    rig.setup()
    rig.container.agents = True
    for name in NAMES:
        payload: dict[str, Any] = {"request_id": uid()}
        if name == "ai.provider.key.set":
            payload["key"] = KEY
        with pytest.raises(DomainError) as e:
            _dispatch(rig, caller, name, {} if name in ("ai.provider.get", "ai.provider.models") else payload)
        assert e.value.code == ErrorCode.OPERATION_UNKNOWN
    assert rig.entries().origins() == frozenset()


def test_no_ai_provider_tool(rig: Rig) -> None:
    rig.container.agents = True
    agent = Agent(create_app(lambda: rig.container, routers=()))
    assert not [name for name in tools(agent) if name.startswith("ai_")]
    answer = agent.rpc("tools/call", {"name": "ai_provider_get", "arguments": {}})
    assert ADDRESS not in str(answer)


def test_every_ai_provider_operation_is_the_windows_alone() -> None:
    ops = [op for op in REGISTRY.ops if op.name.startswith("ai.")]
    assert sorted(op.name for op in ops) == sorted(NAMES)
    assert all(not op.agents and op.scope == "app" for op in ops)
    # S1038's rule (S1513): a window-only write with no plan says so; the two queries write nothing
    assert all(op.writes == ("config" if op.kind == "stage" else "none") for op in ops)


def test_no_log_line_holds_a_key_header_or_address(rig: Rig, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    rig.setup()
    rig.ok("ai.provider.key.set", key_payload())
    rig.ok("ai.provider.header.set", header_payload())
    rig.reply(Reply(status=401, body=json.dumps({"error": {"message": KEY}}).encode()))
    rig.call("ai.provider.test", {"request_id": uid()})
    rig.call("ai.provider.key.set", key_payload(KEY + "\n"))
    logged = repr(rig.container.log.lines) + caplog.text
    for text in (KEY, CF):
        assert text not in logged


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX mode bits")
def test_a_settings_file_another_account_may_change_is_not_used(rig: Rig) -> None:
    """The address says where your data is sent: a file another account may change is never read as yours."""
    rig.setup()
    path = rig.app.path / FILE
    path.chmod(0o666)
    got = rig.ok("ai.provider.get")
    assert got["problem"] == "shared"
    assert got["address"] is None
    assert rig.code("ai.provider.models") == "AI_NOT_SET_UP"
    assert rig.code("ai.provider.set", {"request_id": uid(), "preset": "other", "address": OTHER}) == (
        "AI_SETTINGS_UNAVAILABLE"
    )


# --- round 1 (verifier F-1..F-8, security red team RT1..RT3) ---


@pytest.mark.error_code("PROVIDER_URL_INSECURE")
@pytest.mark.parametrize("address", ["http://127.0.0.1.:1234/v1", "http://localhost.:1234/v1"])
def test_rt1_a_loopback_name_with_a_trailing_dot_is_refused(rig: Rig, address: str) -> None:
    """`127.0.0.1.` is a name the resolver looks up, not this computer: plain http to it is refused."""
    assert rig.code("ai.provider.set", {"request_id": uid(), "preset": "other", "address": address}) == (
        "PROVIDER_URL_INSECURE"
    )
    assert not (rig.app.path / FILE).exists()


@pytest.mark.parametrize(
    "extra",
    [
        {"top_p": 0.9},
        {"num_ctx": 4096, "top_k": 40},
        {"options": {"mirostat_tau": 5.0, "stop": ["\n\n", 1.5], "seed": -3}, "presence_penalty": -0.25},
    ],
)
def test_f1_extra_settings_with_numbers_are_saved_and_read_back(rig: Rig, extra: dict[str, Any]) -> None:
    got = rig.setup(advanced={"extra": extra})
    assert got["advanced"]["extra"] == extra
    assert rig.ok("ai.provider.get")["advanced"]["extra"] == extra
    assert rig.setup(advanced={"extra": extra})["problem"] is None  # saved again over the file it wrote
    assert rig.ai.ready().model.tuning.extra == extra
    rig.reply(Reply(text="OK"))
    rig.ai.ready()  # nothing else refuses


def test_f1_a_file_this_build_wrote_is_never_damaged_on_read(rig: Rig) -> None:
    (rig.app.path / FILE).write_text(
        json.dumps(
            {
                "format": 1,
                "preset": "other",
                "address": ADDRESS,
                "model": "m",
                "caps": None,
                "temperature": 0.7,
                "answer_tokens": None,
                "steps": 12,
                "wait": 120,
                "extra": {"top_p": 0.95, "deep": {"x": [0.5]}},
            }
        )
    )
    got = rig.ok("ai.provider.get")
    assert got["problem"] is None
    assert got["advanced"]["extra"] == {"top_p": 0.95, "deep": {"x": [0.5]}}


@pytest.mark.error_code("AI_ADDRESS_QUESTION")
def test_rt3_keep_is_offered_only_for_one_host(rig: Rig) -> None:
    rig.setup()
    a, z = Origin("https", "a.example.test", 443), Origin("https", "z.example.test", 443)
    path = rig.app.path / SECRETS_FOLDER / APP_FILE
    path.parent.mkdir(mode=0o700)
    path.write_bytes(encode_app(AppEntries({a: Secret("key-for-a"), z: Secret("key-for-z")}, {})))
    path.chmod(0o600)
    r = rig.call("ai.provider.set", {"request_id": uid(), "preset": "other", "address": OTHER, "model": "m"})
    assert body(r)["error"]["details"]["can_keep"] is False
    keep = {"request_id": uid(), "preset": "other", "address": OTHER, "model": "m", "secrets": "keep"}
    assert rig.code("ai.provider.set", keep) == "AI_ADDRESS_QUESTION"
    assert rig.entries().origins() == {a, z}  # nothing moved
    assert rig.ok("ai.provider.get")["address"] == ADDRESS  # nothing saved
    got = rig.setup(OTHER, secrets="remove")
    assert got["elsewhere"] is None
    assert rig.entries().origins() == frozenset()


@pytest.mark.error_code("AI_HEADERS_FULL")
def test_f4_keep_never_passes_sixteen_headers(rig: Rig) -> None:
    rig.setup(OTHER)
    for i in range(10):
        rig.ok("ai.provider.header.set", header_payload(f"x-b{i}", "v"))
    path = rig.app.path / SECRETS_FOLDER / APP_FILE
    entries = rig.entries()
    headers = dict(entries.headers)
    for i in range(10):
        headers[(HERE, f"x-a{i}")] = Secret("v")
    path.write_bytes(encode_app(AppEntries({}, headers)))
    before = (rig.app.path / FILE).read_bytes()
    keep = {"request_id": uid(), "preset": "other", "address": ADDRESS, "model": "m", "secrets": "keep"}
    assert rig.code("ai.provider.set", keep) == "AI_HEADERS_FULL"
    assert (rig.app.path / FILE).read_bytes() == before
    assert rig.entries().origins() == {HERE, THERE}


@pytest.mark.error_code("SETTINGS_CHANGED")
def test_f5_a_section_opened_before_another_windows_save_is_not_saved(rig: Rig) -> None:
    rig.setup()
    opened = rig.ok("ai.provider.get")["fingerprint"]  # both windows open the section
    rig.ok("ai.provider.set", {"request_id": uid(), "preset": "other", "address": ADDRESS, "model": "m",
                               "advanced": {"temperature": 0.7}, "expected_fingerprint": opened})  # fmt: skip
    stale = {"request_id": uid(), "preset": "other", "address": ADDRESS, "model": "m2", "expected_fingerprint": opened}
    assert rig.code("ai.provider.set", stale) == "SETTINGS_CHANGED"
    got = rig.ok("ai.provider.get")
    assert (got["model"], got["advanced"]["temperature"]) == ("m", 0.7)  # window 1's save stands
    again = {"request_id": uid(), "preset": "other", "address": ADDRESS, "model": "m",
             "advanced": {"temperature": 0.7}, "expected_fingerprint": opened}  # fmt: skip
    assert rig.ok("ai.provider.set", again)["model"] == "m"  # a repeat of the save that won is no conflict


def test_f5_a_test_leaves_the_sections_fingerprint_as_it_was(rig: Rig) -> None:
    rig.setup()
    opened = rig.ok("ai.provider.get")["fingerprint"]
    rig.reply(Reply(calls=(Call("final_result", {"ok": True}, "c1"),)), Reply(text="Red."))
    assert rig.ok("ai.provider.test", {"request_id": uid()})["recorded"] is True
    assert rig.ok("ai.provider.get")["fingerprint"] == opened


def test_f6_caps_are_not_recorded_when_the_preset_changed_meanwhile(rig: Rig) -> None:
    rig.setup("http://127.0.0.1:1234/v1", preset="lm_studio")
    real = rig.provider.handle
    calls = {"n": 0}

    async def handle(request: Any) -> Any:
        calls["n"] += 1
        if calls["n"] == 1:
            settings = rig.ai.state().settings
            assert settings is not None
            await to_thread.run_sync(rig.ai.save, replace(settings, preset="other"), None)
        return await real(request)

    rig.provider.handle = handle
    rig.reply(Reply(calls=(Call("final_result", {"ok": True}, "c1"),)), Reply(text="red"))
    assert rig.ok("ai.provider.test", {"request_id": uid()})["recorded"] is False
    assert rig.ok("ai.provider.get")["caps"] is None


def test_f7_both_files_change_under_the_one_lock(rig: Rig) -> None:
    """Every write of either file happens while the provider's lock is held, so a key's save never lands between an
    address's save and its question's answer."""
    held: list[bool] = []
    real_settings, real_keys = rig.ai._replace, rig.store._replace  # pyright: ignore[reportPrivateUsage]

    def settings_write(*args: Any, **kw: Any) -> None:
        held.append(rig.ai._lock.locked())  # pyright: ignore[reportPrivateUsage]
        real_settings(*args, **kw)

    def keys_write(*args: Any, **kw: Any) -> None:
        held.append(rig.ai._lock.locked())  # pyright: ignore[reportPrivateUsage]
        real_keys(*args, **kw)

    rig.ai._replace = settings_write  # pyright: ignore[reportPrivateUsage]
    rig.store._replace = keys_write  # pyright: ignore[reportPrivateUsage]
    rig.setup()
    rig.ok("ai.provider.key.set", key_payload())
    rig.ok("ai.provider.header.set", header_payload())
    rig.setup(OTHER, secrets="keep")  # privacy-scan: allow secret-entropy (an answer)
    rig.ok("ai.provider.key.clear", {"request_id": uid()})
    assert len(held) == 6  # the settings three times, the keys file three times (key, header, the move)
    assert all(held)


def test_f7_two_windows_at_once_never_leave_a_key_for_another_address(rig: Rig) -> None:
    import threading

    rig.setup()
    errors: list[BaseException] = []

    def move() -> None:
        for i in range(12):
            try:
                rig.ai.save(_with_address(rig, OTHER if i % 2 == 0 else ADDRESS), "keep")
            except DomainError as e:
                errors.append(e)

    def keys() -> None:
        for _ in range(12):
            try:
                rig.ai.set_key(Secret(KEY))
            except DomainError as e:
                errors.append(e)

    threads = [threading.Thread(target=move), threading.Thread(target=keys)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    assert not any(t.is_alive() for t in threads)
    state = rig.ai.state()
    assert state.elsewhere is None  # every key is saved for the address saved now
    assert all(isinstance(e, DomainError) for e in errors)


def _with_address(rig: Rig, address: str) -> Any:
    settings = rig.ai.state().settings
    assert settings is not None
    return replace(settings, address=address)


def test_f7_the_composition_root_wires_the_lazy_llm() -> None:
    import ast
    import inspect

    import app.main

    tree = ast.parse(inspect.getsource(app.main.build_user_container))
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "id", None) == "AiProvider"]
    assert len(calls) == 1
    (llm,) = [a for a in calls[0].args if isinstance(a, ast.Call)][-1:]
    assert getattr(llm.func, "id", None) == "LazyLlm"


def test_f7_no_log_line_at_the_products_levels_holds_an_address(rig: Rig, caplog: pytest.LogCaptureFixture) -> None:
    """The product never lowers the root logger below WARNING (`test_logging_config.py`); at that level no line holds
    the provider's address, key or headers. Stated limit: `httpx2` logs each request's URL at INFO."""
    caplog.set_level(logging.WARNING)
    rig.setup()
    rig.ok("ai.provider.key.set", key_payload())
    rig.ok("ai.provider.header.set", header_payload())
    rig.call("ai.provider.set", {"request_id": uid(), "preset": "other", "address": OTHER, "model": "m"})
    rig.reply(Reply(status=401, body=b"{}"))
    rig.call("ai.provider.test", {"request_id": uid()})
    logged = repr(rig.container.log.lines) + caplog.text
    for text in ("example.test", KEY, CF):
        assert text not in logged


@pytest.mark.error_code("VALIDATION_FAILED")
def test_f8_a_temperature_of_true_is_refused(rig: Rig) -> None:
    payload = {"request_id": uid(), "preset": "other", "address": ADDRESS, "advanced": {"temperature": True}}
    assert rig.call("ai.provider.set", payload).status_code == 422


def test_f3_the_wait_bounds_a_test_in_all_even_when_bytes_keep_arriving() -> None:
    """The adapter's wait is the longest silence; Test connection and the models list are also bounded in all by the
    wait (`_call`), so a provider that drips an answer holds the worker thread at most that long."""
    import anyio

    import app.platform.ai_provider as module
    from app.platform.errors.registry import AiFailedDetails
    from app.platform.llm import Credentials, Limits, words
    from tests.platform.llm_fakes import model

    dripping = Provider(
        "openai", [Reply(calls=(Call("final_result", {"ok": True}, "c1"),), pad=64 * 1024 * 40, drip=0.1)]
    )
    llm = PydanticAiLlm(transport=dripping.transport)

    def call() -> Any:
        return module._call(  # pyright: ignore[reportPrivateUsage]
            lambda: llm.probe(model("openai"), lambda _o: Credentials(), Limits(wait=5.0)), 0.6
        )

    async def main() -> tuple[float, DomainError]:
        start = anyio.current_time()
        with pytest.raises(DomainError) as e:
            await to_thread.run_sync(call)
        return anyio.current_time() - start, e.value

    elapsed, refused = anyio.run(main)
    assert refused.code == ErrorCode.AI_FAILED
    assert refused.details == AiFailedDetails("timed_out", words("timed_out"))
    assert elapsed < 2.5  # the drip alone would take about 4 s, within every silence of 5 s


def test_r2_keep_moves_nothing_when_a_hand_edit_adds_a_host_between_the_check_and_the_write(rig: Rig) -> None:
    """Round 2 (R2-2): the question was asked about one host; if another appears before the keys file is written,
    Keep moves nothing (`_settled`), and the question stays open."""
    rig.setup()
    rig.ok("ai.provider.key.set", key_payload())
    path = rig.app.path / SECRETS_FOLDER / APP_FILE
    third = Origin("https", "third.example.test", 443)
    real = rig.ai._replace  # pyright: ignore[reportPrivateUsage]

    def write_then_edit(*args: Any, **kw: Any) -> None:
        real(*args, **kw)  # the settings' write; then a hand edit of the keys file, before its change
        entries = rig.entries()
        path.write_bytes(encode_app(AppEntries({**entries.keys, third: Secret("key-for-third")}, {})))

    rig.ai._replace = write_then_edit  # pyright: ignore[reportPrivateUsage]
    got = rig.setup(OTHER, secrets="keep")  # privacy-scan: allow secret-entropy (an answer)
    rig.ai._replace = real  # pyright: ignore[reportPrivateUsage]
    assert rig.entries().origins() == {HERE, third}  # nothing moved
    assert got["has_key"] is False
    assert got["elsewhere"] is not None
