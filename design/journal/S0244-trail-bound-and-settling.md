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
- **The bound: T1** (owner, 2026-12-05, in session, relayed by the orchestrator: "1000 changes, 256 MB (Recommended)"): the newest 1000 changes and at most 256 MB, two settings (`trail.TrailPolicy`, `max_bytes` 256,000,000 like `PlanPolicy`'s decimal bytes); the first design's "or 365 days, whichever keeps more" is gone (shared-layer §3.2 and §10's table amended).
- **Settling: S0 now, S1 as its own Full slice right before S-W2** (owner: "Just before S-W2 (Recommended)"): BL-0423, with F-C, F-D, F-E, F-F and S1's rule. F-C ("an `unknown` ending writes no outcome record") belongs to that slice: S0238's choice to write it was the agent's, not the owner's, so it needs no owner question (the orchestrator).
- **Set-aside: A0 + H0** (owner: "Never trim, state both (Recommended)"): the set-aside folder is never trimmed; S0240 round 5's DS5 F1 (an empty folder left by a failed move) and V5 F2 (a mode-000 folder at a record's name told passing) are stated limits in shared-layer §3.2 and `trail_files`' docstring; BL-0410's must-do lines closed with those words.
- **When: W1** (the orchestrator): the trim runs at the first save of each session in a workspace, inside numbering's read, under the trail's lock; it deletes only changes of earlier sessions (F-A cannot happen). Stated: within one session the trail may pass the bound by that session's own changes.
- **`.part`: P1** (the orchestrator): the trim removes leftover `<change_id>.pending.json.part` / `.outcome.json.part` in the same listing under the same lock; no other name.
- **"This session" is told by the save's record name, not by memory** (agent): numbering reads the trail again in a session when the memory forgot the workspace's place (more than `MAX_SEQS` 64 workspaces); W1 alone would then trim this session's changes. A change whose pending record's `journal_tag` starts with `<this session>-` is never deleted (session ids are `[a-z0-9_]` hex, so the `-` ends the session part; a session whose id only starts alike is another: `test_a_session_whose_name_only_starts_alike_is_another_session`).
- **The trim never runs on a trail not read whole** (agent, the orchestrator's "decide and state"): a pending or outcome record that cannot be read (damaged or passing), an outcome alone, or a review marker that cannot be told stops the whole trim (and its `.part` clean-up), logged `trail.not_trimmed` (`not_whole`); the list already refuses such a trail and offers the set-aside. Simpler than skipping such changes, and no kept change is left behind a hole of deleted older ones.
- **Kept changes are the newest run** (agent): the newest change is always kept; then changes are kept newest first while both bounds hold, and at the first that does not fit every older one goes, so every kept change has every later change beside it (S-W2's undo maps a change through the later records) and a small change behind a large one is not kept.
- **The order across a power loss (F-B)** (agent; the orchestrator's must): outcomes and review markers of every trimmed change are unlinked, the folder is synced, then the pending records, then a final sync; any failure before the pending records go (an unlink other than "not there", the sync) raises and deletes no pending record. Syncs happen only when something was deleted (no write at all when nothing is due).
- **The records are not read again before they go** (agent): the scan read them whole a moment before under the same lock (every record write and set-aside move holds it), and nothing but Finzytrack writes in its app folder (ADR-0062); a re-read would add a second full read to the first save of a session.
- **The trim never refuses a save** (agent): a `TrailUnavailableError` from it is logged (`trail.not_trimmed`, `failed`, the errno's name) and the save goes on; any other exception is a bug and refuses the save like every bug before the pending record (`TRAIL_UNAVAILABLE`, nothing saved, fail closed).
- **Two new log events** (agent): `trail.trimmed` (info: `changes`, `parts` counts) and `trail.not_trimmed` (warning: `why`, `errno`); no id, path or text.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- **Checks that accept, tag or refuse, each with its must-not-pass test:**
  - the policy (`TrailPolicy.__post_init__`: no bound that keeps nothing): `test_a_bound_that_keeps_nothing_is_refused`; defaults `test_the_defaults_are_the_owners_1000_changes_and_256_mb`, `test_the_bound_is_the_owners_by_default`;
  - what is whole (`trim_facts`): `test_what_the_trim_knows_of_a_change` (8 states: a damaged or passing pending or outcome, an outcome alone and a marker that cannot be told are not whole);
  - the choice (`trimmed`): not whole → nothing (`test_a_trail_not_read_whole_is_never_trimmed`), the count and byte bounds at their edges (`test_the_newest_changes_by_place_are_kept_and_the_older_deleted_oldest_first`, `test_the_bytes_kept_never_pass_the_bound` at 19/20/21/29/30), the newest always (`test_the_newest_change_is_always_kept_whatever_its_size`), the newest run (`test_the_kept_changes_are_the_newest_run_never_an_older_one_past_a_gap`), the place and never the id (`..._oldest_first`, `test_equal_places_are_ordered_by_change_id`), never this session (`test_a_change_of_this_session_is_never_deleted`, `test_a_session_whose_name_only_starts_alike_is_another_session`); within the bound nothing (`test_within_the_bound_nothing_is_deleted`, must pass);
  - the deletes (`TrailFiles.trim`): only the named changes' files and nothing else, `set-aside/` untouched (`test_the_trim_deletes_every_file_of_the_named_changes_and_nothing_else`), the order with the sync between (`test_outcomes_and_markers_go_then_the_folder_is_synced_then_the_pending_records`), a failure before the pending records deletes none of them (`test_a_failure_before_the_pending_records_go_deletes_no_pending_record`: an outcome's or a marker's removal, the sync), a stop while they go leaves pending records alone (`test_a_stop_while_the_pending_records_go_leaves_pending_records_alone_never_an_outcome`), only our `.part` names (`test_leftover_record_parts_go_and_nothing_else_named_part`: 5 foreign shapes and a folder kept), a name that is not a change id (`test_a_name_that_is_not_a_change_id_is_never_deleted`, 5), no write when nothing is due (`test_with_nothing_to_delete_the_trim_writes_nothing`), a missing folder, a link at it, a failed listing (3 tests), a change gone meanwhile (`test_a_change_gone_meanwhile_is_no_failure`), sizes (`test_the_scan_tells_each_changes_size_in_bytes`);
  - the wiring (`_highest_seq`, `_trim`): the first save trims under the lock (`test_the_first_save_of_a_session_trims_the_earlier_sessions_changes_past_the_bound`), once a session (`test_later_saves_of_the_session_do_not_trim_again`), F-A with a re-read (`test_a_change_of_this_session_is_never_trimmed_even_when_the_place_is_read_again`: the repeat apply answers `applied`), a trimmed id not found (`test_a_trimmed_change_is_not_found_never_not_applied`), a damaged outcome stops the trim, not the save (`test_a_trail_with_a_damaged_outcome_is_not_trimmed_and_the_save_goes_on`), a failed trim never stops the save (`test_a_trim_that_fails_never_stops_the_save`), numbering refused trims nothing (`test_numbering_refused_trims_nothing`), and on disk the list stays whole and ordered and the `.part` goes (`test_the_trim_on_disk_keeps_the_list_whole_and_in_order`).
- **Self-mutation** (plan `s0244/plan.toml` in the session scratchpad; the checks guard the trail's outcomes and decide what is deleted): 22 tried, 21 killed. Survivor `ids-unchecked` (the adapter's change-id check dropped): the listing check alone held for every bad id the test tried; a bare `x` with `x.pending.json` in the folder now kills it (`test_a_name_that_is_not_a_change_id_is_never_deleted[x]`; `s0244/survivor.toml`, killed).
- **Fails on the base** (303181f0's `backend/`, `contracts/`, `design/` from `git archive`, the two test files copied in, `PYTHONPATH` at the extracted `src`): `tests/platform/test_trail_trim.py` and `tests/workspaces/test_applies.py` fail at collection (`ImportError: cannot import name 'TrailPolicy'`).
- **Population:** every state of a scanned change the trim can meet (pending: record, damaged, passing, none; outcome: record, damaged, passing, none; marker: file, none, cannot tell) through `trim_facts` (8 cases cover each "not whole" cause and both whole shapes); every caller of `TrailStore` (`WorkspaceApplies`: numbering, list, get, set-aside; the trim is called only from numbering) by pyright on the protocol; every name kind in the activity folder (record, marker, our `.part`, foreign `.part`, foreign file, `set-aside/`) in the adapter tests.
- **Dependencies added:** none.
- **Doc impact done:** shared-layer §3.2 (Bound as decided and built, settling deferred to BL-0423 with its findings, the set-aside's stated limits, the `.part` limit), §8 row 7, §10's table; backlog BL-0410 (narrowed, `in-progress`), BL-0423 (new), BL-0013's pointer; INV-13's "Enforced by"; CAP-AI-PROPOSALS' note; ARCHITECTURE §2.2 tree; the docstrings of `trail`, `trail_files`, `applies`, `changes.activity`. No user docs (nothing promoted; Activity is S-U2's).
- **Stated limits:** within one session the trail may pass the bound by that session's own changes; a list or `changes.get` reading a change while the trim deletes it may see its pending record alone (`unknown`) for that moment; a damaged record stops the trim until it is set aside; a damaged record's bytes do not count toward the size bound; a crashed change stays `unknown` until BL-0423; the set-aside folder is never trimmed, with S0240 round 5's two leftovers (owner's words).

## Verifier
- Round 1, head 7d72eb4a (range 303181f0..7d72eb4a): verifier PASS WITH FINDINGS (13 of its own mutants, all killed; the trim adds at most 0.1 s to a session's first save); data-safety red team PASS, no High or Medium. Every fix is tests or docs only, so no fresh round (PROCESS.md §3, review budget).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V1 | Medium | c | No test held a read racing the trim to "pending alone or nothing, never an outcome alone" (the mutant "the scan reads the outcome first" lived). The verifier's test adopted, `test_a_scan_racing_the_trim_never_reads_an_outcome_alone`, plus `test_a_read_racing_the_trim_never_reads_an_outcome_alone` (`tests/platform/test_trim_race.py`), `test_after_a_trim_the_outside_rule_holds_over_the_changes_kept` and `test_the_byte_bound_trims_at_the_first_save_too`; mutants `scan-outcome-first`, `read-outcome-first`, `fake-byte-bound-ignored` killed (`s0244/r1.toml`). |
| V2 | Low | d | §3.3 did not say what "undo everything since <time>" does past the bound: it undoes only the changes still kept (stated in §3.3). |
| DS A8 | Low | d/e | A review marker that cannot be told stops every later trim, and the set-aside never moves a lone marker; §3.2 called such trails "the set-aside's". Corrected in §3.2 and `trail`'s docstring, and stated beside the set-aside limits (another program or a disk fault in the app folder, ADR-0062; the owner's "Never trim, state both" family). No product change. The line "a damaged record's bytes do not count toward the size bound" is kept (true, and harmless). |

## Golden changes
- none.

## Retro
- Build about 150 min (the trim, the adapter, the wiring, 2 test files, docs; the hand-off session's start is not in git), fix about 30 min (tests and docs), 1 verifier round with the data-safety red team, findings 0H/1M/2L. Cheaper gate: the brief's Neighbours named "a list racing a trim reads pending alone or nothing" but no test pinned the reader's order, which one line in the hand-off list ("each stated race has its test") would have caught. Process checks: mutants 1 catch (`ids-unchecked`, round 0) / 0 false positives, meta-tests 0 / 0, check_invariants 0 / 0, check_capabilities 0 / 0, generated 0 / 0, push gate 0 / 0.
- For the owner's daily batch: S0244 landed in one review round. The activity list now keeps the newest 1000 changes and at most 256 MB, trimmed at the first save of each session; settling a crashed change is BL-0423, just before S-W2.

