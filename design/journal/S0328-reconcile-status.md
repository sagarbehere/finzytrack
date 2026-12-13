# S0328: reconcile.status and the balance-check tolerance (A-accounts RC1)

## Brief
- Goal: A-accounts RC1. (1) `reconcile.status`, a query with no effect (T8): per account and commodity the reconciled-through mark (`reconciled_through`, `through_check {target, amount, by_pad}`, `newest_failing {target, expected, actual, off_by}`, `lines_since`, `pending_after_through`), `as_of` (checks dated after `as_of + 1` ignored), ✓ only when every held commodity's newest check agrees (MR3-4), a padded check counts as reconciled (MR5-1), the mark only, no check rows (JB-6); every verdict read from the mirror's `balance_assertions.passed`, never recomputed. (2) `balance_tolerance(amount_as_written, multiplier, explicit?)` (T7): the explicit `~` tolerance, else `2 × multiplier × 10^exponent` for an amount with decimals, else 0, as Beancount's `get_balance_tolerance`; the multiplier from `ledger_profile.tolerance_multiplier` (NULL: no tolerance can be told, never a guessed default; negative: kept, as Beancount keeps it). (3) BL-0570: `accounts.get`'s checks gain `tolerance` through it.
- Vertical design: `design/specs/verticals/A-accounts.md`: Finance meaning 7 and 8; B.2 `reconcile.status` row and S0325's "As built"; B.3 "The tolerance"; B.5 (the tree's reads); B.9 (`reconcile.status` cost); B.10 row RC1; Reviews T7, T8, JB-6, MR3-4, MR5-1.
- Implements: ADR-0024 (see Open questions: the design's port conflicts with it), ADR-0054, ADR-0073 (operation, then MCP), ADR-0028 and amendments, shared-layer §5 (paging, plain decimal text), conventions §3 ("needs" sign) and §4.
- Capabilities: CAP-RECON-THROUGH (planned → partial: the operation; the marker is UI1b).
- Invariants touched: INV-02 (verdicts are Beancount's; the tolerance copy is the open question), INV-06 (exact Decimal, plain text on the wire), INV-10 (cost per call, B.9), INV-19 (generated API, operations catalogue, capability row, specs).
- Kind: product code (shipped), backend. Weight: **Full (money)**: verifier + finance red team; mutants on the tolerance and the mark's rules.
- Risk class / lane: High / specialist (finance).
- Acceptance tests (to write first, failing on c5c55433): the tolerance against every vector of `corpora/vectors/` family `balance` (Beancount-generated oracle) and generated checks; must-not-pass: a 0.008 difference at two decimals reported as a difference, a 0.02 one reported "agrees", an integer amount given a non-zero tolerance, a NULL multiplier turned into 0.5; `reconcile.status` on fixtures: the worked example (passing 2026-11-01 check, failing 2026-12-01 one), a padded check, a parent with sub-accounts, two commodities with one never checked (○, not ✓), `as_of` before the newest check, pending lines after the through date; oracle the mirror's `passed` per directive.
- Expected doc impact: A-accounts B.2 "As built (S0328)"; operations catalogue and generated API (frontend unit suite run); capability row; ADR-0024 amendment, INV-02 "Enforced by" and `scripts/concept_counters.py` homes if the owner picks option 1 of the inbox note; BL-0570 closed; deferral row for `in_progress` (sessions are RC2a's, not built on this lane).
- Neighbours: written out at resumption (the tree's reads, B.5 row 1: page open, period change, a saved change, a workspace switch; shares the mirror's indexes and `running_balances`; silent: no write, no trail).
- Mechanism questions (IMP-0065): the setup is every ledger with a balance check (common; no policy forbids it). Family history: the concept counters S0104 (one round set, mutants 28/28); no tolerance port built before.
- Bytes it protects: none (a read); the outcome it keeps truthful is "agrees" / "needs +x" and "reconciled through".
- Open questions:
  - **Owner (rubric 4): `design/inbox/20261214-tolerance-port-in-sidecar.md`.** The design's T7 puts a copy of Beancount's tolerance rule in the main sidecar; ADR-0024 ("the backend wraps", "own tolerance math" rejected) and INV-02's enforcement (the concept counters: one tolerance home, in the engine) forbid it. **S0328 is parked on it, before any code.**
  - Orchestrator (structure, not a rubric item): the design places `reconcile.*` and the pure cores in `backend/src/app/importing/` (T12, owner "Inside Import (Recommended)"); that package is on `next` but not on lane/accounts at c5c55433. Either `next` is merged into lane/accounts before RC1 resumes, or RC1 builds `reconcile.status` in `app/accounts/` and moves at the merge. Agent's lean: merge first. The tolerance belongs in `app.domain` either way (ARCHITECTURE §2.3: `Tolerance` is a domain value type; its constructors live in `ledger.grammar` by ADR-0024, part of the same question), which also keeps the accounts reads off the import package.

## Decisions
- (agent, 2026-12-14) Parked before coding on the inbox note above (implementer.md: a rubric question parks the slice before coding; the orchestrator's instruction: state the options and stop). No test or product code written.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Not reached (parked).

## Verifier
- Not started.

## Retro
- Parked at the brief: 0 build minutes. Cheaper gate: the technical review of the vertical design should check each new pure core against ADR-0024's homes (T7 reviewed what the number is, not where it lives).
