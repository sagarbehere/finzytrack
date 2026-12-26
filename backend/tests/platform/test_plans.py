"""The `PlanStore` and the preview hash (`app.platform.plans`; S0117; ARCHITECTURE.md §2.5's state table, §4.2,
§9.2 steps 3-4; ADR-0008, ADR-0063; INV-10, INV-11). Written from the owner's ownership rule of 2026-11-14 (the S0117
brief): a plan is held in the app's store, never sent back by the client, and holds texts and hashes, never entries;
it is bound to its workspace and to the ledger state it was made on; it expires (TTL), is used once, and a switch
drops it. The store is bounded by a count and (S0120) the bytes of its texts as well as the TTL (INV-10).
"""

from __future__ import annotations

import dataclasses
import threading
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from app.platform.plans import (
    LARGE_FILE_BYTES,
    PlanId,
    PlannedFile,
    PlanPolicy,
    PlanStore,
    WritePlan,
    is_large,
    new_plan,
    preview_hash,
    text_bytes,
)

T0 = datetime(2026, 11, 14, 10, 0, tzinfo=UTC)
FILE = PlannedFile(path="/L/main.bean", pre="a" * 64, post="b" * 64, text="2026-01-01 open Assets:Cash\n")


class MovingClock:
    """A clock a test moves (EP-28: no real waits)."""

    def __init__(self, at: datetime = T0) -> None:
        self.at = at

    def now(self) -> datetime:
        return self.at


def plan(n: int = 1, workspace: str = "ws-1", at: datetime = T0, **kw: object) -> WritePlan:
    fields: dict[str, object] = {
        "plan_id": PlanId(f"p{n}"),
        "workspace": workspace,
        "root": "/L/main.bean",
        "mutator": "test.edits",
        "generation": 3,
        "fingerprint": '{"v":2}',
        "files": (FILE,),
        "new_error_keys": (),
        "made_at": at,
    }
    fields.update(kw)
    return new_plan(**fields)  # pyright: ignore[reportArgumentType] (a test's fields)


def store(clock: MovingClock | None = None, **policy: object) -> PlanStore:
    return PlanStore(clock or MovingClock(), PlanPolicy(**policy))  # pyright: ignore[reportArgumentType]


# -- the preview hash -------------------------------------------------------------------------------------------------


def test_the_preview_hash_is_the_plans_own_and_stable() -> None:
    a, b = plan(1), plan(2)
    assert a.preview_hash == b.preview_hash  # the id is not part of what the user saw
    assert len(a.preview_hash) == 64
    assert a.preview_hash == preview_hash(
        a.workspace, a.root, a.mutator, a.generation, a.fingerprint, a.files, a.new_error_keys
    )


@pytest.mark.parametrize(
    "change",
    [
        pytest.param({"workspace": "ws-2"}, id="workspace"),
        pytest.param({"root": "/L/other.bean"}, id="root"),
        pytest.param({"mutator": "account.create"}, id="mutator"),
        pytest.param({"generation": 4}, id="generation"),
        pytest.param({"fingerprint": '{"v":3}'}, id="fingerprint"),
        pytest.param({"files": (dataclasses.replace(FILE, path="/L/b.bean"),)}, id="a file's path"),
        pytest.param({"files": (dataclasses.replace(FILE, pre="c" * 64),)}, id="a file's pre hash"),
        pytest.param({"files": (dataclasses.replace(FILE, post="c" * 64),)}, id="a file's post hash"),
        pytest.param({"files": (FILE, FILE)}, id="a file twice"),
        pytest.param({"new_error_keys": ("k1",)}, id="an error key"),
    ],
)
def test_the_preview_hash_changes_with_everything_the_user_saw(change: dict[str, object]) -> None:
    assert plan(**change).preview_hash != plan().preview_hash  # pyright: ignore[reportArgumentType] (a test's fields)


def test_the_preview_hash_covers_the_text_through_its_post_hash_only() -> None:
    """The text is what the save writes; the plan's `post` is its SHA-256, which the confirm checks against the text
    (`app.workspaces.writes.plan_problems`), so the hash need not read the text twice."""
    assert plan(files=(dataclasses.replace(FILE, text="x\n"),)).preview_hash == plan().preview_hash


# -- the store --------------------------------------------------------------------------------------------------------


def test_a_plan_is_found_in_its_workspace_and_nowhere_else() -> None:
    s = store()
    p = plan()
    s.add(p)
    assert s.find("ws-1", "p1") is p
    assert s.find("ws-2", "p1") is None
    assert s.find("ws-1", "p2") is None


def test_a_plan_is_taken_once() -> None:
    s = store()
    s.add(plan())
    assert s.take("ws-1", "p1") is not None
    assert s.take("ws-1", "p1") is None
    assert s.find("ws-1", "p1") is None


def test_a_plan_of_another_workspace_is_never_taken() -> None:
    s = store()
    s.add(plan())
    assert s.take("ws-2", "p1") is None
    assert s.find("ws-1", "p1") is not None  # and the other workspace's attempt did not use it up


