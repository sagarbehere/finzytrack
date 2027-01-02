"""The error registry: one entry per code, plain-language parts, and a test through the API for every code (S0046).

Spec: ARCHITECTURE.md §6.1 (the registry in `app.platform.errors` is the single source for codes; each code declares
its class, a `retryable` flag, a plain-language message, the data-safety statement, the next step and a typed
`details` model), §6.5 and EP-27 (what happened, whether the data is safe, what to do next), §6.7 ("every registry
code has at least one test, tagged `@pytest.mark.error_code("CODE")`, that triggers it through the API … a check
fails when a code is unused or untested"), EP-13 (the taxonomy; codes compared, never messages). Each rule sits beside
the planted registry or test tree that must not pass (EP-29).
"""

from __future__ import annotations

import ast
import dataclasses
from collections.abc import Iterable
from pathlib import Path

import pytest

from app.domain.errors import Conflict, ErrorClass, Internal, Invalid, NotFound
from app.platform.errors import ErrorCode, ErrorSpec, error, registry_problems, spec_for, specs

TESTS = Path(__file__).resolve().parents[1]


def tagged_codes(sources: Iterable[str]) -> set[str]:
    """Every code named by a `pytest.mark.error_code("…")` marker in these test sources."""
    out: set[str] = set()
    for text in sources:
        for node in ast.walk(ast.parse(text)):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "error_code"
                and isinstance(node.func.value, ast.Attribute)
                and node.func.value.attr == "mark"
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                out.add(node.args[0].value)
    return out


def untested(codes: Iterable[str], sources: Iterable[str]) -> list[str]:
    return sorted(set(codes) - tagged_codes(sources))


def _test_sources() -> list[str]:
    return [p.read_text(encoding="utf-8") for p in sorted(TESTS.rglob("test_*.py"))]


def test_every_registry_code_has_a_tagged_test_through_the_api() -> None:
    assert untested((s.code for s in specs()), _test_sources()) == []


def test_every_tagged_code_is_in_the_registry() -> None:
    assert sorted(tagged_codes(_test_sources()) - {s.code for s in specs()}) == []


@pytest.mark.parametrize(
    "source",
    [
        pytest.param("def test_x(): pass\n", id="no marker"),
        pytest.param('@pytest.mark.inv("WORKSPACE_UNKNOWN")\ndef test_x(): pass\n', id="another marker"),
        pytest.param('# @pytest.mark.error_code("WORKSPACE_UNKNOWN")\n', id="a comment"),
        pytest.param('"""pytest.mark.error_code("WORKSPACE_UNKNOWN")"""\n', id="a docstring"),
        pytest.param('@pytest.mark.error_code("WORKSPACE_UNKNOWNX")\ndef test_x(): pass\n', id="another code"),
    ],
)
def test_a_code_without_a_tagged_test_is_reported(source: str) -> None:
    assert untested(["WORKSPACE_UNKNOWN"], [source]) == ["WORKSPACE_UNKNOWN"]


def test_a_tagged_test_counts() -> None:
    source = '@pytest.mark.error_code("WORKSPACE_UNKNOWN")\ndef test_x(): pass\n'
    assert untested(["WORKSPACE_UNKNOWN"], [source]) == []


def test_the_registry_passes_its_own_check() -> None:
    assert registry_problems(specs()) == []


def test_the_code_enum_and_the_registry_name_the_same_codes() -> None:
    assert sorted(c.value for c in ErrorCode) == sorted(s.code for s in specs())


