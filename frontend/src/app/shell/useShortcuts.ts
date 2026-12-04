// The shell's one key listener (INV-33; S0175): every key press on the window is read once, turned into the shell's
// action by the pure keymap (`shortcutFor`), and run; a matched press is not passed on to the browser (its own ⌘[ or
// ⌘O). One listener, added while the shell is mounted (L8-29: no second listener per screen).
import { onBeforeUnmount, onMounted } from 'vue'

import { isTypingTarget } from '../../components/app/typing'
import { shortcutFor, type ShortcutAction } from './keymap'

const LAYER = '[role="dialog"], [role="alertdialog"], [role="menu"]'

/** Whether the key belongs to a dialog or menu: its target is inside one, or one is open anywhere in the document
 * (L8-29, S0197): a click on a dialog's text moves focus to `body`, and the page's shortcuts and Esc must still not
 * reach the shell under an open dialog. Reka marks an open layer `data-state="open"`. */
function inDialog(target: EventTarget | null): boolean {
  if (target instanceof Element && target.closest(LAYER) !== null) return true
  return document.querySelector(`:is(${LAYER})[data-state="open"]`) !== null
}

export function useShortcuts(apple: boolean, run: (action: ShortcutAction) => void): void {
  const onKey = (e: KeyboardEvent) => {
    if (e.defaultPrevented || e.isComposing) return
    const action = shortcutFor(
      {
        key: e.key,
        code: e.code,
        metaKey: e.metaKey,
        ctrlKey: e.ctrlKey,
        altKey: e.altKey,
        shiftKey: e.shiftKey,
        inField: isTypingTarget(e.target),
        inDialog: inDialog(e.target),
      },
      apple,
    )
    if (action === null) return
    // Esc is never claimed (S0195): a menu, popover or dialog that listens on the window after us still closes on it.
    if (action.kind !== 'escape') e.preventDefault()
    run(action)
  }
  onMounted(() => {
    window.addEventListener('keydown', onKey)
  })
  onBeforeUnmount(() => {
    window.removeEventListener('keydown', onKey)
  })
}
