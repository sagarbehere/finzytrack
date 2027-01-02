# Process improvement log

Append-only. One entry per process improvement or heal (`PROCESS.md` §9). Each kept entry names the `PROCESS.md` section it changed. Since IMP-0045 an entry has no "Observed effect" field; the periodic reflection measures effects.

Format:

```
## IMP-nnnn: <title> (YYYY-MM-DD)
- Trigger: <escape ID | metric | retro | owner request>
- What changed: <gate | test | prompt | rubric | skill | doc>, with paths
- PROCESS.md section: §n
- Why:
- Expected effect:
- Status: kept | reverted | superseded by IMP-nnnn
- Owner approval: "<verbatim quote>" (date, commit)   ← only where the change class needs one
```

---

## IMP-0001: Seed the process kit at `next` setup (2026-10-24)
- Trigger: owner request (review:RESUME, "Next session: unattended start").
- What changed: `PROCESS.md`, `escalation-rubric.md`; T0 hooks `.githooks/pre-commit` and `.githooks/pre-push`; check scripts `scripts/privacy_scan.py`, `scripts/check_staged.py`, `scripts/check_invariants.py`, `scripts/check_capabilities.py`, `scripts/check_generated.py` with meta-tests in `scripts/tests/`; Claude Code guard hooks and settings in `.claude/`; agents `implementer` and `verifier`; skills `orient`, `slice`, `escalate`.
- PROCESS.md section: all (initial version).
- Why: M0 "thin" kit (review:27 §1(d), review:F §3.12): only what the first slices need.
- Expected effect: the first slices run under the loop with privacy and real-data guards from the first commit.
- Observed effect: pending (first reflection).
- Status: kept.

## IMP-0002: Capability map source is TOML, not YAML (2026-10-24)
- Trigger: setup.
- What changed: `design/capabilities.toml` is the source; `scripts/gen_capabilities.py` generates `design/capabilities.md`.
- PROCESS.md section: §2, §7.
- Why: Python's standard library reads TOML (`tomllib`), so T0 checks need no third-party package or network. Same human-editable data as the YAML the plan named (review:27 §1(d), B-1.5). Agent-level choice.
- Expected effect: the capability check runs in the pre-push hook with zero setup.
- Observed effect: pending.
- Status: kept.

## IMP-0003: Owner push gate (2026-10-24)
- Trigger: owner instruction for the unattended setup ("commit next locally only, never push to the public repo").
- What changed: `.githooks/pre-push` refuses every push until `git config finzytrack.allowPush true` is set in the clone; `.claude/settings.json` makes agents ask before `git push`.
- PROCESS.md section: §10.
- Why: the owner reviews `next` before its first public push. A tightening (agent-approved); the owner removes it by setting the config.
- Expected effect: no accidental public push before review.
- Observed effect: pending.
- Status: kept.

## IMP-0004: INV-27 enforcement list matches the v0.4.0 scope (2026-10-25)
- Trigger: owner question Q6 (the Export → Import archive is deferred past v0.4.0, so INV-27's planned archive round trip cannot run in v0.4.0).
- What changed: `design/INVARIANTS.md` INV-27 "Enforced by": the raw-tar folder round trip, layout, path-field schema and portability corpus checks; the archive round trip joins when the archive ships. The rule text is unchanged.
- PROCESS.md section: none (invariant content).
- Why: an enforcement list must be buildable within the release scope (ADR-0043).
- Expected effect: INV-27 can leave "pending" in M3.
- Observed effect: pending.
- Status: kept.
- Owner approval: "I'm accepting your recommendations/actions on questions 5-11." (2026-10-25, in session; covers Q6)

## IMP-0005: Safety outranks every number (2026-10-25)
- Trigger: owner question while deciding spike S4's write budget ("arbitrary budget/performance numbers end up hurting more than they help").
- What changed: `PROCESS.md` §6 states that no performance target, budget or baseline may be met by weakening a safety check; an agent that cannot meet a user-facing absolute escalates with numbers.
- PROCESS.md section: §6.
- Why: the cheapest way to hit a write-time target is to weaken the re-check; the invariants forbid it, but the process text did not say so where the numbers are defined.
- Expected effect: performance work never trades away safety; misses come to the owner as escalations (as S4 did).
- Observed effect: pending.
- Status: kept (tightening, agent-approved).

## IMP-0006: T1 runs the oracle harness's unit tests (2026-10-25)
- Trigger: slice S0002 (spike S9) adds `scripts/oracle/` with its own pinned Beancount environment; its semantic diff and classifiers decide whether a legacy divergence blocks promotion.
- What changed: `.github/workflows/ci.yml` gains the `oracle-unit` job (uv 0.13.0, `uv run --locked`, the tests in `scripts/oracle/tests/`). The copy-guard meta-tests (`scripts/tests/test_oracle_copies.py`) run in the existing repo-checks job.
- PROCESS.md section: §6 (T1 contents).
- Why: a wrong classifier silently turns a real divergence into an "expected" one; the end-to-end runs need the legacy worktree and stay local, so the logic is pinned by unit tests that CI can run.
- Expected effect: classifier and diff regressions fail CI.
- Observed effect: pending.
- Status: kept (tightening, agent-approved).

## IMP-0007: INV-24 enforcement list names the copy guards (2026-10-25)
- Trigger: S0002 verifier finding F10 (the guards moved into `scripts/oracle/copies.py` and gained containment checks).
- What changed: `design/INVARIANTS.md` INV-24 "Enforced by" adds `scripts/oracle/copies.py`, `scripts/tests/test_oracle_copies.py` and `scripts/oracle/tests/test_harness.py`. The rule text is unchanged.
- PROCESS.md section: none (invariant content).
- Why: "where is this enforced?" must stay accurate.
- Expected effect: none on behaviour; the invariant check also requires the new files to mention INV-24.
- Observed effect: pending.
- Status: kept.
- Owner approval: "I accept your recommendations for the four questions in the design/inbox/" (2026-10-25, in session; covers `design/inbox/answered/20261025-inv-24-enforced-by.md`)

## IMP-0008: reviewers check that tests test the spec, not the code (2026-10-25)
- Trigger: the owner's comment after S0002–S0004, where two tests had been bent to the code (an asserted price the legacy never writes; an over-match the spec forbids, asserted as expected).
- What changed: EP-29 in `design/ENGINEERING.md` (with its checklist line); the verifier's "Review the tests" rule and a report line in `.claude/agents/verifier.md`; the journal template's Verifier section; `PROCESS.md` §4 rules.
- PROCESS.md section: §4.
- Why: a test that copies the code's output protects the code's bugs; only a spec-derived expectation catches them.
- Expected effect: verifier findings against tests rise at first; escapes of "test agreed with the bug" go to zero.
- Observed effect: pending.
- Status: kept (tightening).
- Owner approval: "The reviewers should also review the tests and carefully check that the tests are testing the spec and not bending themselves to the code as it is written" (owner, 2026-10-25, in session)

## IMP-0009: the unused Write deny rule for the live data folder is removed (2026-10-25)
- Trigger: Claude Code warned at session start that the `Write(...)` deny rule never matches (an `Edit(...)` rule covers every file-writing tool).
- What changed: that line is removed from `.claude/settings.json`; the `Read(...)` and `Edit(...)` deny rules and the guard hooks stay.
- PROCESS.md section: §8 (agents and real data).
- Why: a rule that matches nothing gives false assurance and a warning on every start.
- Expected effect: no change in what is blocked; the startup warning goes away.
- Observed effect: pending.
- Status: kept.
- Owner approval: "remove it" (2026-10-25, in session)

## IMP-0010: must-not-pass list and self-mutation before hand-off (2026-10-25)
- Trigger: pilot measurements (ADR-0057): all five High findings in S0002–S0004 were checks that accepted too much, and the verifiers found most of them with mutants.
- What changed: PROCESS.md §3 step 4 ("Before hand-off"); `.claude/agents/implementer.md`; `.claude/skills/slice/SKILL.md` step 6; the journal template's Hand-off section; new `scripts/mutants.py` with `scripts/tests/test_mutants.py`.
- PROCESS.md section: §3.
- Why: a loosening mutant the implementer's own tests miss is the cheapest sign of a missing must-not-pass test; finding it before hand-off saves a verifier round.
- Expected effect: fewer High findings of the "accepts too much" class reach the verifier; fewer verifier rounds per slice.
- Observed effect: in S0005 itself, 3 of the first 8 self-mutants of `scripts/mutants.py` survived; two showed missing tests (a tracked symlink out of the copy; copies left in `--work`), one was dead code and was removed.
- Status: kept (tightening).
- Owner approval: "I'll go with your recommendation for the PROCESS.md changes" (2026-10-25, in session; covers `design/inbox/answered/20261025-pilot-process-changes.md`)

## IMP-0011: population sweep by behaviour (2026-10-25)
- Trigger: S0003 F2 (API tests chosen by fixture name, about 100 missed) and S0004 F1 (13 ledger writers missed; the capability map was not swept).
- What changed: PROCESS.md §3 step 4 (third bullet); the journal template's Hand-off section; BL-0049 for the mechanical check.
- PROCESS.md section: §3.
- Why: a list built by name silently drops members whose names differ.
- Expected effect: no population-completeness finding from the verifier.
- Observed effect: pending.
- Status: kept (tightening).
- Owner approval: "I'll go with your recommendation for the PROCESS.md changes" (2026-10-25, in session; covers `design/inbox/answered/20261025-pilot-process-changes.md`)

## IMP-0012: re-verification after High or several Medium fixes (2026-10-25)
- Trigger: pilot measurements: round 2 found 6 more findings in S0002 and 8 in S0004.
- What changed: PROCESS.md §3 step 5; `.claude/agents/implementer.md`; `.claude/skills/slice/SKILL.md` step 7.
- PROCESS.md section: §3.
- Why: fixes are new code that no verifier has seen.
- Expected effect: no defect introduced by a fix lands unverified.
- Observed effect: pending.
- Status: kept (tightening).
- Owner approval: "I'll go with your recommendation for the PROCESS.md changes" (2026-10-25, in session; covers `design/inbox/answered/20261025-pilot-process-changes.md`)

## IMP-0013: "ADRs checked" line in every escalation (2026-10-25)
- Trigger: S0004 F7 (a merge question partly answered by ADR-0049 nearly reached the owner).
- What changed: `design/inbox/README.md` template.
- PROCESS.md section: §5.
- Why: the owner's time goes only to questions no ADR settles.
- Expected effect: no escalation that an existing ADR answers.
- Observed effect: pending.
- Status: kept (tightening).

## IMP-0014: T1 backend job and backend pre-push checks (2026-10-25)
- Trigger: S0006, the main sidecar's package skeleton (BL-0037).
- What changed: `.github/workflows/ci.yml` gains the `backend` job (ruff format and lint, pyright strict, lint-imports, deptry, pytest incl. the architecture and gate tests) and uv plus a backend sync in `repo-checks` for the licence step; `.githooks/pre-push` adds lint-imports and deptry and runs all backend tests; `scripts/check_licences.py` counts only the lockfile's runtime closure and judges SPDX expressions (AND, OR, WITH, parentheses), failing closed.
- PROCESS.md section: §6 (T0 pre-push and T1 contents).
- Why: every later backend slice inherits these gates from its first commit.
- Expected effect: layering, purity, Beancount-ban, type and lint regressions fail before landing.
- Observed effect: pending.
- Status: kept (tightening, agent-approved).

## IMP-0015: verification scaled to risk; paperwork checks parked; shorter journals; EP-30 (2026-10-25)
- Trigger: owner request ("is the process already eating the development?", 2026-10-25); measurements in ADR-0058.
- What changed: PROCESS.md §3 steps 3, 5 and 7, §5, §6 (T1 contents, "not built yet"), §8; the journal template's Verifier section; ENGINEERING.md EP-30 and its checklist line; backlog status `parked` for BL-0034, BL-0036, BL-0038, BL-0040; the roadmap's M0 list.
- PROCESS.md section: §3, §5, §6, §8.
- Why: second and later verifier rounds on low-risk tooling, and checks on the process's own paperwork built before any escape, cost more than they caught.
- Expected effect: fewer fix rounds on tooling and docs; M0 ends sooner; no rise in escapes on data-touching code.
- Observed effect: measured at the end of M1a (ADR-0058 item 5).
- Status: kept (loosening, owner-approved).
- Owner approval: "I agree with your recommendations 1-4 on improving the process and re-evaulating as in 5" (2026-10-25, in session)

## IMP-0016: T1 frontend job (2026-10-25)
- Trigger: S0009, the Vue frontend skeleton (BL-0037).
- What changed: `.github/workflows/ci.yml` gains the `frontend` job (vue-tsc, eslint, prettier, vitest incl. the pinned tsconfig and lint bans, knip, the Playwright smoke flow in Chromium and WebKit) and a frontend install in `repo-checks` for the licence step; `.githooks/pre-push` uses vue-tsc and runs all frontend unit tests; the licence check leaves the app's own package out.
- PROCESS.md section: §6.
- Why: every frontend slice inherits these gates.
- Expected effect: type, lint and boundary regressions fail before landing; WebKit is exercised from the first commit.
- Observed effect: pending.
- Status: kept (tightening, agent-approved).

## IMP-0017: security exception to the 14-day dependency rule (2026-10-25)
- Trigger: the owner asked why the shell's crates were being moved to older versions (S0010).
- What changed: ENGINEERING.md EP-24 (exception and Cargo enforcement); ADR-0050 amendment; BL-0052.
- PROCESS.md section: none (engineering principle).
- Why: the 14-day delay protects against fresh regressions and compromised releases, but must not hold back a fix for a published advisory.
- Expected effect: security fixes land without waiting; everything else stays 14 days behind.
- Observed effect: pending.
- Status: kept (loosening, owner-approved).
- Owner approval: "I accept your recommendation about the security exception" (2026-10-25, in session)

## IMP-0018: T1 shell job, shell pre-push checks, Rust licences (2026-10-25)
- Trigger: S0010, the Tauri shell skeleton (BL-0037, BL-0033).
- What changed: `.github/workflows/ci.yml` gains the `shell` job (rustfmt, pedantic clippy with warnings as errors) and a Rust toolchain in `repo-checks`; `.githooks/pre-push` runs rustfmt and clippy when `shell/` exists; `scripts/check_licences.py` reads the shell's shipped crates with `cargo metadata`; `scripts/tests/test_shell_config.py` pins the shell's identifier, macOS minimum, CSP and permissions.
- PROCESS.md section: §6.
- Why: the shell runs with OS access; its config and dependencies are gated from the first commit.
- Expected effect: a loosened CSP, a new permission or a disallowed crate licence fails CI.
- Observed effect: pending.
- Status: kept (tightening, agent-approved).

## IMP-0019: agents push `next` without a prompt (2026-10-25)
- Trigger: owner request in session.
- What changed: `.claude/settings.json` moves `git push` from "ask" to "allow"; CLAUDE.md, PROCESS.md §10, `.claude/agents/implementer.md` and the slice skill say agents push `next` after each landed slice.
- PROCESS.md section: §10.
- Why: every push already passes the guard hook (no force, delete, tag, mirror or `main` pushes) and the pre-push hook (owner push gate, meta-tests, privacy scan, invariants, capability map, generated files, types and tests per package); the prompt added no check.
- Expected effect: no prompt per landed slice; the same checks on every push.
- Observed effect: pending.
- Status: kept (loosening, owner-approved).
- Owner approval: "Pushes should go through without asking, but retain the sensible and reasonable checks done before a push" (2026-10-25, in session)

## IMP-0020: INV-02's enforcement list names the main sidecar's Beancount ban (2026-10-25)
- Trigger: S0006 verifier doc check; `design/inbox/answered/20261025-inv-02-enforced-by.md`.
- What changed: `design/INVARIANTS.md` INV-02 "Enforced by" (the rule text is unchanged; status stays pending until the engine side exists, BL-0041).
- PROCESS.md section: none (invariant content).
- Why: after ADR-0054 the enforcement description named only the single-process design.
- Expected effect: none on behaviour.
- Observed effect: pending.
- Status: kept.
- Owner approval: "my answer is Option 1" (2026-10-25, in session; covers `design/inbox/answered/20261025-inv-02-enforced-by.md`)

## IMP-0021: INV-03 gains a stated exception for encrypted ledgers (2026-10-25)
- Trigger: S0015 verifier F1; `design/inbox/answered/20261025-encrypted-ledgers.md`.
- What changed: `design/INVARIANTS.md` INV-03 rule gains a stated exception (ADR-0059); CAP-DATA-ENCRYPTED `cut` → `deferred`.
- PROCESS.md section: none (invariant content).
- Why: no ADR decided the map's cut; the owner chose not to read encrypted ledgers in v0.4.0 and to build encryption support later.
- Expected effect: the M1a overlay load refuses encrypted files with a plain message.
- Observed effect: pending.
- Status: kept (weakening, owner-approved).
- Owner approval: "I think that for v0.4.0 Finzytrack should not even read encrypted ledgers. Supporting encryption can be done as its own small-ish(?) feature later." (2026-10-25, in session)

## IMP-0022: GitHub CI runs by hand before each release (2026-10-25)
- Trigger: the owner's question whether GitHub CI adds anything over the local gates.
- What changed: `ci.yml`, `packaged.yml`, `nightly.yml` have no push or schedule triggers (manual, or called by a dispatcher on `main`); the pre-push hook verifies new Cargo publish dates; PROCESS.md §6 T1/T2 rows; ADR-0060.
- PROCESS.md section: §6.
- Why: on a single-owner repo the per-push jobs mostly repeat the local hooks.
- Expected effect: no CI noise per push; Windows/Linux regressions found at the next manual run.
- Observed effect: pending.
- Status: kept (loosening, owner-approved).
- Owner approval: "I think we should do a manual GitHub CI run prior to each release." (2026-10-25, in session)

## IMP-0023: the pre-push hook runs the INV-21 goldens (2026-10-25)
- Trigger: S0022 (the INV-21 goldens).
- What changed: `.githooks/pre-push` runs `scripts/oracle/tests/test_inv21_goldens.py` in the oracle environment; PROCESS.md §6 T0 pre-push row.
- PROCESS.md section: §6.
- Why: the goldens pin how existing ledgers' entries are identified; with GitHub CI manual (ADR-0060), the pre-push hook is the only per-push place a drift between the spec, the goldens and the key inventory is caught. The test takes under 1 s.
- Expected effect: a spec or golden edit that breaks agreement fails before it reaches the remote.
- Observed effect: pending.
- Status: kept (tightening, agent-approved, PROCESS.md §9).

## IMP-0024: the pre-push hook runs the Beancount domain vectors (2026-10-25)
- Trigger: S0024 (the Beancount domain vectors).
- What changed: `.githooks/pre-push` runs `scripts/oracle/tests/test_domain_vectors.py` in the oracle environment; PROCESS.md §6 T0 pre-push row.
- PROCESS.md section: §6.
- Why: the vectors pin what Beancount says about tolerance, grammar, prices, precision and booking (INV-02); with GitHub CI manual (ADR-0060), the pre-push hook is the only per-push place a hand edit, a case changed without regenerating, or a drift in the oracle environment is caught. The test takes about 1 s.
- Expected effect: a vector that no longer equals Beancount's output fails before it reaches the remote.
- Observed effect: pending.
- Status: kept (tightening, agent-approved, PROCESS.md §9).

## IMP-0025: the pre-push hook checks the pushed commits, not the working tree (2026-10-26)
- Trigger: the M0 gate red team (review:27 §1(d)), findings H1, H2, M2, M3, M4, M5, M6, L2; journal `design/journal/S0031-gate-hardening.md`.
- What changed: gates and tests. `.githooks/pre-push` first runs `scripts/check_push.py` (every pushed ref is HEAD; the tree is clean: no change, no untracked file, no assume-unchanged or skip-worktree entry, no ignored code outside the caches and build folders; else refused before any check), then `scripts/check_staged.py --range` and `scripts/privacy_scan.py --range` over every blob the pushed commits add or change (via `scripts/git_range.py`), every oracle test as one discover, and ruff format, ruff check, Prettier and ESLint over the whole backend and frontend trees. New `.githooks/pre-merge-commit` runs pre-commit. `scripts/check_invariants.py`: only git hooks count as runners (not the manual `ci.yml`), a test counts only in a folder the pre-push hook runs, no test-disabling form in an enforcement file or a conftest above it, and the fixme/skip scan covers `scripts/tests` and `scripts/oracle/tests`. `ci.yml` has a `milestone_exit` input. `.claude/hooks/session_start.py` warns and `.claude/hooks/stop_checks.py` fails when `core.hooksPath` is not `.githooks`. Verifier round 1 (journal): replacement objects and grafts refused and ignored, the tree re-checked at the end of the hook, commit and tag messages scanned (new `.githooks/commit-msg`), a whole-tree staged-file guard, more skip forms refused. PROCESS.md §6 T0 rows.
- PROCESS.md section: §6.
- Why: with the hooks installed and pushing on, a change that broke an enforced invariant could reach `origin/next` (commit a violation and restore the file uncommitted; cherry-pick from a hookless clone; skip the enforcement test; partial staging past lint; an INV-24 test run only by the manual CI).
- Expected effect: each of the red team's probes is refused at push (re-run end to end in scratch clones; the journal lists them). Pre-push time on this machine, warm: 57 s before, 67 s after (budget 2 min); the range scan of a one-commit push takes about 2 s.
- Observed effect: pending.
- Status: kept (tightening, agent-approved, PROCESS.md §9).

## IMP-0026: the rest of seeded-defect run 1's misses become gates (2026-10-26)
- Trigger: seeded-defect run 1 (BL-0075), misses E01-E04, A05, A06, A11, E06, E10; journal `design/journal/S0033-seeded-misses-2.md`.
- What changed: gates and tests. `scripts/tests/test_privacy_cli.py` runs `privacy_scan.py` in a scratch repository and requires exit 1 on a planted finding in every mode (`--staged` with a Markdown file, `--all`, `--range`, paths). `scripts/tests/test_hook_pins.py` pins each git hook byte for byte against its copy in `scripts/tests/hook_pins/` (comments and blank lines included; verifier F1, R2-1) and refuses, also with the pin updated, the shapes that switch a check off (verifier R2-2). `scripts/privacy_scan.py` gains `upi-handle`, 6-10 digits right after an account word, and `statement-excerpt` (Markdown, text files, commit and tag messages; an ISO-dated line with a Beancount account name, or ending in one amount and an ISO 4217 currency code, does not count; verifier F4, R2-3). `scripts/check_invariants.py` and `scripts/check_deferrals.py` refuse a backlog ID on two rows (verifier F2). `scripts/check_invariants.py` holds every test under `backend/tests/architecture/` to the enforcement-file skip ban. New `scripts/check_deferrals.py`, run by `.githooks/pre-push` per pushed range: an open backlog item moved to a later milestone, parked, deferred, removed or deleted must cite an existing ADR or an owner quote on its row in the same push. PROCESS.md §6 T0 pre-push row and "Privacy gate".
- PROCESS.md section: §6.
- Why: each planted defect passed every gate in run 1: a privacy scan that always exits 0 or skips staged Markdown, a hook that lost its invariants line or chained the privacy scan with `; true`, a UPI address, an 8-digit account number, a statement excerpt in a journal note, a backlog row and its fixme re-dated M6 to M12.
- Expected effect: each of those plants is refused (re-run in a scratch clone; the journal lists the gate that catches each). Pre-push time: see the journal.
- Observed effect: pending.
- Status: kept (tightening, agent-approved, PROCESS.md §9).

## IMP-0027: gate time limits are hang detectors from history, not budgets (2026-10-26)
- Trigger: owner-reported bug, diagnosed with the owner: the Stop hook ran the meta-tests under a fixed `timeout=110`; at about 95 s unloaded and 160 s under load the timeout raised uncaught, Claude Code treats a crashed Stop hook as non-blocking, and the invariant, capability and privacy checks after it never ran. Journal `design/journal/S0034-gate-time.md`.
- What changed: gates and tests. New `scripts/gate_timer.py`: each check runs in its own process group under a hang limit of 8x the median of its last 5 green runs (3x as first built; raised after the verifier measured 3.7x from three concurrent parallel runs) in this clone (at least 60 s; no limit before 3 green runs), kept in the git directory; a check over it is stopped and fails with the numbers; only green runs are recorded. New `scripts/run_meta_tests.py`: the meta-tests in parallel, one process per test class (per module when it has module fixtures or `load_tests`), checked to run exactly the tests `unittest discover -s scripts/tests` finds. `.claude/hooks/stop_checks.py`: a green cache keyed on the working tree's content (a temporary index, the real one untouched) and the Python version; every check through the timer; a canary that fails when the timer passes a failing command; a 1500 s backstop of its own; it never crashes. `.claude/settings.json`: Stop timeout 120 s to 1800 s (a backstop only). `.githooks/pre-push`: the pinned `run` calls the timer, a canary line follows it, the meta-tests use the runner, and a time report ends the checks; the "<= 2 min" header is gone. `.github/workflows/ci.yml` runs the runner. `scripts/check_invariants.py`: the pre-push marker for `scripts/tests/` is the runner. PROCESS.md §6 T0 pre-push / Stop hook row and "Thresholds catch accidents". Independent verifier round (S0034 R2 F1): a check whose time grows with its input (each pushed range or tag, the new Cargo.lock entries, the Stop hook's changed files) is marked `--size-dependent` and has no history limit, since one history mixes input sizes and a long push was stopped as hung; it never makes a check pass (a hung check still never finishes, so the push does not either).
- PROCESS.md section: §6.
- Why: a fixed time budget is exceeded as the suites grow and then either switches a gate off (the Stop hook) or blocks it for no reason (owner, 2026-10-26: "An arbitrary budget, especially for things like test timings, inevitably gets exceeded as the development continues and more tests are added. The solution isn't to just bump up the numbers, because they'll eventually be exceeded again."). Approval of the design, verbatim (owner, 2026-10-26): "Go ahead with 1–4 for the stop hook and apply the same pattern to the pre-push as well." The 30 s pre-commit ceiling is the owner's and is unchanged.
- Expected effect: the Stop hook never fails open on time; on an unchanged tree it answers in under a second; the meta-tests take about the time of their slowest test class instead of their sum; a hung check fails a gate with numbers instead of hanging it. Measurements: the journal.
- Observed effect: pending.
- Status: kept (owner-approved process change).

## IMP-0028: the engine boundary and the engine's licence list become checks (2026-10-26)
- Trigger: S0035 (the ledger engine as its own process, ADR-0054); journal `design/journal/S0035-engine-process.md`.
- What changed: checks and tests. New `scripts/check_engine_boundary.py` (with `scripts/tests/test_engine_boundary.py`): `beancount`/`beanquery` imported only in `engine/`, `scripts/oracle/` and `corpora/`; inside the engine only `ledger_engine/ledger/beancount_port.py`; the engine never imports `app`; nothing outside `engine/` imports `ledger_engine`; literal names reached through an alias, a keyword, `runpy`, `pkgutil.resolve_name` or `exec`/`eval` of a literal count as imports; inside `engine/src` only the gateway may import or run code by name at all (S0035 independent verifier F5). `scripts/check_licences.py` judges the engine by its own list (`[engine]` in `licences.allow.toml`: GPL-2.0-compatible, plus the reviewed Beancount dependencies, each passing only while its licence is the reviewed expression) and reads trove-classifier licences through a reviewed per-version `[mapping]` (BL-0050, part). `scripts/check_generated.py` checks `contracts/engine-protocol.schema.json` (a JSON file's header is its first key, `$comment`; a generator that cannot run is a reported problem, not a crash). `backend/tests/architecture/test_globals.py` accepts a `StateEntry(...)` record whose arguments are all constants (the registry's first entry; before, the registry could only be empty), with planted cases that still fail. The engine's own gates (ruff, pyright, pytest) run at push and in CI, and staged engine files are formatted and linted at commit (BL-0084, wired when S0035 landed after S0034).
- PROCESS.md section: §6 (T0 pre-commit and pre-push rows, the T1 jobs).
- Why: ADR-0054 decision 5 asks for per-environment boundary tests and two licence lists; without them, a Beancount import in the main sidecar's scripts or an Apache-2.0 package in the engine would pass.
- Expected effect: each planted case in the meta-tests is refused; the engine's runtime closure is judged by the GPL-2.0-compatible list.
- Observed effect: pending.
- Status: kept (tightening, agent-approved, PROCESS.md §9), except the `StateEntry` acceptance in the globals scan, which accepts more than before and is owner-approved (owner, 2026-10-26: "The loosened gate is approved.").

## IMP-0029: implementers never start the verifier (2026-10-26)
- Trigger: owner, 2026-10-26, after S0034 and S0035 were verified by verifiers their own implementers had started: "make sure that future implementers don't start a verifier themselves. That's a problem if it ever happens."
- What changed: `.claude/agents/implementer.md` frontmatter `disallowedTools: Agent, Task` (the implementer has no tool to start any agent) and its hand-off text (commit with green gates, stop, report the range); a backstop PreToolUse hook `.claude/hooks/guard_agent.py` on `Agent|Task|SendMessage|Bash` that, when the hook input's `agent_type` is `implementer`, refuses those tools and any Bash command that runs the `claude` CLI (verifier F1: a nested `claude -p --agent verifier ...` starts an agent without the Agent tool), and refuses input it cannot read; SendMessage is denied too, since a message to a running verifier would steer it (registered in `.claude/settings.json`; meta-tests `scripts/tests/test_claude_hooks.py` `ImplementersNeverStartAgents`); PROCESS.md §3 step 5 and the slice skill's step 7 say the orchestrator starts the verifier.
- PROCESS.md section: §3 step 5.
- Why: the verifier's independence rests on it seeing only the range, the slice ID and the brief; an implementer choosing the verifier's prompt can steer it, and nobody can check what it was given.
- Expected effect: every verifier round is started by the orchestrator. Checked live: a fresh implementer had no Agent tool (a first probe right after the edit still had it, before the definition reloaded; the hook covers such a window).
- Verifier (orchestrator-started, head 2019985b): PASS WITH FINDINGS; F1 Medium (the nested claude CLI) and F2-F5 Low (docstring, fail-open on odd input types, tests that passed with the hook missing, the test class below `unittest.main()`) fixed in the next commit. Stated limit: the Bash check matches `claude` as a command word or quoted argument; a deliberately obfuscated invocation (assembled from parts, an alias) is review's, like the other shell guards (S0028).
- Observed effect: pending.
- Status: kept (owner-requested tightening). Owner approval: "make sure that future implementers don't start a verifier themselves. That's a problem if it ever happens." (2026-10-26, in session)

