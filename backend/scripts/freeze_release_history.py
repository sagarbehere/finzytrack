"""Freeze the 0.2/0.3 releases' seed dashboards and themes into `backend/content/releases/` (S2507; B-core B.10).

usage (from the repo root, in a clone that holds every release tag):
python3 -I backend/scripts/freeze_release_history.py [--check]

Only the owner's clone holds the tag `v0.3.0`: it is never pushed, and this script refuses to run without it. Elsewhere
the 0.3.0 files can be compared by hand with the tag `legacy-final`, the same commit (`0b2f855d`, ADR-0002).

A one-off, run by hand when a 0.2.x or 0.3.x release is tagged (none is planned): it copies, byte for byte, every
`backend/resources/seed_config/recipes/dashboards/*.json` and `.../dashboard-themes/*.json` of every tag `v0.2.<n>` and
`v0.3.<n>` into `backend/content/releases/<tag>/dashboards/` and `.../dashboard-themes/`. The generator
(`gen_shipped_pack.py`) and the tests read only those committed files, so a clone without the tags builds the same
manifest. After a run: generate `shipped_gen.py` again and update the inventory digest that
`tests/recipes/test_shipped_manifest.py` pins (this script prints it).

`--check` writes nothing; it exits 1 when the committed files differ from the tags'.
"""

from __future__ import annotations

import hashlib
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "backend/content/releases"
SEEDS = {
    "backend/resources/seed_config/recipes/dashboards/": "dashboards",
    "backend/resources/seed_config/dashboard-themes/": "dashboard-themes",
}
RELEASE = re.compile(r"v0\.([23])\.(\d+)")


def _git(*args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True).stdout  # noqa: S603, S607


def from_tags() -> dict[str, bytes]:
    """`<tag>/<folder>/<id>.json` → its bytes, for every seed file of every 0.2 and 0.3 release tag."""
    out: dict[str, bytes] = {}
    for tag in _git("tag", "--list", "v0.2.*", "v0.3.*").decode().split():
        if RELEASE.fullmatch(tag) is None:
            continue
        for path in _git("ls-tree", "-r", "--name-only", tag).decode().splitlines():
            for folder, name in SEEDS.items():
                rest = path.removeprefix(folder)
                if rest != path and "/" not in rest and rest.endswith(".json"):
                    out[f"{tag}/{name}/{rest}"] = _git("show", f"{tag}:{path}")
    return out


def committed() -> dict[str, bytes]:
    if not OUT.is_dir():
        return {}
    return {p.relative_to(OUT).as_posix(): p.read_bytes() for p in sorted(OUT.rglob("*")) if p.is_file()}


def digest(files: dict[str, bytes]) -> str:
    lines = sorted(f"{rel} {hashlib.sha256(data).hexdigest()}\n" for rel, data in files.items())
    return hashlib.sha256("".join(lines).encode()).hexdigest()


def main(argv: list[str]) -> int:
    tags = from_tags()
    lacking = {rel.split("/")[0] for rel in committed()} - {rel.split("/")[0] for rel in tags}
    if lacking:  # a clone without a release's tag would otherwise drop that release's frozen files
        msg = f"this clone lacks the release tags {sorted(lacking)}: run it where every release tag is"
        raise SystemExit(msg)
    if "--check" in argv:
        same = committed() == tags
        sys.stdout.write(f"{len(tags)} files from the tags, digest {digest(tags)}: {'same' if same else 'DIFFERENT'}\n")
        return 0 if same else 1
    for rel in committed():
        if rel not in tags:
            (OUT / rel).unlink()
    for rel, data in tags.items():
        target = OUT / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    sys.stdout.write(f"{len(tags)} files written, digest {digest(tags)}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
