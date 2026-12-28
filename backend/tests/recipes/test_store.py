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
  named `<id>.json`, the one whose file name sorts first opens".
- B.3: list and get "read from a bounded cache keyed by `(file sha256, catalog version)`".
- BC4's row: "a format 2 workspace file is listed, not opened, until BC3a".
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from typing import Any

import pytest

from app.recipes.core.shipped import Pack, build
from app.recipes.usecases import check as check_module
from app.recipes.usecases import store as store_module
from app.recipes.usecases.check import Checked
from app.recipes.usecases.store import FolderFile, NotShipped, Store, Unknown
from app.workspaces.recipe_cache import RecipeCache
from tests.recipes.support import LEDGER_STEP, month

pytestmark = [pytest.mark.cap("CAP-DASH-FILES"), pytest.mark.cap("CAP-DASH-SEED-FIX")]


def dash(id_: str = "month-summary", title: str = "Month Summary", **more: Any) -> dict[str, Any]:
    """A version 3 dashboard with no SQL (so no check starts a child process)."""
    doc = month()
    doc["id"], doc["title"] = id_, title
    doc["widgets"][0]["steps"] = [copy.deepcopy(LEDGER_STEP)]
    doc.update(more)
    return doc


def raw(doc: object, indent: int | None = None) -> bytes:
    return json.dumps(doc, indent=indent, ensure_ascii=False).encode()


OLD = {"schemaVersion": 2, "id": "month-summary", "title": "Month Summary", "layout": {"columns": 12}}
"""The 0.3 seed of this fixture (format 2): version 1 of month-summary."""
SHIPPED = dash(version=2)
SHIPPED_TEXT = raw(SHIPPED, indent=2)


def pack() -> Pack:
    return build([("dashboard", "month-summary", raw(OLD))], [("dashboard", "month-summary", 2, SHIPPED_TEXT)])


@dataclass
class Folder:
    files: tuple[FolderFile, ...] = ()


def store(*files: FolderFile, cache: RecipeCache | None = None, the_pack: Pack | None = None) -> Store:
    return Store(the_pack or pack(), files, cache if cache is not None else RecipeCache(), None)


def f(name: str, doc: object, indent: int | None = None) -> FolderFile:
    return FolderFile(name, doc if isinstance(doc, bytes) else raw(doc, indent))


def one(s: Store, fid: str) -> store_module.Entry:
    (found,) = [e for e in s.entries() if e.id == fid and e.source is not None]
    return found


def test_the_fixtures_dashboard_has_no_issue() -> None:
    assert store().served("month-summary").reading.checked == Checked((), SHIPPED, 0, (0, 0, 0))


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
    assert entries[2].status == "errors"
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


# -- files the store cannot open ---------------------------------------------------------------------------------------


def test_files_without_a_readable_id_are_listed_by_name() -> None:
    s = store(
        f("broken.json", b'{"schemaVersion": 3,'),
        f("noid.json", {k: v for k, v in dash().items() if k != "id"}),
        f("bad-id.json", dash("Not An Id")),
        f("long.json", dash("a" * 129)),
        FolderFile("big.json", None, "too_large"),
        FolderFile("link.json", None, "not_a_file"),
        FolderFile("latin1.json", b'{"title": "\xe9"}'),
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
    broken = next(e for e in s.entries() if e.path == "broken.json")
    assert broken.counts == (1, 0, 0)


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


def test_the_checker_marks_a_costly_statement_unsettled(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.mirror.schema_only import Unchecked

    def answers(statements: list[Any], _children: Any) -> list[Any]:
        return [Unchecked("too_costly") for _ in statements]

    monkeypatch.setattr("app.recipes.usecases.stage6.prepare_apart", answers)
    assert not check_module.check_text(json.dumps(month())).settled

    def reads_step(statements: list[Any], _children: Any) -> list[Any]:
        return [Unchecked("reads_step") for _ in statements]

    monkeypatch.setattr("app.recipes.usecases.stage6.prepare_apart", reads_step)
    assert check_module.check_text(json.dumps(month())).settled  # SQL over a step: the same answer at any load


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
    cache = RecipeCache()
    files = tuple(f(f"d{i}.json", dash(f"d{i}", f"D{i}")) for i in range(150))
    store(*files, cache=cache).entries()
    assert len(cache) == cache.max_entries
    assert cache.weight <= cache.max_bytes
