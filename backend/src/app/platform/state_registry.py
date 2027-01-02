"""The registry of every stateful part of the main sidecar (ARCHITECTURE.md §2.5; EP-04; INV-10, INV-11).

State that outlives a request lives only in the places listed here, each with its owner, bound and eviction.
Every entry is owned by a container: a `UserContainer` or `WorkspaceContainer` entry names the class whose
instances the container holds. There is no process-wide state (ADR-0064 retired the heavy-load semaphore,
the one process-wide entry ADR-0041 allowed; the engine job queue hangs off `UserContainer`, INV-11, since S0058).
`tests/architecture/test_globals.py` scans every module and fails on module-level or class-level state,
`global` writes or memoizing decorators, and on a process-wide, duplicate, incomplete or stale entry.
`tests/architecture/test_caches.py` (INV-10, S0093) walks what the composition root keeps at run time and fails on
anything that can change outside a registered class, on an entry nothing holds, and on a bound or eviction that says
there is none. The slices that add the stores register them here.
"""

from dataclasses import dataclass
from typing import Literal

type Owner = Literal["UserContainer", "WorkspaceContainer"]


@dataclass(frozen=True, slots=True)
class StateEntry:
    """One stateful part: `module.name` (the class a container holds), its owner, how big it may grow
    and how it shrinks."""

    module: str
    name: str
    owner: Owner
    bound: str
    eviction: str


