#!/usr/bin/env python3
"""Export the operations catalogue offline (S0228; `design/specs/shared-layer.md` §2.3; ADR-0073).

usage (from the repo root): backend/.venv/bin/python -I backend/scripts/export_operations.py [--stdout]

Builds the contract from the product's registry (`app.main.REGISTRY`, no server, no I/O) and writes
`contracts/operations.json` (with `--stdout`, prints it instead): every operation's name, version, kind, scope, hints,
schema references, codes and description (`app.api.contract.operations_catalogue`). `scripts/check_generated.py`
runs it with `--stdout` and fails when the committed file differs; the MCP adapter's tool list (S-M) is tested against
it.
"""

from __future__ import annotations

import sys
from pathlib import Path

from app.api import export_openapi
from app.api.contract import operations_catalogue, render_catalogue
from app.main import REGISTRY

OUT = Path(__file__).resolve().parents[2] / "contracts" / "operations.json"


def main(argv: list[str]) -> int:
    text = render_catalogue(operations_catalogue(REGISTRY, export_openapi(REGISTRY)))
    if "--stdout" in argv:
        sys.stdout.write(text)
    else:
        OUT.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
