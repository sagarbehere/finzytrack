"""The main side of the engine protocol against the committed schema (ADR-0054 decision 2; EP-06, EP-14, EP-16).

`contracts/engine-protocol.schema.json` is generated from the engine's models. The main side decodes replies with
its own strict decoder (it cannot import the engine). These tests hold the decoder to the schema: the version,
ops, refusal keys and line limit agree; every request the main side encodes is valid; every example in the schema
decodes; and a mutated example is refused by the decoder exactly when the schema refuses it.
"""

from __future__ import annotations

import copy
import json
import os
import sys
from pathlib import Path
from typing import Any, cast, get_args

import pytest
from jsonschema import Draft202012Validator

from app.platform.engine import (
    PHASES,
    Committed,
    Decision,
    EngineInfo,
    EngineRefusal,
    GateReached,
    JournalListing,
    OpenAnswer,
    Pong,
    PreviewBalance,
    Progress,
    RefusalKey,
    TryOutcome,
)
from app.platform.engine_protocol import (
    ABS_PATHS,
    MAX_ID,
    MAX_LINE_BYTES,
    OPS,
    PROTOCOL_VERSION,
    REFUSAL_KEYS,
    Accepted,
    PreviewAnswer,
    Violation,
    decode_create,
    decode_create_outcome,
    decode_identify,
    decode_info,
    decode_open,
    decode_pong,
    decode_preview,
    decode_rebuild,
    decode_recover_act,
    decode_recover_list,
    decode_recover_try,
    decode_reply,
    decode_save,
    decode_save_outcome,
    encode_proceed,
    encode_request,
    is_absolute,
)
from tests.host_paths import host, hosted

SCHEMA_PATH = Path(__file__).resolve().parents[3] / "contracts" / "engine-protocol.schema.json"


def schema() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def validator(definition: str) -> Draft202012Validator:
    return Draft202012Validator({"$ref": f"#/$defs/{definition}", "$defs": schema()["$defs"]})


def valid(definition: str, instance: Any) -> bool:
    return bool(validator(definition).is_valid(instance))  # pyright: ignore[reportUnknownMemberType] (jsonschema's stubs)


def examples(definition: str) -> list[dict[str, Any]]:
    found = schema()["$defs"][definition].get("examples", [])
    assert found, f"{definition} has no examples"
    return hosted(found)  # this OS's spelling of their paths (S0131)


def test_version_ops_keys_and_limit_agree_with_the_schema() -> None:
    s = schema()
    assert s["x-protocol-version"] == PROTOCOL_VERSION == 6
    assert s["x-max-line-bytes"] == MAX_LINE_BYTES
    assert tuple(s["x-ops"]) == OPS
    assert s["$defs"]["PingRequest"]["properties"]["id"]["maximum"] == MAX_ID
    assert set(s["$defs"]["RefusalKey"]["enum"]) == set(get_args(RefusalKey.__value__)) == REFUSAL_KEYS


def stem(op: str) -> str:
    """The schema's name for an op's messages (the engine's `messages.model_stem`)."""
    return "".join(part.capitalize() for part in op.split("_"))


@pytest.mark.parametrize("op", OPS)
def test_every_encoded_request_is_valid(op: str) -> None:
    params = examples(f"{stem(op)}Request")[0]["params"]
    raw = encode_request(42, op, params)
    assert raw.endswith(b"\n")
    assert raw.count(b"\n") == 1
    assert valid(f"{stem(op)}Request", json.loads(raw))


def test_an_encoded_request_is_compact() -> None:
    assert encode_request(3, "ping", {}) == b'{"v":6,"id":3,"op":"ping","params":{}}\n'


def decoded(reply: dict[str, Any], op: str) -> object:
    """The decoder's verdict on a reply for `op`: a typed value, an EngineRefusal, or a Violation."""
    rid = reply.get("id") if isinstance(reply.get("id"), int) else 1
    out = decode_reply(json.dumps(reply).encode() + b"\n", rid, op)  # type: ignore[arg-type]
    if not isinstance(out, Accepted):
        return out
    return DECODERS[op](out.result)


DECODERS: dict[str, Any] = {
    "handshake": decode_info,
    "ping": decode_pong,
    "recover_list": decode_recover_list,
    "recover_try": decode_recover_try,
    "recover_act": decode_recover_act,
    "save": decode_save,
    "save_outcome": decode_save_outcome,
    "rebuild": decode_rebuild,
    "identify": decode_identify,
    "open": decode_open,
    "preview": decode_preview,
    "create": decode_create,
    "create_outcome": decode_create_outcome,
}


def test_handshake_examples_decode() -> None:
    for ex in examples("HandshakeReply"):
        info = decoded(ex, "handshake")
        assert isinstance(info, EngineInfo), info
        assert info.protocol == ex["result"]["protocol"]
        assert info.beancount_version == ex["result"]["beancount_version"]


