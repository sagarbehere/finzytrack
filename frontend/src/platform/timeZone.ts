// The system's time zone (S0227; INV-07; A-transactions.md Part B, B.1.6): "today" is the civil date in this zone
// (`domain/dates.ts`, `todayIn`). There is no time-zone setting, so the system's is the user's. Read once per call,
// so a zone changed in the system settings applies from the next read.

/** The system's IANA time zone name, such as `Europe/Berlin`. */
export function systemTimeZone(): string {
  return Intl.DateTimeFormat().resolvedOptions().timeZone
}
