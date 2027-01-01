"""The dashboards store's reads (B-core B.10, B.3 "Which stages run where" and "Two files with one id", B.11; B.15's
BC4 row and its must-not-pass tests; B.15a T18, T19, T20, T24; S2505).

Spec, as the tests read it:
- B.10: workspace files are `.finzytrack/dashboards/*.json`; the shipped dashboards are the content pack's, read-only,
  "served as they are until someone saves an edit"; "a workspace file with a shipped `id` is the edited copy and is
  shown instead ... unless it is pristine"; a pristine file "is not shown as "edited" and it gets later shipped fixes at
  once"; "the user's file is never deleted on a pristine judgement"; `newer_shipped` marks "an edited copy whose version
  is older than the shipped one".
- B.1 `origin`: "a workspace file with a shipped `id` and no `origin` has the version the shipped manifest finds for its
  bytes, else 0".
- B.3 / [OWN-Q2] / T24: "the file named `<id>.json` opens; the other is listed ... and does not open. When neither is
  named `<id>.json`, the one whose file name sorts first opens". And before it (the owner, BL-2532, S2525): "of two
  dashboard files with one id, the undamaged one opens"; that rule "decides only when both are fine or both damaged".
- B.3: list and get "read from a bounded cache keyed by `(file sha256, catalog version)`".
- BC4's row: "a format 2 workspace file is listed, not opened, until BC3a".
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field, replace
from typing import Any

import pytest

from app.mirror.schema_only import Unchecked, Why
from app.platform.observability.events import Event
from app.recipes.catalog import registry, version_gen
from app.recipes.core.dashboard_links import Target
from app.recipes.core.shipped import Pack, build
from app.recipes.usecases import check as check_module
from app.recipes.usecases import store as store_module
from app.recipes.usecases.check import Checked
from app.recipes.usecases.contained import Contained
from app.recipes.usecases.store import FolderEntry, NotShipped, Stopped, Store, Unknown, Unreadable
from app.workspaces.recipe_cache import RecipeCache
from tests.recipes.store_support import OLD, SHIPPED, SHIPPED_TEXT, dash, pack, raw
from tests.recipes.support import month

pytestmark = [pytest.mark.cap("CAP-DASH-FILES"), pytest.mark.cap("CAP-DASH-SEED-FIX")]


type File = tuple[str, bytes | Unreadable]
"""A file of the folder in memory: its name, and its bytes or why it cannot be read."""


@dataclass
class Memory:
    """The folder port over files in memory; `reads` counts each file read."""

    files: dict[str, bytes | Unreadable]
    reads: list[str] = field(default_factory=list[str])

    def names(self) -> tuple[FolderEntry, ...]:
        regular = {n: v != "not_a_file" for n, v in self.files.items()}
        return tuple(FolderEntry(n, regular[n]) for n in sorted(self.files, key=lambda n: (n.casefold(), n)))

    def read(self, name: str) -> bytes | Unreadable:
        self.reads.append(name)
        found = self.files[name]
        return found if isinstance(found, str) else bytes(bytearray(found))  # new bytes, as a disk gives


def store(*files: File, cache: RecipeCache | None = None, the_pack: Pack | None = None) -> Store:
    return Store(the_pack or pack(), Memory(dict(files)), cache if cache is not None else RecipeCache(), None)


def f(name: str, doc: object, indent: int | None = None) -> File:
    return (name, doc if isinstance(doc, bytes) else raw(doc, indent))


def one(s: Store, fid: str) -> store_module.Entry:
    (found,) = [e for e in s.entries() if e.id == fid and e.source is not None]
    return found


def test_the_fixtures_dashboard_has_no_issue() -> None:
    deps = {"monthly-income": ("month", "year")}  # S2513: its period's parameters
    assert store().served("month-summary").reading.checked == Checked((), SHIPPED, 0, (0, 0, 0), param_deps=deps)


def test_with_no_file_the_shipped_dashboard_is_served() -> None:
    s = store()
    (entry,) = s.entries()
    assert (entry.id, entry.source, entry.path, entry.version, entry.newer_shipped) == (
        "month-summary",
        "shipped",
        None,
        2,
        None,
    )
    assert (entry.status, entry.counts, entry.format, entry.title) == ("ok", (0, 0, 0), 3, "Month Summary")
    assert s.served("month-summary").text == SHIPPED_TEXT.decode()


def test_a_file_differing_only_in_spacing_and_key_order_is_pristine_and_served_as_shipped() -> None:
    respaced = dict(reversed(list(SHIPPED.items())))
    s = store(f("month-summary.json", respaced, indent=7))
    entry = one(s, "month-summary")
    assert (entry.source, entry.path, entry.version, entry.newer_shipped) == ("shipped", "month-summary.json", 2, None)
    assert s.served("month-summary").text == SHIPPED_TEXT.decode()  # the shipped text, not the file's


def test_a_pristine_0_3_seed_shows_the_current_shipped_version_at_once() -> None:
    s = store(f("month-summary.json", OLD, indent=4))  # 0.3's editor re-saved it with other spacing
    entry = one(s, "month-summary")
    assert (entry.source, entry.version, entry.format, entry.status) == ("shipped", 2, 3, "ok")
    assert s.served("month-summary").text == SHIPPED_TEXT.decode()


def test_a_bytes_comparison_would_miss_the_pristine_file() -> None:
    respaced = raw(SHIPPED, indent=7)
    assert respaced != SHIPPED_TEXT
    assert one(store(f("month-summary.json", respaced)), "month-summary").source == "shipped"


@pytest.mark.parametrize(
    "change",
    [
        {"title": "My Month"},
        {"layout": {"columns": 12, "gap": "1.50rem", "rowHeight": "140px"}},  # a number-like text written another way
        {"widgets": [*reversed(dash()["widgets"] * 2)]},
    ],
)
def test_any_other_change_is_an_edited_copy_shown_instead(change: dict[str, Any]) -> None:
    edited = {**SHIPPED, **change}
    s = store(f("month-summary.json", edited))
    entry = one(s, "month-summary")
    assert (entry.source, entry.path) == ("edited", "month-summary.json")
    assert s.served("month-summary").text == raw(edited).decode()


def test_a_number_written_another_way_is_an_edit() -> None:
    text = SHIPPED_TEXT.replace(b'"columns": 12', b'"columns": 12.0')
    assert json.loads(text) == SHIPPED  # equal as parsed numbers
    assert one(store(f("month-summary.json", text)), "month-summary").source == "edited"


def test_a_key_written_twice_is_an_edit() -> None:
    text = SHIPPED_TEXT.replace(b'"title": "Month Summary"', b'"title": "Mine", "title": "Month Summary"', 1)
    assert json.loads(text) == SHIPPED  # the last value is the shipped one
    assert one(store(f("month-summary.json", text)), "month-summary").source == "edited"


def test_an_edited_copy_without_origin_gets_version_0_and_the_newer_version_notice() -> None:
    entry = one(store(f("month-summary.json", {**SHIPPED, "title": "Mine"})), "month-summary")
    assert (entry.version, entry.newer_shipped) == (0, 2)


def test_an_edited_0_3_seed_without_origin_gets_the_newer_version_notice() -> None:
    entry = one(store(f("month-summary.json", {**OLD, "title": "My Month"})), "month-summary")
    assert (entry.source, entry.version, entry.newer_shipped, entry.format) == ("edited", 0, 2, 2)
    assert entry.status == "errors"  # format 2: listed, not opened, until BC3a


def test_origin_gives_an_edited_copy_its_version() -> None:
    current = {**SHIPPED, "title": "Mine", "origin": {"id": "month-summary", "version": 2}}
    older = {**SHIPPED, "title": "Mine", "origin": {"id": "month-summary", "version": 1}}
    del current["version"], older["version"]
    a = one(store(f("month-summary.json", current)), "month-summary")
    b = one(store(f("month-summary.json", older)), "month-summary")
    assert (a.version, a.newer_shipped, a.origin) == (2, None, ("month-summary", 2))
    assert (b.version, b.newer_shipped) == (1, 2)


def test_origin_naming_another_id_is_a_record_only() -> None:
    copied = dash("my-month", "Mine", origin={"id": "month-summary", "version": 1})
    entry = one(store(f("my-month.json", copied)), "my-month")
    assert (entry.source, entry.origin, entry.version, entry.newer_shipped) == (
        "yours",
        ("month-summary", 1),
        None,
        None,
    )
    hand = {**SHIPPED, "title": "Mine", "origin": {"id": "travel", "version": 9}}
    assert one(store(f("x.json", hand)), "month-summary").version == 0  # not its own id's origin: the manifest's


def test_a_file_with_any_other_id_is_yours() -> None:
    s = store(f("travel.json", dash("travel", "Travel")))
    assert [(e.id, e.source) for e in s.entries()] == [("month-summary", "shipped"), ("travel", "yours")]


def test_history_only_ids_are_not_shipped() -> None:
    p = build([("dashboard", "month-summary", raw(OLD))], [])
    s = store(f("month-summary.json", OLD), the_pack=p)
    (entry,) = s.entries()
    assert (entry.source, entry.version, entry.newer_shipped) == ("yours", None, None)
    with pytest.raises(NotShipped):
        s.served("month-summary", shipped_only=True)


def test_the_shipped_version_of_an_edited_one() -> None:
    s = store(f("month-summary.json", {**SHIPPED, "title": "Mine"}))
    served = s.served("month-summary", shipped_only=True)
    assert (served.entry.source, served.text) == ("shipped", SHIPPED_TEXT.decode())
    with pytest.raises(NotShipped):
        store(f("travel.json", dash("travel"))).served("travel", shipped_only=True)
    with pytest.raises(Unknown):
        s.served("travel")


# -- two files with one id (T24) ---------------------------------------------------------------------------------------


def test_the_file_named_after_the_id_opens_and_the_other_is_flagged() -> None:
    s = store(f("a-travel.json", dash("travel", "Copy")), f("travel.json", dash("travel", "Travel")))
    entries = s.entries()
    assert [(e.id, e.source, e.path, e.duplicate_of) for e in entries] == [
        ("month-summary", "shipped", None, None),
        ("travel", "yours", "travel.json", None),
        ("travel", None, "a-travel.json", "travel.json"),
    ]
    assert (entries[2].status, entries[2].counts) == ("errors", (1, 0, 0))
    assert entries[2].not_shown is not None
    assert entries[2].not_shown.code == "DUPLICATE_ID"
    assert entries[2].not_shown.template.format(**dict(entries[2].not_shown.args)) == (
        '"a-travel.json" also says its id is "travel"; it is not shown.'
    )
    assert entries[2].not_shown.next_step == "Rename its id to show it."
    assert json.loads(s.served("travel").text)["title"] == "Travel"


def test_with_neither_so_named_the_first_by_file_name_opens() -> None:
    s = store(f("b.json", dash("travel", "B")), f("A.json", dash("travel", "A")))
    assert json.loads(s.served("travel").text)["title"] == "A"
    (flagged,) = [e for e in s.entries() if e.duplicate_of is not None]
    assert (flagged.path, flagged.duplicate_of) == ("b.json", "A.json")


def test_two_copies_of_a_shipped_id_one_opens_as_the_edited_copy() -> None:
    s = store(f("mine.json", {**SHIPPED, "title": "Z"}), f("month-summary.json", {**SHIPPED, "title": "Mine"}))
    assert one(s, "month-summary").path == "month-summary.json"
    assert [e.path for e in s.entries() if e.duplicate_of == "month-summary.json"] == ["mine.json"]


def test_a_flagged_file_is_not_checked(monkeypatch: pytest.MonkeyPatch) -> None:
    checked: list[str] = []
    real = check_module.check_text

    def spy(text: str, *args: Any, **kwargs: Any) -> Checked:
        checked.append(json.loads(text)["title"])
        return real(text, *args, **kwargs)

    monkeypatch.setattr(store_module, "check_text", spy)
    store(f("a.json", dash("travel", "A")), f("b.json", dash("travel", "B"))).entries()
    assert "B" not in checked


def damaged(title: str) -> dict[str, Any]:
    return {**dash("travel", title), "widgets": [5]}


NEWER = {**dash("travel", "Newer"), "schemaVersion": 99}


@pytest.mark.parametrize(
    "bad", [damaged("Bad"), {**dash("travel", "Bad"), "zzz": 1}, NEWER], ids=["card", "frame", "newer"]
)
@pytest.mark.parametrize(
    ("first", "second"), [("travel.json", "z.json"), ("Travel.json", "z.json"), ("a.json", "b.json")]
)
def test_the_undamaged_one_of_two_files_opens_whatever_their_names(
    bad: dict[str, Any], first: str, second: str
) -> None:
    """Must not pass: `a.json`, broken, and `b.json`, right, with one id, and the broken one served."""
    s = store(f(first, bad), f(second, dash("travel", "Good")))
    assert json.loads(s.served("travel").text)["title"] == "Good"
    assert (one(s, "travel").path, one(s, "travel").status) == (second, "ok")
    (flagged,) = [e for e in s.entries() if e.duplicate_of is not None]
    assert (flagged.path, flagged.duplicate_of, flagged.not_shown and flagged.not_shown.code) == (
        first,
        second,
        "DUPLICATE_ID",
    )
    assert s.targets()["travel"] == store(f("travel.json", dash("travel", "Good"))).targets()["travel"]


def test_of_two_damaged_files_and_of_two_fine_ones_the_name_decides() -> None:
    card = dash()["widgets"][0]
    warned = {**dash("travel", "Warned"), "widgets": [card, {**card, "id": "over"}]}  # two cards in one place
    assert one(store(f("a.json", warned)), "travel").status == "warnings"
    for a, b in (
        (damaged("A"), damaged("B")),
        (dash("travel", "A"), dash("travel", "B")),
        (warned, dash("travel", "B")),
    ):
        assert one(store(f("a.json", a), f("travel.json", b)), "travel").path == "travel.json"
        assert one(store(f("a.json", a), f("b.json", b)), "travel").path == "a.json"


BROKEN_FRAME: dict[str, Any] = {**dash("travel", "Frame"), "zzz": 1}


TOKEN_TITLE = dash("travel", "{{params.x}}")
"""An error of the frame that leaves a document (B.3: a token in its title stops the dashboard)."""


@pytest.mark.parametrize("hidden", [BROKEN_FRAME, TOKEN_TITLE, NEWER], ids=["frame", "title", "newer"])
def test_of_two_damaged_files_the_one_that_can_still_be_shown_opens(hidden: dict[str, Any]) -> None:
    """The owner, 2026-12-31 (BL-2533): "Yes". Must not pass: a file nobody can show opened by its name, over one with a
    single broken card."""
    s = store(f("travel.json", hidden), f("z.json", damaged("Card")))
    assert (one(s, "travel").path, one(s, "travel").status) == ("z.json", "errors")
    assert json.loads(s.served("travel").text)["title"] == "Card"
    assert [e.path for e in s.entries() if e.duplicate_of == "z.json"] == ["travel.json"]


def test_an_undamaged_file_still_opens_before_one_that_can_only_be_shown() -> None:
    files = f("travel.json", damaged("Card")), f("a.json", BROKEN_FRAME), f("z.json", dash("travel", "Good"))
    assert one(store(*files), "travel").path == "z.json"


def test_of_two_files_nobody_can_show_the_name_decides() -> None:
    for a, b in ((BROKEN_FRAME, NEWER), (NEWER, BROKEN_FRAME)):
        assert store(f("travel.json", a), f("z.json", b)).served("travel").entry.path == "travel.json"
        assert store(f("a.json", a), f("b.json", b)).served("travel").entry.path == "a.json"


def test_a_file_that_changed_during_the_call_opens_after_one_with_a_broken_card() -> None:
    memory = Memory(dict((f("travel.json", dash("travel", "Old")), f("z.json", damaged("Card")))))
    s = Store(pack(), memory, RecipeCache(), None)
    memory.files["travel.json"] = raw(dash("travel", "New"))
    assert s.served("travel").entry.path == "z.json"


def test_the_check_served_is_the_opening_files_own() -> None:
    """Must not pass: of two with a broken card, the first one's text with the second one's check."""
    got = store(f("travel.json", damaged("A")), f("z.json", damaged("B"))).served("travel")
    assert (got.entry.path, got.reading.sha256) == ("travel.json", got.entry.sha256)


def test_a_file_our_own_code_fails_on_opens_after_one_with_a_broken_card(monkeypatch: pytest.MonkeyPatch) -> None:
    real = store_module.check_text

    def failing(text: str, *args: Any, **kwargs: Any) -> Checked:
        if '"Boom"' in text:
            raise ZeroDivisionError
        return real(text, *args, **kwargs)

    def log(event: Event, /, **fields: object) -> None:
        assert (event.name, fields["part"]) == ("recipes.part_failed", "file")

    monkeypatch.setattr(store_module, "check_text", failing)
    files = dict((f("travel.json", dash("travel", "Boom")), f("z.json", damaged("Card"))))
    s = Store(pack(), Memory(files), RecipeCache(), None, Contained(log))
    assert s.served("travel").entry.path == "z.json"


def test_a_damaged_file_whose_check_did_not_end_is_served_with_that_check(monkeypatch: pytest.MonkeyPatch) -> None:
    real, seen = store_module.check_text, list[str]()

    def slow(text: str, *args: Any, **kwargs: Any) -> Checked:
        seen.append(text)
        return replace(real(text, *args, **kwargs), settled=False)

    monkeypatch.setattr(store_module, "check_text", slow)
    store(f("travel.json", damaged("A")), f("z.json", damaged("B"))).served("travel")
    assert len(seen) == 2


def test_of_three_files_the_first_undamaged_by_the_names_rule_opens() -> None:
    files = (
        f("travel.json", damaged("1")),
        f("a.json", damaged("2")),
        f("b.json", dash("travel")),
        f("c.json", dash("travel")),
    )
    s = store(*files)
    assert one(s, "travel").path == "b.json"
    assert [e.path for e in s.entries() if e.duplicate_of == "b.json"] == ["a.json", "c.json", "travel.json"]


def test_a_damaged_copy_of_a_shipped_one_never_hides_an_untouched_or_an_edited_one() -> None:
    bad = f("month-summary.json", {**SHIPPED, "widgets": [5]})
    s = store(bad, f("untouched.json", SHIPPED, 2))
    assert (one(s, "month-summary").source, one(s, "month-summary").path) == ("shipped", "untouched.json")
    s = store(f("a.json", OLD), f("mine.json", {**SHIPPED, "title": "Mine"}))  # an untouched 0.3 file is no damage
    assert (one(s, "month-summary").source, one(s, "month-summary").path) == ("shipped", "a.json")
    s = store(bad, f("mine.json", {**SHIPPED, "title": "Mine"}))
    assert (one(s, "month-summary").source, one(s, "month-summary").path) == ("edited", "mine.json")


def test_a_file_that_cannot_be_checked_is_the_damaged_one(monkeypatch: pytest.MonkeyPatch) -> None:
    """One our own code fails on, and one another program changed since its facts were read."""
    real = store_module.check_text

    def failing(text: str, *args: Any, **kwargs: Any) -> Checked:
        if '"Boom"' in text:
            raise ZeroDivisionError
        return real(text, *args, **kwargs)

    monkeypatch.setattr(store_module, "check_text", failing)
    told: list[str] = []

    def log(event: Event, /, **fields: object) -> None:
        told.append(f"{event.name} {fields['exception_type']}")

    contained = Contained(log)
    files = dict((f("travel.json", dash("travel", "Boom")), f("z.json", dash("travel", "Good"))))
    s = Store(pack(), Memory(files), RecipeCache(), None, contained)
    assert one(s, "travel").path == "z.json"
    assert told == ["recipes.part_failed ZeroDivisionError"]
    memory = Memory(dict((f("travel.json", dash("travel", "Old")), f("z.json", dash("travel", "Good")))))
    s = Store(pack(), memory, RecipeCache(), None)
    memory.files["travel.json"] = raw(dash("travel", "New"))
    assert one(s, "travel").path == "z.json"


def test_only_a_shared_id_costs_a_check_and_only_once_it_is_asked_for(monkeypatch: pytest.MonkeyPatch) -> None:
    """V1's F2: a run or a check of one dashboard never pays for the files of another id."""
    checked: list[str] = []
    real = store_module.check_text

    def spy(text: str, *args: Any, **kwargs: Any) -> Checked:
        checked.append(json.loads(text)["title"])
        return real(text, *args, **kwargs)

    monkeypatch.setattr(store_module, "check_text", spy)
    s = store(f("a.json", dash("travel", "A")), f("b.json", dash("travel", "B")), f("trips.json", dash("trips", "T")))
    targets = s.targets({"mine": Target({})})
    assert (sorted(targets), len(targets)) == (["mine", "month-summary", "travel", "trips"], 4)
    assert (targets["mine"], targets.get("gone"), targets["trips"].params is None) == (Target({}), None, False)
    s.served("trips")
    assert checked == ["T"]
    assert targets["travel"].params is not None
    assert checked == ["T", "A"]