def test_ping_examples_decode() -> None:
    for ex in examples("PingReply"):
        assert decoded(ex, "ping") == Pong()


def test_refusal_examples_decode() -> None:
    for ex in examples("Refusal"):
        out = decoded(ex, ex["op"] or "ping")
        assert out == EngineRefusal(ex["error"]["key"], ex["error"]["message"])


def mutations(example: dict[str, Any]) -> list[dict[str, Any]]:
    """Variants of a valid reply: each key dropped, an unknown key, a wrong version, wrong types, a flipped `ok`."""
    out: list[dict[str, Any]] = []
    for key in example:
        broken = copy.deepcopy(example)
        del broken[key]
        out.append(broken)
    out += [
        {**example, "unknown": 1},
        {**example, "v": 7},
        {**example, "v": "1"},
        {**example, "ok": not example["ok"]},
        {**example, "ok": 1},
        {**example, "id": "1"},
        {**example, "id": -1},
        {**example, "id": 1.5},
        {**example, "id": True},  # a JSON boolean is not an integer (S0035 mutant B5)
        {**example, "v": True},
    ]
    if "result" in example:
        for key in example["result"]:
            broken = copy.deepcopy(example)
            del broken["result"][key]
            out.append(broken)
            wrong = copy.deepcopy(example)
            wrong["result"][key] = [] if not isinstance(example["result"][key], list) else "x"
            out.append(wrong)
        out.append({**example, "result": {**example["result"], "unknown": 1}})
        out.append({**example, "result": []})
        if "protocol" in example["result"]:  # S0035 mutant B9: protocol versions start at 1
            out += [{**example, "result": {**example["result"], "protocol": p}} for p in (0, -1, True)]
    if "error" in example:
        out += [
            {**example, "error": {**example["error"], "key": "protocol.other"}},
            {**example, "error": {"key": example["error"]["key"]}},
            {**example, "error": {**example["error"], "message": 5}},
            {**example, "error": {**example["error"], "extra": 1}},
        ]
    return out


@pytest.mark.parametrize(
    ("definition", "op"),
    [
        ("HandshakeReply", "handshake"),
        ("PingReply", "ping"),
        ("Refusal", None),
        ("RecoverListReply", "recover_list"),
        ("RecoverTryReply", "recover_try"),
        ("RecoverActReply", "recover_act"),
        ("SaveReply", "save"),
        ("SaveOutcomeReply", "save_outcome"),
        ("RebuildReply", "rebuild"),
        ("OpenReply", "open"),
        ("PreviewReply", "preview"),
        ("CreateReply", "create"),
        ("CreateOutcomeReply", "create_outcome"),
    ],
)
def test_the_decoder_refuses_exactly_what_the_schema_refuses(definition: str, op: str | None) -> None:
    for ex in examples(definition):
        reply_op = op or ex["op"] or "ping"
        for variant in mutations(ex):
            schema_ok = valid(definition, variant)
            verdict = decoded(variant, reply_op)
            assert schema_ok == (not isinstance(verdict, Violation)), (variant, verdict)


def test_the_preview_decoder_keeps_each_line_it_is_given() -> None:
    """S0116 round 2, G1: the answer's `line` (a load refusal's, F5) and each new error's `line` (F1) are decoded as
    sent, and a missing line stays missing."""
    ex = examples("PreviewReply")[0]
    result = ex["result"]
    error = {**result["new_errors"][0], "line": 17}
    refused = {**result, "outcome": "refused", "step": "load", "reason": "plugin_failed", "line": 9}
    answer = decoded({**ex, "result": {**refused, "new_errors": [error]}}, "preview")
    assert isinstance(answer, PreviewAnswer), answer
    assert answer.line == 9
    assert [e.line for e in answer.new_errors] == [17]
    unlined = decoded({**ex, "result": {**result, "new_errors": [{**error, "line": None}]}}, "preview")
    assert isinstance(unlined, PreviewAnswer), unlined
    assert unlined.line is None
    assert [e.line for e in unlined.new_errors] == [None]


def test_an_undos_later_changes_are_decoded_and_held_to_their_shape() -> None:
    """Protocol v5 (S0262): an undo's `touched_later` refusal names the later changes by their trail ids. Must not
    pass: `later` not a list, or holding another shape."""
    ex = examples("PreviewReply")[0]
    result = ex["result"]
    prepared = decoded(ex, "preview")
    assert isinstance(prepared, PreviewAnswer), prepared
    assert prepared.later == ()
    ids = ["01938a5c-7e1b-7d2f-9a4e-6b3c8f1d2e01", "01938a5c-7e1b-7d2f-9a4e-6b3c8f1d2e02"]
    refused = {**result, "outcome": "refused", "files": [], "step": "plan", "reason": "touched_later", "later": ids}
    answer = decoded({**ex, "result": refused}, "preview")
    assert isinstance(answer, PreviewAnswer), answer
    assert answer.later == tuple(ids)
    for bad in [{"later": "x"}, {"later": ["Not-An-Id"]}, {"later": [5]}, {"later": None}, {"exact": True}]:
        assert isinstance(decoded({**ex, "result": {**result, **bad}}, "preview"), Violation), bad


