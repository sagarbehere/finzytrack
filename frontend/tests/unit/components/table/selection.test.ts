// [L9-15] The DataTable's selection (S0223; A-transactions.md Part B, B.1.4 "Selection"), pure: by block, Space
// toggles, a range from the anchor on top of the earlier selection, "all matching" with exceptions, and the binding to
// the read it was made in (technical review T2).
import { describe, expect, it } from 'vitest'

import {
  clear,
  emptySelection,
  extend,
  isEmpty,
  isSelected,
  rebind,
  selectAllMatching,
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