@pytest.mark.parametrize("ends", ["never", "the second time"])
def test_a_check_that_did_not_end_never_opens_a_file_before_a_fine_one(
    monkeypatch: pytest.MonkeyPatch, ends: str
) -> None:
    """V1's F1: SQL left unchecked is no error, and the next check of the same bytes may find one."""
    real, seen = store_module.check_text, list[str]()

    def busy(text: str, *args: Any, **kwargs: Any) -> Checked:
        title = json.loads(text)["title"]
        seen.append(title)
        if not title.startswith("Slow"):
            return real(text, *args, **kwargs)
        if ends == "never" or seen.count(title) == 1:
            return replace(real(text, *args, **kwargs), settled=False)
        return real(text.replace('"widgets"', '"zzz": 1, "widgets"'), *args, **kwargs)

    monkeypatch.setattr(store_module, "check_text", busy)
    slow, slower = f("travel.json", dash("travel", "Slow")), f("z.json", dash("travel", "Slow 2"))
    assert one(store(slow, f("z.json", dash("travel", "Good"))), "travel").path == "z.json"
    seen.clear()  # each a call of its own: its first check of the slow file does not end
    assert one(store(slow, f("z.json", damaged("Bad"))), "travel").path == "travel.json"
    seen.clear()
    assert one(store(f("travel.json", damaged("Bad")), slower), "travel").path == "z.json"
    seen.clear()
    kept = one(store(slow, slower), "travel")  # neither known: the names decide, by the one check
    assert (kept.path, kept.status) == ("travel.json", "ok")
    assert [title for title in seen if title.startswith("Slow")] == ["Slow", "Slow 2"]