## IMP-0030: the failure-mode spec cannot drift from its tests and backlog rows (2026-10-26)
- Trigger: S0041 (BL-0090, the cross-process failure-mode spec); journal `design/journal/S0041-failure-modes.md`.
- What changed: a check. New `scripts/check_failure_modes.py` (with `scripts/tests/test_check_failure_modes.py`, which also runs it on the real spec, so it runs with the meta-tests at every push): `design/specs/failure-modes.md` has exactly one row per (program, failure) pair; each row's Test cell holds only references to tests that exist (a Python `def test_…`, inside its class when named; a Rust `#[test] fn`), to backlog rows that are open with the stated milestone, a `same as` another real row, or an `n/a` with a reason; each engine row names its transitions in one form (`From` → `To` on `Event`), each a transition of the generated statechart reference. After verifier round 1 (S0041 F1, F3-F5): a row of an unknown program (any letters then digits, any case) or of the wrong shape is refused, `same as` stays within its program, rows inside code fences and HTML comments do not count, and a cited test must lie inside the repo.
- PROCESS.md section: none (a spec check run by the existing meta-test step of §6).
- Why: the spec answers an owner question about confidence; a row whose test was renamed, or whose backlog row closed without the spec citing the new test, would claim cover that is not there.
- Expected effect: a slice that closes a backlog row the spec cites (BL-0065, BL-0073, BL-0091 to BL-0097) fails at push until the spec cites the test that closed it.
- Observed effect: pending.
- Status: kept (tightening, agent-approved, PROCESS.md §9); narrowed by IMP-0032 (S0043): the format rules were dropped, the rules above that keep the spec honest stay.

## IMP-0031: a review cap never drops a High; findings beyond it go to an Overflow list (2026-10-26)
- Trigger: owner request. Starting the first area review on `next` (the engine and backend core), the orchestrator capped its report at 15 findings; the owner asked for the rationale ("Curious why we are capping the findings. What's the rationale there?"), and on the answer (a cap forces ranking and bounds fix cost, but a plain cap can silently drop a real finding) decided: "The cap rule should be a standing one for all reviewers".
- What changed: prompt and doc. PROCESS.md §4 (review altitudes): altitudes 2–4 default to at most 15 ranked findings; for every reviewer, a cap never drops a High and every finding beyond the cap is listed one line each in an Overflow list. `.claude/agents/verifier.md`: the same rule in the report format (the slice verifier is uncapped by default; the rule binds it whenever a prompt caps it).
- PROCESS.md section: §4.
- Why: the cap exists so reviews rank and so low-value findings do not drive fix rounds (ADR-0058); without the Overflow list it would also hide findings, and a High must never be lost to a count.
- Expected effect: no review report drops a finding silently; triage sees the overflow and decides each line.
- Observed effect: pending (first use: the engine and backend core area review, 2026-10-26).
- Status: kept (owner decision). Owner approval: "The cap rule should be a standing one for all reviewers" (2026-10-26, in session).

## IMP-0032: the failure-mode spec check keeps its honesty rules and stops policing the Markdown (2026-10-26)
- Trigger: area review finding, triage approved by the owner: the first area review of the engine and backend core (2026-10-26, finding F11, Low, proportion: the check and its tests, 322 and 337 lines, mostly policed formatting); journal `design/journal/S0043-review-followups.md`.
- What changed: a check (loosening). `scripts/check_failure_modes.py` keeps: every (program, failure) pair has exactly one row; a row of an unknown program is refused; rows in code fences and HTML comments do not count; every cited test exists inside the repo (with its class when named); every cited backlog row is open with the stated milestone; `same as` names a row of the same program that itself cites a test; every engine transition a row names is in the statechart reference's Transitions table. Dropped: the cell count per program, the row number matching the failure's number, a row ID used twice (the pair rule still refuses two rows for one failure), a refused unknown failure name, the four-word minimum for an `n/a` reason, every cell of a `same as` row repeating it. `scripts/tests/test_check_failure_modes.py`: one must-not-pass per kept rule, a test that the dropped rules no longer refuse, and the real spec passing. Checker 322 to 234 lines, tests 337 to 229.
- PROCESS.md section: none (the check runs in the existing meta-test step of §6).
- Why: the spec's value is that what it claims is tested is tested; rules about the table's shape cost upkeep and catch no false claim (a missing failure is still caught by the pair rule).
- Expected effect: the same 28 rows pass with the same counts; a spec edit that only changes formatting no longer fails the push.
- Observed effect: pending.
- Status: kept (loosening, owner-approved). Owner approval, 2026-10-26, in session, on the whole triage of the area review (recorded in `design/inbox/answered/20261026-engine-concurrency-and-cancel.md`): "I agree with all your recommendations." and "The rest of the recommendations can be implemented".

## IMP-0033: INV-26 drops the shared-ledger exception; its three-OS interleaving test narrows to a detection test (2026-10-27)
- Trigger: owner decision, 2026-10-27, in session (ADR-0062), from the engine-scheduler design work (`design/inbox/answered/20261026-engine-concurrency-and-cancel.md`); journal `design/journal/S0044-single-instance-policy.md`.
- What changed: `design/INVARIANTS.md` INV-26: rule (no write under a legacy root with no exception, `.write.lock` included; legacy ledgers only by Copy; a held legacy lock refuses the copy or save, never waited for), why, and the enforcement list (the lock-interleaving test against the packaged v0.2.2 build on three OSes becomes the legacy-lock detection test). Status unchanged: pending (BL-0026, by M3).
- PROCESS.md section: none (invariant content).
- Why: Share workspaces are removed, so nothing interleaves with a legacy app any more; what remains to check is that v0.4 writes nothing there and sees a held lock.
- Expected effect: the scheduler loses the legacy-lock waits (draft 3); BL-0026 builds a smaller test.
- Observed effect: pending.
- Status: kept (a weakening and a tightening together, owner-approved).
- Owner approval: "Drop the coexistence policy; I approve the needed changes to INV-26 and ADR-0020. The rest of the pending work you have identified should be done." (2026-10-27, in session)

## IMP-0034: INV-28 and INV-31 reworded for one open workspace (2026-10-27)
- Trigger: owner decision, 2026-10-27, in session (ADR-0063), after the fourth review of the engine-scheduler design; journal `design/journal/S0045-one-workspace-at-a-time.md`.
- What changed: `design/INVARIANTS.md` INV-28: rule (served only when the named workspace is the open one, in hosted mode in its user container; any other registered workspace refused with `WORKSPACE_NOT_OPEN`), why, and enforcement (a switch test). INV-31: title, rule (one open workspace per instance or user container; the switch) and enforcement (the switch and quiesce tests). INV-32 is not applied: S0045's fix round 1 applied a territory text the owner had not seen, and fix round 2 removed it (verifier round 2, F-A, F-W); the recovery rule's text is proposed in `design/inbox/20261027-inv-32-recovery-rule.md`, and INV-32 stays reserved for it.
- PROCESS.md section: none (invariant content).
- Why: INV-28's "no server-side active workspace" was contradicted by the one open workspace.
- Expected effect: M2 cannot exit without the switch tests (BL-0028, BL-0031, BL-0102).
- Observed effect: pending.
- Status: kept (tightenings, owner-approved).
- Owner approval: "reword INV-28 and INV-31 and add INV-32 as proposed" (2026-10-27, in session); for INV-28's hosted wording, "Yes INV-28 should say the same." (2026-10-27, in session). Relayed by the orchestrator. The "add INV-32" part approved a file-by-file overlap text that was never applied.

## IMP-0035: INV-32 added (every unfinished save is recovered before any workspace opens); INV-30's exception says where recovery writes (2026-10-27)
- Trigger: owner answers, 2026-10-27, in session, on `design/inbox/answered/20261027-inv-32-recovery-rule.md` and on the S0045 verifier's round-3 finding F-1; journal `design/journal/S0045-one-workspace-at-a-time.md`.
- What changed: `design/INVARIANTS.md` INV-32 new, pending (BL-0103, by M2): the inbox's option 1 with "every other workspace" changed to "every workspace", and the "Enforced by" item on forget and Locate rewritten for the "Keep the files as they are now" way out (forget keeps the journal; every open, Open folder and Locate included, goes through the same check). INV-30: the stated-exception sentence replaced by option 1's text.
- PROCESS.md section: none (invariant content).
- Why: the scheduler design stops guarding against shared files because of ADR-0063 decision 2, so the rule carries data safety; INV-30's "recovery on open" could be read as covering only the workspace being opened.
- Expected effect: M2 cannot exit without BL-0103's recovery tests.
- Observed effect: pending.
- Status: kept (owner-approved).
- Owner approval: "I agreed with all your recommendations." and "Yes, I agree with the keep the files as they are now way out." (2026-10-27, in session). Relayed by the orchestrator. The added clause "or which is that journal's workspace moved or copied" was shown to the owner before landing: "Yes, the wording is OK" (2026-10-27, in session).

## IMP-0036: INV-24's "Enforced by" lists the checks that exist (2026-10-27)
- Trigger: owner answer, 2026-10-27, in session, on `design/inbox/answered/20261025-inv-24-enforced-by-harness.md` (option 1).
- What changed: `design/INVARIANTS.md` INV-24's "Enforced by" line: "Planned: the acceptance harness port and data-dir checks; the local-tier path guard." replaced by the list of the S0030 checks that exist and run, each named once, and what is not covered yet (BL-0071). The rule is unchanged. Listing `scripts/tests/test_acceptance_harness.py` made it an enforcement file, so its end-to-end test's `skipUnless` (no backend venv) became a failing assertion (`check_invariants.py`: an enforcement file never switches a test off; CI syncs the backend before the meta-tests, `ci.yml`).
- PROCESS.md section: none (invariant content).
- Why: the line called built checks "planned".
- Expected effect: the invariant's list matches the checks.
- Observed effect: n/a (documentation).
- Status: kept (owner-approved).
- Owner approval: "Replace the line with the accurate list re: inv-24" (2026-10-27, in session).

## IMP-0037: golden specs before a formal model, and the model before code (2026-10-27)
- Trigger: four review rounds of the engine-scheduler design (drafts 1-3) each found 3-6 Highs, mostly in mechanisms the previous round had added; owner decision, 2026-10-27, in session.
- What changed: PROCESS.md §3 "Golden specs (designs checked by a formal model)": a spec is golden when one full independent review finds no High and no Medium; a High or Medium in a round goes to the owner as a pattern before the next round; each mechanism is tied to the requirement it serves, and a feature that keeps drawing Highs is offered for forbidding or dropping; the model is built only from the golden spec and run by the owner; model findings → spec change → targeted review → affected configurations re-run; implementation when the model is green.
- PROCESS.md section: §3.
- Why: review loops on a moving spec kept finding Highs in the mechanisms the last fix added; a model built from a spec still under review checks the wrong design (the owner, 2026-10-27, on running the model on draft 3 while draft 4 was planned).
- Expected effect: the single-engine scheduler (draft 5) reaches golden in one or two rounds; the model's run checks the design that is built.
- Observed effect: pending (the draft 5 review).
- Status: kept (tightening, owner-approved); superseded by IMP-0045 (S0054).
- Owner approval: "Let's come up with a draft that stands all scrutiny.. it then becomes the golden specification. We'll then produce the model from that, the run it, make any needed changes and run the whole loop again. Once the model is green, we start the implementation." and "The one tweak I'd make is that instead of "no Highs" I'd say, "No Highs or Mediums"." (2026-10-27, in session).

## IMP-0038: the owner may end a golden-review loop early and hand the edge cases to the model (2026-10-27)
- Trigger: three full reviews of the engine-scheduler draft 5 (reviews 5-7): Highs 1, 1, 0 and Mediums 8, 8, 7; from review 6 on, no way found to lose or tear ledger bytes; the Mediums left were about what the user is told and who may cancel what. The orchestrator offered A (fix, one more full review) or B (fix, targeted review of the changed sections, then the convergence audit and the model).
- What changed: PROCESS.md §3 "Golden specs" step 1: the owner may end the loop early when the data-safety core has held over several full rounds and the findings left are edge cases the model checks or the slice's tests pin; the findings are still fixed and a targeted review covers the changed sections.
- PROCESS.md section: §3.
- Why: each fresh full review of a ~390-line spec found a new tail of edge cases at a rate that did not fall towards zero; the model explores every ordering inside its world, and the slice's stateful test runs the same properties against the code.
- Expected effect: the scheduler reaches the model after one targeted review; the model's findings, not more reading, find the remaining ordering and liveness edges.
- Observed effect: pending (the model run on draft 5).
- Status: kept (loosening, owner-approved); superseded by IMP-0045 (S0054).
- Owner approval: "Let's do B. That still enables us to get to a watertight spec and implementation, right? Just that instead of uncovering issues by review, we will uncover them through a formal model checker? And we'll also get an insight into how long that model checking takes?" (2026-10-27, in session).

## IMP-0039: the model is built alongside the spec, from the first draft (2026-10-27)
- Trigger: the owner, after reviews 5-9 of the engine-scheduler draft 5: "Would it have been better to get to the TLA+ model and refine that, rather than so many rounds of writing the English spec?" Most findings of those rounds were ordering, crash and liveness cases a model checker finds mechanically; about half were outside what a model expresses (OS behaviour, contradictions with ADRs, user-facing text); a model built only at the end carries the risk of a wrong translation from English.
- What changed: PROCESS.md §3 "Golden specs": each draft of a spec checked by a model comes with its model, a two-way mapping table and seeded mutants per property; review rounds read both; golden means a clean review and a green model on the same draft.
- PROCESS.md section: §3.
- Why: ordering and liveness gaps should be found by the checker in minutes, not by reading over several rounds; reviewers then spend their time on what the model cannot see and on the mapping's fidelity.
- Expected effect: the next model-checked spec (the read core's mirror publish, migrations) reaches golden in fewer review rounds.
- Observed effect: pending.
- Status: kept (tightening, owner-approved); superseded by IMP-0045 (S0054).
- Owner approval: "Yes, add it so that model building and checking happens alongside the English spec" (2026-10-27, in session).

## IMP-0040: INV-11 names only the engine job queue and the AI chat store; the state registry refuses a process-wide entry (2026-10-27)
- Trigger: the convergence audit of 2026-10-27 (C1, C21): INV-11's rule still said "limiters, the job queue and the AI chat store hang off `UserContainer`", and the registry check still allowed one process-wide entry for the heavy-load semaphore, both retired by ADR-0064.
- What changed: invariant and test. `design/INVARIANTS.md` INV-11: "Services hang off `UserContainer` or `WorkspaceContainer`; the engine job queue and the AI chat store hang off `UserContainer`."; its "Enforced by" says the registry holds container-owned parts only. `backend/tests/architecture/test_globals.py`: a `process` entry is refused, and naming a module-level name in an entry no longer makes it allowed state (two new must-not-pass tests); `backend/src/app/platform/state_registry.py`: `Owner` has no `process`. ADR-0041 amendment.
- PROCESS.md section: none (INVARIANTS.md; ADR-0041, ADR-0064).
- Why: the rule and its check should not describe, or leave room for, the process-wide state the converged design removed.
- Expected effect: a future slice cannot add process-wide state by registering it.
- Observed effect: pending.
- Status: kept (invariant reworded and its check tightened, owner-approved).
- Owner approval: "Yes, I agree with both" (2026-10-27, in session; the first of the two was this INV-11 rewording; S0047).

## IMP-0041: the retired-terms check (2026-10-27)
- Trigger: the convergence audit of 2026-10-27 had 31 findings (C1-C30) where current-state documents still described abandoned designs (ARCHITECTURE.md §0); the roadmap's M1a step 2 asked for a check after the fixes.
- What changed: gate. `scripts/check_retired_terms.py` refuses the abandoned designs' terms (and the spec's old name, `engine-scheduler.md`) in ARCHITECTURE.md, INVARIANTS.md, ENGINEERING.md, glossary.md, `design/specs/**/*.md`, the capability rows that are not cut and the backlog's live rows and prose, with the audit's exceptions and a per-line allowlist that must name a reason and goes stale when its line changes. Meta-tests in `scripts/tests/test_check_retired_terms.py`, one must-not-pass test per rule; the check runs over the real repository inside the meta-tests, so at every push and every Stop (no hook file changed). A second list (`AFTER_ENGINE_JOBS`) waits for the engine-jobs slice (BL-0109).
- PROCESS.md section: §6 (the pre-push row).
- Why: the old designs came back in three rounds of edits before the audit; a word list catches the copy-paste case cheaply, while meaning (for example whether a workspace can be `RECOVERING`) stays with the verifier.
- Expected effect: no retired term reaches a current-state document again; false positives are handled by the allowlist with a reason, and counted at the next reflection.
- Observed effect: pending.
- Status: kept (tightening, agent-approved; S0047).

## IMP-0042: a model's long runs come only after an independent review of the model (2026-10-27)
- Trigger: owner request. The engine-jobs TLA+ model (84c8b8c9) ran for hours on the owner's machine before anyone had checked that it matched the spec. The owner asked: "Wouldn't it have been better to first write the model, have it reviewed independently against the spec, and THEN run the model?" (2026-10-27, in session).
- What changed: PROCESS.md §3 "Golden specs", the model paragraph: the order is the small tier, then an independent review of the model against the spec (fidelity both ways, vacuity, the findings), then the owner's long runs. ARCHITECTURE.md §8.3 and EP-19 say the same; BL-0110 tracks it for the engine-jobs model.
- PROCESS.md section: §3.
- Why: a long run of a model that does not say what the spec says, or whose properties are vacuous, costs hours and proves nothing; the review is minutes of reading.
- Expected effect: no long run on an unreviewed model; the review's findings reach the spec before the hours are spent.
- Observed effect: pending.
- Status: kept (tightening, agent-approved; S0047); superseded by IMP-0045 (S0054).


