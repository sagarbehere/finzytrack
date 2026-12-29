# Decision records (ADRs)

This folder holds the architecture decision records of Finzytrack v0.4: why the system is the way it is.

## How to read and change them

- **One decision per file**, named `ADR-NNNN-<kebab-title>.md`. Numbers are never reused or renumbered.
- **Append-only.** A decided ADR is not edited away. A new decision **supersedes** an old one explicitly: the new ADR says "Supersedes ADR-nnnn", and the old one gets one status line "Superseded by ADR-mmmm". Typos and broken links may be fixed in place.
- **Status values:** `Proposed` (written, waiting for a named event or person), `Accepted`, `Superseded by ADR-nnnn`, `Retired`.
- **Deciders:** `owner` for decisions the owner made (marked "(owner, 2026-10-24)" in the text), `agent` for choices an agent made within the decided design. A change that hits the escalation rubric (`design/process/PROCESS.md`) needs the owner.
- **Citations:** ADRs cite invariants (`INV-nn`, `design/INVARIANTS.md`), principles (`EP-nn`, `design/ENGINEERING.md`), capability rows (`CAP-…`, `design/capabilities.md`) and the private review archive as `review:<doc> §<section>` (for example `review:D1 §13.1`). Evidence stays in that archive and is cited by ID only.
- **Code that looks surprising** carries a short `ADR-nnnn` reference; a check verifies that every referenced ADR exists.
- ADR-0001 to ADR-0050 were migrated on 2026-10-24 from the decided review documents (the consolidated lens documents, the write-path design, the rewrite decision, demo and packaging, workspaces, architecture, engineering principles, ledger metadata, and the final review's owner decisions). They record decisions as decided; they do not reopen them.

## Index

| ID | Title | Status | Date | Area |
|---|---|---|---|---|
| [ADR-0001](ADR-0001-adopt-the-development-process.md) | Adopt the development process | Accepted | 2026-10-24 | process |
| [ADR-0002](ADR-0002-greenfield-rebuild-on-next.md) | Greenfield rebuild on `next`; v0.3.0 is a tag only | Accepted | 2026-10-24 | repository, release |
| [ADR-0003](ADR-0003-workspace-invariant-numbering.md) | Workspace invariants are numbered INV-28–31 | Accepted | 2026-10-24 | process, invariants |
| [ADR-0004](ADR-0004-python-3-13-and-beancount-3-2-0.md) | Python 3.13 and Beancount 3.2.0 are pinned for v0.4.0 | Accepted; amended 2026-12-03 (Beancount 3.2.3, Python 3.13 kept) | 2026-10-24 | stack |
| [ADR-0005](ADR-0005-portalocker-3-2-0-pinned.md) | portalocker 3.2.0 is pinned on purpose | Accepted; amended by ADR-0062 | 2026-10-24 | stack, data safety |
| [ADR-0006](ADR-0006-frontend-framework-react-pending-s13.md) | Frontend framework: React, conditional on spike S13 | Superseded by ADR-0053 | 2026-10-24 | frontend, stack |
| [ADR-0007](ADR-0007-tauri-2-desktop-shell.md) | Tauri 2 desktop shell with a Python sidecar | Accepted; amended 2026-12-03 by ADR-0072 (S0215); its LAN-guard line follows ADR-0040's amendment of 2026-12-18 (S1026) | 2026-10-24 | desktop, release |
| [ADR-0008](ADR-0008-write-safety-contract.md) | Every ledger write passes the write-safety contract | Accepted; amended by ADR-0064 and S0047 (parse cache); step 3's refusal and the re-check's hold on the next save superseded by ADR-0067; parts superseded by ADR-0068; note 2026-11-28 (S0167: no per-run plan-id prefix) | 2026-10-24 | write path, data safety |
| [ADR-0009](ADR-0009-fava-style-source-splicing.md) | Fava-style source splicing; mutators are edit producers | Accepted; amended 2026-11-28 (S0167: a metadata line is a spliced whole-entry replace) | 2026-10-24 | write path |
| [ADR-0010](ADR-0010-overlay-load-with-load-policy.md) | Validate candidate text with an overlay load (D2), behind a LoadPolicy | Accepted; amended by ADR-0064; note by S0056 (desktop loads in full); guardrail 3's gate superseded by ADR-0067; parts superseded by ADR-0068 | 2026-10-24 | write path, ledger |
| [ADR-0011](ADR-0011-no-resident-ledger.md) | No resident ledger; bounded memory and serialized writes | Accepted; amended by ADR-0064; parts superseded by ADR-0068 | 2026-10-24 | backend, performance, memory |
| [ADR-0012](ADR-0012-write-intent-journal-and-recovery.md) | Write-intent journal and one recovery spec | Accepted; amended by ADR-0063, ADR-0064; parts superseded by ADR-0068; amended 2026-12-03 by ADR-0072 (S0215) | 2026-10-24 | write path, data safety, lifecycle |
| [ADR-0013](ADR-0013-atomic-swap-replace.md) | Replace by atomic swap; the external-editor race is accepted with detection | Accepted; parts superseded by ADR-0068 | 2026-10-24 | write path, data safety |
| [ADR-0014](ADR-0014-mutator-promotion-and-clearance.md) | Mutator promotion, clearance by kind of edit, and the old app as oracle | Accepted; amended 2026-12-03 by ADR-0072 (S0215) | 2026-10-24 | write path, process |
| [ADR-0015](ADR-0015-mirror-rebuildable-cache-atomic-publish.md) | The mirror is a rebuildable cache, published atomically | Accepted | 2026-10-24 | mirror, data safety |
| [ADR-0016](ADR-0016-sqlite-only-query-engine.md) | SQLite is the only query engine, behind one hardened QueryRunner | Accepted | 2026-10-24 | mirror, recipes, security |
| [ADR-0017](ADR-0017-the-folder-is-the-workspace.md) | The folder is the workspace; state placement | Accepted; amended 2026-12-03 by ADR-0072 (S0215); amended 2026-12-18 by L-Workspaces (documents, a Finder copy, the test copy's named list; S1026) | 2026-10-24 | workspaces, state placement |
| [ADR-0018](ADR-0018-workspace-addressed-api.md) | The API is workspace-addressed; there is no server-side active workspace | Accepted; amended by ADR-0063 | 2026-10-24 | API, workspaces |
| [ADR-0019](ADR-0019-workspace-and-app-lifecycle.md) | App and workspace lifecycle: assess, plan, never write newer | Accepted; amended by ADR-0063; amended 2026-12-03 by ADR-0072 (S0215); amended 2026-12-14 (pristine dashboards and themes, S0335); amended 2026-12-26 (no startup migration gate in v0.4.0, S1036) | 2026-10-24 | lifecycle, migrations |
| [ADR-0020](ADR-0020-legacy-adoption-copy-by-default.md) | Legacy adoption: Copy by default, Share gated; the legacy install keeps working | Accepted; amended by ADR-0062; amended 2026-12-03 by ADR-0072 (S0215); amended 2026-12-18 by L-Workspaces (moving from 0.2/0.3 is a docs page; S1026) | 2026-10-24 | workspaces, lifecycle, data safety |
| [ADR-0021](ADR-0021-workspace-policy-ai-secrets-sharing.md) | Workspace policy: AI on by default, scoped secrets, copy-based sharing | Accepted; amended by ADR-0063, 2026-12-17 (email passwords per mailbox sign-in, S1502) and 2026-12-19 (the AI provider's address and request headers; Forget removes the workspace's secrets file; S1505) | 2026-10-24 | workspaces, AI, secrets |
| [ADR-0022](ADR-0022-demo-workspace.md) | The demo is a generated, disposable workspace, replaced on release | Accepted; amended 2026-12-19 by L-Workspaces (no previous copy; INV-25 amended; S1026) | 2026-10-24 | content, lifecycle |
| [ADR-0023](ADR-0023-money-dates-and-number-formatting.md) | Money, dates and number formatting | Accepted | 2026-10-24 | domain kernel |
| [ADR-0024](ADR-0024-beancount-oracle-and-ledger-profile.md) | Beancount is the oracle; one Ledger Profile serves ledger facts | Accepted | 2026-10-24 | domain kernel, ledger |
| [ADR-0025](ADR-0025-finance-semantics-defaults.md) | Finance semantics defaults | Accepted; amended 2026-12-17: a period counts all of it (B-boards; S1007); amended 2026-12-20: Update prices fetches exchange rates too (Dashboards part 2; S1034) | 2026-10-24 | domain kernel, finance |
| [ADR-0026](ADR-0026-ledger-metadata-contract.md) | The ledger metadata contract; one import identity key; optional cleanup | Accepted; amended 2026-12-11 (several OFX ids on one account) and 2026-12-15 (the Investments design's keys, S0339) and 2026-12-17 (the `email` element; a line's unique element first, S1502) | 2026-10-24 | ledger format, import |
| [ADR-0027](ADR-0027-import-pipeline-and-categorization.md) | Import pipeline on the backend, anchored on postings; tiered categorization | Accepted; amended 2026-12-09 (import never merges two lines, S0277), 2026-12-17 (email alerts always posted; a reference alone is not an exact match, S1502) and 2026-12-19 (tier 1, your rules for categories, in Settings → Categories; S1505) | 2026-10-24 | import |
| [ADR-0028](ADR-0028-statement-reconciliation.md) | Statement reconciliation is a first-class use of the matcher | Accepted; amended 2026-12-10 (where reconciliation starts) 2026-12-11 (the reconcile operations live in Import's slice) and 2026-12-15 (brokerage reconciliation lives in Investments, S0339) | 2026-10-24 | import, reconciliation |
| [ADR-0029](ADR-0029-dashboards-as-recipes.md) | Dashboards are user-authored recipes, run on the backend; budgets as measures | Accepted; amended twice 2026-12-14 (Lane B's design; S0335); note of 2026-12-17 on the seeds' header Currency (B-boards; S1007); amended 2026-12-19: the other shipped dashboards improved, budget dashboards one per philosophy (Dashboards part 2; S1034) | 2026-10-24 | recipes, dashboards, budgets |
| [ADR-0030](ADR-0030-investment-scope-reset-and-prices.md) | Investment scope reset; prices | Accepted; amended 2026-10-25 (conversions whose cost does not divide exactly) and 2026-12-15 (the Investments design: no conversion, XIRR all time, the CAS reader back, atoms in `app/domain`, S0339) | 2026-10-24 | investments, prices |
| [ADR-0031](ADR-0031-every-beancount-booking-method.md) | Every booking method Beancount books is supported | Accepted | 2026-10-24 | investments, ledger |
| [ADR-0032](ADR-0032-broker-sanity-check-and-one-upload-sync.md) | Broker sanity check, holdings reconciliation and one-upload sync | Accepted; amended 2026-12-15 (no values on Holdings, units-and-cash comparison, the CAS reader Investments', the slice edges, S0339) | 2026-10-24 | investments, import |
| [ADR-0033](ADR-0033-ai-assistant-capabilities-and-proposals.md) | One AI assistant over shared capabilities; changes are proposals, never auto-applied | Accepted; amended by ADR-0073; the trust-level line and waiting for the window superseded by ADR-0076 | 2026-10-24 | AI |
| [ADR-0034](ADR-0034-ai-stack.md) | AI stack: Pydantic AI, AI SDK v7, markdown-it + DOMPurify, our own components | Accepted; amended by S0056 (Vue 3) | 2026-10-24 | AI, stack |
| [ADR-0035](ADR-0035-ui-layers-and-design-system.md) | UI layers and design system: shadcn/ui on Radix plus our own domain primitives | Accepted; amended by S0056 (Vue 3), S0169 (recorded type-gate patches) | 2026-10-24 | frontend, UI, accessibility |
| [ADR-0036](ADR-0036-frontend-rewrite-structure-and-phone-principle.md) | Frontend rewrite from a behaviour spec; structure; desktop first, phone not precluded | Accepted; amended by ADR-0066 | 2026-10-24 | frontend |
| [ADR-0037](ADR-0037-server-state-with-tanstack-query.md) | Server state lives in TanStack Query, scoped by workspace, invalidated by ledger version | Accepted; amended by S0056 (Vue 3) | 2026-10-24 | frontend, API |
| [ADR-0038](ADR-0038-api-contract-and-code-generation.md) | API contract: one envelope, plans and confirm, offline OpenAPI, openapi-typescript | Accepted; note of 2026-12-14 on recipe documents (ADR-0029 as amended; S0335) | 2026-10-24 | API, codegen |
| [ADR-0039](ADR-0039-errors-logging-and-diagnostics.md) | Errors, logging and diagnostics | Accepted | 2026-10-24 | backend, frontend, observability, privacy |
| [ADR-0040](ADR-0040-security-foundations.md) | Security foundations are part of the shell from the first build | Accepted; amended by S0056 (no trust prompt on desktop in v0.4.0); amended 2026-12-18 by L-Workspaces (headless mode admits path-taking operations with the access token; S1026); amended 2026-12-26 by the Platform and shell design (the window loads from Tauri's protocol; the browser's session cookie; our own outside addresses; S1036) | 2026-10-24 | security, privacy |
| [ADR-0041](ADR-0041-no-hosted-multi-user-build.md) | Hosted multi-user mode: don't foreclose, don't build | Accepted; amended by ADR-0063, ADR-0064; note by S0056 (desktop trust prompt deferred); the re-check's hold on the next save superseded by ADR-0067 | 2026-10-24 | architecture, hosting |
| [ADR-0042](ADR-0042-licence.md) | Licence: owner code GPL-2.0-or-later; notices and licence checks; legal advice before v0.4.0 | Accepted | 2026-10-24 | legal, release |
| [ADR-0043](ADR-0043-release-scope-and-release-gate.md) | Release scope: exactly four capabilities are deferred; the release gate | Accepted; amended by ADR-0062, ADR-0064; note by S0056 (CAP-WS-TRUST deferred); amended 2026-12-03 by ADR-0072 (S0215); note by S1502 (settling pending card alerts dropped, email Q10) | 2026-10-24 | release, scope |
| [ADR-0044](ADR-0044-process-lanes-and-review-cadences.md) | Process lanes and review cadences | Accepted | 2026-10-24 | process |
| [ADR-0045](ADR-0045-local-agents-deterministic-ci-direct-commits.md) | Agents run locally; CI runs deterministic gates only; direct commits on `next` | Accepted; amended by ADR-0058 | 2026-10-24 | process, CI, repository |
| [ADR-0046](ADR-0046-g1-checkpoint-and-pilot.md) | The G1 go/no-go checkpoint, the pilot, and the M1a/M1b split | Accepted | 2026-10-24 | process, planning |
| [ADR-0047](ADR-0047-product-defaults.md) | Product defaults for v0.4.0 | Accepted; amended 2026-12-15 (prices only on request, S0339); note 2026-12-19 (the demo keeps no previous copy, ADR-0022; S1026) | 2026-10-24 | product |
| [ADR-0048](ADR-0048-v0-2-2-names-kept-through-0-4-x.md) | v0.2.2 mirror tables and compute functions keep their names through 0.4.x | Accepted; the `lots` part awaits the owner's re-confirmation | 2026-10-24 | mirror, recipes, compatibility |
| [ADR-0049](ADR-0049-account-move-merge-delete.md) | Account rename, merge and delete are built on one move-postings primitive | Accepted; amended 2026-12-12 (merge offers the budget move and close; rename moves a folder on request; S0309); amended 2026-12-25: a merge ends the source's budget on the merge day, inserting only (S1034) | 2026-10-24 | accounts, write path |
| [ADR-0050](ADR-0050-agent-level-architecture-and-toolchain-choices.md) | Agent-level architecture and toolchain choices | Accepted; amended by S0056 (Vue 3) | 2026-10-24 | architecture, stack, verification |
| [ADR-0051](ADR-0051-working-principles-from-the-review.md) | Working principles carried over from the review | Accepted | 2026-10-24 | process, engineering |
| [ADR-0052](ADR-0052-default-currency-lives-in-the-ledger.md) | The default currency lives in the ledger; the tool setting is only an override | Accepted | 2026-10-24 | workspaces, settings, ledger |
| [ADR-0053](ADR-0053-frontend-framework-is-vue.md) | The frontend framework is Vue 3 (spike S13 outcome) | Accepted | 2026-10-25 | frontend, stack |
| [ADR-0054](ADR-0054-beancount-in-its-own-engine-process.md) | Beancount runs in its own ledger-engine process; the main sidecar never imports it | Accepted; amended by ADR-0064 | 2026-10-25 | architecture, licence, backend |
| [ADR-0055](ADR-0055-mirror-legacy-postings-columns.md) | The mirror keeps the documented v0.2.2 `postings` columns, computed by the mirror | Accepted | 2026-10-25 | mirror, compatibility |
| [ADR-0056](ADR-0056-python-build-standalone-and-linux-packages.md) | Sidecar packaging uses python-build-standalone; Linux ships AppImage and .deb | Accepted; amended by S0201 (a server-only Linux package for headless self-hosting) | 2026-10-25 | packaging, desktop |
| [ADR-0057](ADR-0057-pilot-result.md) | The pilot's result: hand-off checks, re-verification, and a first slice count | Accepted | 2026-10-25 | process |
| [ADR-0058](ADR-0058-process-overhead-trim.md) | Verification scaled to risk, process checks built on evidence, shorter journals | Accepted; decision 1 superseded by the review budget (IMP-0068) | 2026-10-25 | process |
| [ADR-0059](ADR-0059-encrypted-ledgers-not-read-in-v0-4-0.md) | Encrypted ledger files are not read in v0.4.0 | Accepted | 2026-10-25 | ledger loading, scope |
| [ADR-0060](ADR-0060-github-ci-runs-manually-before-releases.md) | GitHub CI runs manually, before each release; the local hooks are the per-push gates | Accepted | 2026-10-25 | process, CI |
| [ADR-0061](ADR-0061-macos-first-cross-platform-later.md) | macOS first; Linux and Windows ported in M11, except the write path's Windows semantics from M1b on | Accepted; amended by ADR-0062 and on 2026-11-14 (Linux joins the write path from M1b; platform-only failures due the next milestone) | 2026-10-26 | process, platforms, release |
| [ADR-0062](ADR-0062-single-instance-no-legacy-coexistence.md) | One running Finzytrack at a time: no ledger shared with a running legacy app, a single v0.4 instance | Accepted; parts superseded by ADR-0068; amended 2026-12-18 by L-Workspaces (Copy tries no legacy lock; S1026) | 2026-10-27 | workspaces, lifecycle, data safety, desktop |
| [ADR-0063](ADR-0063-one-open-workspace-no-shared-files.md) | One open workspace at a time, and every unfinished save recovered before any workspace opens | Accepted; amended by ADR-0064 and S0047; the re-check run before the next save superseded by ADR-0067; parts superseded by ADR-0068; amended 2026-12-03 by ADR-0072 (S0215) | 2026-10-27 | workspaces, API, lifecycle, data safety, hosting |
| [ADR-0064](ADR-0064-one-engine-one-job-at-a-time.md) | One engine, one job at a time | Accepted; amended by S0047; the re-check's hold on the next save superseded by ADR-0067; parts superseded by ADR-0068 | 2026-10-27 | engine, scheduling, write path, performance |
| [ADR-0065](ADR-0065-agents-ask-the-owner-to-stop-the-running-app.md) | Agents ask the owner to stop the running app; the guard protects data, not the app | Accepted | 2026-10-29 | process, agents, invariants |
| [ADR-0066](ADR-0066-frontend-composables-folder-and-inv-12-wording.md) | The features' headless logic lives in `composables/`; INV-12 says "composables" | Accepted; note by S0056 (the check made exact) | 2026-10-29 | frontend, invariants |
| [ADR-0067](ADR-0067-integrity-blocks-accounting-advises.md) | Integrity blocks, accounting advises | Accepted; parts superseded by ADR-0068; note 2026-12-12 (Reconcile's advice cases; S0309) | 2026-10-31 | write path, data safety, engine |
| [ADR-0068](ADR-0068-step-back-simplifications.md) | Step-back simplifications | Accepted; D6 narrowed and moved into the review budget (IMP-0067, IMP-0068) | 2026-11-01 | write path, data safety, engine, formal model, process |
| [ADR-0069](ADR-0069-the-replace-on-windows.md) | The replace on Windows (Windows has no one-step swap) | Accepted (owner, 2026-11-17; S0126) | 2026-11-17 | write path, data safety, platforms |
| [ADR-0070](ADR-0070-the-engines-placeholder-mode.md) | The engine's placeholder mode (cloud files on Windows) | Accepted (owner, 2026-11-22; S0149) | 2026-11-22 | write path, data safety, platforms |
| [ADR-0071](ADR-0071-keyboard-first-and-designs-shown-before-built.md) | Keyboard first, and every large GUI design shown before it is built | Accepted (owner, 2026-11-29); amended 2026-12-03 by ADR-0072 (S0215) | 2026-11-29 | frontend, UX, process |
| [ADR-0072](ADR-0072-re-plan-to-parity.md) | Re-plan v0.4.0 to parity, lighter review, parallel verticals | Accepted (owner, 2026-12-03) | 2026-12-03 | scope, process, sequencing |
| [ADR-0073](ADR-0073-operations-first-mcp-first.md) | Operations are the contract; MCP first; apply with a trail and undo | Accepted (owner, 2026-12-03); note 2026-12-12 (ADR-0076: no exception for what an agent read) | 2026-12-03 | architecture, AI, MCP, process |
| [ADR-0074](ADR-0074-entry-order-only-where-results-cannot-change.md) | Entry order: an order-only difference is allowed only where Beancount's results cannot change | Accepted (owner, 2026-12-08; S0262); amended 2026-12-08: the undo refuses every tie | 2026-12-08 | write path, data safety, ledger |
| [ADR-0075](ADR-0075-keys-through-one-registry.md) | Every key goes through one registry; remapping comes later | Accepted (owner, 2026-12-11) | 2026-12-11 | frontend, keyboard |
| [ADR-0076](ADR-0076-ai-changes-apply-directly-review-afterwards.md) | AI changes apply directly; review moves after the fact | Accepted (owner, 2026-12-12); amended 2026-12-12 (no take-over; the user may discard an agent's staged state; S0309) | 2026-12-12 | AI, MCP |
| [ADR-0077](ADR-0077-domain-calculations-live-in-their-domain.md) | Domain calculations live in their domain; dashboards, screens and AI tools only compose and present | Accepted (owner, 2026-12-15); amended 2026-12-15 (canonical atoms for what the app states; user recipes free); note 2026-12-15 (applied with the Investments design, S0339) | 2026-12-15 | architecture, dashboards, investments |

## Template

Copy this into a new file `ADR-NNNN-<kebab-title>.md` (next free number). Keep it short, typically 20–60 lines.

```markdown
# ADR-NNNN: <Decision as a short statement>

<One sentence: what this record decides.>

- **Status:** Proposed | Accepted | Superseded by ADR-nnnn
- **Date:** YYYY-MM-DD
- **Deciders:** owner | agent
- **Area:** <for example write path, import, frontend, process>

## Context

<The forces and facts that make a decision necessary. Cite evidence by ID; never paste raw findings, real ledger data or secrets.>

## Decision

<What is decided, stated plainly. Mark owner decisions "(owner, YYYY-MM-DD)" and agent choices "(agent)".>

## Alternatives considered and rejected

- **<Alternative>.** Rejected: <why>.

## Consequences

<What becomes easier or harder; follow-up work; what tests or checks enforce it.>

## References

<review:… IDs, INV-nn, EP-nn, CAP-…, other ADR-nnnn, spec anchors.>
```
