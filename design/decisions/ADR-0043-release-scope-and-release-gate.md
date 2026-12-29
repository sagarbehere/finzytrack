# ADR-0043: Release scope: exactly four capabilities are deferred; the release gate

This record decides what v0.4.0 may ship without, and the gate that must hold before release.

- **Status:** Accepted. Amended by ADR-0062 (2026-10-27): Share mode is cut, so it is no longer a release-blocking item. Amended by ADR-0064 (2026-10-27, applied in S0047): gate item 7's semaphore becomes the engine job queue. Note of 2026-10-29 (S0056): CAP-WS-TRUST becomes `deferred` (ADR-0040). Amended on 2026-12-03 (ADR-0072, S0215): scope cut to parity; gate items 1 and 3 without counts or a dogfood window.
- **Date:** 2026-10-24
- **Deciders:** owner
- **Area:** release, scope

## Context

Without a mark, any one of about 65 new features could hold the release. The final review proposed a longer "may follow in 0.4.x" list. The owner's steering is the shortest path to a releasable v0.4.0.

## Decision

(owner, 2026-10-24)
- **Every `planned` capability row in `design/capabilities.md` is release-blocking except exactly four**, deferred to after v0.4.0 (rows with status `deferred` or `cut`, e.g. the twelve deferred-by-decision rows of review:24 §17, were never in v0.4.0's scope):
  1. the workspace export/import archive (CAP-WS-EXPORT, CAP-WS-IMPORT);
  2. broker formats beyond CAS;
  3. the beta update channel (CAP-SET-UPDATE-CHANNEL beyond stable);
  4. Finzytrack AI mode (CAP-AI-FINZYTRACK). Bring-your-own providers and local models stay.
- **Release-blocking despite being proposed for deferral:** Share mode, Bring-in, the command palette and recents, partial dashboard runs and SQL over steps, reconcile-from-assistant and attach-intent, settling pending card alerts from a statement.
- Deferred rows stay in the map with this ADR; they are built if time allows and never hold a milestone exit.
- **Release gate** (release = merge `next` into `main`):
  1. every mutator promoted (ADR-0014); property and corpus suites green at 54k;
  2. the real-ledger write corpus run locally on copies of the owner's ledgers, with the oracle comparison and the D2 equivalence suite;
  3. a **4-week dogfood window** on real data, including one month-end reconciliation and one broker sync, with synchronous D2 reconciliation and zero mismatches;
  4. the upgrade matrix from v0.2.2: adoption of fixtures and real copies, run twice and interrupted mid-run; the old install byte-identical and still starting afterwards;
  5. packaged builds on the three platforms (ADR-0007) pass `--smoke-test` and an acceptance subset;
  6. legal advice on the licence and the bundle obtained and applied (ADR-0042);
  7. architecture checks green with no exemptions; every full load through the overlay and the semaphore; the 54k memory test;
  8. a mutation-score floor on `app/ledger` and `app/domain` (the floor is set by a later ADR from M1 data);
  9. release notes listing every capability removed relative to v0.2.2 with its ADR, the keys Finzytrack no longer writes, the downgrade comment-loss warning, and an upgrade recommendation. User docs ship from the docs branch `v0.4`.

## Alternatives considered and rejected

- **Everything blocks.** Rejected: the biggest lever on time to release.
- **The final review's longer deferral list.** Rejected beyond the four items; the rest is in scope.

## Consequences

- INV-27's export round-trip test needs the export/import archive; until it exists, INV-27 is enforced by the raw-folder round trip and the layout tests.

## Amendment (2026-10-27): Share mode cut (ADR-0062)

Owner: "Drop the coexistence policy; I approve the needed changes to INV-26 and ADR-0020. The rest of the pending work you have identified should be done." (2026-10-27, in session).
- **Share mode** leaves the list "Release-blocking despite being proposed for deferral": ADR-0062 removes it, and its capability row CAP-LEGACY-COEXIST is `cut`. Copy adoption (CAP-LEGACY-ADOPT) stays release-blocking. The four deferred capabilities and the release gate are unchanged; the gate's "upgrade matrix from v0.2.2" is adoption by Copy.

## References

review:F §2 item 3; review:21 §3 step 8; review:27 §0.1; ADR-0007, ADR-0014, ADR-0020, ADR-0034; INV-27.

## Amendment (2026-10-27): gate item 7 without the semaphore (ADR-0064)

Owner, on ADR-0064: "we go back to one engine doing one job at a time and massively simplify everything" (2026-10-27, in session). Applied in S0047 (convergence audit C19).
- **Superseded in gate item 7:** "every full load through the overlay and the semaphore". **Instead:** every full load runs inside an engine job, through the overlay or `load_file` behind the `LoadPolicy` (ADR-0010's load rule as amended), and engine jobs run one at a time. The rest of item 7 and of the gate is unchanged.

## Note (2026-10-29): the desktop trust prompt leaves v0.4.0 (ADR-0040)

Owner, 2026-10-29, in session: "I'd say, pause this feature. Mark it as something to be done later, and be done with it." (the full quote is in ADR-0040's amendment "no trust prompt on desktop in v0.4.0"). CAP-WS-TRUST, a release-blocking `planned` row until then, becomes `deferred` (not in v0.4.0's scope, blocks nothing). The four deferred `planned` capabilities and the release gate are unchanged.

## Amendment of 2026-12-03: parity scope and the gate without counts or a dogfood window (ADR-0072, S0215)
Owner, 2026-12-03, in session (ADR-0072 decisions 1-3): "v0.4.0 = v0.3's capabilities (switching ledgers included) without the review's findings. Anything beyond that (e.g. adopting folders, external ledgers, Locate, a hosted future) is deferred unless it fixes a finding or you ask for it in a vertical's design. The Query screen goes (the assistant replaces it; the SQL engine stays under dashboards and the assistant)." And: "v0.4.0 supports what v0.3 does (macOS, Windows, Linux, headless/self-hosted) at v0.3's level plus the fixes the review asked for (e.g. headless security). Extra depth beyond that (more Windows durability modes, drive-type detection, etc.) only if it fixes a finding or a user asks." And, on clearing writes: "your own daily use on your ledger, kept under git (so every write is a reviewable diff and reversible), replaces those counts and the window; the write-safety core and its tests stay unchanged." Answer: "Own use + git (Recommended)".
- **Scope.** "Every `planned` row is release-blocking" now reads over a map cut to parity: the rows beyond v0.3 that fix no finding and are not in roadmap §1's plan are `deferred`, and the Query screen's rows are `cut`, citing ADR-0072 (S0215; the list is in `design/journal/S0215-replan-records.md`). Three of this record's four deferred capabilities are now `deferred` rows too (the archive, CAP-WS-EXPORT and CAP-WS-IMPORT; the update channel, CAP-SET-UPDATE-CHANNEL, deferred with the updater; Finzytrack AI, CAP-AI-FINZYTRACK); broker formats beyond CAS (CAP-INV-POSITIONS-ADAPTERS) wait for the investments design pass. From the list "Release-blocking despite being proposed for deferral", Bring-in, the command palette and recents are deferred. Every other row new in v0.4 that fixes no finding and has no lane in roadmap §1 (partial dashboard runs, SQL over steps, reconcile-from-assistant and attach-intent among them) stays planned, noted "pending its lane's design pass (ADR-0072 decision 1)": that pass keeps it or defers it.
- **Gate item 1** reads "every mutator promoted (ADR-0014 as amended on 2026-12-03: on the owner's one-line approval when its full-rigour slice lands)"; there is no per-mutator count or waiting period.
- **Gate item 3** is replaced: the 4-week dogfood window, its month-end reconciliation, broker sync and zero-mismatch rule give way to the owner's own daily use on their ledger.
- **Unchanged:** gate items 2 and 4-9 (the real-ledger write corpus with the oracle and D2 suites; the upgrade matrix from v0.2.2 by Copy; packaged builds on the three platforms; legal advice; the architecture checks and the 54k memory test; the mutation-score floor; the release notes), and the property and corpus suites at 54k of item 1.

## Note (2026-12-17): settling pending card alerts leaves the release scope (S1502)
"Settling pending card alerts from a statement", listed above as release-blocking, is dropped by the owner's answer on the email import design (2026-12-15, Q10, on CAP-IMP-FX-PENDING's pending half: "Drop pending half (Recommended)"; Q2: "Always posted"): email alerts are always posted, so no card alert is pending (ADR-0027 and ADR-0026 amendments of 2026-12-17; `design/specs/verticals/A-email-import.md`). CAP-IMP-FX-PENDING's foreign-currency half stays release-blocking, in a later batch of lane A (Q6). Recorded by S1502; the rest of this ADR is unchanged.
