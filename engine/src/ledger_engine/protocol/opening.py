"""The open's op on the protocol (S0088; `design/specs/engine-jobs.md` §2's `open`, §5.1, §7; BL-0152): plain data in
and out of `ledger_engine.ledger.opening`. The server answers it only in an engine that holds the engine lock (it
reads ledger and journal files, engine-jobs §5.1).

- `open` (`opening.run`): the overlay load of the ledger at `root` and its publish into the workspace's mirror folder
  in the app cache (`design/specs/mirror/publish.md` §4). It writes nothing else. It runs the ledger's plugins: the
  sidecar retires its engine after it. `app_local_data` must be the folder of this engine's lock (as for the save and
  the rebuild); the mirror folder is always `<app cache>/workspaces/<workspace_key>/mirror/` under the cache folder
  the engine was started with (`--app-cache`), so no request names another folder to clean. A `loaded` or `fresh`
  answer carries `drives`, the kinds of drive without the swap the ledger's folders are on (S0212, BL-0166), for the
  open's notice; they decide no outcome, so they are not among the decision's inputs.

Any `OSError` reaches the server as `engine.internal`: the open did not run to a result. A cache folder on a network
share is a named refusal (`cache_on_share`, S0134), never `engine.internal`.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final, Protocol

from ledger_engine.fs.this_os import for_this_os
from ledger_engine.ledger import opening
from ledger_engine.ledger.handles import DriveKind
from ledger_engine.protocol.messages import Message, OpenDrive, OpenParams, OpenRefusal, OpenResult
from ledger_engine.protocol.rebuild import Publisher, fields_of, target_of


class OpenJob(Publisher, Protocol):
    def progress(self, phase: opening.Phase) -> None: ...


REFUSAL: Final[dict[opening.Refusal, OpenRefusal]] = {
    "encrypted": "encrypted",
    "number-failed": "number_failed",
    "beancount-failed": "beancount_failed",
    "cache-on-share": "cache_on_share",
    "cloud-unavailable": "cloud_unavailable",
}
DRIVE: Final[dict[DriveKind, OpenDrive]] = {
    DriveKind.BEST_EFFORT: "best_effort",
    DriveKind.NETWORK_SHARE: "network_share",
}
"""The open's kinds of drive by their protocol words (S0212); `swap` is never reported (`opening.drives_of`)."""
TABLE: Final = "engine.open"
TABLE_VERSION: Final = 6  # 1 (S0088): the open's load and publish; 2 (S0098): `refusal` among the inputs; 3 (S0132):
# `sync_refused`; 4 (S0134): `sync_refused` gone with the share's best effort, `refusal` `cache-on-share` (§2);
# 5 (S0149): `refusal` `cloud-unavailable`; 6 (S0192 round 1, F1): `refusal` by its protocol name (`REFUSAL`), as the
# result names it (`cache_on_share`), which the sidecar's decision log writes as itself


def run(params: Message, ctx: OpenJob) -> Message:
    assert isinstance(params, OpenParams)  # noqa: S101 (the handler's own params model)
    fs = for_this_os()
    target = target_of(params, ctx, fs)
    a = opening.run(opening.Ports(fs=fs), params.root, ctx, target)
    f = fields_of(a.outcome, a.published, a.cleaned)
    refusal = None if a.refusal is None else REFUSAL[a.refusal]
    inputs = {
        "errors": a.errors,
        "publish": f.publish,
        "removed": f.removed,
        "remove_failed": f.remove_failed,
        "refusal": refusal,
    }
    ctx.decide(TABLE, TABLE_VERSION, inputs, a.outcome)
    return OpenResult(
        outcome=a.outcome,
        entries=a.entries,
        errors=a.errors,
        publish=f.publish,
        number=f.number,
        ledger_version=f.ledger_version,
        removed=f.removed,
        remove_failed=f.remove_failed,
        refused=a.refused,
        refusal=refusal,
        line=a.line,
        drives=[DRIVE[d] for d in a.drives],
    )


OPEN_HANDLERS: Final[dict[str, Callable[[Message, OpenJob], Message]]] = {"open": run}
