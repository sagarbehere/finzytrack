<script setup lang="ts">
// Inside an AccountCombobox's list: whenever `watchKey` changes (what was typed), and when the options arrive after
// text was typed while they loaded, the list scrolls back to its top and its first option is highlighted, so Enter
// picks the first match (as v0.3's picker did) and ↓ moves on from it. With no option (nothing matches) the highlight is
// cleared, so Enter picks nothing (INV-15) and the search box names no option that is gone. Reka highlights the first
// option on each input itself, but not when the options arrive after the text was typed, and it never clears a
// highlight whose option is gone (fix round 1: the comment said Reka never highlights on typing, which was wrong).
// `toEnd('first' | 'last')` (S0245; Home and End, B.1.9): scrolls the list to that end and highlights that end's
// option once the virtualizer has drawn it. Reka's own Home and End highlight the last option drawn one frame after
// asking the virtualizer to scroll, which in a list longer than the drawn window is often a middle one. It is keyed
// to the list's state, never to a time or a frame count (fix round 1, F1): each change the list sees (a scroll, an
// option drawn or removed, its height) looks again: while the end's option is not drawn, the list is scrolled to that
// end again; once it is, it is highlighted again whenever something else moved the highlight. Both are needed: as the
// popup opens, Reka scrolls the list back to its top, or highlights the first option drawn a frame later (and the list
// changes as the virtualizer then measures), which undid an End pressed right after opening (WebKit and Chromium). This
// watching ends at the user's next act: any key (`cancelEnd`, from the popup), what was typed or the number of options
// changing, a wheel or a pointer on the list, the list leaving; the end it highlighted then stays held (below).
// The hold (S0287; CI on 4e785d5c): the highlight the user's last ↑/↓ or Home/End left, or none while nothing is typed
// (as the popup opens, or once the search is emptied), stays until the user's next act: any key (`release`, from the
// popup, before Reka sees it) or a pointer on the list (a move, a press, a wheel). Then what was typed highlights the
// first match (above); nothing matching, or the search emptied, holds none. Options that change by themselves (a read
// arriving) leave the hold as it is, except when they first arrive with text already typed (the reset above). Reka
// highlights the selected or first option as the popup opens by Enter, Space or a click, and the first match on
// typing, and part of each lands a frame later (its virtualizer's `requestAnimationFrame` after a synthetic PageUp),
// as does our own reset above; on a page that draws late, that undid a ↓ already pressed (the highlight jumped back to
// the top) and broke "nothing typed, nothing highlighted". While holding, any other change of the highlight is put back
// in the same task, before the page draws; our reset is skipped once the user has moved. A guard: if the held option is
// no longer drawn when another highlight comes, the hold lets go rather than put back an option that is gone (no flow
// was found that reaches it outside a Home or End, whose own watching draws and highlights the end again; S0287
// verifier F1).
import { injectListboxRootContext } from 'reka-ui'
import { nextTick, onBeforeUnmount, watch } from 'vue'

const props = defineProps<{ watchKey: string; count: number; scroller: HTMLElement | null }>()
const listbox = injectListboxRootContext()

/** What is held: an option, or `null` for "none"; `free` while no hold is in force (a user act is under way, or after
 * a pointer on the list). */
let held: HTMLElement | null | 'free' = 'free'

