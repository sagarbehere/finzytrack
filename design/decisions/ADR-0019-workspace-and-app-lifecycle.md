# ADR-0019: App and workspace lifecycle: assess, plan, never write newer

This record decides how the app boots, opens workspaces, sets up new ones and migrates their formats.

- **Status:** Accepted. Amended by ADR-0063 (2026-10-27): every unfinished save is recovered before any workspace opens, with a `RECOVERY_BLOCKED` phase; opening a workspace while another is open is a switch. Amended by ADR-0063's amendment of 2026-11-29 (S0180, BL-0257): `RECOVERY_BLOCKED` blocks the open of the journal's own workspace (also moved or copied), not a workspace only because a file of its ledger set is named by another workspace's journal (this record's "a file of this workspace's ledger set is named by a journal that could not be recovered"). Amended 2026-11-29 (S0183, BL-0341): `assess_app` gains `APP_CONFIG_UNREADABLE`. Amended on 2026-12-03 (ADR-0072, S0215): plain-folder adoption, the archive import and Locate are deferred. Amended on 2026-12-14 (S0335): when a dashboard or theme file is pristine; the widget library leaves the content packs. Amended on 2026-12-26 (S1036): no startup migration gate in v0.4.0; the migration framework and the upgrade phases come with the first format change.
- **Date:** 2026-10-24
- **Deciders:** owner
- **Area:** lifecycle, migrations

## Context

v0.3 had no model of the install: seven mechanisms derived the same facts, the setup wizard could overwrite an existing ledger, boot silently created an empty ledger when the configured file was missing, and lifecycle backups were best-effort (review:15).

## Decision

(owner, 2026-10-24)
- **Two pure assessments.** `assess_app` runs eagerly at boot: `RECOVERING`, `APP_CONFIG_INVALID`, `NEWER_APP_STATE`, `APP_UPGRADE_PENDING`, `NO_WORKSPACE`, `APP_READY`. `assess_workspace` runs lazily on open: `RECOVERING`, `WS_CONFIG_INVALID`, `LEDGER_UNAVAILABLE`, `NEWER_WORKSPACE`, `UPGRADE_PENDING`, `READY` (sub-state `WARMING`).
- `GET /api/boot` answers before the app is ready; the API answers "not ready" until it is. `NO_WORKSPACE` shows the Welcome screen (Create, Open, Import, Try the demo); a failed last workspace shows Welcome with a banner. **Never an auto-created ledger.** A missing ledger is `LEDGER_UNAVAILABLE` with Retry / Locate / Stay / Forget (INV-29).
- **Setup is a plan:** `plan_create_workspace`, `plan_adopt_workspace`, `plan_import_workspace` are pure, show every file to be written, never overwrite, apply with a backup, then open through the normal path. There is no hot-reload and no wizard-only service state.
- **No backup, no write** for every lifecycle step.
- **One migration framework** for every user-owned artifact (recipes, rules, config, ledger-metadata moves): declarative, idempotent, dry-runnable, backed up, with per-artifact version stamps. Lossless steps run automatically with an "Upgraded — undo" notice; semantic or ledger-writing steps need consent. Runs use apply-then-record (ADR-0012).
- **App-level artifacts migrate eagerly at boot; workspace artifacts migrate lazily**, only on the user's next save or on consent, never on open (INV-30).
- **Never write a format newer than this app understands, per workspace** (INV-17). A workspace or app state from a newer app is refused with "restore backup of run X". A newer-format dashboard or rule file is read-only. A step that raises `min_reader` is gate-class (consent).
- **Content packs** (widget library, seed dashboards, rule templates, themes, demo) are versioned and read-only. A file whose bytes equal any shipped version counts as pristine.
- Hosted provisioning is not built (ADR-0041).

## Alternatives considered and rejected

- **Services built before the wizard and hot-reloaded into its result** (legacy). Rejected: stale values and divergent paths.
- **Eager migrations on open.** Rejected: synced folders on two machines would get conflicted copies; unreachable workspaces; slower boots.
- **Downgrade support or read-only mode for newer workspaces.** Rejected as standard: refuse and offer restore (read-only only if it turns out cheap).

## Consequences

- Boot, workspace open, lifecycle run and sidecar are statecharts with exhaustive tests (ARCHITECTURE §7).
- The version-independent restore format (ADR-0012) lets any later version restore an earlier run.

