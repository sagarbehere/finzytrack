"""The agent switch's read side: whether the user allows outside AI agents (S0232; `design/specs/shared-layer.md`
§4.2; ADR-0021; the owner, 2026-12-03: agent access "Off until switched on (Recommended)").

The switch is the app-level file `agents.json` in the app folder, `{"format": 1, "allowed": true | false}` (part 2,
BL-0392, writes it with `replace_app_file` from the window's Settings). It is read once, when the sidecar starts
(`app.main.build_user_container`); the dispatcher asks the answer for every agent call (`app.ops.dispatcher`'s caller
policy).

**Off unless it says on** (INV-22, a safety check fails closed): no file, a file that cannot be read (a link, a folder,
no permission, the app folder gone), more than `MAX_BYTES`, not UTF-8 JSON, a byte order mark, no object, a `format`
other than the integer 1 (a newer one is never taken for ours, INV-17), or an `allowed` other than JSON `true`: all
are off. An extra field of format 1 is ignored (an additive change). Stated limit: a hand edit of the file while the
app runs is not seen until the next start (as for every app-level file, `app_files`).
"""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Final, cast

from app.platform.adapters.app_files import read_app_file
from app.platform.adapters.app_folder import AppFolder

__all__ = ["AGENTS_FILE", "FORMAT", "MAX_BYTES", "agents_allowed"]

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
