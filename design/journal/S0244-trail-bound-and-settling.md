# S0244: the trail's bound and trim, settling at open, and the trail's housekeeping (BL-0410)

## Brief
Written at base 9ca18983 before any edit (PROCESS.md §3 step 2), after `orient` on BL-0410, the trail, the set-aside, settling and `.part`. Slice ID from the orchestrator. **This step is the brief only:** the policy options below go to the owner (through the orchestrator) before any test or product code. Inputs: BL-0410's row in full; journals S0238 (3 rounds), S0239, S0240 (5 rounds; the owner's "Fail closed", "Stated limit", "Atomic + way out now", "Move only damaged records"); shared-layer §3.1-§3.3; ADR-0054, ADR-0063 (with its amendment of 2026-12-05), ADR-0067, ADR-0068 D6, ADR-0073 decision 3; INV-10, INV-13, INV-22, INV-32; the code (`platform/trail.py`, `platform/adapters/trail_files.py`, `workspaces/applies.py`, `platform/plans.py`, the engine's `ledger/core/history.py`).

- **Goal:** the activity trail stops growing without limit, and a change cut off by a crash stops reading "Unknown" forever, without ever turning a true "cannot tell" or "not found" into a false "saved" or "not saved". Example: a user who applies 20 changes a day writes about 7,300 changes a year; at 2-3 KB a small change and about 1 MB a 1000-entry import, the trail reaches the size where every `changes.list` and the first save of each session take seconds (1.3 s at 103 MB, about 3.3 s at 256 MB, measured in S0240). A power cut in the middle of a 40-transaction import leaves that import "Unknown" in Activity, and S-W2's Undo refuses an unknown change (`CHANGE_NOT_SETTLED`, shared-layer §3.3).
- **Four parts, separable** (BL-0410's row): (1) **the bound and trim** (deletes old changes' records); (2) **settling at open** (writes an outcome for a change a crash left without one); (3) **`.part` clean-up** (deletes a record's temporary file a crash left); (4) **set-aside housekeeping** (S0240 round 5's two must-dos, and whether `activity/set-aside/` is ever trimmed).
- **Vertical design:** none (shared layer). Points into shared-layer §3.2 ("Bound", "Settling a record left without an outcome").
- **Implements:** shared-layer §3.2 (bound, settling; amended by the owner's answers below), ADR-0073 decision 3 (the trail is findable: who, when, why, what), ADR-0054 (settling reads ledger files, so it is an engine job), ADR-0017 (machine-local), INV-10 (the bound is a setting).
- **Capabilities:** CAP-AI-PROPOSALS (note: the bound and settling). CAP-SET-ACTIVITY-CLEAR (M10, Settings lane) stays planned; the trim is its automatic half and shares its delete order.
- **Invariants touched:** INV-13 (a trimmed change loses its Undo and is no longer findable: a stated limit of the approved design, §3.2; its "Planned" line names BL-0410), INV-22 (settling never guesses: a file at neither sha, or one a later change touched, stays `unknown`; a trim never runs on a trail it cannot read whole), INV-10 (the bound is a setting, not a constant), INV-32 (settling runs only after recovery, so it reads the files recovery left).
- **Kind and weight** (product code, shipped): **Full, "a new write path"** for both halves: the trim **deletes** trail records, and settling **writes** outcome records (a new write outcome: "applied" or "not applied" decided after the fact). Verifier + data-safety red team; mutants on every check that decides what is deleted or what outcome is written; a fresh round after any product fix. **High** = a trim that deletes a change it should keep (the newest, one this session issued, one in flight, a damaged one), leaves an outcome without its pending record (damaged: the list then refuses), or turns a trimmed change into "not applied"; settling that writes `applied` or `not_applied` where the evidence does not prove it.
- **Risk class / lane:** High / full.
- **The bytes it protects:** no ledger byte (neither part writes a ledger file; settling only reads them). The outcomes it keeps truthful: each change's status (`applied`, `not_applied`, `unknown`, `CHANGE_NOT_FOUND`), the list's completeness (no damaged state made by a trim), and, from S-W2, which changes can be undone. User data deleted: the trail's old records (machine-local; the ledger's own history stays in the owner's git).
- **Mechanism questions (IMP-0065):**
  - *Which real setup needs this, and can a policy forbid the rest?*
    - **Bound/trim:** every user who keeps using the app: the trail grows by one change per save, for ever. No policy can forbid "use it for a year". A policy can forbid the rest of the row's machinery: the 365-day rule, a trim after every outcome, and trimming inside a session (options T1-T3 below).
    - **Settling at open:** every desktop user, rarely: a power cut, a forced quit, an OS or engine crash during a save (a window of about a second per save). Not forbiddable (crashes happen). It can be **deferred** to S-W2, the first feature that acts on the status (Undo refuses `unknown`); until then `unknown` is truthful and only the Activity page (S-U2) shows it.
    - **`.part` clean-up:** a crash in the few milliseconds while a record's bytes are written. Very rare; each leftover is at most one record (usually KBs, at most 32 MiB). Can be stated.
    - **Set-aside housekeeping:** only after a record is damaged, which since S0240's atomic writes needs a disk fault or another program writing in Finzytrack's app folder (ADR-0062: unsupported). The two must-dos (an empty folder after a failed move; a folder with no permissions at a record's name) need that, plus repeated failures. Can be stated.
  - *Has this mechanism or its family needed two or more fix rounds before?* **Yes, both families.** The trail's writer, reader and status rule: S0238, three rounds (V1 a folder error read as "no record"; R2-1 a Beancount grammar in the sidecar; R2-2 the repeat apply's `not_applied`). The trail's listing, damage rules and set-aside: S0240, five rounds and four owner decisions. So by PROCESS.md §3 (IMP-0065, IMP-0072) the policy options go to the owner first, and no two of these mechanisms are batched into one slice.
- **Findings from reading the code** (each changes an option below; checked, not guessed):
  - **F-A, the trim can make the repeat apply lie** (S0238 round 2, R2-2; `WorkspaceApplies` around `applies.py:484`): a repeat apply of a plan the plan store still remembers answers `not_applied` when the memory (`MAX_ENDED` 256) has forgotten the change and the trail has no record of it. A trim that deletes a change **issued in this session** makes that a false "not saved" for a change that saved (class (a)). With a count bound of 1000 it needs 1000 newer changes while the store (`max_used` 256) still remembers the plan, so in practice never; with the 256 MB byte bound and large imports (each record up to 32 MiB) a change can be trimmed after about 8 newer ones. Every trim option below must keep "a trimmed change is never one this session issued", by construction or by a check.
  - **F-B, the delete order must survive a power loss:** the row says "the outcome record before the pending record" (an outcome alone is damaged and refuses the list). Two `unlink`s in one folder are not ordered on disk until the folder is synced: after a power loss the outcome could come back with its pending record gone. The trim must sync the folder after deleting the outcomes and markers, before deleting the pending records (two syncs per trim, not per change).
  - **F-C, most "unknown" changes have an outcome record already:** S0238 records `unknown` as an **outcome** (`CHANGE_OUTCOME_UNKNOWN`, `WRITES_PAUSED {unfinished_save}`, an exception after the pending record; `applies.py:338-345`). Records are written once, so the row's "settle a record left **without** an outcome" never reaches them; only a process killed between the two records (or an outcome write that failed) leaves a pending record alone. Settling every `unknown` needs either a third record kind (`<change_id>.settled.json`: new codec, new status rule, new damage rules in the set-aside, all in S0240's five-round family) or **never writing an `unknown` outcome** (the job's memory tells `unknown` for the session; on disk a pending record alone already reads `unknown`). The second is simpler and needs no migration: no trail exists outside tests (nothing is promoted before S-W2).
  - **F-D, the row's hash rule can call a retried change "applied":** a user whose save was cut off reopens, does not see the change, and applies it again. The retry has the same `pre_sha` and `post_sha`. If the first one never reached its journal (no `.closed`/`.resolved` to find), "every file at `post_sha` means applied" settles the first as `applied` too: two "saved" changes for one edit, and S-W2 would offer to undo the edit twice. Settling by hashes is sound only for a change that **no later change in the trail names a file of**; otherwise it stays `unknown`. Settling at open, before any apply of the session, makes the crashed change the newest in almost every case.
  - **F-E, the journal lookup expires:** the engine keeps the newest 16 history records of each kind per workspace (`core/history.py`, `KEEP`), so a save's `.closed` or `.resolved` is gone after 16 later saves. A status derived from the journal at read time would go back to `unknown`; settling must write it down once.
  - **F-F, finding unsettled changes is cheap:** a pending record with no outcome is visible from the folder's names alone (one `listdir`); only those records are read. Settling at open costs one listing per open, plus an engine job only when something is unsettled. The sidecar hashes no ledger file today; the engine does (ADR-0054), so the hashes are an engine job.
- **Dependencies added:** none.
- **Acceptance tests** (to be written first once the options are chosen; each fails on its base). For the trim (with T1 + T2's recommendation):
  - keeps the newest N changes and at most B bytes, oldest first by `seq` (never the clock), both from a policy object (a setting, INV-10); always keeps the newest change;
  - never deletes a change this session issued (F-A): after a trim, the repeat apply of every plan the store remembers answers its true status, never `not_applied` for a saved change, also when the memory has forgotten the workspace's place (more than `MAX_SEQS` 64 workspaces in one session) and numbering reads the trail again;
  - deletes outcome and marker, syncs the folder, then deletes pending records (F-B), pinned by a fake `FileCalls` recording the order of `unlink`s and syncs; a stop between the two leaves pending records alone (`unknown`), never an outcome alone;
  - never runs on a trail it cannot read whole (a damaged or passing record: no delete at all), never deletes in `set-aside/`;
  - after a trim, `changes.get` of a trimmed id is `CHANGE_NOT_FOUND`, `changes.list` lists the rest in order with the outside-change rule unchanged (a file's first proof moves later; no false break);
  - a list or `changes.get` racing a trim reads a change whole, as `unknown` (pending alone), or absent; never damaged (Neighbours).
  For settling (its own later slice, by the owner's answer to Part 2): a pending record alone whose files are all at `post_sha` and named by no later change settles `applied`; all at `pre_sha`: `not_applied`; mixed, at neither, a file missing, or a later change naming a file: stays `unknown`; the retry of F-D stays `unknown`; the journal's `.closed`/`.resolved` decides when present; settling never runs before recovery or after the session's first apply; a failed settle job leaves `unknown`.
- **Expected doc impact:** shared-layer §3.2 ("Bound" and "Settling" as decided and built; the stated limits), §3.3 (Undo of a trimmed change; `{client, since}` past the bound); BL-0410 (split into rows per the owner's answers), BL-0013's pointer; INV-13's "Enforced by"; CAP-AI-PROPOSALS' note; ARCHITECTURE §2.2 if a module is added; `trail_files`' docstring (stated limits). No user docs (nothing promoted; S-U2 shows the Activity page).
- **Neighbours (IMP-0100)**, for the trim as recommended (settling's are written in its own brief):
  - *After an internal error:* (1) ways in: the first numbering of a session in a workspace (the save job, under the trail's lock `ChangeMemory.records()`); a second apply queued behind it (waits for the lock); a stop or a switch while it deletes (the save job runs to its end; a power loss mid-trim leaves pending records alone, F-B); an `unlink` that fails (the trim stops, nothing more deleted, the apply goes on: the trim is housekeeping and never refuses a save, its failure logged without names). (2) Shared: the trail's lock with the save job's record writes and the set-aside's moves (so a trim never meets a `.part` being written or a record being moved); `changes.list` and `changes.get`, which take no lock (a racing read sees a pending record alone, `unknown`, or nothing); the engine's queue (numbering already holds it, so the trim adds its deletes to the first apply's wait: bounded by what the last session added past the bound); the outside-change rule's chains; the set-aside count (never touched). (3) Silent: no record text, path, account or change id in a log line.
  - *Stale or racing:* a cursor from before the trim: a trimmed row is gone from later pages (the list's generation is the mirror's, not the trail's: stated, the same as a change recorded while paging); a plan proposed before and applied after: unaffected (F-A).
  - *Keyboard only:* no screen.
- **Open questions:** the policy options below go to the owner (orchestrator to relay; rubric items 3 and 5, and a change to the owner-approved shared-layer §3.2). For the orchestrator: (a) whether F-C's "never write an `unknown` outcome" is a change to S0238's recorded decision that needs the owner, or the implementer's within the trail's design; (b) whether S-W2's plan already counts on settling (§3.3 refuses `unknown`); if it does, the settling slice is scheduled right before S-W2; (c) the slice IDs for the split (below).
- **Base:** 9ca18983.

### Policy options for the owner (cheapest first, per part)

**Part 1. How the activity list is bounded (the trim)**

- **Situation:** every save adds a change record to the activity list, for ever. At the size the design allows (256 MB), showing the list and the first save of a session take about 3 seconds; with no bound they keep growing.
- **What the user sees:** old changes disappear from Activity and lose their Undo. The ledger itself is untouched; git still has every edit.
- **Likelihood:** certain for anyone who uses the app for months.

| # | Option | Cost | What it gives up |
|---|---|---|---|
| T0 | Do nothing now, state it | none | grows without limit; must be done before S-W2 makes saves real |
| T1 | **Newest N changes and at most B bytes** (two settings, defaults 1000 and 256 MB) | small | a heavy user keeps fewer than 365 days |
| T1' | Newest N changes only | smallest | large imports make the list slow: 1000 imports of 1000 entries is about 1 GB, about 13 s per list |
| T2 | The approved design: 1000 changes or 365 days, whichever keeps more, and 256 MB | more: a third setting and a time rule; the trail's times can step back when the clock does (S0240 orders by place, never by time), so "older than 365 days" needs its own rules and tests | nothing |

  Example: a user who saves 10 changes a day keeps about 100 days under T1 (1000 changes), and a full year under T2, unless large imports push the size past 256 MB first, in which case both keep less.

  **When the trim runs:**

| # | Option | Cost | What it gives up |
|---|---|---|---|
| W1 | **At the first save of each session in a workspace**: the save already reads the whole list then to number its change, under the list's lock | smallest; deletes only changes from earlier sessions, so the "not saved" lie of F-A cannot happen, and no read races a save of this session | within one long session the list may pass the bound by that session's own changes |
| W2 | After every save (the approved design) | needs an extra guard so it never deletes a change this session made (F-A) and more race tests | nothing |

  **Recommendation: T1 + W1.** Two settings, one trim per session, no time rule, and F-A ruled out by construction. "Clear activity older than…" (Settings, already planned) covers the user who wants a time cut.

**Part 2. Settling a change a crash left "Unknown"**

- **Situation:** if the app, the engine or the computer stops in the middle of a save, the change is recorded as "Unknown": Finzytrack cannot tell whether it was saved. At the next start, recovery finishes or undoes the save, so the files then show which one it was.
- **What the user sees today:** "Unknown" in Activity for that change, for good. That is truthful, not wrong. From S-W2 on, Undo refuses an unknown change, so to undo it the user would use git or edit by hand.
- **Likelihood:** rare (a crash during the second or so a save takes), but over years most desktop users meet it once or twice.

| # | Option | Cost | What it gives up |
|---|---|---|---|
| S0 | **Do nothing until S-W2; state it** | none now | "Unknown" stays for crashed saves; harmless before Undo exists, since nothing acts on it |
| S1 | Settle at open, files only: after recovery and before any save, a crashed change whose files are now all at "after" is marked saved, all at "before" not saved, anything else stays "Unknown"; only when no later change touched those files (F-D) | one engine job at open, only when something is unsettled; one change: an "unknown" ending writes no outcome record, so every crashed change can be settled (F-C) | the rare change a later save touched stays "Unknown" |
| S2 | S1 plus the save's own journal record (the row's rule), which also settles a change that later saves touched, while that record is kept (the newest 16 saves) | S1 plus reading the engine's journal folder | nothing more in practice |

  Example for F-D, why the "only when no later change" rule matters: the power fails during an import; at the next start the import is not there, so the user imports again, and it saves. Both records now say "before X, after Y" and the file is at Y. Settling by files alone would mark both as saved, and Undo would offer to remove the import twice. With the rule, the first stays "Unknown".

  **Recommendation: S0 now, S1 as its own slice just before S-W2** (or inside S-W2, if its brief needs it). S2 only if S-W2 shows a need.

**Part 3. Leftover temporary files (`.part`)**

- **Situation:** a crash in the few milliseconds while a change record is being written leaves its temporary file. The list ignores it; it only takes disk space (usually a few KB, at most 32 MB per crash).

| # | Option | Cost |
|---|---|---|
| P0 | **State it**: never removed | none |
| P1 | Removed by the trim (same folder listing, same lock, so none is being written at that moment) | a few lines and tests in the trim slice |

  **Recommendation: P1 if the trim is built now (it is nearly free there), else P0.**

**Part 4. The set-aside folder (damaged records moved out of the list)**

- **Situation:** since S0240, a damaged record can only come from a disk fault or another program writing in Finzytrack's own app folder (unsupported). Moved records go to `activity/set-aside/`, and the list shows how many there are.
- **Folder size:**

| # | Option | Cost |
|---|---|---|
| A0 | **Never trimmed, stated** (the user may delete the folder; the list says how many changes are in it) | none |
| A1 | Trimmed with the list | deletes evidence the user may need for a bug report; new delete code in the set-aside, which took 5 review rounds |

- **S0240 round 5's two leftovers:** (i) a set-aside that fails after making its folder leaves an empty folder, and after 100 such failures for one change that change can never be set aside; (ii) a folder with no permissions placed at a record's name is told as "try again", never "damaged", so it cannot be set aside.

| # | Option | Cost |
|---|---|---|
| H0 | **State both** (both need another program or a disk fault in Finzytrack's app folder, and (i) needs 100 failures in a row) | none |
| H1 | Fix both in one small slice of their own | small code, but in the five-round set-aside, so a Full review |

  **Recommendation: A0 and H0.**

**How the work is split** (PROCESS.md §3, IMP-0072: a mechanism that needed two fix rounds is never batched):
- **This slice (S0244): the trim** (T1 + W1), with the `.part` clean-up (P1): one delete pass over one listing, under one lock.
- **A later slice: settling** (S1), before or within S-W2. Its own brief, Neighbours and red team.
- **No slice: the set-aside housekeeping** (A0, H0): stated limits in §3.2 and `trail_files`' docstring, written in this slice.
- BL-0410 is split to match the owner's answers (one row per slice; the stated limits closed in this slice).

## Decisions
- (pending the owner's answers to the policy options above)
