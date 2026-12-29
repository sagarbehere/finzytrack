---
name: escalate
description: Send a question that only the Finzytrack owner can decide to the owner inbox, park the blocked slice and continue with other work. Use when design/process/escalation-rubric.md says a choice is the owner's.
---

# Escalate

1. Check `design/process/escalation-rubric.md`: is this really the owner's call, and does no accepted ADR already cover it? If an ADR covers it, follow the ADR instead. Run `orient` on the topic first; when an ADR decides it, the first option is "keep ADR-nnnn", and any other option names the amendment and every capability it cuts (PROCESS.md §5.2, IMP-0094).
2. Write `design/inbox/<YYYYMMDD>-<short-slug>.md` from the template in `design/inbox/README.md`: the context in plain language with a concrete example first, 2–4 options with the cheapest first, marking the Cheapest and the Cleanest (the most clean and elegant architecturally; say so when one is both), a recommendation chosen by judgement (as clean as possible but pragmatic; one line on why it wins; PROCESS.md §5, IMP-0114) with the recommended mechanism's review history (slices, rounds, Highs), and a `blocks:` line naming the slices it holds. Never recommend a new slice for a setup that a policy could forbid without offering that policy first (PROCESS.md §5, IMP-0071).
3. Note the inbox file in the blocked slice's journal under "Open questions", park that slice, and continue with unblocked work.
4. When the owner answers, quote the answer verbatim with the date in the inbox file and the journal, record the decision (ADR if it is one), and move the file to `design/inbox/answered/`.
