// The app's clock (EP-10's `Clock`; IMP-0101, owner 2026-12-02: "One clock file (Recommended)"): the one file in src/
// that may read the system instant (the lint refuses it everywhere else). An instant in milliseconds, for "14:32" and
// "older than an hour" (the bell, S0207); it is never turned into a date here or by its callers: "today" is a civil
// date from Temporal in src/domain (INV-07, L3-10). Callers take it injected, so tests use a fixed clock.

/** The system instant, milliseconds since the epoch. */
export function nowMs(): number {
  return Date.now()
}