# -- files the store cannot open ---------------------------------------------------------------------------------------


def test_files_without_a_readable_id_are_listed_by_name() -> None:
    s = store(
        f("broken.json", b'{"schemaVersion": 3,'),
        f("noid.json", {k: v for k, v in dash().items() if k != "id"}),
        f("bad-id.json", dash("Not An Id")),
        f("long.json", dash("a" * 129)),
        ("big.json", "too_large"),
        ("link.json", "not_a_file"),
        ("latin1.json", b'{"title": "\xe9"}'),
    )
    unshown = [(e.path, e.id, e.source, e.status, e.unreadable) for e in s.entries() if e.source is None]
    assert unshown == [
        ("bad-id.json", None, None, "errors", None),
        ("big.json", None, None, "errors", "too_large"),
        ("broken.json", None, None, "errors", None),
        ("latin1.json", None, None, "errors", "not_utf8"),
        ("link.json", None, None, "errors", "not_a_file"),
        ("long.json", None, None, "errors", None),
        ("noid.json", None, None, "errors", None),
    ]
    codes = {e.path: (e.not_shown.code, dict(e.not_shown.args)) for e in s.entries() if e.not_shown is not None}
    assert codes == {
        "bad-id.json": ("NO_ID", {}),
        "big.json": ("FILE_UNREADABLE", {"why": "it is larger than 512 KiB, more than any dashboard needs"}),
        "broken.json": ("NO_ID", {}),
        "latin1.json": ("FILE_UNREADABLE", {"why": "it is not UTF-8 text"}),
        "link.json": ("FILE_UNREADABLE", {"why": "it is not a regular file (a link, a folder or a pipe)"}),
        "long.json": ("ID_TOO_LONG", {}),
        "noid.json": ("NO_ID", {}),
    }
    by_path = {e.path: e for e in s.entries()}
    assert by_path["broken.json"].counts == (2, 0, 0)  # its JSON_SYNTAX and its not being shown
    assert by_path["long.json"].counts == (1, 0, 0)  # it checks clean: the one error is its not being shown (F7)
    assert by_path["long.json"].not_shown is not None
    assert (
        by_path["long.json"].not_shown.template == "This file's id is longer than 128 characters, so it is not shown."
    )
    for entry in s.entries():  # the status always agrees with the counts
        assert (entry.status == "errors") == (entry.counts[0] > 0), entry.path


