// [INV-33] The Tab order around AccountCombobox's popup (S0241 fix round 1, F1): inside the popup Tab moves between
// its own controls; from the last (first) one it leaves, and focus moves on from the field's button as if the popup had
// never opened. Must not pass: the last control reported as having a next one inside (Tab would then stay in the
// popup's layer); an element of a popup layer counted in the page's order.
import { afterAll, beforeAll, describe, expect, it } from 'vitest'

import { tabbableBeside, tabbableWithin } from '../../../../src/components/app/accounts/focusOrder'

// happy-dom lays nothing out: every element counts as drawn unless `hidden`
const saved = Object.getOwnPropertyDescriptor(Element.prototype, 'getClientRects')
beforeAll(() => {
  Object.defineProperty(Element.prototype, 'getClientRects', {
    configurable: true,
    value(this: Element) {
      return this.closest('[hidden]') === null ? [{}] : []
    },
  })
})
afterAll(() => {
  if (saved) Object.defineProperty(Element.prototype, 'getClientRects', saved)
})

function page() {
  document.body.innerHTML = `
    <input id="text">
    <button id="field">Any account</button>
    <button id="add">Filter</button>
    <button id="off" tabindex="-1">not a stop</button>
    <div data-slot="ft-popups">
      <div id="popup"><input id="search"><button id="retry">Try again</button><button hidden>gone</button></div>
    </div>`
  const el = (id: string) => document.getElementById(id) as HTMLElement
  return el
}

describe('tabbableWithin', () => {
  it('moves between the popup’s own controls and is null past its ends', () => {
    const el = page()
    const popup = el('popup')
    expect(tabbableWithin(popup, el('search'), 'after')).toBe(el('retry'))
    expect(tabbableWithin(popup, el('retry'), 'before')).toBe(el('search'))
    expect(tabbableWithin(popup, el('retry'), 'after')).toBeNull()
    expect(tabbableWithin(popup, el('search'), 'before')).toBeNull()
  })
  it('is null for an element outside the container', () => {
    const el = page()
    expect(tabbableWithin(el('popup'), el('field'), 'after')).toBeNull()
  })
})

describe('tabbableBeside', () => {
  it('gives the page’s next and previous stop from the field, leaving out the popup layer and non-stops', () => {
    const el = page()
    expect(tabbableBeside(el('field'), 'after')).toBe(el('add'))
    expect(tabbableBeside(el('field'), 'before')).toBe(el('text'))
    expect(tabbableBeside(el('add'), 'after')).toBeNull()
  })
})
