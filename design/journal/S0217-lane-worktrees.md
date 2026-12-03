# S0217: agents write in lane worktrees (parked)

## Brief
Written at base e977a940 before any edit (PROCESS.md §3 step 2), after `orient` on worktrees, lanes, the guards, `core.hooksPath` and `corpora/MANIFEST.tsv`.

- **Goal (as given):** agents started from the main session may write inside an explicit, owner-edited list of lane worktrees, so two or three tracks run in parallel (ADR-0072 decision 7; `design/specs/shared-layer.md` §7.2-§7.3). The owner's approval, 2026-12-03, in session: "Yes to (b)", on this option: "the guards also accept writes inside an explicit list of lane worktrees. The list lives in a file only you can edit; the guards refuse agent writes to it [...] It has to be an explicit list, not 'any worktree of this repo': your legacy worktree and the 0.2 release worktree are also worktrees of this repo and must stay protected."
- **Vertical design:** none (shared layer, process tooling).
- **Implements:** ADR-0072 decision 7; shared-layer §7.3.
- **Capabilities:** none (process tooling).
- **Invariants touched:** INV-24 (the guards of the live data folder and the legacy worktree), INV-23 (no home paths in the repo).
- **Kind:** tooling, gates. **Review row:** Light, "Tooling, gates, measurement"; it touches a guard of real data (INV-24), so a fix to it gets a fresh round.
- **Risk class / lane:** Medium / light.
- **The bytes it protects:** the owner's live data folder, the legacy worktree and the release/0.2.x worktree (from agent writes).
- **Mechanism questions (IMP-0065):**
  - *Which real setup needs this, and can a policy forbid the rest?* The owner's machine with two or three sibling lane worktrees of this repository, driven from the main session. Policy already forbids the rest: lanes are plain `git worktree add` folders beside the main checkout, never `isolation: "worktree"`.
  - *Has this mechanism or its family needed two or more fix rounds before?* Yes: the guard family (S0054 three rounds, S0139 three rounds, both on write-path shapes; S0105 part B). This is one reason to prefer the option that adds no guard code (inbox note).
- **Neighbours (IMP-0100):** guard hooks (`guards.py`, `guard_paths.py`, `guard_bash.py`: they run from the main checkout's `.claude/` for every agent of the main session, whatever folder it works in); the Stop and SessionStart hooks (they read `core.hooksPath` of the main checkout only); the pre-push hook and `check_push.py` (a lane pushes its own HEAD from inside its worktree); the legacy worktree; the release/0.2.x worktree; the live data folder; Claude Code's permission layer (`.claude/settings.json`, deny rules and its working folders).
- **Acceptance tests (planned, held by the open question):** meta-tests in `scripts/tests/test_guards.py` over temp repositories and worktrees: the refusals of `git clean -x`, `--no-verify`, `core.hooksPath`, force push, `corpora/MANIFEST.tsv`, the legacy worktree and the live data folder hold inside a lane worktree (`cd <lane>` then the act); the rest depends on the option chosen.
- **Expected doc impact:** `shared-layer.md` §7.3 (its confinement sentence is false, below), PROCESS.md §8/§11, a "Parallel lanes" section with the owner's commands, a CLAUDE.md pointer, an IMP entry.
- **Open questions:** `design/inbox/answered/20261203-lane-worktrees-premise.md` (blocked S0217). **Parked before any code.** Answered 2026-12-03 (owner, in session): "option 2" (recorded in S0218): S0217 resumes with option 2's guard change.

## Decisions
- **The slice stops before any code: the approved design rests on two false premises** (agent, 2026-12-03). Evidence, a spike over a temp repository with two `git worktree add` folders, calling `guards.path_problem` and `guards.bash_problem` as the hooks do (script kept in the session scratchpad, not committed):
  1. *The guards do not confine agent writes to the checkout.* A Write-tool write and a Bash `echo x > <wt>/a.py` into an unlisted sibling worktree are allowed today. `guards.py` uses `REPO` only for the legacy folder's default place and the generated-file rule; it has no "outside the checkout" refusal. The confinement was Claude Code's OS sandbox, switched off on 2026-11-29 (IMP-0085); PROCESS.md §11 already says "a shell command built to write outside the checkout is stopped by none of them". So `shared-layer.md` §7.3's "the guard hooks resolve `REPO` from their own file, so writes outside the lane's checkout are refused" is a false statement of fact, and an allow-list in the guards would allow nothing that is refused now.
  2. *The release/0.2.x worktree is not protected today.* A Write-tool write and `cd <its path> && rm -rf src` both pass the guards (paths checked only, nothing written); it is in neither `legacy_roots()`, the deny rules nor the inert sandbox list.
  3. *A committed list of absolute paths cannot work here:* the privacy scan refuses home paths (`privacy_scan.py`, `home-path`), and an uncommitted edit to a tracked list leaves the tree dirty, so `check_push.py` refuses every push.
  What does hold inside a lane today, by the same spike: `git clean -fdx`, `git commit --no-verify`, `git -C <lane> config --worktree core.hooksPath ...` and a write to `<lane>/corpora/MANIFEST.tsv` are refused. Also seen: a Write-tool or redirect write to `.git/config.worktree` or `.git/worktrees/<name>/config.worktree` is not refused, though that file is where §7.3's per-worktree `core.hooksPath` lives (the rule refuses `.git/config` by its exact name). Under the gates' self-defence freeze (PROCESS.md §9) this is a stated limit unless the owner asks for the tightening; it is option 2's last part in the inbox note.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Not reached: parked before code.

## Verifier
- Not started.

## Retro
- Parked at the brief after a 20-minute check of the premise; no code. Cheaper gate: the options note's mechanism ("the guards also accept writes inside...") is checked against `guards.py` before it reaches the owner (the "verify options before asking" rule already covers it).
