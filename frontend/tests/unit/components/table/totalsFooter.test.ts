// [BL-0396] [INV-06] [L3-08] The totals footer (A-transactions.md Part B, B.1.8, B.1.3 "One generation, one count";
// shared-layer §5 `transactions.totals`; S0226). Every number drawn is the server's string through the one formatter:
// digit for digit (30 significant digits, 8 decimals), never rounded, never a sum of the loaded rows; shown only when the
// totals are of the same ledger generation as the rows. P10: the rows render while the totals are pending.
// Must not pass: a number in the footer while the totals are pending, failed with nothing current, or of another
// generation; a footer that reorders the server's roots.
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { useQuery } from '@tanstack/vue-query'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h } from 'vue'

import { createApi, readAnswerQuery } from '../../../../src/api/client'
import { installListBounds, useCursorPages } from '../../../../src/api/pages'
import { createErrorSink } from '../../../../src/app/errors'
import { createAppQueryClient, installQueryClient } from '../../../../src/app/queryClient'
import { createListServer, INVENTED_TOTALS } from '../../../../src/app/gallery/listServer'
import { HARNESS_WORKSPACE } from '../../../../src/app/gallery/tableSpecimen'
import TotalsFooter from '../../../../src/components/app/table/TotalsFooter.vue'
import { footerView, groupByRoot, type Totals } from '../../../../src/components/app/table/totals'
import type { LedgerVersion } from '../../../../src/domain/brands'

const v = (n: number) => `${String(n)}/sha256:${'a'.repeat(64)}` as LedgerVersion
const TOTALS = { ...INVENTED_TOTALS, transactions: 4213 } as unknown as Totals

const mounted: VueWrapper[] = []
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
})
function footer(props: Record<string, unknown>) {
  const w = mount(TotalsFooter, { props: props as never })
  mounted.push(w)
  return w
}
// the footer's items, each as read (adjacent elements join with no space in `text()`)
const text = (w: VueWrapper) =>
  w
    .findAll(':scope > *')
    .map((e) => e.text().replace(/\s+/g, ' '))
    .filter((t) => t !== '')
    .join(' | ')

