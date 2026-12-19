"""Write plans and the `PlanStore` (S0117; ARCHITECTURE.md §2.5's state table, §4.2, §9.2 steps 3-4; ADR-0008,
ADR-0033, ADR-0063; INV-10, INV-11; BL-0106).

A **write plan** is what the engine's `preview` prepared and the user may confirm: the files it writes (each path, the
SHA-256 of its bytes when the preview read them, the SHA-256 of its new text, and that text), the plan's fingerprint
(the ledger set the preview's load read, with each written file at its pre bytes: the save's gate checks the disk
still holds it, engine-jobs §6.1 step 4), the mirror generation it was made on, the mutator that made it, and the keys
of the new errors the preview listed (ADR-0067). It holds texts and hashes, never entries (INV-10).

The **preview hash** is the SHA-256 of everything the user was shown about the plan, in one canonical encoding: the
workspace, the root, the mutator, the generation, the fingerprint, each file's path and both hashes in order, and the
new error keys in order. The text is covered by its `post` hash (the confirm checks the text against it). The plan id
is not in it. The client sends it back with the confirm, which must name this hash (owner's rule 3, S0117).

The **store** holds the plans of this user container (the owner's rule 1: a confirm writes only a plan this app's
preview prepared, held here, never sent back by the client). Bounded (INV-10, `PlanPolicy`): a plan lives at most
`ttl_seconds` after it was made (by the injected `Clock`), at most `max_plans` are kept, and their texts hold at most
`max_text_bytes` of UTF-8 together, the oldest let go first; **the newest plan is always kept**, even alone over the
byte budget, so a file of any size can be previewed and confirmed (S0120, ADR-0008 amendment of 2026-11-15). So the
store holds at most `max_text_bytes` plus one plan's texts, and one plan's texts fit one engine answer (the protocol's
256 MiB guard, `engine_protocol.MAX_LINE_BYTES`).
A plan is found only in its own workspace; `take` removes it, so it is used once; a switch drops plans (ADR-0063
decision 1 step 3): `workspace_opened(ws)` drops every other workspace's, `workspace_closed()` drops them all (the
switch calls them, BL-0154). Every method takes one lock, so two confirms of one plan take it once. The ids of taken
plans are remembered (`used`, at most `max_used`, kept across a switch), so a second confirm of a confirmed plan is
told so (S0117 round 1, red team RT-F2).

Limits (S0117 round 1): a plan whose confirm waits in the queue can be let go by newer previews (`max_plans`, or since
S0120 the byte budget) or by its TTL before its job starts; that confirm then writes nothing and answers `PLAN_EXPIRED`
(red team RT-F3). The TTL follows the injected wall clock: a clock set back before a plan was made expires it; under the
test-only `--frozen-clock` no plan expires by age, only by count (red team RT-F5, verifier V1). A used id let go after
`max_used` later confirms, or from an earlier run of the app, is `unknown` to `fate` and answered `PLAN_UNKNOWN`, whose
words ask the user to check the ledger first (S0117 round 3; BL-0268).
"""

from __future__ import annotations

import hashlib
import json
import threading
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final, Literal, NewType

from app.domain.accounts import AccountKind
from app.platform.clock import Clock
from app.platform.engine import PreviewDelta, PreviewEntry, PreviewError, PreviewOld, PreviewSplice

LARGE_FILE_BYTES: Final = 15_000_000
"""A file larger than this (its bytes now, or its new text in UTF-8) is written more slowly than ADR-0008's 5 s at 54k
entries, and its preview carries the tip to split it with `include` (S0120; owner, 2026-11-15; ADR-0008 amendment of
that date; INV-20)."""

PlanId = NewType("PlanId", str)
"""A plan's id in the store (ARCHITECTURE §2.6)."""

PreviewHash = NewType("PreviewHash", str)
"""The SHA-256 (hex) of what the preview showed (the module's docstring; ARCHITECTURE §2.6)."""

