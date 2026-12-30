"""`secrets.set` and `secrets.clear` (A-email-import B.3 row `secrets.*`, "Departures" (a), B.5 row "Secrets", B.6
"Credentials", Q16, T12, T23; shared-layer §2.1 "Named departures", §2.8 "Named exemptions"; ADR-0021 with its
amendment of 2026-12-17; S1506 D2-D4).

- **`secrets.set {request_id, sign_in: {server, port, user}, password}`**: keeps `password` as the password of that
  mailbox sign-in in the open workspace's secrets file (`app.platform.adapters.secrets_file`), every other entry
  unchanged; answers `{state: saved}`. The sign-in is taken in its normal form (`app.platform.secrets.sign_in`: the
  server's case and one trailing dot do not matter; the port and the user name do), so every rule on that sign-in
  finds it (Q16) and no other does.
- **`secrets.clear {request_id, sign_in}`**: removes that sign-in's password, nothing else; answers `{state: needed}`.

**The window's alone** (`agents=False`: no MCP tool, and an AI app or the assistant gets `OPERATION_UNKNOWN`): a
password is typed only in Finzytrack's window. **Addressed to the workspace** (scope `config`: machine-local, no
`ledger_version`; S1506 D3): the gate admits the call only while that workspace is open, and the run writes the
admitted workspace's file (`WorkspaceContainer.secrets`), so a password is never saved for a workspace other than the
one whose rule asked for it. **Outside the answer book** (`answer_book=False`; T23): a repeat writes the same value
again, idempotent by its effect, and nothing of the call (no answer, no request digest) is kept. **The value** is a
`Secret` from the field on (`app.ops.fields.SecretText`): no answer, refusal or log line holds it. **Both declare
`writes="config"`** (`x-ft-writes`; S1038's rule for a window-only write with no plan, met at S1513).

Refusals: `SIGN_INS_UNAVAILABLE {why}` (the file is damaged, newer, unreadable or shared: never rewritten),
`SIGN_IN_NOT_SAVED` (the replace failed before its rename, or Forget removed this workspace's secrets meanwhile:
nothing changed), `SIGN_INS_FULL` (past the file's bound: nothing changed); a sign-in out of form is
`VALIDATION_FAILED` at `/sign_in`.
"""

from __future__ import annotations

from typing import Any, Final, Literal, Self

from pydantic import BaseModel, Field, StrictInt, model_validator

from app.ops.context import OpContext
from app.ops.fields import RerunRequestId, SecretText
from app.ops.op import Op
from app.platform.adapters.secrets_file import WorkspaceSecrets
from app.platform.errors import ErrorCode, error
from app.platform.errors.registry import SignInsUnavailableDetails
from app.platform.secrets import MAX_SERVER, MAX_USER, NotSaved, SignIn, sign_in

__all__ = ["CLEAR", "OPERATIONS", "SET", "ClearPassword", "PasswordState", "SetPassword", "SignInInput"]


class SignInInput(BaseModel, frozen=True, extra="forbid"):
    """A mailbox sign-in as a rule names it: its server, port and user name (Q16)."""

    server: str = Field(min_length=1, max_length=MAX_SERVER + 2, description="The mail server's name.")
    port: StrictInt = Field(ge=1, le=65535, description="The mail server's port.")
    user: str = Field(min_length=1, max_length=MAX_USER, description="The user name, exactly as the server knows it.")

    @model_validator(mode="after")
    def _in_form(self) -> Self:
        if sign_in(self.server, self.port, self.user) is None:
            msg = "not a mailbox sign-in: a server name without spaces, a port, a user name with no line break"
            raise ValueError(msg)
        return self

    def normal(self) -> SignIn:
        """The sign-in in normal form (checked at validation)."""
        got = sign_in(self.server, self.port, self.user)
        if got is None:  # pragma: no cover (the model's own check refused it)
            msg = "not a mailbox sign-in"
            raise ValueError(msg)
        return got


class SetPassword(BaseModel, frozen=True, extra="forbid"):
    request_id: RerunRequestId
    sign_in: SignInInput
    password: SecretText


class ClearPassword(BaseModel, frozen=True, extra="forbid"):
    request_id: RerunRequestId
    sign_in: SignInInput


class PasswordState(BaseModel, frozen=True):
    """Whether a password is kept now for the sign-in; never its value."""

    state: Literal["saved", "needed"]


def _scope(ctx: OpContext) -> WorkspaceSecrets:
    scope = ctx.ws.secrets()
    if scope is None:  # pragma: no cover (a container made without the app's store: a wiring bug)
        raise error(ErrorCode.INTERNAL)
    return scope


def _refuse(not_saved: NotSaved) -> Exception:
    match not_saved.why:
        case "write_failed" | "removed":  # removed: a call admitted before Forget (round 1 RT-1)
            return error(ErrorCode.SIGN_IN_NOT_SAVED)
        case "full":
            return error(ErrorCode.SIGN_INS_FULL)
        case "damaged" | "newer" | "unreadable" | "shared" as why:
            return error(ErrorCode.SIGN_INS_UNAVAILABLE, SignInsUnavailableDetails(why))


def _set(ctx: OpContext, inp: SetPassword) -> PasswordState:
    done = _scope(ctx).set_password(inp.sign_in.normal(), inp.password)
    if isinstance(done, NotSaved):
        raise _refuse(done)
    return PasswordState(state="saved")


def _clear(ctx: OpContext, inp: ClearPassword) -> PasswordState:
    done = _scope(ctx).clear_password(inp.sign_in.normal())
    if isinstance(done, NotSaved):
        raise _refuse(done)
    return PasswordState(state="needed")


_ERRORS: Final = (ErrorCode.SIGN_INS_UNAVAILABLE, ErrorCode.SIGN_IN_NOT_SAVED, ErrorCode.SIGN_INS_FULL)

SET: Final[Op[Any, Any]] = Op(
    name="secrets.set",
    version=1,
    kind="stage",
    scope="config",
    summary="Keep a mailbox sign-in's password for this workspace on this computer (the window only).",
    input=SetPassword,
    output=PasswordState,
    errors=_ERRORS,
    run=_set,
    agents=False,
    answer_book=False,
    declared_writes="config",
)

CLEAR: Final[Op[Any, Any]] = Op(
    name="secrets.clear",
    version=1,
    kind="stage",
    scope="config",
    summary="Remove a mailbox sign-in's password for this workspace from this computer (the window only).",
    input=ClearPassword,
    output=PasswordState,
    errors=_ERRORS,
    run=_clear,
    agents=False,
    answer_book=False,
    declared_writes="config",
)

OPERATIONS: Final[tuple[Op[Any, Any], ...]] = (SET, CLEAR)
