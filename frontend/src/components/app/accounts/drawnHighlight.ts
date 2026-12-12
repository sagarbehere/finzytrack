// The option the account field's search box names as active (`aria-activedescendant`; S0302, BL-0506, INV-18,
// INV-33). Reka's search box names the element its listbox last highlighted, and keeps naming it after a scroll (a
// wheel, or any scroll) has taken it out of the virtualizer's drawn window: an id no longer in the page, which axe
// flags. Reka itself already treats such a highlight as gone (Enter picks nothing; the option drawn again is a new
// element, not highlighted), so the box names only an option that is drawn and highlighted, read from the page after
// Reka and `HighlightFirst` have acted: this never moves the highlight or its hold (S0287), it only says which one is
// drawn. With none drawn, it names none; ↓ then highlights the first option drawn (Reka's own rule).
import { shallowRef, watch, type Ref } from 'vue'

/** The id of the option drawn in `list` that is highlighted (`data-highlighted`), or undefined; kept current as the
 * list draws, removes or highlights options. */
export function useDrawnHighlight(list: Readonly<Ref<HTMLElement | null>>): Readonly<Ref<string | undefined>> {
  const active = shallowRef<string | undefined>(undefined)
  const look = (el: HTMLElement | null): void => {
    const option = el?.querySelector<HTMLElement>('[role="option"][data-highlighted]') ?? null
    active.value = option === null || option.id === '' ? undefined : option.id
  }
  watch(
    list,
    (el, _old, onCleanup) => {
      look(el)
      if (el === null) return
      const drawn = new MutationObserver(() => {
        look(el)
      })
      drawn.observe(el, { childList: true, subtree: true, attributes: true, attributeFilter: ['data-highlighted'] })
      onCleanup(() => {
        drawn.disconnect()
      })
    },
    { immediate: true },
  )
  return active
}