describe("[BL-0396] the footer draws the server's totals exactly", () => {
  it("every total digit for digit, grouped by its currency, in the server's order of roots (R2-D35's words)", () => {
    const w = footer({ totals: { data: TOTALS, ledgerVersion: v(3) }, failed: false, rowsVersion: v(3), account: null })
    const roots = w.findAll('.ft-totals-root').map((r) => r.text().replace(/\s+/g, ' '))
    // S1046 (conventions §3, A-J16): "+" only on a change or a difference, never on a total
    expect(roots).toEqual([
      'Assets −8,214.20 EUR 12.50000000 VTI',
      'Liabilities −1,050.40 EUR −12.00 USD',
      'Expenses 9,264.60 EUR 1,23,45,67,89,01,23,45,67,89,01,234.567891 INR 12.00 USD',
      'Income 0.00 EUR',
    ])
    expect(w.get('.ft-totals-roots-label').text()).toBe('All lines of these transactions, by account type:')
    expect(w.get('.ft-totals-count').text()).toBe('4,213 transactions')
    const unbalanced = w.get('.ft-totals-unbalanced')
    expect(unbalanced.text()).toBe('1 unbalanced')
    // J-D8: red only for what fails or blocks: "Unbalanced" (the red that keeps 4.5:1 on the footer in both modes)
    expect(unbalanced.classes()).toContain('text-amount-negative')
    expect(w.find('.ft-totals-account').exists()).toBe(false)
    // R2-D42: amounts are neutral
    for (const r of w.findAll('.ft-totals-root')) expect(r.html()).not.toMatch(/text-amount|text-destructive/)
  })

  it('verifier F6: a total of -0.00 is drawn as written without a sign or a colour (never "−0.00")', () => {
    const data = {
      by_root: [{ root: 'Equity', commodity: 'EUR', total: '-0.00' }],
      account: null,
      transactions: 2,
      unbalanced: 0,
    }
    const w = footer({ totals: { data, ledgerVersion: v(3) }, failed: false, rowsVersion: v(3), account: null })
    const root = w.get('.ft-totals-root')
    expect(root.text().replace(/\s+/g, ' ')).toBe('Equity 0.00 EUR')
    expect(root.html()).not.toMatch(/amount-(positive|negative)/)
  })

  it('R2-D35: with an account filter, its headline and the help line first (subtree and exact)', () => {
    const subtree = footer({
      totals: { data: TOTALS, ledgerVersion: v(3) },
      failed: false,
      rowsVersion: v(3),
      account: { name: 'Expenses', match: 'subtree' },
    })
    expect(subtree.get('.ft-totals-account').text().replace(/\s+/g, ' ')).toBe(
      'Expenses and sub-accounts: 38,912.45 EUR 1,204.10 USD',
    )
    expect(subtree.get('.ft-totals-help').text()).toBe(
      'Only this account’s lines, in every transaction these filters find (not only the rows on screen).',
    )
    const exact = footer({
      totals: { data: TOTALS, ledgerVersion: v(3) },
      failed: false,
      rowsVersion: v(3),
      account: { name: 'Expenses:Food', match: 'exact' },
    })
    expect(exact.get('.ft-totals-account').text()).toMatch(/^Expenses:Food: 38,912.45 EUR/)
    // must not pass: no headline and no help line without an account filter
    const none = footer({
      totals: { data: TOTALS, ledgerVersion: v(3) },
      failed: false,
      rowsVersion: v(3),
      account: null,
    })
    expect(none.find('.ft-totals-help').exists()).toBe(false)
  })

  it('R2-D35: "N unbalanced" is a button that asks for the Unbalanced chip, when the page offers it and N > 0', async () => {
    const onUnbalanced = vi.fn()
    const w = footer({
      totals: { data: TOTALS, ledgerVersion: v(3) },
      failed: false,
      rowsVersion: v(3),
      account: null,
      onUnbalanced,
    })
    const button = w.get('button.ft-totals-unbalanced')
    await button.trigger('click')
    expect(onUnbalanced).toHaveBeenCalledTimes(1)
    // must not pass: none unbalanced is plain text, never a button that adds a chip selecting nothing
    const zero = footer({
      totals: { data: { ...TOTALS, unbalanced: 0 }, ledgerVersion: v(3) },
      failed: false,
      rowsVersion: v(3),
      account: null,
      onUnbalanced,
    })
    expect(zero.find('button.ft-totals-unbalanced').exists()).toBe(false)
    // a page that offers no chip (the gallery's) draws the count as text
    const plain = footer({
      totals: { data: TOTALS, ledgerVersion: v(3) },
      failed: false,
      rowsVersion: v(3),
      account: null,
    })
    expect(plain.find('button.ft-totals-unbalanced').exists()).toBe(false)
    expect(plain.get('.ft-totals-unbalanced').text()).toBe('1 unbalanced')
  })

  it('no unbalanced transaction: "0 unbalanced", muted; one or none matching', () => {
    const one = footer({
      totals: { data: { ...TOTALS, transactions: 1, unbalanced: 0 }, ledgerVersion: v(1) },
      failed: false,
      rowsVersion: v(1),
      account: null,
    })
    expect(one.get('.ft-totals-count').text()).toBe('1 transaction')
    expect(one.get('.ft-totals-unbalanced').classes()).toContain('text-muted-foreground')
    const none = footer({
      totals: { data: { by_root: [], account: null, transactions: 0, unbalanced: 0 }, ledgerVersion: v(1) },
      failed: false,
      rowsVersion: v(1),
      account: null,
    })
    expect(text(none)).toBe('No matching transactions. | 0 unbalanced')
  })

  it.each([
    ['pending', undefined, v(3)],
    ['of another generation than the rows', { data: TOTALS, ledgerVersion: v(2) }, v(3)],
    ['while the rows are of two generations (none known)', { data: TOTALS, ledgerVersion: v(3) }, null],
    ['with no generation of its own', { data: TOTALS, ledgerVersion: null }, v(3)],
  ])('must not pass: a number in the footer while the totals are %s', (_label, totals, rowsVersion) => {
    const w = footer({ totals, failed: false, rowsVersion, account: null })
    expect(text(w)).toBe('Totals · computing…')
    expect(text(w)).not.toMatch(/\d/)
  })

  it('a failed read with nothing current: "Could not read the totals." with Try again, which asks again', async () => {
    const w = footer({ totals: undefined, failed: true, rowsVersion: v(3), account: null })
    expect(text(w)).toBe('Could not read the totals. | Try again')
    await w.get('button').trigger('click')
    expect(w.emitted('retry')).toHaveLength(1)
    // an answer of an older generation is not current either
    const old = footer({
      totals: { data: TOTALS, ledgerVersion: v(2) },
      failed: true,
      rowsVersion: v(3),
      account: null,
    })
    expect(text(old)).not.toMatch(/\d/)
  })

  it("a failed re-read keeps the current generation's numbers (they are still that generation's)", () => {
    const w = footer({ totals: { data: TOTALS, ledgerVersion: v(3) }, failed: true, rowsVersion: v(3), account: null })
    expect(w.findAll('.ft-totals-root')).toHaveLength(4)
  })

  it('groups runs of one root in the order sent, never sorting', () => {
    const r = (root: string, commodity: string) => ({ root, commodity, total: '1' as never })
    expect(groupByRoot([r('Income', 'EUR'), r('Assets', 'EUR'), r('Assets', 'USD')]).map((g) => g.root)).toEqual([
      'Income',
      'Assets',
    ])
    // a root sent again later starts a group of its own: the server's order is kept, never regrouped (mutant)
    expect(groupByRoot([r('Assets', 'EUR'), r('Income', 'EUR'), r('Assets', 'USD')]).map((g) => g.root)).toEqual([
      'Assets',
      'Income',
      'Assets',
    ])
    expect(footerView({ totals: undefined, failed: false, rowsVersion: null, account: null })).toEqual({
      kind: 'computing',
    })
  })
})

