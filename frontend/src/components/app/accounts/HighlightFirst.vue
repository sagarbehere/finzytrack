<script setup lang="ts">
// Inside an AccountCombobox's list: whenever `watchKey` changes (what was typed), and when the options arrive after
// text was typed while they loaded, the list scrolls back to its top and its first option is highlighted, so Enter
// picks the first match (as v0.3's picker did) and ↓ moves on from it. With no option (nothing matches) the highlight is
// cleared, so Enter picks nothing (INV-15) and the search box names no option that is gone. Reka highlights the first
// option on each input itself, but not when the options arrive after the text was typed, and it never clears a
// highlight whose option is gone (fix round 1: the comment said Reka never highlights on typing, which was wrong).
// `toEnd('first' | 'last')` (S0245; Home and End, B.1.9): scrolls the list to that end and highlights that end's
// option once the virtualizer has drawn it. Reka's own Home and End highlight the last option drawn one frame after
// asking the virtualizer to scroll, which in a list longer than the drawn window is often a middle one.
import { injectListboxRootContext } from 'reka-ui'
import { nextTick, watch } from 'vue'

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

/** How many frames `toEnd` waits for the virtualizer to draw the end's option. */
const END_FRAMES = 10

function toEnd(which: 'first' | 'last'): void {
  const list = props.scroller
  if (list === null || props.count === 0) return
  const index = which === 'first' ? 0 : props.count - 1
  list.scrollTop = which === 'first' ? 0 : list.scrollHeight
  let frames = 0
  const look = () => {
    const el = list.querySelector<HTMLElement>(`[role="option"][data-index="${String(index)}"]`)
    if (el !== null) listbox.changeHighlight(el, true, false)
    else if ((frames += 1) < END_FRAMES) requestAnimationFrame(look)
  }
  requestAnimationFrame(look)
}
defineExpose({ toEnd })
</script>

<template>
  <slot />
</template>
