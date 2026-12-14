"""The agent switch's read side: whether the user allows outside AI agents (S0232; `design/specs/shared-layer.md`
§4.2; ADR-0021; the owner, 2026-12-03: agent access "Off until switched on (Recommended)").

The switch is the app-level file `agents.json` in the app folder, `{"format": 1, "allowed": true | false}`. It is read
once, when the sidecar starts (`AgentSwitch.load`, from `app.main.build_user_container`); the dispatcher asks the
switch in memory for every agent call (`app.ops.dispatcher`'s caller policy).

**The writer** (S0248, BL-0392; the window's Settings through `POST /api/app/agents`): `AgentSwitch.turn(on)` writes the
whole file with `replace_app_file` (0600, synced) under the switch's own lock, and only once it is written is the
switch on in memory. A failed write leaves agents **off** in both directions (INV-22): turning on keeps it off; turning
off turns it off anyway (the file may still say on: the next start reads it). A call admitted before a switch-off
runs on; every later call is refused (the dispatcher asks at each call). Turning agents off also tells the
composition root, which drops every agent plan no apply has claimed (S0317, security red team RT-4), so an apply
admitted before the switch-off that had not claimed its plan answers `PLAN_EXPIRED`. Stated (BL-0529): not a barrier
for a propose in flight at the switch-off, nor for a claimed plan whose job then never starts (`PlanStore`).

**Off unless it says on** (INV-22, a safety check fails closed): no file, a file that cannot be read (a link, a folder,
no permission, the app folder gone), more than `MAX_BYTES`, not UTF-8 JSON, a byte order mark, no object, a `format`
other than the integer 1 (a newer one is never taken for ours, INV-17), or an `allowed` other than JSON `true`: all
are off. An extra field of format 1 is ignored (an additive change). Stated limit: a hand edit of the file while the
app runs is not seen until the next start (as for every app-level file, `app_files`).
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from decimal import Decimal
from typing import Final, cast

from app.platform.adapters.app_files import ReplaceFailedError, read_app_file, replace_app_file
from app.platform.adapters.app_folder import AppFolder

__all__ = ["AGENTS_FILE", "FORMAT", "MAX_BYTES", "AgentSwitch", "agents_allowed"]

type Replace = Callable[[AppFolder, str, bytes], None]

AGENTS_FILE: Final = "agents.json"
FORMAT: Final = 1
MAX_BYTES: Final = 4096
"""A switch is about 40 bytes; a larger file is not one of ours (and is never read whole)."""


def agents_allowed(app: AppFolder) -> bool:
    """Whether `agents.json` in the app folder says agents are allowed (the module's docstring)."""
    try:
        raw = read_app_file(app, AGENTS_FILE, MAX_BYTES + 1)
    except OSError:
        return False
    if raw is None or len(raw) > MAX_BYTES:
        return False
    try:
        parsed: object = json.loads(raw.decode("utf-8"), parse_float=Decimal)
    except (UnicodeDecodeError, ValueError):
        return False
    if not isinstance(parsed, dict):
        return False
    switch = cast("dict[str, object]", parsed)
    fmt, allowed = switch.get("format"), switch.get("allowed")
    return type(fmt) is int and fmt == FORMAT and allowed is True


class AgentSwitch:
    """ "Allow AI agents" for this app: read at the start, turned by the window (the module's docstring)."""

    __slots__ = ("_app", "_lock", "_off", "_on", "_replace")

    def __init__(
        self,
        app: AppFolder,
        on: bool,
        replace: Replace = replace_app_file,
        turned_off: Callable[[], None] = lambda: None,
    ) -> None:
        self._app = app
        self._on = on
        self._replace = replace
        self._off = turned_off
        self._lock = threading.Lock()

    @classmethod
    def load(
        cls, app: AppFolder, replace: Replace = replace_app_file, turned_off: Callable[[], None] = lambda: None
    ) -> AgentSwitch:
        """The switch as `agents.json` says at the start (off unless it says on); `turned_off` is told each time the
        window turns agents off (S0317: the composition root drops the agents' plans)."""
        return cls(app, agents_allowed(app), replace, turned_off)

    def allowed(self) -> bool:
        """Whether agents are allowed now: one read of memory, no wait (the dispatcher asks it on the event loop)."""
        return self._on

    def turn(self, *, on: bool) -> bool:
        """Turn agents on or off; whether the choice was saved. Blocking file calls: run it on a worker thread."""
        data = json.dumps({"format": FORMAT, "allowed": on}).encode()
        with self._lock:
            if not on:
                self._on = False  # off at once, whatever the write does
                self._off()  # S0317 (security red team RT-4): the agents' plans go with it
            try:
                self._replace(self._app, AGENTS_FILE, data)
            except ReplaceFailedError:
                self._on = False
                return False
            self._on = on
            return True
