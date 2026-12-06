// The "today" port (S0227; INV-07; A-transactions.md Part B, B.1.6): the civil date the period presets and a link's
// missing `dateTo` use. The app gives it (`app/today.ts`: the system's zone and the app's one clock), so nothing in
// components reads a clock; a test gives a fixed date. Without it, `useToday` throws: a page never falls back to a
// UTC "today".
import { inject, type App, type InjectionKey } from 'vue'

import type { CivilDate } from '../../../domain/brands'

const KEY: InjectionKey<() => CivilDate> = Symbol('today')

export function provideToday(app: App, today: () => CivilDate): void {
  app.provide(KEY, today)
}

/** Today's civil date, read anew on each call. */
export function useToday(): () => CivilDate {
  const today = inject(KEY, null)
  if (today === null) throw new Error('No "today" is installed (provideToday): the filters cannot read a period')
  return today
}
