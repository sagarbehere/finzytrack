"""The workspace's colour themes, read (B-core B.9, B.10 "Pristine", B.11 `dashboard_themes.list`; S2513, BC18).

The shipped themes and the `.json` files of `.finzytrack/dashboard-themes/`, by the dashboards store's rules
(`app.recipes.usecases.store`): a file is its own `id`; of two files with one id the undamaged one counts, else
`<id>.json`; a file with a shipped id is that theme's edited copy, unless it is pristine (its canonical text is a
shipped version's, [OWN-THEMES]), when the shipped one is served and the file left as it is. Each file is read, checked
(`app.recipes.usecases.check.check_theme`) and let go before the next; nothing is kept between calls: a theme is small
(at most `MAX_THEME_BYTES`) and its check runs no SQL.

An exception nobody expected on one theme lists that one as not shown (`failed`, S2524), and the others go on.

A theme with a mistake has no `document`, so nothing can draw with it; the shipped Quiet Slate is always given beside
the list as what to draw with instead (B.9, [UX-D25]). Which theme is in use is a setting nothing reads before BC10.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from functools import partial
from typing import Final

from app.recipes.core.shipped import Pack
from app.recipes.usecases.check import Checked, check_theme
from app.recipes.usecases.contained import Contained
from app.recipes.usecases.store import (
    FINE,
    HIDDEN,
    Facts,
    Folder,
    FolderEntry,
    NotShown,
    Source,
    Unreadable,
    display_name,
    facts_of,
    opens,
    why_unreadable,
)

__all__ = [
    "FALLBACK",
    "MAX_THEME_BYTES",
    "MAX_THEME_ISSUES",
    "THEMES",
    "ThemeEntry",
    "fallback",
    "list_themes",
    "theme_failed",
]

THEMES: Final = (".finzytrack", "dashboard-themes")
"""The workspace's themes folder, inside the workspace folder (B.10)."""
MAX_THEME_BYTES: Final = 16 * 1024
"""The largest theme file read: v0.3's largest is under 2 KB. Each call checks every file, so this bounds its time."""
MAX_THEME_ISSUES: Final = 50
"""The most issues listed for one theme (`Checked.total` counts them all): a folder holds up to 256 of them."""
FALLBACK: Final = "quiet-slate"
TOO_LARGE: Final = "it is larger than 16 KiB, more than any theme needs"


@dataclass(frozen=True, slots=True)
class ThemeEntry:
    """One theme, or one file of the folder that is not shown (`source` None)."""

    id: str | None
    source: Source | None
    path: str | None
    """The workspace file's name: the file read, or a shipped theme's pristine file."""
    version: int | None
    """A shipped theme's version."""
    checked: Checked | None = None
    sha256: str | None = None
    name: str | None = None
    description: str | None = None
    duplicate_of: str | None = None
    unreadable: Unreadable | None = None
    not_shown: NotShown | None = None


def _failed() -> Unreadable:
    return "failed"


def theme_failed(path: str | None, fid: str | None = None) -> ThemeEntry:
    """A theme our own code failed on: it is not shown."""
    words = NotShown("FILE_UNREADABLE", (("why", why_unreadable("failed")),))
    return ThemeEntry(fid, None, path, None, unreadable="failed", not_shown=words)


def list_themes(pack: Pack, folder: Folder, contained: Contained | None = None) -> tuple[ThemeEntry, ...]:
    """Every theme by id, then the files that are not shown, by file name (`TooManyFiles` past the folder's bound)."""
    contained = Contained() if contained is None else contained
    shown = {
        fid: contained.run("file", (), partial(_shipped, pack, fid), partial(theme_failed, None, fid))
        for fid in pack.ids("theme")
    }
    others: list[ThemeEntry] = []
    groups: dict[str, list[tuple[Facts, Checked]]] = {}
    for file in folder.names():
        name = display_name(file.name)
        found = contained.run("file", (), partial(_read, folder, file, name), _failed)
        if isinstance(found, str):
            words = NotShown("FILE_UNREADABLE", (("why", why_unreadable(found, TOO_LARGE)),))
            others.append(ThemeEntry(None, None, name, None, unreadable=found, not_shown=words))
            continue
        facts, checked = found
        if facts.id is None:
            code = NotShown("ID_TOO_LONG" if facts.long_id else "NO_ID", ())
            others.append(_entry(facts, checked, None, None, code))
        else:
            groups.setdefault(facts.id, []).append((facts, checked))
    for fid, group in groups.items():
        errors = {facts.name: checked.counts[0] for facts, checked in group}
        judge = partial(_judge, pack, fid, errors)
        winner = opens(fid, [facts for facts, _ in group], judge)
        for facts, checked in group:
            if facts is winner:
                work = partial(_workspace, pack, fid, facts, checked)
                shown[fid] = contained.run("file", (), work, partial(theme_failed, facts.name, fid))
                continue
            words = NotShown("DUPLICATE_ID", (("file", facts.name), ("id", fid)))
            others.append(_entry(facts, None, None, winner.name, words))
    others.sort(key=lambda e: ((e.path or "").casefold(), e.path or ""))
    return (*(shown[fid] for fid in sorted(shown)), *others)


def _read(folder: Folder, file: FolderEntry, name: str) -> tuple[Facts, Checked] | Unreadable:
    if name != file.name:
        return "bad_name"
    data = folder.read(name) if file.regular else "not_a_file"
    if isinstance(data, str):
        return data
    facts = facts_of(name, data, "name")
    return facts if isinstance(facts, str) else (facts, check_theme(data.decode("utf-8")))


def fallback(pack: Pack) -> ThemeEntry:
    """The shipped Quiet Slate, whatever the workspace holds."""
    return _shipped(pack, FALLBACK)


def _shipped(pack: Pack, fid: str, pristine: Facts | None = None) -> ThemeEntry:
    file = pack.files["theme"][fid]
    facts = facts_of(f"{fid}.json", file.text.encode("utf-8"), "name")
    assert not isinstance(facts, str)  # noqa: S101 (the build holds every pack file to UTF-8)
    path, sha = (None, facts.sha256) if pristine is None else (pristine.name, pristine.sha256)
    checked = check_theme(file.text)
    return ThemeEntry(fid, "shipped", path, file.version, checked, sha, facts.title, facts.description)


def _pristine(pack: Pack, fid: str, facts: Facts) -> bool:
    return facts.canonical_sha256 is not None and pack.pristine_sha("theme", fid, facts.canonical_sha256)


def _judge(pack: Pack, fid: str, errors: Mapping[str, int], facts: Facts) -> int:
    """A pristine theme is served as the shipped one, whatever today's checker says of its text."""
    fine = errors[facts.name] == 0 or (pack.shipped("theme", fid) is not None and _pristine(pack, fid, facts))
    return FINE if fine else HIDDEN  # a theme with a mistake draws nothing


def _workspace(pack: Pack, fid: str, facts: Facts, checked: Checked) -> ThemeEntry:
    if pack.shipped("theme", fid) is None:
        return _entry(facts, checked, "yours")
    if _pristine(pack, fid, facts):
        return _shipped(pack, fid, facts)
    return _entry(facts, checked, "edited")


def _entry(
    facts: Facts,
    checked: Checked | None,
    source: Source | None,
    duplicate_of: str | None = None,
    not_shown: NotShown | None = None,
) -> ThemeEntry:
    """A workspace file's entry."""
    return ThemeEntry(
        facts.id,
        source,
        facts.name,
        None,
        checked,
        facts.sha256,
        facts.title,
        facts.description,
        duplicate_of,
        not_shown=not_shown,
    )