def test_the_codes_of_architecture_6_1_this_slice_raises_have_their_classes() -> None:
    expected = {
        "VALIDATION_FAILED": ErrorClass.INVALID,
        "ROUTE_NOT_FOUND": ErrorClass.NOT_FOUND,
        "WORKSPACE_UNKNOWN": ErrorClass.NOT_FOUND,
        "WORKSPACE_NOT_OPEN": ErrorClass.CONFLICT,
        "WORKSPACE_NOT_READY": ErrorClass.CONFLICT,
        # S0058 (engine-jobs §11; ARCHITECTURE §6.1 "their class ... join with the engine-jobs slice"): a full queue
        # and an engine that is down are a dependency busy or down; a Cancel is the user's own end of the request.
        "ENGINE_QUEUE_FULL": ErrorClass.UNAVAILABLE,
        "JOB_CANCELLED": ErrorClass.CONFLICT,
        "ENGINE_STOPPED": ErrorClass.UNAVAILABLE,
        "ENGINE_UNAVAILABLE": ErrorClass.UNAVAILABLE,
        # S0204 (BL-0126; ARCHITECTURE §6.1's `Unavailable` row: try again): a workspace route's mirror read got nothing
        "MIRROR_UNAVAILABLE": ErrorClass.UNAVAILABLE,
        # S0205 (BL-0215; ARCHITECTURE §6.1's `Conflict` row): the ledger changed and its copy could not follow
        "MIRROR_NOT_UPDATED": ErrorClass.CONFLICT,
        # S0058 round 1 (verifier F5): a writing job cut past its commit point, until BL-0151 resolves it from disk
        "CHANGE_OUTCOME_UNKNOWN": ErrorClass.UNAVAILABLE,
        # S0063 (engine-jobs §11, ARCHITECTURE §6.1's `Conflict` row: state moved underneath, or a pause to clear):
        # the save's refusals and its "not saved"
        "LEDGER_EXTERNALLY_CHANGED": ErrorClass.CONFLICT,
        "WRITES_PAUSED": ErrorClass.CONFLICT,
        "CHANGE_NOT_SAVED": ErrorClass.CONFLICT,
        # S0088 (engine-jobs §7, §11; ARCHITECTURE §6.1's `Unavailable` row: busy, Try again): the open's tries
        "LEDGER_CHANGING": ErrorClass.UNAVAILABLE,
        # S0117 (BL-0106; ARCHITECTURE §6.1): the write contract's refusals and its Save anyway, and the confirm's
        "ACK_REQUIRED": ErrorClass.CONTRACT_REFUSED,
        "ACCOUNT_UNKNOWN": ErrorClass.CONTRACT_REFUSED,  # S0236 (INV-15)
        "PAD_NOT_OFFERED": ErrorClass.CONTRACT_REFUSED,  # S2000 (BL-0645): a policy refusal before any plan
        "EARLIER_PAD_FILLS_SECURITY": ErrorClass.CONTRACT_REFUSED,  # S2000 round 3: as PAD_NOT_OFFERED
        "PAD_AMBIGUOUS": ErrorClass.CONTRACT_REFUSED,  # S2006 fix round 2: a policy refusal before any plan
        "PAD_FILLS_UNKNOWN": ErrorClass.CONTRACT_REFUSED,  # S1070: what a pad fills is not told, before any plan
        "CHECK_DOES_NOT_AGREE": ErrorClass.CONTRACT_REFUSED,  # S2003: an AI's failing balance check (ADR-0076 d5)
        "EDIT_SENT_TO_ADD": ErrorClass.INVALID,  # S0333: the wrong tool, told before the input is read
        "ACK_UNEXPECTED": ErrorClass.CONTRACT_REFUSED,  # S0117 round 1 (verifier V2)
        "WRITE_REFUSED_UNINTENDED_CHANGE": ErrorClass.CONTRACT_REFUSED,
        "WRITE_REFUSED_CHECK_FAILED": ErrorClass.CONTRACT_REFUSED,
        "ENCRYPTED_FILE_NOT_EDITABLE": ErrorClass.CONTRACT_REFUSED,
        "LEDGER_FILE_TOO_LARGE": ErrorClass.CONTRACT_REFUSED,  # S0120: a preview answer over the protocol's guard
        "CHANGE_TOO_LARGE": ErrorClass.CONTRACT_REFUSED,  # S1060: a change too large for one activity-list record
        "UNDO_TOO_LARGE": ErrorClass.CONTRACT_REFUSED,  # S1060 round 1: an undo too large for one record
        "PLAN_EXPIRED": ErrorClass.NOT_FOUND,
        "PLAN_ALREADY_CONFIRMED": ErrorClass.CONFLICT,  # S0117 round 1 (red team RT-F2)
        "PLAN_UNKNOWN": ErrorClass.NOT_FOUND,  # S0117 round 3 (verifier V-R3-5)
        "PREVIEW_STALE": ErrorClass.CONFLICT,
        "UNPROMOTED_MUTATOR_ON_REAL_LEDGER": ErrorClass.FORBIDDEN,
        # S0173 (ADR-0019's failed open phases; ARCHITECTURE §6.1's `Conflict` row lists RECOVERY_BLOCKED): the
        # workspace's state on disk stops the open; the boot reports them first, the open's route raises them
        "LEDGER_UNAVAILABLE": ErrorClass.CONFLICT,
        "WS_CONFIG_INVALID": ErrorClass.CONFLICT,
        "NEWER_WORKSPACE": ErrorClass.CONFLICT,
        "RECOVERY_BLOCKED": ErrorClass.CONFLICT,
        # S0183 (ADR-0019's app phases, BL-0341): the app's own state on disk (the workspace registry) stops the
        # boot; reported by `GET /api/boot`, and since S0188 the switch's route refuses with them
        "APP_CONFIG_INVALID": ErrorClass.CONFLICT,
        "NEWER_APP_STATE": ErrorClass.CONFLICT,
        "APP_CONFIG_UNREADABLE": ErrorClass.CONFLICT,
        # S0184: the boot's open refused (the ledger, its cache folder or the registry), a state to change first
        "WORKSPACE_NOT_OPENED": ErrorClass.CONFLICT,
        # S0188: a switch asked for while the boot or another switch runs (a state that ends by itself)
        "OPEN_UNDER_WAY": ErrorClass.CONFLICT,
        # S0228 (shared-layer §5; ARCHITECTURE §6.1): a page's cursor of another generation is state moved underneath
        # (try again from the first page); one of another list or other filters, and a refused query, are the
        # request's own mistake
        "CURSOR_STALE": ErrorClass.CONFLICT,
        "CURSOR_MISMATCH": ErrorClass.INVALID,
        "QUERY_REFUSED": ErrorClass.INVALID,
        # S0230 (the architecture read's overflow; shared-layer §2.3): a name the registry does not hold, or an
        # operation not offered to this caller (`agents=False`), is not found, as a tool not listed
        "OPERATION_UNKNOWN": ErrorClass.NOT_FOUND,
        # S0188 round 2: a switch asked for after the switch met an unexpected exception (fail-stop; a restart ends it)
        "SWITCH_BROKEN": ErrorClass.CONFLICT,
        "CONFIRMATION_CHANGED": ErrorClass.CONFLICT,
        # S0194 (BL-0115): the caller gate's refusals, before any route (ARCHITECTURE §6.1's Forbidden and Invalid rows)
        "CALLER_NOT_ALLOWED": ErrorClass.FORBIDDEN,
        "REQUEST_TOO_LARGE": ErrorClass.INVALID,
        # S2500 (B-core B.3, B.11): a recipe refused as a whole by `dashboards.validate`
        "RECIPE_TOO_LARGE": ErrorClass.INVALID,
        "FORMAT_NEWER": ErrorClass.INVALID,
        # S2502 (B-core B.11): `dashboards.catalog`'s unknown section or entry
        "CATALOG_SECTION_UNKNOWN": ErrorClass.NOT_FOUND,
        "CATALOG_ENTRY_UNKNOWN": ErrorClass.NOT_FOUND,
        "DASHBOARD_UNKNOWN": ErrorClass.NOT_FOUND,  # S2505: dashboards.get, validate {id}
        "NOT_SHIPPED": ErrorClass.NOT_FOUND,  # S2505: dashboards.get {source: shipped}
        "TOO_MANY_DASHBOARDS": ErrorClass.CONFLICT,  # S2505: the folder's state, not the request's
        "TOO_MANY_THEMES": ErrorClass.CONFLICT,  # S2513: the same, of the themes' folder
        # S2514 (B-core B.11): dashboards.run's refusals; a run past its time is the request's, as a slow query's is
        "RECIPE_INVALID": ErrorClass.INVALID,
        "WIDGET_UNKNOWN": ErrorClass.NOT_FOUND,
        "ANSWER_TOO_LARGE": ErrorClass.INVALID,  # S2520: an AI app's dashboards.run
        "RUN_BUSY": ErrorClass.UNAVAILABLE,
        # S0232 (shared-layer §2.4, §4.2; ARCHITECTURE §6.1): the agents' caller policy is permission (Forbidden); the
        # in-flight bound is a dependency busy (Unavailable: try again)
        "AGENT_ACCESS_OFF": ErrorClass.FORBIDDEN,
        "AGENT_NO_KEY": ErrorClass.FORBIDDEN,  # S0331: an AI app's call with no key the list admits
        "AGENT_READ_ONLY": ErrorClass.FORBIDDEN,  # S1008 (K2): a "Read only" key's call of a tool that is not a query
        "AGENT_CHANGE_LIMIT": ErrorClass.FORBIDDEN,  # S1008 (K2): an AI app's change past its changes per hour
        "PLAN_NOT_PROPOSED_BY_CALLER": ErrorClass.FORBIDDEN,  # S0286: an AI caller's apply of another's plan
        "TRAIL_UNAVAILABLE": ErrorClass.UNAVAILABLE,  # S0238: the trail's pending record could not be written
        "CHANGE_NOT_FOUND": ErrorClass.NOT_FOUND,  # S0238 round 1 (F2): no record of an id not issued here
        "TRAIL_UNREADABLE": ErrorClass.UNAVAILABLE,  # S0240: the trail's folder could not be opened or listed
        "TRAIL_RECORD_UNREADABLE": ErrorClass.UNAVAILABLE,  # S0240 round 2: a change record could not be read
        "TRAIL_RECORDS_DAMAGED": ErrorClass.UNAVAILABLE,  # S0240 round 3: a damaged change record refuses the list
        "TRAIL_SET_ASIDE_FAILED": ErrorClass.UNAVAILABLE,  # S0240 round 3: the set-aside could not move every record
        "AGENT_SWITCH_NOT_SAVED": ErrorClass.UNAVAILABLE,  # S0248: the switch's file could not be written just now
        # S0323 (BL-0518, K1a): the AI app keys' routes
        "AGENT_KEYS_UNAVAILABLE": ErrorClass.UNAVAILABLE,  # the list is damaged, newer, unreadable or shared (INV-22)
        "AGENT_KEYS_FULL": ErrorClass.CONFLICT,
        "AGENT_KEY_NAME_TAKEN": ErrorClass.CONFLICT,
        "AGENT_KEY_UNKNOWN": ErrorClass.NOT_FOUND,
        "AGENT_KEY_REVOKED": ErrorClass.CONFLICT,
        "AGENT_KEY_NOT_REVOKED": ErrorClass.CONFLICT,
        "AGENT_KEYS_NOT_SAVED": ErrorClass.UNAVAILABLE,  # the write failed before its rename: nothing changed
        "AGENT_KEY_BLOCKED": ErrorClass.UNAVAILABLE,  # the same, for a change of a key: blocked until a restart
        "AGENT_KEY_REVOKE_NOT_SAVED": ErrorClass.UNAVAILABLE,  # S0323 round 1 (RT-4): the same, in a revoke's words
        # S0267 (W2c, `changes.propose_undo`): the trail's or the file's state refuses an undo (`Conflict`)
        "CHANGE_NOT_APPLIED": ErrorClass.CONFLICT,
        "CHANGE_NOT_SETTLED": ErrorClass.CONFLICT,
        "CHANGE_RECORDED_BY_NEWER": ErrorClass.CONFLICT,
        "CHANGE_FOLLOWED_BY_NEWER": ErrorClass.CONFLICT,  # S0300 (BL-0465)
        "CHANGE_IS_AN_UNDO": ErrorClass.CONFLICT,
        "CHANGE_ALREADY_UNDONE": ErrorClass.CONFLICT,
        "CHANGE_TOUCHED_LATER": ErrorClass.CONFLICT,
        "CHANGE_TOUCHED_LATER_UNDONE": ErrorClass.CONFLICT,
        "CHANGE_CHANGED_OUTSIDE": ErrorClass.CONFLICT,
        "UNDO_ORDER_UNKNOWN": ErrorClass.CONFLICT,
        "SESSION_UNKNOWN": ErrorClass.NOT_FOUND,  # S0307: another caller's session is not told
        "SESSION_HELD": ErrorClass.CONFLICT,  # S0307: its save has no known outcome yet
        "REQUEST_ID_REUSED": ErrorClass.INVALID,  # S0307 fix round 3 (RT2-3): the caller's id, sent for another call
        "SESSION_UNREADABLE": ErrorClass.UNAVAILABLE,  # S0307 (INV-22): refused whole until discarded
        "FILE_UNREADABLE": ErrorClass.INVALID,  # S1500 (shared-layer §4.3): the path or the file the caller named
        "IMPORT_SESSIONS_FULL": ErrorClass.CONFLICT,  # S1500: until one of the caller's imports ends
        "IMPORT_TOO_LARGE": ErrorClass.CONFLICT,  # S1510 fix round 2 (owner, 2026-12-27): an import's 64 MiB bound
        "ANCHOR_NEEDED": ErrorClass.INVALID,  # S1500: the caller names the account
        "ANCHOR_WRONG_KIND": ErrorClass.INVALID,
        "ANCHOR_NOT_OPEN": ErrorClass.INVALID,
        "ANCHOR_WRONG_CURRENCY": ErrorClass.INVALID,  # S1500 fix round 2 (RF-4): the account's open lists others
        # S1509 (BL-1500): CSV, XLS and XLSX by rule; each refuses the call before anything is staged
        "CURRENCY_NEEDED": ErrorClass.INVALID,
        "CURRENCY_UNKNOWN": ErrorClass.INVALID,  # S1520: the account lists none, and no list has the code
        "RULE_NONE_FITS": ErrorClass.INVALID,
        "RULE_SEVERAL_FIT": ErrorClass.INVALID,
        "RULE_UNKNOWN": ErrorClass.INVALID,
        "RULE_INVALID": ErrorClass.INVALID,
        "COLUMNS_NOT_CONFIRMED": ErrorClass.INVALID,
        "RULE_TRY_REPLACED": ErrorClass.CONFLICT,  # S1537: a newer try of the same caller
        "RULE_TRY_CHANGED": ErrorClass.CONFLICT,  # S1537: a page marker of another reading
        "SOURCE_UNKNOWN": ErrorClass.NOT_FOUND,  # S1500 fix round 1 (V-7): a source id the import does not hold
        "SESSION_STALE": ErrorClass.CONFLICT,  # S1516: the import changed since it was read
        "IMPORT_LINE_UNKNOWN": ErrorClass.NOT_FOUND,  # S1516: a line id the import does not hold
        "SEVERAL_CATEGORIES": ErrorClass.INVALID,  # S1516: which posting is meant is not guessed
        "DRAFT_FIELD_READ_ONLY": ErrorClass.INVALID,  # S1526: a statement's own words of a line are never edited
        "SIGN_CONTRADICTS_BALANCE": ErrorClass.INVALID,  # S1518: the sign an AI app gave against its statement's words
        "SOURCE_COMPLETE": ErrorClass.CONFLICT,  # S1518: a statement whose last batch came takes no more rows
        "DRAFT_UNKNOWN": ErrorClass.NOT_FOUND,  # S1012: another caller's draft is not told
        "DRAFT_STALE": ErrorClass.CONFLICT,  # S1012: another call changed the draft since it was read
        "DRAFTS_FULL": ErrorClass.CONFLICT,  # S1012: one draft per caller, none evicted
        "DRAFT_UNREADABLE": ErrorClass.UNAVAILABLE,  # S1012 (INV-22): refused whole until discarded
        "DRAFT_NEWER": ErrorClass.UNAVAILABLE,  # S1012: a newer build's draft, never called damaged
        "DRAFT_TOO_LARGE": ErrorClass.CONFLICT,  # S1012 (owner, 2026-12-18): a draft's 64 MiB bound
        # S1013 (A-transactions TS6): a draft whose save may land; the targets, the identity keys, nothing to change
        "DRAFT_HELD": ErrorClass.CONFLICT,
        "DRAFT_SAVED": ErrorClass.CONFLICT,  # round 1 (V3): the draft's last save landed
        "DRAFT_UNSETTLED": ErrorClass.CONFLICT,  # round 2 (owner's policy A): this run cannot tell
        "DRAFT_PROPOSED": ErrorClass.CONFLICT,  # round 2: a proposed draft takes no stage
        "TARGET_CHANGED": ErrorClass.CONFLICT,
        "TARGET_AMBIGUOUS": ErrorClass.CONFLICT,
        "TRANSACTION_NOT_READ": ErrorClass.INVALID,  # S1074 fix round 3: the one transaction the engine refused
        "TARGET_NOT_EDITABLE": ErrorClass.CONTRACT_REFUSED,
        "IDENTITY_KEY": ErrorClass.CONTRACT_REFUSED,
        "NOTHING_TO_CHANGE": ErrorClass.INVALID,
        # S1506 (A-email-import EM0): the window's secrets
        "SIGN_INS_UNAVAILABLE": ErrorClass.UNAVAILABLE,
        "SIGN_IN_NOT_SAVED": ErrorClass.UNAVAILABLE,
        "SIGN_INS_FULL": ErrorClass.CONFLICT,
        # S1508 (L-assistant AI0a2): the AI provider's settings and calls
        "AI_NOT_SET_UP": ErrorClass.CONFLICT,
        "AI_FAILED": ErrorClass.UNAVAILABLE,
        "PROVIDER_URL_INSECURE": ErrorClass.INVALID,
        "HEADER_NAME_INVALID": ErrorClass.INVALID,
        "AI_HEADERS_FULL": ErrorClass.CONFLICT,
        "AI_ADDRESS_QUESTION": ErrorClass.CONFLICT,
        "AI_SETTINGS_UNAVAILABLE": ErrorClass.UNAVAILABLE,
        "AI_SETTINGS_NOT_SAVED": ErrorClass.UNAVAILABLE,
        "AI_KEYS_UNAVAILABLE": ErrorClass.UNAVAILABLE,
        "AI_KEY_NOT_SAVED": ErrorClass.UNAVAILABLE,
        "AI_KEY_NOT_MOVED": ErrorClass.UNAVAILABLE,
        "SETTINGS_CHANGED": ErrorClass.CONFLICT,  # S1508 round 1 (F-5, T28)
        "BUSY": ErrorClass.UNAVAILABLE,
        "INTERNAL": ErrorClass.INTERNAL,
    }
    assert {s.code: s.error_class for s in specs()} == expected


