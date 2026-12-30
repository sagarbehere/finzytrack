// [CAP-TXN-INLINE-EDIT] Tags and links as chips (S1055, A-transactions TS15; Part A "Tags and links: chips; `#trip` or
// `^inv-12` then Space makes a chip; a word without `#` or `^` shows 'Start a tag with # or a link with ^.' instead of
// being dropped" (4.5); CAP-TXN-INLINE-EDIT: `#`, `^`, macOS `ˆ`). Pure. A word is read by the character the user
// typed first, never guessed; a tag's own characters are the backend's to check (ADR-0024).
import { describe, expect, it } from 'vitest'

import { addWords, chipsOf, chipsText, NAME_AFTER, START_WITH, readWord } from '../../../src/domain/tagsLinks'

describe('readWord', () => {
  it('# makes a tag, ^ a link, and the macOS dead-key caret ˆ a link', () => {
    expect(readWord('#trip')).toEqual({ chip: '#trip' })
    expect(readWord('^inv-12')).toEqual({ chip: '^inv-12' })
    expect(readWord('\u02c6inv-12')).toEqual({ chip: '^inv-12' })
  })
  it('must not pass: a word with no # or ^, a lone # or ^', () => {
    expect(readWord('lunch')).toEqual({ refused: START_WITH })
    expect(readWord('trip#')).toEqual({ refused: START_WITH })
    expect(readWord('＃trip')).toEqual({ refused: START_WITH })
    expect(readWord('#')).toEqual({ refused: NAME_AFTER })
    expect(readWord('^')).toEqual({ refused: NAME_AFTER })
    expect(START_WITH).toBe('Start a tag with # or a link with ^.')
  })
})

describe('the chips’ text, as the ledger writes them', () => {
  it('chipsOf reads the cell’s text; chipsText writes it back', () => {
    expect(chipsOf('#work ^exp-118')).toEqual(['#work', '^exp-118'])
    expect(chipsOf('')).toEqual([])
    expect(chipsText(['#work', '^exp-118'])).toBe('#work ^exp-118')
  })
  it('addWords adds each word as a chip, once, and gives back the first refused word with its words', () => {
    expect(addWords(['#a'], '#b  ^c #a')).toEqual({ chips: ['#a', '#b', '^c'], rest: '', refused: null })
    expect(addWords([], '#a lunch ^c')).toEqual({ chips: ['#a'], rest: 'lunch ^c', refused: START_WITH })
    expect(addWords(['#a'], '   ')).toEqual({ chips: ['#a'], rest: '', refused: null })
  })
  it('a tag and a link of the same name are two chips', () => {
    expect(addWords([], '#x ^x').chips).toEqual(['#x', '^x'])
  })
})
