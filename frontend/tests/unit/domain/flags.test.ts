// [CAP-TXN-INLINE-EDIT] A transaction's flag (S1055, A-transactions TS15; Part A "Flag: one character, checked against
// Beancount's flags", S.9; B.2.3: "the set comes from the engine's grammar as a generated constant"). The set is the
// engine's `text_rules.TXN_FLAGS` (generated; `scripts/check_generated.py` holds the copy to it); the oracle here is
// Beancount's grammar as its lexer writes it: `*`, `!`, `&`, `#`, `?`, `%` and a capital A-Z.
import { describe, expect, it } from 'vitest'

import { FLAG_HELP, flagRefusal } from '../../../src/domain/flags'

const BEANCOUNT = ['*', '!', '&', '#', '?', '%', ...Array.from('ABCDEFGHIJKLMNOPQRSTUVWXYZ')]

describe('flagRefusal', () => {
  it('every flag Beancount reads is accepted', () => {
    for (const f of BEANCOUNT) expect(flagRefusal(f), f).toBeNull()
  })
  it('must not pass: a lower-case letter (never upper-cased), two characters, nothing, another symbol', () => {
    for (const f of ['a', 'p', '**', '!*', '', ' ', '€', 'Ä', 'ａ', '1', '-', '\u0301', '*\u0301'])
      expect(flagRefusal(f), JSON.stringify(f)).toBe(FLAG_HELP)
  })
  it('the help names the whole set in one short line', () => {
    expect(FLAG_HELP).toBe('A flag is one character: * ! & # ? % or a capital letter A-Z.')
  })
})
