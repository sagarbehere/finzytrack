// [CAP-TXN-GRID] [INV-09] A posting's Amount cell (S1058, A-transactions TS16; Part A "A posting with a cost or a price
// shows it under its amount … as written"; "One missing amount shows Beancount's computed figure, muted and marked
// 'auto'"; board 3). The word "auto" is text, read with the amount (never colour alone); the written line is text, on
// one line (fix round 1, F6), and on a line booked as several rows only its first row draws it, marked "whole line:"
// (RT1-1; `writtenOf` itself in written.test.ts).
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import PostingAmount from '../../../src/components/app/PostingAmount.vue'
import type { Money } from '../../../src/domain/money'

const m = (s: string) => s as Money

describe('PostingAmount', () => {
  it("board 3's sale: −10 over {210.00 USD, 2024-01-03} @@ 2,300.00 USD, on one line", () => {
    const w = mount(PostingAmount, {
      props: {
        amount: m('-10'),
        commodity: 'VTI',
        auto: false,
        written: { cost: '{210.00 USD, 2024-01-03}', price: '@@ 2,300.00 USD', whole: false },
      },
    })
    expect(w.text()).toBe('−10{210.00 USD, 2024-01-03} @@ 2,300.00 USD')
    expect(w.find('span.text-xs').classes()).toContain('whitespace-nowrap')
    expect(w.text()).not.toContain('auto')
  })
  it('RT1-1: a split line’s first row says the written cost and price are the whole line’s', () => {
    const w = mount(PostingAmount, {
      props: {
        amount: m('-4'),
        commodity: 'VTI',
        auto: false,
        written: { cost: '{}', price: '@@ 2,300.00 USD', whole: true },
      },
    })
    expect(w.text()).toBe('−4whole line: {} @@ 2,300.00 USD')
  })
  it('an amount Beancount filled in is marked "auto", in words', () => {
    const w = mount(PostingAmount, { props: { amount: m('-84.30'), commodity: 'EUR', auto: true, written: null } })
    expect(w.text().replace(/\s+/g, ' ')).toBe('−84.30 auto')
  })
  it('must not pass: a plain amount, or a split line’s later row, gets no second line and no mark', () => {
    const w = mount(PostingAmount, { props: { amount: m('84.30'), commodity: 'EUR', auto: false, written: null } })
    expect(w.text()).toBe('84.30')
    expect(w.findAll('span.text-xs')).toHaveLength(0)
  })
  it('a label is drawn as text (INV-09)', () => {
    const w = mount(PostingAmount, {
      props: {
        amount: m('1'),
        commodity: 'X',
        auto: false,
        written: { cost: '{"<b>x</b>"}', price: null, whole: false },
      },
    })
    expect(w.find('b').exists()).toBe(false)
    expect(w.text()).toContain('{"<b>x</b>"}')
  })
})
