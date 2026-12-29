"""Helpers other test modules use, moved out of `tests.query.test_query_ops` (S1063): a test module never imports
another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.workspaces.access import Open, WorkspaceKey
from app.workspaces.containers import GenerationFloors, WorkspaceContainer
from tests.api.support import FakeContainer, FixedAccess, client, create_app
from tests.mirror.support import META, make_mirror, publish
from tests.ops.dispatcher_support import Everyone

K = WorkspaceKey("000000000000000a")


V1 = "1/sha256:" + "1" * 64


V2 = "2/sha256:" + "2" * 64


GEN1 = "gen-1-" + "a" * 16 + ".db"


GEN2 = "gen-2-" + "b" * 16 + ".db"


URL = f"/api/w/{K}/ops/query.sql"


class Rig:
    def __init__(self, tmp: Path) -> None:
        from app.mirror.files import mirror_dir

        self.folder = Path(mirror_dir(tmp / "cache", K))
        self.folder.mkdir(parents=True)
        for name, version in ((GEN1, V1), (GEN2, V2)):
            make_mirror(self.folder / name, meta=[(k, version if k == "ledger_version" else v) for k, v in META])
        publish(self.folder, GEN1)
        self.floors = GenerationFloors(Everyone())
        self.container = FakeContainer(FixedAccess(Open(K)))
        self.container.containers[K] = WorkspaceContainer(K, str(self.folder), self.floors)

    def post(self, sql: str, params: dict[str, Any] | None = None, **kw: Any) -> Any:
        payload: dict[str, Any] = {"sql": sql, **({"params": params} if params is not None else {}), **kw}
        return client(create_app(lambda: self.container), raise_app_exceptions=False).request("POST", URL, json=payload)

    def swap(self, name: str) -> None:
        publish(self.folder, name)
