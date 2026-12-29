// [CAP-UI-MONEY-FORMAT] [L3-08] The number family's display parts (shared-layer §6 "Number family (D4)";
// A-transactions.md Part B, B.1.8; S0222). Each draws through the one formatter (`domain/format.ts`) and only draws:
// - MoneyText: an amount and its commodity, green when positive and red when negative (v0.3's colours: owner, "Keep v0.3
//   colours"), the sign in the text too (the real minus `−`; WCAG 1.4.1), zero uncoloured; `signed` adds `+` (the
//   footer's `+9,264.60 EUR`); `hide-commodity` leaves the commodity to its own column (the grid's amount cell).
// - MoneyCell: right-aligned, tabular, never wrapping, one line per currency (visual-language §7).
// - QuantityText: units grouped like their price currency, uncoloured; PriceText: a per-unit price, uncoloured;
//   PercentText: a percent the server computed, in percent units; DateText: an ISO date as written.
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import DateText from '../../../src/components/app/DateText.vue'
import MoneyCell from '../../../src/components/app/MoneyCell.vue'
import MoneyText from '../../../src/components/app/MoneyText.vue'
import PercentText from '../../../src/components/app/PercentText.vue'
import PriceText from '../../../src/components/app/PriceText.vue'
import QuantityText from '../../../src/components/app/QuantityText.vue'
import { parseCivilDate, type CivilDate } from '../../../src/domain/brands'
import { parseMoney, type Money } from '../../../src/domain/money'

const MINUS = '−'
const m = (wire: string): Money => {
  const v = parseMoney(wire)
  if (v === null) throw new Error(`not Money: ${wire}`)
  return v
}
const d = (wire: string): CivilDate => {
  const v = parseCivilDate(wire)
  if (v === null) throw new Error(`not a date: ${wire}`)
  return v
}

describe('[CAP-UI-MONEY-FORMAT] MoneyText', () => {
  // S1046 (A-transactions R2-D42, J-D8; conventions §2): no colour on an amount by itself, on every page; the sign is
  // in the text
  it('draws a positive amount in the text colour, grouped by its currency, with the commodity', () => {
    const w = mount(MoneyText, { props: { amount: m('123456789.50'), commodity: 'INR' } })
    expect(w.text()).toBe('12,34,56,789.50 INR')
    expect(w.html()).not.toMatch(/text-amount|text-destructive|green|red/)
  })

  it('draws a negative amount in the text colour, with the real minus sign in the text (WCAG 1.4.1)', () => {
    const w = mount(MoneyText, { props: { amount: m('-1450.00'), commodity: 'EUR' } })
    expect(w.text()).toBe(`${MINUS}1,450.00 EUR`)
    expect(w.html()).not.toMatch(/text-amount|text-destructive|green|red/)
  })

  it('leaves zero and minus zero uncoloured and unsigned', () => {
    for (const wire of ['0.00', '-0.00']) {
      const w = mount(MoneyText, { props: { amount: m(wire), commodity: 'USD', signed: true } })
      expect(w.text()).toBe('0.00 USD')
      expect(w.classes().filter((c) => c.startsWith('text-amount'))).toEqual([])
    }
  })

  it('adds + to a positive amount when signed (the footer totals)', () => {
    const w = mount(MoneyText, { props: { amount: m('9264.60'), commodity: 'EUR', signed: true } })
    expect(w.text()).toBe('+9,264.60 EUR')
  })

  it('leaves the commodity out when its column shows it, still grouping by it', () => {
    const w = mount(MoneyText, { props: { amount: m('-123456.00'), commodity: 'INR', hideCommodity: true } })
    expect(w.text()).toBe(`${MINUS}1,23,456.00`)
  })

  it('never wraps and draws tabular figures', () => {
    const w = mount(MoneyText, { props: { amount: m('1'), commodity: 'A_VERY_LONG_COMMODITY_NAME' } })
    expect(w.classes()).toEqual(expect.arrayContaining(['whitespace-nowrap', 'tabular-nums']))
    expect(w.text()).toBe('1 A_VERY_LONG_COMMODITY_NAME')
  })

  it('draws a commodity as text, never markup (INV-09)', () => {
    const w = mount(MoneyText, { props: { amount: m('1'), commodity: '<b>X</b>' } })
    expect(w.find('b').exists()).toBe(false)
    expect(w.text()).toBe('1 <b>X</b>')
  })
})

describe('[CAP-UI-MONEY-FORMAT] MoneyCell', () => {
  it('draws one line per currency, right-aligned, never wrapping, in the text colour (R2-D42)', () => {
    const w = mount(MoneyCell, {
      props: {
        amounts: [
          { amount: m('-1050.40'), commodity: 'EUR' },
          { amount: m('12.00'), commodity: 'USD' },
        ],
        signed: true,
      },
    })
    expect(w.classes()).toEqual(expect.arrayContaining(['text-right', 'whitespace-nowrap', 'tabular-nums']))
    const lines = w.findAllComponents(MoneyText)
    expect(lines.map((l) => l.text())).toEqual([`${MINUS}1,050.40 EUR`, '+12.00 USD'])
    expect(lines.map((l) => l.classes().includes('block'))).toEqual([true, true])
    expect(w.html()).not.toMatch(/text-amount/)
  })

  it('draws nothing for no amounts', () => {
    expect(mount(MoneyCell, { props: { amounts: [] } }).text()).toBe('')
  })
})

describe('[CAP-UI-MONEY-FORMAT] QuantityText, PriceText, PercentText, DateText', () => {
  it('groups units like their price currency, uncoloured (ADR-0023; BL-0382)', () => {
    const priced = mount(QuantityText, {
      props: { units: m('125000.5'), commodity: 'NIFTYBEES', priceCurrency: 'INR' },
    })
    expect(priced.text()).toBe('1,25,000.5 NIFTYBEES')
    const unpriced = mount(QuantityText, { props: { units: m('-125000.5'), commodity: 'NIFTYBEES' } })
    expect(unpriced.text()).toBe(`${MINUS}125,000.5 NIFTYBEES`)
    expect(unpriced.classes().filter((c) => c.startsWith('text-amount'))).toEqual([])
  })

  it('draws a per-unit price in its currency, uncoloured, every written digit kept', () => {
    const w = mount(PriceText, { props: { price: m('2345.1234567890'), currency: 'INR' } })
    expect(w.text()).toBe('2,345.1234567890 INR')
    expect(w.classes().filter((c) => c.startsWith('text-amount'))).toEqual([])
  })

  it('draws a percent in percent units with the real minus sign', () => {
    expect(mount(PercentText, { props: { value: m('12.5') } }).text()).toBe('12.5%')
    expect(mount(PercentText, { props: { value: m('-3.25') } }).text()).toBe(`${MINUS}3.25%`)
    expect(mount(PercentText, { props: { value: m('1250') } }).text()).toBe('1,250%')
  })

  it('draws a date as ISO, as written, in a time element', () => {
    const w = mount(DateText, { props: { date: d('2026-11-29') } })
    expect((w.element as HTMLElement).tagName).toBe('TIME')
    expect(w.attributes('datetime')).toBe('2026-11-29')
    expect(w.text()).toBe('2026-11-29')
  })
})