def test_bl0001_a_preview_file_the_save_would_create_is_a_violation() -> None:
    """@regression-guard (the decoder already held `pre` to a SHA-256; S0281 states the trust on it). BL-0001's S0161
    condition, met for the first promoted mutators by the trust it names: the engine's unconfined save creates a file at
    `pre` null, so the sidecar must never send one; its plans come only from its own preview, and a preview file whose
    `pre` is not a SHA-256 (null: a create) is refused here. Must not pass: a null, missing or upper-case `pre`."""
    ex = examples("PreviewReply")[0]
    result = ex["result"]
    file = result["files"][0]
    assert isinstance(decoded(ex, "preview"), PreviewAnswer)
    missing = {k: v for k, v in file.items() if k != "pre"}
    for bad in [{**file, "pre": None}, missing, {**file, "pre": "A" * 64}]:
        answer = decoded({**ex, "result": {**result, "files": [bad, *result["files"][1:]]}}, "preview")
        assert isinstance(answer, Violation), bad


def test_a_reply_to_another_request_is_a_violation() -> None:
    ex = examples("PingReply")[0]
    raw = json.dumps({**ex, "id": 7}).encode() + b"\n"
    assert isinstance(decode_reply(raw, 8, "ping"), Violation)
    assert isinstance(decode_reply(json.dumps({**ex, "op": "handshake"}).encode() + b"\n", ex["id"], "ping"), Violation)


def test_a_refusal_of_an_unreadable_request_has_no_id_and_still_decodes() -> None:
    raw = b'{"v":6,"id":null,"op":null,"ok":false,"error":{"key":"protocol.malformed","message":"not JSON"}}\n'
    assert decode_reply(raw, 4, "ping") == EngineRefusal("protocol.malformed", "not JSON")


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"\n",
        b"not json\n",
        b"\xff\n",
        b"[]\n",
        b'{"v":6,"id":1,"op":"ping","ok":true,"result":{"status":"ok"}}',  # no newline: the line was cut
        b'{"v":6,"id":1,"op":"ping","ok":true,"result":{"status":"ok"},"ok":true}\n',  # duplicate key
        b'{"v":6,"id":1,"op":"ping","ok":true,"result":{"status":NaN}}\n',
    ],
)
def test_unreadable_replies_are_violations(raw: bytes) -> None:
    assert isinstance(decode_reply(raw, 1, "ping"), Violation)


def test_a_deeply_nested_reply_is_a_violation_not_a_crash() -> None:
    """S0035 verifier F4(a): nesting that exhausts the parser is an invalid reply."""
    depth = 200_000
    raw = b'{"v":6,"id":1,"op":"ping","ok":true,"result":{"x":' + b"[" * depth + b"]" * depth + b"}}\n"
    assert isinstance(decode_reply(raw, 1, "ping"), Violation)


def test_the_line_limit_is_a_256_mib_guard() -> None:
    """S0120 (ADR-0008 amendment of 2026-11-15): a guard against a broken engine, far above any ledger file; the
    engine's value is the same (the schema's `x-max-line-bytes`: `test_version_ops_keys_and_limit_agree_with_...`)."""
    assert MAX_LINE_BYTES == 256 * 1024 * 1024


def test_an_over_long_reply_is_a_violation() -> None:
    """At the real guard (S0120): one byte over it, with its newline, is a violation before any of it is parsed. The
    line is a zero-filled buffer (its pages are never touched), so the test costs no 256 MiB of work."""
    raw = bytearray(MAX_LINE_BYTES + 2)
    raw[-1] = 0x0A
    out = decode_reply(cast("bytes", raw), 1, "ping")
    assert isinstance(out, Violation)
    assert "longer than" in out.detail


