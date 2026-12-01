// Toasts (ADR-0035; L8.M-15, L9-13; S0198, the owner's picks of 2026-12-01 on the toasts canvas: "All as
// recommended. Make sure the toast duration (D4) is tunable so we can reduce the duration to a lower value if 5s feels
// too long."). One store, app-wide (as useConfirm's), drawn by the one `ToastHost` through vue-sonner.
// - What stays: info and success close after TOAST_DURATION_MS (the one place the time is written: change it here);
//   errors, warnings, sticky toasts and toasts with an action stay until dismissed (D4b). A timer waits while the
//   pointer is over the toasts, while one has focus, and while a modal dialog is open (D6i), and then runs its whole
//   time again.
// - A repeat shows again (L8.M-15): the same tone, title, body and key while shown is replaced by a fresh toast with
//   its count (×N), so it is announced again and its timer starts again; after it closed it shows again from one.
// - At most MAX_TOASTS at once; the next one closes the oldest (D2a, INV-10).
// - vue-sonner never times a toast (each lasts forever there; ours closes it), and it is handed one of TOAST_SLOTS
//   ids, reused, because it keeps every id it was ever given in a module history it never trims.
import { computed, markRaw, shallowRef, watch } from 'vue'
import { toast as sonner } from 'vue-sonner'

import { modalOpen } from './modalPresence'
import ToastCard from './ToastCard.vue'

/** How long an info or a success toast stays, in milliseconds. The only place it is written. */
export const TOAST_DURATION_MS = 5000
/** The most toasts on screen at once. */
export const MAX_TOASTS = 5
/** The ids handed to vue-sonner, reused least recently first; far more than MAX_TOASTS, so an id is free again long
 * after its toast's closing animation ended. */
export const TOAST_SLOTS = 64

type ToastTone = 'info' | 'success' | 'warning' | 'error'

interface ToastAction {
  label: string
  run: () => void
}

export interface ToastOptions {
  tone: ToastTone
  /** One short sentence, shown first in bold. */
  title: string
  body?: string
  action?: ToastAction
  /** Stays until dismissed, whatever its tone. */
  sticky?: boolean
  /** Tells apart toasts with the same words (an error's code); never shown. */
  key?: string
}

export interface ToastEntry {
  readonly id: string
  readonly tone: ToastTone
  readonly title: string
  readonly body: string | undefined
  readonly action: ToastAction | undefined
  readonly sticky: boolean
  /** How many times it was shown in a row while on screen (×N). */
  readonly count: number
}

type PauseReason = 'pointer' | 'focus'

interface Live {
  entry: ToastEntry
  key: string
  slot: number
  /** Whether it closes by itself (info and success with no action). */
  timed: boolean
  timer: ReturnType<typeof setTimeout> | undefined
  pauses: Set<PauseReason>
}

/** Newest first. */
const live = shallowRef<readonly Live[]>([])
let serial = 0
/** Slot numbers, least recently used first. */
let slots: number[] = Array.from({ length: TOAST_SLOTS }, (_, i) => i)

/** The toasts on screen, newest first. */
export const toastEntries = computed((): readonly ToastEntry[] => live.value.map((l) => l.entry))

const slotId = (slot: number) => `ft-toast-${String(slot)}`
const keyOf = (o: ToastOptions) => JSON.stringify([o.tone, o.title, o.body ?? '', o.key ?? ''])

function paused(l: Live): boolean {
  return l.pauses.size > 0 || modalOpen.value
}

// A pause stops the clock; when the last pause ends the toast has its whole time again. So nothing here reads a clock
// (INV-07's lint keeps clocks in src/platform), and a toast someone looked at never closes the moment they look away.
function stopClock(l: Live): void {
  clearTimeout(l.timer)
  l.timer = undefined
}

function startClock(l: Live): void {
  if (!l.timed || l.timer !== undefined || paused(l)) return
  l.timer = setTimeout(() => {
    dismissToast(l.entry.id)
  }, TOAST_DURATION_MS)
}

function remove(l: Live): void {
  stopClock(l)
  queue = queue.filter((q) => q !== l) // a toast closed before it was drawn is never drawn
  sonner.dismiss(slotId(l.slot))
  slots = [...slots.filter((s) => s !== l.slot), l.slot]
}

