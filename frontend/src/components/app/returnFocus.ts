// Return focus (A-transactions.md Part B, B.1.7; shared-layer §6 "Drill-down"; S0224): Back from a drill-down returns
// focus to the figure that was clicked. A drill link (S0226's `useDrillLink`) records the figure's element id in the
// current history entry before it navigates (`useRecordReturnFocus`); a source page calls `useReturnFocus` and, when
// the user arrives on that entry by Back, its figure takes focus once the page has its data, else its heading.
// - **The bytes it protects** (O2): one key, `ftReturnFocus`, of the current history entry. vue-router keeps its own
//   keys in the same state (`back`, `current`, `forward`, `position`, `replaced`, `scroll`); they are kept as they
//   are, and vue-router's `push` merges the live state into the entry it leaves, so our key survives (B.1.15's risk,
//   pinned by tests/unit/components/returnFocus.test.ts with the real web history).
// - **On Back only** (B.1.12's policy): not on Forward, a reload, a push or in a new tab; once per arrival (a page
//   drawn again without a navigation takes nothing); and not when the user already moved focus (focus is somewhere
//   other than the page's body or its heading), so a slow page never pulls focus back from where the user went.
// - **Once per drill** (S0224 verifier F5): the key is removed from the entry when a Back uses it, so a later Back to
//   the same entry (after Forward, or after leaving by another link) takes no focus: only the Back from the drill-down
//   returns to the figure.
// - The app gives the history and the router's arrivals through a port (`app/returnFocus.ts`, `installReturnFocus`);
//   without it (a test, the plain gallery) both composables do nothing.
// Pure parts: `withReturnFocus` and `returnFocusOf` (INV-12).
import { inject, nextTick, watch, type App, type InjectionKey, type Ref } from 'vue'

/** The history state's key (B.1.7). */
export const RETURN_FOCUS_KEY = 'ftReturnFocus'

/** The entry's state with our key set to `id`, every other key kept (a state that is no object: our key alone). */
export function withReturnFocus(state: unknown, id: string): Record<string, unknown> {
  const base = typeof state === 'object' && state !== null ? (state as Record<string, unknown>) : {}
  return { ...base, [RETURN_FOCUS_KEY]: id }
}

/** The entry's state with our key cleared (set to null; every other key kept); a state without an id is returned as
 * it is. Null, not deleted: vue-router's `push` merges its own cached copy of the entry's state under the live one,
 * so a deleted key would come back from that copy, while a null one overrides it. */
export function withoutReturnFocus(state: unknown): unknown {
  if (returnFocusOf(state) === null) return state
  return { ...(state as Record<string, unknown>), [RETURN_FOCUS_KEY]: null }
}

/** The element id recorded in an entry's state, or null. */
export function returnFocusOf(state: unknown): string | null {
  if (typeof state !== 'object' || state === null) return null
  const id = (state as Record<string, unknown>)[RETURN_FOCUS_KEY]
  return typeof id === 'string' && id !== '' ? id : null
}

/** One finished navigation: whether it was a Back, and the id its entry recorded. */
export interface Arrival {
  readonly seq: number
  readonly back: boolean
  readonly id: string | null
}

export interface ReturnFocusPort {
  /** The last finished navigation. */
  readonly arrival: Readonly<Ref<Arrival | null>>
  /** Records `id` in the current history entry. */
  record(id: string): void
  /** Clears the recorded id in the current history entry (it was used). */
  clear(): void
  /** True once per arrival: the first page that acts on it takes it. */
  take(seq: number): boolean
}

const KEY: InjectionKey<ReturnFocusPort> = Symbol('returnFocus')

export function provideReturnFocusPort(app: App, port: ReturnFocusPort): void {
  app.provide(KEY, port)
}

/** The drill link's half: records an element id in the current history entry (the URL is unchanged). */
export function useRecordReturnFocus(): (id: string) => void {
  const port = inject(KEY, null)
  return (id) => port?.record(id)
}

export interface ReturnFocusOptions {
  /** The page has its data (the figures are drawn). It must answer for the page's current route (its read's key),
   * never a value left from the page before: the app's pages share one component, so a page can still be showing the
   * previous route's data when the arrival is recorded (S0224 verifier Q2). */
  ready: () => boolean
  /** The page's heading, for a figure that is gone. */
  heading: () => HTMLElement | null
  /** Focuses what `id` names and says whether it did (S0263: a table row, which has no element id of its own: the
   * Activity list's row a change's page was opened from); without it, the element with that id. */
  focus?: (id: string) => Promise<boolean>
}

/** The user has not put focus anywhere yet: it is on the body (or nowhere), or on the page's heading. */
function focusIsFree(heading: HTMLElement | null): boolean {
  const el = document.activeElement
  return el === null || el === document.body || el === heading
}

/** The source page's half: on an arrival by Back with a recorded id, focus that element once `ready()`. */
export function useReturnFocus(options: ReturnFocusOptions): void {
  const port = inject(KEY, null)
  if (port === null) return
  watch(
    [() => port.arrival.value, () => options.ready()],
    ([arrival, ready]) => {
      if (arrival === null || !arrival.back || arrival.id === null || !ready) return
      if (!port.take(arrival.seq)) return
      port.clear()
      const id = arrival.id
      // after the render that draws the data
      void nextTick(async () => {
        const heading = options.heading()
        if (!focusIsFree(heading)) return
        if (options.focus !== undefined) {
          if (!(await options.focus(id))) heading?.focus()
          return
        }
        const el = document.getElementById(id)
        el?.focus()
        if (el === null || document.activeElement !== el) heading?.focus()
      })
    },
    { immediate: true },
  )
}