def test_a_refusal_that_happens_before_any_handler_says_the_data_is_safe() -> None:
    """Nothing ran: an unknown route, a validation failure, a workspace gate refusal (§6.5: say so only when true)."""
    for code in (
        "VALIDATION_FAILED",
        "ROUTE_NOT_FOUND",
        "WORKSPACE_UNKNOWN",
        "WORKSPACE_NOT_OPEN",
        "WORKSPACE_NOT_READY",
        "CALLER_NOT_ALLOWED",  # S0194: the caller gate runs before the container or the body is touched
        "REQUEST_TOO_LARGE",
        "AGENT_ACCESS_OFF",  # S0232: refused before the operation is looked up
        "AGENT_NO_KEY",  # S0331: refused before the operation is looked up
        "AGENT_READ_ONLY",  # S1008: refused before the operation's input, gate or run
        "AGENT_CHANGE_LIMIT",  # S1008: refused before the plan's claim: nothing recorded or saved
        "BUSY",  # S0232: refused before anything starts
    ):
        spec = spec_for(code)
        assert spec is not None
        assert spec.data_safe is True, code


def test_internal_does_not_claim_the_data_is_safe() -> None:
    """An unexpected exception may have happened anywhere; the edge cannot know the disk equals the pre-image."""
    spec = spec_for("INTERNAL")
    assert spec is not None
    assert spec.data_safe is False