/** Shows a toast; returns its id. */
export function showToast(options: ToastOptions): string {
  const key = keyOf(options)
  const repeated = live.value.find((l) => l.key === key)
  if (repeated !== undefined) remove(repeated)
  let rest = live.value.filter((l) => l !== repeated)
  while (rest.length >= MAX_TOASTS) {
    const oldest = rest.at(-1)
    if (oldest === undefined) break
    remove(oldest)
    rest = rest.slice(0, -1)
  }
  const inUse = new Set(rest.map((l) => l.slot))
  const slot = slots.find((s) => !inUse.has(s)) ?? 0
  slots = [...slots.filter((s) => s !== slot), slot]
  serial += 1
  const sticky =
    options.sticky === true || options.action !== undefined || options.tone === 'error' || options.tone === 'warning'
  const entry: ToastEntry = {
    id: `t${String(serial)}`,
    tone: options.tone,
    title: options.title,
    body: options.body,
    action: options.action,
    sticky,
    count: (repeated?.entry.count ?? 0) + 1,
  }
  const l: Live = {
    entry,
    key,
    slot,
    timed: !sticky,
    timer: undefined,
    pauses: new Set(),
  }
  live.value = [l, ...rest]
  startClock(l)
  draw(l)
  return entry.id
}

// vue-sonner stacks toasts by heights its items report when they mount, each as "me, then the list I was given"; items
// that mount in the same render all get the same list, so the stack's open order comes out scrambled (seen in the
// gallery's "Five at once", S0198). So toasts are handed over one per task: the first at once, each next one after
// the previous one's render.
let queue: Live[] = []
let drawing = false

function handOver(l: Live): void {
  sonner.custom(markRaw(ToastCard), {
    id: slotId(l.slot),
    duration: Infinity,
    dismissible: false,
    componentProps: { entry: l.entry },
  })
}

function drawNext(): void {
  const next = queue.shift()
  if (next === undefined) {
    drawing = false
    return
  }
  handOver(next)
  setTimeout(drawNext, 0)
}

function draw(l: Live): void {
  queue.push(l)
  if (drawing) return
  drawing = true
  drawNext()
}

/** Hands every toast on screen to vue-sonner again, oldest first: a toaster draws only what is published after it
 * mounts, so the host calls this when it starts showing (a toast raised before the shell mounted, or a host taking
 * over). */
export function redrawToasts(): void {
  for (const l of [...live.value].reverse()) draw(l)
}

export function dismissToast(id: string): void {
  const l = live.value.find((x) => x.entry.id === id)
  if (l === undefined) return
  remove(l)
  live.value = live.value.filter((x) => x !== l)
}

export function dismissAllToasts(): void {
  queue = []
  for (const l of live.value) remove(l)
  live.value = []
}

/** A toast's clock waits while the pointer is over the toasts or one of them has focus. */
export function pauseToast(id: string, reason: PauseReason, on: boolean): void {
  const l = live.value.find((x) => x.entry.id === id)
  if (l === undefined) return
  if (on) {
    l.pauses.add(reason)
    stopClock(l)
  } else {
    l.pauses.delete(reason)
    startClock(l)
  }
}

// Every clock waits while a modal dialog is open.
watch(modalOpen, (open) => {
  for (const l of live.value) {
    if (open) stopClock(l)
    else startClock(l)
  }
})

// ---- the one host (as ConfirmHost: a second one draws nothing until the first unmounts) ----

const hosts = shallowRef<readonly symbol[]>([])

export function claimToastHost(id: symbol): void {
  if (hosts.value.length > 0)
    console.error('A second ToastHost is mounted; only the first one shows toasts (ADR-0035).')
  hosts.value = [...hosts.value, id]
}

export function releaseToastHost(id: symbol): void {
  hosts.value = hosts.value.filter((h) => h !== id)
}

export const isShowingToastHost = (id: symbol): boolean => hosts.value[0] === id

// ---- the host's keyboard part (D5a) ----

interface HostKeys {
  focusNewest: () => boolean
}
let hostKeys: HostKeys | null = null

/** The showing host registers how to reach its toasts. */
export function setToastHostKeys(keys: HostKeys | null): void {
  hostKeys = keys
}

/** ⌥T / Alt+T: focus moves to the newest toast; false when there is none (or no host). */
export function focusToasts(): boolean {
  return hostKeys?.focusNewest() ?? false
}
