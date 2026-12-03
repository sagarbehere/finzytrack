# Lane worktrees: the approved guard change rests on a false premise; which route instead?
- Asked: 2026-12-03 by the S0217 implementer
- blocks: S0217
- Rubric item: loosening or tightening a gate (always the owner's); the freeze to 2027-01-14 (PROCESS.md §9, IMP-0107)
- ADRs checked: ADR-0072 decision 7 (parallel lanes; says nothing on how agents reach a worktree), IMP-0085 (the sandbox switched off), BL-0155 (the stricter shell guard, parked until a real escape). None settles it.

## Context (plain language, a concrete example first)
You said "Yes to (b)": the guards would also accept agent writes inside an explicit list of lane worktrees, and the legacy and 0.2 worktrees "must stay protected". Before coding I checked what the guards refuse today, on a temp repository with two worktrees. Three facts change the picture:

1. **Nothing in the guards refuses a write outside the main checkout.** Example: an agent in this session writing `../finzytrack-shared-fe/frontend/x.ts` (Write tool) or running `echo x > ../any-worktree/a.py` passes every guard today. The confinement was Claude Code's OS sandbox, which you switched off on 2026-11-29 (IMP-0085). So an allow-list in the guards would allow nothing new. `shared-layer.md` §7.3 says the opposite ("writes outside the lane's checkout are refused"); that sentence is false and will be fixed whatever you choose.
2. **The 0.2 release worktree is not protected today.** Only the legacy worktree and the live data folder are refused by name. A write into `~/experiments/finzytrack-0.2` passes the guards.
3. **A committed list of absolute paths cannot work:** the privacy scan refuses home paths in the repo, and an uncommitted edit to a tracked file blocks every push (the push gate wants a clean tree).

What already holds inside a lane worktree (checked): `git clean -x`, `--no-verify`, changing `core.hooksPath`, force pushes, writes to `corpora/MANIFEST.tsv`, the legacy worktree and the live data folder are all refused there exactly as here, because the hooks run from this checkout for every agent of this session.

What may still stop a lane agent is Claude Code itself: it asks before an Edit or Write outside the session's folders. Its documented way to add a folder is `/add-dir <path>` in the session, or `permissions.additionalDirectories` in `.claude/settings.json` (agents are already refused edits to that file). I have not tested how this behaves for background agents.

## Options (cheapest first; PROCESS.md §5)
1. **No guard change (docs and tests only).** Lanes run once you add each lane folder to the session (`/add-dir`, or `additionalDirectories` with a `~/` path in `.claude/settings.json`, your edit). I fix §7.3, write the "Parallel lanes" section with your one-time commands, and add meta-tests proving the existing refusals hold inside a temp lane worktree. The 0.2 worktree stays as today: not guarded, like any other folder outside the checkout. Cost: a small docs-and-tests slice, one verifier round.
2. **Option 1, plus protect the 0.2 worktree** like the legacy one: its path joins the guards' "read-only worktree" list, and (optional) `.git/config.worktree` files are refused like `.git/config`, since that is where the per-worktree `core.hooksPath` you will set lives. Both are tightenings, but under your freeze to 2027-01-14 a new check needs your word, since there was no real escape. Cost: option 1 plus a small guard change; a fresh verifier round (it touches a data guard).
3. **Build the confinement §7.3 describes:** the guards refuse every agent write outside the main checkout, the listed lanes, the temp folder and the tool caches (the old sandbox's list, rebuilt in the shell parser). This is a new check under the freeze, in the guard family that needed three rounds in S0054 and S0139, and a parser cannot see every write (PROCESS.md §11), so it is weaker than the sandbox you switched off. Cost: a medium slice with fresh rounds.

## Recommendation
Option 1, or option 2 if you want the 0.2 worktree to have the same protection as the legacy one (your words "must stay protected" suggest you thought it had it). Option 1 adds no mechanism; option 2 adds two names to existing rules (guard family history: S0054 three rounds, S0139 three rounds, both on shell-parsing shapes, not on the list of protected folders). Option 3 is not recommended: it rebuilds the sandbox in a weaker form.

## Answer (owner, verbatim, with date)
Owner, 2026-12-03, in session (relayed by the orchestrator), to the options above: "option 2". So: no allow-list of lane worktrees; the release/0.2.x worktree is protected like the legacy one, and agent writes to a worktree's `config.worktree` are refused like `.git/config`. The guard change is S0217's, which resumes with it. `design/specs/shared-layer.md` §1.7 and §7.3 were corrected in S0218, with the owner's one-time setup as he ran it on 2026-12-03 (`git -C ~/experiments/finzytrack worktree add ../finzytrack-shared-fe -b lane/shared-fe next`, then `git -C <wt> config --worktree core.hooksPath .githooks` for the new worktree and the main checkout).