def test_not_ready_is_retryable_and_the_others_are_not() -> None:
    """S0058: §11 offers Try again for a full queue, a stopped engine and an unavailable one; a Cancel is not retried
    for the user."""
    retryable = {
        "WORKSPACE_NOT_READY",
        "ENGINE_QUEUE_FULL",
        "ENGINE_STOPPED",
        "ENGINE_UNAVAILABLE",
        "LEDGER_CHANGING",  # S0088: §11's Try again, once the other program has stopped
        "LEDGER_UNAVAILABLE",  # S0173: Retry once the drive is back or the sync has finished (ADR-0019)
        "RECOVERY_BLOCKED",  # S0173: Retry runs recover-all again (engine-jobs §9.1 step 6, §9.2)
        "OPEN_UNDER_WAY",  # S0188: once the start or the switch under way has ended
        "MIRROR_UNAVAILABLE",  # S0204: a read that got nothing just now (BL-0126: "try again", never a rebuild)
        "CURSOR_STALE",  # S0228: read on from its `restart_cursor` (shared-layer §5; S0230, T2)
        "BUSY",  # S0232: once one of the agents' calls in flight has ended (shared-layer §4.2)
        "TRAIL_UNREADABLE",  # S0240: a read of the activity folder that failed just now (a descriptor, an I/O error)
        "TRAIL_SET_ASIDE_FAILED",  # S0240 round 3: a move that failed just now may pass
        "AGENT_SWITCH_NOT_SAVED",  # S0248: a write of the switch that failed just now may pass
        "AGENT_KEYS_NOT_SAVED",  # S0323: a write of the keys' list that failed just now may pass
        "AGENT_KEY_BLOCKED",  # S0323: the same; the key stays blocked until the restart either way
        "AGENT_KEY_REVOKE_NOT_SAVED",  # S0323 round 1: the same, for a revoke
        "SESSION_HELD",  # S0307: once the save's outcome is known
        "SESSION_STALE",  # S1516: after reading the import again
        "DRAFT_STALE",  # S1012: after reading the draft again
        "DRAFT_HELD",  # S1013: once the save running now has ended
        "RUN_BUSY",  # S2514: once one of the two dashboard runs under way has ended
        "CHANGE_NOT_SETTLED",  # S0267: a save still running settles; one a crash left settles at the next open
        "SIGN_IN_NOT_SAVED",  # S1506: a write of the secrets file that failed just now may pass
        "AI_FAILED",  # S1508: the AI service may answer on another try
        "AI_SETTINGS_NOT_SAVED",  # S1508: a write that failed just now may pass
        "AI_KEY_NOT_SAVED",  # S1508: as above
        "AI_KEY_NOT_MOVED",  # S1508: saving the address again with the same answer may pass
    }
    assert {s.code for s in specs() if s.retryable} == retryable


