// [INV-33] [L9-15] The neighbour rule (S0224; A-transactions.md Part B, B.1.5, B.1.16 Q2): when the active block leaves
// the data, the page's remapped id if the data has it, else the block now at the old index, else the last one.
import { describe, expect, it } from 'vitest'

import { restoreTarget } from '../../../../src/components/app/table/focusRestore'

const ids = (...xs: string[]) => xs

describe('restoreTarget', () => {
  it('keeps the active id while the data still has it, wherever it moved', () => {
    expect(restoreTarget(ids('a', 'b', 'c'), ids('c', 'b', 'a'), 'b', null)).toBe('b')
  })
  it('takes the block now at the old index', () => {
    expect(restoreTarget(ids('a', 'b', 'c', 'd'), ids('a', 'c', 'd'), 'b', null)).toBe('c')
  })
  it('takes the last block when the old index is past the end', () => {
    expect(restoreTarget(ids('a', 'b', 'c'), ids('a', 'b'), 'c', null)).toBe('b')
    expect(restoreTarget(ids('a', 'b', 'c', 'd'), ids('a'), 'd', null)).toBe('a')
  })
  it('takes the remapped id when the new data has it (a save that rewrote the id)', () => {
    expect(restoreTarget(ids('a', 'b', 'c'), ids('a', 'B2', 'c'), 'b', 'B2')).toBe('B2')
    expect(restoreTarget(ids('a', 'b', 'c'), ids('B2', 'a', 'c'), 'b', 'B2')).toBe('B2')
  })
  it('falls back to the neighbour when the remapped id is not in the data', () => {
    expect(restoreTarget(ids('a', 'b', 'c'), ids('a', 'c'), 'b', 'zz')).toBe('c')
  })
  it('gives none when nothing is left, or nothing was active', () => {
    expect(restoreTarget(ids('a'), ids(), 'a', null)).toBeNull()
    expect(restoreTarget(ids('a', 'b'), ids('c'), null, null)).toBeNull()
  })
  it('an active id the old data did not hold has no place to keep: none', () => {
    expect(restoreTarget(ids('a', 'b'), ids('a', 'c'), 'x', null)).toBeNull()
  })

  describe('must not pass', () => {
    it('the first block instead of the neighbour', () => {
      expect(restoreTarget(ids('a', 'b', 'c', 'd', 'e'), ids('a', 'b', 'd', 'e'), 'c', null)).not.toBe('a')
      expect(restoreTarget(ids('a', 'b', 'c', 'd', 'e'), ids('a', 'b', 'd', 'e'), 'c', null)).toBe('d')
    })
    it('the block before the old index (the row above) instead of the one now there', () => {
      expect(restoreTarget(ids('a', 'b', 'c'), ids('a', 'c'), 'b', null)).not.toBe('a')
    })
    it('a mapped id the data does not have', () => {
      expect(restoreTarget(ids('a', 'b'), ids('a'), 'b', 'b2')).toBe('a')
    })
    it('an index past the end (undefined) instead of the last block', () => {
      expect(restoreTarget(ids('a', 'b', 'c'), ids('a'), 'c', null)).toBe('a')
    })
  })
})
