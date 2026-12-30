// [INV-15] [INV-33] [CAP-UI-PICKERS] The cell picker's highlight and what its exits keep (S1055, A-transactions TS15;
// B.2.3 "Editors in cells": `account`, `commodity`; conventions "Every dropdown filters as you type": ↑ ↓ and Enter
// pick, Esc closes). Pure. Nothing is highlighted until the user types or moves; typing highlights the first match;
// Enter or Tab keeps the highlighted name, else the value the cell held; typed text that matches nothing keeps the
// editor open. Must not pass: the typed text as a value, a name that is not shown, a value from text matching nothing.
import { describe, expect, it } from 'vitest'

import {
  exitValue,
  filterOf,
  highlightAfterTyping,
  highlightIndex,
  matches,
  matchParts,
  moveHighlight,
} from '../../../../src/components/app/table/cellChoice'

const SHOWN = ['EUR', 'INR', 'USD', 'VTI'] as const

describe('the highlight', () => {
  it('typing highlights the first match, and none when nothing matches', () => {
    expect(highlightAfterTyping(3, 'u')).toBe(0)
    expect(highlightAfterTyping(0, 'zzz')).toBeNull()
  })
  it('must not pass: text erased back to empty highlights nothing (round 1, V1), however many options show', () => {
    expect(highlightAfterTyping(7, '')).toBeNull()
  })
  it('the highlight is held by name: a list read again keeps it on the same name, or clears it when it is gone', () => {
    expect(highlightIndex(['EUR', 'USD'], 'USD')).toBe(1)
    expect(highlightIndex(['AUD', 'EUR', 'USD'], 'USD')).toBe(2)
    expect(highlightIndex(['EUR'], 'USD')).toBeNull()
    expect(highlightIndex(['EUR'], null)).toBeNull()
  })
  it('↓ and ↑ move one option and stop at the ends; from none, ↓ is the first and ↑ the last', () => {
    expect(moveHighlight(null, 'down', 4)).toBe(0)
    expect(moveHighlight(null, 'up', 4)).toBe(3)
    expect(moveHighlight(1, 'down', 4)).toBe(2)
    expect(moveHighlight(3, 'down', 4)).toBe(3)
    expect(moveHighlight(0, 'up', 4)).toBe(0)
  })
  it('Home and End go to the list’s ends; with no option there is no highlight', () => {
    expect(moveHighlight(2, 'home', 4)).toBe(0)
    expect(moveHighlight(null, 'end', 4)).toBe(3)
    expect(moveHighlight(null, 'down', 0)).toBeNull()
    expect(moveHighlight(2, 'home', 0)).toBeNull()
  })
  it('a highlight past a shorter list is clamped', () => {
    expect(moveHighlight(9, 'down', 4)).toBe(3)
  })
})

describe('what the list filters by', () => {
  it('the typed text; an edit started by Enter or F2 shows the whole list until the user types', () => {
    expect(filterOf({ text: 'us', typed: true })).toBe('us')
    expect(filterOf({ text: 'EUR', typed: false })).toBe('')
  })
})

describe('what an exit keeps', () => {
  it('the highlighted option', () => {
    expect(exitValue({ shown: SHOWN, highlight: 2, held: 'EUR', text: 'u', typed: true })).toEqual({ keep: 'USD' })
  })
  it('with no highlight, the value the cell held (nothing typed, or the text emptied)', () => {
    expect(exitValue({ shown: SHOWN, highlight: null, held: 'EUR', text: 'EUR', typed: false })).toEqual({
      keep: 'EUR',
    })
    expect(exitValue({ shown: SHOWN, highlight: null, held: 'EUR', text: '', typed: true })).toEqual({ keep: 'EUR' })
  })
  it('must not pass: typed text that matches nothing is no value: the editor stays', () => {
    expect(exitValue({ shown: [], highlight: null, held: 'EUR', text: 'zzz', typed: true })).toEqual({ stay: true })
  })
  it('must not pass: typed text with no highlight is never the value, nor a highlight past the list', () => {
    expect(exitValue({ shown: SHOWN, highlight: null, held: 'EUR', text: 'US', typed: true })).toEqual({ stay: true })
    expect(exitValue({ shown: SHOWN, highlight: 7, held: 'EUR', text: 'u', typed: true })).toEqual({ stay: true })
  })
})

describe('matching what was typed (conventions MR2-12)', () => {
  it('contains anywhere, case ignored, both sides in NFC', () => {
    expect(matches('Expenses:Food:Snacks', 'snacks')).toBe(true)
    expect(matches('Expenses:Cafe\u0301', 'caf\u00e9')).toBe(true)
    expect(matches('VTI', '')).toBe(true)
    expect(matches('USD', 'eur')).toBe(false)
  })
  it('the match drawn in bold: before, match, after; the whole name when it cannot be cut safely', () => {
    expect(matchParts('Expenses:Food:Groceries', 'food')).toEqual(['Expenses:', 'Food', ':Groceries'])
    expect(matchParts('EUR', '')).toEqual(['EUR'])
    expect(matchParts('EUR', 'x')).toEqual(['EUR'])
    expect(matchParts('Expenses:Cafe\u0301', 'cafe')).toEqual(['Expenses:Cafe\u0301'])
  })
})