def test_a_newer_format_is_listed_newer_and_read_no_further() -> None:
    s = store(f("future.json", {"schemaVersion": 4, "id": "future", "title": "From the future"}))
    entry = one(s, "future")
    assert (entry.status, entry.format, entry.counts, entry.title) == ("newer", 4, (0, 0, 0), "From the future")
    assert s.served("future").reading.checked is None


def test_a_format_2_file_is_listed_not_opened() -> None:
    s = store(f("old.json", {"schemaVersion": 2, "id": "old", "title": "Old"}))
    entry = one(s, "old")
    assert (entry.status, entry.format) == ("errors", 2)
    checked = s.served("old").reading.checked
    assert checked is not None
    assert [i.code.value for i in checked.issues] == ["FORMAT_NOT_YET_READ"]
    assert (
        checked.issues[0].template
        == "This file was written for Finzytrack 0.2 or 0.3; it opens once this version can read it."
    )
    assert checked.document is None


def test_titles_and_descriptions_are_cut() -> None:
    entry = one(store(f("t.json", dash("t", "T" * 500, description="d" * 2000))), "t")
    assert entry.title is not None
    assert entry.description is not None
    assert (len(entry.title), len(entry.description)) == (120, 500)


# -- the cache ---------------------------------------------------------------------------------------------------------


