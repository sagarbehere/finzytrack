# ADR-0060: GitHub CI runs manually, before each release; the local hooks are the per-push gates

This record moves the per-push and nightly gates off GitHub Actions: the workflows stay in the repo and run when started by hand, before each release.

- **Status:** Accepted. **Amended 2026-11-21 (below): a push that does not land a slice runs a lighter pre-push gate. Amended 2026-12-06: CI after each landing. Amended 2026-12-18: CI runs nightly on a schedule.**
- **Date:** 2026-10-25
- **Deciders:** owner: "I think we should do a manual GitHub CI run prior to each release." (2026-10-25, in session, after "I don't think we need to run any CI jobs on GitHub at this time. What possible advantage would it give over everything that we are already doing?")
- **Area:** process, CI
- **Amends:** ADR-0045 ("CI runs deterministic gates" now means: when started by hand), ADR-0007 ("a packaged-build matrix runs nightly"), PROCESS.md §6 (T1 per push and T2 nightly on GitHub). ADR-0046's G1 criterion "14 green nightly runs in a row" (now: a green manual run at each milestone exit and at G1).

## Context

On a single-owner repo where only agents push, the T1 jobs on GitHub mostly repeat the T0 pre-push hook, which already runs the check-script meta-tests, privacy scan, invariant, capability and generated checks, the backend gates, rustfmt, clippy and Rust tests, vue-tsc, vitest and knip. What GitHub adds is a clean checkout, Windows and Linux runners (the packaged builds; two Windows-only bugs were found that way in S0012), and slow jobs (Playwright in two engines, the full crates.io check, packaged builds). The agent recommended keeping T1 and running the packaged builds nightly; the owner chose a manual run before each release.

## Decision

(owner, 2026-10-25, quoted above)
- **No GitHub workflow runs on push or on a schedule.** `ci.yml`, `packaged.yml` and `nightly.yml` keep their jobs and are started by hand (`workflow_dispatch`, or `workflow_call` from a dispatcher).
- **A full manual run** (`ci.yml` and `nightly.yml`, which includes the three-OS packaged build with `--smoke-test`) **must be green at each milestone exit and before each release**; it replaces G1's "14 green nightly runs" (owner, 2026-10-25: "I'm going with Option 2. Manual  full runs at each milestone exit. Rationale: I'm getting a bit overwhelmed by how much the process is adding to the development. Maybe it is all needed, or maybe we have overextended the process so it's eating development? I've seen round after round of reviews.. so I'm taking the decision to not add more process just yet. We can revisit how we do GitHub CI runs later." (2026-10-25, in session)). It may also be started at any time, for example after a packaging change.
- **The T0 pre-push hook is the per-push gate**, as it already runs on every push. Two checks that only ran in CI move into it where they fit the budget: the Cargo publish dates of entries new since the remote branch are verified against crates.io (network only when the lock gained entries). Playwright stays in the manual run (agent).
- Because GitHub offers "Run workflow" only for workflow files on the default branch, the manual start goes through a small dispatcher file on `main` that calls `next`'s workflows; only the owner pushes `main` (ADR-0045). Its text is in the inbox item.

## Alternatives considered and rejected