def test_a_plan_expires_after_its_ttl() -> None:
    clock = MovingClock()
    s = store(clock, ttl_seconds=15 * 60)
    s.add(plan())
    clock.at = T0 + timedelta(minutes=15) - timedelta(microseconds=1)
    assert s.find("ws-1", "p1") is not None
    clock.at = T0 + timedelta(minutes=15)
    assert s.find("ws-1", "p1") is None
    assert s.take("ws-1", "p1") is None
    assert len(s) == 0  # an expired plan is let go, not kept until the count pushes it out


def test_an_expired_plan_is_not_taken_even_when_it_was_found_before() -> None:
    clock = MovingClock()
    s = store(clock, ttl_seconds=60)
    s.add(plan())
    assert s.find("ws-1", "p1") is not None
    clock.at = T0 + timedelta(minutes=2)
    assert s.take("ws-1", "p1") is None


def test_the_store_keeps_at_most_max_plans_and_lets_the_oldest_go() -> None:
    s = store(max_plans=2)
    for n in (1, 2, 3):
        s.add(plan(n))
    assert len(s) == 2
    assert s.find("ws-1", "p1") is None
    assert s.find("ws-1", "p2") is not None
    assert s.find("ws-1", "p3") is not None


def test_opening_a_workspace_drops_every_plan_of_another() -> None:
    """ADR-0063 decision 1 step 3: a switch discards the closed workspace's unconfirmed previews."""
    s = store()
    s.add(plan(1, "ws-1"))
    s.add(plan(2, "ws-2"))
    s.workspace_opened("ws-2")
    assert s.find("ws-1", "p1") is None
    assert s.find("ws-2", "p2") is not None


def test_closing_the_workspace_drops_every_plan() -> None:
    s = store()
    s.add(plan(1, "ws-1"))
    s.workspace_closed()
    assert s.find("ws-1", "p1") is None
    assert len(s) == 0


def test_a_plan_id_used_twice_is_refused() -> None:
    s = store()
    s.add(plan())
    with pytest.raises(ValueError, match="p1"):
        s.add(plan())


