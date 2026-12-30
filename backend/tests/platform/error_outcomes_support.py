"""Helpers other test modules use, moved out of `tests.platform.test_error_outcomes` (S1063): a test module never
imports another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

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
    "WRITES_PAUSED": "unknown",  # by its reason (`test_error_outcomes.py`)
    "WRITE_REFUSED_CHECK_FAILED": "not_saved",
}