def test_a_cut_reply_is_never_decoded() -> None:
    """INV-01, INV-22 (S0120: a large candidate text arrives whole or not at all): a line that ends without its
    newline, as the reader passes a line cut at the guard, is a violation even when what came is a valid reply."""
    ex = examples("PreviewReply")[0]
    whole = json.dumps(ex, separators=(",", ":")).encode() + b"\n"
    assert not isinstance(decode_reply(whole, ex["id"], "preview"), Violation)
    for cut in (whole[:-1], whole[: len(whole) // 2]):
        assert isinstance(decode_reply(cut, ex["id"], "preview"), Violation)


def test_an_answer_too_large_to_send_is_an_engine_refusal() -> None:
    """S0120: the engine's own refusal of an answer over the guard (`engine.result_too_large`) is a refusal the job
    reads, never a violation that stops the engine."""
    raw = (
        b'{"v":6,"id":3,"op":"preview","ok":false,"error":{"key":"engine.result_too_large",'
        b'"message":"The answer is too long."}}\n'
    )
    out = decode_reply(raw, 3, "preview")
    assert isinstance(out, EngineRefusal), out
    assert out.key == "engine.result_too_large"


# -- Version 2 (S0057; engine-jobs §5.5 bullet 5): a job's messages, the sidecar's proceed, the decision ------------

JOB_MESSAGES = {"ProgressEvent": "progress", "GateEvent": "gate", "CommittedEvent": "committed"}


def test_the_phases_agree_with_the_schema() -> None:
    assert set(schema()["$defs"]["Phase"]["enum"]) == set(PHASES)


def test_an_encoded_proceed_is_valid_and_compact() -> None:
    raw = encode_proceed(7, "save")
    assert raw == b'{"v":6,"id":7,"op":"save","control":"proceed"}\n'
    assert valid("ProceedControl", json.loads(raw))


def decoded_line(msg: dict[str, Any], rid: int, op: str) -> object:
    return decode_reply(json.dumps(msg).encode() + b"\n", rid, op)


@pytest.mark.parametrize("definition", list(JOB_MESSAGES))
def test_job_message_examples_decode(definition: str) -> None:
    for ex in examples(definition):
        out = decoded_line(ex, ex["id"], ex["op"])
        expected = {"progress": Progress(ex.get("phase", "")), "gate": GateReached(), "committed": Committed()}
        assert out == expected[JOB_MESSAGES[definition]], out


def job_mutations(example: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for key in example:
        broken = copy.deepcopy(example)
        del broken[key]
        out.append(broken)
    out += [
        {**example, "unknown": 1},
        {**example, "v": 1},
        {**example, "event": "other"},
        {**example, "event": 1},
        {**example, "ok": True},
        {**example, "id": True},
    ]
    if "phase" in example:
        out += [{**example, "phase": "thinking"}, {**example, "phase": 1}]
    else:
        out.append({**example, "phase": "reading"})
    return out


@pytest.mark.parametrize("definition", list(JOB_MESSAGES))
def test_the_decoder_refuses_exactly_what_the_schema_refuses_for_job_messages(definition: str) -> None:
    for ex in examples(definition):
        for variant in job_mutations(ex):
            schema_ok = valid(definition, variant)
            verdict = decoded_line(variant, ex["id"], ex["op"])
            assert schema_ok == (not isinstance(verdict, Violation)), (variant, verdict)


def test_a_job_message_for_another_request_is_a_violation() -> None:
    ex = examples("GateEvent")[0]
    assert isinstance(decoded_line(ex, ex["id"] + 1, ex["op"]), Violation)
    assert isinstance(decoded_line(ex, ex["id"], "other"), Violation)


INPUTS: dict[str, Any] = {"n": 2, "equal": True, "which": "post", "none": None}
DECISION: dict[str, Any] = {"table": "gate", "version": 1, "inputs": INPUTS}


def test_a_decision_on_a_reply_is_decoded() -> None:
    reply: dict[str, Any] = {**examples("PingReply")[0], "decision": {**DECISION, "output": "pass"}}
    out = decoded_line(reply, reply["id"], "ping")
    assert isinstance(out, Accepted)
    assert out.decision == Decision("gate", 1, {"n": 2, "equal": True, "which": "post", "none": None}, "pass")
    refused: dict[str, Any] = {**examples("Refusal")[0], "decision": {**DECISION, "output": "refused"}}
    verdict = decoded_line(refused, refused["id"], refused["op"])
    assert isinstance(verdict, EngineRefusal)
    assert verdict.decision == Decision("gate", 1, INPUTS, "refused")


@pytest.mark.parametrize(
    "decision",
    [
        {**DECISION, "output": "pass", "extra": 1},
        {**DECISION, "inputs": {"x": {"y": 1}}, "output": "pass"},
        {**DECISION, "inputs": {"x": [1]}, "output": "pass"},
        {**DECISION, "inputs": {"x": 1.5}, "output": "pass"},
        {**DECISION, "inputs": [], "output": "pass"},
        {**DECISION, "version": 0, "output": "pass"},
        {**DECISION, "version": True, "output": "pass"},
        {**DECISION, "table": "", "output": "pass"},
        {**DECISION, "output": ""},
        {**DECISION, "output": 1},
        DECISION,
    ],
)
def test_the_decoder_refuses_exactly_what_the_schema_refuses_for_a_decision(decision: dict[str, Any]) -> None:
    reply: dict[str, Any] = {**examples("PingReply")[0], "decision": decision}
    schema_ok = valid("PingReply", reply)
    verdict = decoded_line(reply, reply["id"], "ping")
    assert schema_ok == (not isinstance(verdict, Violation)), (decision, verdict)
    assert not schema_ok


# -- Recover-all's ops (S0062) --------------------------------------------------------------------------------------

RECOVER_OPS = (  # and the save's (S0063), the rebuild's (S0070), the create's (S0080) and the preview's (S0116)
    "recover_list",
    "recover_try",
    "recover_act",
    "save",
    "save_outcome",
    "rebuild",
    "identify",
    "open",
    "preview",
    "create",
    "create_outcome",
)


def nested_mutations(value: object) -> list[object]:
    """Every variant of `value` with one change at one place inside it: a key dropped, an unknown key, a value made
    a list, a string, null, a negative number, a relative path, or an empty string; a list emptied or given a bad
    item. The decoder must refuse exactly the variants the schema refuses."""
    out: list[object] = []
    replacements: tuple[object, ...] = ([], "x", None, -1, "relative/path", "", True, {"k": 1}, host("/abs"))
    if isinstance(value, dict):
        obj = cast("dict[str, object]", value)
        for key in obj:
            out.append({k: v for k, v in obj.items() if k != key})
            out += [{**obj, key: repl} for repl in replacements]
            out += [{**obj, key: m} for m in nested_mutations(obj[key])]
        out.append({**obj, "unknown": 1})
    elif isinstance(value, list):
        items = cast("list[object]", value)
        out.append([])
        out.append([*items, "x"])
        for i, item in enumerate(items):
            out += [[*items[:i], m, *items[i + 1 :]] for m in nested_mutations(item)]
    return out


@pytest.mark.parametrize("op", RECOVER_OPS)
def test_recover_examples_decode(op: str) -> None:
    for ex in examples(f"{stem(op)}Reply"):
        out = decoded(ex, op)
        assert not isinstance(out, Violation), out


@pytest.mark.parametrize("op", RECOVER_OPS)
def test_the_decoder_refuses_exactly_what_the_schema_refuses_inside_a_recover_result(op: str) -> None:
    definition = f"{stem(op)}Reply"
    for ex in examples(definition):
        variants = nested_mutations(ex["result"])
        assert len(variants) > 20
        for result in variants:
            variant = {**ex, "result": result}
            schema_ok = valid(definition, variant)
            verdict = decoded(variant, op)
            assert schema_ok == (not isinstance(verdict, Violation)), (result, verdict)


@pytest.mark.parametrize("foreign", ["pass", "differs", "superseded", "gone", "changing"])
def test_an_outcome_other_than_loaded_or_moved_breaks_the_protocol(foreign: str) -> None:
    """S0070 (ADR-0068 D1): `rebuild` answers only `loaded` or `moved`; R4's outcomes (an older engine's) are a
    violation, never taken for a result."""
    ex = examples("RebuildReply")[0]
    variant = {**ex, "result": {**ex["result"], "outcome": foreign}}
    assert not valid("RebuildReply", variant)
    assert isinstance(decoded(variant, "rebuild"), Violation)


def test_the_try_result_decodes_to_its_fields() -> None:
    ex = examples("RecoverTryReply")[0]
    out = decoded(ex, "recover_try")
    assert isinstance(out, TryOutcome)
    assert (out.outcome, out.cause, out.path) == ("stopped", "kept_copy", ex["result"]["path"])
    assert out.inspection is not None
    [main] = out.inspection
    assert main.kept[0].name == "main.bean.kept-s1-j7"
    assert main.kept[0].seen.sha256 == "0" * 64
    assert main.backup == host("/app/local/k1/backups/s1-j7/0-main.bean"), "S0090: the backup's path reaches the text"
    missing = {k: v for k, v in ex["result"]["inspection"][0].items() if k != "backup"}
    no_flag = {**ex, "result": {**ex["result"], "inspection": [missing]}}
    assert isinstance(decoded(no_flag, "recover_try"), Violation), "an inspection without `backup` is refused"
    relative = {**ex["result"]["inspection"][0], "backup": "0-main.bean"}
    bad = {**ex, "result": {**ex["result"], "inspection": [relative]}}
    assert isinstance(decoded(bad, "recover_try"), Violation), "a backup that is not an absolute path is refused"


def test_the_listing_decodes_to_its_fields() -> None:
    out = decoded(examples("RecoverListReply")[0], "recover_list")
    assert isinstance(out, JournalListing)
    [j] = out.journals
    assert (j.name, j.readable, j.workspace_key, j.lineage) == ("s1-j7", True, "k1", "lin1")
    assert j.files[0].created is False
    [u] = out.unlisted  # S0077 (BL-0193): a link in place of a journal folder is named as one
    assert (u.folder.endswith(os.sep + os.path.join("local", "k2", "journal")), u.errno, u.linked) == (True, None, True)


def test_no_engine_lock_is_a_refusal_key() -> None:
    assert "engine.no_engine_lock" in REFUSAL_KEYS


@pytest.mark.parametrize(("definition", "op"), [("OpenReply", "open"), ("RebuildReply", "rebuild")])
def test_a_refusals_fields_are_checked_as_the_schema_checks_them(definition: str, op: str) -> None:
    """S0098: `refusal` is one of its words, `line` a line number from 1, `refused` an absolute path; the decoder and
    the schema agree on each, and each bad value is refused by both."""
    for ex in examples(definition):
        good = [{"refusal": "number_failed", "refused": host("/L/main.bean"), "line": 3}]
        bad = [
            {"refusal": "other"},
            {"refusal": "Number_failed"},
            {"line": 0},
            {"line": -1},
            {"line": True},
            {"line": 1.5},
            {"refused": "main.bean"},
        ]
        for fields, expected in [(f, True) for f in good] + [(f, False) for f in bad]:
            variant = copy.deepcopy(ex)
            variant["result"] = {**variant["result"], **fields}
            schema_ok = valid(definition, variant)
            verdict = decoded(variant, op)
            assert schema_ok == expected, (fields, "the schema")
            assert (not isinstance(verdict, Violation)) == expected, (fields, verdict)


# -- each OS's absolute paths (S0127, BL-0279) ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("platform", "path", "absolute"),
    [
        ("darwin", "/Books/a/L.beancount", True),
        ("linux", "/srv/a/L.beancount", True),
        ("darwin", "C:\\Books\\a\\L.beancount", False),
        ("darwin", "Books/a", False),
        ("win32", "C:\\Books\\a\\L.beancount", True),
        ("win32", "\\\\nas\\Books\\L.beancount", True),
        ("win32", "\\\\?\\C:\\Books\\a\\L.beancount", True),
        ("win32", "/Books/a/L.beancount", False),
        ("win32", "\\Books\\a", False),
        ("win32", "C:Books", False),
        ("win32", "Books\\a", False),
        ("win32", "\\\\.\\C:\\a", False),
        ("win32", "", False),
    ],
)
def test_the_codec_reads_each_oss_absolute_paths(platform: str, path: str, absolute: bool) -> None:
    """The engine sends each OS's own paths unchanged; the sidecar's codec takes exactly those (the engine's
    `pathmodel.is_absolute`), so a Windows path reaches the sidecar's texts as the engine named it."""
    assert is_absolute(path, platform) is absolute


def test_the_codec_takes_this_oss_paths_in_a_reply() -> None:
    """@regression-guard on macOS and Linux (it holds on the base): a reply's path is checked by this OS's rule."""
    ex = examples("RecoverTryReply")[0]
    windows = {**ex["result"]["inspection"][0], "backup": "C:\\app\\local\\k1\\backups\\s1-j7\\0-main.bean"}
    reply = {**ex, "result": {**ex["result"], "inspection": [windows]}}
    out = decoded(reply, "recover_try")
    assert isinstance(out, TryOutcome) is is_absolute(windows["backup"], sys.platform)


# -- S0146 (BL-0087): every absolute path a request carries, in the engine's normal form on Windows ---------------

ABS_PATH_PATTERN = r"^(?:/|[A-Za-z]:[\\/]|[\\/]{2})"


def _abs_positions(node: dict[str, Any], defs: dict[str, Any], at: tuple[str, ...] = ()) -> list[str]:
    """Where the schema puts an `AbsPath` under `node`, as `ABS_PATHS` spells it (`*` for each item of a list)."""
    if "$ref" in node:
        return _abs_positions(defs[node["$ref"].rsplit("/", 1)[1]], defs, at)
    if node.get("pattern") == ABS_PATH_PATTERN:
        return [".".join(at)]
    out: list[str] = []
    for sub in node.get("anyOf", []):
        out += _abs_positions(sub, defs, at)
    if node.get("type") == "array":
        out += _abs_positions(node["items"], defs, (*at, "*"))
    for name, sub in node.get("properties", {}).items():
        out += _abs_positions(sub, defs, (*at, name))
    return out


def test_S0146_the_codecs_absolute_paths_are_the_schemas() -> None:
    """The population, built from the schema (every `AbsPath` in every op's params, nested ones included): the codec's
    table holds exactly those, so a path field added to the protocol fails here until the codec normalizes it."""
    defs = schema()["$defs"]
    found = {op: tuple(_abs_positions(defs[f"{stem(op)}Request"]["properties"]["params"], defs)) for op in OPS}
    assert {op: at for op, at in found.items() if at} == dict(ABS_PATHS)
    assert (len(ABS_PATHS), sum(len(at) for _, at in ABS_PATHS)) == (13, 29)  # S0184: `identify`'s `path`


def _respelled(value: Any, steps: list[str], spell: str) -> Any:
    """`value` with the path at `steps` given as `spell` (each item of a list, a missing or null field left)."""
    if not steps:
        return spell if isinstance(value, str) else value
    if steps[0] == "*":
        return [_respelled(v, steps[1:], spell) for v in value]
    d = cast("dict[str, Any]", value) if isinstance(value, dict) else {}
    if d.get(steps[0]) is not None:
        return {**d, steps[0]: _respelled(d[steps[0]], steps[1:], spell)}
    return cast("Any", value)


def _at(value: Any, steps: list[str]) -> list[Any]:
    if not steps:
        return [value]
    if steps[0] == "*":
        return [x for v in value for x in _at(v, steps[1:])]
    d = cast("dict[str, Any]", value) if isinstance(value, dict) else {}
    return _at(d[steps[0]], steps[1:]) if d.get(steps[0]) is not None else []


@pytest.mark.parametrize("op", sorted(dict(ABS_PATHS)))
@pytest.mark.parametrize(
    ("spell", "sent"),
    [
        ("c:\\Books\\main.bean", "C:\\Books\\main.bean"),
        ("\\\\?\\C:\\Books\\main.bean", "C:\\Books\\main.bean"),
        ("\\\\?\\UNC\\nas\\share\\main.bean", "\\\\nas\\share\\main.bean"),
    ],
)
def test_S0146_on_windows_every_absolute_path_of_a_request_reaches_the_engine_normalized(
    op: str, spell: str, sent: str
) -> None:
    """Owner, 2026-11-22: the sidecar normalizes before the engine, wherever a path came from. Every absolute path of
    the op's params spelled so (the schema's example, each path respelled) is sent in the normal form, and the
    request stays valid. Must not pass: one field missed, or any other text touched: a save's new file text that
    starts with a drive (`post`) and the plan's fingerprint text are sent as given."""
    params: dict[str, Any] = schema()["$defs"][f"{stem(op)}Request"]["examples"][0]["params"]
    if op.startswith("copy"):
        params = {**params, "legacy_locks": ["/legacy/data/.write.lock", "/legacy2/data/.write.lock"]}
    if op == "recover_act" and params.get("file") is None:
        params = {**params, "file": "/ledgers/L/main.bean"}
    for where in dict(ABS_PATHS)[op]:
        params = _respelled(params, where.split("."), spell)
    if op == "save":
        params = {**params, "changes": [{**c, "post": spell + "\n"} for c in params["changes"]]}
    raw = json.loads(encode_request(42, op, params, platform="win32"))
    out = raw["params"]
    for where in dict(ABS_PATHS)[op]:
        assert _at(out, where.split(".")), f"the example holds no {where}: the case would be vacuous"
        assert all(v == sent for v in _at(out, where.split("."))), (where, out)
    assert {k: v for k, v in out.items() if k not in {w.split(".")[0] for w in dict(ABS_PATHS)[op]}} == {
        k: v for k, v in params.items() if k not in {w.split(".")[0] for w in dict(ABS_PATHS)[op]}
    }, "nothing but the paths changes"
    if op == "save":
        assert [c["post"] for c in out["changes"]] == [spell + "\n"], "a file's text is never a path"
    assert valid(f"{stem(op)}Request", raw)


@pytest.mark.parametrize("platform", ["darwin", "linux"])
def test_S0146_on_macos_and_linux_a_request_is_sent_as_given(platform: str) -> None:
    """POSIX byte for byte as before: the params are sent as given, a Windows spelling included (the engine there
    takes only its own OS's paths and refuses it)."""
    params = {"root": "c:\\Books\\main.bean", "app_local_data": "/app/./x//", "workspace_key": "k1"}
    want = json.dumps(
        {"v": 6, "id": 7, "op": "open", "params": params}, separators=(",", ":"), ensure_ascii=False
    ).encode()
    assert encode_request(7, "open", params, platform=platform) == want + b"\n"


def test_S0212_the_open_answer_carries_each_kind_of_drive_once() -> None:
    """BL-0166: `drives` is required; each kind is a word the engine has (never `swap`) and appears once; the decoder
    and the schema agree on each."""
    ex = examples("OpenReply")[0]
    good: list[object] = [[], ["best_effort"], ["network_share"], ["best_effort", "network_share"]]
    bad: list[object] = [["swap"], ["best_effort", "best_effort"], "best_effort", None, [1], ["Best_effort"]]
    for drives, expected in [(d, True) for d in good] + [(d, False) for d in bad]:
        variant = copy.deepcopy(ex)
        variant["result"] = {**variant["result"], "drives": drives}
        verdict = decoded(variant, "open")
        assert valid("OpenReply", variant) == expected, (drives, "the schema")
        assert (not isinstance(verdict, Violation)) == expected, (drives, verdict)
        if expected:
            assert isinstance(verdict, OpenAnswer)
            assert verdict.drives == tuple(cast("list[str]", drives))
    missing = copy.deepcopy(ex)
    del missing["result"]["drives"]
    assert isinstance(decoded(missing, "open"), Violation)


def test_a_failed_assertions_numbers_are_decoded_and_held_to_their_shape() -> None:
    """Protocol v4 (S0239): a new error's `balance` reaches the guard as sent; a number not in plain notation, a
    missing or an extra key is a violation, and null is no numbers."""
    ex = examples("PreviewReply")[0]
    result = ex["result"]
    error = result["new_errors"][0]
    answer = decoded(ex, "preview")
    assert isinstance(answer, PreviewAnswer), answer
    assert answer.new_errors[0].balance == PreviewBalance("5", "0", "USD")
    none = decoded({**ex, "result": {**result, "new_errors": [{**error, "balance": None}]}}, "preview")
    assert isinstance(none, PreviewAnswer), none
    assert none.new_errors[0].balance is None
    for bad in (
        {"expected": "5", "actual": "1e3", "commodity": "USD"},
        {"expected": 5, "actual": "0", "commodity": "USD"},
        {"expected": "5", "actual": "0"},
        {"expected": "5", "actual": "0", "commodity": "USD", "off_by": "-5"},
        {"expected": "5", "actual": "0", "commodity": ""},
    ):
        broken = {**ex, "result": {**result, "new_errors": [{**error, "balance": bad}]}}
        assert isinstance(decoded(broken, "preview"), Violation), bad
    missing = {k: v for k, v in error.items() if k != "balance"}
    assert isinstance(decoded({**ex, "result": {**result, "new_errors": [missing]}}, "preview"), Violation)
    withheld = {**error, "balance": {**error["balance"], "actual": None}}  # S0239 round 1: Beancount may have rounded
    held = decoded({**ex, "result": {**result, "new_errors": [withheld]}}, "preview")
    assert isinstance(held, PreviewAnswer), held
    assert held.new_errors[0].balance == PreviewBalance("5", None, "USD")


# -- protocol v6 (S0268): every listed entry's `change` and a changed entry's `old` ----------------------------------


def test_removed_and_changed_entries_are_decoded_with_what_the_plan_does_to_them() -> None:
    ex = examples("PreviewReply")[0]
    answer = decoded(ex, "preview")
    assert isinstance(answer, PreviewAnswer), answer
    assert answer.entries is not None
    assert [e.change for e in answer.entries] == ["added", "removed", "changed"]
    added, removed, changed = answer.entries
    assert (added.old, removed.old) == (None, None)
    assert changed.old is not None
    assert (changed.old.changed, changed.old.payee, changed.old.date) == (("payee", "postings"), "Cab", None)
    assert changed.old.postings is not None
    assert changed.old.postings[0].account == "Expenses:Food"


def test_old_changed_is_kept_in_the_fields_order_whatever_order_it_was_sent_in() -> None:
    ex = examples("PreviewReply")[0]
    entries = copy.deepcopy(ex["result"]["entries"])
    entries[2]["old"]["changed"] = ["postings", "payee"]
    answer = decoded({**ex, "result": {**ex["result"], "entries": entries}}, "preview")
    assert isinstance(answer, PreviewAnswer), answer
    assert answer.entries is not None
    assert answer.entries[2].old is not None
    assert answer.entries[2].old.changed == ("payee", "postings")


def test_the_decoder_refuses_exactly_what_the_schema_refuses_inside_a_listed_entry() -> None:
    """Each listed entry of the example (added, removed, changed) mutated at every place inside it, `change` and `old`
    swapped between them: the codec's verdict is the schema's (its `allOf` holds `old` to `changed`). Must not pass:
    a removed entry read as added, `old` on an added or removed entry, none on a changed one, `changed` empty or naming
    a field twice, a value `changed` does not name."""
    ex = examples("PreviewReply")[0]
    entries = ex["result"]["entries"]
    swaps: list[object] = [
        {**entries[1], "change": "added"},
        {**entries[1], "change": "changed"},
        {**entries[0], "old": entries[2]["old"]},
        {**entries[2], "old": None},
        {**entries[2], "change": "removed"},
        {**entries[2], "old": {**entries[2]["old"], "changed": []}},
        {**entries[2], "old": {**entries[2]["old"], "changed": ["payee", "payee", "postings"]}},
        {**entries[2], "old": {**entries[2]["old"], "changed": ["postings"]}},
        {**entries[2], "old": {**entries[2]["old"], "changed": ["payee", "postings", "date"]}},
        {**entries[2], "old": {**entries[2]["old"], "payee": None}},
        {**entries[2], "old": {**entries[2]["old"], "postings": None}},
    ]
    checked = 0
    for i, entry in enumerate(entries):
        for variant in [*nested_mutations(entry), *swaps]:
            listed: list[object] = [*entries[:i], variant, *entries[i + 1 :]]
            reply: dict[str, Any] = {**ex, "result": {**ex["result"], "entries": listed}}
            schema_ok = valid("PreviewReply", reply)
            verdict = decoded(reply, "preview")
            assert schema_ok == (not isinstance(verdict, Violation)), (variant, verdict)
            checked += 1
    assert checked > 300  # a population, not one case
