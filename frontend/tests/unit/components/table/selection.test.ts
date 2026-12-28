// [L9-15] The DataTable's selection (S0223; A-transactions.md Part B, B.1.4 "Selection"), pure: by block, Space
// toggles, a range from the anchor on top of the earlier selection, "all matching" with exceptions, and the binding to
// the read it was made in (technical review T2).
import { describe, expect, it } from 'vitest'

import {
  clear,
  emptySelection,
  extend,
  headerPress,
  headerState,
  isEmpty,
  isSelected,
  keepLoaded,
  rebind,
  selectAllMatching,
  selectLoaded,
  selectedCount,
  toggle,
} from '../../../../src/components/app/table/selection'

const ORDER = ['a', 'b', 'c', 'd', 'e', 'f']
const chosen = (s: ReturnType<typeof emptySelection>) => ORDER.filter((id) => isSelected(s, id))

describe('selection by block', () => {
  it('Space toggles one block on and off', () => {
    let s = toggle(emptySelection('r1'), 'b')
    expect(chosen(s)).toEqual(['b'])
    s = toggle(s, 'b')
    expect(chosen(s)).toEqual([])
    expect(isEmpty(s, 6)).toBe(true)
  })
  it('a range from the anchor is added to what was selected before it, and shrinks back', () => {
    let s = toggle(emptySelection('r1'), 'a')
    s = toggle(s, 'c') // the anchor is c now
    s = extend(s, ORDER, 'c', 'd')
    s = extend(s, ORDER, 'd', 'e')
    expect(chosen(s)).toEqual(['a', 'c', 'd', 'e'])
    s = extend(s, ORDER, 'e', 'd')
    expect(chosen(s)).toEqual(['a', 'c', 'd'])
    s = extend(s, ORDER, 'd', 'b') // across the anchor, upwards
    expect(chosen(s)).toEqual(['a', 'b', 'c'])
  })
  it('with no anchor, a range starts at the block the move starts from', () => {
    const s = extend(emptySelection('r1'), ORDER, 'b', 'c')
    expect(chosen(s)).toEqual(['b', 'c'])
  })
  it('an id the loaded order does not hold changes nothing', () => {
    const s = toggle(emptySelection('r1'), 'a')
    expect(extend(s, ORDER, 'a', 'zz')).toBe(s)
  })
  it('"all matching" counts the read’s total less its exceptions', () => {
    let s = selectAllMatching('r1')
    expect(selectedCount(s, 4213)).toBe(4213)
    s = toggle(s, 'b')
    expect(isSelected(s, 'b')).toBe(false)
    expect(selectedCount(s, 4213)).toBe(4212)
    expect(selectedCount(s, null)).toBeNull()
    s = extend(s, ORDER, 'a', 'c')
    expect(isSelected(s, 'b')).toBe(true)
    expect(isEmpty(clear(s), 4213)).toBe(true)
  })
})

describe('must not pass (T2): a selection outlives the read it was made in', () => {
  it('another read key clears it and says so', () => {
    const s = toggle(emptySelection('filter=a'), 'b')
    const { selection, cleared } = rebind(s, 'filter=b')
    expect(cleared).toBe(true)
    expect(chosen(selection)).toEqual([])
    expect(selection.readKey).toBe('filter=b')
  })
  it('"all matching" is cleared too', () => {
    const { selection, cleared } = rebind(selectAllMatching('sort=date'), 'sort=amount')
    expect(cleared).toBe(true)
    expect(selection.all).toBe(false)
  })
  it('the same read keeps it; an empty selection is cleared silently', () => {
    const s = toggle(emptySelection('r1'), 'b')
    expect(rebind(s, 'r1')).toEqual({ selection: s, cleared: false })
    expect(rebind(emptySelection('r1'), 'r2').cleared).toBe(false)
  })
})

describe('S0233: the header checkbox and ⌘A (v0.3 inventory 5.2)', () => {
  const LOADED = ['b', 'c', 'd']
  it('selectLoaded adds every loaded block to the selection, keeping what was selected elsewhere', () => {
    const s = selectLoaded(toggle(emptySelection('r1'), 'f'), LOADED)
    expect(chosen(s)).toEqual(['b', 'c', 'd', 'f'])
    expect(s.readKey).toBe('r1')
  })
  it('under "all matching" it takes the loaded blocks out of the exceptions', () => {
    let s = toggle(toggle(selectAllMatching('r1'), 'c'), 'e')
    s = selectLoaded(s, LOADED)
    expect(isSelected(s, 'c')).toBe(true)
    expect(isSelected(s, 'e')).toBe(false)
  })
  it('the header shows all, some (the dash) or none', () => {
    expect(headerState(emptySelection('r1'), LOADED)).toBe('none')
    expect(headerState(toggle(emptySelection('r1'), 'c'), LOADED)).toBe('some')
    expect(headerState(toggle(emptySelection('r1'), 'f'), LOADED)).toBe('some') // selected, but not loaded
    expect(headerState(selectLoaded(emptySelection('r1'), LOADED), LOADED)).toBe('all')
    expect(headerState(selectAllMatching('r1'), LOADED)).toBe('all')
    expect(headerState(emptySelection('r1'), [])).toBe('none')
  })
  it('a press selects every loaded block, or clears the selection when every one already is', () => {
    let s = headerPress(toggle(emptySelection('r1'), 'c'), LOADED)
    expect(chosen(s)).toEqual(['b', 'c', 'd'])
    s = headerPress(s, LOADED)
    expect(chosen(s)).toEqual([])
    expect(headerPress(selectAllMatching('r1'), LOADED).all).toBe(false)
  })
})

describe('must not pass (S0233): the header checkbox', () => {
  it('a press with every loaded block selected keeps them selected', () => {
    const s = selectLoaded(emptySelection('r1'), ['a', 'b'])
    expect(isEmpty(headerPress(s, ['a', 'b']), 6)).toBe(true)
  })
  it('an empty table never shows all, even under "all matching"', () => {
    expect(headerState(selectAllMatching('r1'), [])).toBe('none')
  })
})

describe('S1045 V1: after the ledger changed, only loaded blocks stay selected', () => {
  it('a selected block the re-read no longer has is let go and counted', () => {
    const s = toggle(toggle(emptySelection('r1'), 'a'), 'b')
    const { selection, dropped } = keepLoaded(s, ['b', 'c'])
    expect(dropped).toBe(1)
    expect(chosen(selection)).toEqual(['b'])
    expect(selectedCount(selection, 2)).toBe(1)
    // a range from the kept anchor still works on what is left
    expect(chosen(extend(selection, ['b', 'c'], 'b', 'c'))).toEqual(['b', 'c'])
  })
  it('nothing let go: the same selection', () => {
    const s = toggle(emptySelection('r1'), 'b')
    expect(keepLoaded(s, ['b', 'c'])).toEqual({ selection: s, dropped: 0 })
    const all = toggle(selectAllMatching('r1'), 'b')
    expect(keepLoaded(all, ['b', 'c'])).toEqual({ selection: all, dropped: 0 })
  })
  it('"all matching" with a row taken out that is no longer loaded is cleared, never widened', () => {
    const all = toggle(selectAllMatching('r1'), 'gone')
    const { selection, dropped } = keepLoaded(all, ['b', 'c'])
    expect(dropped).toBe(1)
    expect(isSelected(selection, 'gone')).toBe(false)
    expect(isEmpty(selection, 2)).toBe(true)
  })
})