type Released = Literal["released", "gone", "claimed", "taken", "unknown"]
"""What `PlanStore.release` found (S1013)."""
type Fate = Literal["used", "gone", "unknown"]
"""What became of a plan the store no longer gives (`PlanStore.fate`; S0117 round 3)."""

type CallerKind = Literal["window", "agent", "assistant"]
type PlanClass = Literal["window", "ai"]


@dataclass(frozen=True, slots=True)
class PlanCaller:
    """Who asked for a plan or its apply (shared-layer §2.1's `Caller`, as the platform keeps it): the window, an
    outside AI app, or the built-in assistant; `conversation` its thread, if any (the caller's text, untrusted).

    **Identity is by key id** (S1006, K1c; `design/specs/verticals/S-K-ai-app-keys.md` §10): an AI app is its key,
    `key` (the key's id, set by the MCP route from the key the list admitted; never a secret), and `client` is only a
    name shown: the key's name at the call (chosen by the user), or for a record or session written before keys the
    name the app claimed. Whether two callers are the same is `same`, `(kind, key, conversation)`, never the name; the
    dataclass's `==` still compares every field (so a record's round trip keeps its name: D1)."""

    kind: CallerKind
    client: str | None = None
    conversation: str | None = None
    key: str | None = None

    def same(self, other: PlanCaller) -> bool:
        """Whether `other` is this very caller: the same kind, key and conversation, whatever either's name (S1006)."""
        return (self.kind, self.key, self.conversation) == (other.kind, other.key, other.conversation)


WINDOW: Final = PlanCaller("window")


@dataclass(frozen=True, slots=True)
class SourceFile:
    """A file outside the ledger a plan was made from (an imported statement, shared-layer §4.3): its path as given and
    the SHA-256 of its bytes when it was read."""

    path: str
    sha256: str


@dataclass(frozen=True, slots=True)
class PlannedFile:
    """A file the plan writes: its absolute path as the ledger names it, the SHA-256 of its bytes when the preview
    read them (`pre`), the SHA-256 of its new text (`post`), and the text."""

    path: str
    pre: str
    post: str
    text: str
    splices: tuple[PreviewSplice, ...] = ()
    """The changes made in the file (protocol v3: code points of the decoded texts), which the diff and the trail show
    (S0238)."""


@dataclass(frozen=True, slots=True)
class BrokenBalance:
    """A balance assertion the plan breaks that passed before it (shared-layer §3.4; S0239; `app.ops.guard`): the key
    of its new error (to acknowledge, ADR-0067), its account and date, and in plain notation its commodity's amounts:
    `expected` the assertion's (what the statement said, which the books matched), `actual` the balance after the
    change, `off_by` = `actual - expected`. Example: `Assets:Checking` on 2026-11-30 was 4210.00 EUR as asserted; a
    60.00 EUR payment dated before it gives `expected` 4210.00, `actual` 4150.00, `off_by` -60.00. The three amounts
    are None together when Beancount's 28 digits may have rounded them (S0239 round 1, finance F1): the assertion is
    still listed, never with rounded numbers."""

    key: str
    account: str
    date: str
    commodity: str
    expected: str | None
    actual: str | None
    off_by: str | None


@dataclass(frozen=True, slots=True)
class UndoneFacts:
    """The change an undo's plan undoes, as its propose showed it (S0267, `changes.propose_undo`'s `undoing`): its id,
    when it was saved, who proposed and applied it, and its summary (a record's text: untrusted)."""

    change_id: str
    at: datetime
    proposer: PlanCaller
    applier: PlanCaller
    summary: str


