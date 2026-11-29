"""The folder identity op on the protocol (S0184; `design/specs/engine-jobs.md` §6.3; ADR-0017): plain data in and out
of `ledger_engine.ledger.paths.identify`.

- `identify`: the canonical path and the `path_key` of the folder at `path`, as every journal match and the registry's
  deduplication compare them (§6.3: "the identity of every fingerprint entry, journal match and registry
  deduplication"). The sidecar's open asks it before it chooses the workspace's registry key, so the registry and the
  engine never hold two spellings of one folder. It reads the folder's names and writes nothing.

It is answered only by an engine that holds the engine lock (`OpSpec.needs_engine_lock`: it reads the folder of a
workspace, and on a platform without a file-system port it is refused `engine.unsupported_platform`). A path the
system cannot resolve (an I/O error, a name this OS cannot hold) reaches the server as `engine.internal`.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final

from ledger_engine.fs.this_os import for_this_os
from ledger_engine.ledger import paths
from ledger_engine.protocol.messages import IdentifyParams, IdentifyResult, Message


def run(params: Message, _ctx: object) -> Message:
    assert isinstance(params, IdentifyParams)  # noqa: S101 (the handler's own params model)
    found = paths.identify(for_this_os(), params.path)
    return IdentifyResult(canonical=found.canonical, key=found.key)


IDENTIFY_HANDLERS: Final[dict[str, Callable[[Message, object], Message]]] = {"identify": run}
