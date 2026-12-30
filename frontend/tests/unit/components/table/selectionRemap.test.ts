// [CAP-TXN-SELECT] S1066 round 1 (RT-K; A-transactions R2-D7): after a save rewrote some blocks' ids, the selection
// follows the page's remap (the server's old → new pairs only); a block with no pair is let go as before. Must not
// pass: a selected block that a save rewrote dropped from the selection.
import { describe, expect, it } from 'vitest'

import { keepLoaded, selectAllMatching, type Selection } from '../../../../src/components/app/table/selection'

const picked = (ids: string[]): Selection => ({
  readKey: 'r',
  all: false,
  ids: new Set(ids),
  anchor: ids[0] ?? null,
  base: new Set(ids),
})
const remap = (id: string) => (id === 'a' ? 'a2' : null)

describe('keepLoaded with a remap', () => {
  it('a rewritten block follows its new id; one with no pair is let go', () => {
    const { selection, dropped } = keepLoaded(picked(['a', 'b', 'c']), ['a2', 'c'], remap)
    expect(selection.all).toBe(false)
    if (!selection.all) {
      expect([...selection.ids].sort()).toEqual(['a2', 'c'])
      expect(selection.anchor).toBe('a2')
    }
    expect(dropped).toBe(1)
  })

  it('without a remap nothing changes from before', () => {
    const { selection, dropped } = keepLoaded(picked(['a', 'c']), ['a2', 'c'])
    expect(dropped).toBe(1)
    if (!selection.all) expect([...selection.ids]).toEqual(['c'])
  })

  it('"all matching": an exclusion follows its new id; one with no pair clears the selection', () => {
    const all: Selection = { ...selectAllMatching('r'), except: new Set(['a']) } as Selection
    const kept = keepLoaded(all, ['a2'], remap).selection
    expect(kept.all && [...kept.except]).toEqual(['a2'])
    const gone = keepLoaded({ ...all, except: new Set(['b']) } as Selection, ['a2'], remap)
    expect(gone.selection.all).toBe(false)
  })
})
