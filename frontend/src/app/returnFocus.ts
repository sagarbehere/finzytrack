// Return focus's port (S0224; A-transactions.md Part B, B.1.7; `components/app/returnFocus.ts` holds the rule): the
// window's history for the one key it writes, and the router's arrivals. A `popstate` gives the router history's
// listeners its direction (vue-router: `back`, `forward`, or none); the next finished navigation is then an arrival by
// Back or not, with the id its entry recorded. A push, the first navigation (a reload, a new tab) and a navigation
// the router's guard cancelled (the unsaved question answered Stay) are no Back. Removed when the app unmounts.
import { shallowRef, type App } from 'vue'
import { isNavigationFailure, type Router } from 'vue-router'

import {
  provideReturnFocusPort,
  returnFocusOf,
  withoutReturnFocus,
  withReturnFocus,
  type Arrival,
  type ReturnFocusPort,
} from '../components/app/returnFocus'

/** The two members of `window.history` the port uses. */
export interface HistoryLike {
  readonly state: unknown
  replaceState(data: unknown, unused: string): void
}

export function createReturnFocus(router: Router, history: HistoryLike): ReturnFocusPort & { stop(): void } {
  const arrival = shallowRef<Arrival | null>(null)
  let popped: string | null = null
  let seq = 0
  let taken = 0
  const unlisten = router.options.history.listen((_to, _from, info) => {
    popped = info.direction
  })
  const unhook = router.afterEach((_to, _from, failure) => {
    const direction = popped
    popped = null
    if (isNavigationFailure(failure)) return
    seq += 1
    arrival.value = { seq, back: direction === 'back', id: returnFocusOf(history.state) }
  })
  return {
    arrival,
    record(id) {
      history.replaceState(withReturnFocus(history.state, id), '')
    },
    clear() {
      if (returnFocusOf(history.state) !== null) history.replaceState(withoutReturnFocus(history.state), '')
    },
    take(n) {
      if (n <= taken) return false
      taken = n
      return true
    },
    stop() {
      unlisten()
      unhook()
    },
  }
}

export function installReturnFocus(app: App, router: Router, history: HistoryLike = window.history): void {
  const port = createReturnFocus(router, history)
  provideReturnFocusPort(app, port)
  app.onUnmount(() => {
    port.stop()
  })
}
