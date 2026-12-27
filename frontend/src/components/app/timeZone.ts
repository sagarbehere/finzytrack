// The time zone port (BL-1048, G2 broad review R-62; INV-07): the zone every time on screen is written in and every
// period is turned into instants with, given by the app beside "today" (`app/ports.ts`: the system's zone, read anew on
// each call), so nothing in pages or composables reads the system's zone itself and a test gives a fixed one.
// Without it, the zone `useTimeZone` gives throws when read: a page never falls back to UTC (a part that only
// sometimes writes a time, such as QueryState's stale line, still mounts without it).
import { inject, type App, type InjectionKey } from 'vue'

const KEY: InjectionKey<() => string> = Symbol('ft-time-zone')

const missing = (): string => {
  throw new Error('No time zone is installed (provideTimeZone): the page cannot write a time')
}

export function provideTimeZone(app: App, zone: () => string): void {
  app.provide(KEY, zone)
}

/** The IANA time zone name, such as `Europe/Berlin`, read anew on each call. */
export function useTimeZone(): () => string {
  return inject(KEY, missing)
}