def test_error_builds_the_class_the_registry_gives() -> None:
    assert type(error(ErrorCode.VALIDATION_FAILED)) is Invalid
    assert type(error(ErrorCode.WORKSPACE_UNKNOWN)) is NotFound
    assert type(error(ErrorCode.INTERNAL)) is Internal
    from app.platform.errors import WorkspaceNotOpenDetails

    built = error(ErrorCode.WORKSPACE_NOT_OPEN, WorkspaceNotOpenDetails(open_workspace=None, switching=True))
    assert type(built) is Conflict
    assert built.code == "WORKSPACE_NOT_OPEN"


def test_error_refuses_details_that_do_not_belong_to_the_code() -> None:
    from app.platform.errors import WorkspaceNotReadyDetails

    with pytest.raises(TypeError):
        error(ErrorCode.WORKSPACE_NOT_OPEN, WorkspaceNotReadyDetails(phase="WARMING"))
    with pytest.raises(TypeError):
        error(ErrorCode.WORKSPACE_NOT_OPEN)
    with pytest.raises(TypeError):
        error(ErrorCode.WORKSPACE_UNKNOWN, WorkspaceNotReadyDetails(phase="WARMING"))


def test_the_spec_of_an_unknown_code_is_none() -> None:
    assert spec_for("NO_SUCH_CODE") is None