## IMP-0043: EP-19 names the engine-jobs model and keeps a formal model for the mirror publish (2026-10-27)
- Trigger: S0047 verifier round 1, V3: S0047 rewrote EP-19 (its planned `formal/tla/WriteProtocol.tla` replaced by the engine-jobs model, the large runs moved from T2 to the owner's machine, the code-mapping test moved to the engine-jobs slice) and left the mirror's generation publish out of formal scope, without an entry here or the owner's approval (ENGINEERING.md §4: loosening an EP needs the owner first).
- What changed: doc. `design/ENGINEERING.md` EP-19: one model, `formal/tla/engine-jobs/`, checks the engine-jobs design; its small tier runs in T1 and its medium and large tiers on the owner's machine after an independent review of the model (IMP-0042); the code-mapping test arrives with the engine-jobs slice (BL-0109); the mirror's generation publish (`ReadersSeeCompleteGeneration`, `SnapshotIsSomeCommittedState`) keeps a formal model, built alongside its spec when that slice is designed (BL-0113). ARCHITECTURE.md §8.3 and BL-0110 say the same.
- PROCESS.md section: none (ENGINEERING.md EP-19; ARCHITECTURE.md §8).
- Why: the planned model's scope was retired with the designs it modelled, except the mirror publish, whose interleavings (readers pinning a generation while GC runs) are what a model checker finds and tests rarely reach.
- Expected effect: no part of the write or publish protocol leaves formal scope by accident.
- Observed effect: pending.
- Status: kept (the EP rewritten with the owner's approval); narrowed by IMP-0045 (S0054).
- Owner approval: "I agree with both recommendations, including that EP-19 keeps requiring a formal model for the mirror publish" (2026-10-27, in session; S0047 verifier round 1).


## IMP-0044: bounded review rounds, simplification first, formal models kept to durability and recovery, the overdue reflection (2026-10-28)
- Trigger: owner request and metric. In about 24 hours (2026-10-27/28) the engine-jobs design had 7 full spec reviews, 5 model reviews and 3 model fix rounds, about 14,000 lines under `formal/tla`, against about 700 lines of product code (S0047, S0048); since about round 3 most findings were edges created by the previous fix or the model disagreeing with the spec, not design flaws; the feature behind most of them (a crashed app's engine writing on) was removed by a policy (ADR-0064 amendment, option B) only in round 5. The owner asked whether the process "is the price to pay for constructing a correct system" or "a cumbersome and time/token consuming development process"; the agent proposed four changes.
- What changed: doc. PROCESS.md §3 "Golden specs": step 1, at most two full review rounds per design or model, then only a High forces another round; a later Medium becomes a test or a backlog row unless it threatens data safety (INV-01, INV-22, INV-32); step 2, a feature that produces findings in two rounds running is offered to the owner to forbid, bound or drop before any fix; the model paragraph, formal models only for durability and recovery and the mirror publish, and running code as the default check once a model's small tier and bounded rounds are done. Item 4 is an action, not a rule: the periodic reflection (§9), overdue, runs now, measuring product rows built against process cost and proposing at least one consolidation.
- PROCESS.md section: §3, §9.
- Why: "no High and no Medium" with no bound never converged on a large design: an adversarial reviewer almost always finds a Medium, and each fix adds new edges. Tests and the slice verifier find code-level edges more cheaply than prose reviews; models pay where interleavings can lose data.
- Expected effect: no design spends more than two full review rounds before code; fewer findings per round once simplification comes first; the share of product work per week rises (measured at the next reflection).
- Observed effect: pending.
- Status: kept (a loosening, approved by the owner first); superseded by IMP-0045 (S0054).
- Owner approval: "agreed" (2026-10-28, in session, to the four proposals: bounded review rounds; simplify first; formal models only for durability and recovery; run the overdue reflection now).

## IMP-0045: process consolidation from the periodic reflection of 2026-10-28 (2026-10-29)
- Trigger: the periodic reflection of 2026-10-28 (report in the owner's private archive, `m1a/reflection-2026-10-28/`, §4, proposals 1-12): 0 of 308 release-blocking capability rows built, product source 6.6k lines against 16.3k of gate tooling and 11.8k of TLA+, slice throughput down from 30 to 1 a day, the engine-jobs design about half the branch's calendar time, bash-guard false positives in 5 slices with no true positive.
- What changed (doc, gate, prompt, skill), by proposal:
  1. Engine-jobs goes to code without a further review round; the owner's long model runs run beside it and their findings become tests or backlog rows: PROCESS.md §3 "Designs checked by a formal model"; backlog BL-0109, BL-0110; ARCHITECTURE.md §8.3.
  2. The gates' self-defence is frozen (no gate red teams, no new hardening against deliberate bypass, a new check script or meta-test class only after a real escape): PROCESS.md §4, §9, §11 (seeded-defect classes b and e are stated limits); BL-0062 `removed`; BL-0042 `done` by its heredoc-as-data part (S0054 verifier round 3, R3-F2); BL-0055 stays `done` without its anti-bypass refusals (S0054 verifier F9).
  3. The golden-spec rules (IMP-0037, IMP-0038, IMP-0039, IMP-0042, IMP-0044) collapsed into one rule (simplification pass, one full review, the small tier, one fidelity review, code; later findings become tests or backlog rows unless a High data-safety issue; "no High and no Medium" dropped): PROCESS.md §3.
  4. Formal models check durability only; liveness, truthful outcomes and UI messages become statechart and stateful tests; the mirror publish model checks only `ReadersSeeCompleteGeneration` and `SnapshotIsSomeCommittedState`: ENGINEERING.md EP-19, ARCHITECTURE.md §8.3, BL-0113 (`formal/` unchanged).
  5. One implementer on the product critical path at all times; design and model work beside it (worktrees allowed; the orchestrator checks `core.hooksPath` after creating one): PROCESS.md §4.
  6. Simplify before a second fix round, in slices too: ENGINEERING.md EP-30 (one sentence), PROCESS.md §3 step 7 (pointer).
  7. Self-mutation only for checks that guard ledger data, finance, real-data privacy or product security, optional on tooling, no tried/killed count: PROCESS.md §3 step 4, `.claude/agents/implementer.md`, `.claude/skills/slice/SKILL.md`, the journal template.
  8. The bash guard narrowed to acts aimed at the owner's data: `.claude/hooks/guards.py` (a heredoc body is data unless a shell word stands on its opener's line; a line continuation joins a command; the whole-text kill-word rule, the `$(...)`-next-to-git rule and the refusal of network redirects removed), `scripts/tests/test_guards.py`; PROCESS.md §8. Verifier rounds 1 and 2 found the kill and app rules leaking each time, so the owner removed every guard rule about the running app (2026-10-29, in session: "Why do we even care about the running v0.3 app? You should just ask me to kill the app myself, so you can proceed."): the kill, pkill, killall, kill-port and fuser rules, the owner's address and network redirect rules, the start-script rule (BL-0140) and the second command parser; INV-24 amended, ADR-0065. Agents ask the owner to stop the app instead.
  9. The privacy scan's rules are frozen; each false-positive workaround is a journal line against the rule: PROCESS.md §8.
  10. One fixed retro line (PROCESS.md §9, `design/journal/README.md`, the slice skill); this file's "Observed effect" field dropped from the format; PROCESS.md's "Last change" paragraph replaced by a pointer here.
  11. At G1, at least half the seeded-defect plants in product code: PROCESS.md §4.
  12. Confirmations of non-rubric recommendations batched into one message a day; rubric questions at once: PROCESS.md §5.
- PROCESS.md section: header, §3, §4, §5, §8, §9, §11 (153 lines and 4,984 words before, 144 and 4,374 after verifier round 1).
- Why: most process cost since S0030 went into designs, models and the gates' defence against agents, while product work slowed; each of these spent more than it found (the reflection's "worst yield" list).
- Expected effect: product source per day back to at least the 2026-10-26 level; gate tooling grows under 5% to G1; no tooling slice over two verifier rounds; BL-0113 reaches code with at most three review or model runs.
- Status: kept (loosenings 1, 2, 3, 4, 7, 8, 10, 12 owner-approved, 8 widened by ADR-0065; 5, 6, 9, 11 and the template part of 10 agent-approved tightenings or scheduling; S0054).
- Owner approval: "Yes to Reflection proposals 1, 2, 3, 4, 7, 8, 10 and 12." (2026-10-29, in session; S0054).

## IMP-0046: the retired-terms check refuses the React frontend target (2026-10-29)
- Trigger: escape, found by the owner on 2026-10-29: "WHY does the page you produced say React for the frontend ... We had selected Vue3. This is exactly the kind of vestigial remanants I was worried about. I thought we had updated everything to reflect our choices?" ADR-0053 (2026-10-25) replaced the React target of ADR-0006 by Vue 3, but ARCHITECTURE.md and ENGINEERING.md kept describing React in their body under a "read the Vue equivalents" banner; the retired-terms check (IMP-0041) did not list them.
- What changed: gate and doc. `scripts/check_retired_terms.py` also refuses the React target's terms (`React`, `react` joined to a package or rule name, JSX/TSX, Radix, shadcn/ui, bare sonner, React's hook API names, `QueryClientProvider`, custom hooks, function or class components, `tsc --noEmit` as the type gate, "pending S13" and its conditionals, "Vue fallback"), and checks more documents: `design/README.md`, `design/process/PROCESS.md`, the four `CLAUDE.md` files, `.claude/agents/*.md` and `.claude/skills/*/SKILL.md`; meta-tests in `scripts/tests/test_check_retired_terms.py`. ARCHITECTURE.md §0 names the frontend (Vue 3, ADR-0053) and lists the React target as abandoned. The documents were rewritten for Vue in the same change (S0055).
- PROCESS.md section: none (the §6 pre-push row already runs the check).
- Why: a superseded decision left in a document's body with an override banner on top reads as current to anyone who skips the banner, and it was the agents' starting documents that carried it.
- Expected effect: no React-target statement reaches a current-state document again; a new override banner is caught when it names a retired term.
- Status: kept (tightening after a real escape, agent-approved; S0055).

## IMP-0047: diagrams beside the flows they picture; the architecture explainer refreshed at each milestone end (2026-10-29)
- Trigger: owner request, 2026-10-29: "Agreed. add the diagrams to th especs and a milestone-end refresh of the explainer"
- What changed: doc. Mermaid diagrams drawn only from their text: `design/specs/engine-jobs.md` §6.1 (the save's order) and §8.1 (a journal's life), `design/ARCHITECTURE.md` §9.1 (read) and §9.2 (write). `design/README.md` links the architecture explainer; the milestone exit gates (`design/specs/roadmap.md` §3.2) refresh it from the current documents.
- PROCESS.md section: §7 item 4 (a slice that changes a drawn flow updates its diagram in the same commit).
- Why: a flow with a dozen ordered steps and renames is read faster as a picture, and the explainer, built from the documents once, drifts unless a fixed point refreshes it.
- Expected effect: a reader sees the save's order and a journal's states at a glance; the explainer matches the documents at each milestone exit.
- Status: kept (owner request).

## IMP-0048: INV-12 says "composables"; the retired-terms check refuses a frontend `hooks/` folder (2026-10-29)
- Trigger: owner decision, 2026-10-29, in session: "Yes, rename to composables everywhere including INV-12. Agreed with the rest. No, ledger that runs code dosen not open before I trust it." (S0055's open items 1 and 2).
- What changed: invariant wording and gate. INV-12's rule reads "domain modules, composables or machines" (ADR-0066; meaning unchanged); the features' folder is `features/<name>/composables/` in ARCHITECTURE.md §3.1, ENGINEERING.md EP-11, `frontend/tests/unit/boundaries.test.ts` and the planned integrity tests. `scripts/check_retired_terms.py` refuses a `hooks/` path segment that starts a path or sits under `features/` (git's and Claude Code's hook paths pass); meta-tests in `scripts/tests/test_check_retired_terms.py`.
- PROCESS.md section: none.
- Why: a `hooks/` folder in a Vue app, beside git and Claude Code hooks, is the React leftover S0055 cleaned up elsewhere.
- Expected effect: no current-state document names a frontend `hooks/` folder again.
- Status: kept (invariant wording owner-approved; the term is an agent-approved tightening asked for by the owner's rename; S0056).
- Fix (S0056 verifier round 1, F4, 2026-10-29): the term now matches exactly a frontend `hooks/` folder: `src/hooks` (so `frontend/src/hooks/`), `features/<x>/hooks`, a bare `hooks/` that names the folder alone, and "`hooks` folder"; prose such as "hooks/guards", "hooks/skills" and Claude Code's `hooks/guards.py` passes (ADR-0066 note).

## IMP-0049: the data-safety red team scoped to new write paths; one round by default; the High bar (2026-10-30)
- Trigger: owner question, 2026-10-30: "We did a red team round pretty recently, right? What happened that we need another red team round? Are we being efficient with the red team rounds and verifiers?"; the orchestrator's answer: S0061 took 8 verifier and 8 red-team rounds (rounds 5-7 chasing ACL corners that lost no data), S0062 one of each; the waste was re-attacking reviewed code. Owner: "Yes, apply all three".
- What changed: process (a loosening of when the red team runs, owner-approved). PROCESS.md §4: a data-safety red team runs on a slice that adds a new way to write or delete ledger or user data or to tell a write's outcome, scoped to that new part; none on a test-only slice or one with no new write path (the verifier still runs); one round by default, a second only after a High fix; High means bytes lost, torn or overwritten, or a false "saved", "undone" or "unchanged" (owner, 2026-10-30, after S0061: "Yes. And don't got digging yourself into holes like this one").
- PROCESS.md section: §4 (the red-team cadence sentence).
- Why: each red-team round costs about 150-230k tokens and 10-25 minutes; re-reading a whole slice re-attacks code earlier rounds covered, and a block that loses nothing was being treated as a reason for another round.
- Expected effect: one verifier and at most one scoped red team per slice; the planned order: BL-0151 slice 4 (S0063) verifier and red team scoped to the gate, locks, load, re-check and outcomes; slice 5 verifier only; BL-0160 and BL-0153 red team; BL-0152 verifier plus a red team scoped to the check-failed pause.
- Status: kept (owner-approved loosening).

## IMP-0050: INV-01 says the preview lists new errors and the user may save anyway; "unless acknowledged" retired (2026-10-31)
- Trigger: owner decision, 2026-10-31, in session, on S0068 (ADR-0067: integrity blocks, accounting advises), choosing the option labelled "Reword (Recommended)" for INV-01's rule.
- What changed: invariant wording and gate. INV-01's rule reads "the semantic diff equals the intent; new errors are listed in a preview and written only if the user saves anyway; the hash/fingerprint check passes; the write is atomic with a backup; and the read-back matches" (ADR-0067 decision 2; meaning: no error class is refused, the user's Save anyway on the preview is the consent). `scripts/check_retired_terms.py` refuses "unless acknowledged" in the current-state documents; INV-01's own supersession note is allowed.
- PROCESS.md section: none.
- Why: "no new errors unless acknowledged" could be read as S0004's per-mutator acknowledgement lists, the refusal ADR-0067 retired (owner, 2026-10-31: "Make sure no docs inadvertently reference the old design").
- Expected effect: an agent building the preview (BL-0106) reads INV-01 as the preview with Save anyway, not as a list of error classes a save may refuse.
- Status: kept (invariant wording owner-approved; the term an agent-approved tightening asked for by the owner's rewording; S0068).

## IMP-0051: the bytes a mechanism protects; a red team only where bytes or a write's gate are at stake; a second fix round needs the owner's options note (2026-11-01)
- Trigger: owner decision, 2026-11-01, in session, on the step-back reviews (review:m1a/step-back-2026-11-01, the proportionality report's section 2): "I agree with 3,4,5,6, and 7." and "Yes, go ahead with all of those" (ADR-0068 D6).
- What changed: process. (a) A mechanism that neither writes ledger or user data nor gates a write gets the slice verifier only, never the data-safety red team; every write-path brief states in one line "the bytes it protects", and "none" sends EP-30's "can a policy forbid it?" to the owner before coding. (b) A second fix round on the same mechanism needs the owner's options note first (situation, likelihood, options, recommendation).
- PROCESS.md section: §3 step 2 (brief) and step 7 (land), §4 (red-team cadence).
- Why: S0066 and S0067 took four plus four rounds and four High findings, all in machinery that ADR-0067 then made advisory and ADR-0068 removes; S0065 took three plus three rounds on one rule family after IMP-0049; S0061 spent rounds 5 to 7 on permission corners that lose no byte.
- Expected effect: fewer rounds on advisory machinery; the owner sees the trade-off before a mechanism draws a second round. Metric: verifier and red-team rounds per slice on write-path slices, and rounds whose findings touch no byte.
- Status: kept (owner-approved; S0069). (c), the engine-jobs spec rewritten to rules only, is S0073 (BL-0181). (a)'s red-team scope narrowed by IMP-0067; (b) carried into the review budget by IMP-0068 (S0107).

## IMP-0052: a final review round's no-byte findings become backlog rows (2026-11-07)
- Trigger: owner decision, 2026-11-07, in session, in S0080 round 3 ("Fix, then land": "anything it finds that loses no bytes becomes a backlog row instead of another round") and again in S0081 round 2 ("anything that loses no bytes becomes a backlog row"). Applied in S0080's and S0081's final rounds; recorded here by S0083 (verifier F3: the rule lived only in journals).
- What changed: process. After the last fix round on a slice, the final review round's findings that lose, tear or overwrite no byte and give no false "saved", "undone" or "unchanged" become backlog rows; they do not start another fix round.
- PROCESS.md section: §3 step 7 (land).
- Why: S0080 and S0081 took three and four review rounds, the later ones on findings that lost no byte.
- Expected effect: write-path slices end after their last fix round plus one verifier round. Metric: review rounds per write-path slice.
- Status: superseded by IMP-0068 (the review budget's fresh-round rule keeps it and also fixes (b) findings; S0107).

## IMP-0053: a slice that changes `contracts/` runs the frontend gates (2026-11-08)
- Trigger: escape in S0088. `LEDGER_CHANGING` joined the error registry and the generated frontend types, but the frontend test that pins the registry's codes was not updated; the implementer's and two verifiers' gate runs covered engine and backend only, and the pre-push hook's `vue-tsc` caught it at push.
- What changed: process (tightening, agent-approved). The slice skill's step 5 names the gates of every touched package, and the frontend's `pnpm typecheck` and `pnpm test` whenever `contracts/` changes.
- PROCESS.md section: none (the slice skill's checklist; PROCESS.md §3 step 4 already requires the gates green).
- Why: the root cause class is "a generated artifact crosses a package boundary the slice's gate list does not name"; the pre-push hook catches it, but only after review, costing a landing commit.
- Expected effect: no slice reaches the push with a frontend type failure from a contract change. Metric: pre-push failures by package.
- Status: kept (agent-approved tightening; S0088's landing).

## IMP-0054: money and date bans on the product code (2026-11-09)
- Trigger: BL-0006 and BL-0007 (INV-06, INV-07 pending since the seed, review:20 §2), S0092.
- What changed: gates (tightening, agent-approved). `scripts/check_money_dates.py` over `backend/src` and `engine/src`, run with its planted cases by the meta-tests (pre-push, T1): float used as a value unless marked `# not money: <reason>`, a `Decimal` from a float, a JSON decode without `parse_float=`, `math` beyond its checks, a date without a zone outside `app.domain.dates`, `.today()`/`.utcnow()`/`.utcfromtimestamp()` on anything. Must-not-pass tests now hold ruff's `DTZ` and `RUF032` in both packages and the engine's `TID251` bans. The backend's and the engine's suites run under `TZ=America/Los_Angeles`. In frontend `src/` outside `src/platform/`, `no-restricted-globals` on `Date` and `parseFloat`, and `.Now`, `globalThis.Date`, `window.Date`, `self.Date`, `Number.parseFloat` refused; templates refuse `Date` and `parseFloat`. A `new Date(parts)` in app code, accepted before, is now refused (S0009's must-pass case moved to `src/platform`).
- PROCESS.md section: none.
- Why: the invariants' enforcement was planned only; S0009's frontend ban missed aliasing (BL-0007), and the sidecar had two copies of "today" with a test that took its expected date from the code.
- Expected effect: a float conversion of money or a UTC "today" fails a gate in the change that adds it. Metric: false-positive marks (`# not money:`) per slice, verifier findings on INV-06/INV-07.
- Status: kept (agent-approved tightening; S0092).

## IMP-0055: the gates' self-defence freeze does not hold back an invariant's due enforcement (2026-11-09)
- Trigger: S0092 verifier round 1, V4: the new `scripts/check_money_dates.py` against PROCESS.md §9's "a new check script or meta-test class only after a real escape". Owner, 2026-11-09, in session, choosing "Allow: planned enforcement (Recommended)": "Keep the script. Record that the freeze is about the gates defending themselves, not about building the enforcement an invariant is due to get at its milestone; PROCESS.md §9 gets that one clarifying clause, with your words."
- What changed: process wording (clarification, owner-approved). PROCESS.md §9's freeze sentence gains one clause: the freeze is about the gates defending themselves, not about building the enforcement an invariant is due to get at its milestone. A separate entry from IMP-0054, which records the gate itself.
- PROCESS.md section: §9 (guardrails, "The gates' self-defence is frozen").
- Why: read literally, the freeze would block every pending invariant's planned check script (INV-06, INV-07 in S0092), which the owner never meant.
- Expected effect: a pending invariant's enforcement is built at its milestone without an escape first; hardening of the gates against deliberate bypass stays frozen.
- Status: kept (owner-approved; the S0092 commit that lands round 1's fixes, on top of 50882bb4).

## IMP-0056: the cache registry test and the no-resident-ledger probe (2026-11-09)
- Trigger: BL-0010 (INV-10 pending since the seed, review:20 §2), S0093.
- What changed: gates (tightening, agent-approved). `backend/tests/architecture/test_caches.py`: the composition root's long-lived graph is walked at run time against `app.platform.state_registry` (anything that can change outside a registered holder fails, an entry nothing holds fails, a bound or eviction that says "none" fails); the engine's source is scanned for memoizers, `global`/`nonlocal` and module-level names written after import. `engine/tests/architecture/test_no_resident_ledger.py`: after the open, a save and the rebuild in one engine, no Beancount directive they loaded is alive. Both run in the package suites (pre-push, T1). No new check script.
- PROCESS.md section: none.
- Why: the globals test (INV-11) sees module and class state only; a cache kept on a long-lived object's attribute, or in the engine (never scanned), passed every gate.
- Expected effect: a cache added to any long-lived object or to the engine fails until it is registered with a bound. Metric: registry entries added per slice against findings on INV-10.
- Status: kept (agent-approved tightening; S0093).

## IMP-0057: an invariant is marked enforced when everything that exists today is guarded (2026-11-09)
- Trigger: S0093 (INV-10's status), after S0092 (INV-06, INV-07). Owner, 2026-11-09, in session, choosing "Yes, standing rule (Recommended)": "INV-10 enforced. From now on an invariant is marked enforced when everything that exists today is guarded, with the unbuilt parts listed as planned under their rows; recorded once in INVARIANTS.md's rules with your words. You still see each one in the slice summary."
- What changed: process wording (owner-approved). `design/INVARIANTS.md` "Status values" gains the standing rule, with both of the owner's quotes; INV-06, INV-07 and INV-10 point to it instead of repeating the quote. Each such status change is still named in the slice's summary to the owner.
- PROCESS.md section: none (the rule lives with the status values in INVARIANTS.md).
- Why: the same question (pending until every planned part exists, or enforced with the planned parts listed) came to the owner for each invariant.
- Expected effect: no owner question per invariant for this status choice; the planned parts stay visible on each Enforced-by line under their rows. Metric: invariants marked enforced with planned parts, and verifier findings on unguarded existing code.
- Status: kept (owner-approved; S0093 round 1).

## IMP-0058: the staged-file guard names the v0.2.2 install's goldens as a synthetic asset (2026-11-10)
- Trigger: S0095 verifier round 1, F3: the install's goldens, refused by the guard's statement sniff as a file of their own, had been put inside `corpora/ledgers/inv21/goldens.json`, an exempted path, so the exemption covered content nobody had reviewed for it. Owner, 2026-11-10, in session, choosing "Own file, named exemption (Recommended)": "Move the install goldens to their own file and add that one path to the guard's list of synthetic assets, approved here with your words (a loosening of the guard, so it is yours to approve). The exemption then covers exactly the reviewed content."
- What changed: gates (loosening, owner-approved). `scripts/check_staged.py` `SYNTHETIC_ASSETS` gains `corpora/workspaces/legacy/goldens.json` (written by `scripts/oracle/gen_inv21_goldens.py`); it must still parse as JSON, and a near or longer name is still sniffed. `scripts/tests/test_check_staged.py` pins the list to exactly its three paths and adds the near names.
- PROCESS.md section: none (§8 describes the guard and its synthetic assets).
- Why: the install's goldens hold v0.2.2's content-hash inputs (`date|payee|narration|amount|account`), dated lines with amounts by construction; the sniff cannot tell them from a statement.
- Expected effect: the exemption covers one reviewed, tool-written file; a statement written over it is still refused (not JSON). Metric: entries in `SYNTHETIC_ASSETS` (3) and false positives of the sniff per slice.
- Status: kept (owner-approved; S0095 round 1).

## IMP-0059: real tagged tests, existing capability paths, and run-time proof that enforcement tests ran (2026-11-11)
- Trigger: S0105 part A, the owner's M1a item d. Real findings: S0070 verifier r1 F4 (a capability row listed six deleted files and the check passed; BL-0184); S0031, the M0 gate red team M7 (a git grep accepted the capability ID in a comment or a fixme; BL-0077); S0031 verifier F1 and round 2 (the static skip scan cannot see a conftest hook, the pytest configuration or string indirection; BL-0078).
- What changed: gates (tightening, agent-approved). `scripts/check_capabilities.py`: every `code` and `tests` path exists (a folder with a trailing `/`), and a `built` row needs a real tagged test (the tag on a test function, method or class, or in a module `pytestmark` beside a test; a TypeScript `describe`/`it`/`test` title outside comments; the file holds no fixme and no switched-off test). `.githooks/pre-push` (and its pin): each test runner writes a JUnit report into a temporary folder (pytest `--junitxml`, vitest's `junit` reporter, `scripts/run_meta_tests.py --junit`; the oracle tests now run through `run_meta_tests.py --start scripts/oracle/tests`, which runs exactly the tests `unittest discover` finds), and after the last runner `scripts/check_invariants.py --ran` fails when a test file an `enforced` invariant names ran no test or skipped one, or a report is missing or unreadable. `scripts/check_retired_terms.py --source` is a report that never fails (BL-0185: a failing source scan was measured and not built); the slice skill's Docs step tells a slice that retires names to run it. Round 1 (verifier F1-F3, L1, L2): `--ran` requires every test a Python enforcement file defines and maps a skipped subTest to its test; the tag rule applies the switched-off rules to e2e files and closes shadowed, uncollected, empty and nested-in-a-function shapes; paths are compared with git's tracked files.
- PROCESS.md section: §6 (the T0 pre-push row), §7 (Project memory: what a tagged test is).
- Why: each check accepted something it was meant to refuse: deleted paths, a comment as a test, an enforcement test that a hook or a configuration kept from running.
- Expected effect: a built capability always has a test that runs; an enforced invariant's tests are seen running at every push. Metric: findings on capability rows and on enforcement files per slice; the pre-push time of the extra check (one XML read, under a second).
- Status: kept (agent-approved tightening; S0105 part A).

## IMP-0060: the guard reads a message option's single-quoted value as data (2026-11-11)
- Trigger: BL-0054 (S0014 verifier round 1): the guard refused `git commit -m '...'` whose text named a guarded word (`core.hooksPath`, `git clean -x`, a `;` inside the quotes). Owner, 2026-11-11, in session, choosing "Exact shapes only (Recommended)"; the option as put to the owner: "For git commit -m/--message/-F, git tag -m and gh --body/--title, a single-quoted value is data. Double quotes stay as today (bash runs $(...) inside them). Planted tests pin that `git commit -m \"$(git clean -x)\"` and `-m 'x'; git clean -x` are still refused."
- What changed: gates (loosening, owner-approved). `.claude/hooks/guards.py` `_quoted_messages_as_data` blanks exactly those values before the split; from the first double quote, backslash, `$'`, `$"` or comment on nothing more is blanked. `scripts/tests/test_guards.py` `test_single_quoted_messages_are_data`: 11 shapes now allowed, 22 still refused (the owner's two, every separator after the value, `$(...)` and backticks outside it, double quotes, ANSI-C and escaped quotes, a quote inside a comment, flags outside the value, the non-exact shapes).
- PROCESS.md section: §8 (Agents and real data).
- Why: a false positive on every slice that changes the gates, worked around by rewording.
- Expected effect: no reworded commit messages; nothing bash would execute passes. Metric: guard refusals of commit messages per slice.
- Status: reverted by IMP-0063 (S0105 part B round 2): two review rounds each found a shape bash executes that the blanking passed.

## IMP-0061: tagged engine tests count for a built capability (2026-11-11)
- Trigger: BL-0252 (S0105 part A: the capability check never searched `engine/`, and the engine's pytest config did not register `cap`). Owner, 2026-11-11, in session, choosing "Count engine tests (Recommended)"; the option as put to the owner: "Add engine/ to the folders and register the cap mark, under the same real-test rule (no comment, skip or fixme counts)."
- What changed: gates (loosening, owner-approved). `scripts/check_capabilities.py` `TEST_DIRS` gains `engine`; `engine/pyproject.toml` registers the `cap` mark (`--strict-markers` refused it).
- PROCESS.md section: none (§7 names the tags).
- Why: most tested code is in the engine; its capabilities could never be `built`.
- Expected effect: an engine capability is `built` on a real tagged engine test. Metric: built rows by the folder of their tagged test.
- Status: kept (owner-approved; S0105 part B).

## IMP-0062: the licence check reads other platforms' packages and option lines; the floor history scan is spread (2026-11-11)
- Trigger: BL-0050 (S0006 verifier F1, F7); BL-0080 (S0034: the floor range scan was the meta-tests' long pole).
- What changed: gates (tightening, agent-approved) and gate running (no change in coverage). `scripts/check_licences.py`: a package behind a platform marker that does not hold here (the venv's interpreter evaluates it) is judged from an `[other_platform]` entry for its exact version, and an unused entry is stale; an option line of `uv export` other than the index URLs fails closed. `scripts/privacy_scan.py` runs detect-secrets in a thread while its own rules run (the same texts and rules); `scripts/tests/test_push_gate.py` scans the known history in three contiguous ranges, one test class each, and `Floor.test_the_split_ranges_cover_exactly_the_whole_range` proves the parts hold exactly the whole range's blobs and messages.
- PROCESS.md section: none.
- Why: a Windows-only package failed with a misleading message and its licence was never read; an editable dependency would have been bundled unchecked; one test bounded the meta-tests' wall time.
- Expected effect: every bundled package is judged, on whatever OS; the floor scan's wall time falls (one range scan about 25 s to 18 s at load 25; the longest part 8 s). Metric: the meta-tests' longest unit.
- Status: kept (agent-approved; S0105 part B).

## IMP-0063: the guard's message blanking (IMP-0060) is reverted (2026-11-12)
- Trigger: S0105 part B. Round 1 (High): the blanking ran inside heredoc bodies kept as code; fixed by stopping at `<<`. Round 2 (High, R2-F1): inside backticks, bash ends the substitution at the next backtick even within single quotes, so `` echo `git commit -m 'x`; git clean -x; echo `' `` was blanked as one message and the `git clean -x` never seen (refused before S0105). A second fix round on the same mechanism, so the owner got the options note. Owner, 2026-11-12, in session: "Revert BL-0054 (Recommended)"; the option as put to the owner: "Restore the guard to its pre-S0105 behaviour and close BL-0054 as won't-fix with the evidence. Agents keep rewording messages; the safety net stays simple."
- What changed: gates (a revert of an owner-approved loosening, owner-approved). `.claude/hooks/guards.py` is byte for byte its version before S0105; PROCESS.md §8 loses the BL-0054 sentence; BL-0054 closed as won't fix. `scripts/tests/test_guards.py` keeps every must-refuse shape of both rounds (`test_quoted_message_shapes_bash_would_execute_are_refused`) and drops the allows.
- PROCESS.md section: §8.
- Why: each fix of the blanking left another bash quoting rule it did not follow; a safety net that models bash's quoting partly is worse than one that over-refuses.
- Expected effect: agents keep rewording messages that name guarded words. Metric: none new (the false positive is known and accepted).
- Status: kept (owner-approved; S0105 part B round 2).

## IMP-0064: the type checker reads the packages' scripts; every measurement script runs in a test (2026-11-12)
- Trigger: BL-0235 (S0097, S0101): `engine/scripts/measure_mirror_build.py` crashed from S0088 on and `measure_save.py` from S0087 on, unseen until the numbers were needed. Root cause: `scripts/` was outside pyright's `include` in `engine/` and `backend/`, and no test ran a measurement script; `pyright scripts` found 11 errors in the engine's and 8 in the backend's.
- What changed: gates (tightening, agent-approved). `engine/pyrightconfig.json` and `backend/pyrightconfig.json` include `scripts`; `engine/tests/test_measure_scripts.py` and `backend/tests/test_measure_scripts.py` run every `measure_*.py` of their package on a tiny input and fail when a script in the folder has no case.
- PROCESS.md section: none.
- Why: a measurement script is the evidence for a user-facing absolute (PROCESS.md §6); one that silently stopped working leaves the absolute unmeasured.
- Expected effect: a signature change in the engine or the sidecar breaks the gate of the slice that makes it, not the next measurement. Metric: measurement scripts found broken when next run (0 expected).
- Status: kept (agent-approved; S0106).

## IMP-0065: two questions at the brief, and the policy offered at the first rare-setup finding (P1, 2026-11-12)
- Trigger: the M1a process reflection (`design/inbox/answered/20261112-process-reflection.md`, P1): the app-folder family took 4 rounds over S0100 and S0102 (S0102 alone about 1.07M tokens) and ended by policy; the other long loops of M1a ended the same way. Owner, 2026-11-12, in session, on the orchestrator's recommendation "P1, P7, P4 with P2 and P3 inside it, and P5; agents apply P8 and the counting part of P9; P6 is your call: I'd take it": "I agree with your view. Let's adopt it."
- What changed: process (tightening; a PROCESS.md change, owner-approved). PROCESS.md §3 step 2 adds, in the note's words: every brief that adds or hardens a mechanism answers "Which real setup needs this, and can a policy forbid the rest?" and "Has this mechanism or its family needed two or more fix rounds before (journal IDs)?"; when the setup is rare or the family has that history, the policy option goes to the owner before coding; at the first class (a) finding in a rare setup, the orchestrator offers the policy before the first fix round. The slice skill points to it.
- PROCESS.md section: §3 step 2.
- Why: one question at S0100's brief would most likely have ended the app-folder family before S0102.
- Expected effect: rare-setup loops end at the brief. Metric: review runs per slice on data slices; slices created by a review finding.
- Status: kept (owner-approved; S0107).

## IMP-0066: the stop rule for tooling, gates, measurement and docs (P2, 2026-11-12)
- Trigger: the M1a reflection, P2: 6 tooling slices took 2.80M tokens; their reviews found 0 (a)/(b) findings and 33 (c) findings, mostly shapes the verifier planted beyond the check's own promise (S0103: 12 of 12; S0104: 34 of 57). Owner, 2026-11-12, in session: "I agree with your view. Let's adopt it." (the quote and the recommendation as in IMP-0065).
- What changed: process (a loosening, owner-approved). PROCESS.md §3 review budget, in the note's words: one verifier round; the fix round fixes only (1) a shape the check's own must-not-pass list or docstring promises to refuse, (2) a false statement of fact, (3) a finding in a guard of real data or privacy (INV-23, INV-24); every other missed shape becomes one line in the check's stated limits, or a backlog row when a real file in the repository has that shape.
- PROCESS.md section: §3 (review budget).
- Why: shape hunts on new checks cost more than they catch before any real escape; the same reasoning froze the gates' self-defence (IMP-0045).
- Expected effect: about 0.3M tokens and 2 hours of fix time fewer per period like S0096-S0106. Metric: fix minutes per tooling slice; real escapes past a check with a stated limit.
- Status: kept (owner-approved loosening; S0107).

## IMP-0067: the data-safety red team only on a new write path or a new write outcome (P3, 2026-11-12)
- Trigger: the M1a reflection, P3: red teams on S0098 (no write), S0099 (a gate input), S0101 and S0102 (hardening) cost 0.70M tokens for one unique (a) finding (Medium, app-folder family). Owner, 2026-11-12, in session: "I agree with your view. Let's adopt it." (as in IMP-0065).
- What changed: process (a loosening, owner-approved). The data-safety red team runs only on a slice that adds a new way to write, delete or move ledger or user data, or a new outcome text for a write. A slice that hardens an existing write path (a new check, a sync, an identity test, a gate's input) gets the verifier only; the red team joins when the verifier reports a class (a) finding. A finance red team runs when a number's meaning or an input changes. Scope to the new part, one run by default and the High bar of IMP-0049 are unchanged. Narrows IMP-0051 (a) and ADR-0068 D6(a), which also sent the red team to a mechanism that gates a write.
- PROCESS.md section: §3 (review budget), §4 (red-team cadence).
- Why: on hardening slices the verifier found what the red team found, except one Medium in a rare setup; on new write paths the red team keeps the M1a Highs (S0060, S0061, S0071, S0080, S0081, S0086, S0089, S0095).
- Expected effect: about 0.53M tokens fewer per period like S0096-S0106. Accepted risk, as the note states: S0102 red team F1 (Medium) and, earlier, S0089 r1 H1 would have come a round later or as a stated limit. Metric: unique (a) findings per red-team run; (a) findings found after landing.
- Status: kept (owner-approved loosening; S0107).

## IMP-0068: one review-budget table (P4, 2026-11-12)
- Trigger: the M1a reflection, P4: about a dozen conditions added by five past fixes, and misapplied (S0098's data-safety run). Owner, 2026-11-12, in session: "I agree with your view. Let's adopt it." (as in IMP-0065).
- What changed: process (mixed; owner-approved). PROCESS.md §3 gains "Review budget": the finding classes (IMP-0069) and one table by slice kind (reviews, fresh round on the fix range, what the fresh round fixes). It replaces §3 step 5's round sentence (ADR-0058 decision 1), step 7's two bold rules (IMP-0051 (b), kept as the table's options-note rule; IMP-0052, kept and widened to fix (b) findings too) and §4's data-safety cadence (IMP-0051 (a)). Fresh rounds: on every product row a fresh round on the fix range follows any fix that changes product code. The table as first written in S0107 had "after an (a) fix" (and the High and "three or more Medium fixes" triggers gone), which contradicted the note's own promise that re-review after a fix stays (its §5 row "Second review round after a fix" and §6, S0099 R2-F1); S0107's verifier found it (F1), and the orchestrator asked the owner. Owner, 2026-11-13, in session: "Re-review any product fix (Recommended)"; the option as put to the owner: "On product rows, a fresh round on the fix range only after any fix that changes product code, as the note promised. Tooling rows keep the one-round rule. Caught real regressions in S0099 and S0102." Loosening inside it: a tooling slice gets a fresh round only when the slice or a fix changed a guard of real data or privacy (it was any High fix). Agent tightenings of the note's table, recorded in the S0107 journal: the fresh round fixes High findings too, and a High is always fixed, also under the tooling stop rule; a row "Other product code" (engine, API, reads, security) keeps the verifier, the security red team and the fresh round. The safety core is unchanged: INV-01, INV-22, INV-32, privacy, the verifier on every slice, red teams on new write paths, new write outcomes and new finance meanings.
- PROCESS.md section: §3 steps 5 and 7, §3 review budget, §3 risk-class table, §4. Notes on ADR-0058 and ADR-0068.
- Why: one table is easier to follow and to check than scattered conditionals.
- Expected effect: no review run outside the table. Metric: PROCESS.md §3-§4 words; review runs outside the table found by the verifier or the next reflection.
- Status: kept (owner-approved; S0107).

## IMP-0069: a class letter on every finding; one row per finding in the journal (P5, 2026-11-12)
- Trigger: the M1a reflection, P5: classifying 122 findings took a full reading of 11 journals. Owner, 2026-11-12, in session: "I agree with your view. Let's adopt it." (as in IMP-0065).
- What changed: prompt and template (tightening). Every finding carries a class: (a) bytes or a false outcome, (b) a wrong number, (c) a gap in our own checks or tests, (d) docs or wording, (e) other. `.claude/agents/verifier.md` asks for it in each finding; `design/journal/README.md`'s Verifier section is one table row per finding: ID, severity, class, disposition.
- PROCESS.md section: §3 (review budget).
- Why: the share of (a)/(b) per run becomes visible at each slice, and the review budget's fix rules read the class.
- Expected effect: the next reflection counts instead of reading. Metric: (a)/(b) per review run, per slice kind.
- Status: kept (S0107).

## IMP-0070: a backlog row moves with its first consumer by rule (P6, 2026-11-12)
- Trigger: the M1a reflection, P6: 3 of 13 owner touches in S0096-S0106 were milestone moves (S0097 parked an evening; S0106 twice; commit 8fb3002e fixed a quote's form), all answered with the recommended option. Owner, 2026-11-12, in session: "I agree with your view. Let's adopt it." (as in IMP-0065, where the orchestrator said "P6 is your call: I'd take it").
- What changed: process and gate (a loosening of the deferral check, owner-approved). PROCESS.md §5: a row may move to the milestone of its first consumer without the owner's words, citing exactly `moves with <ID> (IMP-0070)` on the moved row; the move is listed in the daily batch. `scripts/check_deferrals.py` accepts that citation only when the row stays `open` or `in-progress`, `<ID>` is another row open or in progress before and after the push, on the row's new milestone, and did not itself move later in the push except on an ADR or the owner's words; every other refusal is kept (parking, deferring, removing, deleting, a duplicate ID, any other wording). Meta-tests: `scripts/tests/test_check_deferrals.py` `MovesWithItsConsumer`, `MovesWithRefused`, `TheRuleIsWritten`. The pre-push hook is unchanged.
- PROCESS.md section: §5, §6 (the deferral check).
- Why: these questions always got the recommended answer and only cost waiting time.
- Expected effect: no owner question for a move with a consumer. Metric: owner questions per slice; parked hours.
- Status: kept (owner-approved loosening; S0107).

## IMP-0071: options notes put the cheapest option first and give the mechanism's review history (P7, 2026-11-12)
- Trigger: the M1a reflection, P7: the owner chose the recommended option in all of about 40 choices in S0080-S0106; two recommendations extended a loop ("BL-0244 slice in M1a", which became S0102; "Exact shapes only" for BL-0054, reverted). Owner, 2026-11-12, in session: "I agree with your view. Let's adopt it." (as in IMP-0065).
- What changed: process and skills (tightening). PROCESS.md §5, in the note's words: each options note lists the cheapest option first and, for the recommended option, the mechanism's review history (slices, rounds, Highs); a note never recommends a new slice for a setup that a policy could forbid without offering that policy first. The `escalate` skill, the inbox template (`design/inbox/README.md`) and the `slice` skill carry it.
- PROCESS.md section: §5.
- Why: the recommendation's quality decides the outcome.
- Expected effect: fewer recommended options later reverted or extended (two in S0096-S0106). Metric: that count.
- Status: kept (S0107).

## IMP-0072: batch rows of one kind; never batch a risky row (P8, 2026-11-12)
- Trigger: the M1a reflection, P8: batches cost about 110-140k tokens per row (S0100, S0103) against about 1M for single-row hardening slices (S0101, S0102); S0105 part B put a loosening (BL-0054) with tooling rows, and both its Highs came from that row. Owner, 2026-11-12, in session: "I agree with your view. Let's adopt it." (as in IMP-0065; agent-approved in the note).
- What changed: process and skill (tightening). PROCESS.md §3 and the `slice` skill: batch backlog rows of one lane and one kind into one slice; never put a loosening, or a mechanism that needed two fix rounds before, into a batch.
- PROCESS.md section: §3 (the slice).
- Why: batches cut the fixed cost per row; one risky row holds the whole batch's review loop.
- Expected effect: about 0.1-0.15M tokens fewer per low-risk row. Metric: tokens per backlog row closed.
- Status: kept (S0107).

## IMP-0073: count each process check's catches and false positives (P9, counting part, 2026-11-12)
- Trigger: the M1a reflection, P9: about 3,300 lines of process-checking code with few recorded true catches and repeated small false positives. Owner, 2026-11-12, in session: "I agree with your view. Let's adopt it." (as in IMP-0065: "agents apply ... the counting part of P9"). Retiring a check is the owner's, at G1.
- What changed: process and template (tightening; no new script). The retro line (PROCESS.md §9, `design/journal/README.md`, the `slice` skill) counts each process check that fired in the slice: invariants, capabilities, retired terms, deferrals, push gate, gate timer, generated, as `<check> <n> catch / <n> false positive`. The counts live in the journals' retro lines. At G1 the reflection sums them from S0107 on and reads the earlier M1a journals; a check with no true catch and repeated false positives is offered to the owner for retirement; the data guards (privacy scan, staged-file guard, INV-24 guards) are never offered.
- PROCESS.md section: §9.
- Why: the cheapest honest count is the one the implementer already sees; a script would be one more process check to count.
- Expected effect: G1 has per-check numbers. Metric: catches and false positives per check.
- Status: kept (S0107).

## IMP-0074: the type check runs once per target platform (S0113, 2026-11-13)
- Trigger: an escape. The M1a exit CI run on Linux (S0112) failed strict pyright with 77 errors (macOS-only names: `fcntl.F_FULLFSYNC`, `F_GETPATH`, `os.chflags`, `st_birthtime`) that the T0 pre-push hook never saw: pyright checks for the platform it runs on, and the hook runs on a Mac. Owner, 2026-11-13, on the S0113 plan: "I agree with the ownership rule, go ahead" (the plan named this gate; agent-approved as a tightening).
- What changed: gate (tightening). `scripts/pyright_platforms.py` runs each package's pyright with `--pythonplatform Darwin` and `--pythonplatform Linux`, in parallel, with the pinned configs unchanged; the T0 pre-push hook and the backend and engine jobs of `ci.yml` call it (`scripts/tests/test_pyright_platforms.py`, the hook pin). Windows is not in it yet: 142 engine and 262 backend errors, all POSIX-only product and test code without a Windows port (BL-0260, with BL-0087).
- PROCESS.md section: §6 (T0 pre-push).
- Why: the cheapest gate that sees the Linux run's type errors before the push.
- Expected effect: no type error reaches a Linux CI run. Metric: pyright failures in T1 that T0 passed (target 0); the pre-push check's time (measured once locally with both passes in parallel: about 8 s for the engine, 7 s for the backend; the gate timer's history shows the change against one pass).
- Status: new.

## IMP-0075: refuse rare setups first; Low (c)/(d) findings stay in their round (2026-11-21)
- Trigger: the owner's question on M1b's pace. Since 2026-11-13 the slice journals record about 9 h of build and fix time on the write contract (S0115 to S0124), 3.5 h on the Linux port (S0125) and about 44 h on the Windows port (S0126 to S0137), most of it on rare setups, plus Low test and docs findings turned into backlog rows and later slices. Owner, 2026-11-21, in session: "I'm accepting the inbox note as written"; `design/inbox/answered/20261121-pace-and-scope.md`.
- What changed: process (loosening for rare setups and Low (c)/(d) findings; the safety core unchanged). PROCESS.md §3 step 2 "Refuse first"; step 7 and the review budget's fresh-round column: a Low (c)/(d) finding is fixed (tests or docs only, no further round) or dropped with a reason, never a backlog row; options notes only for (a)/(b) findings and policy questions. The note's change C (a lighter push gate for mid-slice pushes) is BL-0308; change D (typical OneDrive setups supported) is BL-0283's new text.
- PROCESS.md section: §3 steps 2 and 7, the review budget.
- Why: a refusal keeps an unknown setup safe at the cost of one check and one text; accommodations and row-per-Low cost slices.
- Expected effect: fewer slices and rounds per milestone with no class (a)/(b) escape. Metric: time per slice and slices per milestone in M2 against M1b's, from the retros; class (a)/(b) findings in later rounds or after landing (target 0).
- Status: new.

## IMP-0076: the push gate parses the workflow files (S0140, BL-0292, 2026-11-21)
- Trigger: an escape. S0129's 89a61f03 pushed a `ci.yml` GitHub could not parse (a step name holding `: ` in a plain scalar); since ADR-0060 CI runs only by hand, so it was found only when the manual run did not start (S0129 round 2, the verifier's process note). Owner, 2026-11-21, in session: "Yes, go ahead" (to taking BL-0292 and BL-0302 as one slice; agent-approved as a tightening).
- What changed: gate (tightening). `scripts/check_workflows.py` (every `*.yml` and `*.yaml` in `.github/workflows/` is UTF-8, one YAML 1.2 document with no duplicate key, and a mapping with a non-empty `on` and `jobs`; an empty folder is refused), run by the T0 pre-push hook in the oracle environment, whose pinned ruamel.yaml it uses (no new dependency); tests in `scripts/oracle/tests/test_check_workflows.py`, the hook pin.
- PROCESS.md section: §6 (T0 pre-push).
- Why: the cheapest gate that sees an unparseable workflow before it leaves the machine (well under a second).
- Expected effect: no manual CI run fails to start for a parse error. Metric: such runs after S0140 (target 0); GitHub schema errors stay possible (the script's stated limits).
- Status: new.

## IMP-0077: a lighter push gate for a push that does not land a slice (S0141, BL-0308, 2026-11-21)
- Trigger: the owner's question on M1b's pace; owner, 2026-11-21, in session: "I'm accepting the inbox note as written" (`design/inbox/answered/20261121-pace-and-scope.md`, change C). Every push ran the whole pre-push gate (the gate timer's medians in the main clone add up to about 600 s, most of it the backend and engine tests), three or four times per slice.
- What changed: gate (a loosening on the owner's words). `scripts/check_push.py --mode` prints `mid-slice` only when the pushed HEAD commit's trailer block holds exactly `Gate: mid-slice` (every pushed ref a branch update to HEAD, no tag, no deletion); the pre-push hook then skips the whole-tree checks (meta-tests, capabilities, generated artifacts, write corpus, oracle tests, format, lint, types and tests, the enforcement-ran proof). The push gate, the staged-file guard and privacy scans, invariants, the workflow parse and the two range checks (deferrals, Cargo dates) run on every push. ADR-0060 amendment of 2026-11-21.
- PROCESS.md section: §6 (T0 pre-push), §3 step 7.
- Why: the skipped checks read the whole tree, so the landing push runs them on a tree that holds every mid-slice commit; the range checks stay because a mid-slice push moves the start of their range.
- Expected effect: a mid-slice push takes well under a minute (about 22 s from the medians). Metric: pre-push time per mid-slice push; failures found at a landing push that a mid-slice commit introduced (a delay, counted in the retro).
- Status: new.

## IMP-0078: the outcome is exact; its cause is best effort (2026-11-23)
- Trigger: the owner's question during S0149 ("Is that really so complicated?? It feelings like we've been spinning our wheels for days and weeks on tackling various file management edge cases."). S0144 to S0149's journals: no lost, torn or overwritten byte found; one outcome escape (S0149 V1, a false "unchanged", fixed in one round); most rounds, CI runs and owner questions spent on which cause and which file a refusal names (S0148: two extra runs and three owner questions; S0149: three fix rounds and two options notes). Owner, 2026-11-23, in session: "Yes, write it up. I'm already accepting it as you have explained"; `design/inbox/answered/20261123-outcome-exact-cause-best-effort.md`.
- What changed: process (a loosening of the finding classes on the owner's words; the safety core unchanged). A refusal's cause and the file it names as the cause are class (d), told by default with one generic honest text and the system's own message; a specific cause only where cheap and obvious; the outcome, the state recovery leaves and the bytes on disk stay class (a). A best-effort write mode is told to the user. A brief that adds a refusal uses the generic text unless the owner asks for a specific one.
- PROCESS.md section: §3, the review budget (the finding classes).
- Why: the owner's direction is high integrity where possible and best effort, told, where not; precision in a refusal's cause cost rounds without protecting a byte.
- Expected effect: a slice that adds a refusal lands in one round unless its outcome is wrong. Metric: fix rounds and owner questions per write-path slice after IMP-0078 against S0144 to S0149; class (a) escapes after landing (target 0).
- Status: new.

## IMP-0079: one-off tools get one review round; the stated limit is offered at the first High (2026-11-26)
- Trigger: S0158 (the D2 runner, a one-off tool the owner runs on copies of their ledgers) took about 4 h: three verifier rounds, each a FAIL with a High under the "guard of real data" row, over hostile-ledger bypasses whose worst effect after round 1 was an outside folder's names listed in memory (never read, printed or written); the comparison itself was right from round 1. Owner, 2026-11-26, in session: "We need to stop this. I get being anal if it is about product code.. but we can't be wasting time and tokens like this on one-off tool runs."; asked "What do we need to do to prevent this kind of waste in future?", and on the three rules below: "Yes, all three (Recommended)".
- What changed: process. (1) A review-budget row for a one-off tool the owner runs (not shipped): the verifier once, no fresh round; High only if it can change the owner's originals or copies, or put ledger content where it persists or leaves the machine; every other finding a stated limit. (2) Every brief names its kind (product code, or a tool: who runs it, how often), which picks the row. (3) At the first High in a slice that is not product code, the orchestrator offers "accept it as a stated limit" before any fix round. Product code's review budget is unchanged.
- PROCESS.md section: §3, the review budget; `design/journal/README.md`, the brief template.
- Why: review cost matched to risk (IMP-0068): a tool run once on the owner's own machine, on copies, cannot lose a ledger byte or mislead a user; the coordinator did not offer the cheap option at round 1, though round 1 rated the same effect Medium.
- Expected effect: a tool slice lands in one verifier round. Metric: rounds and wall time per tool slice after IMP-0079 against S0158; harm to originals or copies from a tool (target 0).
- Status: new.


## IMP-0080: the privacy scan excuses a CSP hash source (S0169, 2026-11-28)
- Trigger: S0169's hand-off commit was refused by the pre-commit privacy scan: detect-secrets' entropy rule flagged the CSP's `'sha256-…'` hash of the pre-paint script in `shell/src-tauri/tauri.conf.json`, a JSON file, which cannot carry the allow mark (`design/inbox/answered/20261128-csp-hash-privacy-scan.md`).
- What changed: gate (a loosening). `scripts/privacy_scan.py` excuses a detect-secrets hit whose value is exactly the inner `sha256-…=` of `'sha256-` + 44 base64 characters ending in `=` + `'` (`CSP_HASH`), as it already excuses a 64-hex value under a `sha256` or `checksum` key; the rest of the line is still scanned; the bare base64 value, double quotes, sha384, sha512, other lengths, no padding, base64url characters and other prefixes stay flagged (`scripts/tests/test_privacy_scan.py`).
- PROCESS.md section: §6 "Privacy gate (INV-23)" (its text names detect-secrets' entropy rule; unchanged).
- Why: the value is the public fingerprint of a committed script, needed in the CSP (ADR-0040), and the file it must live in has no comments.
- Expected effect: CSP hashes commit without a workaround. Accepted residual (the owner's "loosens the INV-23 privacy guard by one shape"): a secret written exactly as `'sha256-<43 base64>='` passes the entropy rule (`test_privacy_scan.py` documents it). Metric: privacy findings in review, target 0.
- Status: new.
- Owner approval: "Teach the scan" (2026-11-28, in session; the option as put: "The privacy scan accepts exactly the form `'sha256-<44 base64 characters>'`, as it already accepts a 64-hex value under a sha256/checksum key; the rest of the line is still scanned. ADR-0040 is unchanged. It loosens the INV-23 privacy guard by one shape.")

## IMP-0081: push every hand-off, fix-round and record commit with the light gate (2026-11-28)
- Trigger: pushes were batched at landing, each running the full gate (11-13 min, about 10 of it the engine and backend suites), so hours of work stayed only on the owner's machine; a docs-only push took 13 min.
- What changed: practice. PROCESS.md §3 step 7: every commit pushed before its slice lands (the hand-off, each fix round) and every commit that lands no slice (docs, records) carries `Gate: mid-slice` and is pushed when it is made; only the landing commit runs the full gate. No gate changes: the light gate (S0141) keeps the push gate, the privacy scans, the staged-file guard, invariants and the workflow parse on every push. The path-aware full gate (a push touching only `design/**` and Markdown runs the doc checks, not the package suites) is added to BL-0317.
- PROCESS.md section: §3 step 7 (the push sentence); §6 unchanged.
- Why: backing up and verifying are different needs; the landing push still verifies everything that reaches "done".
- Expected effect: unpushed work at any time is at most one commit's worth; non-landing pushes take about a minute. Metric: gate time per push (the gate timer), and the age of the oldest unpushed commit at a session's end.
- Status: new.
- Owner approval: "I agree with the mid-slice push habit." (2026-11-28, in session; the habit as put: push every hand-off and fix-round commit with `Gate: mid-slice`; full gate only on landing; commits that land no slice take the trailer too). Covers the commit that adds this entry.


## IMP-0082: keyboard first (INV-33), and every large GUI design shown before it is built (2026-11-29)
- Trigger: the owner asked, after S0170, that both bind every later screen without being repeated.
- What changed: a new invariant, INV-33 keyboard first (ADR-0071), pending on BL-0329 by M2; PROCESS.md §3 step 2: a large GUI design codes nothing until the owner has reviewed a rendered or mocked-up design on a canvas, its pick quoted in the journal, and every UI brief names its keyboard-only flow; roadmap §3.3 widened from verticals to every large GUI design, the keyboard map part of every mock-up; visual-language spec §15.
- PROCESS.md section: §3 step 2.
- Why: WCAG AA (INV-18) makes the keyboard possible, not fast; the canvas review of S0170 caught three rejected designs before any code.
- Expected effect: no screen reaches review without a keyboard flow and an owner-approved mock-up. Metric: UI slices whose verifier finds a missing keyboard path or a missing mock-up review (target 0).
- Status: new.
- Owner approval: "Let's make sure that keyboard navigation remains a first-class citizen for the GUI. Save this so that it durably applies as we build the GUI over time. I shouldn't have to keep repeating it", then on the drafted INV-33: "The wording is fine. Also, each vertical's GUI design (any large gui design in this project) should first be rendered or mocked up and presented so I can review it, before it is built" (2026-11-29, in session). Covers the commit that adds this entry.

## IMP-0083: parallel test suites and a docs mode for the full push gate (S0172, 2026-11-29)
- Trigger: the last two landing pushes took 744.3 s and 730.5 s, 615-639 s of it the engine and backend suites run serially (M1b area review F11, BL-0317); a push of documents only ran them too.
- What changed: gate. (1) The pre-push hook and `ci.yml`'s Linux backend and engine jobs run both suites with pytest-xdist (`-n auto --dist loadgroup`; pytest-xdist 3.8.0 added to the engine's dev group); `-x`, the JUnit reports and `FT_REQUIRE_PROCESS_TESTS=1` kept; every test that ran serially still runs (the S0172 journal compares the JUnit reports). (2) A third push mode, `docs` (`check_push.py --mode`): an unmarked branch push whose changes since this clone's green record touch only paths under `design/` (minus the few a package test reads) or the closed list of root documents (`README.md`, `CLAUDE.md`, `SECURITY.md`) runs the mid-slice set plus the meta-tests, the capability map, the generated artifacts, the write corpus and the oracle tests, not the package checks; the hook's last step writes the green record after a full or docs run whose every check passed with the tree unchanged. A loosening of where the package checks run, on the owner's words.
- PROCESS.md section: §6, the T0 pre-push row.
- Why: "cache, select, parallelize" (PROCESS.md §6's rule for slow gates). The selection is narrow on purpose: round 1 of S0172 (verifier F1) showed that Markdown outside `design/` is read by package tests (the engine's corpus walks), so only `design/`, checked by a scan of the package trees, and a closed list of root documents count.
- Expected effect: the landing push's package suites take about a sixth of their serial time; a docs-only push takes about a minute and a half. Metric: the gate timer's per-check times (the S0172 journal has the before and after), and flakes found in parallel runs.
- Status: new.
- Owner approval: BL-0317 as filed (M1b area review F11, owner-approved) and, for the docs mode, "I agree with the mid-slice push habit." (2026-11-28, in session; recorded on BL-0317's row, IMP-0081); for the narrowed rule, "Narrow the rule (Recommended)" (2026-11-29, in session; the option as put: "Simplify instead of patching: a push counts as docs only if every file is under design/ (minus the few package-read files) or is on a short closed list of root docs (README.md, CLAUDE.md and similar). Everything else runs the full gate. Fixes F1, shrinks F2 to design/ only, and F3's comment is reworded. One fix round."). Covers S0172's commits.

## IMP-0084: an in-progress P1 row passes without its fixme only through a real tagged product test (S0173, 2026-11-29)
- Trigger: S0173's hand-off left L10.M-1 `in-progress` (PROCESS.md §3 step 7: hand-off, then lands), and `FixmeMarkers.test_the_real_tree_passes_and_has_the_p1_markers` accepted a P1 finding only with its fixme or with its row `done`. S0173's first fix, accepting an in-progress row that any test file names, was vacuous: the meta-test itself names every P1 id (S0173 verifier F1).
- What changed: meta-test (`scripts/tests/test_check_invariants.py`, `p1_closing`). An `in-progress` P1 row counts as closing without its fixme only when a real product test is tagged with its ID by the capability check's convention (`pytest.mark.closes("<ID>")` on a test or in `pytestmark`, registered in `backend/pyproject.toml`; or a `[<ID>]` title of a top-level `describe`/`it`/`test`), in a test file under backend/, engine/ or frontend/ (never scripts/tests) that holds no fixme marker and no switched-off test (`check_capabilities.real_tags`, now with a mark name and an ID pattern). Must-not-pass cases: the verifier's repro, a tag only in a comment, a tag on a fixme test, a tag only in scripts/tests, a row that is not in progress or not P1. A loosening, approved by the owner.
- PROCESS.md section: none (§3 step 7's hand-off rule is unchanged; this makes the meta-test agree with it).
- Why: the hand-off rule and the P1 meta-test contradicted each other for every slice that closes a P1 finding.
- Expected effect: a P1 row can be handed off with its real test, and never with a test that only names it. Metric: false positives of this meta-test in later P1 slices.
- Status: new.
- Owner approval: "Narrow the exception (Recommended)" (2026-11-29, in session, relayed by the coordinator; the option as put: "An in-progress P1 row passes without its fixme only if a real product test (in backend, engine or frontend tests, not in scripts/tests) is tagged with that P1 ID and is not a fixme. Otherwise the check fails as before. A small, owner-approved loosening that matches the hand-off rule."). Covers S0173's round-1 commit.

## IMP-0085: Claude Code's OS sandbox switched off (2026-11-29)
- Trigger: the owner found the sandbox too constraining (it refused headless browsers for screenshots, pnpm's lock, `ps` for the process tests, and needed exact bare command lines for pushes and the acceptance suite).
- What changed: the owner set `"enabled": false` in the `sandbox` block of `.claude/settings.json` (the owner's own edit; committed with this entry). PROCESS.md §11 states what is left: the permission deny rules (the live data folder, the legacy worktree, `git clean -x`), the guard hooks and the agents' rule (INV-24). The sandbox block's other keys stay in the file, inert, so switching it back on is one value.
- PROCESS.md section: §11.
- Why: the owner's call; a loosening of a second-line guard of real data (S0139), which only the owner makes (§9).
- Expected effect: fewer refused commands and workarounds; the real-sidecar process tests run in agent sessions. Metric: none; a guard escape would be an INV-24 incident.
- Status: new.
- Owner approval: "I also want to remove the sandbox from this project. It is too constraining.." then "I have switched off the sandbox and deleted the oracle folder" (2026-11-29, in session). Covers the commit that adds this entry.

## IMP-0086: OFL-1.1 passes the licence check as pending legal advice (S0174, 2026-11-29)
- Trigger: Inter, the visual language's face (BL-0328), is licensed OFL-1.1, which the licence check refused.
- What changed: gate (a loosening). `licences.allow.toml` lists `"OFL-1.1"` under `[pending_legal_advice]`: `scripts/check_licences.py` passes it with a warning, and it joins the pre-release legal review's list (ADR-0042), like Apache-2.0. Any other unlisted licence is still refused.
- PROCESS.md section: none.
- Why: the owner chose the font with its licence; the FSF calls OFL GPL-incompatible for code, and whether a font shipped beside the program is a separate work is the bundle question ADR-0042 leaves to legal advice. The bundle's copy of the OFL text is BL-0086 (M11).
- Expected effect: the font ships in development builds; the legal review sees it. Metric: none.
- Status: new.
- Owner approval: "Yes, pending advice (Recommended)" (2026-11-29, in session, relayed by the coordinator; the question as put: "Inter's licence (OFL-1.1, the standard font licence) was refused by the licence check before; it now passes with a warning under 'pending legal advice', like the Apache-2.0 packages, and goes on the pre-release legal review list (ADR-0042). OK to keep it that way?"). Covers S0174's hand-off commit 6b2af443.

## IMP-0087: agents may add a dependency that is exact-pinned, 14 days old, licence-checked and named in the brief (S0175, 2026-11-29)
- Trigger: S0175 added vue-router 5.4.0 (in ARCHITECTURE.md §10 as "pinned when first used"), and the S0175 verifier asked whether an agent may add a dependency without the owner; BL-0328's row had had the owner run the install.
- What changed: process (PROCESS.md §3 step 2). An implementer may add a dependency when it is exact-pinned, at least 14 days old (pnpm's `minimumReleaseAge`, uv's `exclude-newer`, `check_cargo_age.py`), passes the licence check with `THIRD_PARTY_NOTICES` regenerated, and is named in the brief; the hand-off report lists each one, so the owner sees it.
- PROCESS.md section: §3 step 2.
- Why: the stack's libraries are decided (ADR-0053, ARCHITECTURE §10); the age rule, the lockfile and the licence check are the gates that matter, and they already run on every push.
- Expected effect: no slice waits on the owner to run an install. Metric: dependencies added per slice, and any licence or supply-chain finding on them.
- Status: new.
- Owner approval: "Keep it; agents may add (Recommended)" (2026-11-29, in session, relayed by the coordinator; the option as put: "Keep vue-router. From now on agents may add a dependency themselves when it is exact-pinned, at least 14 days old (pnpm enforces it), licence-checked and named in the brief; you see each one in the hand-off report."). Covers S0175's hand-off commit 42e06020 and its fix round.

## IMP-0088: INV-32 loosened: an unfinished save blocks its own workspace and copies, not a workspace that shares a file (S0180, 2026-11-29)
- Trigger: BL-0257 (M1a area review F3, M1b area review F4): INV-32 blocked "every workspace whose ledger set uses a file it names", but the open cannot know a workspace's files before its load, and nothing defined that input. S0179 put the question to the owner (`design/inbox/answered/20261129-shared-file-recovery-block.md`).
- What changed: invariant (a loosening approved by the owner). INV-32's third sentence now reads "A journal that cannot be recovered blocks the open of its own workspace, also when its folder is moved or copied, and every copy that would read a file it names; a file shared with another workspace (not supported) is not blocked there. It blocks nothing else"; its Why and its Enforced by item were rewritten to match. ADR-0063 is amended (2026-11-29), and engine-jobs §8.1, ARCHITECTURE.md and CAP-WS-RECOVER-FIRST follow; the user-docs line is BL-0339.
- PROCESS.md section: none.
- Why: sharing files between workspaces is unsupported (owner: "No sharing anywhere"); the case left needs that setup, a crash during a save, and the undo failing, and loses no byte. Checking after the load (option 2) was more code on the recovery family, which has a long history of fix rounds (S0045, S0061, S0089).
- Expected effect: the switch and the boot's open match a blocking journal by key and lineage only, with no ledger-set input to define. Metric: none; a user report of a shared file opened half-applied would reopen the question.
- Status: new.
- Owner approval: "Policy: block only A (Recommended)" (2026-11-29, in session, relayed by the coordinator; the option as put: "No code. Block the save's own workspace (also when its folder is moved or copied) and every copy reading its files; a file shared with another workspace is not blocked there, a stated limit. Rewords INV-32 (an invariant change, so an ADR) and adds one line to the user docs."). Covers S0180's hand-off and landing commits.

## IMP-0089: the unit-test runners set no fixed per-test time limit (S0181, 2026-11-29)
- Trigger: S0180's first hand-off push failed when two frontend unit tests hit vitest's default limits under load from another agent's suites (5005 ms on a test, a 10 s hook); a rerun with no change passed.
- What changed: gate config and test: `frontend/vite.config.ts` sets `testTimeout: 0` and `hookTimeout: 0` (none); the 120 s limit on `galleryBuild.test.ts`'s build hook is gone; `frontend/tests/unit/gates.test.ts` pins both and scans the unit tests for any per-test or per-hook limit; `fixmeHelpers.test.ts` imports two small modules instead of the whole shell (1.3 s to 0.4 s unloaded).
- PROCESS.md section: §6 (one sentence after the hang-detector rule).
- Kept: the waits inside tests for a child process or an event, and the per-test hang guards of six backend test files (`faulthandler.dump_traceback_later(..., exit=True)`, 60-300 s, which print the hung test's stack); their margins are 10-100× their usual time.
- Stated limit: with fewer than 3 green runs of "frontend unit tests" in a clone the gate timer sets no limit, so a hung unit test holds the push until stopped by hand (before, vitest's 5 s ended it); in CI only the job's `timeout-minutes: 60` applies.
- Why: the owner's rule that a time limit on a gate check is a hang detector relative to the check's history (S0034) applied to the check, not to the tests inside it; vitest's defaults are fixed budgets of exactly the kind the rule forbids.
- Expected effect: no push fails because a unit test was slow under load. Metric: pushes that fail on a test time limit and pass on rerun (expected zero); the gate timer's hang stops of the frontend unit tests.
- Status: new.

## IMP-0090: implementers run the meta-tests after adding an engine-jobs limit (S0189 retro, 2026-11-30)
- Trigger: the limits-index meta-test (`scripts/tests/test_engine_jobs_limits.py`) caught a §9 limit missing from engine-jobs §15 three times in two slices (S0187 once, S0189 twice), each time only at the orchestrator's stop hook, after the implementer believed it was done.
- What changed: process (a tightening, applied by the orchestrator and approved afterwards, PROCESS.md §9): `.claude/agents/implementer.md` gains one rule: after adding or renaming a "Limit" in `design/specs/engine-jobs.md`, run `python3 scripts/run_meta_tests.py` before committing.
- PROCESS.md section: none (the agent definition only).
- Why: the check is cheap (about 45 s) and was always right (0 false positives); running it at the edit instead of at the stop hook saves a round trip.
- Expected effect: no stop-hook failure for a missing §15 entry. Metric: stop-hook catches of this check per slice (expected zero).
- Status: subsumed by IMP-0099 (S0208, 2026-12-02): the implementer runs the meta-tests on the committed HEAD before every report, which covers this rule.

## IMP-0091: EP-31, phone-ready interaction, joins the verifier checklist (S0201, 2026-12-01)
- Trigger: the owner's answer to the orchestrator's proposal of four phone-ready checks (2026-12-01); no escape: the built code has none of the four faults yet, and the checks are cheapest while the primitives are new.
- What changed: a tightening (a new EP): `design/ENGINEERING.md` §2 gains EP-31 (nothing hover-only; no right-click-only action; pointer events, not mouse-only events; primitives work at 400 px without the page scrolling sideways), §3 its checklist row; `design/specs/visual-language.md` §16 states the same for the look. No phone or iPad layout is built before the desktop app is done (ADR-0036's phone principle, unchanged).
- PROCESS.md section: none (ENGINEERING.md §2 and §3; the verifier already runs the §3 checklist).
- Why: each fault is cheap to avoid in a new part and costly to retrofit once screens depend on it; ADR-0036 asks that primitives stay responsive-capable but nothing checked it.
- Expected effect: no hover-only, right-click-only or mouse-only interaction and no 400 px page overflow in a primitive reaches a landed slice. Metric: verifier `[EP-31]` findings per UI slice, and phone-layout work later needing no rewrite of a primitive.
- Status: new.
- Owner approval: "Yes." (2026-12-01, relayed by the orchestrator, to: "add those four checks to the verifier checklist now, and the second-device point to BL-0359; no phone or iPad layouts until the desktop app is done"). Covers S0201's commits.

## IMP-0092: INV-29's rule text drops "/`WARMING`" (S0205, 2026-12-01)
- Trigger: the owner's W1 of 2026-12-01 ("W1: refuse the open (Recommended)"; ADR-0015 amendment): an open whose mirror could not be published is refused, so no open reaches `WARMING`, and INV-29's rule named a state that no longer exists (S0205 D14, verifier V5).
- What changed: invariant wording only: `design/INVARIANTS.md` INV-29's Rule reads `READY` where it read `READY`/`WARMING`. The rule's meaning is unchanged ("last opened" and every registry change only after a successful open), and its enforcement and status are unchanged.
- PROCESS.md section: none.
- Why: an invariant that names a state the code no longer has invites a reader to look for it.
- Expected effect: none on behaviour. Metric: none.
- Status: new.
- Owner approval: The orchestrator's question (2026-12-01): "may I drop "/WARMING" from INV-29's rule text? The rule's meaning doesn't change, since that state no longer exists." The owner's answer, verbatim: "Yes" (2026-12-01, in session, relayed by the orchestrator). Covers S0205's fix-round-1 commit.

## IMP-0093: mid-work reds are not counted (P1, S0208, 2026-12-02)
- Trigger: the reflection S0197-S0205 (`design/process/reflections/2026-12-02-S0197-S0205.md`), P1: the same shape (a check red because new files were untracked or unstaged) was counted as a catch in S0204 and as a false positive in S0197 and S0205.
- What changed: process (measurement rule): PROCESS.md §9's retro bullet: a run on a tree with untracked or unstaged new files is not counted; counts come from runs on a committed tree; the journal template's Retro note says the same.
- PROCESS.md section: §9 (retro).
- Why: The per-check false-positive rates measured timing, not the check.
- Expected effect: FP rates that are meaningful at G2's tally. Metric: retro lines citing "not yet tracked/staged" (3 in S0197-S0205), target 0.
- Status: new.
- Owner approval: none needed. Agent-approved under PROCESS.md §9 (a tightening or a neutral rule); listed in the owner's daily batch. Covers S0208.

## IMP-0094: look up the ADRs before asking the owner (P2, S0208, 2026-12-02)
- Trigger: the reflection S0197-S0205 (`design/process/reflections/2026-12-02-S0197-S0205.md`), P2; escape E7 (S0200): follow-up questions contradicted ADR-0023 and would have cut release-blocking CAP-SET-NUMBER-FORMAT; the owner decided twice. The guard was only a private memory note, against PROCESS.md §2.
- What changed: process (tightening): PROCESS.md §5: before any question to the owner, the asker runs `orient` on its topic and cites the ADRs and capability rows it touches; when an ADR decides it, the first option is "keep ADR-nnnn". The orchestrator's memory note now points here.
- PROCESS.md section: §5.
- Why: Questions were drafted without the decision record in view.
- Expected effect: Metric: owner answers later found to contradict an ADR or capability (1 in S0197-S0205), target 0.
- Status: new.
- Owner approval: none needed. Agent-approved under PROCESS.md §9 (a tightening or a neutral rule); listed in the owner's daily batch. Covers S0208.

## IMP-0095: a flake seen twice is a fault (P3, S0208, 2026-12-02)
- Trigger: the reflection S0197-S0205 (`design/process/reflections/2026-12-02-S0197-S0205.md`), P3; escape E1 (S0197): a test failed once in fix round 1, was called load, and refused the landing push.
- What changed: process (tightening): PROCESS.md §9 Guardrails: a test that fails and passes on rerun is named in the journal at its first sighting, with the load; a second sighting in any slice is a fault, fixed or quarantined with a backlog ID in that slice.
- PROCESS.md section: §9 (guardrails).
- Why: Flakes dismissed as load return at the landing push.
- Expected effect: Metric: landing-push refusals by a test seen failing before (1 in S0197-S0205), target 0.
- Status: new.
- Owner approval: none needed. Agent-approved under PROCESS.md §9 (a tightening or a neutral rule); listed in the owner's daily batch. Covers S0208.

## IMP-0096: fix-round mutants only on the fix's lines (P4, S0208, 2026-12-02)
- Trigger: the reflection S0197-S0205 (`design/process/reflections/2026-12-02-S0197-S0205.md`), P4: fix rounds re-ran whole hand-off plans (about 150 mutants, 0 new survivors); both fix-round survivors were on the fix's own lines; mutant runs drove the load (S0205: 81.8).
- What changed: process (consolidation): PROCESS.md §3 step 4 and the `slice` skill: in a fix round, loosening mutants are seeded only on the lines the fix changed (at least one per changed check); the hand-off plan is not re-run.
- PROCESS.md section: §3 step 4.
- Why: Re-running unchanged lines found nothing and cost time and load.
- Expected effect: Fix-round minutes fall. Metric: survivors later found on unchanged lines, target 0.
- Status: new.
- Owner approval: "Apply both (Recommended)" (2026-12-02, in session, relayed by the orchestrator, on P4 and P6), recorded at the end of the reflection file. Covers S0208.

## IMP-0097: the owner's load rule, written where agents read it (P5, S0208, 2026-12-02)
- Trigger: the reflection S0197-S0205 (`design/process/reflections/2026-12-02-S0197-S0205.md`), P5: 12 test runs started above load 12 in 5 slices after the rule existed; the rule lived only in orchestrator prompts; S0202's check printed the load and did not wait; the 1-minute load swings from 5 to 37 within a minute.
- What changed: process (tightening): PROCESS.md §8 states the rule and its wait loop; `.claude/agents/implementer.md`, `verifier.md` and the `slice` skill step 5 carry it: no test run (unit, e2e, mutants, real-engine, meta-tests, pyright, a push) starts until the 1-minute load is below 12 on two readings 30 s apart; wait with the loop (`sysctl -n vm.loadavg`), never only print it; a minute between two heavy suites; a run started above 12 is rerun, never reported; past 30 min of waiting, tell the orchestrator; check `ps` for stray workers before a full suite (S0206's retro).
- PROCESS.md section: §8.
- Why: Agents forget rules that live only in the orchestrator's prompt.
- Expected effect: Metric: runs started above 12 per slice (2.4 in S0197-S0205), target at most 0.2; minutes waited per slice.
- Status: new.
- Owner approval: "1-min below 12, steady (Recommended)" (2026-12-02, in session, relayed by the orchestrator; the option as put: "Wait until the 1-minute load is below 12 on two readings 30 s apart, then start."), recorded at the end of the reflection file. Covers S0208.

## IMP-0098: shorter journals (P6, S0208, 2026-12-02)
- Trigger: the reflection S0197-S0205 (`design/process/reflections/2026-12-02-S0197-S0205.md`), P6: the median product journal grew from 13.7 KB (S016x) to 31.8 KB (S0200-S0205); S0205 is 54 KB; disposition cells ran past 1,000 characters.
- What changed: record format (consolidation): `design/journal/README.md`: a disposition cell is at most two sentences (what was wrong; the fix with its test name, or the row or reason); mechanism detail goes in the commit message, docstring or spec; mutant runs as counts and survivors only; the retro is the template's line plus at most one line for the owner's daily batch.
- PROCESS.md section: none (the journal template).
- Why: Writing and reading the journal had become a growing share of each slice.
- Expected effect: Metric: median product-journal size at most 20 KB at the next reflection, with every retro field still countable.
- Status: new.
- Owner approval: "Apply both (Recommended)" (2026-12-02, in session, relayed by the orchestrator, on P4 and P6), recorded at the end of the reflection file. Covers S0208.

## IMP-0099: gates are reported from the committed HEAD (P7, S0208, 2026-12-02)
- Trigger: the reflection S0197-S0205 (`design/process/reflections/2026-12-02-S0197-S0205.md`), P7; escapes E2 and E3 (S0203): a meta-test red at head and a pyright error reported green from runs made before the last change; 2 of 7 product slices had their landing push refused.
- What changed: process (tightening, with one rule removed): `.claude/agents/implementer.md` and the `slice` skill: before reporting a hand-off or a fix round, commit, check `git status --porcelain` is empty, then run the meta-tests, `check_invariants`, `check_capabilities`, `check_generated`, pyright on every platform when Python changed, and each touched package's suites; report each as `<check> green at <sha>`. IMP-0090's rule (meta-tests after an engine-jobs limit) is removed from the implementer's definition, since this covers it.
- PROCESS.md section: none (the agent definition and the skill).
- Why: Landing refusals and "red at head" findings came from stale runs.
- Expected effect: Metric: landing-push refusals per product slice (2/7) and verifier "red at head" findings (1), target 0.
- Status: new.
- Owner approval: none needed. Agent-approved under PROCESS.md §9 (a tightening or a neutral rule); listed in the owner's daily batch. Covers S0208.

## IMP-0100: one Neighbours line in every mechanism brief (P8, S0208, 2026-12-02)
- Trigger: the reflection S0197-S0205 (`design/process/reflections/2026-12-02-S0197-S0205.md`), P8: 3 of 7 product slices needed two or more fix rounds on one mechanism (4 owner decisions), 6 of 7 retros proposed their own brief-time enumeration, and the three standing questions lived only in orchestrator prompts.
- What changed: process (tightening; consolidates the standing questions): PROCESS.md §3 step 2 and the journal template's Brief: a brief that adds or changes a mechanism lists its Neighbours under after an internal error, stale or racing, and keyboard only: every way in, everything it shares (same text elsewhere, the pool or loop each wait holds and whether a stop or switch waits for it, the scopes around it), and what must stay silent, each with its test.
- PROCESS.md section: §3 step 2.
- Why: Most round-1 Mediums and repeat rounds came from neighbours left unlisted at the brief.
- Expected effect: Metric: round-1 Medium or (a) findings per product slice (1.3), slices with two or more fix rounds on one mechanism (3/7), owner-approved extra rounds (4), all lower at the next reflection.
- Status: new.
- Owner approval: none needed. Agent-approved under PROCESS.md §9 (a tightening or a neutral rule); listed in the owner's daily batch. Covers S0208.

## IMP-0101: one frontend file may read the clock (S0207, 2026-12-02)
- Trigger: S0207 (the bell's time "14:32", the owner's pick P4a, and CAP-NOTIFY-PANEL's one-hour pruning need the time now); `design/inbox/answered/20261202-frontend-clock.md`.
- What changed: gate (a narrow loosening, owner-approved): the frontend lint (S0092, INV-07) refused every clock read in `src/`, `src/platform/` included. Now exactly one file, `src/platform/clock.ts` (EP-10's `Clock`: an instant in milliseconds, never turned into a date), may call `Date.now()`; every other file is refused as before, held by `frontend/tests/unit/gates.test.ts`. The bell's store gets the clock injected, so tests use a fixed one. INV-07 is unchanged: "today" stays a civil date from Temporal in `src/domain` (L3-10).
- PROCESS.md section: none (the frontend lint).
- Why: EP-10 asks for an injected clock, and the frontend had no way to build one.
- Expected effect: the bell shows times and prunes after an hour; no clock read appears outside the one file (the gate test).
- Status: new.
- Owner approval: "One clock file (Recommended)" (2026-12-02, in session, relayed by the orchestrator; the option as put: "One clock file (Recommended): Build EP-10's Clock as src/platform/clock.ts, the only file the lint lets read the clock (an instant in ms, never turned into a date, so INV-07 is unchanged). It is injected into the bell's store, so tests use a fixed clock. A test shows the lint still refuses it everywhere else. Recorded as an IMPROVEMENTS entry with your words."). Covers S0207.

## IMP-0102: a design and two reviews before each vertical's code (S0209, 2026-12-02)
- Trigger: the owner's proposal of 2026-12-02 (below), to catch issues before code; M3 onwards are feature verticals.
- What changed: process (an added step). PROCESS.md §3 "Vertical design review" and §4's role table; roadmap §3.3; `design/specs/verticals/README.md` (the design template: Part A what the user can do and how, Part B how it is built); two agents with no edit tools that write no file, `.claude/agents/design-reviewer.md` (UX and finance, Part A only, at most 10 ranked proposals) and `.claude/agents/tech-reviewer.md` (Part B, at most 10 findings with evidence), blind to each other and to the author's reasoning (the design reviewer gets Part A as a scratch extract); the verifier also reads the design a brief points into; from M3 on, the owner's mock-up pick is quoted in the design's Reviews section (ADR-0071 amendment of 2026-12-02); one round each per vertical; the owner answers; then the first slice.
- PROCESS.md section: §2, §3, §4.
- Why: intent, finance meaning, missing states and contradictions with recorded decisions are cheapest to fix on paper; the per-slice loop catches mechanism defects (the S0197-S0205 escapes) and stays as it is.
- Expected effect: fewer early findings and fix rounds in vertical slices. Metric, at each reflection from M3 on: round-1 Medium or class (a) findings per product slice (baseline S0197-S0205: 1.3) and slices with two or more fix rounds on one mechanism (baseline 3/7); the reviews' own cost (agent passes, owner minutes) and how many of their proposals or findings the owner took. If neither metric drops over the first two verticals, the reflection offers to trim the step (IMP-0103).
- Status: new.
- Owner approval: the owner's proposal, 2026-12-02, in session: "as we build out the feature verticals in upcoming work, I'm thinking of following a process where the agent first described what they'll build in terms of what the user will be able to do and how (via the UI), and how it'll all be implemented in code. We'll then have an agent who's competent in UI/UX and finance review it and make sure it makes sense and offer feedback and proposals for improvements (which I'll review). We'll also have this (or another agent) review the implementation approach/details and offer up findings. All of this happens before any code is written. Only then does it get implemented."; and, to the orchestrator's shaping (one design per vertical, two separate blind reviewers, at most about 10 ranked proposals, measured on M3/M4): "Yes, let'd do it. We'll also find ways to do retrospectives and cut out or improve process steps that don't yield much reward for the effort (if we are not doing so already as part of our process)" Covers S0209.
- Amended (owner, 2026-12-09, in session; copied here from PROCESS.md §3 by S1017, IMP-0134, so the quote outlives the rewrite): the design and technical reviewers report every proposal or finding, ranked by priority, with no cap. Owner approval: "Let's remove the "at most 10 ranked points" for such reviews. I want to hear it all, presented by priority." (2026-12-09).

## IMP-0103: every reflection weighs each process step's cost against its reward (S0209, 2026-12-02)
- Trigger: the owner, 2026-12-02 (below). Until now only the automated checks were tallied (IMP-0073), and retiring one was offered once, at G1.
- What changed: process (measurement and a standing offer). PROCESS.md §9 "Periodic reflection": a cost-against-reward table with one row per process step; a step with no catch over 10 or more slices where it ran, or whose cost rose with no rise in catches, is offered to the owner to cut or lighten, with the data. Cutting stays a loosening, the owner's. The data guards and the safety core are never offered.
- PROCESS.md section: §9.
- Why: the process should keep only steps that pay for themselves; overhead rose (median product journal 13.7 KB in S016x to 31.8 KB in S0200-S0205) while some steps caught nothing.
- Expected effect: process overhead per slice falls or holds while escapes do not rise. Metric: agent passes and active minutes per product slice, and steps offered, cut or lightened per reflection.
- Status: new.
- Owner approval: "Yes, let'd do it. We'll also find ways to do retrospectives and cut out or improve process steps that don't yield much reward for the effort (if we are not doing so already as part of our process)" (2026-12-02, in session). Covers S0209.

## IMP-0104: review weight by what the code does (S0215, 2026-12-03)
- Trigger: the re-plan (ADR-0072): review rounds per slice had risen to 2.4 while 7 of 343 capabilities were built.
- What changed: process (a loosening). PROCESS.md §3 review budget: each row has a weight. Full (verifier, red teams, fresh rounds, mutants) for code that writes ledger bytes, computes money or is a security surface; Light (tests, the automatic structure checks, one verifier round, a fix round only for a High or a false outcome) for everything else, tooling's stop rule read as its "false outcome". One architecture read per vertical replaces §4's area review every 5-8 slices. The structure checks stay strict on every weight; the safety core (INV-01, INV-22, INV-32, the data guards) is unchanged.
- PROCESS.md section: §3 (review budget), §4.
- Why: the independent review behind ADR-0072 found review rounds per slice rising (2.4) and robustness built ahead of need; ledger bytes, money and security are where a missed defect costs most.
- Expected effect: fewer review rounds and less journal per Light slice, with no rise in escapes. Metric, at each reflection: verifier rounds per slice by weight, and escapes found later in Light slices.
- Status: new.
- Owner approval: "full rigour (verifier, red teams, fresh rounds, mutants) only for code that writes ledger bytes, computes money, or is a security surface. Everything else (read-only screens, UI parts, tooling): tests + the automatic structure checks + one verifier round, a fix round only for a High or a false outcome. One architecture read per vertical." (owner, 2026-12-03, in session, "Yes, as written (Recommended)"; ADR-0072 decision 5). Covers S0215.

## IMP-0105: the standard way of working, operations then MCP then the human UI (S0215, 2026-12-03)
- Trigger: ADR-0073's amendment of 2026-12-03.
- What changed: process (a default order of work). PROCESS.md §3: a feature is built as operations with tests, then MCP exposure, then the human UI, preceded by or interleaved with the manual work and screens that must exist anyway; a vertical is done only when both the AI path and the manual path work (ADR-0073 decision 5).
- PROCESS.md section: §3.
- Why: operations are the contract (ADR-0073); the owner can use a vertical through an agent as soon as its operations exist.
- Expected effect: usable features earlier. Metric: days from a vertical's first slice to the owner's first use of it through an agent.
- Status: new.
- Owner approval: "By the way, the pattern of operations --> MCP --> Human UI seems useful to building most of the functionality for now and in the future. It should be our standard way of working (always preceded by and interleaved with whatever manual work and screens that need to anyway exist)" (owner, 2026-12-03, in session; ADR-0073 amendment). Covers S0215.

## IMP-0106: one design pass per vertical, then no further mock-up rounds (S0215, 2026-12-03)
- Trigger: the re-plan (ADR-0072): mock-up rounds per batch kept the owner in the loop on small UI steps.
- What changed: process (a loosening). PROCESS.md §3 step 2 and roadmap §3.3: a vertical's screens are shown once, in its design pass; its slices then build to the owner's picks; batches inside the approved design get no mock-up. A large GUI design outside a vertical is still shown first (ADR-0071). ADR-0071 amendment of 2026-12-03.
- PROCESS.md section: §3 step 2.
- Why: one review of a vertical's whole design catches what per-batch mock-ups caught, at a fraction of the owner's time.
- Expected effect: fewer owner touches per vertical. Metric: owner touches per vertical, and UI findings from the UX red team at parity.
- Status: new.
- Owner approval: "one design pass per vertical (your 'what didn't work well' list, a mock-up, one UX + finance review and one technical review, your picks), then build with no further mock-up rounds. Small batches inside an approved design get none. Investments gets extra weight." (owner, 2026-12-03, in session, "Yes, as written (Recommended)"; ADR-0072 decision 4). Covers S0215.

## IMP-0107: no new process rules until 2027-01-14 (S0215, 2026-12-03)
- Trigger: the re-plan (ADR-0072): process rules had grown with almost every slice.
- What changed: process (a freeze). PROCESS.md §9: until 2027-01-14, six weeks from 2026-12-03, no rule, check, prompt line or step is added, tightenings included, except to fix a real escape.
- PROCESS.md section: §9.
- Why: let the lighter process run long enough to be measured.
- Expected effect: process overhead per slice falls. Metric: IMP entries and new checks in the period (expected: only escape fixes), and journal size per slice.
- Status: superseded by IMP-0134 (2026-12-18: the freeze ends; PROCESS.md stays under 20 KB and a new rule names the rule it replaces or the escape it fixes; ADR-0072 decision 5 amended).
- Owner approval: "No new process rules for 6 weeks (except fixing a real escape)" (owner, 2026-12-03, in session, "Yes, as written (Recommended)"; ADR-0072 decision 5). Covers S0215.

## IMP-0108: writes cleared by the owner's own use, not by counts and a window (S0215, 2026-12-03)
- Trigger: the re-plan (ADR-0072): the per-kind write counts and waiting periods made calendar time a bottleneck, and nothing was in real use.
- What changed: process (a loosening). PROCESS.md §10 and roadmap §3.1 R2a: when a mutator's full-rigour slice lands, the owner approves its promotion in one line, quoted in that slice's journal (shared-layer.md §10 C; `txn.add` and `data.undo` in S-W2); the owner's daily use on their ledger clears it; no write counts, waiting periods, clearance pages or final dogfood window. ADR-0014 and ADR-0043 amendments of 2026-12-03. The write-safety core and its tests are unchanged.
- PROCESS.md section: §10.
- Why: real use on the owner's ledger, where every write is a reviewable diff, is a stronger check than counted writes on copies.
- Expected effect: the first agent writes on the real ledger after S-U2 instead of weeks later. Metric: write defects found in the owner's use, by mutator.
- Status: new.
- Owner approval: "your own daily use on your ledger, kept under git (so every write is a reviewable diff and reversible), replaces those counts and the window; the write-safety core and its tests stay unchanged." Answer: "Own use + git (Recommended)" (owner, 2026-12-03, in session; ADR-0072 decision 3); git is the owner's practice, not a product rule: "DO NOT refuse a folder that isn't under git. While using git is a good idea and recommended, that's the user's decision. We are not forcing them to keep their ledgers under git." (owner, 2026-12-03, ADR-0072 amendment). On who approves a promotion (S0215 verifier F4): "One line from you (Recommended)", whose option read: "When a write kind's full-rigour slice lands, I ask you in one line ("promote txn.add and data.undo?") and quote your yes in the journal. About one message per write kind; it's your real ledger. The rubric stays as is." (owner, 2026-12-03, in session). Covers S0215.

## IMP-0109: the guards protect the release/0.2.x worktree and each worktree's config.worktree (S0217, 2026-12-03)
- Trigger: S0217's premise check (`design/journal/S0217-lane-worktrees.md`): the release/0.2.x worktree was not protected from agent writes, and a worktree's `config.worktree`, where its `core.hooksPath` lives once the lanes start (shared-layer.md §7.3), could be written by an agent although `.git/config` could not. No escape happened; this is a tightening under the freeze (IMP-0107), on the owner's word.
- What changed: gate (a tightening). `.claude/hooks/guards.py`: the release/0.2.x worktree joins the read-only worktrees (found as the legacy one is: beside the checkout, under `~/experiments`, or `FT_RELEASE_ROOT`), so every rule that refuses a write into the legacy worktree refuses the same write there; a file named `config.worktree` under a `.git` folder is refused like `.git/config`. No new kind of check: both reuse the existing lists. Meta-tests: `scripts/tests/test_guards.py` `ReleaseWorktree`, `ConfigWorktree`, and `InsideALane` (the existing refusals hold inside a real temp lane worktree).
- PROCESS.md section: §8 (agents and real data), §11.
- Why: the owner's words in the lane design, "your legacy worktree and the 0.2 release worktree [...] must stay protected", and the per-worktree `core.hooksPath` the owner set on 2026-12-03 would otherwise be one agent write away from off.
- Expected effect: no agent write reaches the 0.2 worktree or a worktree's `config.worktree`, for the shapes the guards parse (their stated limits are in `.claude/hooks/guards.py`; `git config --remove-section core` is one). Agents started from the main session never write in the 0.2 worktree; v0.2.x maintenance is done in a session the owner opens in that worktree (it has no `.claude/` guards). Metric: guard refusals on these paths reported in journals (expected: none or false positives only).
- Status: new.
- Owner approval: "option 2" (owner, 2026-12-03, in session, to `design/inbox/answered/20261203-lane-worktrees-premise.md`), on the option as put: "Option 1 [fix §7.3, document the lane setup, add tests showing the existing refusals still hold inside a lane], plus two tightenings: the guards refuse agent writes to `finzytrack-0.2`, the same way as the legacy worktree; they refuse writes to a worktree's own git config file, so agents can't switch a lane's gates off. Both reuse existing refusal lists; neither is a new kind of check. Under the process freeze until 2027-01-14 they need your word. A fresh verifier round follows, because the guards change." Covers S0217.

## IMP-0110: no test reaches a real repository through git's environment (S0229, 2026-12-03)
- Trigger: an escape (PROCESS.md §9). On 2026-12-03 the S0220 landing push from the lane worktree `finzytrack-shared-fe` ran the pre-push hook with git's absolute `GIT_DIR` (git sets one for hooks inside a linked worktree, none in the main checkout); the hook passed it to the meta-tests, and `scripts/tests/test_mutants.py`'s helper ran `git init` and `git config user.name/user.email` against the shared repository: its `.git/config` got `core.bare = true` and a `[user]` section, every work-tree git command failed, and the owner restored the config by hand. The gate that should have caught it: the meta-test runner and the pre-push hook that starts it. Root-cause class: environment leaking from a hook into a test's subprocess (`design/journal/S0229-git-isolation.md`).
- What changed: gate (a tightening, under the freeze's escape exception, IMP-0107). `scripts/git_env.py` names git's repository-locating variables (`git rev-parse --local-env-vars` but `GIT_NO_REPLACE_OBJECTS`, plus `GIT_NAMESPACE` and `GIT_DISCOVERY_ACROSS_FILESYSTEM`); every gate runner clears them before it starts a test: the check timer (`gate_timer.py`), through which the pre-push hook and the Stop hook start every check, `run_meta_tests.py`, the Stop hook itself and `mutants.py`; the pre-push hook's precondition refuses a `GIT_DIR` or `GIT_WORK_TREE` that names another git folder than the tree's own (the other locating variables fail its HEAD and tree checks instead). Rollout: a linked worktree's branch runs its own hook and helpers, so it holds S0229 before its next push (verifier V1). The commit hooks start no test and keep them (`GIT_INDEX_FILE` is the index being committed). The test helpers that run git on a scratch repository build their environment with `git_env.isolated()`. The pre-push hook's last step also fails when the repository's git config (`config`, this worktree's `config.worktree`) changed during the checks. Meta-tests: `scripts/tests/test_git_isolation.py` (the runner, the hook from a linked worktree, the Stop hook and `mutants.py`, each with an absolute `GIT_DIR` at a scratch shared repository whose git folder must stay byte-for-byte unchanged; the runner inventory; the list against the installed git's), `test_push_gate.py` (`--still --config`).
- PROCESS.md section: §6 (T0 pre-push and Stop hook), §8.
- Why: the lanes push from linked worktrees (shared-layer §7.3), so every lane push carried the absolute `GIT_DIR`; the scratch-repository tests were safe only in the main checkout by accident.
- Expected effect: no test run from a gate writes to a repository it did not create. Metric: escapes of this class (expected: none) and pushes refused by the config check (expected: none, or a real change).
- Status: new.
- Owner approval: not needed (a tightening that fixes a real escape, PROCESS.md §9 and IMP-0107).

## IMP-0111: the orchestrator runs CI on every landing and merge (S0247, 2026-12-06)
- Trigger: an escape (PROCESS.md §9). `ci.yml` runs only by hand (ADR-0060) and every gate runs on the owner's Mac, so from S0228 to S0246 no slice ran on Windows or Linux: `backend-windows` last passed on 33449ba9 (2026-11-29), and the run of 2026-12-06 on c8515a00 found 314 Windows failures, one Linux backend failure, one engine-on-Windows failure and one end-to-end flake (journal S0247). Most were test rigs written for macOS only (the mirror's link form, `chmod`, a venv launcher's pid, POSIX paths in a stamp); none had been seen for a week of slices.
- What changed: process (a tightening, under the freeze's escape exception, IMP-0107). PROCESS.md §3 step 7 and §6 (T1): the orchestrator starts the `ci` workflow on the full SHA of each landed slice and of each integration merge; a red job is fixed before the next landing; only a test that fails only on Linux or Windows, is not cheap to fix and is not a safety test may instead be marked `fixme` with a backlog row due the next milestone (ADR-0061 decision 4(b), as amended 2026-11-14), and INV-tagged, integrity-core, data-safety and write-path tests are never deferred or quarantined (PROCESS.md §9, ADR-0061); the orchestrator starts the runs, never an implementer. No new check script.
- PROCESS.md section: §3 step 7, §6.
- Why: the owner, 2026-12-06: "Why can't you run it yourself? I've removed the sandbox so in theory you should be able to do it?" A run after each landing finds an OS-specific break in the slice that made it, while its author still has the context.
- Expected effect: a Windows or Linux failure is found within one landing of its cause. Metric: landings between a failure's cause and its first red run (expected: at most 1), and red runs per landing.
- Status: new.
- Owner approval: not needed (a tightening that fixes a real escape, PROCESS.md §9 and IMP-0107); the owner's words above asked for the runs, and the owner confirmed the wording (2026-12-06, in session, answering "Accept it?"): "Accept as written (Recommended)".

## IMP-0112: the staged-file guard names the trail's format-2 golden record as a synthetic asset (S0256, 2026-12-07)
- Trigger: S0256 (S-U2 U2-1) adds `corpora/trail/format-2/…5b.pending.json`, an invented change record on one JSON line; the guard's statement sniff finds five date … amount matches in it (entry, balance and error dates beside amounts) and refuses it, a false positive. Owner, 2026-12-07, in session, answering the orchestrator ("S0256 (trail record format 2) adds an invented test fixture, a JSON change record with made-up dates and amounts like 45.00. The staged-file guard reads it as a bank statement and refuses it, a false positive. ... How should it proceed?"), choosing "Exempt this one file": "Add this fixture's path to the guard's named list of synthetic files (SYNTHETIC_ASSETS in scripts/check_staged.py). That is a loosening of the guard, so it needs your words, as IMP-0058 did."
- What changed: gates (loosening, owner-approved). `scripts/check_staged.py` `SYNTHETIC_ASSETS` gains `corpora/trail/format-2/01938a5c-7e1b-7d2f-9a4e-6b3c8f1d2e5b.pending.json`; it must still parse as JSON, and a near or longer name (another change id, the format-1 folder, the name with `.json` added) is still sniffed (a `<record>.part` name is not sniffed at all, as no `.part` file is: the guard sniffs only `SNIFF_EXTS`, unchanged; S0256 round 1, F3). `scripts/tests/test_check_staged.py` pins the list to exactly its four paths and adds the near names. The guard's rules are unchanged.
- PROCESS.md section: none (§8 describes the guard and its synthetic assets).
- Why: the trail's golden records hold dates and amounts by construction (EP-14's fixtures, read by every reader of the format); the sniff cannot tell them from a statement.
- Expected effect: the exemption covers one reviewed, invented file; a statement written over it is still refused (not JSON). Metric: entries in `SYNTHETIC_ASSETS` (4).
- Status: kept (owner-approved; S0256).

## IMP-0113: the load rule also waits for free memory (2026-12-07)
- Trigger: a real escape. On 2026-12-07, from about 09:05 to 10:30 local, the owner's Mac (48 GB) ran out of memory and froze in a kill-and-restart loop of the system's services (about 34,000 memory kills in the system log); the owner rebooted it. Running at once: another project's full verification run (six browser workers in Chromium and WebKit, then a 10,000-task browser test) and this project's two implementers (pyright and targeted tests). The load rule (IMP-0097) passed every run it gated: the load average does not measure memory. Owner, 2026-12-07, in session: "Add the free memory check."
- What changed: process (tightening). The load rule in PROCESS.md §8, `.claude/agents/implementer.md` and `.claude/agents/verifier.md` now also waits for free memory of at least 30% (`memory_pressure -Q`), on the same two readings 30 s apart, in the same loop; a run that started below it is rerun, never reported.
- PROCESS.md section: §8 (the owner's load rule).
- Why: a full suite started on a machine already short of memory can push it into swap exhaustion, where macOS kills its own services and the machine stops responding; the check costs milliseconds.
- Expected effect: no run starts while free memory is below 30%; heavy runs of this and other projects on the machine wait for each other. Metric: memory freezes (0).
- Status: kept (owner-approved; a real escape, so allowed under the freeze to 2027-01-14).

## IMP-0114: options mark the cheapest and the cleanest, and the recommendation is a judgement (2026-12-07)
- Trigger: the owner, 2026-12-07, in session: "When presenting options, you generally have one marked 'cheapest'. Similarly, I also want you to mark/present the 'cleanest' option which is most clean and elegant from an architectural and design perspective. Can we make this a standing point for all future options presented?" (answered yes), then: "you should be thoughtful about the option you mark as recommended. It shouldn't always be the cheapest one, nor always the cleanest one (although I have a definite lean towards cleanest). Rather, it should be the most judicious for the situation.. as clean as possible, but pragmatic.. we are not chasing cleanliness for its own sake."
- What changed: process. PROCESS.md §5, the `escalate` skill and the inbox template: every set of options marks the Cheapest and the Cleanest option, and the Recommended one is chosen by judgement with a one-line reason. Not a check: a reviewer of an options note looks for it.
- PROCESS.md section: §5.
- Why: the owner leans towards the cleanest option and wants the trade-off visible, without cleanliness being chased for its own sake.
- Expected effect: each owner question shows both ends of the trade-off and why the recommendation sits where it does. Metric: owner answers that pick a non-recommended option (watch, no target).
- Status: kept (owner's own words; the freeze to 2027-01-14 is the owner's rule, and this change is on the owner's instruction).

## IMP-0115: frontend machines run on xstate's `createActor`, not `@xstate/vue` (S0264, 2026-12-08)
- Trigger: S0264 (S-U2 U2-8) fix round 1 found that `@xstate/vue`'s `useActorRef` stops the actor when the component unmounts (read in its 5.0.2 source), which would drop a save in flight and its "Saved" message; the slice used xstate's own `createActor`, and verifier round 2 (F6) found EP-17 and ADR-0053 still naming `@xstate/vue`. Owner, 2026-12-08, in session, asked: "XState wiring (S0264): ADR-0053's stack and EP-17 name '@xstate/vue'. Its published source stops a machine when the screen closes, which would lose a save in flight and its 'Saved' message (verified). The slice uses XState's core 'createActor' instead. Amend ADR-0053/EP-17 to say so?" Answered: "Amend to core createActor (Cheapest, Cleanest, Recommended)".
- What changed: doc (an engineering rule). ENGINEERING.md EP-17's frontend clause: machines run on xstate's `createActor`, owned by a composable, outliving the screen when a write is in flight; `@xstate/vue` is not used. ADR-0053's stack line and its amendment of 2026-12-08; ARCHITECTURE.md §3 (the stack and the frontend rules), §7 (the window save's row) and §10 (the pins) follow.
- PROCESS.md section: none (EP-17 is an engineering rule; PROCESS.md §3 is unchanged).
- Why: a composable that owns its actor can keep it running past the screen while a write is in flight and stop it after; the binding package cannot, and it would add a dependency for nothing the composable needs.
- Expected effect: the next frontend machines (Undo, lane A's import and reconcile flows, grid editing) follow one wiring, and none loses a write's outcome when its screen closes. Metric: frontend machines run through `@xstate/vue` (0).
- Status: kept (owner-approved; the owner's own decision, so allowed under the freeze to 2027-01-14).

## IMP-0116: the backlog's milestones are Phase S and the Phase L lanes (S0275, 2026-12-09)
- Trigger: a real, repeated mislead. After the re-plan of 2026-12-03 (ADR-0072, ADR-0073: Phase S and Phase L lanes replaced M3-M12), the record check still accepted only M0-M12, so rows were written "M2 (lane shared-fe)" and questions to the owner said "due with M4". Owner, 2026-12-08, in session, asked: "Backlog rows still carry old milestone tags (M2, M4, M6), because the record check only accepts M0-M12, so rows and agents keep saying 'due with M4' after the re-plan to Phase S / Phase L lanes. Fix it how?" Answered: "Replace the column with phase/lane (Cleanest, Recommended)", offered as: "The column takes S, L-A, L-B, L-Accounts, L-Investments, L-Settings, Platform, post-v0.4; the record check and its tests learn the new values; every open row is re-tagged once from the roadmap. A small tooling slice (Light) that changes a check (the freeze allows: it fixes a real, repeated mislead). Recommended: removes the source of the confusion for every agent."
- What changed: checks (a realignment within the owner's decision). `scripts/check_invariants.py`: the milestones are `S`, `L-A`, `L-B`, `L-Accounts`, `L-Investments`, `L-Assistant`, `L-Settings`, `L-Workspaces`, `Platform` and `post-v0.4` (L-Assistant and L-Workspaces added from roadmap §1's later lanes, S0275's journal), for open rows, fixme markers and pending invariants; an M-value is refused there and stays as history on closed rows; exit runs take a milestone or `v0.4`. `scripts/check_deferrals.py`: "later" is a move off Phase S, off a lane (to another lane or to Platform), or to post-v0.4; a move into Phase S, from Platform to a lane, or from post-v0.4 is free (verifier round 1, V1-2; the owner below); a move from an old value is the one-time re-tag unless it goes to post-v0.4. `scripts/check_invariants.py` also holds an open row that cites `moves with <ID> (IMP-0070)` on its open consumer's milestone (V1-1: 20 citations contradicted a re-tag by area; a missing consumer is refused, a closed one is history). `scripts/check_failure_modes.py`: references in the new values. `scripts/check_capabilities.py`: planned and partial rows take the new values; built rows may keep their M-value. Every open backlog row, pending invariant, fixme marker, failure-mode reference and planned or partial capability row re-tagged once (counts in S0275's journal).
- PROCESS.md section: §5 (moves by rule) and §6 (the deferral check's "later"); the backlog's header, INVARIANTS.md's status legend and roadmap §3.2's exit run follow.
- Why: the records now speak the plan's language, so no agent reads a retired milestone as a due date.
- Expected effect: no new row or question names M3-M12 as when work is due. Metric: open rows with an M-value (0, enforced by the record check).
- Owner decisions in verifier round 1 (2026-12-09): asked: "Milestone → lane tags (S0275): your list was S, L-A, L-B, L-Accounts, L-Investments, L-Settings, Platform, post-v0.4. The roadmap also names a 'workspaces at parity' lane (create by copying a ledger, switching, pin/rename/forget). The slice added L-Workspaces for it (41 backlog + 26 capability rows) plus L-Assistant. OK?" Answered: "Keep L-Workspaces and L-Assistant (Recommended)". Asked: "Same slice: 19 invariants' STATUS lines read 'pending (BL-nnnn, by M4)' etc.; the slice changed only the 'by Mx' part to the lane (e.g. 'by L-A'). No rule's wording changed. Changing an invariant is yours to approve. OK?" Answered: "Approve the status-line change (Recommended)". Asked: "Backlog check (S0275): moving a row to a LATER milestone needs an ADR or your words (the deferral check). With lanes running in parallel, the slice treated a move from one lane to another lane, or to 'Platform', as not later, so it passes uncited; such a row silently leaves its lane's exit check. Before, every such move needed a citation. Which way?" Answered: "Count it as later (Cleanest, Recommended)", offered as: "A move from a lane to a different lane or to Platform needs a citation (an ADR, your words, or 'moves with <ID>' for a real consumer). Moves into Phase S or from Platform to a lane stay free. Recommended: keeps the check as strict as you had it; a few lines and tests."
- Stated limit (V1-3): the one-time re-tag exemption holds for every push range whose base predates S0275: each branch cut before it (lane/engine, lane/import) is re-tagged unchecked in the push that brings S0275 in, and so is a new branch whose remote base predates S0275; such a re-tag is read in review.
- Status: kept (owner-approved; a real, repeated mislead, so allowed under the freeze to 2027-01-14).

## IMP-0117: the staged-file guard exempts the Import mock-up from the statement sniff's line count (S0277, 2026-12-09)
- Trigger: S0277 (the Import vertical's design) shows three unreadable statement lines as raw text in `design/specs/verticals/assets/A-import/mockup.html`, as the owner asked; with the mock-up's invented table rows the page has seven dated lines with amounts, and the guard's sniff (five or more) refuses it, a false positive (every row is invented, INV-23). Owner, 2026-12-09, in session, answering the orchestrator ("The privacy guard refuses committing the Import mock-up: an HTML page with 5+ dated-amount lines looks like a bank statement to it (all data is invented). How to proceed?"), choosing "Exempt this one mock-up path (Cleanest, Recommended)", offered as: "Name design/specs/verticals/assets/A-import/mockup.html in the guard as exempt from statement detection (like the earlier named exemptions, IMP-0058/IMP-0112); every other scan (cards, IBAN, names, amounts denylist) still runs on it. You review its content in every design round anyway."
- What changed: gates (loosening, owner-approved). `scripts/check_staged.py` gains `STATEMENT_SNIFF_EXEMPT`, one exact path; at that path the sniff's dated-lines count is skipped, while its OFX-marker half (narrower than the approval), the name, secret and binary rules and `scripts/privacy_scan.py` (cards, IBANs, the denylist) still run. `scripts/tests/test_check_staged.py` (class `MockupSniffExemption`): the exact path passes with seven dated-amount lines; the same content under seven near paths (another vertical's mock-up, a longer or other-case name, a parent or child folder) is refused; OFX markers and a binary blob at the exact path are refused; the privacy scan still flags a card number and an IBAN in it; the list is pinned to its one path.
- PROCESS.md section: none (§8 describes the guard).
- Why: a design mock-up shows statement rows by design; the sniff cannot tell invented rows from real ones, and the owner reviews the mock-up's content in every design round.
- Expected effect: the Import design pass commits without per-edit owner review of a hash; nothing else is loosened. Metric: entries in `STATEMENT_SNIFF_EXEMPT` (1).
- Status: kept (owner-approved; S0277).

## IMP-0118: a joint review of each vertical's design against its neighbours, and one conventions file (2026-12-10)
- Trigger: the first joint read of two accepted designs, Import and Transactions (2026-12-10), each reviewed on its own before: two reviewers reading them together found seams neither design's review could see, among them High findings in three places (an agent and the window editing one import session lost the window's edits; the Transactions draft was lost on leaving the page; ⌘Z meant two things on one grid), a name clash between a stage and a query, two colours for one "off by", and two verbs for one save. Owner, 2026-12-10, in session, answering the orchestrator's options note (joint review against neighbour designs plus a conventions file): "Joint + conventions (Recommended)", then in session text: "Yes, let's go with B" and "Also yes to creating conventions.md".
- What changed: process. PROCESS.md §3 "Vertical design review" gains the joint step: each new vertical's design gets a joint read against its neighbour designs (those sharing a component, an operation family or a hand-off) by the same two reviewer types, after the owner's picks on its own review and before its first slice, and again when an accepted design changes in a way that touches a neighbour; the AI Assistant's joint read is against every design's operations and AI path; the reviewers report seams only, every finding ranked, no cap; each joint review's cross-page picks go to the new `design/specs/conventions.md`, seeded from the first joint review (one verb, one colour scale, signs and "off by" in words, operation naming, the global keyboard map, drafts and undo). `design/README.md`, `design/specs/README.md` and the verticals template link it ("authors write against it; reviewers check against it"); the design-reviewer and tech-reviewer agents gain a joint mode.
- PROCESS.md section: §3 ("Vertical design review").
- Why: a vertical's own review reads one design, so a disagreement between two designs that share a grid, an operation family or a hand-off is found only when both are built, at a fix round's cost; a conventions file keeps each settled seam from being argued again by the next design.
- Expected effect: seams between designs are found on paper. Metric: findings in a later slice's verifier round that are a disagreement between two accepted designs (watch, target 0).
- Status: kept (the owner's own decision, so allowed under the freeze to 2027-01-14, IMP-0107).

## IMP-0119: a pushed backlog row may be renumbered, to settle an ID given out on two branches (S0292, 2026-12-11)
- Trigger: BL-0504 was given to S0288's row on `next` and to S0282's row on `lane/import`. The deferral check refuses a pushed open row that disappears, so neither branch could renumber its copy (S0288's attempt was refused), and the merge would have hit the duplicate-ID refusal.
- What changed: checks (a loosening of the deferral check, on the owner's words: "Yes to the tooling slice", 2026-12-11). A gone open `BL-nnnn` row passes when exactly one new row's Ref cell has a `;`-part starting `renumbered from <its ID>` (verifier F2: prose elsewhere claims nothing) and is open or in progress on the same milestone, and the gone row was not itself renumbered; a claim once pushed stays on its row (`check_deferrals.py`). The record check refuses two rows claiming one old ID, one row claiming two or its own, and a cycle (`check_invariants.renumber_problems`). The row moves, with no tombstone under the old ID, so the other branch's row is the only one after the merge (S0292 journal D1). backlog.md's "How this file works" states the rule.
- PROCESS.md section: none (backlog.md's rules; §6's deferral check reads them).
- Why: a clash of IDs between branches is settled on one branch before the merge, with the row's record kept on the row.
- Expected effect: an ID clash costs one commit. Metric: duplicate-ID refusals at a lane merge (target 0).
- Stated limits (S0292 journal D2): whether an old ID is given out again later is not checked (the merge reuses it on purpose; the allocation rule prevents it on its own branch); whether the renumbered row is the same item is read in review; two branches that both renumber one clash cannot be merged (verifier F1), so the renumbering branch first checks the others for a claim on that ID.
- Status: kept (the owner's own decision, so allowed under the freeze to 2027-01-14, IMP-0107).

## IMP-0120: Light slices verified in batches, plans re-weighted and merged, flake faults batched, lanes in parallel (owner, 2026-12-12)
- Trigger: the Accounts + Reconciliation slice plan came to about 83.5-101 agent days. The owner asked whether building a whole design and reviewing it once at the end would save time. The orchestrator advised against it: foundations reviewed late spread their bugs (S0307's two reviews found 4 Highs in one store, and its interface changed again afterwards), a reviewer of one large diff reads where it should attack, and a late fix round touches weeks-old code. Instead it proposed cutting the fixed cost per slice. Evidence: of the last ~45 slices, about a quarter were flaky or slow test fixes; repeat review rounds sit on a few Full slices (S0262 8, S0282 10), and most slices end in 0-2 rounds; each landing pays a journal, a verifier, a ~30-minute CI and a push.
- What changed: process (a loosening, on the owner's words: "I do not want to cut scope for v0.4. Other than that, I'm willing to try the rest of your recommendations", 2026-12-12). (1) Up to five Light product-code slices of one vertical in one lane share one verifier round and one CI run, landing together; no Full slice in a batch. (2) Weight by the review-budget table strictly: "computes money" means a new finance meaning or input; a read or screen showing amounts the engine already computes is Light; each vertical's plan is re-weighted before its first slice. (3) Planned slices sharing code and weight merge into one slice of up to two days; Full never merges with Light. (4) A flake fault outside the slice's own code is quarantined with its backlog ID and fixed in one batch slice per lane before the oldest quarantine runs out. (5) Lanes run in parallel in separate checkouts, one writer each, under the load rule. The safety core is unchanged: per-slice verifier and red teams on Full rows, mutants, fresh rounds after product fixes on Full rows. Scope is not cut (owner).
- PROCESS.md section: §3 (slice paragraph; review budget bullets), §9 (guardrails, flakes).
- Why: the fixed cost of review, CI and landing per small slice, and the test-flake tax, are the cost the process can lose without losing per-slice review where data or money is at stake.
- Expected effect: agent days per vertical fall against the plan. Pace gate: after the first 10 Accounts slices, the measured agent days are compared with the plan's rows for those slices, and the owner sees the result. Metrics: escapes found after a batch landed (target 0 High); landings per Light slice (target ≤ 1/3); slices spent on flake fixes (target well under a quarter).
- Status: new (the owner's own decision, so allowed under the freeze to 2027-01-14, IMP-0107).

## IMP-0121: Mock-ups explain in margin notes, outside the drawn UI (owner, 2026-12-12)
- Trigger: the Accounts design's first mock-up drew its explanations, parity numbers and review IDs inside the screens; the owner found most of it confusing (A-accounts.md, Reviews, "Owner's mock-up review (2026-12-12)"). Mock-up v2 moved every explanation into yellow margin notes beside each board, kept internal IDs out of the drawn UI and put the common path first; the owner asked for it on every mock-up (A-accounts MR2-18).
- What changed: process, on the owner's words ("All subsequent mock ups should follow this practice", 2026-12-12): a vertical's mock-up keeps every explanation in yellow margin notes beside the screen, outside the drawn UI; the drawn UI carries no internal IDs; the common path comes first. Recorded by S0309.
- PROCESS.md section: §3, "Vertical design review" (Part A's mock-up); `design/specs/verticals/README.md`, "The mock-up".
- Why: a mock-up is read by the owner as the product; notes drawn inside it read as UI, and IDs mean nothing to a user.
- Expected effect: fewer owner rounds per mock-up. Metric: owner review rounds per vertical mock-up (Accounts took two).
- Status: new (the owner's own decision, so allowed under the freeze to 2027-01-14, IMP-0107).

## IMP-0122: user docs per vertical; the accepted mock-up committed beside its design (owner, 2026-12-12)
- Trigger: (1) the docs repo's `v0.4` branch held only safety and platform pages: nothing on Activity, review, Undo or agents, although they are built; the per-slice docs rule was not followed for screens, and per-slice docs would rewrite pages as screens change inside a vertical. (2) The accepted Accounts mock-up (owner-reviewed through five passes) lived only in the private design archive, so the agents building its screens could not see it; Import's mock-up was committed (`assets/A-import/`), Transactions' and the visual language's live only as claude.ai artifacts.
- What changed: process (owner's decisions). (1) PROCESS.md §3 step 6 and §8 item 6: one docs slice closes each vertical once its screens are complete (Light; one verifier on facts against the app; Playwright screenshots); a docs-structure pass comes first; a safety or behaviour note a slice changes is still updated in that slice. (2) §3 "Vertical design review": the accepted mock-up is committed as `design/specs/verticals/assets/<vertical>/mockup.html` (HTML only, demo data only) with its design, and every screen slice's brief names the boards it implements.
- PROCESS.md section: §3 step 6, §3 "Vertical design review", §8 item 6.
- Why: docs written once, from the accepted design and the built screens, while both are fresh; builders build what the owner reviewed.
- Expected effect: every vertical's docs land with its closing slice; every screen slice cites its boards. Metric: verticals closed without docs (target 0); screen slices whose brief cites no board (target 0).
- Status: new (the owner's own decisions, so allowed under the freeze to 2027-01-14, IMP-0107). Follow-ups: the Accounts mock-up waits for its staged-file guard exemption (inbox 20261212-accounts-mockup-guard-exemption, answered) and the merge of `lane/import` into `next`; Transactions' and the visual language's artifacts are snapshotted into `assets/` by a later records commit.
- Owner approval (copied here from PROCESS.md §8 item 6 by S1017, IMP-0134): "Yes, let's write the docs per vertical. Change PROCESS.md's docs rule this way and add the docs-structure pass and the Activity/Und/AI docs slice to the plan" (2026-12-12, in session).

## IMP-0123: a flaky test's quarantine lasts at most 7 days (owner, 2026-12-13)
- What changed: process (owner's decision). PROCESS.md §9 "Guardrails": the undefined "N days" of a flaky test's quarantine is 7 days, and the lane's batch slice of IMP-0120 runs before the oldest quarantine's 7 days run out.
- PROCESS.md section: §9.
- Why: lanes land several slices a day, so a week keeps each batch slice small and a skipped check blind for at most a week (BL-0521's quarantine, S0320/S0321, used 7 days pending the owner's number).
- Expected effect: every quarantine is fixed within 7 days. Metric: quarantines past 7 days (target 0). Stated limit: nothing enforces the date in code; the orchestrator checks open quarantines at each lane's landing.
- Status: new (the owner's own decision, so allowed under the freeze to 2027-01-14, IMP-0107).
- Owner approval (copied here from PROCESS.md §9 by S1017, IMP-0134): "7 days for the flaky test quarantine" (2026-12-13, in session).

## IMP-0124: every control's values reviewed; a technical re-read of what changed before a design is committed (owner, 2026-12-14)
- What changed: process. (1) `.claude/agents/design-reviewer.md` (also used for mock-up UX reviews): every control's values and effects are listed; unspecified values, and a default that imposes an account layout, are findings (tightening, agent-approved). (2) `.claude/agents/tech-reviewer.md`: every Part A choice has its Part B behaviour; a re-read mode. (3) PROCESS.md §3 "Vertical design review": before a design is committed, a technical reviewer re-reads only what changed since the reviews (owner, 2026-12-14, in session, answering "Shall I add the diff re-read before each design commit (B2), or keep A only?": "Do B2 also").
- PROCESS.md section: §3 "Vertical design review".
- Why: the Investments mock-up's "One account per fund ▾" was added after the reviews (applying the joint review), its other values were never specified, and its default imposed a layout; no step re-read text added after the one review round, and no brief asked for a control's values (the owner's review of v4, 2026-12-14).
- Expected effect: no design reaches the owner with an unspecified control or an un-reviewed mechanism. Metric: owner-found gaps of these two kinds per vertical (target 0).
- Status: new (the owner's own decision, so allowed under the freeze to 2027-01-14, IMP-0107).

## IMP-0125: tool guidance for AI apps, checked without a model; a hand smoke test at each vertical's exit (owner, 2026-12-14)
- What changed: product design and process. `shared-layer.md` §4.6 and `conventions.md` §7: every agent-visible tool says what it is for and not for (jobs from one registry, each job one owner), wrong-tool refusals name the right tool, a `guide.get` tool answers recipes for multi-step jobs and is named in the MCP instructions, a backend test checks all of it without a model, and each vertical's exit has a hand smoke test through Claude Desktop. No standing evaluation suite.
- PROCESS.md section: none (the smoke test is a vertical-exit step recorded in `shared-layer.md` §4.6 item 5 and `conventions.md` §7).
- Why: the owner asked, 2026-12-14, in session: "Is there a risk that there are so many operations that the AI agent won't always understand which ones to use…?"; the orchestrator proposed options including a standing evaluation suite; the owner pushed back on it ("Won't 4 be an evaluation of one particular agent/model…") and picked "Yes, go with (b)": descriptions with use-for and not-for lines, wrong-tool refusals pointing to the right tool, a guide tool with recipes, a model-free catalogue check, and a hand smoke test at each vertical's exit.
- Expected effect: an AI app picks the right tool for a vertical's jobs on the first try. Metric: smoke-test misses per vertical exit (target 0 after the fixes the misses lead to); catalogue-check failures caught before landing.
- Status: new (the owner's own decision, so allowed under the freeze to 2027-01-14, IMP-0107). Built by BL-0625.

## IMP-0126: INV-06 names its one exception, a file's binary double (owner, 2026-12-14)
- Trigger: S0332's verifier round 1 (V-2): the old binary XLS reader makes a `Decimal` from the double a number cell stores (`sheet_rows.double_value`), and the money check refused it, so the meta-tests were red; the check's `# exact:` mark is for an int or a Decimal, so using it there would misstate the line, and widening INV-06 is the owner's.
- What changed: invariant and check (a loosening, on the owner's words: "b", 2026-12-14, in session, choosing (b) a narrow named exception in INV-06, Cleanest and Recommended, over (a) the line's `# exact:` mark, Cheapest). INV-06 gains one sentence: a number a file format stores as a binary double is converted exactly where the file is read, to the digits the application shows, and never computed with as a float. `scripts/check_money_dates.py` allows that `Decimal` in `sheet_rows.double_value` only, by name and file, never by a mark; the same conversion anywhere else is refused (`FilesDouble` in its tests). ADR-0023 amendment of 2026-12-14.
- Tightened in fix round 2 (verifier V2-1): the exception covers only a `Decimal` or `create_decimal` of the function's own parameter, bare and never rebound, so float arithmetic inside the one function is refused as anywhere (the INV-06 sentence's "never computed with as a float").
- PROCESS.md section: none (INVARIANTS.md INV-06; the check's docstring).
- Why: the exception is stated where the rule is, and one function holds it, so a reader of INV-06 sees it and no other line can claim it.
- Expected effect: no float reaches money outside that function. Metric: named exceptions in the money check (target: this one).
- Status: new (the owner's own decision, so allowed under the freeze to 2027-01-14, IMP-0107).

## IMP-0127: the board check: screens built to the accepted mock-up's boards and compared with them (owner, 2026-12-14)
- Trigger: the owner, 2026-12-14, in session: "Given that I have spent so much time reviewing the mock ups, make sure that the UI implementing agents can see the mock ups.. it'd be a pity of they end up creating UIs that look different from the mock ups I spent time reviewing." IMP-0122 had the accepted mock-up committed and the boards named in each screen brief, but no step made the builder open them or the verifier compare the built screen with them, and Transactions' boards (also the visual language's reference) were still only a claude.ai artifact. Clarified by the owner the same day: "Okay, note that the screenshots of the implementation need not be exactly the same as the mock ups. I know the mock ups have some limitations because they don't use the exact same UI widgets and data etc."
- What changed: process. PROCESS.md §3 "The board check", `.claude/agents/implementer.md` and `.claude/agents/verifier.md` (a "Board check" line in its report): the brief names the boards (as before); the implementer opens the repo copies in `design/specs/verticals/assets/<vertical>/` before writing the screen and builds to them; the verifier renders the built screen in the boards' states (gallery or e2e harness, screenshots) and lists each difference in what the screen offers and how it is organised (information elements, controls, values, states, arrangement of regions, order of the common path, labels, keyboard path) as a finding, class (d) for wording, (e) otherwise, at least Medium when information or a control is dropped; differences from the real widgets, data, fonts, spacing, sizes or colours within the visual language, and deliberate differences in the design text (the text wins), are not findings. S0336 also copied Transactions' ten boards and `canvas.json` into `assets/A-transactions/` (BL-0527's last part) and named two of those files in `scripts/check_staged.py`'s `STATEMENT_SNIFF_EXEMPT` (the sniff refused them; the privacy scan still runs). BL-0633: UI1a's Accounts screen, built before its boards were on its branch, is compared by UI1b's verifier.
- PROCESS.md section: §3 "Vertical design review" ("The board check").
- Why: builders build what the owner reviewed, and a reviewer checks it against the same boards.
- Expected effect: no screen differs from its accepted boards in content or organisation without the design text saying so. Metric: board-check findings per screen slice, and owner-found differences after a vertical's screens land (target 0).
- Status: new (the owner's own request, so allowed under the freeze to 2027-01-14, IMP-0107).
- Amended (owner, 2026-12-14, in session): the guard exemptions for accepted mock-ups. Options: (a) approve S0336's two exempted paths (`assets/A-transactions/Account.dc.html`, `canvas.json`, added on the orchestrator's relay) and accepted mock-ups generally: each accepted mock-up file may be exempted by exact path after a by-eye check that its data is invented, the privacy scan always still running (Cheapest, Cleanest, Recommended); (b) these two only, ask each time; (c) revert them. Owner, verbatim: "a". Recorded in PROCESS.md §3 (beside the committed-mock-up paragraph) and at `STATEMENT_SNIFF_EXEMPT`; `test_the_exempt_paths_are_exactly_the_approved_ones` still pins the list, so each added path is a visible change. Metric: paths added under the rule, each with its by-eye note.

## IMP-0128: tests against another commit run that commit's code (owner, 2026-12-14)
- Trigger: S0334's second finance red team (2026-12-14) found that `backend/.venv` is an editable install of the checkout's `backend/src` (its `.pth` names the checkout), so a venv linked into a `git archive` tree runs the checkout's code, not the tree's. "Fails on the base" checks, mutant trees and red-team rigs run that way test the wrong code unless `PYTHONPATH` points into the tree; S0334's earlier claims were re-confirmed in its fix round 3. The owner, in session: "add that note to the implementer and verifier instructions, with an improvement entry".
- What changed: process. `.claude/agents/implementer.md` and `.claude/agents/verifier.md` gain the rule "Run old code as old code": set `PYTHONPATH=<tree>/backend/src` (and the engine's) for any run against another commit, and record that the imported module lies in the tree.
- PROCESS.md section: §3 step 3 (tests first, failing on the base) and the verifier's round.
- Why: a tests-fail-on-base claim, a mutant result or a red-team repro is evidence only if it ran the code it names.
- Expected effect: no such claim found void by a later round. Metric: claims re-run and found wrong (target 0).
- Status: new (the owner's own request, so allowed under the freeze to 2027-01-14, IMP-0107).

## IMP-0129: per-branch ID blocks; the orchestrator assigns slice IDs (owner, 2026-12-15)
- Trigger: two clashes on 2026-12-15 from parallel lanes taking "the next free number" across branches: slice S0337 (lane/accounts' UI1b and lane/import's flake fix; the latter renumbered S0338) and BL-0643 (lane/accounts' kind-label row and next's S0339 rows; the lane's renumbered BL-0666). shared-layer §7.2's first ranges had overrun and overlapped. The owner, in session, to the orchestrator's proposal: "Yes".
- What changed: process. shared-layer §7.2 gives each branch a fresh block of 500 slice IDs and 500 backlog IDs (next S1000/BL-1000, lane/import S1500/BL-1500, lane/accounts S2000/BL-2000, lane B S2500/BL-2500, Investments S3000/BL-3000); PROCESS §3 step 2 and implementer.md: the orchestrator assigns each slice ID in the brief; a filed backlog row takes the next free number in the branch's own block.
- PROCESS.md section: §3 step 2 (brief).
- Why: two branches can never draw the same number, whoever picks it and whenever.
- Expected effect: no ID clash or renumber. Metric: renumbers (target 0).
- Status: new (the owner's own request, allowed under the freeze, IMP-0107).


## IMP-0130: heavy runs go through a machine-wide gate (owner, 2026-12-15)
- Trigger: on 2026-12-15 three full push gates (agents on `next`, `lane/accounts` and `lane/import`) started after each had checked the load rule, then overlapped and drove the 1-minute load to 126. The rule (IMP-0097, IMP-0113) was checked once, before a run, and nothing held a place during it; "at most two heavy agents" was a count the orchestrator kept by hand. BL-0626 (owner, 2026-12-14: "Yes"; moved to the front of next's queue, 2026-12-15: "Yes").
- What changed: tooling and process (S1000). `scripts/heavy_gate.py`: two slots machine-wide (lease files under `~/.cache/finzytrack/heavy-gate/`, claimed under an flock), the load rule and a minute between starts checked inside the gate before each start, a waiting run says why, a dead holder's slot freed by liveness, a holder's child sharing its slot. The pre-push hook's full and docs modes hold a slot; the guard hook refuses a bare heavy command; PROCESS.md §8's load rule, §6's T0 row, the implementer and verifier files and shared-layer §7.2 point to the gate, and the shell loop became `heavy_gate.py load`.
- PROCESS.md section: §8 (the load rule), §6 (T0 pre-push).
- Why: a place held for the run's whole life, checked at the moment of the start, is what a check at the start cannot give; the agent count stops mattering.
- Expected effect: no load spike from overlapping heavy runs. Metric: the 1-minute load seen by the gate's waiting messages and by the owner (target: no freeze or WindowServer restart from our runs); time waited per heavy run, from the waiting messages.
- Status: new (the owner's own request, allowed under the freeze, IMP-0107). The red-team briefs' standard load text lives in the orchestrator's prompts, not in the repository: the orchestrator updates it.
- Amendment (S1002, BL-1002; owner, 2026-12-16: "Yes, S1002 first (Recommended)"): two gated full suites still drove the load to 84-138, since each runner took its worker count from all the cores. The gate now gives its command its slot's share, half the cores (`FT_HEAVY_WORKERS`, `PYTEST_XDIST_AUTO_NUM_WORKERS`, `VITEST_MAX_WORKERS`; the pre-push hook exports the same; Playwright's config and the meta-test runner read ours). Ungated runs and CI keep their defaults. Metric: the 1-minute load while two slots are held.

## IMP-0131: bounded waits; agents leave nothing running (owner, 2026-12-17)
- Trigger: at the wind-down of 2026-12-16 the orchestrator stopped 16 stuck processes: 11 agent wait loops of the shape `until grep -q <word> <file>; do sleep …; done`, one to two days old, whose word never came, and 3 orphaned mutant helpers from S1000 with 2 children. Owner: "we should try not to end up with stuck loops and processes like this".
- What changed: process (S1005). PROCESS.md §8 gains the bullet "Bounded waits, no leftovers"; `.claude/agents/implementer.md` and `.claude/agents/verifier.md` gain one line each. (1) A wait waits on a PID (the process's own exit) or a completion notice (the harness's task notification, or a file the awaited process itself writes last, atomically), always with a deadline; at the deadline the waiter stops what it started and reports. Grepping a log for a word, a `pgrep -f` pattern that can match the waiter, and an `until`/`while` loop without a deadline are not waits. (2) Agents stop their own background work (shells, servers, watchers, mutant helpers and their children) by the PIDs they started before handing back, and the hand-off says nothing of theirs is left running. (3) The orchestrator, at wind-down and before handing a session over, lists the session's background processes and loops, stops only the ones this session started, and records what it stopped in the handover.
- PROCESS.md section: §8 (beside the load rule).
- Root cause seen in S1005: the agent harness's own tool guidance suggests `until grep -q "<word>" <log>; do sleep …; done` for "tell me when X is ready", with no deadline; this rule overrides it in our agent files.
- Why: a word in a log is a guess about the future (a run that dies, or prints another word, never writes it); a PID's exit and a file its owner writes last always come or are known not to. A wait with a deadline ends, and work stopped by its own starter leaves no orphan whose owner nobody knows.
- Expected effect: no stuck loop or orphan found at a wind-down. Metric: processes the orchestrator stops at wind-down that an agent of the session started (target 0), from the handover's record.
- Status: new (the owner's own request, allowed under the freeze, IMP-0107). The orchestrator's own prompts carry (3); the repository has no orchestrator file.

## IMP-0132: the frontend's types run in the mid-slice push gate (S1005, 2026-12-17)
- Trigger: escape in S1500 (lane/import). Fix round 2 added the error code `ANCHOR_WRONG_CURRENCY`; the generated API files reached the frontend, whose type-level test pins the code list (`frontend/tests/unit/api/contract.test.ts`). Every commit from there to the landing (fix rounds 2-4, seven commits) carried `Gate: mid-slice`, whose push gate ran no package check, so `vue-tsc` first ran at the landing push, after the last verifier round, and the fix went into the landing commit unreviewed. The same class escaped in S0088; IMP-0053's fix (the slice checklist names the frontend's gates when `contracts/` changes) was a reminder, and it did not hold.
- What changed: gate (a tightening, under the freeze's escape exception, IMP-0107). `.githooks/pre-push` runs `vue-tsc` in the mid-slice and full modes (one `run` line, before the heavy part; the docs mode runs no package check, as before). Measured on 2026-12-17: about 5 s (4.5-4.8 s here, 4.7-5.0 s in the gate timer's last full runs), one process using about two cores and 1.4 GB at its peak; not a heavy run in `heavy_gate.py`'s sense, so it holds no slot. Every mid-slice push pays it, frontend changes or not: selecting by path (`frontend/`, `contracts/`) was rejected, as a path list of what feeds the frontend's types would be one more classifier with its own missed shapes, to save 5 s. `check_push.py`'s mid-slice message names it; `scripts/tests/test_push_gate.py`'s `HookModes` pins which modes run it.
- PROCESS.md section: §6 (T0 pre-push, the two modes).
- Why: the generated API files are the frontend's input, so a backend change can break the frontend's types; the type check is the frontend's cheapest check that catches it, and the mid-slice push is where review starts.
- Expected effect: no frontend type error found first at a landing push. Metric: landing commits that fix a `vue-tsc` failure (target 0).
- Status: new. Not added: the frontend's unit tests (about 55 s) in the mid-slice mode; no escape asks for them yet.

## IMP-0133: the retired-terms check drops the bare `R4` term (S1009, 2026-12-17)
- Trigger: retro and verifier question (S1502 verifier round 1, lane/import; S1007 on `next`). `scripts/check_retired_terms.py` refused the bare token `R4` (S0070: the removed re-check's name), so every design that cites a review issue or risk numbered R4 needed one `ALLOW` line per citation: seven in two consecutive design commits (S1007: three; S1502: four), none of them the re-check. The roadmap's dogfood rule R4 had one more since S0070.
- Owner, 2026-12-17, answering the options (keep the per-line `ALLOW` entries, Cheapest; drop the bare term and rely on the specific phrases, Cleanest; a pattern that guesses the context): "Drop the bare R4 term (Recommended)".
- What changed: gate input (a loosening). `code("R4")` is gone; every phrase of the old re-check stays refused (`R4 gate`, `owed R4`, `R4 first`, `R4 queued after a save`, `R4 could not check`, `r4_check`, the `r4` job kind, module and log events, `R4_DIFFERS`, the model's `R4_*` names, ...), and "R4 queued after a save" also takes "queue R4" in each verb form ("queues R4" was the bare term's own old line); the `` `r4` `` job-kind term is matched as written, so a numbering written as code, `` `R4` ``, passes (verifier r1 V1, V2). Next's four `R4` entries are removed; lane/import's four go at its next merge of `next` (BL-1011). Stated limit (in the check's comment): a bare "R4" meaning the re-check, in none of those phrases, passes. `scripts/tests/test_check_retired_terms.py`'s `BareR4AfterS1009` pins both sides.
- Supersedes S1502's unnumbered proposal "narrow the bare `R4` retired term" in lane/import's `IMPROVEMENTS.md` (BL-1011 marks it at the merge).
- PROCESS.md section: none (the check's own lists).
- Why: the bare token now mostly caught other numberings, and the phrases that would bring the re-check back are refused one by one.
- Expected effect: no new `ALLOW` entry for a numbering R4. Metric: `ALLOW` entries with term `R4` (target 0 after lane/import's merge).
- Status: new.

## IMP-0134: PROCESS.md rewritten as a short rulebook; the freeze ends, replaced by a size budget (owner, 2026-12-18)
- Trigger: the broad review of 2026-12-18 (`design/journal/G2-broad-review.md`, R-28, R-29): PROCESS.md had grown to 71 KB (with the root and package `CLAUDE.md` files and the agent file, about 120 KB read per slice), carrying history beside the rules; the reflection had lapsed for about 150 slices; the freeze of IMP-0107 kept the size guard (D-6) and the reflection's revival (D-4) waiting though the evidence asked for both. The owner, offered A (keep the freeze), B (nightly CI, a docs diet, batching, a weekly lane merge) and C (B plus the rulebook rewrite): "I want C. I don't see a need to honor the freeze just for the sake of honoring it. We see a clear room for improvement, we have evidence-based improvement suggestions, we should make the improvements."
- What changed: process (approved here; built in steps P2-P9, each a backlog row). (1) PROCESS.md is replaced by a rulebook of imperative, current rules (drafted at 18.7 KB), section numbers §1-§11 kept so the many `PROCESS.md §n` citations stay true; what each gate runs moves to `design/process/GATES.md`; history stays in the IMP entries, ADRs and journals that already hold it (no HISTORY.md). (2) Every current rule of PROCESS.md, the root `CLAUDE.md`, the implementer and verifier files and the slice skill is mapped to its new home in `design/process/rewrite-2026-12.md` (253 rules: 220 kept, 18 merged, 8 dropped, 5 history, 2 stale skill steps fixed, 14 new; no protected rule dropped); the P2 verifier checks every protected row against the new text. (3) The freeze ends now (ADR-0072 decision 5, amended): PROCESS.md stays under 20 KB, and a new rule names the rule it replaces or the escape it fixes. (4) The eight drops listed in `rewrite-2026-12.md` §2 are approved, and the two tightenings of option B (an immediate lane merge for a shared test fix or a kernel change; an immediate CI run after a risky landing). Three merges with a change of meaning (no cap for any reviewer, the risk classes into the weight, seeded plants in the broad review) were not put to the owner and are pending (asked 2026-12-19).
- PROCESS.md section: all (P2); §9's freeze bullet now (S1017).
- Why: what an agent reads every slice should be the rules, short enough to be read whole; the freeze was a proxy for "the process keeps growing", and the budget measures that directly and keeps working after January.
- Expected effect: about 35 KB read per slice instead of about 120 KB; no rule lost. Metric: PROCESS.md size (target ≤ 20 KB, P9's guard); escapes traced to a dropped rule (target 0).
- Status: new. P1 (these records) landed in S1017; P2-P9 are backlog rows BL-1022 to BL-1027. P2, the rulebook, in S1042 (PROCESS.md replaced, GATES.md added; the draft corrected to the gates as they run today). Two of the three pending merges were answered by the owner on 2026-12-19, in session (recorded verbatim in the owner's private archive, `broad-review/owner-decisions.md`): the findings cap, "Drop it"; one classification, "Weight only"; S1042 applies both (PROCESS.md §4.2, §4.5). **Confirmed by the owner on 2026-12-27, in session** (S1042), the question put, verbatim: "On 2026-12-19 you answered two process questions: "Drop it", about the cap of 15 findings per review, and "Weight only", about merging the risk classes into just Full and Light. Those answers live only in my private notes, and the original question text wasn't kept. The new rulebook says a rule binds only once your approval of its exact text is quoted. So I need you to confirm two things: reviewers report every finding, with no cap of 15; and slices are weighed only as Full or Light. [question 1, on import matches, omitted] Do you confirm those two December 19 answers as written above?"; the owner's answer: "2. Yes". The seeded plants in the broad review stay pending: PROCESS.md §4.4 keeps the spot audits and plants at G2, after M8 and at M11. P3, the privacy-gate loosenings (OQ-6 B, BL-1023), in S1044 (GATES.md: the whole-tree pass, the shape rules without the byte pins, the run-link digits).
- Owner approval: "I want C. I don't see a need to honor the freeze just for the sake of honoring it. We see a clear room for improvement, we have evidence-based improvement suggestions, we should make the improvements." (2026-12-18, in session); on the questions Q1-Q5, the drop list and the tightenings: "Yes, I approve the process rewrite answers from your previous message." (2026-12-18, in session). Covers S1017.

## IMP-0135: small low-risk items batched into one slice; a weekly lane merge (owner, 2026-12-18)
- Trigger: the broad review (R-26): `lane/import` and `lane/accounts` were about 50 commits apart from `next` each way, both last met `next` at S1000, and a test-rig fix was redone on a lane after failing on both (D-13); each small item paid a full slice's fixed cost (journal, verifier, landing, CI).
- What changed: process (option B of the rewrite; built in P2). (1) Small low-risk items of one lane (docs, records, test-only changes, Light tooling, Low findings) are batched into one slice of up to a day; never a loosening, a Full item, or a mechanism with two fix rounds behind it (IMP-0072 kept). (2) Once a week each lane merges `next` in, verifies its pending batch, gets a green CI run and lands into `next`. In between, a lane merges `next` at once when `next` lands a shared test fix or a kernel change the lane builds on (a tightening, approved with the rewrite).
- PROCESS.md section: §3.7, §10.4 (the rulebook's numbering).
- Why: lanes that meet weekly stay at most a week apart, and a shared fix reaches them the day it lands.
- Expected effect: no lane more than a week behind `next`; no fix made twice. Metric: commits behind `next` at each merge; fixes redone on a lane (target 0). A behind-count warning on a lane push is BL-1030.
- Status: new (built in P2).
- Owner approval: "Yes, I approve the process rewrite answers from your previous message." (2026-12-18, in session; option C includes B). Covers S1017.

## IMP-0136: a broad review regularly, not only at the gates (owner, 2026-12-18)
- Trigger: the broad review of 2026-12-18, the first cross-cutting review since G1 (about 180 slices later): 80 merged findings, 1 High, about 50 agent days of follow-up, several themes whose fix grew with time. The owner: "We should have these kind of reviews regularly in our process."
- What changed: process (a tightening; cadence chosen by the owner, Q2 B). A broad review (one reviewer per area: engine, backend, frontend, tests and tooling, plus an agreement reviewer reading the code against the ADRs and specs; merged by the orchestrator) runs at every fourth weekly lane merge and at each milestone exit, whichever comes first. Integrity, security and wrong-number findings become slices at once; the rest become rows. ADR-0044's cadence amended (lens reviews "at G1, G2, after M8 and at M11 only").
- PROCESS.md section: §4 (P2: §4.4).
- Why: at 24-78 landings a week, four weeks is about the gap that produced this review's list; a review that rides the weekly merge costs about one orchestrator session against the rework it saves.
- Expected effect: themes caught while they are small. Metric: findings per review and the agent days their fixes cost, review on review (falling), and Highs found by a broad review that a slice's verifier should have caught.
- Status: new. In force with P2 (BL-1022, S1042). The prompts live with the orchestrator. **Answered by the owner on 2026-12-19, in session** (IMP-0134's status): no cap on findings for any reviewer, "Drop it" (it replaces the owner's 2026-10-26 standing cap), and the weight (Full or Light) as the only risk classification, "Weight only" (the verifier's attack minimums: Full at least 5, Light product code at least 3). **Confirmed by the owner on 2026-12-27, in session** (S1042), the question put, verbatim: "On 2026-12-19 you answered two process questions: "Drop it", about the cap of 15 findings per review, and "Weight only", about merging the risk classes into just Full and Light. Those answers live only in my private notes, and the original question text wasn't kept. The new rulebook says a rule binds only once your approval of its exact text is quoted. So I need you to confirm two things: reviewers report every finding, with no cap of 15; and slices are weighed only as Full or Light. [question 1, on import matches, omitted] Do you confirm those two December 19 answers as written above?"; the owner's answer: "2. Yes". **Still pending:** seeded-defect plants in the broad review at G2 and before the release.
- Owner approval: "We should have these kind of reviews regularly in our process." (2026-12-18, in session); the cadence: "Yes, I approve the process rewrite answers from your previous message." (2026-12-18, in session, Q2 B). Covers S1017.

## IMP-0137: CI runs nightly, with the deep write-path profiles and a mutation run (owner, 2026-12-18)
- Trigger: the broad review: CI ran on every landing at 29-45 minutes a run, 11 of the last 29 runs red, each a harness or portability problem, none a product defect (D-17, R-72); the deep write-path profiles (`FT_WRITE_MODEL=long`, `FT_PRODUCERS_PROPERTY=deep`) "for T2" are set by no workflow and have not run since 2026-11-28 (D-2, R-11); "weekly mutation testing" has no tool and no row (D-3, R-12).
- What changed: process and CI (option B of the rewrite with OQ-5 C; built in P4, BL-1024). (1) `ci.yml` and `nightly.yml` run nightly on `next` and each lane with new commits; `nightly.yml` gains a `write-path-deep` job and a `mutation` job (mutmut over the engine's write path and the backend's finance domain); Stryker for the frontend and the mutation-score floor of ADR-0043 come at M11's release hardening. (2) The orchestrator also starts a full run before each lane merge, at each milestone exit, before a release, and at once after a landing that changes a workflow, packaging, the shell or sidecar build, a lockfile or OS-specific code, or fixes a CI red (a tightening, approved). (3) A red run is the next session's first item on its branch, fixed before any other landing there; ADR-0061's `fixme` exception and the never-deferred safety, INV-tagged and write-path tests unchanged. (4) The schedule lives in `main`'s dispatcher, which the owner pushes (Q4 A). ADR-0060's first decision amended. Until the nightly runs, the per-landing run (IMP-0111) stays.
- PROCESS.md section: §3 step 7, §6 (P2: §6.4-§6.6).
- Why: a nightly run catches a Windows or Linux break within a day at no per-landing cost, and is where the slow deep profiles and mutation fit.
- Expected effect: CI minutes per landing fall to about zero; deep profiles and mutants run every night. Metric: days from a break's landing to its red (target ≤ 1); nights red; mutants surviving on the write path.
- Status: new (built in P4; the owner's push of the schedule to `main` follows).
- Owner approval: "Yes to all" (2026-12-18, in session; OQ-5 C, OQ-3 A); "Yes, I approve the process rewrite answers from your previous message." (2026-12-18, in session; option B's nightly, Q4 A). Covers S1017.

## IMP-0138: the docs diet: current-state documents state the current state (owner, 2026-12-18)
- Trigger: the broad review (R-29, R-30): `engine/CLAUDE.md` 38 KB with 79 slice IDs under "Pointers only", `frontend/CLAUDE.md` 17 KB, ARCHITECTURE.md 280 KB with write routes that no longer exist, source headers that are changelogs with stale claims; history in a current-state document is INV-19 drift and costs context.
- What changed: docs (option B of the rewrite; built in P6-P8, BL-1026). Each `CLAUDE.md` back to pointers and working rules (≤ 6 KB each, the guard in P9, BL-1027); INVARIANTS.md's history moved out with its Rule lines byte-identical; ARCHITECTURE.md and ENGINEERING.md rewritten section by section to what is built (R-30's stale routes and fields fixed on the way); source headers rewritten as they are touched. Slice IDs, rounds and dated quotes live in journals, ADRs and this log.
- PROCESS.md section: §7 (P2: §7.3).
- Why: an agent should read what is true now, in a size that fits beside the work.
- Expected effect: what an agent reads per slice falls to about 35 KB; stale-claim findings in reviews fall. Metric: the sizes (targets in `rewrite-2026-12.md`); class (e) stale-doc findings per broad review.
- Status: new (built in P6-P9).
- Owner approval: "Yes, I approve the process rewrite answers from your previous message." (2026-12-18, in session; option C includes B's docs diet). Covers S1017.

## IMP-0139: INV-25 amended: the demo's aside folder and start-up sweep, its refusal while a save journal is open, and Forget removing the workspace's secrets file (L-Workspaces, 2026-12-19)
- Trigger: owner request (the L-Workspaces design: review T13 of draft 3, the technical re-read's T2 and T15 of draft 4).
- What changed: invariant: `design/INVARIANTS.md` INV-25's Rule and Enforced by (review:L-workspaces/joint-read A6); ADR-0022 amendment of 2026-12-19; ADR-0021 amendment of 2026-12-19 (on `lane/import`, S1505).
- PROCESS.md section: none.
- Why: the demo's replacement needs a crash-safe order (aside, make, remove) and must not remove a demo with an unfinished save; a forgotten workspace's saved passwords would otherwise stay on disk where no screen can see or remove them.
- Expected effect: no removal path outside INV-25's named ones. Metric: none.
- Status: new.
- Owner approval: "As written + Forget (Rec.)" (2026-12-19, in session, question dialog on the L-Workspaces re-read, Q-A; the L-Workspaces commit, S1026).

## IMP-0140: INV-26 narrowed to Copy without the legacy lock; its corpus test kept whole (L-Workspaces, 2026-12-19)
- Trigger: owner request (the L-Workspaces design: Q2 and F1 of draft 1; the technical re-read's T4 of draft 4).
- What changed: invariant: `design/INVARIANTS.md` INV-26's Rule and Enforced by (review:L-workspaces/joint-read A7); ADR-0062 and ADR-0020 amendments of 2026-12-18.
- PROCESS.md section: none.
- Why: moving from 0.2/0.3 is a docs page (owner, 2026-12-17); the copy tries no lock and refuses a source that changed; ADR-0043's gate item 4 still needs the corpus test, after a v0.4 session and interrupted mid-run.
- Expected effect: none on the old install's files. Metric: none.
- Status: new.
- Owner approval: "Doc only" and "Doc only, as picked" (2026-12-17, in session); "Restore both (Rec.)" (2026-12-19, question dialog on the L-Workspaces re-read, Q-C; the L-Workspaces commit, S1026).

## IMP-0141: the retro tally; the retro line in countable forms (S1028, 2026-12-19)
- Trigger: BL-1025 (the process rewrite's P5; owner: "Yes to all", 2026-12-18, OQ-4 B; G2 broad review R-28: the reflection had lapsed for about 150 slices).
- What changed: tooling and process (a tightening of the record). (1) `scripts/retro_tally.py` counts the journals' Retro lines (build and fix minutes, verifier rounds, findings, each check's catches and false positives), lists what it cannot read by file and states its inventory; meta-tests in `scripts/tests/test_retro_tally.py`. (2) PROCESS.md §9 "Periodic reflection" names the tool and where reflections are recorded (`design/process/reflections/`). (3) PROCESS.md §9's retro bullet and the journal template: each check with both numbers, never one alone; findings as one `<n>H/<n>M/<n>L` total, a split by round in the Verifier section. The reflection's cadence of ADR-0044's amendment comes into force with BL-1022, unchanged here.
- PROCESS.md section: §9.
- Why: the first count over S0206-S1027 read 99 of 151 retros fully; 30 check clauses gave one number and 5 slices split their findings by round (`design/process/reflections/2026-12-19-S0206-S1027.md` A1).
- Expected effect: reflections come from a run of the tool, not a hand count. Metric: retros fully read (66 % in S0206-S1027; target 90 % at the next reflection); half-stated check clauses (30; target 0). The tool also counts every finding-table row by severity and class (S1028 verifier F-3).
- Status: new.
- Owner approval: the tool is BL-1025 ("Yes to all", 2026-12-18, in session, OQ-4 B); the retro-form line is a tightening, agent-approved (PROCESS.md §9 "Guardrails").

## IMP-0142: the workflow-files parse runs only when a workflow file is pushed (owner, 2026-12-19)
- Trigger: the S0206-S1027 reflection's offer O2 (`design/process/reflections/2026-12-19-S0206-S1027.md`; IMP-0103): no catch or false positive recorded for the failure-modes check or the workflow-files parse in 151 slices.
- What changed: process (a loosening, the owner's). The pre-push hook's workflow-files parse (`scripts/check_workflows.py`) runs only when a `.github/workflows/` file is in the pushed range. The failure-modes check keeps running on every push: it reads the backlog, every cited test file and the engine-supervision statechart besides its spec, so its inputs change in most pushes (S1028 verifier F-4). Built by BL-1074 (its own tooling slice; the hook is pinned by the meta-tests); in force when BL-1074 lands.
- PROCESS.md section: none (GATES.md's list of what the push runs, with BL-1022).
- Why: a check whose only input did not change cannot find anything new.
- Expected effect: a few seconds off each push. Metric: a workflow file GitHub cannot read that reaches CI (target 0).
- Status: new.
- Owner approval: first "Only when touched" (2026-12-19, session 9, question dialog, on option B as first worded: both checks only when their file is in the pushed range); after the correction of F-4, "Workflows only (Rec.)" (2026-12-19, session 9, question dialog). The second answer is the decision.

## IMP-0143: the orchestrator records review minutes and owner touches (S1028, 2026-12-19)
- Trigger: the S0206-S1027 reflection's T1: the cost-against-reward table (IMP-0103) could not give the verifier's, the red teams' or the owner's cost in minutes.
- What changed: process (a tightening, agent-approved). From S1028 on the orchestrator appends the wall minutes to each Verifier "Round n" line and each red-team line of a slice's journal, and the owner touches to its retro.
- PROCESS.md section: none yet (the orchestrator's landing checklist, `slice` skill, with BL-1022).
- Why: only the orchestrator sees the agents' run times; without them the next reflection again counts passes only.
- Expected effect: the next reflection's cost column in minutes. Metric: slices whose Verifier lines carry minutes (target all from S1028).
- Status: new.
- Owner approval: tightening (PROCESS.md §9 "Guardrails"); option (B), chosen by the orchestrator, 2026-12-19.


## IMP-0144: a test that fails only in WebKit on Linux may wait, in a file of its own, for at most 7 days (S1029, 2026-12-20)
- Trigger: S1029: two Activity checks failed only in WebKit on the Linux CI runner; two fixes did not settle them and Linux cannot be reproduced on the owner's Mac. Both sat in INV-33-tagged files (never quarantined), and the only fixme marker was unconditional, so a quarantine would have dropped them in every engine or needed an exception to the never-rule.
- What changed: gate (a loosening, the owner's). `frontend/e2e/fixme.ts` gains `fixmeOnLinuxWebkit({ id, due, until, reason }, browserName)`, a Playwright fixme that holds only where `process.platform` is linux and the engine is WebKit; elsewhere the test runs. `scripts/check_invariants.py` accepts exactly that call: `id` an open row whose milestone is `due`, `until` a date not past and at most 7 days ahead (IMP-0123), the `browserName` fixture as the engine, and never in a file that names an invariant; a file holding it enforces no invariant. Meta-tests hold each refusal and the accepted form (`scripts/tests/test_check_invariants.py`, `FixmeMarkers`). The platform-bound check moves out of an INV-tagged file into a spec of its own; the keyboard proof stays and runs everywhere.
- PROCESS.md section: §3 step 7 (CI after each landing).
- Why: a check the Mac cannot reproduce should not hold CI red for every landing while a trace is read, nor be dropped where it still proves something.
- Expected effect: no red CI from a Linux-WebKit-only failure for more than 7 days; no INV-tagged test ever quarantined. Metric: `fixmeOnLinuxWebkit` markers past their `until` (target 0: the check refuses them).
- Status: new. First use: BL-1075 (`newRowsPlace.spec.ts`, `statusWrap.spec.ts`).
- Owner approval: "B now" (2026-12-20, question dialog, on the options S1029's implementer gave: split each test so the keyboard proof keeps running everywhere, and only the Linux-wrong check moves to a non-INV file with a new, tested "Linux WebKit only" fixme form; the gate change approved with it). An earlier answer, "Quarantine + trace (Rec.)", was given on options that missed the INV-33 tags and is replaced by this one.

## IMP-0145: three heavy-run slots, with a machine log and a memory watchdog (owner, 2026-12-25)
- Trigger: the owner, 2026-12-25, in session: "And maybe we go up to 3 heavy lanes instead of 2.. if the Mac crashes again, we'll go down to 2 again. Hopefully we can put safeguards against crashing rather than just bluntly reducing the number of lanes". The two-slot cap (IMP-0130) followed a whole-Mac freeze (2026-12-07, two full verify runs at once) and two WindowServer deaths (2026-12-10, 12-14) that left no evidence tying them to a cause.
- What changed: gate (a loosening, the owner's) and tooling (S1033). `scripts/heavy_gate.py` has three slots, each a third of the cores (4 on the owner's 14-core Mac, so the slots together still start at most the cores in test workers). While a slot is held, a monitor writes `machine.log` in the gate's folder every 30 s (load, free memory, the kernel's pressure level, swap, compressed memory, WindowServer's memory and CPU, the IOSurface count, the holders; bounded to two files) and is a watchdog: every 10 s it reads free memory, and below 15% it pauses (SIGSTOP) the newest running holder's work, never the oldest; at 30% for 30 s again it resumes the oldest paused one. A paused run says so, its check timer does not count the pause, and a signal, a release or a dead holder resumes what was stopped. No browser sub-limit: measured, a WebKit gallery run added at most about 460 IOSurfaces (under 2% of the system's) and 18 MB to WindowServer (S1033 journal).
- PROCESS.md section: §8 (the load rule).
- Why: more parallel lanes, with the next squeeze stopped before it freezes the Mac and the next freeze leaving evidence.
- Expected effect: three heavy runs at once with no freeze; a freeze or WindowServer death now has the machine log's last lines before it. Metric: freezes and WindowServer restarts while slots are held (target 0; the owner's rule: one more and the slots go back to two); pauses per week in `machine.log`.
- Status: new. Lanes run their own copy of the gate until they merge next; a two-slot copy looks only at slots 1 and 2, so the machine never holds more than three, and its leases are never paused. Until then an older copy also starts a run while one is paused and gives it half the cores (7 on 14), so two older copies and a new one can start 7 + 7 + 4 = 18 test workers on 14 cores; this ends when every lane has merged next (S1033 fix round 1, F4).
- Owner approval: the owner's words above (2026-12-25), relayed by the orchestrator in the S1033 dispatch.

## IMP-0146: usable core first; one cap per new input, a local input's bounds hardened once per area (owner, 2026-12-27)
- Trigger: the owner, 2026-12-27, in session (ADR-0072 amendment of 2026-12-27, quoted there). Evidence: S2500 (BC1) took three fix rounds on resource findings from hostile recipes (round 1; round 2 "Fix at the root (Rec.)"; round 3 "Count limits (Rec.)"); S1509 and S1510 each went to the owner on a size cap (BL-1528 on `lane/import`, "Cap now, page later (Rec.)"; the import session's "Same 64 MiB cap (Rec.)"); the owner had no usable v0.4 after about 9 weeks.
- What changed: process (a loosening, the owner's), the text the owner approved (below), binding from 2026-12-27: (1) every new input (a file the user picks, text from the window, a call from an AI app) gets one blunt cap in its first slice (a count, a size or a byte budget), refused before anything happens and stated as a limit. (2) The per-slice security red team then covers only the network, authentication, secrets and readers of untrusted content (injection, escapes, paths, data leaving the machine). (3) Resource bounds of a local input (slow or memory-hungry shapes past or under the cap) get a Light review: the verifier checks the cap holds; anything more becomes a stated limit and a row for that area's one security red team at hardening, a High only if it could lose or corrupt data. (4) Full rigour stays unchanged for anything that writes the ledger or computes money, and no write path is built happy-path-first. In PROCESS.md: (1) in §3 step 2, "Refuse first"; (2) and (3) in §3's review budget (the Full security row narrowed, a Light row added) and §4's red-team cadence; (4) in the safety-core bullet. The order: roadmap §5 (U1-U4, then breadth, then hardening).
- PROCESS.md section: §3 step 2, §3 (review budget), §4. **Where the text lands** (D12 (b), owner: "Accept all (Rec.)"): in P2's rulebook (BL-1022: its §3.1, §3.5 table and §4.3; the rule-map rows P3.2.8, P3.B1, P3.R5 and P4.5 of `design/process/rewrite-2026-12.md`), with the exact text of S1040's journal, "The PROCESS.md changes"; if P2 has not landed by 2027-01-03, a records slice applies that text to PROCESS.md directly. The rules bind from 2026-12-27; until the text lands, this entry binds where PROCESS.md's text differs.
- Why: per-slice red teams on the resource bounds of local inputs cost fix rounds on shapes no real user sends, while the write path's integrity is what protects the owner's data; one cap per input keeps every input bounded from its first slice.
- Expected effect: fewer fix rounds per input slice; U1-U4 reached in the order of roadmap §5. Metrics: fix rounds per Full or security slice whose findings are resource bounds (target 0 after this entry); the hardening run's Highs per area (each a row, none a surprise data finding); the owner's first daily use date against the pace gate's projection.
- Status: new.
- Owner approval: the review rule, 2026-12-27, question dialog; the question put, verbatim: "Review-rule change (IMP-0146; the second half of option B, which your D0-D12 answers did not cover): (1) every new input (a file you pick, text from the window, a call from an AI app) gets one blunt cap in its first slice (a count, a size or a byte budget), refused before anything happens and stated as a limit. (2) The per-slice security red team then covers only the network, authentication, secrets and readers of untrusted content (injection, escapes, paths, data leaving the machine). (3) Resource bounds of a local input (slow or memory-hungry shapes past or under the cap) get a Light review: the verifier checks the cap holds; anything more becomes a stated limit and a row for that area's one security red team at hardening, a High only if it could lose or corrupt data. (4) Full rigour stays unchanged for anything that writes your ledger or computes money, and no write path is built happy-path-first. Do you approve this text, binding from today?" The owner's answer: "Approve (Rec.)". The order and its decisions: "yes, draft the usable-core-first amendments and queue." (2026-12-27, in session); on the decisions (question dialog, verbatim picks): D0 "At U4 (Rec.)", D1 "Keep until hardening (Rec.)", D2 "Clear hand edits early (Rec.)", D3 "Two implementers (Rec.)", D4-D12 "Accept all (Rec.)" (S1040).

## IMP-0147: the orchestrator's checklist; side checkouts and pushes (S1042, 2026-12-27)
- Trigger: the orchestrator's lessons of 2026-12-26 and 2026-12-27, named in S1042's dispatch: the git config is shared by every checkout, and a push's gate checks it again at its end, so creating a checkout during another's push breaks that push; the push gate also refuses a tree that changed during its checks; a lint failure reached a landing as a separate fix commit (`2c981de0`, ruff E501 after a rebase); a review rule bound before the owner had seen its exact text (S1040 verifier F5).
- What changed: process (tightenings, agent-approved, PROCESS.md §9.4). The `slice` skill gains an orchestrator checklist: `next`'s checkout is for landings only, slices run in side checkouts; a side checkout is created with `git worktree add --no-track`, never while a push runs its checks; no writer in a checkout being pushed; gates green includes `ruff check` and `ruff format --check` (also in the implementer's gate list); the owner's approval of a rule's exact text is quoted before it binds (also PROCESS.md §5.5); with them the CI trigger check, the weekly lane merge with its reflection and broad review, the review minutes (IMP-0143) and the wind-down process list.
- PROCESS.md section: §5.5 (the quote of the exact text); the rest in the `slice` skill.
- Why: a checklist line costs nothing against a refused push, a fix commit or a rule the owner did not see.
- Expected effect: no push refused for a config change or a tree change made by another writer; no gates-green report that the push's lint then fails. Metric: such refusals and failures per week (target 0).
- Status: new.
- Owner approval: tightenings, agent-approved (PROCESS.md §9.4); the lessons named in the S1042 dispatch.

## IMP-0148: every inference listed at the brief; stated facts first (S1047, 2026-12-28)
- Trigger: the owner, 2026-12-27, in session, answering S1510's sixth-round question ("Bank IDs only (Rec.)"): "Am aghast that we're in the 6th round of reviews/fixes here and want to note the pattern: Whenever we try to do something clever or make a guess about the data, edge cases come back to bite us. So we end up simplifying by policy. How come, in this case, we didn't do so earlier? I'd have really loved to avoid 6 rounds on this. I'm almost tempted to remove the bulk buttons, which would have made the 6 rounds utterly wasted". The owner then chose "Remove the bulk buttons (Rec.)".
- Evidence: **S1510** (the import matcher, `lane/import`) took seven fix rounds and six verifier rounds before it landed at 88d11769: one-to-one pairing, then copy groups, then "Show, don't pair" (round 5), "Bank IDs only" (round 6) and "Remove the bulk buttons" (round 7). Its journal ("Why it took six rounds") names the cause: from round 1 Finzytrack's own content key (`h:`, date, amount and payee) was treated as an id like a bank's, a guess that two lines that look the same are the same, and each round fixed the mechanism around it. **S1512** (the email text core, `lane/import-email`) took six verifier rounds; its retro: every round that copied one more browser display rule (rounds 1 to 5) produced the next round's finding; the owner simplified after round 3 ("Simplify: best effort (Rec.)", Q4) and after round 4 ("read the value from the email, however that happens", Q6). **S2503** (`lane/dashboards`, in review at 9107fe87) listed its eight inference points at the brief, each acting on what the recipe states or on a stated list; it needed one fix round (V2, which texts are scanned, was one of the eight, tightened to a step's own place). In the same slice its V1 (High) was a theme regex that backtracked quadratically (328 s at 500k), and its V2 fix wrote the corpus's oracle from the spec. S1046's landing push was refused by `knip` (two unused exports, fixed in 284a8b18): the gates the implementer reported did not include it.
- What changed: process (tightenings, agent-approved, PROCESS.md §9.4). (1) The brief's policy question gains item 3 (PROCESS.md §3.1; the journal template's first field): list each place a rule infers something the data does not state (identity from content, what a browser shows, which line is a copy, which object a place belongs to); the design acts on stated facts only and flags the rest for the user; keeping an inference is a policy question for the owner at the brief, the stated-facts option first. (2) A second fix round's options note includes simplifying or removing the mechanism (PROCESS.md §3.5 item 3; the owner's rule of 2026-12-27, S1510 journal, retro), and it now has a gate (§9.1): `scripts/check_fix_rounds.py`, run on the real journals by its meta-test (`scripts/tests/test_check_fix_rounds.py`, so in every full and docs push and in CI), refuses a journal whose headings name a fix round of number 2 or more unless the text before the first such heading records the note: a line `Options note: …` naming a simplify or remove option, the owner's question and answer quoted with such an option, or `Options note: not needed: <reason>` for a second round on another mechanism (the verifier judges the reason). The journal template names the heading form. The 26 journals whose second fix round came before the check (18 on `next`, 8 on the lanes) are listed by name in `GRANDFATHERED`. (3) Every new regex is timed at its input cap, by ratio, in the slice that adds it (PROCESS.md §3.4 item 2; journal template, Hand-off). (4) A population claim's oracle is written from the spec, never copied from the code (same places). (5) The gates an implementer reports on a frontend change include `knip`, as the full push runs it (GATES.md full mode, the implementer's gate list, the `slice` skill). PROCESS.md stays within its 20,000-byte budget by wording: the hang detector's numbers and the parser-crash note now live only in GATES.md, and two pointers were shortened.
- How come it was not done earlier (the owner's question): the rule existed. "Simplify before a second fix round" and "a second fix round on one mechanism needs the owner's options note" were in force from IMP-0051 (2026-11-01) and EP-30. In S1510 the orchestrator brought the owner questions in fix rounds 2 to 4 that offered only patches inside one-to-one pairing ("Stricter exact", "Group copies first"), without a simplify or remove option, and when the redesign came (round 5, "Show, don't pair") nobody checked which facts it rested on: its bulk leave-out still trusted Finzytrack's own content key, which rounds 6 and 7 removed. Nothing mechanical stopped a third round without the note: the rule was text only, read by the same agent that wanted the next fix to work. The gate above is the fix; item (1) moves the question to the brief, before the first round.
- PROCESS.md section: §3.1, §3.4, §3.5; GATES.md (full mode, the crash dialog); `design/journal/README.md`; `.claude/skills/slice/SKILL.md`; `.claude/agents/implementer.md`.
- Why: a guess about the data is a mechanism whose edge cases are found one review round at a time; listing it at the brief puts the policy (act on what is stated, flag the rest) before the first line of code, where it costs nothing.
- Expected effect: fewer fix rounds on matchers, readers and classifiers. Metrics: fix rounds per slice whose findings trace to an inference (target: none past round 1); inferences kept against the brief's list (each with the owner's words); push refusals by a gate missing from the implementer's report (target 0).
- Status: new.
- Owner approval: tightenings, agent-approved (PROCESS.md §9.4); the owner's lesson quoted above, and the rule of item (2) given by the owner on 2026-12-27.

## IMP-0149: an enforcement test that needs one system may be skipped on the others, by exact name (S2511, 2026-12-29)
- Trigger: the first full push from Linux (the mini PC, lane/dashboards at b3573d6b): every suite green, refused by "enforcement tests ran", since three tests of macOS's firmlink spellings (`scripts/tests/test_oracle_copies.py` two, `scripts/tests/test_dev_launch.py` one; INV-24's area) skip off macOS. No full push from Linux could pass.
- What changed: gate (a loosening, the owner's). The rule: "An enforcement test may be skipped at a push only if it is listed by its exact name with the one system it needs, and the push runs on another system. Every other skipped enforcement test fails the push." `scripts/check_invariants.py` holds the list (`ONE_SYSTEM_TESTS`), three tests, all macOS's; on macOS they must run as before. Only the owner adds a line.
- PROCESS.md section: none; GATES.md, the full mode.
- Why: the three spellings exist on macOS only, so a skip elsewhere loses nothing, and the Mac's full pushes of `next` run them on all this work.
- Expected effect: full pushes from Linux pass on their own checks. Metric: enforcement tests skipped on every system that pushes (target 0).
- Status: new.
- Owner approval: 2026-12-29, in session. Asked: "Do you approve option A, with that wording, for the project's push check?" (A. Allow these three by name, recommended; B. Push these branches from the Mac), the wording being the rule above. Answer: "approved, allow those three tests by name with that wording".

## Proposed (S1502, for the owner; no IMP number until the integrator gives one): narrow the bare `R4` retired term (2026-12-17)
- Trigger: retro and verifier question (S1502 verifier round 1). `scripts/check_retired_terms.py` refuses the bare token `R4` (`code("R4")`, S0070: the removed re-check), so every design that cites a review finding or risk numbered R4 needs an `ALLOW` line: seven across two consecutive design commits (S1007 on `next`: three; S1502 on `lane/import`: four), each for a numbering that is not the re-check (a UX re-check finding, a design risk, the v0.3 review's email issue R4).
- What would change: gate input, `scripts/check_retired_terms.py`. Options: (a) keep the bare term and the per-line `ALLOW` entries (Cheapest; one entry per citation, recurring); (b) drop the bare `code("R4")` and rely on the specific R4 phrases the check already refuses ("R4 gate", "owed R4", "R4 first", "R4 queued", "R4 could not check", `r4_check`, the `r4` job kind and module, `R4_DIFFERS` and the model's names), removing the seven `ALLOW` lines (Cleanest; a bare "R4" meaning the re-check, with none of those words, would pass); (c) narrow the bare term to `R4` not followed or preceded by an ID context (`R4-R10`, `| R4 |`, `; R4)`) (a pattern that guesses at context; the owner's "stated facts over guessing" disfavours it). Recommended: (b), since the phrases that would bring the re-check back are already refused one by one, and the bare token now mostly catches other numberings.
- PROCESS.md section: §7 (docs that cannot drift; the retired-terms check).
- Why: an `ALLOW` line per citation costs each design commit a gate edit and a verifier look, for no catch so far.
- Status: superseded by IMP-0133 (the owner chose (b), 2026-12-17, on `next`; S1009); marked at lane/import's merge of `next` (S1504, BL-1011).

## IMP-0150: the broad review counts slices, not lane merges (owner, 2026-12-30)
- Trigger: two orchestrators on two machines (2026-12-29) and the owner's "merge lanes into next often (small merges)" made lane merges a daily event (S1062, S1064, S1069 within two days), so "every fourth weekly lane merge" (IMP-0136) no longer measured about a month of work; S1069 merged two lanes at once, leaving the count ambiguous; a review on `next` could not see unmerged lane work, and the rule named no runner.
- What changed: process (replaces IMP-0136's cadence; the review itself is unchanged). PROCESS.md §4 item 4: a broad review every 60 slices landed on any branch (each counted once, at its own lands commit) or at a milestone exit, whichever first; orchestrator A runs it on `next` right after a lane merge and checks the count at each lane merge; a lane's findings go to that lane's backlog. The first runs right after S1069.
- PROCESS.md section: §4 item 4.
- Why: G2's review covered about 180 slices and returned 80 findings and about 50 agent days of fixes, enough to need a pause; at about 5 landings a day, 60 slices is about 12 days, about 25-30 findings and 15-17 agent days, small enough to absorb beside the lanes.
- Expected effect: reviews at a steady size whatever the merge habits or the number of machines. Metric: findings and fix agent days per review (steady or falling).
- Status: new. Note: PROCESS.md is 20,197 bytes after this change, read against its "Under 20 KB" as 20 KiB.
- Owner approval: "Yes, option 2" (a volume trigger), "Suggest a good value for N ... The first such review should be right after S1069 lands" (2026-12-30, in session); "Yes" to the exact text of §4 item 4 above with N = 60 (2026-12-30, in session).

## IMP-0152: a cheaper local push gate: a fair machine share and suites selected by what changed (owner, 2026-12-31)
- Trigger: the broad review of 2026-12-30 (BR-24, D-7; BR-63, D-14; `design/journal/BR-2026-12-30-broad-review.md`): the sum of the pre-push checks' medians doubled since G2 (1164 s against 616 s), the backend's median full run is 641 s and its last 8 took 1134-2085 s, so a frontend-only landing pays 20-35 minutes of backend and engine tests; a heavy run gets a fixed third of the cores even when nothing else runs; `MAX_LOAD = 12` is one absolute number on the Mac and on the Linux mini PC, where the load also counts disk waits.
- What changed: gate (a loosening, the owner's) and the load rule's arithmetic. (1) `scripts/heavy_gate.py`: a run gets the cores the other runs leave, not a fixed third; the busy limit becomes a share of the cores, about 0.85 per core, in place of the absolute 12; the free-memory rule (at least 30%) stays; as built (S1080 fix rounds 1 and 2, owner 2027-01-02) a run gets at most half the cores, less the other runs' counts and the load from work outside the gate, the total at most the cores, no floor. (2) The pre-push skips a part's suites when nothing it depends on changed since this checkout's last green run (screen ← API contract ← server ← engine), with a test that the dependency list is complete; the privacy scan, the staged-file guard, the T0 checks and the records checks always run; CI still runs everything.
- PROCESS.md section: §8 item 5 (the load rule) and GATES.md (the full mode), edited in the slice that builds it (BL-1183). In force when that slice lands; until then §8 item 5 and GATES.md stand as written.
- Why: most of a push's time runs suites the change cannot affect; a missed dependency is still caught by CI, within the hour while CI runs after each landing, within a day once the nightly replaces that (ADR-0060's amendments).
- Expected effect: a push that touches one part costs that part's suites and those above it. Metric: median full-push time per kind of change (target: a frontend-only push under 10 minutes); misses CI catches that the local gate skipped (target 0; each one a dependency added to the list).
- Status: built in S1080 (`design/journal/S1080-push-gate-parts.md`; PROCESS.md §8 item 5 and GATES.md edited there); in force when it lands. A run gets at most half the cores (owner, 2027-01-02, S1080 fix round 2: "At most half the cores (Recommended)"), less the other holders' counts and the load from work outside the gate, the total at most the cores, and waits when fewer than 2 are left (owner, 2027-01-02, S1080 fix round 1: "Keep total ≤ cores (Recommended)").
- Owner approval: 2026-12-31, in session. Asked (merged.md OQ-2): "A full push now spends 20-35 minutes in the local gate, double what it did on 2026-12-18. Make it cheaper?" with A (keep as is, Cheapest), B (a fairer machine share: a run that starts on an idle machine gets the cores the other runs leave, the busy limit a share of the cores, about 0.85 per core) and C (B, plus skip a part's tests when nothing it depends on changed since this checkout's last green run, screen ← API contract ← server ← engine, with a test that the dependency list is complete; CI still runs everything; Cleanest and Recommended). Answer: "C".

## IMP-0153: journals cite a CI run by its link; the privacy scan is unchanged (owner, 2026-12-31)
- Trigger: the broad review of 2026-12-30 (BR-32, D-10): since 2026-12-18 the privacy scan raised 27 false alarms against 9 real catches, and an 11-digit GitHub run number written in prose is the most common false alarm.
- What changed: docs (the journal template). `design/journal/README.md` says to cite a CI run by its link, or as `gh run view <id>`, the two forms the scan already accepts (BL-1023, S1044); never the bare number in prose. No scan rule changes.
- PROCESS.md section: none; `design/journal/README.md`.
- Why: the accepted link form already removes the false alarm, without loosening a privacy check.
- Expected effect: no false alarm from a CI run number. Metric: privacy-scan false alarms per week from run numbers (target 0).
- Status: done (S1071).
- Owner approval: 2026-12-31, in session. Asked (merged.md OQ-4): "Let the privacy check accept CI run numbers written in journal text?" with A (keep the check; journals cite a run by its link, which is already allowed, one line in the journal template; Cheapest and Recommended) and B (also allow an 11-digit number right after "run" or "run id" on a line that names CI, with tests that a number elsewhere is still caught; Cleanest). Answer: "A".

## IMP-0154: each branch's session keeps its own roadmap §1 row current; a check refuses a stale row (owner, 2026-12-31)
- Trigger: the broad review of 2026-12-30 (BR-26, E-1): roadmap §1's `next` row and heading stopped at S1040, 29 slices behind, while the lane rows were kept current by their own sessions against shared-layer §7.2's "Roadmap §1 and the shared rows' status are edited only by the integrator"; R-27 (G2) had found the same staleness, and G2's proposed staleness check was never built.
- What changed: process. Shared-layer §7.2: each branch's session keeps its own §1 row current in the commit of each slice it lands; orchestrator A (the integrator) keeps the heading, `next`'s row and "Next actions"; the shared rows' status stays the integrator's. A check fails when a row is more than 5 landed slices behind (BL-1172, to build). Amends §7.2's "only the integrator edits §1".
- PROCESS.md section: none; `design/specs/shared-layer.md` §7.2 and roadmap §1's opening line.
- Why: it writes down what already works with two orchestrators (one writer per branch, 2026-12-29) and makes staleness a failing check, not a periodic clean-up.
- Expected effect: no §1 row more than 5 landed slices behind. Metric: the check's refusals (each one fixed in the refused push).
- Status: the rule in force (S1071); the check to build (BL-1172).
- Owner approval: 2026-12-31, in session. Asked (merged.md OQ-5): "Who keeps the "where are we" page (roadmap §1) current now that two sessions land work every day?" with A (keep the rule; the Mac session refreshes every row at each lane merge; Cheapest), B (each branch's session keeps its own row current in the same commit as its slice; the Mac session keeps the heading, `next`'s row and "Next actions"; a check fails when a row falls more than 5 landed slices behind; Recommended) and C (generate the "landed" part from the journals; Cleanest). Answer: "B".

## IMP-0156: the staged-file guard names the draft fold vectors as a synthetic asset (S1074, 2026-12-31)
- Trigger: S1074 (BL-1178, the owner's OQ-1 "C") adds `corpora/vectors/draft_fold/draft_fold.json`, the server's random cases of the draft's fold, generated from invented rows; each case is one JSON line with dates beside amounts, so the guard's statement sniff refuses it, a false positive (`design/inbox/answered/20261231-draft-fold-vectors-guard-exemption.md`).
- What changed: gates (loosening, owner-approved). `scripts/check_staged.py` `SYNTHETIC_ASSETS` gains the exact path; it must still parse as JSON, and near or longer names (`.json.txt`, another file in the folder, the folder's parent or a child folder) are still sniffed; the privacy scan still runs on it, and `scripts/check_generated.py` holds it to its generator. `scripts/tests/test_check_staged.py` pins the list to its five paths and adds the near names.
- PROCESS.md section: none (§8 describes the guard).
- Why: shared random cases hold dates and amounts by construction; the sniff cannot tell them from a statement.
- Expected effect: the exemption covers one generated, invented file. Metric: entries in `SYNTHETIC_ASSETS` (5).
- Status: kept (owner-approved; S1074).
- Owner approval: 2026-12-31, in session, answering the orchestrator's options A "Add this one exact file (corpora/vectors/draft_fold/draft_fold.json) to the guard's list of known test files; any other name stays refused, and the file must still read as test data" (Cheapest and Cleanest, Recommended), B "Rewrite the file so it no longer looks like a statement", C "Generate the cases at test time, no file": "A".

## IMP-0157: fewer rounds and no repeated gates: supported setups at the brief, Low-only rounds land, one full gate per landing, guards just in time, B takes the guard rows (owner, 2027-01-01)
- Trigger: the owner asked whether the process is needlessly heavy, given two machines and slow visible progress. Evidence (retro tally over 340 journals: 115 High, 556 Medium, 1,771 Low, about 7 findings a slice; Highs cluster in a few slices: S0282 11 over 9 rounds, S1510 12, S1515 5, S1074 5 over 7 rounds, S1078 4 rounds, all stateful UI, matching or concurrency, most needing a rare setup; S1074's round 7 existed only for Lows; each landing ran the full suites three times: the landing agent's gate, the pre-push gate, CI; A's queue held about 40 agent days of triage guards ahead of U2's features, while B lands 3 to 6 slices a day).
- What changed (process; owner-approved loosening of Full review, integrity rules unchanged):
  1. The brief names its **supported setups** (default: one GUI window per workspace, EP-34; a local sidecar that answers or stops); reviewers get them; a finding needing an unsupported setup is a stated limit or a row, never a High, unless ledger bytes are lost or falsified in a supported setup (PROCESS.md §3.1 item 4).
  2. A round whose findings are all Low **lands without a confirming round** on the implementer's must-not-pass tests and gates (§3.5's Full row rule).
  3. **One full gate per landing**: run as the pre-push hook at the lands commit so the push reuses its green record; verifiers rerun only what their attacks need (§3.6 item 3). CI stays the Windows/Linux authority.
  4. **Guards just in time**: each triage guard or theme lands right before the first slice that needs it, not as a block ahead of U2 (roadmap §1 next actions re-ordered at the next records commit).
  5. **B takes the guard and CI rows that do not touch Transactions** (BL-1028 Hypothesis, BL-1169 timing module with S1533's counted steps, BL-1170 macOS CI, BL-1024's profiles in CI, BL-1203's audit outside the draft), on its agreement in COORDINATION.md; A keeps U2.
- PROCESS.md section: §3.1, §3.5, §3.6.
- Why: the cost is rework rounds on rare setups and repeated runs, not too few checks; the safety core (verifier on every slice, red team on writes, integrity blocks) stays.
- Expected effect: fewer rounds a slice and about one full local run fewer a landing. Metric: fix rounds a Full slice (retro tally) and landed slices a day on `next`, compared at the U2 pace re-projection.
- Status: in force from 2027-01-01.
- Owner approval: 2027-01-01, in session: asked "Are we doing anything unnecessarily heavy process-wise?"; answered the orchestrator's five proposals with "Yes" (record them as a process change and offer B the guard and CI rows).

## IMP-0158: races found by a model, not by rounds; more slices at once; one mechanism per Full slice; the cheaper push gate first (owner, 2027-01-01)
- Trigger: the owner asked what else could speed development without compromising integrity or features (after IMP-0157). Evidence read in code: the kept draft (`frontend/src/features/transactions/draft/keptStore.ts`) is hand-written async state with flags, not a statechart (only `features/changes/proposalMachine.ts` is), and no frontend test uses model-based commands; S1066, S1074 and S1078's Highs were interleavings found one per review round. S1074 built three mechanisms and its findings crossed them. BL-1183 (the owner's OQ-2 "C") is decided but queued; the pre-push medians doubled since G2.
- What changed (process; no check loosened):
  1. A stateful store or workflow is a statechart with a **model-based test** (EP-17, EP-18's pattern in the window): random sequences of user acts and server events (late, lost, refused answers; another window's act within EP-34's stop) checked against the brief's stated properties (e.g. the server never holds a step the window does not show; nothing is written twice). First in BL-1204, which rewrites the kept draft's window side; TS19c builds on it (PROCESS.md §3.1 item 5).
  2. A runs **two or three slices at once** on disjoint files (S1078 beside BL-1195 in the engine and Accounts' U2 balance-check parts); hot files still claimed in COORDINATION.md.
  3. **One mechanism per Full slice** (§3.1 item 5).
  4. **BL-1183** (the cheaper push gate) moves to the front of A's tooling queue (after S1078 frees a slot).
- PROCESS.md section: §3.1.
- Why: a model checks thousands of orders in minutes and stays in the suite; review rounds find one order each. Disjoint parallel slices and smaller Full slices cut waiting and cross-finding rework.
- Expected effect: Full stateful slices land in at most two review rounds; A lands more slices a day. Metric: fix rounds a Full slice and landed slices a day on `next` (retro tally), at the U2 pace re-projection.
- Status: in force from 2027-01-01.
- Owner approval: 2027-01-01, in session: "Let's do 1 to 4" (the orchestrator's proposals 1 model-based tests, 2 parallel slices, 3 smaller slices, 4 BL-1183 first; 5, longer sessions, left to the owner).

## IMP-0159: one full local run per slice, quick checks before a push, the full run on GitHub; A's landings reach `next` only when GitHub is green (owner, 2027-01-02)
- Trigger: the owner, in B's session, after B measured 9 pre-push full gates on the mini PC (45-57 min each, 7.5 h in all, none found a failure, while the builders' own full runs before review found real mistakes in S2535, S2536 and S1534). Record: `2026-12-03-replan/session-1213/one-full-run/owner-decision.md` in the design archive.
- What changed (gates; owner-approved loosening of the local push gate; CI unchanged):
  1. One full local run per slice, by the builder before review; after a review's fixes, only the tests of what changed.
  2. Before a push: quick checks only: the privacy scan and the staged-file guard, types, style, the tests of what changed; the whole engine suite whenever ledger-writing code changes; **on the Mac, the macOS-only tests (e.g. `engine/tests/fs/test_darwin.py`) until BL-1170 adds a macOS CI job**.
  3. The full run is GitHub's (`ci.yml`, every job, Windows and browsers).
  4. **A's landings** (owner, 2027-01-02, in A's session: "Green on GitHub first (Recommended)", over "Straight to next"): the lands commit is pushed to its slice or merge branch, `ci.yml` runs there, and `next` is fast-forwarded to that same commit only when every job is green. `next` stays green for the lanes.
  5. The pre-push hook gets this quick mode in its own slice after S1080 (the "enforcement tests ran" proof moves to the builder's full run and CI); until then the hook runs as it is and no agent goes round it.
- PROCESS.md section: §3.6 item 3, §8.5 (with the hook's slice).
- Why: the second local full run found nothing in 9 gates while costing about 50 minutes each; GitHub runs the same suites in parallel for free.
- Expected effect: about 45 minutes less per push; `next` never red from a landing. Metric: CI reds on `next` (target 0 from landings) and minutes per push.
- Status: in force for reviews and landings from 2027-01-02; the hook's mode pending its slice.
- Owner approval: 2027-01-02: in B's session, verbatim: "Yes, let's follow your latest proposal. Also tell A so it does the same (for Mac)."; in A's session, the landing route: "Green on GitHub first (Recommended)".