class Counting:
    def __init__(self, monkeypatch: pytest.MonkeyPatch, settled: bool = True) -> None:
        self.calls = 0
        real = check_module.check_text

        def counted(text: str, *args: Any, **kwargs: Any) -> Checked:
            self.calls += 1
            out = real(text, *args, **kwargs)
            return out if settled else Checked(out.issues, out.document, out.total, out.counts, settled=False)

        monkeypatch.setattr(store_module, "check_text", counted)


def test_a_second_read_of_the_same_bytes_is_not_checked_again(monkeypatch: pytest.MonkeyPatch) -> None:
    count = Counting(monkeypatch)
    cache = RecipeCache()
    files = (f("travel.json", dash("travel")),)
    store(*files, cache=cache).entries()
    first = count.calls
    store(*files, cache=cache).entries()
    assert (first, count.calls) == (2, 2)  # the shipped one and travel, once each
    store(f("travel.json", dash("travel", "Changed")), cache=cache).entries()
    assert count.calls == 3  # other bytes: checked again


def test_a_check_that_depends_on_the_load_is_never_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    count = Counting(monkeypatch, settled=False)
    cache = RecipeCache()
    store(cache=cache).entries()
    store(cache=cache).entries()
    assert count.calls == 2
    assert len(cache) == 0