GOOD = ErrorSpec(
    "WORKSPACE_UNKNOWN",
    ErrorClass.NOT_FOUND,
    retryable=False,
    message="Finzytrack does not know this workspace.",
    data_safe=True,
    next_step="Open a workspace from the list.",
    details=None,
)


@dataclasses.dataclass(frozen=True)
class SomeDetails:
    n: int


class NotADataclass:
    pass


@pytest.mark.parametrize(
    ("registry", "problem"),
    [
        pytest.param((GOOD, GOOD), "listed twice", id="a code twice"),
        pytest.param((dataclasses.replace(GOOD, code="workspace_unknown"),), "upper-case", id="a lower-case code"),
        pytest.param((dataclasses.replace(GOOD, code="WORKSPACE UNKNOWN"),), "upper-case", id="a space"),
        pytest.param((dataclasses.replace(GOOD, message=""),), "message", id="no message"),
        pytest.param((dataclasses.replace(GOOD, message="no full stop"),), "message", id="not a sentence"),
        pytest.param((dataclasses.replace(GOOD, next_step=" "),), "next_step", id="no next step"),
        pytest.param((dataclasses.replace(GOOD, details=NotADataclass),), "details", id="details not a dataclass"),
        pytest.param(
            (dataclasses.replace(GOOD, error_class="not_found"),),
            "class",
            id="a class that is not an ErrorClass",
        ),
    ],
)
def test_a_registry_that_breaks_a_rule_is_refused(registry: tuple[ErrorSpec, ...], problem: str) -> None:
    problems = registry_problems(registry)
    assert any(problem in p for p in problems), problems


def test_a_good_registry_passes() -> None:
    assert registry_problems((GOOD, dataclasses.replace(GOOD, code="OTHER_CODE", details=SomeDetails))) == []


def test_s0317_ack_requireds_next_step_names_no_window_control_since_agents_relay_it() -> None:
    """S0317 verifier V1-F2 (ADR-0076 decision 3: advice "in Finzytrack's own words for it to relay"): agents now meet
    `ACK_REQUIRED` and relay its next step to the user (the MCP instructions' item 6), so the one text per code must be
    true for both callers: it names no window button ("Save anyway", "Cancel"), and says how to save it anyway."""
    spec = spec_for("ACK_REQUIRED")
    assert spec is not None
    for button in ("Save anyway", "Cancel", "button", "press"):
        assert button not in spec.next_step, button
    assert "accept them and save it again" in spec.next_step