describe('[BL-0396] P10: the rows render while the totals are pending', () => {
  it('the list answers and is drawn while the totals still read; the footer says computing', async () => {
    const server = createListServer({ count: 50, pageSize: 10 })
    server.totalsTake(60_000)
    const client = createAppQueryClient({ gcTimeMs: 60_000, maxQueries: 50, maxListPages: 10 }, createErrorSink())
    const api = createApi({ baseUrl: 'http://127.0.0.1:9', token: null, fetch: server.respond })
    const params = { path: { ws: HARNESS_WORKSPACE }, query: {} }
    const w = mount(
      defineComponent({
        setup() {
          const pages = useCursorPages(api, '/api/w/{ws}/ops/transactions.list', params, { key: (b) => b.id })
          const totals = useQuery({
            ...readAnswerQuery(api, '/api/w/{ws}/ops/transactions.totals', params),
            meta: { errors: 'state' },
          })
          return () =>
            h('div', [
              h(
                'ul',
                (pages.items.value ?? []).map((b) => h('li', { key: b.id }, b.id)),
              ),
              h(TotalsFooter, {
                totals:
                  totals.data.value === undefined
                    ? undefined
                    : { data: totals.data.value.data, ledgerVersion: totals.data.value.meta.ledger_version },
                failed: totals.isError.value,
                rowsVersion: pages.ledgerVersion.value,
                account: null,
              }),
            ])
        },
      }),
      {
        global: {
          plugins: [
            (app) => {
              installQueryClient(app, client)
              installListBounds(app, 10)
            },
          ],
        },
      },
    )
    mounted.push(w)
    await vi.waitFor(() => {
      expect(w.findAll('li')).toHaveLength(10)
    })
    await flushPromises()
    expect(w.text()).toContain('Totals · computing…')
    expect(server.reads.find((r) => r.path === 'transactions.totals')?.aborted).toBe(false)
  })
})
