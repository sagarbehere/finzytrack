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
// changes as the virtualizer then measures), which undid an End pressed right after opening (WebKit and Chromium). The hold ends at the user's next act: any
// key (`cancelEnd`, from the popup), what was typed or the options changing, a wheel or a pointer on the list, the list
// leaving.
import { injectListboxRootContext } from 'reka-ui'
import { nextTick, onBeforeUnmount, watch } from 'vue'

const props = defineProps<{ watchKey: string; count: number; scroller: HTMLElement | null }>()
const listbox = injectListboxRootContext()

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
      listbox.onLeave(new Event('leave'))
      return
    }
    // nothing typed: nothing is highlighted until ↓ (Enter on an untouched list picks nothing)
    if (key === '' || (!typed && before.any)) return
    const list = props.scroller
    if (list !== null) list.scrollTo({ top: 0 })
    await nextTick()
    // the virtualizer draws the new options in the next frame
    requestAnimationFrame(() => {
      listbox.highlightFirstItem()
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
    else if (listbox.highlightedElement.value !== el) listbox.changeHighlight(el, true, false)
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
defineExpose({ toEnd, cancelEnd })
</script>

<template>
  <slot />
</template>
