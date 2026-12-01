// An instant's time of day in the user's time zone, "14:32" (S0203: a stale page's "Showing what was read at 14:32").
// The instant is Vue Query's record of when a read ended; nothing here reads the clock (INV-07).
const format = new Intl.DateTimeFormat(undefined, { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })

export function clockTime(ms: number): string {
  return format.format(ms)
}