@dataclass(frozen=True, slots=True)
class Binding:
    """What a propose showed beside the files, bound into the preview hash (S0238; shared-layer §2.4 item 2; ADR-0033:
    what was seen is what is bound): the operation and its version (`transactions.add@1`), who proposed it, the reason
    it gave (untrusted, or None), the summary in Finzytrack's words, how much each balance moves, the entries it adds
    (None: the plan does more than add transactions, S0235), the files outside the ledger it was made from, the
    reconciled balances it breaks (S0239), and for an undo the change it undoes and that change's facts (S0267)."""

    op: str = ""
    proposer: PlanCaller = WINDOW
    reason: str | None = None
    summary: str = ""
    net_effect: tuple[PreviewDelta, ...] = ()
    entries: tuple[PreviewEntry, ...] | None = None
    source_files: tuple[SourceFile, ...] = ()
    breaks_reconciled: tuple[BrokenBalance, ...] | None = None
    """The reconciled balances the plan breaks (S0239): None when the plan was made with no guard ("not checked": the
    S0117 confirm's tools; never answered as a `Proposal`), else the guard's list, empty when it breaks none."""
    undoes: tuple[str, ...] = ()
    """The changes the plan undoes (S0267: an undo's plan names exactly one; empty otherwise). W2d records it in the
    change's trail record."""
    undoing: UndoneFacts | None = None
    """What the undo's propose showed of the change it undoes (S0267), so a plan shown for one change is never applied
    under another's facts."""
    review_reasons: tuple[tuple[str, int], ...] = ()
    """The reasons the server knows a save of this plan must open the review (S1013; shared-layer §2.4 item 3,
    `app.ops.proposal.ReviewReason`), each its kind and count; bound into the hash only when there is one, so every
    plan made before keeps its hash. Not yet in the change's trail record (BL-1016)."""


NO_BINDING: Final = Binding()


@dataclass(frozen=True, slots=True)
class WritePlan:
    plan_id: PlanId
    workspace: str
    root: str
    mutator: str
    generation: int
    fingerprint: str
    files: tuple[PlannedFile, ...]
    new_error_keys: tuple[str, ...]
    preview_hash: PreviewHash
    made_at: datetime
    binding: Binding = NO_BINDING
    new_errors: tuple[PreviewError, ...] = ()
    """The new errors themselves (their keys are `new_error_keys`, bound in the hash; S0256): their texts are the same
    preview's, kept for the trail's record of what was saved anyway (`acknowledged_errors`)."""
    account_kinds: tuple[tuple[str, AccountKind], ...] = ()
    """The canonical kind of each account of the net effect and the broken balances, as the mirror the propose pinned
    gives it (ADR-0024; S0256, the trail's record), by name; an account the mirror gives no kind is not listed. Not
    shown by the propose, so not bound in the hash; read from the same generation as the guard's."""

    @property
    def plan_class(self) -> PlanClass:
        """The store's class for its quotas: the window's plans, or an AI caller's (an agent's or the assistant's)."""
        return "window" if self.binding.proposer.kind == "window" else "ai"


def _old_value(o: PreviewOld) -> list[object]:
    """A changed entry's values before, as the hash binds them (protocol v6, S0268)."""
    return [
        list(o.changed),
        o.date,
        o.flag,
        o.payee,
        o.narration,
        None if o.tags is None else list(o.tags),
        None if o.links is None else list(o.links),
        None if o.postings is None else [[p.account, p.amount, p.commodity] for p in o.postings],
    ]


def _binding_value(b: Binding) -> dict[str, object]:
    value: dict[str, object] = {
        "op": b.op,
        "proposer": [b.proposer.kind, b.proposer.client, b.proposer.conversation, b.proposer.key],
        "reason": b.reason,
        "summary": b.summary,
        "net_effect": [[d.account, d.commodity, d.delta] for d in b.net_effect],
        "entries": None
        if b.entries is None
        else [
            [
                e.key_digest,
                e.content_hash,
                e.date,
                e.flag,
                e.payee,
                e.narration,
                list(e.tags),
                list(e.links),
                [[p.account, p.amount, p.commodity] for p in e.postings],
                e.change,
                None if e.old is None else _old_value(e.old),
            ]
            for e in b.entries
        ],
        "source_files": [[f.path, f.sha256] for f in b.source_files],
        "breaks_reconciled": None
        if b.breaks_reconciled is None
        else [[r.key, r.account, r.date, r.commodity, r.expected, r.actual, r.off_by] for r in b.breaks_reconciled],
        "undoes": list(b.undoes),
        "undoing": None
        if b.undoing is None
        else [
            b.undoing.change_id,
            b.undoing.at.isoformat(),
            [
                b.undoing.proposer.kind,
                b.undoing.proposer.client,
                b.undoing.proposer.conversation,
                b.undoing.proposer.key,
            ],
            [b.undoing.applier.kind, b.undoing.applier.client, b.undoing.applier.conversation, b.undoing.applier.key],
            b.undoing.summary,
        ],
    }
    if b.review_reasons:  # S1013: only when there is one, so the plans made before keep their hashes
        value["review_reasons"] = [[k, n] for k, n in b.review_reasons]
    return value


