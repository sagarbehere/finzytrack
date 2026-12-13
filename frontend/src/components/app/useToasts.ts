// Toasts (ADR-0035; L8.M-15, L9-13; S0198, the owner's picks of 2026-12-01 on the toasts canvas: "All as
// recommended. Make sure the toast duration (D4) is tunable so we can reduce the duration to a lower value if 5s feels
// too long."). One store, app-wide (as useConfirm's), drawn by the one `ToastHost` through vue-sonner.
// - What stays: info and success close after TOAST_DURATION_MS (the one place the time is written: change it here);
//   errors, warnings, sticky toasts and toasts with an action stay until dismissed (D4b). One exception, by the owner
//   (2026-12-09, S0280 Q2, asked whether the saved toast with its Undo should stay: "Close after 5 s"): an info or
//   success toast with an action that says `timed` closes like one without (the window save's "Saved 3 transactions."
//   with Undo; Undo stays on Activity and ⌥Z). A timer waits while the
//   pointer is over the toasts, while focus is anywhere in them, and while a modal dialog is open (D6i), and then runs
//   its whole time again.
// - A repeat shows again (L8.M-15): the same tone, title, body and key while shown is replaced by a fresh toast with
//   its count (×N), so it is announced again and its timer starts again; after it closed it shows again from one. A
//   toast whose action is about one thing names that thing in its `key`, so two of them never merge (the saved
//   toast's Undo is keyed by its change; S0280 fix round 3, X1); an error's Try again repeats as ×N.
// - At most MAX_TOASTS at once; the next one closes the oldest (D2a, INV-10).
// - vue-sonner never times a toast (each lasts forever there; ours closes it). It keeps every id it was ever given in
//   a module history it never trims, so ids are reused: an id handed over is busy until the host sees vue-sonner's
//   item for it leave the page (vue-sonner adds a toast a tick later and removes a closed one a few frames and an
//   animation later; an id reused before that merges into the old item and never shows: S0198 verifier V2), and two
//   frames more, since the leaving item dismisses its id once more as it unmounts (S0270). A new
//   id is made only when none is free, so the history holds at most the most toasts drawn or leaving at once. In a
//   hidden window no frames run, so no item leaves: toasts are handed over only once it is shown again (S0302, BL-0477).
// - The bell (S0207, CAP-NOTIFY-PANEL): every toast is handed once to the one recorder (`setToastRecorder`, the
//   shell's), which makes its bell entry; a repeat of a toast on screen names the record it had, so the bell updates
//   that entry; the first press of the toast also marks its record read.
import { computed, markRaw, shallowRef, watch } from 'vue'
import { toast as sonner } from 'vue-sonner'

import { modalOpen } from './modalPresence'
import ToastCard from './ToastCard.vue'

/** How long an info or a success toast stays, in milliseconds. The only place it is written. */
export const TOAST_DURATION_MS = 5000
/** The most toasts on screen at once. */
export const MAX_TOASTS = 5

type ToastTone = 'info' | 'success' | 'warning' | 'error'

interface ToastFacts {
  code: string
  reference: string | null
}

/** A toast's bell entry, as the recorder made it. */
interface ToastRecord {
  readonly id: string
  /** Marks the entry read (the toast's first press). */
  read(): void
}

/** Makes the bell entry of a toast; `again` is the record of the toast on screen it repeats, if any. */
type ToastRecorder = (
  toast: { tone: ToastTone; title: string; body: string | undefined; facts: ToastFacts | undefined },
  again: ToastRecord | null,
) => ToastRecord

let recorder: ToastRecorder | null = null

/** The one recorder of the toasts' bell entries (the shell's), or null. */
export function setToastRecorder(next: ToastRecorder | null): void {
  recorder = next
}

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
  /** An info or success toast with an action that still closes after `TOAST_DURATION_MS` (the exception to D4b; owner,
   * 2026-12-09: "Close after 5 s", for the saved toast's Undo). An error or a warning stays whatever this says. */
  timed?: boolean
  /** Tells apart toasts with the same words (an error's code; the change a saved toast's Undo undoes); never shown. */
  key?: string
  /** The error's code and reference, for its bell entry's details; never shown on the toast. */
  facts?: ToastFacts
  /** Runs once, the first time the user presses the toast: a click in it, or its action or Dismiss (CAP-NOTIFY-TOASTS's
   * "click marks read", S0206: its bell entry is marked read). "Dismiss all" and a timed close are not a press. */
  onRead?: () => void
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
  /** The user pressed it (once; ToastCard calls it). */
  readonly read: () => void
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
  /** Handed over to a showing host's vue-sonner (it may draw it); false while held (no host, or the window hidden). */
  handed: boolean
  /** Its bell entry, if a recorder made one. */
  record: ToastRecord | null
}

/** Newest first. */
const live = shallowRef<readonly Live[]>([])
let serial = 0
/** Slot numbers, least recently used first. */
let slots: number[] = []
/** Ids handed to a host's vue-sonner whose item has not left the page yet. */
const busy = new Set<number>()

/** The toasts on screen, newest first. */
export const toastEntries = computed((): readonly ToastEntry[] => live.value.map((l) => l.entry))

const slotId = (slot: number) => `ft-toast-${String(slot)}`
const keyOf = (o: ToastOptions) => JSON.stringify([o.tone, o.title, o.body ?? '', o.key ?? ''])

/** Focus is somewhere in the toasts (the host reports it): every clock waits (D4b). */
const focused = shallowRef(false)

export function setToastsFocused(on: boolean): void {
  focused.value = on
}

