// [CAP-TXN-GRID] [INV-09] A posting's Amount cell (S1058, A-transactions TS16; Part A "A posting with a cost or a price
// shows it under its amount … as written"; "One missing amount shows Beancount's computed figure, muted and marked
// 'auto'"; board 3). The word "auto" is text, read with the amount (never colour alone); the written line is text.
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import PostingAmount from '../../../src/components/app/PostingAmount.vue'
import type { CivilDate } from '../../../src/domain/brands'
import type { Money } from '../../../src/domain/money'

const m = (s: string) => s as Money

describe('PostingAmount', () => {
  it("board 3's sale: −10 over {210.00 USD, 2024-01-03} @@ 2,300.00 USD", () => {
    const w = mount(PostingAmount, {
      props: {
        amount: m('-10'),
        commodity: 'VTI',
        auto: false,
        cost: {
          form: '{}',
          per: m('210.00'),
          total: null,
          commodity: 'USD',
          date: '2024-01-03' as CivilDate,
          label: null,
        },
        price: { form: '@@', amount: m('2300.00'), commodity: 'USD' },
      },
    })
    expect(w.text()).toBe('−10{210.00 USD, 2024-01-03} @@ 2,300.00 USD')
    expect(w.text()).not.toContain('auto')
  })
  it('an amount Beancount filled in is marked "auto", in words', () => {
    const w = mount(PostingAmount, {
      props: { amount: m('-84.30'), commodity: 'EUR', auto: true, cost: null, price: null },
    })
    expect(w.text().replace(/\s+/g, ' ')).toBe('−84.30 auto')
  })
  it('must not pass: a plain amount gets no second line and no mark', () => {
    const w = mount(PostingAmount, {
      props: { amount: m('84.30'), commodity: 'EUR', auto: false, cost: null, price: null },
    })
    expect(w.text()).toBe('84.30')
    expect(w.findAll('span.text-xs')).toHaveLength(0)
  })
  it('a label is drawn as text (INV-09)', () => {
    const w = mount(PostingAmount, {
      props: {
        amount: m('1'),
        commodity: 'X',
        auto: false,
        cost: { form: '{}', per: null, total: null, commodity: null, date: null, label: '<b>x</b>' },
        price: null,
      },
    })
    expect(w.find('b').exists()).toBe(false)
    expect(w.text()).toContain('{"<b>x</b>"}')
  })
})
