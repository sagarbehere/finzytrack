// [CAP-TXN-SELECT] S1066 round 1 (RT-K; A-transactions R2-D7): after a save rewrote some blocks' ids, the selection
// follows the page's remap (the server's old → new pairs only); a block with no pair is let go as before. Must not
// pass: a selected block that a save rewrote dropped from the selection.
import { afterEach, describe, expect, it } from 'vitest'
import { computed, effectScope, type EffectScope } from 'vue'

import {
  isSelected,
  keepLoaded,
  selectAllMatching,
  type Selection,
} from '../../../../src/components/app/table/selection'
import { useTableSelection } from '../../../../src/components/app/table/useTableSelection'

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

// S1066 round 2 (V2-2): the table's own selection (`useTableSelection.keepLoaded`) applies the remap even when no
// block was let go, and says nothing then.
describe('useTableSelection.keepLoaded follows a save', () => {
  const scopes: EffectScope[] = []
  afterEach(() => {
    for (const s of scopes.splice(0)) s.stop()
  })
  function table(remap: (id: string) => string | null) {
    const scope = effectScope()
    scopes.push(scope)
    const emitted: Selection[] = []
    const props = { readKey: 'r', selectable: true, remapFocus: remap } as never
    const sel = scope.run(() =>
      useTableSelection(
        props,
        computed(() => []),
        (s) => emitted.push(s),
      ),
    )
    if (sel === undefined) throw new Error('scope')
    return { sel, emitted }
  }

  it('must not pass: every selected block rewritten (none let go) and the selection left on the old ids', () => {
    const { sel, emitted } = table(remap)
    sel.setSelection(picked(['a']))
    sel.keepLoaded(['a2', 'c'])
    expect(sel.selectedOf('a2')).toBe(true)
    expect(sel.selectedOf('a')).toBe(false)
    expect(emitted.at(-1)).toBe(sel.selection.value) // the page hears it
    expect(sel.status.value).toBe('') // nothing was let go: nothing to say
  })

  it('must not pass: "all matching" except a, a rewritten to a2, and a2 shown selected (the user took it out)', () => {
    const { sel } = table(remap)
    sel.setSelection({ ...selectAllMatching('r'), except: new Set(['a']) } as Selection)
    sel.keepLoaded(['a2', 'c'])
    expect(isSelected(sel.selection.value, 'a2')).toBe(false)
    expect(isSelected(sel.selection.value, 'c')).toBe(true)
  })

  it('a block let go still says so', () => {
    const { sel } = table(remap)
    sel.setSelection(picked(['a', 'b']))
    sel.keepLoaded(['a2'])
    expect(sel.status.value).toBe('Selection updated: the ledger changed.')
  })

  it('nothing moved: the same selection, nothing emitted', () => {
    const { sel, emitted } = table(remap)
    sel.setSelection(picked(['c']))
    const n = emitted.length
    sel.keepLoaded(['c'])
    expect(emitted).toHaveLength(n)
  })
})
