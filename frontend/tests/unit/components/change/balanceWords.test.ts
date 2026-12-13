// [CAP-AI-PROPOSALS] A broken reconciled balance in plain words (S0263, S-U2 Part A "ChangeView" item 1; S0300,
// BL-0470; S0306, BL-0520: one wording for every account kind, conventions §1 JA-7, §3 as amended by MR14 and UX-D8):
// the check named by the end of the day it confirms, the statement's and the ledger's figures as stored, then the gap as
// the signed change the ledger would need (statement minus ledger), never a direction read from the account's kind. The
// sentence is about "after this change", so it is true before a save, after it and when it cannot be told. Invented
// accounts and amounts (INV-23).
import { describe, expect, it } from 'vitest'

import { breakRest, breakSentence, needFigure } from '../../../../src/components/app/change/balanceWords'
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
  ...over,
})

describe('[CAP-AI-PROPOSALS] the broken balance sentence: one wording for every kind (BL-0520, UX-D8, MR14)', () => {
  it('a card: the figures as stored, "to agree, it would need +100.35 EUR" (S-U2, neighbour list §4 item 3)', () => {
    expect(breakSentence(brk())).toBe(
      'Liabilities:Card at the end of 2026-11-30: the statement says −1,240.00 (your ledger agreed); after this ' +
        'change your ledger has −1,340.35: to agree, it would need +100.35 EUR.',
    )
  })

  it('a bank account: "to agree, it would need +60.00 EUR" when the ledger is short', () => {
    const b = brk({
      account: 'Assets:Bank:Checking',
      expected: m('4210.00'),
      actual: m('4150.00'),
      off_by: m('-60.00'),
    })
    expect(breakSentence(b)).toBe(
      'Assets:Bank:Checking at the end of 2026-11-30: the statement says 4,210.00 (your ledger agreed); after this ' +
        'change your ledger has 4,150.00: to agree, it would need +60.00 EUR.',
    )
  })

  it('a card statement below the ledger: "−60.00", the sign of the change, never read from the kind', () => {
    const b = brk({ expected: m('-1212.65'), actual: m('-1152.65'), off_by: m('60.00') })
    expect(breakRest(b)).toBe(
      ' at the end of 2026-11-30: the statement says −1,212.65 (your ledger agreed); after this change your ledger ' +
        'has −1,152.65: to agree, it would need −60.00 EUR.',
    )
  })

  // must-not-pass: the sign kept as the server's off_by (after − statement), a magnitude with no sign, or a kind's words
  it.each([
    ['-60.00', '+60.00 EUR'],
    ['60.00', '−60.00 EUR'],
    ['-0.004', '+0.004 EUR'],
  ] as const)('off by %s: the ledger would need %s', (off, need) => {
    expect(needFigure(m(off), 'EUR')).toBe(need)
  })

  // the same shape for every account, whatever its kind or name (MR14): only the figures change the words
  it.each(['Assets:Bank', 'Liabilities:Card', 'Income:Salary', 'Expenses:Food', 'Equity:Opening', 'Odd:Root'])(
    '%s reads the same sentence, with no kind words',
    (account) => {
      const s = breakSentence(brk({ account }))
      expect(s).toBe(
        `${account} at the end of 2026-11-30: the statement says −1,240.00 (your ledger agreed); after this change ` +
          'your ledger has −1,340.35: to agree, it would need +100.35 EUR.',
      )
      expect(s).not.toMatch(/\bowe\b|in credit|off by|has (less|more)|higher|lower|earned/)
    },
  )

  // S0300 r1 F5: no sign without a difference (conventions §3); must not pass "+0.00" or "−0.00"
  it.each(['0.00', '-0.00'])('an off by of %s needs 0.00 with no sign @regression-guard', (off) => {
    expect(needFigure(m(off), 'EUR')).toBe('0.00 EUR')
  })

  // S0300 r1 F4: a check written on the calendar's first day has no day before: the written date, as a malformed one
  it('a check written 0001-01-01 is named by its written date, never a crash', () => {
    expect(breakRest(brk({ date: '0001-01-01' }))).toMatch(/^ on 0001-01-01: /)
  })

  it('the figure is grouped by the commodity (lakh for INR) and never rounded', () => {
    expect(needFigure(m('-1234567.505'), 'INR')).toBe('+12,34,567.505 INR')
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

  it('no sentence says "now" (BL-0470: true before a save)', () => {
    expect(breakSentence(brk())).not.toMatch(/\bnow\b/)
  })
})
