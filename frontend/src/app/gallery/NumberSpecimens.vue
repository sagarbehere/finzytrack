<script setup lang="ts">
// The gallery's number family (S0222; shared-layer §6 "Number family (D4)"; A-transactions.md Part B, B.1.8): each
// display part with the cases its design names: lakh and thousands grouping, the real minus sign in red, a signed
// total in green, zero uncoloured, many digits, 8 decimals, one line per currency, a grid cell without its commodity,
// units grouped like their price currency, a per-unit price, a percent and a date. Every figure is invented (INV-23).
import DateText from '../../components/app/DateText.vue'
import MoneyCell from '../../components/app/MoneyCell.vue'
import MoneyText from '../../components/app/MoneyText.vue'
import PercentText from '../../components/app/PercentText.vue'
import PriceText from '../../components/app/PriceText.vue'
import QuantityText from '../../components/app/QuantityText.vue'
import { parseCivilDate, type CivilDate } from '../../domain/brands'
import { parseMoney, type Money } from '../../domain/money'

const m = (wire: string): Money => {
  const value = parseMoney(wire)
  if (value === null) throw new TypeError(`specimen ${wire} is not Money`)
  return value
}
const date = (wire: string): CivilDate => {
  const value = parseCivilDate(wire)
  if (value === null) throw new TypeError(`specimen ${wire} is not a date`)
  return value
}

const MONEY = [
  { label: 'Lakh grouping (INR)', amount: m('123456789.50'), commodity: 'INR', signed: false },
  { label: 'Thousands grouping (USD)', amount: m('12345678.50'), commodity: 'USD', signed: false },
  { label: 'Negative', amount: m('-1450.00'), commodity: 'EUR', signed: false },
  { label: 'Signed total', amount: m('9264.60'), commodity: 'EUR', signed: true },
  { label: 'Zero', amount: m('-0.00'), commodity: 'EUR', signed: true },
  { label: 'Eight decimals', amount: m('0.00000001'), commodity: 'BTC', signed: false },
  { label: 'Thirty digits', amount: m('123456789012345678901234567890'), commodity: 'USD', signed: false },
]
const LIABILITIES = [
  { amount: m('-1050.40'), commodity: 'EUR' },
  { amount: m('-12.00'), commodity: 'USD' },
]
</script>

<template>
  <section aria-labelledby="g-numbers" class="flex flex-col gap-3 rounded-xl bg-card p-5 shadow-card md:col-span-2">
    <h3 id="g-numbers" class="font-semibold">Numbers</h3>
    <dl class="grid grid-cols-[max-content_1fr] gap-x-6 gap-y-2 text-sm">
      <template v-for="row in MONEY" :key="row.label">
        <dt class="text-muted-foreground">{{ row.label }}</dt>
        <dd><MoneyText :amount="row.amount" :commodity="row.commodity" :signed="row.signed" /></dd>
      </template>
      <dt class="text-muted-foreground">One line per currency</dt>
      <dd class="w-48"><MoneyCell :amounts="LIABILITIES" /></dd>
      <dt class="text-muted-foreground">A grid cell (currency in its own column)</dt>
      <dd class="flex w-48 flex-col items-end">
        <MoneyText :amount="m('84.30')" commodity="EUR" hide-commodity />
        <MoneyText :amount="m('-84.30')" commodity="EUR" hide-commodity />
      </dd>
      <dt class="text-muted-foreground">Units, priced in INR</dt>
      <dd><QuantityText :units="m('125000.5')" commodity="NIFTYBEES" price-currency="INR" /></dd>
      <dt class="text-muted-foreground">A per-unit price</dt>
      <dd><PriceText :price="m('2345.1234567890')" currency="INR" /></dd>
      <dt class="text-muted-foreground">A percent</dt>
      <dd><PercentText :value="m('-3.25')" /></dd>
      <dt class="text-muted-foreground">A date</dt>
      <dd><DateText :date="date('2026-11-29')" /></dd>
    </dl>
  </section>
</template>