REGISTRY: tuple[StateEntry, ...] = (
    StateEntry(
        "app.mirror.apart",
        "SqlChildren",
        "UserContainer",  # S2504 round 2 (RT2-L2), S2514: the processes a recipe's SQL is checked and run in
        "one semaphore of DEFAULT_CHILDREN (4) places, each held by one check while one child of its own lives (16 MiB "
        "of SQLite heap and about 25 MiB of Python), one flag that the app quits, and the log sink; a run's children "
        "are bounded by RunPlaces",
        "a place is given back when the check's child has ended (killed and waited for, `apart`); nothing else is kept",
    ),
    StateEntry(
        "app.platform.adapters.engine_client",
        "EngineClient",
        "UserContainer",  # ADR-0054 decision 4: one engine serves the user container
        "one engine process with three pipe threads and one reaper thread, the previous engine until its group is "
        "drained, one request in flight, the last 200 stderr lines, one bytecode fill at a time, one supervision "
        "state (app.platform.engine_supervision) holding at most max_crashes stop times",
        "close() when the user container closes (it signals the engine's group and waits for the drain of the engines "
        "that are ending and for its own engine.closed line, at most CLOSE_WAIT); a "
        "stopped engine is restarted by the next request, bounded by RestartPolicy",
    ),
    StateEntry(
        "app.platform.engine_jobs.scheduler",
        "EngineJobs",
        "UserContainer",  # ADR-0064, INV-11: one queue, one scheduler thread and one engine per user container
        "at most max_queued queued jobs (QueuePolicy) and one running, one QueueState, one worker thread per job "
        "(a cancelled job's worker ends once its engine has ended), one engine-lock wait at a time, at most two "
        "engines in its books (the previous one until its end report, the current one), two timers",
        "close() when the user container closes: every waiting job is answered and the scheduler thread stops; a "
        "job's record goes once it has ended and been answered",
    ),
    StateEntry(
        "app.platform.plans",
        "PlanStore",
        "UserContainer",  # ARCHITECTURE §2.5: keyed by workspace; S0117
        "per class (the window's, the AI callers'; S0238) at most PlanPolicy.max_plans / ai_max_plans write plans "
        "plus the ones an apply has claimed (S0238 round 1; stated limit, round 2 F6: the claims are bounded only by "
        "the queue, QueuePolicy.max_queued 64 waiting plus 1 running, so at most 65 claimed plans' new texts outside "
        "the byte budgets; each apply holds its caller's request open, the window's one at a time in practice) "
        "(each its files' texts, hashes and splices and its binding's texts, never entries), their texts at most "
        "PlanPolicy.max_text_bytes / ai_max_text_bytes together plus each class's newest plan's (one engine answer, "
        "under the protocol's 256 MiB guard; S0120), each for at most PlanPolicy.ttl after the preview made it; one "
        "claim per held plan; at most PlanPolicy.max_used used and let-go ids (with a change id and a hash each); "
        "one lock",
        "a plan expires after its ttl (checked at every use, by the injected clock) and is let go at the next use; "
        "the oldest of its class is let go when a new one needs room by count or by bytes, the new one always kept; "
        "an apply takes its plan; a switch drops the other workspaces' plans (workspace_opened) or all of them "
        "(workspace_closed); a claim goes with its plan; the oldest remembered id goes past max_used",
    ),
    StateEntry(
        "app.workspaces.applies",
        "ChangeMemory",
        "UserContainer",  # S0238: this session's changes in flight, kept across a switch like the used plan ids
        "the changes whose apply is queued or saving (at most the queue's jobs), the last MAX_ENDED (256) ended "
        "ones and the last MAX_ENDED refused at submit after an answer named them (S0291), each a workspace key, a "
        "change id, a phase, a status and a code; and the last trail place (`seq`) given per workspace, at most "
        "MAX_SEQS (64) workspaces (S0240 round 1); the workspaces whose settling at open met an engine failure this "
        "session, at most MAX_SEQS (S0259 round 1, F1); one lock",
        "an ended change past MAX_ENDED is forgotten, oldest first (its records on disk still answer it), and a named "
        "refusal past its own MAX_ENDED likewise; a change refused at submit that no answer named is forgotten at "
        "once; a workspace's place past MAX_SEQS is forgotten, oldest first "
        "(read again from its trail); a workspace past MAX_SEQS whose settling failed is forgotten, oldest first (its "
        "next open asks again)",
    ),
    StateEntry(
        "app.boot.sequence",
        "Boot",
        "UserContainer",  # S0173: one boot per launch; `GET /api/boot` reads it
        "one published boot state (Recovering, then one Ended: the target's path, its assessment and the boot's engine "
        "problem), one start lock, one end flag and one boot thread, which ends once the boot's recover-all has "
        "answered and the target is probed",
        "none needed beyond the bound: the state is replaced once, at the boot's end, and kept for the process's life "
        "(BL-0154's Retry replaces it again)",
    ),
    StateEntry(
        "app.workspaces.open_workspace",
        "OpenWorkspace",
        "UserContainer",  # S0179: the open-workspace record (ARCHITECTURE §2.5); the API's workspace gate
        "one record (the open or closing workspace's key and mirror phase, or none open with this shut period's "
        "recover-all: its run number and outcome, and a switching flag; the latest recover-all's outcome, S0188), "
        "one lock, the registry it asks and the two "
        "listeners it tells (the job scheduler and the plan store)",
        "none needed beyond the bound: one record, replaced at each event; a close drops the closed workspace's key",
    ),
    StateEntry(
        "app.workspaces.containers",
        "WorkspaceSlot",
        "UserContainer",  # S0204 (L1-07): the open workspace's container (ARCHITECTURE §2.5 "Workspace containers")
        "at most one WorkspaceContainer (ADR-0063: a second open while one is held raises), which holds its key, its "
        "mirror folder's path and the user container's floors, never a connection or a ledger (each read pins and "
        "opens its own); one lock",
        "the record's close lets the container go at once (workspace_closed), not kept for a quick return; Stay keeps "
        "it",
    ),
    StateEntry(
        "app.workspaces.containers",
        "CheckJoin",
        "WorkspaceContainer",  # S0205 verifier V1: the open workspace's focus checks, joined
        "at most two focus checks of the workspace (one whose job runs, one asked for since and not started; every "
        "later request joins the second), each one asyncio task and one worker thread of the API's pool",
        "a check's task leaves the set when it ends (it runs to its end, shielded from its requesters); the whole "
        "goes with its WorkspaceContainer at the close",
    ),
    StateEntry(
        "app.workspaces.recipe_cache",
        "RecipeCache",
        "WorkspaceContainer",  # S2505 (B-core B.3, BC4): dashboards.list and get read their checks from it
        "at most MAX_ENTRIES (512) checks of dashboard files, keyed by (file sha256, catalog version), and MAX_BYTES "
        "(8 MiB) of the recipe bytes they were read from; one lock",
        "the least recently used check goes first past either bound; a check heavier than MAX_BYTES is not kept; "
        "the whole goes with its WorkspaceContainer at the close",
    ),
    StateEntry(
        "app.workspaces.run_places",
        "RunPlaces",
        "WorkspaceContainer",  # S2514 (B-core B.7, BC6a), S2517 (BC6b): dashboards.run
        "one lock and MAX_RUNS (2) places, each the stop of the run that holds it: one run of a dashboard (at most 64 "
        "MiB of rows, 64 MiB of answer and one child process with 256 MiB of SQLite heap, for at most 60 s). Their "
        "peaks are higher, the most measured: 800 MB in a child (a full heap, a printf of 100 long values and the "
        "widest row in one statement; the prices `price_asof` reads stand beside it, 19 MB for 100,000, S2527), and "
        "1,136 MB in the sidecar with two such runs (S2514, `run_apart`)",
        "a place is given back when its run has ended, whatever ended it; nothing else is kept; the whole goes with "
        "its WorkspaceContainer at the close",
    ),
    StateEntry(
        "app.workspaces.newest_calls",
        "NewestCalls",
        "WorkspaceContainer",  # S1537 (A-import T7): import.rules.try
        "one weakly held mark per `newest_only` operation and caller with a call at work: bounded by the calls in "
        "flight",
        "a mark goes when its call ends, and its entry with it; the whole goes with its WorkspaceContainer at the "
        "close",
    ),
    StateEntry(
        "app.workspaces.queues",
        "SessionQueues",
        "UserContainer",  # S0307 (A-import B.2 "Concurrency", JB-3); fix round 1 (RT-2): given to every open
        "one entry (a lock and a count) per workspace and session or creation key with a call queued or running, and "
        "one task per such call: bounded by the calls in flight, never by the sessions or the opens",
        "an entry is removed when its last call ends and made again by the next; the map is kept for the app's run "
        "and given to every open's container by the slot, so a re-open's call waits for the old open's running call "
        "(a queued call of an ended open is refused at its turn)",
    ),
    StateEntry(
        "app.workspaces.answers",
        "StageAnswers",
        "UserContainer",  # S0307 fix round 1 (F9): given to every open; the stages that keep no answers of their own
        "at most MAX_ANSWERS (256) results, one per workspace, caller, operation and request_id, each an asyncio "
        "future holding a small envelope",
        "the oldest goes first past the bound; a call that failed leaves none; the book is kept for the app's run and "
        "given to every open's container by the slot",
    ),
    StateEntry(
        "app.workspaces.containers",
        "GenerationFloors",
        "UserContainer",  # S0204 (BL-0126, publish.md §3): survives a switch, so A's numbers never go back in a session
        "one number per workspace key: the keys still registered (the registry's rows, MAX_REGISTRY_BYTES) and the "
        "one being opened; one lock",
        "each change drops every other key that is no longer registered (a forgotten workspace)",
    ),
    StateEntry(
        "app.boot.switching",
        "Switcher",
        "UserContainer",  # S0188: the switch's shell (one switch at a time), behind the switch's routes
        "one published switch state (the latest switch's phase, or how it ended: its target, previous workspace, end "
        "and notices), the latest switch's recover-all ticket and the manifest it opens, one lock, one condition, and "
        "one thread per switch, which ends when its switch has ended (a switch replaced by a Stay leaves its thread to "
        "end at its next look)",
        "none needed beyond the bound: each switch replaces the previous one's state; a thread ends with its switch",
    ),
    StateEntry(
        "app.platform.agent_access",
        "AgentSwitch",
        "UserContainer",  # S0248: "Allow AI agents", asked by the dispatcher for every agent call, turned by the window
        "one boolean (the switch in force) and one lock",
        "none needed beyond the bound: each turn replaces the boolean",
    ),
    StateEntry(
        "app.platform.agent_keys",
        "AgentKeys",
        "UserContainer",  # S0323 (BL-0518): the AI app keys, changed by the window, checked per agent call from K1b
        "one published list of at most MAX_KEYS (50) entries read from agent_keys.json (at most MAX_BYTES, 64 KiB: the "
        "read's bound and the format's), its id map, the set of keys blocked by a failed write (at most the list's "
        "ids), and one lock",
        "none needed beyond the bound: each change written replaces the list; a blocked key stays blocked until the "
        "app restarts",
    ),
    StateEntry(
        "app.platform.adapters.secrets_file",
        "SecretStore",
        "UserContainer",  # S1506 (A-email-import EM0): the secrets, given to every open's container (its scope)
        "one lock and the names of the workspaces' files removed in this run (one per Forget, round 1 RT-1); nothing "
        "read is kept (every read is of the file now, at most MAX_BYTES, 64 KiB, per call)",
        "none: a removed name stays until the app restarts (each Forget adds one; a forgotten folder opened again gets "
        "a new key)",
    ),
    StateEntry(
        "app.platform.ai_provider",
        "AiProvider",
        "UserContainer",  # S1508 (AI0a2): the AI provider's settings, key and headers, asked by `ai.provider.*`
        "one lock and the `Llm` (`LazyLlm`: the adapter once loaded, which keeps nothing between calls); nothing read "
        "is kept (each read is of the files now: the settings at most MAX_BYTES, 16 KiB, the keys at most 64 KiB)",
        "none needed beyond the bound: nothing grows",
    ),
    StateEntry(
        "app.platform.change_limit",
        "ChangesPerHour",
        "UserContainer",  # S1008 (BL-0518 K2): each AI app's changes in the last hour, asked by every open's apply
        "the reservation times of the last hour, at most PER_HOUR_MOST (1000) per key, of the keys the list admits "
        "only (at most MAX_KEYS, 50), and one lock",
        "each reservation drops the times older than an hour and the keys the list no longer admits; a restart "
        "forgets every count",
    ),
    StateEntry(
        "app.workspaces.registry",
        "WorkspaceRegistry",
        "UserContainer",  # S0182: the workspace registry (ARCHITECTURE §2.5), asked by the open-workspace gate
        "one published registry read from workspaces.json (at most MAX_REGISTRY_BYTES: the read's bound, and a change "
        "that would exceed it is refused), or why it could not be read; one lock",
        "none needed beyond the bound: the published value is replaced at each change written to disk",
    ),
    StateEntry(
        "app.platform.observability.log",
        "EventLog",
        "UserContainer",  # S0039: built by the composition root before anything logs, one per launch, closed last
        "one open log file and its handler lock; no buffered lines; on disk max_bytes x (backups + 1) (LogSettings)",
        "kept until the process ends (logging closes the handler at exit), after the engine is closed; the file "
        "rotates by size",
    ),
)
