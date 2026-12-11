// [CAP-AI-PROPOSALS] A broken reconciled balance in plain words (S0263, S-U2 Part A "ChangeView" item 1, D3; S0300,
// BL-0470: the conventions' words, conventions §1 JA-7, §3 JA-1, D1; S-U2 Reviews, the Accounts joint review items 1
// and 7): the check named by the end of the day it confirms, the statement's and the ledger's figures, then "off by"
// with its currency in words (statement minus ledger, the ledger the subject), never a signed number. The sentence is
// about "after this change", so it is true before a save, after it and when it cannot be told. Invented accounts and
// amounts (INV-23).
import { describe, expect, it } from 'vitest'

import { breakRest, breakSentence, offByWords } from '../../../../src/components/app/change/balanceWords'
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

describe('[CAP-AI-PROPOSALS] the broken balance sentence (D3, JA-1)', () => {
  it('a card: owe words for each figure, "your ledger says you owe more" (D1, JA-1)', () => {
    expect(breakSentence(brk())).toBe(
      'Liabilities:Card at the end of 2026-11-30: the statement says you owe 1,240.00 (your ledger agreed); after ' +
        'this change your ledger says you owe 1,340.35: off by 100.35 EUR, your ledger says you owe more.',
    )
  })

  it('a bank account: "off by 60.00 EUR, the ledger has less" (JA-1)', () => {
    const b = brk({
      account: 'Assets:Bank:Checking',
      date: '2026-12-01',
      expected: m('4210.00'),
      actual: m('4150.00'),
      off_by: m('-60.00'),
      sense: 'held',
    })
    expect(breakSentence(b)).toBe(
      'Assets:Bank:Checking at the end of 2026-11-30: the statement says 4,210.00 (your ledger agreed); after this ' +
        'change your ledger has 4,150.00: off by 60.00 EUR, the ledger has less.',
    )
  })

  // must-not-pass: one sense's words for another, the direction turned (a liability's − is more owed), or a sign
  it.each([
    ['held', '-60.00', 'off by 60.00 EUR, the ledger has less'],
    ['held', '60.00', 'off by 60.00 EUR, the ledger has more'],
    ['owed', '-60.00', 'off by 60.00 EUR, your ledger says you owe more'],
    ['owed', '60.00', 'off by 60.00 EUR, your ledger says you owe less'],
    ['flow', '-60.00', 'off by 60.00 EUR, the ledger’s balance is lower'],
    ['flow', '60.00', 'off by 60.00 EUR, the ledger’s balance is higher'],
  ] as const)('%s, off by %s', (sense, off, words) => {
    expect(offByWords(m(off), 'EUR', sense)).toBe(words)
  })

  it('no kind known: off by in words with no direction, the figures as Beancount writes them', () => {
    expect(breakSentence(brk({ sense: null }))).toBe(
      'Liabilities:Card at the end of 2026-11-30: the statement says −1,240.00 (your ledger agreed); after this ' +
        'change your ledger has −1,340.35: off by 100.35 EUR.',
    )
  })

  it('a card in credit: "you are … in credit" (JA-19), never a minus to read', () => {
    const b = brk({ expected: m('20.00'), actual: m('-5.00'), off_by: m('-25.00') })
    expect(breakRest(b)).toBe(
      ' at the end of 2026-11-30: the statement says you are 20.00 in credit (your ledger agreed); after this change ' +
        'your ledger says you owe 5.00: off by 25.00 EUR, your ledger says you owe more.',
    )
  })

  // S0300 r1 F5: no direction without a difference (conventions §3); must not pass "off by 0.00 EUR, the ledger has more"
  it.each(['0.00', '-0.00'])('an off by of %s says no direction @regression-guard', (off) => {
    expect(offByWords(m(off), 'EUR', 'held')).toBe('off by 0.00 EUR')
  })

  // S0300 r1 F4: a check written on the calendar's first day has no day before: the written date, as a malformed one
  it('a check written 0001-01-01 is named by its written date, never a crash', () => {
    expect(breakRest(brk({ date: '0001-01-01' }))).toMatch(/^ on 0001-01-01: /)
  })

  it('the magnitude is grouped by the commodity (lakh for INR) and never rounded', () => {
    expect(offByWords(m('-1234567.505'), 'INR', 'held')).toBe('off by 12,34,567.505 INR, the ledger has less')
  })

  it.each([
    ['2026-03-01', '2026-02-28'],
    ['2024-03-01', '2024-02-29'],
    ['2027-01-01', '2026-12-31'],
  ])('a check written %s confirms the end of %s (JA-7)', (written, day) => {
    expect(breakRest(brk({ date: written }))).toMatch(new RegExp(`^ at the end of ${day}: `))
  })

  it.each(['expected', 'actual', 'off_by'] as const)(
    'Beancount may have rounded (%s null): "no longer agrees", said of after this change',
    (f) => {
      expect(breakSentence(brk({ [f]: null }))).toBe(
        'Liabilities:Card at the end of 2026-11-30: after this change your ledger no longer agrees with the statement.',
      )
    },
  )

  it('no sentence says "now" or a signed off by (BL-0470: true before a save)', () => {
    for (const sense of ['held', 'owed', 'flow', null] as const) {
      const s = breakSentence(brk({ sense }))
      expect(s).not.toMatch(/\bnow\b/)
      expect(s).not.toMatch(/off by [−+-]/)
    }
  })
})
