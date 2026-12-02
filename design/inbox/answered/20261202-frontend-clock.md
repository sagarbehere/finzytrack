# May one frontend file read the computer's clock, so the bell can show "14:32" and forget entries after an hour?
- Asked: 2026-12-02 by the implementer of S0207-notice-band
- blocks: S0207-notice-band (the bell's time and its one-hour pruning; the rest of the slice does not need it)
- Rubric item: "Always the owner's: loosening any gate"; and item 5 (option 1 cuts part of a capability)
- ADRs checked: ADR-0023 (dates are civil dates; "today" is `today(tz, clock)`; INV-07), ENGINEERING.md EP-10 (time is injected through a `Clock`), S0092's journal (the frontend lint: `src/platform/` is "the clock adapter's future home", but the system-clock forms stay refused there too), CAP-NOTIFY-PANEL ("1-hour pruning"), the owner's pick P4a ("tone icon, title bold while unread, time"). None says how the frontend's `Clock` reads the time: no frontend clock exists yet, and the lint refuses every way to read one in `src/`, `src/platform/` included.

## Context (plain language, a concrete example first)
The bell lists what happened recently: "Could not update the accounts. 14:32". Your pick P4a shows that time, and the capability says entries older than one hour are removed. Both need the app to know what time it is now.

The frontend has no clock today. S0092 (INV-07, "never a UTC today") made the lint refuse `Date.now()`, `new Date()` and Temporal's `Now` everywhere in the frontend's code, and kept refusing them even in `src/platform/`, the folder S0092 named as the future home of the clock adapter. Up to now every time the app showed (S0203's "Showing what was read at 14:32") came from Vue Query's own record of when a read ended, so no code of ours read the clock. A toast such as "Diagnostics copied" has no such record.

Reading the clock for "14:32" and "older than an hour" is not a calendar date, so it cannot produce a UTC "today". But allowing it anywhere is a loosening of S0092's gate, which only you can approve.

## Options (cheapest first; PROCESS.md §5)
1. **Keep the gate as S0092 built it** (ADR-0023, EP-10 unchanged). The bell shows no time, and it forgets old entries by count only (the newest 50 are kept, as today). Cuts CAP-NOTIFY-PANEL's "1-hour pruning" and the time in your pick P4a.
2. **Keep EP-10 and build its frontend `Clock`: one file, `src/platform/clock.ts`, may read the computer's clock** (an instant in milliseconds); the lint keeps refusing it in every other file, with a test that shows it. The notices store gets the clock injected (EP-10), so tests use a fixed one. INV-07 is unchanged: "today" stays a civil date from Temporal in `src/domain` (L3-10, M4), and this clock is never turned into a date. A narrow loosening of S0092's lint, recorded as an IMPROVEMENTS entry with your words.
3. Show a time only where Vue Query recorded one (a failed read), and none for other entries; forget by count only. Inconsistent entries, and it still cuts the one-hour pruning.

## Recommendation
Option 2. It is what EP-10 asks for (time comes from an injected clock), it keeps the one-hour pruning and P4a as you picked them, and the lint still refuses the clock in every file but one. Review history of the mechanism: the lint ban was built in S0092 (one verifier round; its V3 finding added the `format()` ban); no fix round has touched it since. The rest of S0207 (the band, its cap, Show details, the bell's entries, the failed focus check) does not depend on this answer.

## Answer (owner, verbatim, with date)
Owner, 2026-12-02, in session (relayed by the orchestrator), to the question as put "May one file read the clock?", with the option "One clock file (Recommended): Build EP-10's Clock as src/platform/clock.ts, the only file the lint lets read the clock (an instant in ms, never turned into a date, so INV-07 is unchanged). It is injected into the bell's store, so tests use a fixed clock. A test shows the lint still refuses it everywhere else. Recorded as an IMPROVEMENTS entry with your words.": "One clock file (Recommended)". Applied in S0207 (IMP-0101).
