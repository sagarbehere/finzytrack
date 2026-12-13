<script setup lang="ts">
// The one place toasts are drawn (ADR-0035; L9-13, L9.M-2; S0198): mounted once in the app shell, outside the main
// region and the dialogs' portal (and once in the dev gallery, a separate app); a second host draws nothing. It is
// vue-sonner's toaster as the owner picked it (2026-12-01): bottom right (D1a), a collapsed stack that opens on hover,
// on focus and with the key (D2a), at most five, "Dismiss all (N)" under the stack from two toasts on.
// Over a modal dialog (D6i): Reka hides everything outside the dialog from assistive technology except elements that
// carry `aria-live` when it opens, so this wrapper carries `aria-live="off"` (it announces nothing itself; the toaster
// inside it is the polite live region) and is always in the page; Reka also sets `pointer-events: none` on the body,
// so the wrapper sets them back for the toasts; and ConfirmDialog, DialogShell and ErrorDialog ignore an outside click on a toast.
// The keyboard (D5a): ⌥T / Alt+T (the shell's keymap, which keeps it silent in fields and under a dialog) focuses the
// newest toast; Tab moves through each toast's action and Dismiss, then the next toast, then "Dismiss all"; Esc, a
// press of a toast's button, or the last toast closing under focus gives focus back to where it was. vue-sonner's own
// key is switched off: its `hotkey` is the label alone, which never matches a key, and names the key in the region.
import 'vue-sonner/style.css'

import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import { Button } from '../ui/button'
import { KEYS } from './keyActions'
import { keysText, pressIs } from './keyGroups'
import { Toaster } from '../ui/sonner'
import {
  claimToastHost,
  dismissAllToasts,
  isShowingToastHost,
  MAX_TOASTS,
  redrawToasts,
  releaseToastHost,
  releaseToastId,
  setToastHostKeys,
  setToastsFocused,
  setToastsShown,
  toastEntries,
} from './useToasts'

/** ⌥T on Apple systems, Alt+T elsewhere (the region's name says which). */
const props = defineProps<{ apple: boolean }>()

const id = Symbol('ToastHost')
claimToastHost(id)
const owner = computed(() => isShowingToastHost(id))

const KEY_LABEL = computed(() => keysText(KEYS.shell.toasts, props.apple))
const count = computed(() => toastEntries.value.length)
/** The stack stays open while focus is inside it. */
const focusInside = ref(false)
const root = ref<HTMLElement | null>(null)
/** Where focus was when the key brought it here; it goes back there. */
let cameFrom: HTMLElement | null = null

function giveBack(): void {
  const el = cameFrom
  cameFrom = null
  if (el?.isConnected === true) el.focus()
}

/** Esc leaves the toasts: back to where focus came from, or, when it came by Tab or a click, to the page's main region
 * (the shell's `#main`, which takes focus), else nowhere in the toasts (S0198 verifier Q3). */
function leave(): void {
  const back = cameFrom
  cameFrom = null
  // where focus came from, if it is still in the page (S0198 verifier round 2, Q), else the main region
  if (back?.isConnected === true) back.focus()
  else document.querySelector<HTMLElement>('main#main, main')?.focus()
  const active = document.activeElement
  if (active instanceof HTMLElement && root.value?.contains(active) === true) active.blur()
}

/** vue-sonner's items leaving the page free their ids for reuse (the store's `releaseToastId`; S0198 verifier V2). */
const removals = new MutationObserver((records) => {
  for (const r of records)
    for (const node of r.removedNodes) {
      const id = node instanceof HTMLElement ? node.dataset['testid'] : undefined
      if (id !== undefined) releaseToastId(id)
    }
  recheck() // WebKit fires no focusout when a focused item is removed (S0198 verifier round 2, F1)
})

/** Whether focus is in the toasts is read from the page, never kept from focus events alone: WebKit fires no
 * focusout when the focused element is removed, so a kept flag would hold every timer for good (S0198 verifier round
 * 2, F1). Run after every focus change in the toasts and every removal of one of their items. */
function recheck(): void {
  const active = document.activeElement
  const inside = active !== null && root.value?.contains(active) === true
  focusInside.value = inside
  setToastsFocused(inside)
  // focus fell to the page because the focused toast went away: back to where it came from
  if (!inside && (active === null || active === document.body)) giveBack()
}