/** Holds `el` (an option, or `null` for none) until the user's next act (the module's comment). */
function hold(el: HTMLElement | null): void {
  held = el
}
/** Ends the hold: a user act is under way (a key, from the popup's capture phase; a pointer on the list). */
function release(): void {
  held = 'free'
}
/** After Reka has handled the user's ↑ or ↓ (the popup's bubble phase): holds where it left the highlight. */
function holdCurrent(): void {
  hold(listbox.highlightedElement.value ?? null)
}
// a change while holding came from no act of the user's: put the held one back, in the same task
watch(
  () => listbox.highlightedElement.value,
  (now) => {
    const want = held
    if (want === 'free' || now === want) return
    if (want !== null && !want.isConnected) {
      release()
      return
    }
    queueMicrotask(() => {
      if (held !== want || listbox.highlightedElement.value === want) return
      if (want === null) listbox.onLeave(new Event('leave'))
      else listbox.changeHighlight(want, true, false)
    })
  },
  { flush: 'sync' },
)
// a pointer on the list is the user's act (hovering highlights an option): it ends the hold
const pointer = ['pointermove', 'pointerdown', 'wheel'] as const
watch(
  () => props.scroller,
  (list, _old, onCleanup) => {
    if (list === null) return
    for (const type of pointer) list.addEventListener(type, release, { capture: true, passive: true })
    onCleanup(() => {
      for (const type of pointer) list.removeEventListener(type, release, { capture: true })
    })
  },
  { immediate: true },
)

// on what was typed changing, and when the options first arrive with text already typed (typed while they loaded)
let last: { readonly key: string; readonly any: boolean } | null = null
watch(
  [() => props.watchKey, () => props.count > 0],
  async ([key, any]) => {
    const before = last
    last = { key, any }
    const typed = before === null || key !== before.key
    // nothing matches: no option stays highlighted (Reka would keep pointing at one no longer drawn)
    if (!any) {
      hold(null)
      listbox.onLeave(new Event('leave'))
      return
    }
    // nothing typed: nothing is highlighted until ↓ (Enter on an untouched list picks nothing); Reka's own highlight
    // as the popup opens, or on emptying the search, is put back to none (the hold)
    if (key === '') {
      hold(null)
      return
    }
    if (!typed && before.any) return
    // what was typed is the user's act: Reka's first-match highlight and ours stand, until the user moves
    release()
    const list = props.scroller
    if (list !== null) list.scrollTo({ top: 0 })
    await nextTick()
    // the virtualizer draws the new options in the next frame; a ↑/↓ pressed before then is kept (the hold)
    requestAnimationFrame(() => {
      if (held === 'free') listbox.highlightFirstItem()
    })
  },
  { immediate: true },
)

/** The `toEnd` in progress: ending it stops its watching. */
let waiting: (() => void) | null = null

/** Ends a `toEnd` in progress (another key, or anything else of the user's that moves the list or its highlight). */
function cancelEnd(): void {
  const stop = waiting
  waiting = null
  stop?.()
}

/** Goes to that end of `list` (the caller's scroll element, as drawn when the key came) and holds the highlight there
 * until the user's next act (see the module's comment). */
function toEnd(which: 'first' | 'last', list: HTMLElement): void {
  cancelEnd()
  if (props.count === 0) return
  const index = which === 'first' ? 0 : props.count - 1
  const look = () => {
    if (!list.isConnected) {
      cancelEnd()
      return
    }
    const el = list.querySelector<HTMLElement>(`[role="option"][data-index="${String(index)}"]`)
    if (el === null) list.scrollTop = which === 'first' ? 0 : list.scrollHeight
    else {
      // the end is the user's choice: held, so a late highlight from Reka does not undo it
      release()
      if (listbox.highlightedElement.value !== el) listbox.changeHighlight(el, true, false)
      hold(el)
    }
  }
  const drawn = new MutationObserver(look)
  drawn.observe(list, { childList: true, subtree: true, attributes: true, attributeFilter: ['style', 'data-index'] })
  const user = ['wheel', 'pointerdown', 'pointermove'] as const
  list.addEventListener('scroll', look)
  for (const type of user) list.addEventListener(type, cancelEnd, { passive: true })
  waiting = () => {
    drawn.disconnect()
    list.removeEventListener('scroll', look)
    for (const type of user) list.removeEventListener(type, cancelEnd)
  }
  look()
}
// what was typed or the options changing ends a wait (its option may be gone); so does the list leaving
watch([() => props.watchKey, () => props.count], cancelEnd)
onBeforeUnmount(cancelEnd)
defineExpose({ toEnd, cancelEnd, release, holdCurrent })
</script>

<template>
  <slot />
</template>
