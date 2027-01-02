"""`import.commit` on the protocol (S1538): its one typed request (BL-1173), the schema that states it, and a preview
then a save on the real file system."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from pydantic import BaseModel

from ledger_engine.ledger.core import import_commit as ic
from ledger_engine.protocol import messages
from ledger_engine.protocol.preview import import_request
from tests.ledger.import_commit_support import BANK, FOOD, H1, H2, draft, request, wire
from tests.save_ops_support import Channel, engine
from tests.save_ops_support import request as sent

pytestmark = [pytest.mark.inv("INV-01"), pytest.mark.inv("INV-14"), pytest.mark.inv("INV-22")]

MAIN = (
    'option "operating_currency" "USD"\n'
    f"2024-01-01 open {BANK}\n"
    f"2024-01-01 open {FOOD}\n"
    f"2024-02-10 balance {BANK}  0 USD\n"
)
SCHEMA = json.loads(
    (Path(__file__).resolve().parents[2] / "contracts" / "engine-protocol.schema.json").read_text("utf-8")
)


class World:
    def __init__(self, tmp: Path) -> None:
        self.main = tmp / "L" / "main.bean"
        self.main.parent.mkdir()
        self.main.write_bytes(MAIN.encode())
        self.ald = tmp / "app"
        (self.ald / "locks").mkdir(parents=True)
        (tmp / "cache").mkdir()
        self.params = {
            "root": str(self.main),
            "app_local_data": str(self.ald),
            "workspace_key": "k1",
            "lineage": "lin1",
        }
        self.generation = self.open()

    def send(self, op: str, params: dict[str, Any], *, proceed: bool = False) -> dict[str, Any]:
        return json.loads(engine(self.ald).handle(sent(op, params, 3), Channel(3, proceed=proceed)))

    def open(self) -> int:
        o = {**self.params, "floor": 0, "today": "2026-11-14", "built_at": "2026-11-14T10:00:00+05:30"}
        reply = self.send("open", o)
        assert reply["ok"], reply
        return int(reply["result"]["number"])

    def preview(self, req: dict[str, Any], mutator: str = ic.MUTATOR) -> dict[str, Any]:
        return self.send("preview", {**self.params, "generation": self.generation, "mutator": mutator, "request": req})


@pytest.fixture
def ws(tmp_path: Path) -> World:
    return World(tmp_path)


def test_an_import_is_previewed_saved_and_not_taken_twice(ws: World) -> None:
    req = wire(request(draft(H1), draft(H2, date="2024-02-20", amount="10")))
    result = ws.preview(req)["result"]
    assert result["outcome"] == "prepared", result
    assert ws.main.read_bytes().decode() == MAIN  # a preview writes nothing
    assert [(e["change"], e["date"]) for e in result["entries"]] == [("added", "2024-02-03"), ("added", "2024-02-20")]
    assert {(d["account"], d["delta"]) for d in result["net_effect"]} == {(BANK, "5.50"), (FOOD, "-5.50")}
    (err,) = result["new_errors"]
    assert (err["type"], err["account"], err["balance"]["actual"]) == ("BalanceError", BANK, "-4.50")
    (f,) = result["files"]
    save = {
        **ws.params,
        "session": "s1",
        "job": "j1",
        "changes": [{"path": f["path"], "pre": f["pre"], "post": f["text"]}],
        "fingerprint": result["fingerprint"],
        "confine": None,
    }
    saved = ws.send("save", save, proceed=True)
    assert saved["result"]["outcome"] == "saved", saved
    assert ws.main.read_bytes().decode() == f["text"]
    ws.generation = ws.open()
    again = ws.preview(req)["result"]
    assert (again["outcome"], again["step"], again["reason"], again["files"]) == (
        "refused",
        "plan",
        "import_key_in_ledger",
        [],
    )
    assert again["detail"].startswith("drafts[0]: ")


def without(name: str) -> dict[str, Any]:
    r = wire(request(draft()))
    del r["drafts"][0][name]
    return r


def changed(**over: Any) -> dict[str, Any]:
    r = wire(request(draft()))
    r["drafts"][0].update(over)
    return r


ANCHOR = {"account": BANK, "amount": "-4.50", "currency": "USD", "keys": [H1]}
BAD: dict[str, dict[str, Any]] = {
    "nothing": {},
    "no draft": {"drafts": []},
    "another field": {"drafts": wire(request(draft()))["drafts"], "force": True},
    **{f"no {n}": without(n) for n in wire(request(draft()))["drafts"][0]},
    "metadata": changed(meta=[{"key": "id", "kind": "text", "value": "x"}]),
    "anchor metadata": changed(anchor={**ANCHOR, "meta": []}),
    "no keys": changed(anchor={**ANCHOR, "keys": []}),
    "no anchor amount": changed(anchor={**ANCHOR, "amount": None}),
    "a number as a number": changed(anchor={**ANCHOR, "amount": -4.5}),
    "another flag": changed(flag="P"),
    "a posting with a price": changed(
        others=[{"account": FOOD, "amount": "4.50", "currency": "USD", "price": {"form": "@"}}]
    ),
}


def _schema_takes(req: dict[str, Any]) -> bool:
    params = {
        "root": "/L/main.bean",
        "app_local_data": "/app",
        "workspace_key": "k1",
        "lineage": "lin1",
        "generation": 1,
        "mutator": ic.MUTATOR,
        "request": req,
    }
    v = Draft202012Validator({"$ref": "#/$defs/PreviewParams", "$defs": SCHEMA["$defs"]})
    return bool(v.is_valid(params))  # pyright: ignore[reportUnknownMemberType] (jsonschema's stubs)


@pytest.mark.parametrize("name", sorted(BAD))
def test_a_request_of_another_shape_is_refused_by_the_engine_and_the_schema(ws: World, name: str) -> None:
    reply = ws.preview(BAD[name])
    assert not reply["ok"], reply
    assert reply["error"]["key"] == "protocol.invalid_params"
    assert "4.5" not in reply["error"]["message"]  # fields, never values
    assert not _schema_takes(BAD[name])


def test_the_schema_takes_what_the_engine_takes() -> None:
    assert _schema_takes(wire(request(draft(), draft(H2, others=(ic.Other(None, None, None),)))))
    (example,) = SCHEMA["$defs"]["ImportCommitRequest"]["examples"]
    assert _schema_takes(example)


def test_an_unfinished_draft_is_a_refusal_not_a_fault(ws: World) -> None:
    result = ws.preview(wire(request(draft(others=(ic.Other(None, "4.50", "USD"),)))))["result"]
    assert (result["outcome"], result["reason"]) == ("refused", "draft_incomplete")


def test_another_mutators_request_still_goes_to_its_producer(ws: World) -> None:
    result = ws.preview(wire(request(draft())), mutator="txn.batch")["result"]
    assert (result["outcome"], result["reason"]) == ("refused", "bad_request")


def _fields(model: type[BaseModel]) -> list[str]:
    return list(model.model_fields)


def test_the_wires_model_and_the_cores_value_are_one_shape() -> None:
    """The core imports no pydantic, so its value is written beside the model: every field, by its name, carried."""
    pairs = [
        (messages.ImportCommitRequest, ic.Request),
        (messages.ImportDraft, ic.Draft),
        (messages.ImportAnchor, ic.Anchor),
        (messages.ImportPosting, ic.Other),
    ]
    for model, value in pairs:
        assert _fields(model) == [f.name for f in dataclasses.fields(value)]
    r = request(draft((H1, "v1:upi:1"), txn_date="2024-02-01", memo="m", tags=("t",), links=("l",), flag="!"))
    assert import_request(messages.ImportCommitRequest.model_validate(wire(r))) == r