/** Every clock waits while a modal dialog is open or focus is in the toasts. */
const held = computed(() => modalOpen.value || focused.value)

function paused(l: Live): boolean {
  return l.pauses.size > 0 || held.value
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
  // Only a toast vue-sonner was given is dismissed there: its dismiss lands frames later and would close whatever
  // then holds the id (a toast that reused it; S0198 verifier V2).
  if (l.handed) sonner.dismiss(slotId(l.slot))
  slots = [...slots.filter((s) => s !== l.slot), l.slot]
}

function once(run: (() => void) | undefined): () => void {
  let done = run === undefined
  return () => {
    if (done) return
    done = true
    run?.()
  }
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
  const free = slots.find((s) => !inUse.has(s) && !busy.has(s))
  const slot = free ?? slots.length
  slots = [...slots.filter((s) => s !== slot), slot]
  serial += 1
  const record =
    recorder?.(
      { tone: options.tone, title: options.title, body: options.body, facts: options.facts },
      repeated?.record ?? null,
    ) ?? null
  const onRead = options.onRead
  // an error or a warning stays whatever `timed` says (the last two terms)
  const sticky =
    options.sticky === true ||
    (options.action !== undefined && options.timed !== true) ||
    options.tone === 'error' ||
    options.tone === 'warning'
  const entry: ToastEntry = {
    id: `t${String(serial)}`,
    tone: options.tone,
    title: options.title,
    body: options.body,
    action: options.action,
    sticky,
    count: (repeated?.entry.count ?? 0) + 1,
    read: once(
      onRead === undefined && record === null
        ? undefined
        : () => {
            onRead?.()
            record?.read()
          },
    ),
  }
  const l: Live = {
    entry,
    key,
    slot,
    timed: !sticky,
    timer: undefined,
    pauses: new Set(),
    handed: false,
    record,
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
// S0302 (BL-0477): in a hidden window (a hidden tab, a minimized window) the browser runs no animation frames, so
// vue-sonner's items do not leave the page and their ids stay busy; a toast handed over then would take a new id each
// time (a recurring error, every repeat a fresh toast), and vue-sonner's history, never trimmed, would grow for as
// long as the window stays hidden (INV-10). So while the host reports the window hidden, toasts stay in the store
// (their clocks, repeats, cap and bell entries as ever) and are handed over, oldest first, once it is shown again:
// only the ids handed over before it was hidden can stay busy meanwhile (at most MAX_TOASTS). A toast raised in a
// hidden window is drawn, and announced, when the person can see it. Stated limit: a window that reports itself
// visible while its frames do not run keeps the old growth.
let pageShown = true

let queue: Live[] = []
let drawing = false

function handOver(l: Live): void {
  // only a showing host's toaster draws it (S0302 fix round 1, F1): with none, it is held, and the next host to show
  // hands it over (`redrawToasts` as it attaches, or `setToastsShown` when the window is shown)
  if (hostKeys === null) return
  busy.add(l.slot)
  l.handed = true
  sonner.custom(markRaw(ToastCard), {
    id: slotId(l.slot),
    testId: slotId(l.slot), // vue-sonner writes it as the item's data-testid: the host finds a drawn id by it
    duration: Infinity,
    dismissible: false,
    componentProps: { entry: l.entry },
  })
}

function drawNext(): void {
  // hidden meanwhile: what is left is handed over when the window is shown (`setToastsShown`)
  const next = pageShown ? queue.shift() : undefined
  if (next === undefined) {
    queue = []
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

/** The showing host reports whether the window is shown (`document.visibilityState`); true when no host reports. */
export function setToastsShown(shown: boolean): void {
  if (shown === pageShown) return
  pageShown = shown
  if (shown) for (const l of [...live.value].reverse()) if (!l.handed) draw(l)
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

/** A toast's clock waits while the pointer is over the toasts (vue-sonner's `isPaused`) or for another reason. */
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

watch(held, (now) => {
  for (const l of live.value) {
    if (now) stopClock(l)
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
  // a host that goes takes its toaster's items with it: what it was handed is held again for the next host (S0302 fix
  // round 1, F1: one taking over while the window is hidden draws them once it is shown)
  if (keys === null) for (const l of live.value) l.handed = false
  // `busy` is kept: vue-sonner sends a dismiss a frame after it is asked, to whatever toaster is listening then, so an
  // id freed when a host goes could be closed under a new one. Ids busy then stay busy (a host that goes is the app's
  // or the gallery's end, or a rare take-over), and new ids are made instead.
}

/** The host saw vue-sonner's item with this id leave the page: the id may be reused once the item's last dismiss has
 * landed. vue-sonner's item, as it unmounts, dismisses its id once more (`onBeforeUnmount` emits `removeToast`, whose
 * `ToastState.dismiss` publishes a frame later, and the toaster marks the id deleted a frame after that); a toast that
 * took the id in between was closed by it and never seen (S0270: the gallery's repeat flow, WebKit on a slow runner).
 * That dismiss was asked before the item left the page, so its frames run before ours: the id is free after two. While
 * frames do not run (a hidden window) the id stays busy; no toast is handed over meanwhile (`setToastsShown`, BL-0477). */
export function releaseToastId(id: string): void {
  const slot = slots.find((s) => slotId(s) === id)
  if (slot === undefined) return
  requestAnimationFrame(() => {
    requestAnimationFrame(() => {
      busy.delete(slot)
    })
  })
}

/** ⌥T / Alt+T: focus moves to the newest toast; false when there is none (or no host). */
export function focusToasts(): boolean {
  return hostKeys?.focusNewest() ?? false
}
