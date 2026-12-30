// A page's own keys (INV-33; ADR-0075; BL-1048, G2 broad review R-58): a page names its key registry actions and what
// each runs, and the shell's one key listener (`app/shell/useShortcuts.ts`) runs them after its own shortcuts, so a
// page adds no window listener of its own. The shell has already left out a press in an open dialog or menu and while
// a switch or a quit runs; here a press is also left out when another listener took it, during an IME composition, in
// a field the user types in (but for the actions a page names `inField`, S1066), and when focus is outside the page
// (the sidebar, the top bar). The app installs one registry (`app/ports.ts`); a page without it throws at setup, never
// binding keys nobody runs.
import { inject, onBeforeUnmount, onMounted, type App, type InjectionKey, type Ref } from 'vue'

import { actionFor, type KeyAction } from './keyGroups'
import { imeKey, isTypingTarget } from './typing'

interface Binding {
  readonly actions: readonly KeyAction[]
  /** The actions that also run from a field the user types in (S1066: the Transactions page's ⌘S, "from anywhere on
   * the page", A-transactions Δ1; an open table cell keeps its own: its editor takes ⌘S first, `editorKey`). */
  readonly inField?: readonly KeyAction[]
  readonly run: (action: KeyAction) => void
  readonly root: () => HTMLElement | null
}

export interface PageKeys {
  /** Binds a page's keys until the returned function is called. */
  add(binding: Binding): () => void
  /** The shell's listener hands a press no shortcut of its took; true when a page ran an action (the press is then
   * prevented, before the action runs, so a thrown action still keeps the browser's own key from running). */
  press(e: KeyboardEvent, apple: boolean): boolean
}

export function createPageKeys(): PageKeys {
  const bound: Binding[] = []
  return {
    add(binding) {
      bound.push(binding)
      return () => {
        const at = bound.indexOf(binding)
        if (at >= 0) bound.splice(at, 1)
      }
    },
    press(e, apple) {
      if (e.defaultPrevented || e.isComposing || imeKey(e)) return false
      const typing = isTypingTarget(e.target)
      const target = e.target
      // focus on a page, or on nothing (the body): the newest page holding focus, else the newest page
      const holder = [...bound].reverse().find((b) => target instanceof Node && b.root()?.contains(target) === true)
      const binding = holder ?? (target === document.body ? bound.at(-1) : undefined)
      if (binding === undefined) return false
      const action = actionFor(e, typing ? (binding.inField ?? []) : binding.actions, apple)
      if (action === null) return false
      e.preventDefault()
      binding.run(action)
      return true
    },
  }
}

const KEY: InjectionKey<PageKeys> = Symbol('ft-page-keys')

/** The app's one registry (`app/ports.ts`). */
export function installPageKeys(app: App, keys: PageKeys): void {
  app.provide(KEY, keys)
}

/** The registry the shell's listener runs, or null where none is installed. */
export function injectPageKeys(): PageKeys | null {
  return inject(KEY, null)
}

/** Binds the page's keys while it is mounted: a press of one of `actions` with focus in `root` (or on nothing) runs
 * `run` with that action. */
export function usePageKeys<A extends KeyAction>(
  actions: readonly A[],
  run: (action: A) => void,
  root: Readonly<Ref<HTMLElement | null>>,
  inField: readonly A[] = [],
): void {
  const keys = injectPageKeys()
  if (keys === null) throw new Error('No page keys are installed (installPageKeys): the page cannot bind its keys')
  let remove: (() => void) | null = null
  onMounted(() => {
    remove = keys.add({
      actions,
      run: (a) => {
        run(a as A)
      },
      root: () => root.value,
      inField,
    })
  })
  onBeforeUnmount(() => {
    remove?.()
  })
}
