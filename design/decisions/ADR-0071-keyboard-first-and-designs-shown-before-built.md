# ADR-0071: Keyboard first, and every large GUI design shown before it is built

This record adds INV-33 (keyboard first) and makes the owner's review of a mock-up the first step of every large GUI design.

- **Status:** Accepted (owner, 2026-11-29, in session). Amended on 2026-12-03 (ADR-0072, S0215): one design pass per vertical, then no further mock-up rounds.
- **Date:** 2026-11-29
- **Deciders:** owner (2026-11-29); written up by the coordinator after S0170.
- **Area:** frontend, UX, process

## Context

S0170 fixed the visual language (ADR-0035 amendment of 2026-11-28) and opened every vertical with a design step on a canvas (roadmap §3.3). Two things were still left to habit, and the owner asked for both to bind every later screen:

- INV-18 asks WCAG 2.2 AA, which makes every action *reachable* by keyboard. It does not ask that the keyboard be a fast way to work: shortcuts, where focus lands, what a dialog does with focus.
- Roadmap §3.3 asked the design step of each vertical only. A large design outside a vertical (a new page template, the shell, a redesign) had no rule.

## Decision

1. **INV-33, keyboard first** (owner, 2026-11-29: "Let's make sure that keyboard navigation remains a first-class citizen for the GUI. Save this so that it durably applies as we build the GUI over time. I shouldn't have to keep repeating it"; the wording as put to the owner, accepted: "The wording is fine."). Its text is in `design/INVARIANTS.md`. Its enforcement (a keyboard-only Playwright flow per screen) is BL-0329, due by M2 with the shell. The keys are chosen per screen in the design step; the design step shows the screen's keyboard map.
2. **Every large GUI design is rendered or mocked up and shown to the owner before it is built** (owner, 2026-11-29: "each vertical's GUI design (any large gui design in this project) should first be rendered or mocked up and presented so I can review it, before it is built"). Large means a vertical's screens, a new page template or shell part, or a redesign of an existing screen. The mock-up goes on a canvas with identical content across options; the owner's pick is quoted in the journal before coding starts (PROCESS.md §3 step 2; roadmap §3.3). Small changes inside an approved design (a field, a column, a text) need no new mock-up.

## Options considered

- **Keep both as memory or habit.** No cost. Rejected: the owner asked not to repeat it, and agents follow `design/`, not a chat.
- **Fold keyboard use into INV-18.** One invariant fewer. Rejected: INV-18 is WCAG AA, an external standard with its own checks; keyboard first goes beyond it (shortcuts, their list, focus return), and a separate ID lets tests and briefs cite it.
- **A command palette now.** Not decided here: it is a design choice for the shell's design step, shown to the owner like any other.

## Consequences

- `design/INVARIANTS.md` INV-33; `design/backlog.md` BL-0329.
- `design/process/PROCESS.md` §3 step 2 and `design/specs/roadmap.md` §3.3: the mock-up review gates coding; the design step includes the keyboard map.
- `design/specs/visual-language.md` §15 Keyboard: the focus ring and the shortcut hints as part of the look.
- `design/process/IMPROVEMENTS.md` IMP-0082.
- The verifier checks, on every UI slice, the brief's keyboard flow and the recorded mock-up review.

## Amendment of 2026-12-02 (S0209; IMP-0102)
From M3 on, a vertical's mock-up is part of its design file (`design/specs/verticals/`), and the owner's pick is quoted in that file's Reviews section, which each slice brief cites, in place of a quote in the journal. Point 2 is otherwise unchanged; outside a vertical's design (a shell part, a page template, a redesign) the pick is still quoted in the journal.

## Amendment of 2026-12-03: one design pass per vertical (ADR-0072, S0215)
Owner, 2026-12-03, in session (ADR-0072 decision 4): "one design pass per vertical (your 'what didn't work well' list, a mock-up, one UX + finance review and one technical review, your picks), then build with no further mock-up rounds. Small batches inside an approved design get none. Investments gets extra weight."
- **Point 2** now reads, for a vertical: its screens are mocked up and shown once, in the vertical's design pass (PROCESS.md §3 "Vertical design review"), and its slices are then built to the owner's picks with no further mock-up rounds; a batch of slices inside the approved design gets none. Investments gets extra weight in its design pass.
- **Unchanged:** point 1 (INV-33); point 2 for a large GUI design outside a vertical (a new page template or shell part, a redesign), with the pick quoted in the journal; the keyboard map on every mock-up.