def test_the_checker_marks_a_statement_out_of_time_unsettled(monkeypatch: pytest.MonkeyPatch) -> None:
    def answers(statements: list[Any], _children: Any) -> list[Any]:
        return [Unchecked("needs_time") for _ in statements]

    monkeypatch.setattr("app.recipes.usecases.stage6.prepare_apart", answers)
    assert not check_module.check_text(json.dumps(month())).settled

    def reads_step(statements: list[Any], _children: Any) -> list[Any]:
        return [Unchecked("reads_step") for _ in statements]

    monkeypatch.setattr("app.recipes.usecases.stage6.prepare_apart", reads_step)
    assert check_module.check_text(json.dumps(month())).settled  # SQL over a step: the same answer at any load


class Gate:
    """The SQL gate's place: one answer for every statement, and how often it was asked."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, *why: Why) -> None:
        self.why: list[Why] = list(why)
        self.asked = 0
        monkeypatch.setattr("app.recipes.usecases.stage6.prepare_apart", self)

    def __call__(self, statements: list[Any], _children: Any) -> list[Any]:
        self.asked += 1
        return [Unchecked(self.why.pop(0) if len(self.why) > 1 else self.why[0]) for _ in statements]


def with_sql(title: str = "Trip", sql: str = "SELECT 1", **more: Any) -> dict[str, Any]:
    step = {"id": "main", "kind": "sql", "sql": sql, "columns": {"amount": "money:currency"}}
    doc = dash("travel", title, **more)
    return {**doc, "widgets": [{**doc["widgets"][0], "steps": [step]}]}


def test_a_statement_refused_for_memory_is_prepared_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """S2535 (BR-14). Must not pass: a second list, get or run that prepares it again."""
    gate, cache = Gate(monkeypatch, "needs_memory"), RecipeCache()
    for _ in range(3):
        checked = store(f("travel.json", with_sql()), cache=cache).served("travel").reading.checked
        assert checked is not None
        assert [dict(one.args) for one in checked.issues if one.code.value == "SQL_UNCHECKED"] == [
            {"why": "it is too large, or checking it needs more memory than a check may use"}
        ]
    assert gate.asked == 1


@pytest.mark.parametrize("why", ["needs_time", "not_checked"])
def test_a_statement_that_ran_out_of_time_is_asked_again(monkeypatch: pytest.MonkeyPatch, why: Why) -> None:
    """Must not pass: a busy moment kept as the answer. Beside one refused for memory, too."""
    gate, cache = Gate(monkeypatch, why), RecipeCache()
    for _ in range(3):
        store(f("travel.json", with_sql()), cache=cache).served("travel")
    assert (gate.asked, len(cache)) == (3, 0)
    both = with_sql(steps=[{"id": "shared", "kind": "sql", "sql": "SELECT 2"}])
    for _ in range(2):  # each call's check asks for the two in one go
        gate.why[:] = ["needs_memory", why]
        store(f("travel.json", both), cache=cache).served("travel")
    assert (gate.asked, len(cache)) == (5, 0)


def test_a_kept_refusal_ends_with_the_file_or_the_catalog(monkeypatch: pytest.MonkeyPatch) -> None:
    """Must not pass: a refusal that outlives a change of the file's SQL or of the build's catalog."""
    gate, cache = Gate(monkeypatch, "needs_memory"), RecipeCache()
    store(f("travel.json", with_sql()), cache=cache).served("travel")
    store(f("travel.json", with_sql(sql="SELECT 2")), cache=cache).served("travel")
    assert gate.asked == 2
    monkeypatch.setattr(version_gen, "sha256", "another build's")
    store(f("travel.json", with_sql()), cache=cache).served("travel")
    assert gate.asked == 3


def test_a_file_whose_sql_no_run_takes_opens_after_a_fine_one_and_before_a_damaged_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Its check is kept now, and its card still has no figure: it is no undamaged file (BL-2532)."""
    Gate(monkeypatch, "needs_memory")
    large = f("travel.json", with_sql("Large"))
    assert one(store(large, f("z.json", dash("travel", "Good"))), "travel").path == "z.json"
    assert one(store(f("travel.json", damaged("Bad")), f("z.json", with_sql("Large"))), "travel").path == "z.json"
    assert one(store(large, f("z.json", with_sql("Large 2"))), "travel").path == "travel.json"