def preview_hash(
    workspace: str,
    root: str,
    mutator: str,
    generation: int,
    fingerprint: str,
    files: Iterable[PlannedFile],
    new_error_keys: Iterable[str],
    binding: Binding = NO_BINDING,
) -> PreviewHash:
    value = {
        "workspace": workspace,
        "root": root,
        "mutator": mutator,
        "generation": generation,
        "fingerprint": fingerprint,
        "files": [[f.path, f.pre, f.post, [[s.start, s.end, s.old, s.new, s.at] for s in f.splices]] for f in files],
        "new_error_keys": list(new_error_keys),
        "binding": _binding_value(binding),
    }
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    return PreviewHash(hashlib.sha256(encoded).hexdigest())


def new_plan(
    plan_id: PlanId,
    workspace: str,
    root: str,
    mutator: str,
    generation: int,
    fingerprint: str,
    files: tuple[PlannedFile, ...],
    new_error_keys: tuple[str, ...],
    made_at: datetime,
    binding: Binding = NO_BINDING,
    new_errors: tuple[PreviewError, ...] = (),
    account_kinds: tuple[tuple[str, AccountKind], ...] = (),
) -> WritePlan:
    """A plan with its own preview hash (the errors' texts and the kinds ride beside it, unbound: `WritePlan`)."""
    digest = preview_hash(workspace, root, mutator, generation, fingerprint, files, new_error_keys, binding)
    return WritePlan(
        plan_id,
        workspace,
        root,
        mutator,
        generation,
        fingerprint,
        files,
        new_error_keys,
        digest,
        made_at,
        binding,
        new_errors,
        account_kinds,
    )


def utf8_bytes(text: str) -> int:
    """The length of `text` in UTF-8 (a lone surrogate, which a JSON escape can carry, counts as its 3 bytes)."""
    return len(text) if text.isascii() else len(text.encode("utf-8", "surrogatepass"))


def is_large(pre_size: int, text: str) -> bool:
    """A file is large when its bytes now (`pre_size`) or its new text pass `LARGE_FILE_BYTES` (S0120)."""
    return pre_size > LARGE_FILE_BYTES or utf8_bytes(text) > LARGE_FILE_BYTES


def text_bytes(plan: WritePlan) -> int:
    """What a plan's texts weigh against the store's byte budget: their UTF-8 bytes, over all its files."""
    return sum(utf8_bytes(f.text) for f in plan.files)


