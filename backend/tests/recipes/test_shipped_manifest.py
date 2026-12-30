"""The shipped manifest (B-core B.10 "The shipped manifest", [TR-T20]; B.15a T20; S2505).

Spec: for each shipped dashboard and theme id, its current version and the sha256 of every shipped file of that id in
0.2.0-0.3.0 and in v0.4 builds and of its canonical text, each with its version; it gives a copied or hand-placed file
without `origin` its version (the version its canonical text matches, else 0) and "is held by a test (every seed file of
every release is in it)". T20's must-not-pass: an edited 0.3 seed with no `origin` gets its version from the manifest.

The oracle for "every seed file of every release" reads the releases' seed files as this repository commits them
(`backend/content/releases/<tag>/`, frozen once from the release tags, S2507), apart from the generator's own reading,
and pins that inventory: its file count and the digest of its (path, sha256) list, taken from the tags themselves. A
clone without the tags (CI's has none of `v0.3.0`) reads the same facts.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from app.content.shipped_gen import manifest, pack
from app.recipes.core.canonical import canonical
from app.recipes.core.shipped import ManifestError, build, from_data, sha256_hex

pytestmark = [pytest.mark.cap("CAP-DASH-SEED-FIX")]

ROOT = Path(__file__).resolve().parents[3]
RELEASES = ROOT / "backend/content/releases"
SEED_DIRS = {"dashboards": "dashboard", "dashboard-themes": "theme"}
# sha256 of the sorted lines "<tag>/<folder>/<id>.json <sha256 of its bytes>\n" of every seed file of v0.2.0-v0.3.0,
# read with `git show` from the tags (S2507): an edited, lost or added frozen file changes it
INVENTORY = {"files": 4 * 11 + 15, "sha256": "39afa8e4447ae851262e90015a7ce49b07fd09d6e79271b4bfa965d10a8c8c35"}


def release_files() -> list[tuple[str, str, str, bytes]]:
    """(tag, kind, file id, bytes) of every committed seed file of every 0.2 and 0.3 release."""
    out: list[tuple[str, str, str, bytes]] = []
    for release in sorted(RELEASES.iterdir()):
        for folder, kind in SEED_DIRS.items():
            for path in sorted((release / folder).glob("*.json")):
                out.append((release.name, kind, path.stem, path.read_bytes()))
    return out


def test_the_committed_history_is_the_releases_seed_files_byte_for_byte() -> None:
    files = release_files()
    assert {p.name for p in RELEASES.iterdir()} == {"v0.2.0", "v0.2.1", "v0.2.2", "v0.2.3", "v0.3.0"}
    assert all(re.fullmatch(r"v0\.[23]\.\d+", p.name) for p in RELEASES.iterdir())
    folders = {(p.parent.name, p.name) for p in RELEASES.glob("*/*")}
    assert {name for _, name in folders} <= set(SEED_DIRS)  # nothing else lies beside the seed folders
    lines = sorted(
        f"{tag}/{'dashboards' if kind == 'dashboard' else 'dashboard-themes'}/{id_}.json {sha256_hex(data)}\n"
        for tag, kind, id_, data in files
    )
    assert len(lines) == INVENTORY["files"]
    assert hashlib.sha256("".join(lines).encode()).hexdigest() == INVENTORY["sha256"]


def test_the_generator_reads_no_git() -> None:
    # the generator renders the committed file with no repository to read (CI's clone may lack the release tags)
    env = {**os.environ, "GIT_DIR": str(ROOT / "no-such-git-dir"), "GIT_CEILING_DIRECTORIES": str(ROOT.parent)}
    out = subprocess.run(  # noqa: S603 (this interpreter, on the repository's own generator)
        [sys.executable, "-I", str(ROOT / "backend/scripts/gen_shipped_pack.py"), "--stdout"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        check=False,
    )
    assert out.returncode == 0, out.stderr.decode(errors="replace")[-2000:]
    assert out.stdout.decode("utf-8") == (ROOT / "backend/src/app/content/shipped_gen.py").read_text(encoding="utf-8")


def test_releases_are_numbered_by_number_not_as_text(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """B.10 "in release order": 0.2.2 comes before 0.2.10, whatever order the folder lists them in."""
    spec = importlib.util.spec_from_file_location("gen_shipped_pack", ROOT / "backend/scripts/gen_shipped_pack.py")
    assert spec is not None
    assert spec.loader is not None
    generator = importlib.util.module_from_spec(spec)
    monkeypatch.setattr(sys, "path", [*sys.path])  # the script adds the source folder to it
    spec.loader.exec_module(generator)
    for name in ("v0.3.0", "v0.2.10", "v0.2.2", "v0.2.0"):
        (tmp_path / name / "dashboards").mkdir(parents=True)
        (tmp_path / name / "dashboards" / "one.json").write_bytes(name.encode())
    monkeypatch.setattr(generator, "RELEASES", tmp_path)
    assert [data for _, _, data in generator.history()] == [b"v0.2.0", b"v0.2.2", b"v0.2.10", b"v0.3.0"]


PACKED = from_data(manifest(), pack())


def test_every_seed_file_of_every_release_is_in_the_manifest() -> None:
    files = release_files()
    assert len(files) == 4 * 11 + 15
    for tag, kind, id_, data in files:
        entry = PACKED.manifest[kind][id_]  # type: ignore[index]
        version = PACKED.version_of(kind, id_, data)  # type: ignore[arg-type]
        assert version >= 1, (tag, id_)
        (one,) = [v for v in entry.versions if v.version == version]
        assert sha256_hex(data) in one.files, (tag, id_)


def test_each_id_numbers_its_distinct_texts_in_release_order() -> None:
    counts = {id_: len(e.versions) for id_, e in PACKED.manifest["dashboard"].items()}
    assert counts == {
        "account-balances": 1,
        "budget-envelopes": 1,
        "budget-history": 1,
        "budget-overview": 1,
        "budget-zero-based": 1,
        "cash-deposits": 1,
        "financial-overview": 3,
        "investment-holdings": 1,
        "month-summary": 2,
        "returns-income": 1,
        "widget-gallery": 3,
        "year-summary": 2,
    }
    by_tag = {(tag, id_): data for tag, kind, id_, data in release_files() if kind == "dashboard"}
    fo = [
        PACKED.version_of("dashboard", "financial-overview", by_tag[(t, "financial-overview")])
        for t in ("v0.2.0", "v0.2.1", "v0.2.3", "v0.3.0")
    ]
    assert fo == [1, 2, 2, 3]


def test_a_theme_states_the_version_its_text_gets() -> None:
    assert set(PACKED.manifest["theme"]) == {"dusty-spectrum", "quiet-slate", "vivid-jewel"}
    for tag, kind, id_, data in release_files():
        if kind == "theme":
            assert json.loads(data)["version"] == PACKED.version_of("theme", id_, data), (tag, id_)


def test_the_manifest_gives_a_re_spaced_0_3_seed_its_version_and_an_edited_one_none() -> None:
    (data,) = [d for tag, _, id_, d in release_files() if (tag, id_) == ("v0.3.0", "month-summary")]
    respaced = json.dumps(json.loads(data), indent=4).encode()  # 0.3's editor's re-save: other spacing
    assert respaced != data
    assert PACKED.version_of("dashboard", "month-summary", respaced) == 2
    edited = data.replace(b"Month Summary", b"My Month", 1)
    assert PACKED.version_of("dashboard", "month-summary", edited) == 0
    assert PACKED.version_of("dashboard", "travel", data) == 0


def test_no_dashboard_is_shipped_now_until_its_pack_file_lands() -> None:
    # B-boards' seed slices add the v0.4 files (format 3); until then each id is in the history only. The themes are
    # shipped since S2513 (`test_themes.py`)
    assert pack()["dashboard"] == {}
    assert all(e.current is None for e in PACKED.manifest["dashboard"].values())
    assert all(e.current == 1 for e in PACKED.manifest["theme"].values())


# -- build's rules -----------------------------------------------------------------------------------------------------

OLD = b'{"id": "travel", "title": "Travel"}'


def v4(version: int, title: str = "Travel") -> bytes:
    return json.dumps({"schemaVersion": 3, "id": "travel", "version": version, "title": title}).encode()


def test_a_pack_file_is_the_current_version_and_older_ones_stay_in_the_manifest() -> None:
    pack = build(
        [("dashboard", "travel", OLD)], [("dashboard", "travel", 2, v4(2)), ("dashboard", "travel", 3, v4(3, "T"))]
    )
    entry = pack.manifest["dashboard"]["travel"]
    assert entry.current == 3
    assert [v.version for v in entry.versions] == [1, 2, 3]
    shipped = pack.shipped("dashboard", "travel")
    assert shipped is not None
    assert (shipped.version, shipped.text) == (3, v4(3, "T").decode())
    assert pack.pristine("dashboard", "travel", b' { "title" : "Travel", "id" : "travel" } ')  # 0.3's text
    assert pack.pristine("dashboard", "travel", v4(2))
    assert not pack.pristine("dashboard", "travel", v4(2, "Mine"))
    assert pack.ids("dashboard") == ("travel",)


def test_history_alone_is_never_pristine() -> None:
    pack = build([("dashboard", "travel", OLD)], [])
    assert pack.manifest["dashboard"]["travel"].current is None
    assert not pack.pristine("dashboard", "travel", OLD)
    assert pack.version_of("dashboard", "travel", OLD) == 1


@pytest.mark.parametrize(
    ("pack", "why"),
    [
        ([("dashboard", "travel", 1, v4(1))], "a new text needs a version above"),  # 1 is the history's
        ([("dashboard", "travel", 2, v4(3))], "the file says"),
        ([("dashboard", "trip", 2, v4(2))], "the file says"),
        ([("dashboard", "travel", 2, v4(2)), ("dashboard", "travel", 3, v4(2).replace(b"2", b"3", 1))], ""),
    ],
)
def test_a_pack_that_breaks_the_rules_stops_the_build(pack: list[tuple[str, str, int, bytes]], why: str) -> None:
    if not why:  # the last case is legal: a new text with a new version
        build([("dashboard", "travel", OLD)], pack)  # type: ignore[arg-type]
        return
    with pytest.raises(ManifestError, match=why):
        build([("dashboard", "travel", OLD)], pack)  # type: ignore[arg-type]


def test_a_pack_text_equal_to_a_history_text_keeps_its_number() -> None:
    theme = b'{"id": "quiet-slate", "version": 1, "brand": "#5f6a82"}'
    pack = build([("theme", "quiet-slate", theme)], [("theme", "quiet-slate", 1, theme.replace(b", ", b",\n "))])
    assert pack.manifest["theme"]["quiet-slate"].current == 1
    assert len(pack.manifest["theme"]["quiet-slate"].versions) == 1
    # a history whose second text still says version 1 (numbered 2 here): a pack file of that text named 1 is refused
    second = theme.replace(b"#5f6a82", b"#000000")
    with pytest.raises(ManifestError, match="its text is version 2's"):
        build(
            [("theme", "quiet-slate", theme), ("theme", "quiet-slate", second)], [("theme", "quiet-slate", 1, second)]
        )


def test_a_history_file_whose_id_is_not_its_name_stops_the_build() -> None:
    with pytest.raises(ManifestError, match="its id is"):
        build([("dashboard", "trip", OLD)], [])


def test_canonical_hashes_are_of_the_canonical_text() -> None:
    entry = build([("dashboard", "travel", OLD)], []).manifest["dashboard"]["travel"]
    text = canonical(OLD)
    assert text is not None
    assert entry.versions[0].canonical == sha256_hex(text.encode())
    assert entry.versions[0].files == (sha256_hex(OLD),)