def test_a_kept_check_costs_no_look_at_the_catalog(monkeypatch: pytest.MonkeyPatch) -> None:
    """S2535 (BR-13). Must not pass: the catalog built or its version worked out to find a check that is kept."""
    cache = RecipeCache()
    store(f("travel.json", dash("travel")), cache=cache).entries()

    def never(*_: object) -> Any:
        raise AssertionError

    monkeypatch.setattr(check_module, "catalog", never)
    monkeypatch.setattr(registry, "catalog", never)
    monkeypatch.setattr(registry.Catalog, "version", property(never))
    again = store(f("travel.json", dash("travel")), cache=cache)
    assert one(again, "travel").status == "ok"
    assert again.served("travel").reading.checked is not None


def test_a_list_told_to_stop_reads_no_further_dashboard(monkeypatch: pytest.MonkeyPatch) -> None:
    count, said = Counting(monkeypatch), iter([False, False, True])
    files = tuple(f(f"d{i}.json", dash(f"d{i}")) for i in range(9))
    with pytest.raises(Stopped):
        store(*files).entries(lambda: next(said))
    assert count.calls == 2
    with pytest.raises(Stopped):
        store(f("x.json", {"title": "no id"})).entries(iter([False, True]).__next__)  # the files without an id too


def test_the_cache_keeps_its_bounds() -> None:
    cache = RecipeCache(max_entries=2, max_bytes=100)
    cache.put(("a", "v"), "A", 10)
    cache.put(("b", "v"), "B", 10)
    assert cache.get(("a", "v")) == "A"  # a is now the most recently used
    cache.put(("c", "v"), "C", 10)
    assert (cache.get(("b", "v")), cache.get(("a", "v")), cache.get(("c", "v"))) == (None, "A", "C")
    cache.put(("d", "v"), "D", 95)
    assert (len(cache), cache.weight, cache.get(("d", "v"))) == (1, 95, "D")
    cache.put(("e", "v"), "E", 101)  # heavier than the whole bound: not kept, nothing else let go
    assert (len(cache), cache.get(("e", "v"))) == (1, None)
    cache.put(("d", "v"), "D2", 5)
    assert (len(cache), cache.weight) == (1, 5)


def test_the_cache_stays_under_its_bound_for_many_files() -> None:
    cache = RecipeCache(max_entries=100)
    files = tuple(f(f"d{i}.json", dash(f"d{i}", f"D{i}")) for i in range(150))
    store(*files, cache=cache).entries()
    assert len(cache) == cache.max_entries
    assert RecipeCache().max_entries >= store_module.MAX_FILES + 1  # a full folder and the pack fit (F4)
    assert cache.weight <= cache.max_bytes


# -- S2505 verifier round 1 -------------------------------------------------------------------------------------------


def test_f1_a_call_holds_one_files_bytes_and_parse_at_a_time() -> None:
    import gc
    import tracemalloc

    body = b"[" + b",".join([b"{}"] * 170_000) + b"]"  # 512 KiB of the costliest parse a file may have
    assert len(body) <= 512 * 1024

    def peak(n: int) -> tuple[int, int]:
        folder = Memory({f"x{i}.json": body for i in range(n)})
        the_pack, cache = pack(), RecipeCache(max_bytes=0)
        tracemalloc.start()
        s = Store(the_pack, folder, cache, None)
        gc.collect()  # empties CPython's free lists: up to 2,000 freed tuples (110 KB) are the interpreter's, not kept
        held = tracemalloc.get_traced_memory()[0]
        s.entries()
        top = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        return held, top

    peak(1)  # the first call imports and builds what every call shares
    one_held, one_peak = peak(1)
    eight_held, eight_peak = peak(8)
    assert eight_peak < 1.5 * one_peak  # eight files cost no more at once than one (it held all eight: ~8 times)
    assert eight_held < one_held + 7 * 4096  # what is kept of each more file of 512 KiB: its facts only


