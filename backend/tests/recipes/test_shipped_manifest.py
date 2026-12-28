"""The shipped manifest (B-core B.10 "The shipped manifest", [TR-T20]; B.15a T20; S2505).

Spec: for each shipped dashboard and theme id, its current version and the sha256 of every shipped file of that id in
0.2.0-0.3.0 and in v0.4 builds and of its canonical text, each with its version; it gives a copied or hand-placed file
without `origin` its version (the version its canonical text matches, else 0) and "is held by a test (every seed file of
every release is in it)". T20's must-not-pass: an edited 0.3 seed with no `origin` gets its version from the manifest.

The oracle for "every seed file of every release" reads this repository's release tags with git, apart from the
generator's own reading.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

from app.content.shipped_gen import manifest, pack
from app.recipes.core.canonical import canonical
from app.recipes.core.shipped import ManifestError, build, from_data, sha256_hex

pytestmark = [pytest.mark.cap("CAP-DASH-SEED-FIX")]

ROOT = Path(__file__).resolve().parents[3]
SEED_DIRS = {
    "backend/resources/seed_config/recipes/dashboards/": "dashboard",
    "backend/resources/seed_config/dashboard-themes/": "theme",
}


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True).stdout  # noqa: S603, S607


def release_files() -> list[tuple[str, str, str, bytes]]:
    """(tag, kind, file id, bytes) of every seed file of every 0.2 and 0.3 release tag."""
    tags = [t for t in git("tag", "--list").decode().split() if re.fullmatch(r"v0\.[23]\.\d+", t)]
    out: list[tuple[str, str, str, bytes]] = []
    for tag in tags:
        for path in git("ls-tree", "-r", "--name-only", tag).decode().splitlines():
            for folder, kind in SEED_DIRS.items():
                name = path.removeprefix(folder)
                if name != path and "/" not in name and name.endswith(".json"):
                    out.append((tag, kind, name.removesuffix(".json"), git("show", f"{tag}:{path}")))
    return out


PACKED = from_data(manifest(), pack())


def test_every_seed_file_of_every_release_is_in_the_manifest() -> None:
    files = release_files()
    tags = {tag for tag, _, _, _ in files}
    assert {"v0.2.0", "v0.2.1", "v0.2.2", "v0.2.3", "v0.3.0"} <= tags  # the inventory reads the real tags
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


def test_an_edited_copy_of_a_0_3_seed_without_origin_gets_its_version_from_the_manifest() -> None:
    (data,) = [d for tag, _, id_, d in release_files() if (tag, id_) == ("v0.3.0", "month-summary")]
    respaced = json.dumps(json.loads(data), indent=4).encode()  # 0.3's editor's re-save: other spacing
    assert respaced != data
    assert PACKED.version_of("dashboard", "month-summary", respaced) == 2
    edited = data.replace(b"Month Summary", b"My Month", 1)
    assert PACKED.version_of("dashboard", "month-summary", edited) == 0
    assert PACKED.version_of("dashboard", "travel", data) == 0


def test_no_id_is_shipped_now_until_its_pack_file_lands() -> None:
    # B-boards' seed slices add the v0.4 files (format 3); until then each id is in the history only
    assert pack() == {"dashboard": {}, "theme": {}}
    assert all(e.current is None for kind in ("dashboard", "theme") for e in PACKED.manifest[kind].values())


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