function focusNewest(): boolean {
  if (count.value === 0 || root.value === null) return false
  const active = document.activeElement
  if (active instanceof HTMLElement && !root.value.contains(active)) cameFrom = active
  focusInside.value = true
  void nextTick(() => {
    root.value?.querySelector<HTMLElement>('[data-sonner-toast][data-index="0"]')?.focus()
  })
  return true
}

function onKeydown(e: KeyboardEvent): void {
  if (!pressIs(KEYS.messages.leave, e, props.apple)) return
  e.preventDefault()
  e.stopPropagation()
  leave()
}

// Every toast's clock waits while focus is anywhere in them (D4b; S0198 verifier V1).
function onFocusIn(): void {
  recheck()
}

function onFocusOut(e: FocusEvent): void {
  const next = e.relatedTarget
  if (next instanceof Node) {
    if (root.value?.contains(next) === true) return // focus moves within the toasts
    cameFrom = null // moved on with Tab or a click
    focusInside.value = false
    setToastsFocused(false)
    return
  }
  // Focus goes nowhere we are told of: read the page once focus has settled. Not a microtask: one runs inside the
  // browser's focus change, while the page still says `body`, and would send focus back mid-Tab.
  setTimeout(recheck, 0)
}

/** A press of any button in the toasts (an action, Dismiss, Dismiss all) gives focus back, once the press ran. */
function onClick(e: MouseEvent): void {
  if (e.target instanceof Element && e.target.closest('button') !== null && cameFrom !== null) giveBack()
}

/** A hidden window runs no animation frames, so vue-sonner's items cannot leave it: the store hands toasts over only
 * while the window is shown (`setToastsShown`; S0302, BL-0477). */
function onVisibility(): void {
  setToastsShown(document.visibilityState !== 'hidden')
}

/** The mark ConfirmDialog, DialogShell and ErrorDialog look for: a press inside it is not an outside click (modalPresence.ts). */
const HOST_MARK = { 'data-ft-toasts': '' }

// The wrapper's listeners are delegated from the toasts' own buttons and items (the wrapper itself is no control).
// They and the key are this host's while it is the one showing toasts; a second host takes over when the first goes.
const LISTENERS = { keydown: onKeydown, focusin: onFocusIn, focusout: onFocusOut, click: onClick } as const
let attached: HTMLElement | null = null
function attach(el: HTMLElement | null): void {
  if (el === attached) return
  for (const [type, fn] of Object.entries(LISTENERS)) attached?.removeEventListener(type, fn as EventListener)
  if (attached !== null) {
    removals.disconnect()
    setToastHostKeys(null)
    setToastsFocused(false)
    document.removeEventListener('visibilitychange', onVisibility)
    setToastsShown(true)
  }
  attached = el
  if (el === null) return
  for (const [type, fn] of Object.entries(LISTENERS)) el.addEventListener(type, fn as EventListener)
  removals.observe(el, { childList: true, subtree: true })
  setToastHostKeys({ focusNewest })
  document.addEventListener('visibilitychange', onVisibility)
  onVisibility()
  redrawToasts()
}
watch(
  [owner, root],
  () => {
    attach(owner.value ? root.value : null)
  },
  { flush: 'post' },
)
onMounted(() => {
  attach(owner.value ? root.value : null)
})
onBeforeUnmount(() => {
  attach(null)
  releaseToastHost(id)
})

const offset = computed(() => ({ right: 24, bottom: count.value >= 2 ? 64 : 24 }))
</script>

<template>
  <div v-if="owner" ref="root" v-bind="HOST_MARK" aria-live="off" class="pointer-events-auto">
    <Toaster
      position="bottom-right"
      container-aria-label="Messages"
      :hotkey="[KEY_LABEL]"
      :visible-toasts="MAX_TOASTS"
      :expand="focusInside"
      :offset="offset"
    />
    <Button
      v-if="count >= 2"
      variant="outline"
      size="sm"
      class="bg-card shadow-card fixed right-6 bottom-6 z-60"
      @click="dismissAllToasts()"
      >Dismiss all ({{ count }})</Button
    >
  </div>
</template>