def test_f2_a_file_name_that_is_not_text_is_listed_and_never_stops_the_others() -> None:
    folder = Memory({"bad\udcff.json": b"{}", "travel.json": raw(dash("travel"))})
    s = Store(pack(), folder, RecipeCache(), None)
    bad = next(e for e in s.entries() if e.unreadable is not None)
    assert (bad.path, bad.unreadable, bad.status) == ("bad\ufffd.json", "bad_name", "errors")
    assert [e.id for e in s.entries() if e.source is not None] == ["month-summary", "travel"]
    assert "bad\udcff.json" not in folder.reads  # never read


def test_f4_link_targets_are_read_without_the_checker(monkeypatch: pytest.MonkeyPatch) -> None:
    count = Counting(monkeypatch)
    trips = dash("trips", "Trips")
    targets = store(f("trips.json", trips), f("old.json", OLD | {"id": "old"})).targets()
    assert count.calls == 0
    assert set(targets) == {"month-summary", "old", "trips"}
    assert targets["old"].params is None  # a version 2 file's parameters are not read
    assert targets["trips"].params is not None


def test_f4_a_second_list_of_many_files_checks_none_again(monkeypatch: pytest.MonkeyPatch) -> None:
    count = Counting(monkeypatch)
    cache = RecipeCache()
    files = tuple(f(f"d{i:03}.json", dash(f"d{i:03}")) for i in range(store_module.MAX_FILES))
    store(*files, cache=cache).entries()
    first = count.calls
    store(*files, cache=cache).entries()
    assert (first, count.calls) == (store_module.MAX_FILES + 1, store_module.MAX_FILES + 1)


def test_f5_the_file_named_after_the_id_opens_whatever_its_case() -> None:
    s = store(f("a-copy.json", dash("travel", "Copy")), f("Travel.json", dash("travel", "Named")))
    assert one(s, "travel").path == "Travel.json"
    exact = store(f("Travel.json", dash("travel", "Folded")), f("travel.json", dash("travel", "Exact")))
    assert one(exact, "travel").path == "travel.json"  # the exact name first (a folder that tells case apart)


def test_f6_a_pristine_entrys_sha256_is_its_files_own() -> None:
    data = raw(dict(reversed(list(SHIPPED.items()))), indent=7)
    entry = one(store(f("month-summary.json", data)), "month-summary")
    assert entry.source == "shipped"
    assert entry.sha256 == hashlib.sha256(data).hexdigest()
    assert entry.shipped_sha256 == hashlib.sha256(SHIPPED_TEXT).hexdigest()
    plain = one(store(), "month-summary")
    assert plain.sha256 == plain.shipped_sha256 == hashlib.sha256(SHIPPED_TEXT).hexdigest()


def test_f8_the_cache_is_held_to_its_bytes(monkeypatch: pytest.MonkeyPatch) -> None:
    cache = RecipeCache(max_bytes=3 * len(raw(dash("d0"))))
    files = tuple(f(f"d{i}.json", dash(f"d{i}")) for i in range(10))
    store(*files, cache=cache).entries()
    assert cache.weight <= cache.max_bytes
    assert len(cache) <= 3


def test_f8_two_version_2_files_one_version_3_document_only_the_one_written_as_shipped_is_pristine() -> None:
    # B.2's M3 turns a boolean default "true" into true, so the two would upgrade to one document
    as_shipped = {**OLD, "params": [{"name": "all", "type": "boolean", "default": "true"}]}
    other = {**OLD, "params": [{"name": "all", "type": "boolean", "default": True}]}
    p = build([("dashboard", "month-summary", raw(as_shipped))], [("dashboard", "month-summary", 2, SHIPPED_TEXT)])
    assert one(store(f("month-summary.json", as_shipped, indent=3), the_pack=p), "month-summary").source == "shipped"
    assert one(store(f("month-summary.json", other, indent=3), the_pack=p), "month-summary").source == "edited"


def test_f9_an_edited_copy_without_origin_is_version_0_even_with_a_stated_version() -> None:
    entry = one(store(f("month-summary.json", {**SHIPPED, "title": "Mine", "version": 2})), "month-summary")
    assert (entry.source, entry.version, entry.newer_shipped) == ("edited", 0, 2)


def test_a_file_changed_during_the_call_is_not_served_from_its_old_facts() -> None:
    folder = Memory({"travel.json": raw(dash("travel", "Old"))})
    s = Store(pack(), folder, RecipeCache(), None)
    folder.files["travel.json"] = raw(dash("trips", "New"))
    (changed,) = [e for e in s.entries() if e.source is None]
    assert (changed.path, changed.unreadable, changed.status) == ("travel.json", "changed", "errors")
    with pytest.raises(Unknown):
        s.served("travel")
