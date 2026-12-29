// Whether the last input was a key or a pointer (S0337): the Accounts tree shows a marker's detail while its row has
// keyboard focus (A-accounts.md Flow 2, "its detail, shown on focus"), never when a pointer press focused the row
// (a press opens it only on the marker itself, MR2-4). One pair of capture listeners on the document, added when the
// marker first mounts (`watchInput`), before any row of the tree can take focus, and kept for the window's life.
import { KEYS } from '../../components/app/keyActions'
import { pressIs } from '../../components/app/keyGroups'

let keyed = false
let escaped = false
let listening = false

/** Start listening (idempotent). */
export function watchInput(): void {
  if (listening || typeof document === 'undefined') return
  listening = true
  document.addEventListener(
    'keydown',
    (e: KeyboardEvent) => {
      keyed = true
      // Esc is the same key on every system: no platform to ask
      escaped = pressIs(KEYS.layer.close, e, false)
    },
    { capture: true },
  )
  document.addEventListener(
    'pointerdown',
    () => {
      keyed = false
    },
    { capture: true },
  )
}

/** True when the newest input was a key press (none yet: false). */
export function lastInputWasKey(): boolean {
  watchInput()
  return keyed
}

/** True when the newest input was Esc: focus coming back to a row from a popup it closed (the row's marker detail is
 * not shown again then; S0337). */
export function lastKeyWasEscape(): boolean {
  watchInput()
  return keyed && escaped
}