## Amendment (2026-10-27): recovery before any open; the switch (ADR-0063)

Owner: "1. Yes to forbidding two workspaces sharing a file. If it'll help we can simplify further: No sharing anywhere, no multiple instances of Finzytrack anywhere. Period. Finzytrack is just about one instance, working with one workspace at a time." (2026-10-27, in session; the full quote is in ADR-0063). Details marked "(agent)" are ADR-0063's. Owner, approving the recovery rule: "Yes, write both into the hand-off and give me the prompt" (2026-10-27, in session, relayed by the orchestrator).
- **Before any workspace opens** (boot, and every switch after the current workspace has closed), every unfinished save in the app is recovered (ADR-0012 amendment, ADR-0063 decision 2). This runs while no workspace is open.
- `assess_workspace` gains one phase (agent: the name): **`RECOVERY_BLOCKED {path, workspace}`**: a file of this workspace's ledger set is named by a journal that could not be recovered, or the journal is this workspace's own, or its file list cannot be read. It is refused like the other failed phases, records nothing (INV-29), and offers Retry, Stay (or Back after a switch has closed the previous workspace) and "Keep the files as they are now", which drops the unfinished save's journal and writes nothing to the ledger files (owner: "Yes, I agree with the keep the files as they are now way out.", 2026-10-27, relayed by the orchestrator). It also applies to the journal's own workspace and to its folder opened by Locate or "Open folder…" (INV-32). The test copy and Copy adoption refuse with the same code when a source file is named by such a journal.
- Opening a workspace while another is open is a switch (ADR-0018 amendment, ADR-0063 decision 1): assess the target, quiesce and close the current one, recover every unfinished save, then the normal open path. A failed open after the close offers Back to the previous workspace.
- `LEDGER_UNAVAILABLE`'s options (Retry / Locate / Stay / Forget) stay. Forget removes the row and keeps any journal in `local/`; a Locate opens the new folder through the same check, so a workspace with an unresolved journal reaches `RECOVERY_BLOCKED` there (ADR-0063).
- **Unchanged:** the rest of this ADR.

## Amendment (2026-11-29): `APP_CONFIG_UNREADABLE` (S0183)

Owner: "Keep it, note in ADR-0019 (Recommended)" (2026-11-29, in session, relayed by the coordinator), on the option "Keep APP_CONFIG_UNREADABLE as its own state and add a one-line amendment to ADR-0019 naming it (as was done for RECOVERY_BLOCKED). Its text never claims the file is damaged when it simply couldn't be read."
- `assess_app` gains one phase (agent: the name): **`APP_CONFIG_UNREADABLE {path, errno}`**: the system refused to read an app-level file (today the workspace registry `workspaces.json`: a permission, an I/O error). Like `APP_CONFIG_INVALID` and `NEWER_APP_STATE`, no workspace opens and the file is never written; its next step is to check the file's permissions or the disk, then open Finzytrack again.
- **Unchanged:** the rest of this ADR.


## Amendment (2026-12-01): no open reaches WARMING (S0205)

A consequence of ADR-0015's amendment of 2026-12-01 (the owner's "W1: refuse the open (Recommended)"); this record's decision text is unchanged. The assessment's `WARMING` is not reached by an open since S0205: an open whose mirror could not be published is refused (`WORKSPACE_NOT_OPENED {not_prepared}`), so an open ends `READY` or refused.

## References

review:15 §1–§4; review:23 §4.1–§4.3; review:25 §7, §9.7; ADR-0012, ADR-0017, ADR-0022, ADR-0041; INV-16, INV-17, INV-29, INV-30; CAP-DATA-BOOT, CAP-DATA-NEWER-REFUSE, CAP-WS-CREATE, CAP-WS-UNAVAILABLE; ADR-0063.

## Amendment of 2026-12-03: the parts beyond parity are deferred (ADR-0072, S0215)
Owner, 2026-12-03, in session (ADR-0072 decision 1): "v0.4.0 = v0.3's capabilities (switching ledgers included) without the review's findings. Anything beyond that (e.g. adopting folders, external ledgers, Locate, a hosted future) is deferred unless it fixes a finding or you ask for it in a vertical's design. The Query screen goes (the assistant replaces it; the SQL engine stays under dashboards and the assistant)."
- **Deferred past v0.4.0:** `plan_adopt_workspace` for a plain folder (BL-0371) and `plan_import_workspace` (the archive, CAP-WS-IMPORT, already outside v0.4.0 by ADR-0043); Locate in `LEDGER_UNAVAILABLE`'s options and in the `RECOVERY_BLOCKED` screens (BL-0102, BL-0333, BL-0342).
- **Unchanged:** the two assessments and their phases, never an auto-created ledger, setup as a plan, no backup no write, the migration framework, never write newer (INV-17), and `LEDGER_UNAVAILABLE`'s Retry, Stay and Forget.

