// The ports components/app reads from the app (BL-1048, G2 broad review R-62, R-64, R-58; ARCHITECTURE §3.1), installed
// with the foundations, so every page and the gallery read the same ones and a test gives its own:
// - "today" (S0227; INV-07): the civil date of the app's one clock (`platform/clock.ts`) in the time zone below,
//   through Temporal (`domain/dates.ts`); `components/app/filters/today.ts` holds the port;
// - the time zone (`components/app/timeZone.ts`): the system's (`platform/timeZone.ts`), read anew on each call; the
//   only reader of the system's zone. A zone Temporal does not know (S1041 verifier V4) is replaced by UTC, checked once
//   per zone name. Stated limit: on such a system, times and "today" are UTC's, with no notice;
// - the clipboard (`components/app/clipboard.ts`): the platform's (`platform/clipboard.ts`); the only route to it;
// - the page keys (`components/app/pageKeys.ts`): the registry the shell's one key listener runs.
import type { App } from 'vue'

import { installClipboard, type CopyText } from '../components/app/clipboard'
import { provideToday } from '../components/app/filters/today'
import { createPageKeys, installPageKeys } from '../components/app/pageKeys'
import { provideTimeZone } from '../components/app/timeZone'
import { knownTimeZone, todayIn } from '../domain/dates'
import { copyText } from '../platform/clipboard'
import { nowMs } from '../platform/clock'
import { systemTimeZone } from '../platform/timeZone'

export interface Ports {
  /** The time zone; the system's by default (a test fixes one). */
  timeZone?: () => string
  /** The clipboard; the platform's by default (a test records the copies). */
  copy?: CopyText
}

export function installPorts(app: App, ports: Ports = {}): void {
  const source = ports.timeZone ?? systemTimeZone
  let checked: { readonly name: string; readonly known: boolean } | null = null
  const zone = (): string => {
    const name = source()
    if (checked?.name !== name) checked = { name, known: knownTimeZone(name) }
    return checked.known ? name : 'UTC'
  }
  provideTimeZone(app, zone)
  provideToday(app, () => todayIn(zone(), nowMs()))
  installClipboard(app, ports.copy ?? copyText)
  installPageKeys(app, createPageKeys())
}
