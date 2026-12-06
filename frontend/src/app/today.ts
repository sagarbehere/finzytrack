// The app's "today" (S0227; INV-07): the civil date of the app's one clock (`platform/clock.ts`) in the system's time
// zone (`platform/timeZone.ts`), through Temporal (`domain/dates.ts`). Installed with the foundations, so every page
// and the gallery read the same one; `components/app/filters/today.ts` holds the port.
import type { App } from 'vue'

import { provideToday } from '../components/app/filters/today'
import { todayIn } from '../domain/dates'
import { nowMs } from '../platform/clock'
import { systemTimeZone } from '../platform/timeZone'

export function installToday(app: App): void {
  provideToday(app, () => todayIn(systemTimeZone(), nowMs()))
}
