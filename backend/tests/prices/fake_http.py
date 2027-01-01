"""A price source that never leaves the test (S3008): the `Http` port answered from a table of addresses, and invented
answers in the shapes the readers expect. No figure here is a real quote."""

from __future__ import annotations

import json
import threading
from collections.abc import Mapping, Sequence
from datetime import datetime
from zoneinfo import ZoneInfo

from app.platform.http import HttpAnswer, HttpFailed, HttpGet, HttpWhy

NEW_YORK = "America/New_York"


class FakeHttp:
    """Answers by address (`HttpGet.url`); an address not listed is a test's mistake. `asked` keeps every address."""

    def __init__(self, answers: Mapping[str, HttpAnswer | HttpWhy]) -> None:
        self._answers = dict(answers)
        self._lock = threading.Lock()
        self.asked: list[str] = []

    def get(self, request: HttpGet) -> HttpAnswer:
        with self._lock:
            self.asked.append(request.url)
        answer = self._answers[request.url]
        if isinstance(answer, HttpAnswer):
            return answer
        raise HttpFailed(answer)


def ok(body: object) -> HttpAnswer:
    return raw(json.dumps(body))


def raw(text: str, status: int = 200) -> HttpAnswer:
    return HttpAnswer(status, text.encode())


def at(wall: str, zone: str = NEW_YORK) -> int:
    """The instant of a wall time in a zone, as Yahoo writes it."""
    return int(datetime.fromisoformat(wall).replace(tzinfo=ZoneInfo(zone)).timestamp())


def meta(**changes: object) -> dict[str, object]:
    """A chart's `meta`; a change of None drops the field."""
    fields: dict[str, object] = {
        "currency": "USD",
        "symbol": "VOO",
        "exchangeTimezoneName": NEW_YORK,
        "gmtoffset": -18000,
        "priceHint": 2,
        "regularMarketPrice": 412.3,
        "regularMarketTime": at("2026-12-11T16:00"),
    }
    return {name: value for name, value in (fields | changes).items() if value is not None}


def chart(
    bars: Sequence[tuple[object, object]] = (), splits: Sequence[Mapping[str, object]] = (), **changes: object
) -> dict[str, object]:
    """A chart answer; each bar an instant and its close. `adjclose` is there, always another figure."""
    result: dict[str, object] = {"meta": meta(**changes), "indicators": {"quote": [{}]}}
    if bars:
        result["timestamp"] = [instant for instant, _ in bars]
        closes = [close for _, close in bars]
        result["indicators"] = {"quote": [{"close": closes}], "adjclose": [{"adjclose": [1.5] * len(bars)}]}
    if splits:
        result["events"] = {"splits": {str(split["date"]): split for split in splits}}
    return {"chart": {"result": [result], "error": None}}


def navs(code: int, *rows: tuple[str, object], name: str = "Lotus Flexi Cap Fund - Direct Plan - Growth") -> HttpAnswer:
    data = [{"date": day, "nav": nav} for day, nav in rows]
    return ok({"meta": {"scheme_code": code, "scheme_name": name}, "data": data, "status": "SUCCESS"})
