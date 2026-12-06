// The Tab order around an element (S0241): a popup drawn in the popup layer sits elsewhere in the page, so Tab from
// inside it would go wherever the layer is; AccountCombobox moves focus on from its button instead, to the element Tab
// or Shift+Tab would reach from there, once Tab has passed the popup's own controls ("Try again", fix round 1, F1:
// `tabbableWithin`). Elements inside a popup layer are not counted. Stated limit: the order is the
// page's order of focusable elements with a tab index of 0 or none (a positive `tabindex` is not ordered first; the
// app sets none).
const FOCUSABLE = [
  'a[href]',
  'button:not([disabled])',
  'input:not([disabled]):not([type="hidden"])',
  'select:not([disabled])',
  'textarea:not([disabled])',
  '[tabindex]',
].join(',')

function reachable(el: HTMLElement): boolean {
  if (el.tabIndex < 0 || el.closest('[inert],[hidden],[aria-hidden="true"]') !== null) return false
  return el.getClientRects().length > 0
}
function tabbable(el: HTMLElement): boolean {
  return el.closest('[data-slot="ft-popups"]') === null && reachable(el)
}

/** The control Tab (`after`) or Shift+Tab (`before`) reaches from `from` inside `container`, or null when `from` is
 * the container's last (first) one: Tab then leaves the container. */
export function tabbableWithin(
  container: HTMLElement,
  from: HTMLElement,
  side: 'after' | 'before',
): HTMLElement | null {
  const all = [...container.querySelectorAll<HTMLElement>(FOCUSABLE)].filter((el) => el === from || reachable(el))
  const at = all.indexOf(from)
  if (at === -1) return null
  return (side === 'after' ? all[at + 1] : all[at - 1]) ?? null
}

/** The element Tab (`after`) or Shift+Tab (`before`) reaches from `from`, or null at the end of the page. */
export function tabbableBeside(from: HTMLElement, side: 'after' | 'before'): HTMLElement | null {
  const all = [...from.ownerDocument.querySelectorAll<HTMLElement>(FOCUSABLE)].filter(
    (el) => el === from || tabbable(el),
  )
  const at = all.indexOf(from)
  if (at === -1) return null
  return (side === 'after' ? all[at + 1] : all[at - 1]) ?? null
}
