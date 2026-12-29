"""Each error code's write outcome, stated by the registry (S1052, BL-1041; G2-broad-review R-16; INV-22).

Spec: the registry gives each code `changes.apply` declares what its refusal proves about the save the request asked
for: `not_saved` (nothing of the change was written), `stale` (nothing written, and the plan no longer holds: preview
again) or `unknown` (it may have been written); a code no save answers has none. `WRITES_PAUSED` is the one code whose
details state it: `earlier_unfinished` is `not_saved`, `unfinished_save` `unknown`. Every error the server answers
answering `changes.apply` carries it as `outcome` (null for a code with none), the window's envelope and an AI app's
tool error alike; an answer to any other operation carries null (round 1, V2: an AI app's `changes_get` poll is never
told "not_saved" about its change).

The oracle is S0264's table (the brief's Decisions; `design/journal/S0264-proposal-review.md`, kept as the frontend's
`EXPECTED` until this slice), written out here by hand, never read from the registry. Must not pass: a code
`changes.apply` declares without an outcome; an outcome on a code it does not declare; any code's outcome other than
the table's; `WRITES_PAUSED {unfinished_save}` (or without details) `not_saved`; the envelope and the tool error
disagreeing; an outcome outside the three words.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any, get_type_hints

import pytest

from app.api.errors import error_body
from app.domain.errors import DomainError
from app.main import REGISTRY
from app.mcp.encoding import error_fields
from app.platform.errors import (
    ErrorCode,
    ErrorSpec,
    WritesPausedDetails,
    error,
    outcome_of,
    outcomes_of,
    registry_problems,
    spec_for,
    specs,
)
from tests.mcp.test_encoder import _sample as sample  # pyright: ignore[reportPrivateUsage]

pytestmark = [pytest.mark.inv("INV-22")]

CONTRACT = Path(__file__).resolve().parents[3] / "contracts" / "openapi.json"

ORACLE: dict[str, str] = {
    "ACK_REQUIRED": "not_saved",  # the confirm's check, before the queue
    "ACK_UNEXPECTED": "not_saved",
    "AGENT_CHANGE_LIMIT": "not_saved",  # S1008: before the claim
    "AGENT_NO_KEY": "not_saved",  # the dispatcher's check, or step 2a before the claim
    "AGENT_READ_ONLY": "not_saved",
    "CHANGE_NOT_FOUND": "unknown",  # never proof of anything
    "CHANGE_NOT_SAVED": "not_saved",  # the save's own "not saved" (engine-jobs §11)
    "CHANGE_OUTCOME_UNKNOWN": "unknown",
    "ENCRYPTED_FILE_NOT_EDITABLE": "not_saved",
    "ENGINE_QUEUE_FULL": "not_saved",  # refused at submit
    "ENGINE_STOPPED": "not_saved",  # before the engine's gate (past it: CHANGE_OUTCOME_UNKNOWN)
    "ENGINE_UNAVAILABLE": "not_saved",  # no engine, or closing, before anything could be written
    "INTERNAL": "unknown",  # a job that raised after its pending record is `unknown` in the trail
    "JOB_CANCELLED": "not_saved",  # only before the commit point
    "LEDGER_EXTERNALLY_CHANGED": "stale",
    "MIRROR_UNAVAILABLE": "not_saved",  # the run's read, before the apply
    "PLAN_EXPIRED": "stale",
    "PLAN_ALREADY_CONFIRMED": "unknown",  # S1052 round 1 (M-1): an earlier apply claimed the plan and may have saved it
    "PLAN_NOT_PROPOSED_BY_CALLER": "not_saved",  # S0286: step 0
    # S1052 round 1 (V1, RT H-1; owner, 2026-12-28: "Record plan in the trail (Rec.)", "can't tell" until it lands,
    # BL-1153): a plan the server no longer knows (a restart, or the store forgot it) may have been saved by an earlier
    # apply; was "stale" in S0264's table, which told an AI app to propose it again
    "PLAN_UNKNOWN": "unknown",
    "PREVIEW_STALE": "stale",
    "TRAIL_RECORD_UNREADABLE": "not_saved",  # refused before the pending record
    "TRAIL_UNAVAILABLE": "not_saved",
    "UNPROMOTED_MUTATOR_ON_REAL_LEDGER": "not_saved",
    "VALIDATION_FAILED": "not_saved",
    "WORKSPACE_NOT_OPEN": "not_saved",  # the gate, or a switch's quiesce of a job that never ran
    "WORKSPACE_NOT_READY": "not_saved",
    "WORKSPACE_UNKNOWN": "not_saved",
    "WRITES_PAUSED": "unknown",  # by its reason (below)
    "WRITE_REFUSED_CHECK_FAILED": "not_saved",
}


def declared() -> frozenset[str]:
    return REGISTRY.get("changes.apply").all_errors()


def test_the_oracle_is_every_code_changes_apply_declares() -> None:
    """The table is the inventory: a code added to the operation fails here until it is classified."""
    assert sorted(declared()) == sorted(ORACLE)


def test_every_code_changes_apply_declares_has_the_tables_outcome_and_no_other_code_has_one() -> None:
    by_code = {str(s.code): s.outcome for s in specs()}
    assert {c: by_code[c] for c in sorted(declared())} == ORACLE
    assert sorted(c for c, o in by_code.items() if o is not None and c not in declared()) == []


@pytest.mark.parametrize(("reason", "outcome"), [("earlier_unfinished", "not_saved"), ("unfinished_save", "unknown")])
def test_writes_paused_is_told_by_its_reason(reason: str, outcome: str) -> None:
    err = error(ErrorCode.WRITES_PAUSED, WritesPausedDetails(reason, None))  # pyright: ignore[reportArgumentType]
    assert outcome_of(err) == outcome


def test_each_code_answers_its_registry_outcome_and_one_with_none_answers_none() -> None:
    for spec in specs():
        details = WritesPausedDetails("unfinished_save", None) if spec.code == ErrorCode.WRITES_PAUSED else None
        if spec.details is not None and details is None:
            continue  # a code with details is answered with them; the details do not change its outcome (below)
        err = error(spec.code, details)  # pyright: ignore[reportArgumentType]
        assert (spec.code, outcome_of(err)) == (spec.code, spec.outcome)


def test_a_malformed_refusal_has_no_outcome_of_its_own() -> None:
    """A `DomainError` the registry does not describe tells nothing (the edge answers it `INTERNAL`); nor does a code's
    refusal with details of another type, so the trail never records one `not_applied` (`settled_of`)."""
    assert outcome_of(DomainError("NOT_A_CODE")) is None
    assert outcome_of(DomainError(ErrorCode.CHANGE_NOT_SAVED)) is None  # its details missing
    assert outcome_of(DomainError(ErrorCode.WRITES_PAUSED)) is None


def test_the_possible_outcomes_of_each_code() -> None:
    """What a code may answer (the contract's shape): its outcome, both for WRITES_PAUSED, none for a code with none."""
    for spec in specs():
        want: tuple[str, ...] = () if spec.outcome is None else (spec.outcome,)
        if spec.code == ErrorCode.WRITES_PAUSED:
            want = ("not_saved", "unknown")
        assert (spec.code, outcomes_of(spec)) == (spec.code, want)


def _sample(spec: ErrorSpec) -> DomainError:
    """A refusal of `spec`'s code with details of its declared type, built from the dataclass's fields."""
    if spec.details is None:
        return error(spec.code)  # pyright: ignore[reportArgumentType]
    if spec.details is WritesPausedDetails:
        return error(spec.code, WritesPausedDetails("earlier_unfinished", None))  # pyright: ignore[reportArgumentType]
    return error(spec.code, _instance(spec.details))  # pyright: ignore[reportArgumentType]


def _instance(kind: type[Any]) -> Any:
    """Details of `kind` (S0232 round 1's sampler: closed words as themselves, free text as a mark)."""
    hints = get_type_hints(kind)
    return kind(**{f.name: sample(hints[f.name], "MARK") for f in dataclasses.fields(kind)})


def test_the_window_and_an_ai_app_are_told_the_same_outcome_for_every_code() -> None:
    """R-49's direction: the envelope (`error_body`) and the tool error (`error_fields`) agree, for an answer to
    `changes.apply` (its outcome) and to any other operation (null)."""
    for spec in specs():
        err = _sample(spec)
        window = error_body(spec, "r1", None, err, saves=True)["error"]["outcome"]
        agent = error_fields(err, outcome_of(err))["outcome"]
        assert (spec.code, window, agent) == (spec.code, outcome_of(err), outcome_of(err))
        other = (error_body(spec, "r1", None, err)["error"]["outcome"], error_fields(err)["outcome"])
        assert (spec.code, other) == (spec.code, (None, None))


def test_an_answer_without_a_refusal_carries_its_codes_outcome_on_the_save_only() -> None:
    """`ROUTE_NOT_FOUND` and the edge's `INTERNAL` are answered with no `DomainError` (`app.api.errors`)."""
    for code in (ErrorCode.ROUTE_NOT_FOUND, ErrorCode.INTERNAL):
        spec = spec_for(code)
        assert spec is not None
        assert error_body(spec, "r1", None, None, saves=True)["error"]["outcome"] == spec.outcome
        assert error_body(spec, "r1", None, None)["error"]["outcome"] is None


def test_the_contract_carries_each_codes_possible_outcomes() -> None:
    doc = json.loads(CONTRACT.read_text(encoding="utf-8"))
    schemas = doc["components"]["schemas"]
    union = schemas["ErrorEnvelope"]["properties"]["error"]["oneOf"]
    seen: dict[str, tuple[str, ...]] = {}
    for member in union:
        shape = schemas[member["$ref"].rsplit("/", 1)[1]]
        prop = shape["properties"]["outcome"]
        assert "outcome" in shape["required"]
        code = shape["properties"]["code"]["const"]
        if prop.get("type") == "null":
            seen[code] = ()
            continue
        values, null = prop["anyOf"]  # its outcomes beside null (any other operation's answer, round 1)
        assert null == {"type": "null"}, (code, prop)
        seen[code] = (values["const"],) if "const" in values else tuple(sorted(values["enum"]))
    assert seen == {str(s.code): outcomes_of(s) for s in specs()}


@pytest.mark.parametrize("bad", ["saved", "not saved", "", "NOT_SAVED"])
def test_an_outcome_outside_the_three_words_is_refused(bad: str) -> None:
    spec = spec_for(ErrorCode.CHANGE_NOT_SAVED)
    assert spec is not None
    broken = dataclasses.replace(spec, outcome=bad)
    assert registry_problems((broken,)) == [f"CHANGE_NOT_SAVED: outcome {bad!r} is not not_saved, stale or unknown"]


def test_the_codes_changes_apply_declares_that_may_pass_are_the_windows_oracle() -> None:
    """The window's re-send waits and asks again on a refusal the server marks `retryable` (S0264 fix round 3; since
    S1052 read from each answer, `applyOutcome.ts`): which declared codes the registry marks so is pinned here, the
    list `applyOutcome.test.ts` holds as its oracle (`PASSING`)."""
    passing = sorted(c for c in declared() if (s := spec_for(c)) is not None and s.retryable)
    assert passing == [
        "ENGINE_QUEUE_FULL",
        "ENGINE_STOPPED",
        "ENGINE_UNAVAILABLE",
        "MIRROR_UNAVAILABLE",
        "WORKSPACE_NOT_READY",
    ]
