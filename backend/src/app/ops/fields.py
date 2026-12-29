"""The wire's typed fields that several slices' operations share (ADR-0038: `x-ft-type` names the domain type a client
brands; INV-06, INV-07, INV-09; S0231).

- `CivilDate`: a calendar date, `YYYY-MM-DD`, with no time or zone (INV-07). `CivilDateInput` is the input form: a
  real date, and no `x-ft-type` (a brand marks what the client decodes from an answer, never a parameter it sends).
- `Money`: an exact decimal in plain notation (`-?digits[.digits]`, no exponent, no grouping; ADR-0038's S7
  amendment), never a float (INV-06); branded `x-ft-type: Money` (S0222, BL-0391): the frontend checks the wire's
  form on every answer (`frontend/src/domain/money.ts`) and shows it through its one formatter. `AbsoluteAmount` is the
  input form of a bound on an absolute amount (no sign), with no `x-ft-type`, as `CivilDateInput` (a brand marks what
  the client decodes from an answer, never a parameter it sends).
- `AmountInput` (S0236): the input form of a posting's amount, signed, in the same plain notation, with at most
  `MAX_AMOUNT_DIGITS` digits (the engine's exact context: a longer one could not be summed exactly) and never a negative
  zero (Beancount books `-0.00` as `0.00`, so the written amount would not be the booked one). The engine's
  `txn_add` holds the same rules (it is the authority; this check gives the caller its refusal at the field).
- `RequestId`, `SessionId` (S0307): a stage call's request id and a staged session's id, lower-case UUIDs;
  `request_digest`, the digest of a stage call's input kept with its answer (fix round 3, RT2-3). `RerunRequestId`
  (S1038, S1506): the request id of a stage no answer book keeps, of the same form, whose words say a repeat runs
  again: an app stage (no answer book yet; L-workspaces WS1 builds one) and a window-only stage declared outside the
  book (`Op.answer_book` false: `secrets.set`, `secrets.clear`, `ai.provider.*`).
- `Untrusted`: ledger text (a payee, a narration, an account name, a metadata value): data, never markup (INV-09).
- `SecretText` (S1506; A-email-import B.2 "Typing", T23, T26): a secret the window sends (a mailbox password), read
  into a `Secret` at the field (1 to `MAX_SECRET` characters, no control character), and written back as `"<secret>"`
  in every dump, so no answer, model dump or request digest can carry the value. Its JSON schema is a write-only
  password string. A refusal names the rule, never the value.
- `MAX_REASON` (S1021): the longest `reason` a propose takes (the caller's words, bound into the plan's hash and kept
  in the activity trail; trail text, not ledger text, so the owner's Q3 of 2026-12-10, which removed the caps on
  ledger texts, left it); the one bound for `transactions.add`, `transactions.propose_*` and `changes.propose_undo`.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from typing import Annotated, Final

from pydantic import AfterValidator, BaseModel, Field, PlainSerializer, PlainValidator, WithJsonSchema

from app.domain.money import MAX_AMOUNT_DIGITS, PLAIN_NOTATION
from app.domain.text import Secret
from app.ops.envelope import ft_type
from app.platform.secrets import MAX_SECRET, secret_problem

__all__ = [
    "MAX_AMOUNT_DIGITS",
    "MAX_REASON",
    "REQUEST_ID_PATTERN",
    "AbsoluteAmount",
    "AmountInput",
    "CivilDate",
    "CivilDateInput",
    "Money",
    "RequestId",
    "RerunRequestId",
    "SecretText",
    "SessionId",
    "Untrusted",
    "request_digest",
]

DATE_PATTERN: Final = r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"
MAX_REASON: Final = 1000


def _real_date(text: str) -> str:
    dt.date.fromisoformat(text)  # raises ValueError for 2026-02-30: pydantic reports it at the field
    return text


def _exact_amount(text: str) -> str:
    if sum(c.isdigit() for c in text) > MAX_AMOUNT_DIGITS:
        msg = f"an amount has at most {MAX_AMOUNT_DIGITS} digits"
        raise ValueError(msg)
    if text.startswith("-") and not text.strip("-0."):
        msg = "an amount of zero has no sign: write 0, not -0"
        raise ValueError(msg)
    return text


def _secret(value: object) -> Secret:
    """The field's check: text of 1 to `MAX_SECRET` characters, no control character; the message never holds it."""
    if isinstance(value, str):
        value = Secret(value)
    if not isinstance(value, Secret):
        msg = "a secret is text"
        raise ValueError(msg)  # noqa: TRY004 (pydantic reports a ValueError at the field; a TypeError would escape)
    problem = secret_problem(value)
    if problem is not None:
        raise ValueError(problem)
    return value


SecretText = Annotated[
    Secret,
    PlainValidator(_secret),
    PlainSerializer(lambda _s: "<secret>", return_type=str),
    WithJsonSchema(
        {"type": "string", "format": "password", "writeOnly": True, "minLength": 1, "maxLength": MAX_SECRET}
    ),
]
"""A secret the window sends (the module's docstring)."""

Untrusted = Annotated[str, ft_type("UntrustedText")]
CivilDate = Annotated[str, ft_type("CivilDate")]
Money = Annotated[str, ft_type("Money")]
CivilDateInput = Annotated[str, Field(pattern=DATE_PATTERN), AfterValidator(_real_date)]
AbsoluteAmount = Annotated[str, Field(pattern=r"^[0-9]{1,30}(\.[0-9]{1,30})?$")]
REQUEST_ID_PATTERN: Final = r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
RequestId = Annotated[
    str,
    Field(
        pattern=REQUEST_ID_PATTERN,
        description=(
            "A new UUID, lower case, for each call. Send the same one again only to repeat that very call after a lost "
            "answer: its first answer comes back. An id used before for another call is refused (REQUEST_ID_REUSED)."
        ),
    ),
]
"""A stage call's `request_id` (shared-layer §2.8, B-J13; S0307): a repeat answers the first result. Lower case, so
it names one answer file whatever the caller's spelling would have been."""
RerunRequestId = Annotated[
    str,
    Field(
        pattern=REQUEST_ID_PATTERN,
        description=(
            "A new UUID, lower case, for each call. Nothing of the call is kept, so a call sent again with the same "
            "id runs again, with whatever it now asks: the same id with another body is not refused."
        ),
    ),
]
"""The `request_id` of a stage no answer book keeps (the module's docstring): an app stage (S1038, until L-workspaces
WS1's app answer book) or one declared `Op.answer_book` false (S1506 round 1, F-4). A repeat runs again, a changed body
included, since no book holds the first body to compare."""
SessionId = Annotated[str, Field(pattern=REQUEST_ID_PATTERN)]
"""A staged session's id (a lower-case UUID the store made; S0307)."""


def request_digest(inp: BaseModel) -> str:
    """A digest of a stage call's validated input, its `request_id` included: kept with the call's answer, so a repeat
    of the request id with another body is told apart and refused (`REQUEST_ID_REUSED`; S0307 fix round 3, RT2-3;
    owner, 2026-12-13). Canonical JSON (keys sorted), so equal inputs give equal digests."""
    text = json.dumps(inp.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode("ascii")).hexdigest()[:32]


AmountInput = Annotated[
    str, Field(pattern=PLAIN_NOTATION, max_length=2 * MAX_AMOUNT_DIGITS), AfterValidator(_exact_amount)
]