@dataclass(frozen=True, slots=True)
class PlanPolicy:
    """The store's bounds (INV-10: a setting, with desktop defaults). `max_text_bytes` bounds the plans' texts
    together, the newest plan excepted (the module's docstring; S0120: the bound was `max_plans` x the line limit,
    which a 256 MiB guard would make about 1 GB). **Per class** (S0238; shared-layer §2.4 item 2, T7): `max_plans` and
    `max_text_bytes` bound the window's plans; `ai_max_plans` and `ai_max_text_bytes` the AI callers' (agents and the
    assistant), each class letting its own oldest go, so an agent's proposals never push out the window's plans."""

    ttl_seconds: int = 15 * 60
    max_plans: int = 4
    max_text_bytes: int = 128_000_000
    max_used: int = 256
    """How many used plan ids, and how many plan ids let go unconfirmed, the store remembers (ids only, about 100 bytes
    each), so a confirm of either is told what became of it (S0117 rounds 1 and 3, red team RT-F2, verifier V-R3-5)."""
    ai_max_plans: int = 4
    ai_max_text_bytes: int = 64_000_000

    @property
    def ttl(self) -> timedelta:
        return timedelta(seconds=self.ttl_seconds)

    def limits(self, plan_class: PlanClass) -> tuple[int, int]:
        """The class's most plans and most bytes."""
        if plan_class == "window":
            return self.max_plans, self.max_text_bytes
        return self.ai_max_plans, self.ai_max_text_bytes

    def __post_init__(self) -> None:
        if (
            self.ttl_seconds < 1
            or self.max_plans < 1
            or self.max_used < 1
            or self.max_text_bytes < 1
            or self.ai_max_plans < 1
            or self.ai_max_text_bytes < 1
        ):
            msg = "a plan store needs a positive ttl and room for one plan"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class Used:
    """A plan taken by an apply: its workspace, the change it became (None: taken by the confirm of S0117, which names
    no change), its preview hash (a repeat apply must name the same), and who proposed it (S0286: an AI caller that
    did not is refused before a repeat is answered)."""

    workspace: str
    change_id: str | None
    preview_hash: str
    proposer: PlanCaller = WINDOW