- **Keep T1 per push and run the packaged builds nightly** (the agent's recommendation). Rejected by the owner: the per-push jobs mostly repeat the local hooks.
- **Remove the workflows.** Rejected: the release run needs them, and the Windows and Linux packages cannot be built on the owner's Mac.

## Consequences

- Windows and Linux regressions are found at the next manual run instead of within a day; a packaging slice should ask for a manual run before it is called done.
- `scripts/check_cargo_age.py`'s CI mode ("since the last green CI run") is replaced by the pre-push mode (since the remote branch); the full re-read runs in the manual `nightly.yml`.
- The hooks must stay installed (`git config core.hooksPath .githooks`); a clone without them has no gate at all until the release run.

## Amendment (2026-11-21): a lighter pre-push gate for a push that does not land a slice

Owner, 2026-11-21, in session: "I'm accepting the inbox note as written" (`design/inbox/answered/20261121-pace-and-scope.md`, change C; BL-0308, S0141).
- Decision 3 ("the T0 pre-push hook is the per-push gate") now reads: the pre-push hook is the per-push gate, in two modes. A push whose HEAD commit has exactly the trailer `Gate: mid-slice` runs the checks that protect what leaves the machine: the push gate, the staged-file guard and the privacy scans (INV-23, INV-24, on every push without exception), invariants, the workflow parse and the checks that read only the pushed range (deferrals, the Cargo dates of new entries). Every other push runs the whole gate, the landing push of a slice included.
- Why: a slice pushes three or four times only so that a manual run can see its commit, and the whole gate takes 10 to 15 minutes. The checks a mid-slice push skips read the whole tree, so the next full push runs them on a tree that holds the skipped commit; finding a failure is delayed, not escaped.
- Rejected: an environment variable (it is not per push, and the sandbox runs only a bare `git push origin next`), a rule from the branch state (its default would be the lighter gate), `git push -o` (the pre-push hook does not receive push options). Details: journal S0141.

## Amendment (2026-12-06): T1 runs after each landing

The first consequence above came true: no slice from S0228 to S0246 ran on Windows or Linux, and the run of 2026-12-06 on c8515a00 found 314 Windows failures a week after their causes (journal S0247). Owner, 2026-12-06: "Why can't you run it yourself? I've removed the sandbox so in theory you should be able to do it?"
- The first decision ("No GitHub workflow runs on push or on a schedule") now adds: the orchestrator starts `ci.yml` by hand on the full SHA of each landed slice and of each integration merge; a red job is fixed before the next landing; only a test that fails only on Linux or Windows, is not cheap to fix and is not a safety test may instead be marked `fixme` with a backlog row due the next milestone (ADR-0061 decision 4(b), as amended 2026-11-14), and INV-tagged, integrity-core, data-safety and write-path tests are never deferred or quarantined (PROCESS.md §9, ADR-0061) (PROCESS.md §3 step 7; IMP-0111). The workflows still never start on a push; implementers never start a run.
- Owner, 2026-12-06, in session, answering "Accept it?" on this wording: "Accept as written (Recommended)".

## Amendment (2026-12-18): CI runs nightly on a schedule

The broad review of 2026-12-18 (`design/journal/G2-broad-review.md`, D-2, D-17): a run after every landing cost 29-45 minutes each at 24-78 landings a week, 11 of the last 29 runs were red, every opened red a harness or portability problem and none a product defect, while the deep write-path profiles that say "for T2" were set by no workflow and had not run since 2026-11-28. The owner chose the process rewrite's option C, which includes nightly CI ("I want C. ...", 2026-12-18, in session), the nightly mutation run (OQ-5 C: "Yes to all", 2026-12-18, in session) and the schedule on `main` (Q4 A: "Yes, I approve the process rewrite answers from your previous message.", 2026-12-18, in session); IMP-0137.
- Decision 1 ("No GitHub workflow runs on push or on a schedule") now reads: **no workflow runs on a push; `ci.yml` and `nightly.yml` run nightly**, from a `schedule:` trigger in `main`'s dispatcher (`run-next-ci.yaml`, which only the owner pushes, ADR-0045), on `next` and on each lane branch whose head has no green nightly yet. `nightly.yml` gains the `write-path-deep` job (the deep write-path profiles, Linux and macOS, Windows for the engine) and a `mutation` job (mutmut over the engine's write path and the backend's finance domain); the frontend's mutation run and ADR-0043's mutation-score floor come with the release hardening.
- The amendment of 2026-12-06 (a run on each landed slice and each integration merge) is replaced by: the orchestrator also starts a full run before each lane merge, at each milestone exit, before a release, and at once after a landing that changes a workflow, packaging, the shell or sidecar build, a lockfile or OS-specific code, or fixes a CI red. A red run is the next session's first item on its branch and is fixed before any other landing there; ADR-0061 decision 4(b)'s `fixme` exception and the never-deferred INV-tagged, integrity-core, data-safety and write-path tests are unchanged. No lane merge or milestone exit on red. Implementers never start a run.
- Decision 2 (the full manual run at each milestone exit and before each release) stands.
- **In force when the nightly first runs** (BL-1024 builds the jobs; the owner then pushes the schedule to `main`). Until then the amendment of 2026-12-06 holds.
- Cost accepted: a Windows or Linux break is found up to a day after its landing, not within the hour.
- Rejected: a local launchd job on the owner's Mac (a new background daemon; no run while the Mac sleeps); the orchestrator starting "the nightly" at each day's first session (runs missed on days without a session).

## References

ADR-0007, ADR-0045, ADR-0046, ADR-0056; PROCESS.md §6; journal S0012, S0013.
