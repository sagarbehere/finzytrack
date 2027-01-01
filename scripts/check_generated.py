#!/usr/bin/env python3
"""Generated artifacts are never hand-edited (INV-19).

Every generated file is listed in GENERATORS with the command that produces it on stdout. The check:
  --staged  a staged generated file must carry its GENERATED header and match a fresh generation; if a
            generator's source is staged, its output must be regenerated in the same commit;
  --all     regenerate everything and compare with the working tree;
  --only P  check one generated path.
Everything under design/generated/ must be listed here. The header is the first line, or for a JSON file a
top-level `$comment` key that comes first. A generator that cannot run (the engine's environment not synced) is a
problem, not a crash. Exit 0 = ok, 1 = stale, hand-edited or not checkable.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# The engine's own environment (ADR-0054): its schema is generated from models only that environment can import.
ENGINE_PYTHON = ROOT / ("engine/.venv/Scripts/python.exe" if os.name == "nt" else "engine/.venv/bin/python")
# The backend's own environment: the statechart references are generated from tables only it can import (S0040).
BACKEND_PYTHON = ROOT / ("backend/.venv/Scripts/python.exe" if os.name == "nt" else "backend/.venv/bin/python")
# generated path -> (command printing the expected content, source paths; a source ending in "/" is a folder and stands
# for every path under it)
GENERATORS: dict[str, tuple[list[str], list[str]]] = {
    "design/capabilities.md": (
        [sys.executable, "scripts/gen_capabilities.py", "--stdout"],
        ["design/capabilities.toml", "scripts/gen_capabilities.py"],
    ),
    "design/specs/write-path/intent-table.md": (
        [sys.executable, "scripts/gen_intent_table.py", "--stdout"],
        ["design/specs/write-path/intent-table.toml", "scripts/gen_intent_table.py"],
    ),
    "design/specs/mirror/surface.md": (
        [sys.executable, "scripts/gen_mirror_surface.py", "--stdout"],
        ["design/specs/mirror/surface.toml", "scripts/gen_mirror_surface.py"],
    ),
    "contracts/engine-protocol.schema.json": (
        [str(ENGINE_PYTHON), "-I", "-m", "ledger_engine.protocol.schema"],
        [
            "engine/src/ledger_engine/protocol/messages.py",
            "engine/src/ledger_engine/protocol/schema.py",
            "engine/pyproject.toml",
            "engine/uv.lock",
        ],
    ),
    # The mirror's DDL snapshot, from the build's own table list (BL-0057, S0050; written by its script since S0234);
    # the build is checked against design/specs/mirror/surface.toml by engine/tests/mirror/test_surface.py.
    "contracts/mirror-ddl.sql": (
        [str(ENGINE_PYTHON), "-I", "engine/scripts/gen_mirror_ddl.py", "--stdout"],
        ["engine/src/ledger_engine/mirror/core/schema.py", "engine/scripts/gen_mirror_ddl.py"],
    ),
    # The mirror's per-table checksums over the corpus ledgers (BL-0057, S0096): a change detector. Any module of the
    # engine, its lockfile (a Beancount upgrade), the corpus or its helpers can change a row.
    "corpora/ledgers/mirror-checksums.json": (
        [str(ENGINE_PYTHON), "-I", "engine/scripts/gen_mirror_checksums.py", "--stdout"],
        [
            "engine/src/ledger_engine/",
            "engine/pyproject.toml",
            "engine/uv.lock",
            "engine/.python-version",
            "engine/tests/ledger/parity.py",
            "engine/tests/mirror/checksums.py",
            "engine/scripts/gen_mirror_checksums.py",
            "corpora/ledgers/",
            "corpora/workspaces/legacy/",
        ],
    ),
    # The totals oracle (S0231; INV-02): Beancount's own sums for each case, which `transactions.totals` must equal
    # (backend/tests/transactions/test_totals_oracle.py). bean-query lives in the engine's environment.
    "corpora/vectors/totals/totals.json": (
        [str(ENGINE_PYTHON), "-I", "scripts/oracle/gen_totals_vectors.py", "--stdout"],
        ["scripts/oracle/gen_totals_vectors.py", "corpora/vectors/totals/", "engine/uv.lock"],
    ),
    # The balances oracle (S0324; INV-02): Beancount's own sums for every account of each case, which
    # `accounts.balances` must equal (backend/tests/accounts/test_balances_oracle.py).
    "corpora/vectors/balances/balances.json": (
        [str(ENGINE_PYTHON), "-I", "scripts/oracle/gen_balances_vectors.py", "--stdout"],
        ["scripts/oracle/gen_balances_vectors.py", "corpora/vectors/balances/", "engine/uv.lock"],
    ),
    # The dashboards' `ledger` step's oracle (S2522; INV-02): Beancount's own sums for each step of its cases
    # (backend/tests/recipes/test_ledger_oracle.py), over the balances oracle's ledgers.
    "corpora/vectors/ledger_step/ledger_step.json": (
        [str(ENGINE_PYTHON), "-I", "scripts/oracle/gen_ledger_step_vectors.py", "--stdout"],
        [
            "scripts/oracle/gen_ledger_step_vectors.py",
            "corpora/vectors/ledger_step/",
            "corpora/vectors/balances/",
            "engine/uv.lock",
        ],
    ),
    # The price lookup's oracle (S2527; L3-12; INV-02): Beancount's own price of every pair on every day of its ledgers
    # (backend/tests/domain/test_prices.py), and the order of its price entries, which the mirror's rows must keep
    # (backend/tests/mirror/test_prices_real_mirror.py).
    "corpora/vectors/prices/prices.json": (
        [str(ENGINE_PYTHON), "-I", "scripts/oracle/gen_prices_vectors.py", "--stdout"],
        ["scripts/oracle/gen_prices_vectors.py", "corpora/vectors/prices/", "engine/uv.lock"],
    ),
    # The oracle of the dashboard functions that sum (S2526; INV-02): Beancount's own sums behind each of its random
    # calls, over a random ledger the same script writes (backend/tests/recipes/test_sums_oracle.py).
    "corpora/vectors/sums/sums.json": (
        [str(ENGINE_PYTHON), "-I", "scripts/oracle/gen_sum_vectors.py", "--stdout"],
        ["scripts/oracle/gen_sum_vectors.py", "corpora/vectors/sums/", "engine/uv.lock"],
    ),
    # The lots oracle (S3000; I-investments D1, [T5]; INV-02): Beancount's own inventory per account at the end of
    # each day, which the lots folded from the mirror must equal (backend/tests/investments/test_lots_oracle.py).
    "corpora/vectors/lots/lots.json": (
        [str(ENGINE_PYTHON), "-I", "scripts/oracle/gen_lots_vectors.py", "--stdout"],
        ["scripts/oracle/gen_lots_vectors.py", "corpora/vectors/lots/", "engine/uv.lock"],
    ),
    # The per-unit oracle (S1058; A-transactions R2-T12, S1010 RF-4; INV-02): Beancount's own per-unit price under
    # `@@` and cost under a cost total, which the window's display must equal
    # (frontend/tests/unit/domain/perUnit.oracle.test.ts).
    "corpora/vectors/per_unit/per_unit.json": (
        [str(ENGINE_PYTHON), "-I", "scripts/oracle/gen_per_unit_vectors.py", "--stdout"],
        ["scripts/oracle/gen_per_unit_vectors.py", "engine/uv.lock"],
    ),
    # The draft fold vectors (S1074, BL-1178; the owner's OQ-1 "C"): random rows and acts with the server's own fold of
    # them, which the window's draft and view must equal (frontend/tests/unit/features/transactions/draft/
    # foldVectors.test.ts). The fold, the draft family, the step model and the list's block are all in the app.
    "corpora/vectors/draft_fold/draft_fold.json": (
        [str(BACKEND_PYTHON), "-I", "backend/scripts/gen_draft_fold_vectors.py", "--stdout"],
        ["backend/scripts/gen_draft_fold_vectors.py", "backend/src/app/", "backend/pyproject.toml", "backend/uv.lock"],
    ),
    "design/generated/statecharts/engine-supervision.md": (
        [str(BACKEND_PYTHON), "-I", "backend/scripts/gen_statecharts.py", "--stdout"],
        ["backend/src/app/platform/engine_supervision.py", "backend/scripts/gen_statecharts.py"],
    ),
    # The frontend's XState machines (ARCHITECTURE §7, EP-20; S0264 fix round 1): read from the machine's own source,
    # which imports only xstate and types, so the generator also depends on the installed xstate (the lockfile).
    "design/generated/statecharts/window-save.md": (
        ["node", "frontend/scripts/gen-statecharts.mjs", "--stdout", "window-save"],
        ["frontend/src/features/changes/proposalMachine.ts", "frontend/scripts/gen-statecharts.mjs", "frontend/pnpm-lock.yaml"],
    ),
    # What the user reads about engine jobs, rendered from the code that says it (S0079, BL-0192): the spec's §11
    # cites each text by its key (`backend/tests/platform/test_engine_job_texts_spec.py`).
    "design/generated/engine-job-texts.md": (
        [str(BACKEND_PYTHON), "-I", "backend/scripts/gen_engine_job_texts.py", "--stdout"],
        [
            "backend/src/app/platform/engine_jobs/",
            "backend/src/app/platform/errors/",
            "backend/src/app/platform/engine.py",
            "backend/src/app/platform/adapters/app_folder.py",  # the start texts (S0323 round 4, V4-4)
            "backend/src/app/platform/adapters/instance_lock.py",
            "backend/scripts/gen_engine_job_texts.py",
        ],
    ),
    # The transaction flags Beancount reads, for the window's flag editor (S1055; A-transactions B.2.3, S.9): the
    # engine's one set, so the window and Beancount agree.
    "frontend/src/domain/generated/flags.gen.ts": (
        [str(ENGINE_PYTHON), "-I", "engine/scripts/gen_txn_flags.py", "--stdout"],
        ["engine/src/ledger_engine/ledger/core/text_rules.py", "engine/scripts/gen_txn_flags.py"],
    ),
    # The API contract, exported offline from the app (ADR-0038, S0046): any module of the app can change a schema,
    # a route or an error code, so the whole package is its source.
    "contracts/openapi.json": (
        [str(BACKEND_PYTHON), "-I", "backend/scripts/export_openapi.py", "--stdout"],
        ["backend/src/app/", "backend/scripts/export_openapi.py", "backend/pyproject.toml", "backend/uv.lock"],
    ),
    # The operations catalogue, exported from the registry (S0228; design/specs/shared-layer.md §2.3): every operation's
    # declaration, its input schema and the codes it may answer. Like the contract, any module can change it.
    "contracts/operations.json": (
        [str(BACKEND_PYTHON), "-I", "backend/scripts/export_operations.py", "--stdout"],
        ["backend/src/app/", "backend/scripts/export_operations.py", "backend/pyproject.toml", "backend/uv.lock"],
    ),
    # What `query.schema` answers, generated from the mirror surface spec (S0228), formatted by the backend's ruff.
    "backend/src/app/query/surface_gen.py": (
        [str(BACKEND_PYTHON), "-I", "backend/scripts/gen_query_surface.py", "--stdout"],
        ["design/specs/mirror/surface.toml", "backend/scripts/gen_query_surface.py", "backend/ruff.toml"],
    ),
    # The mirror's DDL as the main sidecar's schema-only database reads it (S2504, B-core B.2, [RR-F1]): the contract
    # above, carried as a Python string (the sidecar never imports the engine, ADR-0054).
    "backend/src/app/mirror/ddl_gen.py": (
        [str(BACKEND_PYTHON), "-I", "backend/scripts/gen_mirror_ddl_module.py", "--stdout"],
        ["contracts/mirror-ddl.sql", "backend/scripts/gen_mirror_ddl_module.py"],
    ),
    # The shipped dashboards and themes and their manifest (S2505, B-core B.10, [TR-T20]): the 0.2/0.3 releases' seed
    # files (committed, frozen from the release tags, S2507) and the pack's files, carried as Python literals (the
    # sidecar ships no file of the repository).
    "backend/src/app/content/shipped_gen.py": (
        [str(BACKEND_PYTHON), "-I", "backend/scripts/gen_shipped_pack.py", "--stdout"],
        [
            "backend/content/shipped/",
            "backend/content/releases/",
            "backend/src/app/recipes/core/canonical.py",
            "backend/src/app/recipes/core/shipped.py",
            "backend/scripts/gen_shipped_pack.py",
            "backend/ruff.toml",
        ],
    ),
    # The workspace manifest's JSON Schema, exported from its model (EP-14, EP-16; S0051).
    "contracts/workspace-manifest.schema.json": (
        [str(BACKEND_PYTHON), "-I", "backend/scripts/export_manifest_schema.py", "--stdout"],
        ["backend/src/app/workspaces/format/", "backend/scripts/export_manifest_schema.py", "backend/uv.lock"],
    ),
    # The dashboard recipe format 3's JSON Schema, exported from its models (B-core B.1, BC1; EP-16; S2500), which read
    # the account kinds from `app.domain.accounts` (S2502 V8; the catalog's too).
    "contracts/recipe.v3.schema.json": (
        [str(BACKEND_PYTHON), "-I", "backend/scripts/export_recipe_schema.py", "--stdout"],
        ["backend/src/app/recipes/", "backend/src/app/domain/accounts.py", "backend/scripts/export_recipe_schema.py", "backend/uv.lock"],
    ),
    # The dashboard catalog, exported from its registry (B-core B.8, BC2; EP-16; S2502): the docs page's source (BC22).
    "contracts/dashboard-catalog.json": (
        [str(BACKEND_PYTHON), "-I", "backend/scripts/export_dashboard_catalog.py", "--stdout"],
        ["backend/src/app/recipes/", "backend/src/app/domain/accounts.py", "backend/scripts/export_dashboard_catalog.py", "backend/uv.lock"],
    ),
    # The workspace registry's JSON Schema, exported from its model (EP-14, EP-16; S0182).
    "contracts/workspace-registry.schema.json": (
        [str(BACKEND_PYTHON), "-I", "backend/scripts/export_registry_schema.py", "--stdout"],
        ["backend/src/app/workspaces/format/", "backend/scripts/export_registry_schema.py", "backend/uv.lock"],
    ),
    # Its TypeScript types (openapi-typescript), generated from the contract in the same commit (ADR-0038, S0046).
    "frontend/src/api/generated/openapi.ts": (
        ["node", "frontend/scripts/gen-api-types.mjs", "--stdout"],
        ["contracts/openapi.json", "frontend/scripts/gen-api-types.mjs", "frontend/package.json", "frontend/pnpm-lock.yaml"],
    ),
    # Its runtime tables: each operation's scope and writes (the query keys' source) and each error code's class
    # (ADR-0037, ADR-0038, BL-0107; S0166).
    "frontend/src/api/generated/keys.gen.ts": (
        ["node", "frontend/scripts/gen-api-extras.mjs", "--stdout", "keys"],
        ["contracts/openapi.json", "frontend/scripts/gen-api-extras.mjs"],
    ),
    # S1052 (BL-1041): also each code's outcomes, and its guard reads `changes.apply`'s codes from the catalogue.
    "frontend/src/api/generated/errors.gen.ts": (
        ["node", "frontend/scripts/gen-api-extras.mjs", "--stdout", "errors"],
        ["contracts/openapi.json", "contracts/operations.json", "frontend/scripts/gen-api-extras.mjs"],
    ),
    # Its decoders' table: every `x-ft-type` field of `meta` and of each operation's `data` (ADR-0038, BL-0107; S0206).
    "frontend/src/api/generated/decode.gen.ts": (
        ["node", "frontend/scripts/gen-api-extras.mjs", "--stdout", "decode"],
        ["contracts/openapi.json", "frontend/scripts/gen-api-extras.mjs"],
    ),
    # Its query parameters' limits: what a page leaves out instead of sending (S0227 fix round 1, verifier V6).
    "frontend/src/api/generated/limits.gen.ts": (
        ["node", "frontend/scripts/gen-api-extras.mjs", "--stdout", "limits"],
        ["contracts/openapi.json", "frontend/scripts/gen-api-extras.mjs"],
    ),
    # The draft step's shapes, which the window reads a kept draft back with (S1074, BL-1178; BR-56).
    "frontend/src/api/generated/steps.gen.ts": (
        ["node", "frontend/scripts/gen-api-extras.mjs", "--stdout", "steps"],
        ["contracts/openapi.json", "frontend/scripts/gen-api-extras.mjs"],
    ),
}
MARK = "GENERATED"


class GeneratorFailed(Exception):
    pass


def expected(path: str) -> str:
    cmd, _ = GENERATORS[path]
    try:
        return subprocess.run(cmd, cwd=ROOT, check=True, capture_output=True, text=True).stdout
    except (OSError, subprocess.CalledProcessError) as e:
        detail = e.stderr.strip().splitlines()[-1:] if isinstance(e, subprocess.CalledProcessError) and e.stderr else [str(e)]
        raise GeneratorFailed(f"{' '.join(cmd)}: {' '.join(detail)}") from e


def has_header(path: str, text: str) -> bool:
    """A JSON file carries its header as the first key of its top-level object, `$comment`; any other file on
    its first line."""
    if path.endswith(".json"):
        try:
            data = json.loads(text)
        except ValueError:
            return False
        return isinstance(data, dict) and next(iter(data), None) == "$comment" and MARK in str(data["$comment"])
    first_line = text.splitlines()[0] if text else ""
    return MARK in first_line


def current(path: str, staged: bool) -> str | None:
    if staged:
        r = subprocess.run(["git", "show", f":{path}"], cwd=ROOT, capture_output=True, text=True)
        return r.stdout if r.returncode == 0 else None
    p = ROOT / path
    return p.read_text(encoding="utf-8") if p.exists() else None


def check_one(path: str, staged: bool) -> list[str]:
    have = current(path, staged)
    if have is None:
        return [f"{path}: missing; run its generator"]
    problems = []
    if not has_header(path, have):
        where = "a top-level `$comment` first" if path.endswith(".json") else "its first line"
        problems.append(f"{path}: the GENERATED header must be {where}")
    try:
        fresh = expected(path)
    except GeneratorFailed as e:
        return [*problems, f"{path}: the generator could not run ({e}); for the engine or the backend, run `uv sync --locked` in engine/ or backend/; for the frontend, `pnpm install --frozen-lockfile` in frontend/"]
    if have != fresh:
        problems.append(f"{path}: out of date or hand-edited; regenerate it ({' '.join(GENERATORS[path][0][1:])})")
    return problems


def triggered(staged: set[str], path: str, sources: list[str]) -> bool:
    """Whether a staged change can change `path`: the output itself, a source file, or a path under a source folder."""
    if path in staged:
        return True
    files = {s for s in sources if not s.endswith("/")}
    folders = tuple(s for s in sources if s.endswith("/"))
    return bool(staged & files) or any(p.startswith(folders) for p in staged if folders)


def staged_paths() -> set[str]:
    out = subprocess.run(["git", "diff", "--cached", "--name-only", "-z"], cwd=ROOT, check=True, capture_output=True, text=True).stdout
    return {p for p in out.split("\0") if p}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--staged", action="store_true")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--only")
    args = ap.parse_args(argv)
    problems: list[str] = []
    unlisted = [str(p.relative_to(ROOT)) for p in (ROOT / "design/generated").rglob("*")
                if p.is_file() and p.name != "README.md" and str(p.relative_to(ROOT)) not in GENERATORS] \
        if (ROOT / "design/generated").exists() else []
    problems += [f"{u}: under design/generated/ but not registered in scripts/check_generated.py" for u in unlisted]
    if args.only:
        problems += check_one(args.only, staged=False)
    elif args.staged:
        staged = staged_paths()
        for path, (_, sources) in GENERATORS.items():
            if triggered(staged, path, sources):
                problems += check_one(path, staged=True)
    else:
        for path in GENERATORS:
            problems += check_one(path, staged=False)
    for p in problems:
        print(f"check-generated: {p}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