class PlanStore:
    """The module's docstring."""

    def __init__(self, clock: Clock, policy: PlanPolicy | None = None) -> None:
        self._clock = clock
        self._policy = policy or PlanPolicy()
        self._lock = threading.Lock()
        self._plans: dict[PlanId, WritePlan] = {}  # in the order they were added: the oldest first
        self._bytes: dict[PlanId, int] = {}  # each held plan's `text_bytes`
        self._claims: dict[PlanId, str] = {}  # held plans an apply has claimed: the change id it allocated (S0238)
        self._used: dict[PlanId, Used] = {}  # taken plan ids, the oldest first
        self._gone: dict[
            PlanId, str
        ] = {}  # plan ids let go unconfirmed (expired, pushed out, dropped), the oldest first

    def __len__(self) -> int:
        with self._lock:
            return len(self._plans)

    def add(self, plan: WritePlan) -> None:
        """Keep `plan`; the expired ones are let go, then the oldest unclaimed plan of its own class (the window's, or
        the AI callers') until its class has room by count and by bytes; `plan` itself is always kept (its class's
        newest). A plan an apply has claimed is never let go for room (S0238 round 1, SF3: its save job is queued); so a
        class holds at most its count plus its claimed plans, and the claims are at most the queue's jobs. An id is
        never used twice."""
        size = text_bytes(plan)
        most, budget = self._policy.limits(plan.plan_class)
        with self._lock:
            if plan.plan_id in self._plans:
                msg = f"a plan id is used once: {plan.plan_id}"
                raise ValueError(msg)
            self._drop_expired()
            ours = [k for k, p in self._plans.items() if p.plan_class == plan.plan_class]
            free = [k for k in ours if k not in self._claims]  # a claimed plan's apply waits: never let go for room
            while free and len(ours) >= most:
                ours.remove(k := free.pop(0))
                self._let_go(k)
            while free and sum(self._bytes[k] for k in ours) + size > budget:
                ours.remove(k := free.pop(0))
                self._let_go(k)
            self._plans[plan.plan_id] = plan
            self._bytes[plan.plan_id] = size

    def expires_at(self, plan: WritePlan) -> datetime:
        """The latest `plan` is kept: when it was made plus the time to live (newer plans can let it go sooner, by count
        or bytes; S0236, the `Proposal`'s `expires_at`)."""
        return plan.made_at + self._policy.ttl

    def find(self, workspace: str, plan_id: str) -> WritePlan | None:
        """The plan, if it is held, has not expired and is this workspace's; it stays held."""
        with self._lock:
            self._drop_expired()
            plan = self._plans.get(PlanId(plan_id))
            return plan if plan is not None and plan.workspace == workspace else None

    def claim(self, workspace: str, plan_id: str, change_id: str) -> str | None:
        """An apply claims a held plan of this workspace for the change `change_id` (S0238): the change id that holds
        the claim now (`change_id` itself when this call claimed it, or the earlier apply's), or None when the plan is
        not held here (expired, let go, taken, another workspace's)."""
        with self._lock:
            self._drop_expired()
            pid = PlanId(plan_id)
            plan = self._plans.get(pid)
            if plan is None or plan.workspace != workspace:
                return None
            return self._claims.setdefault(pid, change_id)

    def unclaim(self, workspace: str, plan_id: str, change_id: str) -> None:
        """The claim of `change_id` ends with nothing done (its job never started): the plan may be applied again."""
        with self._lock:
            pid = PlanId(plan_id)
            plan = self._plans.get(pid)
            if plan is not None and plan.workspace == workspace and self._claims.get(pid) == change_id:
                del self._claims[pid]

    def take(self, workspace: str, plan_id: str, change_id: str | None = None) -> WritePlan | None:
        """As `find`, and the plan is no longer held: it is used once. A claimed plan is taken only by its claim's
        change (`change_id`); an unclaimed one only without one (the confirm of S0117)."""
        with self._lock:
            self._drop_expired()
            plan = self._plans.get(PlanId(plan_id))
            if plan is None or plan.workspace != workspace or self._claims.get(plan.plan_id) != change_id:
                return None
            del self._plans[plan.plan_id]
            del self._bytes[plan.plan_id]
            self._claims.pop(plan.plan_id, None)
            self._remember_used(plan.plan_id, Used(workspace, change_id, plan.preview_hash, plan.binding.proposer))
            return plan

    def release(self, workspace: str, plan_id: str) -> Released:
        """A plan a draft holds is given up (S1013, A-transactions B.2.3 "The lifetime rule"; owner's policy A of
        2026-12-18, "a proposed draft is final"), in one step under the store's lock, so no apply claims it between
        the look and the release: `released` (it was held unclaimed here and is let go now, never to be applied),
        `gone` (let go unconfirmed in this run: its TTL, a switch, room for newer plans: never applied), `claimed` (an
        apply holds it: its save may land), `taken` (an apply took it in this run), `unknown` (the store does not know
        it: another workspace's, an earlier run's, or one its bounded memory of used and let-go ids has forgotten)."""
        with self._lock:
            self._drop_expired()
            pid = PlanId(plan_id)
            plan = self._plans.get(pid)
            if plan is not None and plan.workspace == workspace:
                if pid in self._claims:
                    return "claimed"
                self._let_go(pid)
                return "released"
            u = self._used.get(pid)
            if u is not None and u.workspace == workspace:
                return "taken"
            return "gone" if self._gone.get(pid) == workspace else "unknown"

    def used(self, workspace: str, plan_id: str) -> bool:
        """This workspace's plan of that id was taken (confirmed) in this session, as far as the store remembers
        (`PlanPolicy.max_used` ids; kept across a switch, since a retry may come after one)."""
        with self._lock:
            u = self._used.get(PlanId(plan_id))
            return u is not None and u.workspace == workspace

    def change_of(self, workspace: str, plan_id: str) -> tuple[str, str] | None:
        """The change an apply made of this workspace's plan, and the plan's preview hash, while the store remembers it
        (S0238; T1): a held plan's claim, or a taken plan's change; None otherwise."""
        with self._lock:
            self._drop_expired()
            pid = PlanId(plan_id)
            plan = self._plans.get(pid)
            claimed = self._claims.get(pid)
            if plan is not None and plan.workspace == workspace and claimed is not None:
                return claimed, plan.preview_hash
            u = self._used.get(pid)
            if u is not None and u.workspace == workspace and u.change_id is not None:
                return u.change_id, u.preview_hash
            return None

    def proposer_of(self, workspace: str, plan_id: str) -> PlanCaller | None:
        """Who proposed this workspace's plan of that id, while the store holds it (claimed or not, expired ones let
        go first) or remembers it taken (S0286, BL-0476: `changes.apply`'s proposer rule); None otherwise (let go
        unconfirmed, another workspace's, or an id it does not know). An id is used once, so its proposer never
        changes."""
        with self._lock:
            self._drop_expired()
            pid = PlanId(plan_id)
            plan = self._plans.get(pid)
            if plan is not None and plan.workspace == workspace:
                return plan.binding.proposer
            u = self._used.get(pid)
            if u is not None and u.workspace == workspace:
                return u.proposer
            return None

    def fate(self, workspace: str, plan_id: str) -> Fate:
        """What became of a plan `find` did not give (S0117 rounds 1 and 3, red team RT-F2, verifier V-R3-5): `used`,
        taken by a confirm of this workspace in this session; `gone`, held for another workspace or let go unconfirmed
        (expired, pushed out by newer previews, dropped by a switch); `unknown`, an id the store does not remember (an
        earlier run of the app, or one let go after `max_used` later ones): only then may an earlier confirm have saved
        it without this store knowing."""
        with self._lock:
            pid = PlanId(plan_id)
            u = self._used.get(pid)
            if u is not None and u.workspace == workspace:
                return "used"
            if pid in self._plans or pid in self._gone or pid in self._used:
                return "gone"
            return "unknown"

    def workspace_opened(self, workspace: str, ledger: object = None, /) -> None:
        """A switch opened `workspace`: every other workspace's plans are dropped (ADR-0063). `ledger` (the opened root
        and lineage, S0205) is not the plan store's."""
        with self._lock:
            for k in [k for k, p in self._plans.items() if p.workspace != workspace]:
                self._let_go(k)

    def drop_agent_plans(self) -> None:
        """ "Allow AI agents" was turned off (S0317, security red team RT-4): every outside agent's plan that no apply
        has claimed is let go, so its apply, turned on again, answers `PLAN_EXPIRED`. A claimed plan's save is already
        queued and goes on; an apply admitted before the switch-off that had not claimed its plan answers
        `PLAN_EXPIRED`, nothing written. The assistant's plans stay: its switch is its own (ADR-0021). Stated limit
        (S0317 verifier V2-F1, BL-0529): the drop is not a barrier: a propose admitted while agents were on adds its
        plan after the drop, and a plan claimed at the drop whose job is then refused at submit or never starts is
        held again; turned on again within the plan's life, either applies."""
        with self._lock:
            for k in [
                k for k, p in self._plans.items() if p.binding.proposer.kind == "agent" and k not in self._claims
            ]:
                self._let_go(k)

    def workspace_closing(self) -> None:
        """A switch quiesces the open workspace (S0187): its plans are kept, since Stay keeps it open; the gate refuses
        their confirm meanwhile, and the close drops them."""

    def workspace_stayed(self) -> None:
        """Stay kept the workspace open (S0187): its plans were kept."""

    def workspace_closed(self) -> None:
        """The open workspace closed: every plan is dropped (ADR-0063)."""
        with self._lock:
            for k in list(self._plans):
                self._let_go(k)

    def _let_go(self, plan_id: PlanId) -> None:
        plan = self._plans.pop(plan_id)
        del self._bytes[plan_id]
        self._claims.pop(plan_id, None)
        while len(self._gone) >= self._policy.max_used:
            del self._gone[next(iter(self._gone))]
        self._gone[plan_id] = plan.workspace

    def _remember_used(self, plan_id: PlanId, used: Used) -> None:
        while len(self._used) >= self._policy.max_used:
            del self._used[next(iter(self._used))]
        self._used[plan_id] = used

    def _drop_expired(self) -> None:
        """A plan is held while its age is at least zero and under the TTL: a clock set back before the plan was made
        expires it, rather than lengthening its life (S0117 round 1, red team RT-F5, verifier V1)."""
        now = self._clock.now()
        ttl = self._policy.ttl
        for k in [k for k, p in self._plans.items() if not timedelta(0) <= now - p.made_at < ttl]:
            self._let_go(k)
