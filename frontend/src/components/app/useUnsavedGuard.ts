// The one unsaved-change guard (ADR-0035 and its amendment of 2026-12-01; L9.M-3, L9.M-1; S0202). An editor calls
// `useUnsavedGuard(dirty)` in its setup; while the component lives, its `dirty` is in one registry, and every way of
// leaving asks the one question "Discard unsaved changes?" (Cancel focused, through `useConfirm`) before the edits go:
// - a route leave to another page (the router's guard, `app/router.ts`), a
//   workspace switch from the list (`AppShell`) and, through BL-0095, the window's close request: `confirmLeaveAll()`,
//   one question however many guards are dirty;
// - a tab switch: `PageTabs` asks the guards inside its panel (`provideTabGuards`);
// - a dialog close: `DialogShell` asks itself, and registers `open && dirty` here so an open dirty dialog counts too;
// - a reload or window close the page did not start (the browser's own reload, a native close): one window
//   `beforeunload` listener, preventing only while a guard is dirty (a webview may show no prompt; the next start's
//   notice says the edits were lost, BL-0097).
// The answer is "leave" only from a press of Discard: a missing host, another question already open, an aborted
// question or a guard's component unmounting all answer false, so nothing leaves and the edits stay. A leave asked
// while the leave question is open waits for its answer (`confirmLeaveAll`); a caller's aborted `signal` ends only
// that caller's wait, not the shared question (BL-0095 decides this for its close request). The registry is module state
// like `useConfirm`'s (one window, one app; EP-04): one entry per mounted guard, removed when its component unmounts.
import { computed, getCurrentInstance, getCurrentScope, inject, onScopeDispose, provide, shallowRef, watch } from 'vue'
import type { InjectionKey, Ref } from 'vue'

import { DISCARD_CHANGES, useConfirm, type AskOptions } from './useConfirm'

interface Entry {
  readonly dirty: Readonly<Ref<boolean>>
  /** The user discarded these edits (`discardEdits`); cleared when `dirty` changes. */
  readonly discarded: Ref<boolean>
}

const entries = shallowRef<readonly Entry[]>([])
const counts = (e: Entry): boolean => e.dirty.value && !e.discarded.value

/** Some registered guard holds unsaved edits. */
export const hasUnsavedChanges = computed(() => entries.value.some(counts))

/** Edits a page keeps on this computer but could not keep yet (S1066: the Transactions draft's steps made while a save
 * runs, which a proposed draft cannot take; owner, 2026-12-30). They ask nothing on leaving (J-D2: leaving never asks)
 * and hold no `beforeunload`; only the lost-edits flag counts them, so a window closed before they are kept says so at
 * the next start (`app/shell/unsavedFlag.ts`). By key, so a page sets and clears its own. */
const unkept = shallowRef<ReadonlySet<string>>(new Set())
export const hasUnkeptEdits = computed(() => unkept.value.size > 0)
/** Whether the workspace `key` has edits it could not keep yet (the flag names the workspace shown; round 1, V3). */
export function hasUnkeptIn(key: string | null): boolean {
  return key !== null && unkept.value.has(key)
}
export function setUnkeptEdits(key: string, on: boolean): void {
  if (unkept.value.has(key) === on) return
  const next = new Set(unkept.value)
  if (on) next.add(key)
  else next.delete(key)
  unkept.value = next
}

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

/** The guards inside one `PageTabs` panel, and the scope of the `PageTabs` around it, if any. */
interface TabGuards {
  readonly entries: Set<Entry>
  readonly parent: TabGuards | null
}
const tabGuardsKey: InjectionKey<TabGuards> = Symbol('ft-tab-guards')

/** For `PageTabs`: the guards registered anywhere inside its panel (in nested tabs too, since switching this tab
 * unmounts them all; S0202 verifier V1), and whether one of them holds unsaved edits. */
export function provideTabGuards(): { dirty(): boolean } {
  const scope: TabGuards = { entries: new Set(), parent: inject(tabGuardsKey, null) }
  provide(tabGuardsKey, scope)
  return { dirty: () => [...scope.entries].some(counts) }
}

/** Every tab scope around a guard, the nearest first. */
function tabScopes(nearest: TabGuards | null): TabGuards[] {
  const all: TabGuards[] = []
  for (let s = nearest; s !== null; s = s.parent) all.push(s)
  return all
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
  const tabs = tabScopes(getCurrentInstance() ? inject(tabGuardsKey, null) : null) // an effect scope has no tabs
  register(entry)
  for (const t of tabs) t.entries.add(entry)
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
    for (const t of tabs) t.entries.delete(entry)
  })
  return {
    confirmLeave: () => (counts(entry) ? confirm(DISCARD_CHANGES) : Promise.resolve(true)),
  }
}

const leaveConfirm = useConfirm() // outside any scope: its question is ended only by `abortLeaveQuestions`
const leaving = new Set<AbortController>()
/** The open leave question's answer, shared by every leave asked while it is open. */
let pending: Promise<boolean> | null = null

async function askLeave(): Promise<boolean> {
  const controller = new AbortController()
  leaving.add(controller)
  try {
    return await leaveConfirm(DISCARD_CHANGES, { signal: controller.signal })
  } finally {
    leaving.delete(controller)
    pending = null
  }
}

/** Ask once before leaving every guarded editor (a route leave, a switch, the window's close request): true at
 * once when none is dirty, else the user's answer. A leave asked while the leave question is open waits for the same
 * answer (a second navigation, such as a mouse back button, is then the one the router follows; S0202 verifier V3);
 * `ask.signal` aborted answers this caller false. */
export function confirmLeaveAll(ask: AskOptions = {}): Promise<boolean> {
  if (!hasUnsavedChanges.value) return Promise.resolve(true)
  const signal = ask.signal
  if (signal?.aborted === true) return Promise.resolve(false)
  pending ??= askLeave()
  const shared = pending
  if (signal === undefined) return shared
  return new Promise<boolean>((resolve) => {
    signal.addEventListener(
      'abort',
      () => {
        resolve(false)
      },
      { once: true },
    )
    void shared.then(resolve)
  })
}

/** End an open `confirmLeaveAll` question (answered false): the page it asked about was taken by a switch's or a
 * quit's screen, so nothing may follow from it. */
export function abortLeaveQuestions(): void {
  for (const c of leaving) c.abort()
}

/** After the user pressed Discard and right before the edits go on purpose (a switch press): the guards
 * registered now count as clean until their edits change, so `beforeunload` asks nothing more and the lost-edits flag
 * is removed. The returned function undoes it, when the leave did not happen after all (a refused switch press). */
export function discardEdits(): () => void {
  const marked = entries.value.filter((e) => !e.discarded.value)
  for (const e of marked) e.discarded.value = true
  return () => {
    for (const e of marked) e.discarded.value = false
  }
}
