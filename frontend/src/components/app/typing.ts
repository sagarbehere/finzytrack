// Whether a key press comes from a field the user types in (INV-33): the shell's shortcuts (S0175) and the DataTable's
// keys (S0223) are silent there. One function for both (A-transactions.md Part B, B.1.5), moved here from the shell.

const NOT_TYPED = new Set(['checkbox', 'radio', 'button', 'submit', 'reset', 'range', 'color', 'file', 'image'])

/** Whether `target` is a field the user types in: a text-like input, a text area, a select, editable content, or an
 * element with a text role (a combobox, a text box). */
export function isTypingTarget(target: EventTarget | null): boolean {
  if (!(target instanceof Element)) return false
  if (target instanceof HTMLInputElement) return !NOT_TYPED.has(target.type)
  if (target instanceof HTMLTextAreaElement || target instanceof HTMLSelectElement) return true
  if (target instanceof HTMLElement && (target.isContentEditable || target.getAttribute('contenteditable') === 'true'))
    return true
  const role = target.getAttribute('role')
  return role === 'combobox' || role === 'textbox' || role === 'searchbox'
}

/** The key code a browser gives a key event that belongs to an IME composition. `keyCode` is deprecated, but WebKit
 * sends the key that starts a composition, and the Enter that ends one, with `isComposing` false and only this code to
 * tell it apart, so it is read through a plain type (the one place it is read; forms and the DataTable use it, S0237
 * verifier V5). */
const COMPOSING = 229
export const imeKey = (event: KeyboardEvent): boolean => (event as { readonly keyCode?: number }).keyCode === COMPOSING
