// Whether a modal dialog is open (S0198): ConfirmDialog, DialogShell and ErrorDialog (S0203), the only dialogs the app
// draws (the lint refuses the vendored dialog and Reka's dialog parts elsewhere; S0197), report while they are open. The toasts read it:
// their timers wait while a dialog is open (the owner's picks D4b and D6i, 2026-12-01), since the keyboard cannot
// reach a toast until the dialog closes. A count, so stacked dialogs (a discard question over a form) add up.
import { computed, onScopeDispose, shallowRef, watch, type Ref } from 'vue'

const open = shallowRef(0)

/** True while at least one modal dialog is open. */
export const modalOpen = computed(() => open.value > 0)

/** A dialog reports `isOpen` for as long as its scope lives; its count ends with the scope (an unmounted dialog). */
export function useModalPresence(isOpen: Readonly<Ref<boolean>>): void {
  let counted = false
  const set = (now: boolean) => {
    if (now === counted) return
    counted = now
    open.value += now ? 1 : -1
  }
  watch(isOpen, set, { immediate: true })
  onScopeDispose(() => {
    set(false)
  })
}

/** For a dialog's `interactOutside` (Reka): a press on a toast is not a press outside the dialog (D6i). It neither
 * closes a form dialog (nor asks to discard it) nor answers a question. The toasts' host carries `data-ft-toasts`. */
export function keepOpenForToasts(event: CustomEvent<{ originalEvent: Event }>): void {
  const target = event.detail.originalEvent.target
  if (target instanceof Element && target.closest('[data-ft-toasts]') !== null) event.preventDefault()
}
