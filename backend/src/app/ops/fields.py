"""The wire's typed fields that several slices' operations share (ADR-0038: `x-ft-type` names the domain type a client
brands; INV-06, INV-07, INV-09; S0231).

- `CivilDate`: a calendar date, `YYYY-MM-DD`, with no time or zone (INV-07). `CivilDateInput` is the input form: a
  real date, and no `x-ft-type` (a brand marks what the client decodes from an answer, never a parameter it sends).
- `Money`: an exact decimal in plain notation (`-?digits[.digits]`, no exponent, no grouping; ADR-0038's S7
  amendment), never a float (INV-06); branded `x-ft-type: Money` (S0222, BL-0391): the frontend checks the wire's
  form on every answer (`frontend/src/domain/money.ts`) and shows it through its one formatter. `AbsoluteAmount` is the
  input form of a bound on an absolute amount (no sign), with no `x-ft-type`, as `CivilDateInput` (a brand marks what
  the client decodes from an answer, never a parameter it sends).
- `Untrusted`: ledger text (a payee, a narration, an account name, a metadata value): data, never markup (INV-09).
"""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Final

from pydantic import AfterValidator, Field

from app.ops.envelope import ft_type

__all__ = ["AbsoluteAmount", "CivilDate", "CivilDateInput", "Money", "Untrusted"]

DATE_PATTERN: Final = r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"


def _real_date(text: str) -> str:
    dt.date.fromisoformat(text)  # raises ValueError for 2026-02-30: pydantic reports it at the field
    return text


Untrusted = Annotated[str, ft_type("UntrustedText")]
CivilDate = Annotated[str, ft_type("CivilDate")]
Money = Annotated[str, ft_type("Money")]
CivilDateInput = Annotated[str, Field(pattern=DATE_PATTERN), AfterValidator(_real_date)]
AbsoluteAmount = Annotated[str, Field(pattern=r"^[0-9]{1,30}(\.[0-9]{1,30})?$")]
