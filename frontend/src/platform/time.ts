// An instant given as milliseconds since the epoch, written for Copy diagnostics (S0203). Nothing here reads the system clock
// (INV-07: the times come from Vue Query's own records of when a read ended); this file only formats one, which needs
// the Date class, kept in src/platform.

/** An instant in UTC, to the second: "2026-12-01 14:32:07 UTC" (Copy diagnostics). */
export function utcStamp(ms: number): string {
  return `${new Date(ms).toISOString().slice(0, 19).replace('T', ' ')} UTC`
}