def test_two_threads_taking_one_plan_get_it_once() -> None:
    s = store()
    s.add(plan())
    got: list[WritePlan | None] = []
    start = threading.Barrier(8)

    def take() -> None:
        start.wait()
        got.append(s.take("ws-1", "p1"))

    threads = [threading.Thread(target=take) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sum(g is not None for g in got) == 1


@pytest.mark.parametrize(
    "policy",
    [
        pytest.param({"ttl_seconds": 0}, id="no time"),
        pytest.param({"ttl_seconds": -1}, id="negative time"),
        pytest.param({"max_plans": 0}, id="no plan"),
        pytest.param({"max_text_bytes": 0}, id="no bytes"),
    ],
)
def test_a_policy_with_no_room_is_refused(policy: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="plan"):
        PlanPolicy(**policy)  # pyright: ignore[reportArgumentType]


def test_a_plan_holds_texts_and_hashes_never_entries() -> None:
    """INV-10 (ARCHITECTURE §2.5: "each plan holds texts and hashes, never entries"): every field of a plan and of its
    files is a string, an int, an instant or a tuple of those. Since S0238 a plan also holds its `Binding` (what the
    propose showed) and each file its splices: plain records of the protocol's texts and numbers, never a loaded
    ledger's entries (`test_a_plans_binding_holds_only_texts_numbers_and_their_records`)."""
    for f in dataclasses.fields(WritePlan):
        assert f.type in {
            "PlanId",
            "PreviewHash",
            "str",
            "int",
            "datetime",
            "tuple[PlannedFile, ...]",
            "tuple[str, ...]",
            "Binding",
            "tuple[PreviewError, ...]",
            "tuple[tuple[str, AccountKind], ...]",
        }
    # S0256: the new errors' texts and the accounts' kinds, kept for the trail's record: records of the protocol's
    # texts and numbers (an error's balance is three texts), never a loaded ledger's entries
    from app.platform.engine import PreviewBalance, PreviewError

    assert {f.type for f in dataclasses.fields(PreviewError)} <= {
        "str",
        "str | None",
        "int | None",
        "PreviewBalance | None",
        "bool",  # S2000: Finzytrack's advice, not a Beancount error
    }
    assert {f.type for f in dataclasses.fields(PreviewBalance)} <= {"str", "str | None"}
    for f in dataclasses.fields(PlannedFile):
        assert f.type in {"str", "tuple[PreviewSplice, ...]"}


def test_a_plans_binding_holds_only_texts_numbers_and_their_records() -> None:
    from app.platform.callers import Caller
    from app.platform.engine import PreviewDelta, PreviewEntry, PreviewOld, PreviewPosting, PreviewSplice
    from app.platform.plans import Binding, BrokenBalance, SourceFile, UndoneFacts

    plain = {"str", "int", "str | None", "tuple[str, ...]", "tuple[str, ...] | None", "tuple[tuple[str, int], ...]"}
    records = (
        Binding,
        Caller,
        SourceFile,
        PreviewDelta,
        PreviewEntry,
        PreviewOld,
        PreviewPosting,
        PreviewSplice,
        BrokenBalance,
        UndoneFacts,
    )
    for record in records:
        for f in dataclasses.fields(record):
            assert f.type in plain | {
                "Caller",
                "CallerKind",
                "tuple[PreviewDelta, ...]",
                "tuple[PreviewEntry, ...] | None",
                "tuple[SourceFile, ...]",
                "tuple[PreviewPosting, ...]",
                "tuple[PreviewPosting, ...] | None",
                "tuple[BrokenBalance, ...] | None",
                "UndoneFacts | None",  # S0267: the change an undo undoes
                "datetime",  # S0267: when that change was saved (an instant, bound as its ISO text)
                "PreviewChange",  # S0268: a literal, "added" | "changed" | "removed"
                "PreviewOld | None",
            }, (record.__name__, f.name, f.type)


# -- S0117 round 1 -----------------------------------------------------------------------------------------------------


def test_a_taken_plan_is_remembered_as_used_in_its_workspace_only() -> None:
    """Red team RT-F2: a second confirm of a confirmed plan is told so."""
    s = store()
    s.add(plan())
    assert not s.used("ws-1", "p1")
    assert s.take("ws-1", "p1") is not None
    assert s.used("ws-1", "p1")
    assert not s.used("ws-2", "p1")
    assert not s.used("ws-1", "p2")


def test_a_plan_found_or_dropped_is_not_used() -> None:
    s = store()
    s.add(plan())
    assert s.find("ws-1", "p1") is not None
    s.workspace_closed()
    assert not s.used("ws-1", "p1")


def test_used_ids_survive_a_switch_and_are_bounded() -> None:
    s = store(max_used=2)
    for n in (1, 2, 3):
        s.add(plan(n))
        assert s.take("ws-1", f"p{n}") is not None
    s.workspace_closed()
    s.workspace_opened("ws-2")
    assert [s.used("ws-1", f"p{n}") for n in (1, 2, 3)] == [False, True, True]


def test_a_clock_set_back_before_the_plan_was_made_expires_it() -> None:
    """Red team RT-F5, verifier V1: a negative age never lengthens a plan's life."""
    clock = MovingClock()
    s = store(clock)
    s.add(plan())
    clock.at = T0 - timedelta(microseconds=1)
    assert s.find("ws-1", "p1") is None
    assert len(s) == 0


def test_a_policy_that_remembers_no_used_id_is_refused() -> None:
    with pytest.raises(ValueError, match="plan"):
        PlanPolicy(max_used=0)


# -- S0117 round 3 (verifier V-R3-5) --------------------------------------------------------------------------------


def test_the_fate_of_a_plan_tells_used_let_go_and_never_known_apart() -> None:
    clock = MovingClock()
    s = store(clock, max_plans=2)
    for n in (1, 2, 3):  # p1 pushed out by p3
        s.add(plan(n))
    assert s.take("ws-1", "p2") is not None
    s.add(plan(4, "ws-2"))
    assert s.fate("ws-1", "p1") == "gone"  # pushed out by newer previews
    assert s.fate("ws-1", "p2") == "used"
    assert s.fate("ws-1", "p4") == "gone"  # held for another workspace
    assert s.fate("ws-2", "p2") == "gone"  # used in another workspace: not saved in this one
    assert s.fate("ws-1", "p9") == "unknown"
    clock.at = T0 + timedelta(hours=1)
    assert s.find("ws-1", "p3") is None
    assert s.fate("ws-1", "p3") == "gone"  # expired
    s.add(plan(5))
    s.workspace_closed()
    assert s.fate("ws-1", "p5") == "gone"  # dropped by a switch


def test_the_memory_of_plans_let_go_is_bounded() -> None:
    s = store(max_plans=1, max_used=2)
    for n in (1, 2, 3, 4):
        s.add(plan(n))
    assert [s.fate("ws-1", f"p{n}") for n in (1, 2, 3)] == ["unknown", "gone", "gone"]


# -- S0120: the byte budget (INV-10; ADR-0008 amendment of 2026-11-15) -------------------------------------------------


def sized(n: int, size: int, workspace: str = "ws-1") -> WritePlan:
    """A plan whose one file's new text is `size` bytes of UTF-8."""
    text = "x" * size
    return plan(n, workspace, files=(dataclasses.replace(FILE, path=f"/L/{n}.bean", text=text),))


def test_the_default_budget_is_128_mb_over_the_plans_texts() -> None:
    """S0120: the store's bound was `max_plans` x the line limit (4 x 16 MiB); with a 256 MiB guard that would be
    about 1 GB, so the texts have their own budget."""
    assert PlanPolicy().max_text_bytes == 128_000_000


def test_a_plan_s_bytes_are_its_texts_in_utf_8_over_all_its_files() -> None:
    two = plan(1, files=(dataclasses.replace(FILE, text="é" * 10), dataclasses.replace(FILE, path="/L/b", text="ab")))
    assert text_bytes(two) == 22  # 10 characters of two bytes each, and two of one


def test_the_store_lets_the_oldest_go_until_the_texts_fit_the_budget() -> None:
    """Must not pass: a store over its byte budget while it holds more than the newest plan."""
    s = store(max_text_bytes=100)
    s.add(sized(1, 40))
    s.add(sized(2, 40))
    assert len(s) == 2  # 80 bytes: both fit
    s.add(sized(3, 40))  # 120: the oldest goes
    assert [s.find("ws-1", f"p{n}") is not None for n in (1, 2, 3)] == [False, True, True]
    assert s.fate("ws-1", "p1") == "gone"
    s.add(sized(4, 100))  # 180, then 140: both older ones go, the newest alone fits exactly
    assert [s.find("ws-1", f"p{n}") is not None for n in (2, 3, 4)] == [False, False, True]


def test_one_byte_over_the_budget_lets_the_oldest_go() -> None:
    """The boundary (mutant `s-budget-off-by-one`): exactly at the budget both stay; one byte over, the oldest goes."""
    s = store(max_text_bytes=100)
    s.add(sized(1, 40))
    s.add(sized(2, 60))
    assert len(s) == 2
    s = store(max_text_bytes=100)
    s.add(sized(1, 40))
    s.add(sized(2, 61))
    assert [s.find("ws-1", f"p{n}") is not None for n in (1, 2)] == [False, True]


def test_the_newest_plan_is_always_kept_even_alone_over_the_budget() -> None:
    """S0120: a file of any size can be previewed and confirmed; the plan let go for it answers `PLAN_EXPIRED`."""
    s = store(max_text_bytes=100)
    s.add(sized(1, 40))
    s.add(sized(2, 101))
    assert s.find("ws-1", "p1") is None
    kept = s.find("ws-1", "p2")
    assert kept is not None
    assert s.take("ws-1", "p2") is kept
    s.add(sized(3, 250))
    s.add(sized(4, 10))  # a newer plan: the large one goes
    assert s.find("ws-1", "p3") is None
    assert s.fate("ws-1", "p3") == "gone"
    assert s.find("ws-1", "p4") is not None


def test_the_budget_counts_bytes_not_characters() -> None:
    s = store(max_text_bytes=100)
    s.add(plan(1, files=(dataclasses.replace(FILE, text="é" * 30),)))  # 60 bytes
    s.add(plan(2, files=(dataclasses.replace(FILE, path="/L/b", text="é" * 30),)))  # 120 in all
    assert s.find("ws-1", "p1") is None
    assert s.find("ws-1", "p2") is not None


def test_a_taken_or_let_go_plan_frees_its_bytes() -> None:
    s = store(max_text_bytes=100)
    s.add(sized(1, 60))
    assert s.take("ws-1", "p1") is not None
    s.add(sized(2, 60))
    s.add(sized(3, 40))  # 100: fits, p1's bytes are not counted any more
    assert len(s) == 2
    s.workspace_closed()
    s.add(sized(4, 100))
    assert len(s) == 1


# -- S0120: the large-file tip's threshold -----------------------------------------------------------------------------


def test_the_large_file_threshold_is_15_mb() -> None:
    assert LARGE_FILE_BYTES == 15_000_000


@pytest.mark.parametrize(
    ("pre_size", "text", "large"),
    [
        pytest.param(15_000_000, "x" * 15_000_000, False, id="both at the threshold"),
        pytest.param(15_000_001, "x", True, id="the bytes now over it"),
        pytest.param(10, "x" * 15_000_001, True, id="the candidate over it"),
        pytest.param(10, "é" * 7_500_001, True, id="the candidate over it in bytes, not in characters"),
        pytest.param(0, "", False, id="empty"),
    ],
)
def test_a_file_is_large_when_its_bytes_now_or_its_new_text_pass_15_mb(pre_size: int, text: str, large: bool) -> None:
    """S0120 (ADR-0008 amendment of 2026-11-15): larger than 15 MB (15,000,000 bytes), its bytes now or the
    candidate's in UTF-8; at the threshold it is not large."""
    assert is_large(pre_size, text) is large


# -- S0238: the binding, the quotas per caller class, the claim ------------------------------------------------------

from app.platform.callers import Caller  # noqa: E402
from app.platform.engine import PreviewDelta, PreviewEntry, PreviewOld, PreviewPosting, PreviewSplice  # noqa: E402
from app.platform.plans import Binding, BrokenBalance, SourceFile, UndoneFacts  # noqa: E402

SPLICE = PreviewSplice(5, 5, "", "x\n", 5)
ENTRY = PreviewEntry(
    "k" * 64,
    "c" * 64,
    "2026-12-03",
    "*",
    "Bistro",
    "Dinner",
    (),
    (),
    (PreviewPosting("E:F", "1", "USD"),),
    "added",
    None,
)
CHANGED = dataclasses.replace(ENTRY, change="changed", old=PreviewOld(("payee",), payee="Cafe Old"))
BROKE = BrokenBalance("b" * 64, "A:C", "2026-11-30", "EUR", "4210.00", "4150.00", "-60.00")
BOUND = Binding(
    op="transactions.add@1",
    proposer=Caller("agent", "Claude", "c1"),
    reason="lunch",
    summary="Add 1 transaction.",
    net_effect=(PreviewDelta("E:F", "USD", "1"),),
    entries=(ENTRY,),
    source_files=(SourceFile("/S/a.csv", "f" * 64),),
    breaks_reconciled=(BROKE,),
)


def bound(n: int = 1, workspace: str = "ws-1", **over: Any) -> WritePlan:
    return plan(n, workspace, binding=dataclasses.replace(BOUND, **over))


@pytest.mark.parametrize(
    "over",
    [
        pytest.param({"op": "transactions.add@2"}, id="the operation"),
        pytest.param({"proposer": Caller("window")}, id="the proposer's kind"),
        pytest.param({"proposer": Caller("agent", "Other", "c1")}, id="the proposer's client"),
        pytest.param({"proposer": Caller("agent", "Claude", "c2")}, id="the proposer's conversation"),
        pytest.param({"proposer": Caller("agent", "Claude", "c1", "AbCdEfGh-_1")}, id="the proposer's key (S1006)"),
        pytest.param({"reason": "dinner"}, id="the reason"),
        pytest.param({"reason": None}, id="no reason"),
        pytest.param({"reason": ""}, id="an empty reason"),
        pytest.param({"summary": "Add 2 transactions."}, id="the summary"),
        pytest.param({"net_effect": (PreviewDelta("E:F", "USD", "2"),)}, id="the net effect"),
        pytest.param({"net_effect": ()}, id="no net effect"),
        pytest.param({"entries": None}, id="entries absent"),
        pytest.param({"entries": ()}, id="no entries"),
        pytest.param({"entries": (dataclasses.replace(ENTRY, payee="Other"),)}, id="an entry's payee"),
        pytest.param({"entries": (dataclasses.replace(ENTRY, content_hash=None),)}, id="an entry's content hash"),
        # S0238 round 1 (V3, F3): every field of an entry
        pytest.param({"entries": (dataclasses.replace(ENTRY, key_digest="e" * 64),)}, id="an entry's key digest"),
        pytest.param({"entries": (dataclasses.replace(ENTRY, date="2026-12-04"),)}, id="an entry's date"),
        pytest.param({"entries": (dataclasses.replace(ENTRY, flag="!"),)}, id="an entry's flag"),
        pytest.param({"entries": (dataclasses.replace(ENTRY, narration="Lunch"),)}, id="an entry's narration"),
        pytest.param({"entries": (dataclasses.replace(ENTRY, tags=("trip",)),)}, id="an entry's tags"),
        pytest.param({"entries": (dataclasses.replace(ENTRY, links=("bill-7",)),)}, id="an entry's links"),
        pytest.param(
            {"entries": (dataclasses.replace(ENTRY, postings=(PreviewPosting("E:F", "2", "USD"),)),)},
            id="an entry's posting amount",
        ),
        pytest.param(
            {"entries": (dataclasses.replace(ENTRY, postings=(PreviewPosting("E:G", "1", "USD"),)),)},
            id="an entry's posting account",
        ),
        pytest.param(
            {"entries": (dataclasses.replace(ENTRY, postings=(PreviewPosting("E:F", "1", "EUR"),)),)},
            id="an entry's posting commodity",
        ),
        # S0268 (protocol v6): what the plan does to an entry, and a changed entry's values before
        pytest.param({"entries": (dataclasses.replace(ENTRY, change="removed"),)}, id="an entry's change"),
        pytest.param({"entries": (CHANGED,)}, id="a changed entry"),
        pytest.param({"source_files": ()}, id="no source file"),
        pytest.param({"source_files": (SourceFile("/S/a.csv", "e" * 64),)}, id="a source file's hash"),
        # S0239: the reconciled balances it breaks, None ("not checked") apart from none, and each field of a row
        pytest.param({"breaks_reconciled": None}, id="not checked"),
        pytest.param({"breaks_reconciled": ()}, id="breaks none"),
        *(
            pytest.param({"breaks_reconciled": (dataclasses.replace(BROKE, **{f: v}),)}, id=f"a break's {f}")
            for f, v in (
                ("key", "c" * 64),
                ("account", "A:D"),
                ("date", "2026-12-01"),
                ("commodity", "USD"),
                ("expected", "4210.0"),
                ("actual", "4150.01"),
                ("off_by", "-59.99"),
            )
        ),
        # S1013: the review reasons the server set, each kind and count
        pytest.param({"review_reasons": (("drops_import_key", 1),)}, id="a review reason"),
        pytest.param({"review_reasons": (("drops_import_key", 2),)}, id="a review reason's count"),
    ],
)
def test_the_preview_hash_binds_everything_the_propose_showed(over: dict[str, Any]) -> None:
    """Shared-layer §2.4 item 2; ADR-0033: what was seen is what is bound, the reason included."""
    assert bound(**over).preview_hash != bound().preview_hash
    assert bound(2).preview_hash == bound().preview_hash  # must pass: the id is not part of it


UNDONE_BY = Caller("agent", "Tallyfox", None, "AbCdEfGh-_1")


@pytest.mark.parametrize("party", ["proposer", "applier"])
def test_the_preview_hash_binds_the_undone_changes_parties_by_key(party: str) -> None:
    """S1006 verifier V1-F3: an undo's plan shows who proposed and applied the change it undoes; two such parties that
    differ only by key are bound apart (the key is who the app is)."""
    undone = UndoneFacts("c-1", datetime(2026, 12, 8, tzinfo=UTC), UNDONE_BY, UNDONE_BY, "Add 1 transaction.")
    other = dataclasses.replace(undone, **{party: dataclasses.replace(UNDONE_BY, key="ZyXwVuTs012")})
    assert bound(undoing=other).preview_hash != bound(undoing=undone).preview_hash


@pytest.mark.parametrize(
    "old",
    [
        pytest.param(PreviewOld(("payee", "narration"), payee="Cafe Old", narration="Lunch"), id="the fields named"),
        pytest.param(PreviewOld(("payee",), payee="Cafe"), id="the payee"),
        pytest.param(PreviewOld(("payee",), payee=None), id="a payee that was none"),
        pytest.param(PreviewOld(("date",), date="2026-12-01"), id="the date"),
        pytest.param(PreviewOld(("flag",), flag="!"), id="the flag"),
        pytest.param(PreviewOld(("narration",), narration="Brunch"), id="the narration"),
        pytest.param(PreviewOld(("tags",), tags=("x",)), id="the tags"),
        pytest.param(PreviewOld(("links",), links=("y",)), id="the links"),
        pytest.param(PreviewOld(("postings",), postings=(PreviewPosting("E:G", "1", "USD"),)), id="the postings"),
    ],
)
def test_the_preview_hash_binds_a_changed_entrys_values_before(old: PreviewOld) -> None:
    """Protocol v6 (S0268): two changed entries that differ only in what they held before are bound apart (the
    self-mutation `hash-no-old` survived the comparison with an added entry)."""
    assert (
        bound(entries=(dataclasses.replace(CHANGED, old=old),)).preview_hash != bound(entries=(CHANGED,)).preview_hash
    )


def test_a_plan_not_checked_and_one_that_breaks_none_are_bound_apart() -> None:
    """S0239 round 1 (verifier V2): None ("not checked") and () ("breaks none") are different bindings."""
    assert bound(breaks_reconciled=None).preview_hash != bound(breaks_reconciled=()).preview_hash


def test_the_preview_hash_binds_each_files_splices() -> None:
    with_splice = plan(files=(dataclasses.replace(FILE, splices=(SPLICE,)),))
    assert with_splice.preview_hash != plan().preview_hash
    moved = plan(files=(dataclasses.replace(FILE, splices=(dataclasses.replace(SPLICE, at=6),)),))
    assert moved.preview_hash != with_splice.preview_hash


def ai(n: int, workspace: str = "ws-1", **kw: Any) -> WritePlan:
    return plan(n, workspace, binding=Binding(proposer=Caller("agent")), **kw)


def test_an_agents_plans_never_let_a_window_plan_go() -> None:
    s = store(max_plans=4, ai_max_plans=4)
    window = plan(100)
    s.add(window)
    for n in range(1, 10):
        s.add(ai(n))
    assert s.find("ws-1", "p100") is window
    assert [s.find("ws-1", f"p{n}") is not None for n in range(1, 10)] == [False] * 5 + [True] * 4


def test_the_windows_plans_never_let_an_agents_plan_go() -> None:
    s = store(max_plans=2, ai_max_plans=2)
    s.add(ai(100))
    for n in range(1, 6):
        s.add(plan(n))
    assert s.find("ws-1", "p100") is not None
    assert [s.find("ws-1", f"p{n}") is not None for n in range(1, 6)] == [False, False, False, True, True]


def test_the_assistant_counts_with_the_agents() -> None:
    s = store(ai_max_plans=1)
    s.add(ai(1))
    s.add(plan(2, binding=Binding(proposer=Caller("assistant"))))
    assert s.find("ws-1", "p1") is None
    assert s.find("ws-1", "p2") is not None


def test_each_class_has_its_own_byte_budget_and_keeps_its_newest() -> None:
    s = store(max_text_bytes=100, ai_max_text_bytes=50)
    s.add(sized(1, 90))
    s.add(plan(2, files=(dataclasses.replace(FILE, path="/L/2.bean", text="y" * 40),), binding=BOUND))
    s.add(plan(3, files=(dataclasses.replace(FILE, path="/L/3.bean", text="y" * 40),), binding=BOUND))
    assert s.find("ws-1", "p1") is not None  # the window's 90 bytes stay: the agent's 80 are over its own 50
    assert s.find("ws-1", "p2") is None
    assert s.find("ws-1", "p3") is not None
    s.add(plan(4, files=(dataclasses.replace(FILE, path="/L/4.bean", text="y" * 500),), binding=BOUND))
    assert s.find("ws-1", "p4") is not None  # the newest is kept, alone over the budget
    assert s.find("ws-1", "p3") is None
    assert s.find("ws-1", "p1") is not None


def test_the_default_ai_quota_is_four_plans_and_64_mb() -> None:
    assert PlanPolicy().limits("ai") == (4, 64_000_000)
    assert PlanPolicy().limits("window") == (4, 128_000_000)


@pytest.mark.parametrize("policy", [{"ai_max_plans": 0}, {"ai_max_text_bytes": 0}])
def test_an_ai_quota_with_no_room_is_refused(policy: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="room for one plan"):
        PlanPolicy(**policy)  # pyright: ignore[reportArgumentType]


def test_the_first_claim_wins_and_a_second_names_the_first() -> None:
    s = store()
    p = plan(1)
    s.add(p)
    assert s.claim("ws-1", "p1", "c-1") == "c-1"
    assert s.claim("ws-1", "p1", "c-2") == "c-1"
    assert s.change_of("ws-1", "p1") == ("c-1", p.preview_hash)
    assert s.claim("ws-2", "p1", "c-3") is None  # another workspace's
    assert s.claim("ws-1", "p9", "c-4") is None  # not held


def test_a_claimed_plan_is_taken_only_by_its_claims_change() -> None:
    s = store()
    p = plan(1)
    s.add(p)
    s.claim("ws-1", "p1", "c-1")
    assert s.take("ws-1", "p1") is None  # the confirm without a change
    assert s.take("ws-1", "p1", "c-2") is None
    assert s.take("ws-1", "p1", "c-1") is p
    assert s.change_of("ws-1", "p1") == ("c-1", p.preview_hash)
    assert s.change_of("ws-2", "p1") is None
    assert s.fate("ws-1", "p1") == "used"


def test_an_unclaimed_plan_is_not_taken_by_a_change() -> None:
    s = store()
    s.add(plan(1))
    assert s.take("ws-1", "p1", "c-1") is None
    assert s.take("ws-1", "p1") is not None
    assert s.change_of("ws-1", "p1") is None  # the confirm of S0117 names no change


def test_an_unclaim_frees_the_plan_for_a_new_apply() -> None:
    s = store()
    s.add(plan(1))
    s.claim("ws-1", "p1", "c-1")
    s.unclaim("ws-1", "p1", "c-other")  # another change's unclaim changes nothing
    assert s.claim("ws-1", "p1", "c-2") == "c-1"
    s.unclaim("ws-1", "p1", "c-1")
    assert s.change_of("ws-1", "p1") is None
    assert s.claim("ws-1", "p1", "c-2") == "c-2"


def test_a_claimed_plan_let_go_loses_its_claim() -> None:
    clock = MovingClock()
    s = store(clock)
    s.add(plan(1))
    s.claim("ws-1", "p1", "c-1")
    clock.at = T0 + timedelta(hours=1)
    assert s.change_of("ws-1", "p1") is None
    assert s.take("ws-1", "p1", "c-1") is None
    assert s.fate("ws-1", "p1") == "gone"


def test_a_taken_change_is_remembered_across_a_switch_and_bounded() -> None:
    s = store(max_used=2)
    for n in (1, 2, 3):
        s.add(plan(n))
        s.claim("ws-1", f"p{n}", f"c-{n}")
        assert s.take("ws-1", f"p{n}", f"c-{n}") is not None
    s.workspace_opened("ws-2")
    assert s.change_of("ws-1", "p1") is None
    assert s.change_of("ws-1", "p3") is not None


def test_a_plan_an_apply_has_claimed_is_never_let_go_for_room() -> None:
    """S0238 round 1 (SF3): the window applies an agent's plan (claimed, its save job queued), then an agent proposes
    more: the claimed plan stays, and the oldest unclaimed one goes instead."""
    s = store()
    agent = Binding(proposer=Caller("agent", "a", None))
    s.add(plan(1, binding=agent))
    assert s.claim("ws-1", "p1", "change-1") == "change-1"
    for n in range(2, 7):
        s.add(plan(n, binding=agent))
    assert s.take("ws-1", "p1", "change-1") is not None
    assert [s.find("ws-1", f"p{n}") is not None for n in range(2, 7)] == [False, False, True, True, True]


def test_claimed_plans_over_the_byte_budget_stay_and_the_newest_is_kept() -> None:
    s = store(max_text_bytes=100)
    s.add(sized(1, 90))
    s.claim("ws-1", "p1", "c-1")
    s.add(sized(2, 90))
    assert s.find("ws-1", "p1") is not None
    assert s.find("ws-1", "p2") is not None  # the newest is always kept; only claimed plans are older


@pytest.mark.parametrize(
    ("a", "b"),
    [
        (
            PreviewOld(("postings",), postings=(PreviewPosting("E:G", "1", "USD"),)),
            PreviewOld(("postings",), postings=(PreviewPosting("E:H", "1", "USD"),)),
        ),
        (PreviewOld(("date",), date="2026-12-01"), PreviewOld(("date",), date="2026-12-02")),
        (PreviewOld(("tags",), tags=("x",)), PreviewOld(("tags",), tags=("y",))),
        (PreviewOld(("links",), links=("x",)), PreviewOld(("links",), links=("y",))),
        (PreviewOld(("flag",), flag="!"), PreviewOld(("flag",), flag="?")),
        (PreviewOld(("narration",), narration="a"), PreviewOld(("narration",), narration="b")),
        (PreviewOld(("payee",), payee="a"), PreviewOld(("payee",), payee="b")),
    ],
    ids=["postings", "date", "tags", "links", "flag", "narration", "payee"],
)
def test_the_same_fields_named_with_other_values_before_bind_apart(a: PreviewOld, b: PreviewOld) -> None:
    """Round 1, F3 (the verifier's; kills B6, `old.postings` left out of the binding; passes on the hand-off head):
    INV-13 binds each value before, not only which fields changed."""
    assert (
        bound(entries=(dataclasses.replace(CHANGED, old=a),)).preview_hash
        != bound(entries=(dataclasses.replace(CHANGED, old=b),)).preview_hash
    )


# -- S0286 (BL-0476): the proposer of a plan id, held or used ---------------------------------------------------------


def test_the_store_tells_a_plans_proposer_while_held_claimed_and_after_it_is_taken() -> None:
    """`changes.apply` refuses an AI caller that did not propose the plan before the repeat answer (D4), so the store
    tells the proposer of a held plan, a claimed one and a taken one (across a switch, as `used` is kept); none for
    another workspace's plan, one let go unconfirmed, or an id it never had. Must not pass: a taken plan with no
    proposer (an agent then told the window's change by the repeat)."""
    s = store()
    agent = Caller("agent", "Claude", "c1")
    s.add(bound(1))
    s.add(plan(2))
    assert s.proposer_of("ws-1", "p1") == agent
    assert s.proposer_of("ws-1", "p2") == Caller("window")
    assert s.proposer_of("ws-2", "p1") is None
    assert s.claim("ws-1", "p1", "c-1") == "c-1"
    assert s.proposer_of("ws-1", "p1") == agent
    assert s.take("ws-1", "p1", "c-1") is not None
    assert s.proposer_of("ws-1", "p1") == agent
    assert s.proposer_of("ws-2", "p1") is None
    s.workspace_closed()  # p2 let go unconfirmed
    s.workspace_opened("ws-1")
    assert s.proposer_of("ws-1", "p1") == agent
    assert s.proposer_of("ws-1", "p2") is None
    assert s.proposer_of("ws-1", "p-never") is None


# -- S0317 (security red team RT-4): "Allow AI agents" turned off drops the agents' plans ------------------------------


def test_s0317_turning_agents_off_lets_go_every_agents_plan_no_apply_has_claimed() -> None:
    """Turned on again, a plan made before is never applied (its fate is `gone`: `PLAN_EXPIRED`); a claimed plan's save
    is already queued and goes on; the window's and the assistant's plans stay (the assistant's switch is its own,
    ADR-0021). Must not pass: an agent's unclaimed plan still held after the switch-off."""
    s = store()
    s.add(bound(1))  # an agent's
    s.add(bound(2))  # an agent's, claimed below
    s.add(plan(3))  # the window's
    s.add(bound(4, proposer=Caller("assistant", None, "c9")))
    assert s.claim("ws-1", "p2", "c-2") == "c-2"
    s.drop_agent_plans()
    assert s.find("ws-1", "p1") is None
    assert s.fate("ws-1", "p1") == "gone"
    assert s.find("ws-1", "p2") is not None
    assert s.find("ws-1", "p3") is not None
    assert s.find("ws-1", "p4") is not None


# -- a draft's plan given up (S1013) -----------------------------------------------------------------------------------


def test_a_held_unclaimed_plan_is_released_and_never_taken_after() -> None:
    plans = store()
    plans.add(plan(1))
    assert plans.release("ws-1", "p1") == "released"
    assert plans.take("ws-1", "p1") is None
    assert plans.fate("ws-1", "p1") == "gone"
    assert plans.release("ws-1", "p1") == "gone"  # round 2: let go unconfirmed in this run, never saved


def test_a_claimed_plan_is_not_released_and_its_apply_still_takes_it() -> None:
    plans = store()
    plans.add(plan(1))
    assert plans.claim("ws-1", "p1", "c-1") == "c-1"
    assert plans.release("ws-1", "p1") == "claimed"
    assert plans.take("ws-1", "p1", "c-1") is not None
    assert plans.release("ws-1", "p1") == "taken"


def test_another_workspaces_plan_and_an_id_never_known_are_unknown_and_kept() -> None:
    plans = store()
    plans.add(plan(1, workspace="ws-2"))
    assert plans.release("ws-1", "p1") == "unknown"
    assert plans.find("ws-2", "p1") is not None
    assert plans.release("ws-1", "p9") == "unknown"


def test_a_plan_let_go_unconfirmed_is_gone_until_the_store_forgets_it() -> None:
    """S1013 round 2 (owner's policy A): `gone` only while the store remembers it let go; then `unknown`."""
    plans = store(max_used=1)
    plans.add(plan(1))
    plans.workspace_closed()
    assert plans.release("ws-1", "p1") == "gone"
    plans.add(plan(2))
    plans.workspace_closed()
    assert plans.release("ws-1", "p1") == "unknown"
    assert plans.release("ws-2", "p2") == "unknown"  # another workspace's