## Amendment (2026-12-14): when a dashboard or theme file is pristine (S0335)

Owner, 2026-12-14, in session, during Lane B's B-core design (`design/specs/verticals/B-dashboards-core.md` B.10, B.17). Asked whether a dashboard file that 0.3's editor re-saved with other spacing should still count as unchanged, the owner first asked "I'm worried about edge cases in b's comparison. How realistic is this worry?"; the orchestrator narrowed the option to (b′) below, and the owner answered **"b"**; asked whether shipped themes follow the same comparison or keep exact bytes: **"Apply the same narrowed comparison to themes"**.
- **The rule.** A workspace dashboard or theme file counts as pristine (unchanged) when, parsed as JSON as written, before any upgrade, it equals a shipped version ignoring only whitespace and the order of keys in an object. Numbers are compared as their written text (`1.10` and `1.1` differ), strings exactly (no Unicode normalising), list order is kept, a key written twice makes the file edited, and a file that does not parse is edited. No upgrade runs in the comparison, so two version 2 files that upgrade to one version 3 document are never judged equal.
- **What it decides, and what it never does.** A pristine judgement chooses only which version is served (the current shipped one) and that the file is not shown as edited; the user's file is never deleted or rewritten because of it, and stays on disk byte for byte until the person saves, reverts or deletes. The copy from Finzytrack 0.2 or 0.3 skips a file that is pristine by the same rule.
- **The shipped manifest** of the dashboards and themes pack carries, for each shipped id, its versions with the hashes of their bytes and of their canonical text (keys sorted, no whitespace, numbers as written).
- **The other content packs** (rule templates, demo) keep the bytes rule above. The widget library leaves the list (cut by ADR-0029's amendment of 2026-12-14).
- **Unchanged:** the rest of this record.

## Amendment (2026-12-26): no startup migration gate in v0.4.0; the framework comes with the first format change (S1036)

Owner, 2026-12-26, question dialog, on the Platform and shell design (`design/specs/platform-shell.md` §0 Q4 and §4): "A: Cut it (Rec.)". The option read: "Cut it; build the migration framework and gate with the first format change in a v0.4.x."
- **Why.** Every versioned file v0.4.0 keeps was checked in code (`platform-shell.md` §4: the workspace manifest and registry, the save journal, the trail, transaction drafts, the AI app keys and switch, sessions, undo records, the bridge's run file, the paging cursor, the mirror's query surface): each is a first format, is read by version in place, refuses a newer one (INV-17), or is a cache rebuilt (ADR-0015). v0.3's two gate tasks are replaced: dashboards upgrade in memory and are written on the next save (CAP-DATA-RECIPE-MIGRATION, B-core A.2), and a newer shipped dashboard is offered on that dashboard (B-core A.3; this record's amendment of 2026-12-14). The one ledger reclassification once planned, ISO codes as cash (CAP-DATA-CURRENCY-UPGRADE, review:11 Q3), is a read rule applied at every mirror build (`commodities.is_currency`, ADR-0025 amendment of 2026-11-08), which rewrites no ledger byte, so it needs no gate either. Nothing in v0.4.0 needs a consented migration, and a framework designed before its first real migration is designed blind.
- **Deferred past v0.4.0, to the first format change that needs one:** the one migration framework (this record's decision; L10-10), the startup gate's dialog (BL-0349), and the phases `APP_UPGRADE_PENDING` and `UPGRADE_PENDING`, which the code's `AppPhase` (`app.boot.core`) does not have. CAP-NOTIFY-STARTUP is `cut` (its notice half is the notice band and the dashboards' own notices).
- **Rejected:** building the framework and the gate now with no task to run (about 2-3 agent days for a mechanism with no consumer); keeping the row planned and deciding later (a release-blocking row with nothing to build).
- **Unchanged:** never write newer (INV-17); opening never writes (INV-30); workspace artifacts are upgraded lazily, on the next save (the dashboards' own upgrade); the two assessments' other phases.
