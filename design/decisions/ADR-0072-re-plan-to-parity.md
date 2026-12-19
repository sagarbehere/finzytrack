# ADR-0072: Re-plan v0.4.0 to parity, lighter review, parallel verticals

This record resets v0.4.0's scope to parity with v0.3, sets the review weight by kind of change, and allows parallel verticals. The milestone plan is redone on it.

- **Status:** Accepted (owner, 2026-12-03, in session)
- **Date:** 2026-12-03
- **Deciders:** owner; written up by the orchestrator
- **Area:** scope, process, sequencing

## Context

After about 5.5 weeks of near-continuous agent work (882 commits, 213 slices, about 58k lines of product code and about 29k of gate code), 7 of 343 capabilities were built and the owner still had no usable app. The owner, 2026-12-03: "I'm frustrated by how slow the development of v0.4 is... My goal is to get v0.4 to be functionally equivalent to v0.3 asap, without compromising the integrity and without ending with the same issues that the last v0.3 review found... I think something is wrong in our dev process." And: "My overall aim is to speed up development, without leading to substantially similar findings that the last v0.3 review caught i.e. v0.4 needs to be architecturally cleaner and implemented well".

An independent review (session scratchpad `strategy/review.md`, with the owner's correction appended) found these causes:
- scope: 180 of 343 capability rows were redesigns and 69 were new;
- the work was built bottom-up;
- review rounds per slice rose (2.4) and journals doubled;
- robustness was built ahead of need;
- the design itself generated owner questions;
- nothing was in real use.

The owner corrected the review on three points:
- v0.3 already runs on macOS, Windows and Linux, and headless/self-hosted, so these are parity, not scope;
- v0.3 already switches ledgers;
- v0.4's ADRs deliberately change the architecture (import and dashboards in the backend, a general assistant), so v0.3 must not become the template. "Some of the review findings found issues in them. So those can't come over without fixes... since we _are_ doing a re-write, I'd like to be thoughtful about all the screens.. not just blindly copy v0.3." "We need to be careful that eyeing v0.3 too much does not end up in biasing towards it, so we repeat the same flaws."

## Decision

The owner's answers, 2026-12-03, in session. Each option was put as written below, and each answer was "Yes, as written (Recommended)" unless noted.

1. **Parity and scope.** "v0.4.0 = v0.3's capabilities (switching ledgers included) without the review's findings. Anything beyond that (e.g. adopting folders, external ledgers, Locate, a hosted future) is deferred unless it fixes a finding or you ask for it in a vertical's design. The Query screen goes (the assistant replaces it; the SQL engine stays under dashboards and the assistant)."
2. **Platforms and modes.** "v0.4.0 supports what v0.3 does (macOS, Windows, Linux, headless/self-hosted) at v0.3's level plus the fixes the review asked for (e.g. headless security). Extra depth beyond that (more Windows durability modes, drive-type detection, etc.) only if it fixes a finding or a user asks."
3. **Clearing writes.** "your own daily use on your ledger, kept under git (so every write is a reviewable diff and reversible), replaces those counts and the window; the write-safety core and its tests stay unchanged." Answer: "Own use + git (Recommended)".
4. **Screens.** "one design pass per vertical (your 'what didn't work well' list, a mock-up, one UX + finance review and one technical review, your picks), then build with no further mock-up rounds. Small batches inside an approved design get none. Investments gets extra weight."
5. **Review weight.** "full rigour (verifier, red teams, fresh rounds, mutants) only for code that writes ledger bytes, computes money, or is a security surface. Everything else (read-only screens, UI parts, tooling): tests + the automatic structure checks + one verifier round, a fix round only for a High or a false outcome. One architecture read per vertical. No new process rules for 6 weeks (except fixing a real escape)." The structure checks (layering, scoped state, the generated API, the write corpus) stay strict everywhere.
6. **Architecture and reuse.** "v0.4's ADRs define the architecture (import and dashboards in the backend, one general assistant over shared operations, etc.). v0.3 is evidence, not a template. v0.3 code ports only where it already fits that architecture, with its review findings fixed and your known weaknesses (e.g. the UPI categorizer) fixed or tracked; otherwise it is rewritten, the old code a reference for edge cases."
7. **Parallel work.** "after a thin shared layer (opening a ledger, read API, table/form parts, the first write operations, and an operations layer every vertical exposes for the UI, the assistant and MCP), verticals run in 2-3 parallel lanes, each in its own worktree with its own implementer." Answer: "Yes, 2-3 lanes (Recommended)".

Still open, to be settled before the new plan is final:
- the owner's top three daily tasks in v0.3, which order the verticals;
- a design discussion on the AI assistant and an MCP interface for outside agents (Claude Desktop, Hermes), both over one operations layer (ADR-0033).

## Consequences

- **Plan.** The M2-M12 plan (roadmap §1-§4) is redone on this record: a thin shared layer, then parallel vertical lanes. The remaining M2 steps are re-scoped; step 7's slices for adoption, external workspaces and Locate are deferred under decision 1. S0214's work is parked as a patch in the session scratchpad.
- **Records to amend in the re-plan:**
  - capability rows beyond parity are deferred in one batch, citing this ADR; CAP-QUERY-SQL's screen is cut;
  - ADR-0017, ADR-0019, ADR-0063 and ADR-0020, where they go beyond parity;
  - ADR-0071, where it asks for per-batch mock-ups;
  - ADR-0014 and PROCESS.md §10 (clearance) and the release gate (ADR-0043);
  - PROCESS.md §3's review budget;
  - IMP entries for the process changes.
- **Integrity stays:**
  - the write-safety contract and recovery (INV-01, INV-22, INV-32), with their tests;
  - the layering contracts, the generated API, workspace-scoped state, the globals registry and the write corpus with the oracle diff.
- **Not changed:** every invariant, and the data guards (INV-23, INV-24).

## Amendment of 2026-12-03: the owner's daily tasks and pain points (they order the plan)
Owner, 2026-12-03, in session, verbatim:
"My live ledger is backed up regularly. I'll also put it under git. My top daily tasks are: 1) Import transactions and make sure that all accounts in Finzytrack have balances that match those at their respective financial institutions 2) Regularly look at dashboards to understand my spending, earnings etc. for the year, for the months, do drilldown where something catches my interest 3) Occasionally make queries about my data with the AI Assistant. My top pain points currently are 1) While importing transactions from my bank and credit card accounts is fairly easy, especially with email import and natural language entry, it sometimes misses transactions. When I occasionally look at the balances in my bank statement, they don't match Finzytrack's account balances. What follows is a long and painful hunt for which transactions are missing and adding them in, so the balances match 2) Investment accounts like Fidelity, ETrade, and Indian Mutual Funds are just a pain to deal with. Their statements don't follow a standard pattern, info is split across many different statement types, and each type has a different structure depending on which financial institution produced it, and I don't even honestly understand all the transaction types (drips, splits etc.). Consequently, the corresponding financial data in Finzytrack is almost always out of date and I hesitate to update it because it is so painful. It'd be great if I can download a bunch of those statements, throm them at the AI and say, 'Figure out what happened and update my ledger'. At the end of the day, I just want my account balances to match, so I have an accurate view of my net worth.. the nitty-gritty details don't all need to be in Finzytrack, because I can just go to the broker's website to figure them out. Keep in mind though that Finzytrack promises that AI is optional.. so everything that the AI can do, can technically be done manually (with more or less effort.. we need to make judgment calls on how cumbersome it is without AI. So far, everything except importing investment data has been super easy even without AI.. )"
Consequences for the re-plan: the first lane is import and reconciliation (balances that match the institution, and finding what is missing); dashboards with drill-down come second; the assistant's read-only questions come third; investments are designed around matching balances and net worth, with an AI path for messy statements and a manual path that stays usable. AI remains optional (ADR-0021, ADR-0033).

## Amendment of 2026-12-03: dashboards and investments
Owner, 2026-12-03, in session, verbatim: "I already really like the dashboards shipped by v0.3. I think there's some scope for reviewing and improving them, and we should do that, but we are not going to invent dashboards from scratch. Especially the year and month review dashboards are very solid. I don't see them needing many changes. The Financial Overview may need light changes, as would the budget dashboards. The Investment dashboards may need more changes. We should have a deeperd discussion about investments, before we go off and build them. I have more to say on how I think about investments and what I want. (similar to the AI and MCP discussion we have planned)"
Consequences: the dashboards lane ports v0.3's shipped dashboards as recipes on ADR-0029's backend, with a light review (year and month reviews near-unchanged; Financial Overview and budgets light; investment dashboards with the investments design). Investments get an owner design discussion before their design file, like the AI and MCP discussion.

## Amendment of 2026-12-03: git is never required
Owner, 2026-12-03, in session, verbatim: "DO NOT refuse a folder that isn't under git. While using git is a good idea and recommended, that's the user's decision. We are not forcing them to keep their ledgers under git."
Decision 3's git is the owner's own practice for clearing writes. It is not a product rule: no part of the app or its tools requires, checks for or nags about git, and the user docs recommend it.

## Amendment of 2026-12-18: the process freeze ends (decision 5)
Owner, 2026-12-18, in session, verbatim: "I want C. I don't see a need to honor the freeze just for the sake of honoring it. We see a clear room for improvement, we have evidence-based improvement suggestions, we should make the improvements."; and, on the rewrite's question Q1 (end the freeze now and replace it with a standing rule): "Yes, I approve the process rewrite answers from your previous message."
Decision 5's last sentence, "No new process rules for 6 weeks (except fixing a real escape)" (to 2027-01-14, IMP-0107), ends on 2026-12-18. It is replaced by a standing rule: **PROCESS.md stays under 20 KB, and a new rule names the rule it replaces or the escape it fixes** (IMP-0134; the size guard is BL-1027). Why: the freeze was a proxy for "the process keeps growing"; the budget measures that directly and keeps working after January, while the freeze held back evidence-based changes the broad review of 2026-12-18 asked for (the CLAUDE.md size guard, the reflection's revival). The rest of decision 5 (review weight by what the code does; one architecture read per vertical; the structure checks strict everywhere) stands.
