// [CAP-AI-PROPOSALS] A broken reconciled balance in plain words (S0263, S-U2 Part A "ChangeView" item 1, D3; the
// mock-up's boards 2 and 4): the facts as the server gives them, then the direction by the server's `sense` and the sign
// of `off_by`. Invented accounts and amounts (INV-23).
import { describe, expect, it } from 'vitest'

import { breakRest, breakSentence, plainWords } from '../../../../src/components/app/change/balanceWords'
import type { ShownBreak } from '../../../../src/components/app/change/types'
import { parseMoney, type Money } from '../../../../src/domain/money'

const m = (wire: string): Money => {
  const v = parseMoney(wire)
  if (v === null) throw new TypeError(wire)
  return v
}
const brk = (over: Partial<ShownBreak> = {}): ShownBreak => ({
  key: 'k',
  account: 'Liabilities:Card',
  date: '2026-12-01',
  commodity: 'EUR',
  expected: m('-1240.00'),
  actual: m('-1340.35'),
  off_by: m('-100.35'),
  sense: 'owed',
  ...over,
})

describe('[CAP-AI-PROPOSALS] the broken balance sentence (D3)', () => {
  it('a card: the facts, then "you owe 100.35 EUR more" (board 2)', () => {
    expect(breakSentence(brk())).toBe(
      'Liabilities:Card on 2026-12-01: statement −1,240.00 (the ledger matched it); after this change −1,340.35, off ' +
        'by −100.35 EUR. The ledger now says you owe 100.35 EUR more than the statement.',
    )
  })

  it('a bank account: "has 60.00 EUR less in this account" (board 4)', () => {
    const b = brk({
      account: 'Assets:Bank:Checking',
      date: '2026-11-30',
      expected: m('4210.00'),
      actual: m('4150.00'),
      off_by: m('-60.00'),
      sense: 'held',
    })
    expect(breakSentence(b)).toBe(
      'Assets:Bank:Checking on 2026-11-30: statement 4,210.00 (the ledger matched it); after this change 4,150.00, ' +
        'off by −60.00 EUR. The ledger now has 60.00 EUR less in this account than the statement.',
    )
  })

  // must-not-pass: one sense's words for another, or the direction turned (a liability's − is more owed)
  it.each([
    ['held', '-60.00', 'The ledger now has 60.00 EUR less in this account than the statement.'],
    ['held', '60.00', 'The ledger now has 60.00 EUR more in this account than the statement.'],
    ['owed', '-60.00', 'The ledger now says you owe 60.00 EUR more than the statement.'],
    ['owed', '60.00', 'The ledger now says you owe 60.00 EUR less than the statement.'],
    ['flow', '-60.00', 'The balance is now 60.00 EUR lower than the statement.'],
    ['flow', '60.00', 'The balance is now 60.00 EUR higher than the statement.'],
  ] as const)('%s, off by %s', (sense, off, words) => {
    expect(plainWords(brk({ sense, off_by: m(off) }))).toBe(words)
  })

  it('the magnitude is grouped by the commodity (lakh for INR) and never rounded', () => {
    expect(plainWords(brk({ commodity: 'INR', off_by: m('-1234567.505'), sense: 'held' }))).toBe(
      'The ledger now has 12,34,567.505 INR less in this account than the statement.',
    )
  })

  it('facts only (a change that may not have been saved): no sentence about the ledger now', () => {
    expect(breakRest(brk(), false)).toBe(
      ' on 2026-12-01: statement −1,240.00 (the ledger matched it); after this change −1,340.35, off by −100.35 EUR.',
    )
  })

  it('no kind known, or an off-by of zero: the facts alone', () => {
    expect(breakSentence(brk({ sense: null }))).toBe(
      'Liabilities:Card on 2026-12-01: statement −1,240.00 (the ledger matched it); after this change −1,340.35, off ' +
        'by −100.35 EUR.',
    )
    expect(plainWords(brk({ off_by: m('-0.00') }))).toBeNull()
  })

  it.each(['expected', 'actual', 'off_by'] as const)(
    'Beancount may have rounded (%s null): "no longer matches"',
    (f) => {
      expect(breakSentence(brk({ [f]: null }))).toBe('Liabilities:Card on 2026-12-01: no longer matches the statement.')
    },
  )
})
