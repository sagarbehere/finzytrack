// The one unsaved-change guard (ADR-0035 and its amendment of 2026-12-01; L9.M-3, L9.M-1; S0202). An editor calls
// `useUnsavedGuard(dirty)` in its setup; while the component lives, its `dirty` is in one registry, and every way of
// leaving asks the one question "Discard unsaved changes?" (Cancel focused, through `useConfirm`) before the edits go:
// - a route leave to another page (the router's guard, `app/router.ts`), ⌘R and Refresh (`useShellActions`), a
//   workspace switch from the list (`AppShell`) and, through BL-0095, the window's close request: `confirmLeaveAll()`,
//   one question however many guards are dirty;
// - a tab switch: `PageTabs` asks the guards inside its panel (`provideTabGuards`);
// - a dialog close: `DialogShell` asks itself, and registers `open && dirty` here so an open dirty dialog counts too;
// - a reload or window close the page did not start (the browser's own reload, a native close): one window
//   `beforeunload` listener, preventing only while a guard is dirty (a webview may show no prompt; the next start's
//   notice says the edits were lost, BL-0097).
// The answer is "leave" only from a press of Discard: a missing host, a question already open, an aborted question or
// a guard's component unmounting all answer false, so nothing leaves and the edits stay. The registry is module state
// like `useConfirm`'s (one window, one app; EP-04): one entry per mounted guard, removed when its component unmounts.
import { computed, getCurrentScope, inject, onScopeDispose, provide, shallowRef, watch } from 'vue'
import type { InjectionKey, Ref } from 'vue'

import { DISCARD_CHANGES, useConfirm, type AskOptions } from './useConfirm'

interface Entry {
  readonly dirty: Readonly<Ref<boolean>>
  /** The user discarded these edits for a reload (`discardForReload`); cleared when `dirty` changes. */
  readonly discarded: Ref<boolean>
}

const entries = shallowRef<readonly Entry[]>([])
const counts = (e: Entry): boolean => e.dirty.value && !e.discarded.value

/** Some registered guard holds unsaved edits. */
export const hasUnsavedChanges = computed(() => entries.value.some(counts))

function onBeforeUnload(event: BeforeUnloadEvent): void {
  if (!hasUnsavedChanges.value) return
  event.preventDefault()
  // Older WebKit shows the prompt only when `returnValue` is set (deprecated in the types, still read by engines).
  Reflect.set(event, 'returnValue', '')
}

function register(entry: Entry): void {
  if (entries.value.length === 0) window.addEventListener('beforeunload', onBeforeUnload)
  entries.value = [...entries.value, entry]
}

function unregister(entry: Entry): void {
  entries.value = entries.value.filter((e) => e !== entry)
  if (entries.value.length === 0) window.removeEventListener('beforeunload', onBeforeUnload)
}

/** The guards inside one `PageTabs` panel. */
interface TabGuards {
  readonly entries: Set<Entry>
}
const tabGuardsKey: InjectionKey<TabGuards> = Symbol('ft-tab-guards')

/** For `PageTabs`: the guards registered inside its panel, and whether one of them holds unsaved edits. */
export function provideTabGuards(): { dirty(): boolean } {
  const scope: TabGuards = { entries: new Set() }
  provide(tabGuardsKey, scope)
  return { dirty: () => [...scope.entries].some(counts) }
}

export interface UnsavedGuard {
  /** Ask before leaving this editor: true at once when it is clean, else the user's answer (Discard). */
  confirmLeave(): Promise<boolean>
}

/** Guard `dirty` while the calling component lives. Called outside a component (or effect scope) it throws: such a
 * guard could never be removed and would ask forever. */
export function useUnsavedGuard(dirty: Readonly<Ref<boolean>>): UnsavedGuard {
  if (!getCurrentScope()) throw new Error('useUnsavedGuard must be called in a component setup (ADR-0035).')
  const confirm = useConfirm()
  const entry: Entry = { dirty, discarded: shallowRef(false) }
  const tabs = inject(tabGuardsKey, null)
  register(entry)
  tabs?.entries.add(entry)
  // Synchronous, so edits that go clean and dirty again before the next tick still count as new.
  watch(
    dirty,
    () => {
      entry.discarded.value = false
    },
    { flush: 'sync' },
  )
  onScopeDispose(() => {
    unregister(entry)
    tabs?.entries.delete(entry)
  })
  return {
    confirmLeave: () => (counts(entry) ? confirm(DISCARD_CHANGES) : Promise.resolve(true)),
  }
}

const leaveConfirm = useConfirm() // outside any scope: its question is ended only by `abortLeaveQuestions`
const leaving = new Set<AbortController>()

/** Ask once before leaving every guarded editor (a route leave, ⌘R, a switch, the window's close request): true at
 * once when none is dirty, else the user's answer. */
export async function confirmLeaveAll(ask: AskOptions = {}): Promise<boolean> {
  if (!hasUnsavedChanges.value) return true
  const controller = new AbortController()
  ask.signal?.addEventListener('abort', () => {
    controller.abort()
  })
  if (ask.signal?.aborted === true) controller.abort()
  leaving.add(controller)
  try {
    return await leaveConfirm(DISCARD_CHANGES, { signal: controller.signal })
  } finally {
    leaving.delete(controller)
  }
}

/** End an open `confirmLeaveAll` question (answered false): the page it asked about was taken by a switch's or a
 * quit's screen, so nothing may follow from it. */
export function abortLeaveQuestions(): void {
  for (const c of leaving) c.abort()
}

/** After the user pressed Discard and right before the page reloads on purpose (⌘R): the guards registered now count
 * as clean until their edits change, so `beforeunload` asks nothing more and the lost-edits flag is removed. */
export function discardForReload(): void {
  for (const e of entries.value) e.discarded.value = true
}
