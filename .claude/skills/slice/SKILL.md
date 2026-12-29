---
name: slice
description: Run one Finzytrack slice through the full loop (orient, brief, tests first, implement, independent verify, docs, land, retro) per design/process/PROCESS.md §3.
---

# Slice

Follow `design/process/PROCESS.md` §3; this list is only the checklist.

1. **ID:** the orchestrator gives it in the dispatch, from the branch's ID block (IMP-0129); never pick one. Rows the slice files take the next free number in that block, read from the branch's own backlog. Batching: §3.7.
2. **Orient:** the `orient` skill.
3. **Brief:** `design/journal/<slice-id>.md` from the template in `design/journal/README.md`: the policy question first (§3.1), with every inference a rule makes listed and the stated-facts option first (§3.1 item 3), the kind and weight that pick the review row (§3.5), the bytes a write path protects, the Neighbours of a mechanism, the boards and keyboard flow of a screen (§3.8). A vertical's slice starts only after its design is reviewed and answered, and its brief points into `design/specs/verticals/<file>.md`. Rubric questions: the `escalate` skill; park if blocked.
4. **Tests first:** write them, see them fail on the base commit, record the base SHA (§3.3).
5. **Implement** until the gates are green: `.githooks/pre-commit` on commit; `python3 scripts/run_meta_tests.py`, `python3 scripts/check_invariants.py`, `python3 scripts/check_capabilities.py`, `python3 scripts/check_generated.py`, `ruff check` and `ruff format --check` on changed Python, pyright on every platform when Python changed (`python3 scripts/pyright_platforms.py`), the types and tests of each touched package (on a frontend change also `knip`, GATES.md's full mode), and the frontend's (`pnpm typecheck`, `pnpm test` in `frontend/`) whenever `contracts/` changes (IMP-0053). **Load rule** (§8.5): before any test run, `python3 scripts/heavy_gate.py load --max-wait 540` (Bash timeout 600000; exit 0 go, 75 run it again); heavy runs only as `python3 scripts/heavy_gate.py run -- <command>` (`-n auto`, never a number; long runs in the background). A run started outside the rule is rerun, never reported. Past 30 min of waiting, tell the orchestrator. Before a full suite, check `ps` for stray test workers from runs you stopped (stop a run by its process group). Report gates from the committed HEAD as `<check> green at <sha>` (IMP-0099).
6. **Hand-off section** (§3.4): checks with their must-not-pass tests; loosening mutants (`python3 scripts/mutants.py <plan.toml>`) on checks guarding ledger data, finance, real-data privacy or security; population source and counts.
7. **Verify:** the orchestrator starts the `verifier` with only the commit range, the slice ID and the brief. Fix or record each finding by its class and the review budget (§3.5); options notes per §5. Before a second fix round, record the owner's options note, with its simplify or remove option, in the journal (`Options note: …`; `scripts/check_fix_rounds.py`).
8. **Docs:** regenerate generated files; update the capability row (`design/capabilities.toml`, then `python3 scripts/gen_capabilities.py`); ADRs for decisions; a safety or behaviour note in the user docs on the docs repo's `v0.4` branch (§7.5). A slice that adds terms to `scripts/check_retired_terms.py` runs it with `--source` and fixes or records each hit.
9. **Land:** commit on the branch (`next` or the lane's) with the slice ID; push it (`git push origin <branch>`; the pre-push hook runs the checks; §3.6).
10. **Retro** in the journal, one line in the template's countable forms, plus at most one for the owner's daily batch (§9.2).

## Orchestrator

- **Checkouts:** `next`'s checkout is for landings only; slices run in side checkouts, one writer each. Create a side checkout with `git worktree add --no-track`, never while a push runs its checks (it changes the shared git config, which the push gate checks again at its end), then check its `core.hooksPath`. No writer works in a checkout while it is being pushed: the pushed tree must not change during pre-push.
- **Dispatch:** the slice ID from the branch's block; the brief's policy question answered first; a refused command stops that approach and is reported, never routed around.
- **Gates green** includes `ruff check` and `ruff format --check`, and on a frontend change `knip`; the dispatch names GATES.md's full-mode list, and you ask for each before accepting a report (IMP-0148).
- **Verifier and red teams:** start them yourself (§3.5); append the wall minutes to each Verifier "Round n" line and red-team line, and the owner's touches to the retro (IMP-0143).
- **Owner's rules:** quote the owner's approval of the exact text (words, date) before a rule binds (§5.5). After a full-rigour mutator lands, ask in one line whether to promote it (§10.5).
- **CI:** until the nightly runs, start `ci.yml` on each landing and integration merge; also a full run before each lane merge, milestone exit and release, and after a risky landing (§6.4-6.5). A red run is the next session's first item (§6.6).
- **Lanes:** the weekly lane merge, with the reflection from `scripts/retro_tally.py` (§9.3) and, every fourth one, the broad review (§4.4); merge `next` into a lane at once after a shared test fix, a kernel change it builds on, or a change of the rules (§10.4).
- **Wind-down:** list the session's background processes and loops, stop only those this session started, and record them in the handover (§8.6).
