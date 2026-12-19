# ADR-0020: Legacy adoption: Copy by default, Share gated; the legacy install keeps working

This record decides how v0.4 brings in a v0.2.x or v0.3 install, and how it coexists with a legacy app on a shared ledger.

- **Status:** Accepted. Amended by ADR-0062 (2026-10-27): Share, the coexistence guard and the running-legacy-app banner are removed; Copy is the only mode. Amended on 2026-12-03 (ADR-0072, S0215): Copy adoption kept; retiring an install deferred.
- **Date:** 2026-10-24
- **Deciders:** owner
- **Area:** workspaces, lifecycle, data safety

## Context

Users jump from v0.2.x to v0.4.0, and the owner keeps running the old app alongside v0.4 for a while. The legacy app re-renders whole files on every save: it drops comments, bakes in lots, copies glob-included entries into the root (double counting) and persists plugin entries. It has no external-edit check.

## Decision

(owner, 2026-10-24)
- **v0.4 has its own app root** (its Tauri identifier dirs, ADR-0007) and treats a legacy `config/` + `data/` root as **input it reads but does not change** (INV-26). The legacy Windows root is never written.
- **Detection** probes the known roots (packaged location, a source checkout's `backend/`) **and** any folder the user picks with "Choose your old Finzytrack data folder", so a v0.3 install at a custom location is found. The probe is read-only. **Every open** of a path also runs the legacy-root probe (review:23 §6 step 0): a path under a known legacy root, or one a legacy `config.yaml` points to, never gets an in-place `.finzytrack/`; the user is offered Copy (or gated Share), and the legacy guard attaches to whichever path is taken.
- **Plan (pure, shown in full, gate-class):** the legacy active ledger becomes workspace 1; other root ledgers are offered as checkboxes, off by default; the old demo ledger is never adopted. For each ledger one choice:
  - **Copy (default):** a new portable workspace folder; the ledger set is copied (root, includes, sidecar, documents into `<folder>/documents/`). Copy reads the sources under every legacy lock and checks that the copy loads the same as the source. Refused with a reason when an include resolves outside the root's folder.
  - **Share (advanced):** a workspace with an external-ledger reference to the legacy ledger; both apps write the same file. **Refused or gated with an explicit warning** for ledgers with a glob include or an entry-synthesizing plugin.
- **Tool state is always copied** into each workspace's `.finzytrack/`: rules (with the secret names they use), dashboards (read at their old format, upgraded lazily), themes, workspace settings. App-level keys go to `app/settings.yaml`. Legacy secrets are split per workspace; the AI key goes to `app/secrets/app.env`. Legacy OFX mappings are input for a later, consented ledger-metadata step (ADR-0027).
- **No legacy ledger file is written by adoption.** Re-importing settings later is deferred (CAP-LEGACY-REIMPORT).
- **Coexistence guard on Share workspaces:** take every recorded legacy `data/.write.lock` with the legacy primitive (ADR-0005), timeout ≥ 30 s with a status, then v0.4's own per-file locks; run the full extended fingerprint under the locks; detect a running legacy app on the same ledger and show a banner (a notice, not read-only mode); after an external rewrite, compare entry multisets and report double counting or plugin-shaped entries with the path to the legacy app's own backup, **never repair**.
- Entries v0.4 creates have no legacy `id`, so the legacy app cannot edit them.
- **Downgrade note** in the release notes and user docs: going back is safe only for single-file ledgers without plugins, and formatting is lost.

## Alternatives considered and rejected

- **In-place migration of the legacy root.** Rejected: the old app must keep working (INV-26).
- **Share by default.** Rejected: a legacy save double-counts glob ledgers and accumulates plugin entries, and same-transaction edits are lost.
- **Read-only mode while a legacy app runs.** Rejected: the damage happens when the old app writes, whether or not v0.4 runs.

## Consequences

- An adoption corpus test checks that `config/`, `data/ledger.db*`, backups, sessions and non-shared ledgers are byte-identical after adoption and a v0.4 session; a lock-interleaving test runs against the packaged v0.2.2 build on three OSes.
- A copied workspace is portable, so it can later move to hosted mode by Export/Import.

## Amendment (2026-10-27): Share and the coexistence guard removed (ADR-0062)

Owner: "Drop the coexistence policy; I approve the needed changes to INV-26 and ADR-0020. The rest of the pending work you have identified should be done." (2026-10-27, in session).
- **Removed:** the **Share (advanced)** choice; the **coexistence guard on Share workspaces** (the ≥ 30 s legacy-lock waits, the running-legacy-app banner, the after-rewrite multiset report); "the legacy guard attaches to whichever path is taken"; the lock-interleaving test against the packaged v0.2.2 build in Consequences.
- **Copy is the only mode.** A path the legacy-root probe matches is offered Copy only: neither an in-place `.finzytrack/` nor an external-ledger reference (ADR-0017), which was Share's form.
- **Copy's read under the legacy lock** becomes one non-blocking try of the `data/.write.lock` of every legacy install whose config names the ledger set, with the legacy primitive: free means v0.4 holds it while it reads the sources; absent means the lock file must still be absent, and the sources unchanged, after the read; held, or any error, means the copy is refused with "Quit the old Finzytrack first" and nothing is written (fail closed). v0.4 opens the lock file read-only, only if it exists, and never creates it, so nothing under the legacy root is written (INV-26 as amended).
- **Unchanged:** the rest of this ADR: v0.4's own app root, the read-only detection and the every-open probe, the plan, tool state copied, no legacy ledger file written, entries without a legacy `id`, the downgrade note, the adoption corpus test, and the rejection of read-only mode while a legacy app runs.

## References

review:23 §4.5, §4.6, §7.3 Q5; review:21 §3 step 7; review:F steering 3; ADR-0005, ADR-0007, ADR-0017, ADR-0027, ADR-0062; INV-26; CAP-LEGACY-ADOPT, CAP-LEGACY-COEXIST, CAP-LEGACY-REIMPORT.

## Amendment of 2026-12-03: kept at parity (ADR-0072, S0215)
Owner, 2026-12-03, in session (ADR-0072 decision 1): "v0.4.0 = v0.3's capabilities (switching ledgers included) without the review's findings. Anything beyond that (e.g. adopting folders, external ledgers, Locate, a hosted future) is deferred unless it fixes a finding or you ask for it in a vertical's design. The Query screen goes (the assistant replaces it; the SQL engine stays under dashboards and the assistant)."
- **Kept:** Copy adoption of a v0.2/v0.3 install stays planned. It is how a v0.3 user reaches v0.4.0 with their ledgers, rules and dashboards, and ADR-0043's gate item 4 (the upgrade matrix) and INV-26 need it; it is parity, not new scope.
- **Deferred past v0.4.0:** retiring a legacy install so that its ledgers open in place or as an external reference (ADR-0062 amendment, BL-0101), since in-place adoption and external references are deferred (ADR-0017 amendment of this date). Re-importing settings later stays deferred (CAP-LEGACY-REIMPORT).
- **Unchanged:** the rest of this record as amended by ADR-0062.

## Amendment of 2026-12-18: moving from 0.2/0.3 is a docs page (L-Workspaces)
Owner, 2026-12-17, in session: "If you can find a way where users can follow a doc and do it, don't bother writing code for it"; Q2 "Doc only"; F1 "Doc only, as picked". Recorded by S1026 with the L-Workspaces design.
- **Cut:** detection (the known roots, "Choose your old Finzytrack data folder", the legacy-root probe on every open of a path), the plan, the tool-state copy (rules, dashboards, themes, workspace settings, the secrets split, the OFX mappings), and the copy's try of the legacy lock (ADR-0062 as amended). In their place: the docs page "Moving from an older version of Finzytrack" and Open your ledger…, which copies one ledger set into a new workspace.
- **Superseded:** "Refused with a reason when an include resolves outside the root's folder": outside files are copied under `outside/` (S0081, the owner's decision 3 of 2026-11-07, "Copy them in"); documents per ADR-0017's amendment of 2026-12-18.
- **Kept:** v0.4's own app root; a legacy ledger comes in only by Copy; the copy only reads; the downgrade note. ADR-0043's gate item 4 is met by copy in (INV-26's corpus test).
