# Finzytrack v0.4 (branch `next`)

Pointers, not a design: project knowledge lives in `design/` (INV-19 keeps it from drifting).

- **Start:** `design/README.md`, then `design/process/PROCESS.md`. Rules: `design/INVARIANTS.md`; principles: `design/ENGINEERING.md`; system: `design/ARCHITECTURE.md`; "where are we?": `design/specs/roadmap.md`; "did we do X?": `design/capabilities.md`; "why?": `design/decisions/`.
- **Work** in slices with the `slice` skill; begin every request with the `orient` skill. Owner questions go to `design/inbox/` via the `escalate` skill (rubric: `design/process/escalation-rubric.md`).
- **Agents:** `.claude/agents/implementer.md`, `.claude/agents/verifier.md`.
- **Two orchestrators** (owner, 2026-12-29): one session per machine, one writer per branch. Before starting any slice, merge or shared-file change, read the design archive's `COORDINATION.md` ("In flight" and the newest Log entries), add your row with the hot files you will touch, and message the other side when one overlaps; never duplicate or conflict with the other side's work.
- **Hooks:** install once per clone with `git config core.hooksPath .githooks`. Never skip them.
- **Scripts** live in three places, by reach: `backend/scripts/` (backend-internal, cwd = `backend/`), `frontend/scripts/` (frontend build tooling, `.mjs`), `scripts/` (repo-wide, run from the root).
- **Never:** touch the owner's live data folder; stop, start or call the owner's running app (if it is in your way, ask the owner to stop it; ADR-0065); write into the legacy worktree or the release/0.2.x worktree (`finzytrack-0.2`; its maintenance runs only in a session the owner opens there); run `git clean -x/-X`; commit real data, secrets or home paths (INV-23, INV-24); force-push, delete remote branches or push `main` (agents push `next` or the lane's branch after each landed slice without asking; the guard hook and `.githooks/pre-push` still check every push).
- **Owner-reported bugs:** present the diagnosis and get agreement before editing (PROCESS.md §5).
