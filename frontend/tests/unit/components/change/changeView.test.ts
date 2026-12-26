// [CAP-TXN-SAVE] [CAP-DATA-UNDO] [INV-22] ChangeView's broken-balance strip in a dialog (S1027, the UX red team's
// UX-15; verifier round 1, F-3): before the act it names the flow's verb ("This undo breaks …"), and it has no heading
// of its own when the why-line above already says it. Must not pass: "This save breaks …" in an undo's preview (the
// fixed-"save" mutant); a heading under a why-line that says it.
import { mount } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { defineComponent, h } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

import ChangeView from '../../../../src/components/app/change/ChangeView.vue'
import type { ShownChange } from '../../../../src/components/app/change/types'
import { provideTablePort } from '../../../../src/components/app/table/tablePort'
import { parseMoney, type Money } from '../../../../src/domain/money'

const money = (s: string): Money => {
  const m = parseMoney(s)
  if (m === null) throw new Error(s)
  return m
}

const CHANGE: ShownChange = {
  breaks_reconciled: [
    {
      key: 'e1',
      account: 'Liabilities:Card',
      date: '2026-12-01',
      commodity: 'EUR',
      expected: money('-1240.00'),
      actual: money('-1340.35'),
      off_by: money('-100.35'),
    },
  ],
  acknowledged_error_keys: [],
  acknowledged_errors: [],
  net_effect: [],
  entries: null,
  entries_total: null,
  diff: null,
  diff_truncated: false,
}

const mounted: { unmount(): void }[] = []
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
})

async function draw(props: { verb?: 'save' | 'undo'; saidAbove?: boolean }): Promise<string> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/w/:ws/transactions', name: 'transactions', component: { render: () => null } },
      { path: '/w/:ws/activity', component: { render: () => null } },
    ],
  })
  await router.push('/w/0123456789abcdef/activity')
  const Root = defineComponent({
    setup() {
      provideTablePort({ copy: () => Promise.resolve(true), apple: true })
      return () => h(ChangeView, { change: CHANGE, outcome: 'proposed', readKey: 'plan-1', ...props })
    },
  })
  const w = mount(Root, { global: { plugins: [router] } })
  mounted.push(w)
  return w.text().replace(/\s+/g, ' ')
}

describe('the strip in a dialog (S1027, UX-15; verifier round 1, F-3)', () => {
  it('names the undo', async () => {
    const t = await draw({ verb: 'undo' })
    expect(t).toContain('This undo breaks a reconciled balance.')
    expect(t).not.toContain('This save breaks')
  })

  it('names the save, the default', async () => {
    expect(await draw({})).toContain('This save breaks a reconciled balance.')
    expect(await draw({ verb: 'save' })).toContain('This save breaks a reconciled balance.')
  })

  it('has no heading under a why-line that says it; the balance is still said', async () => {
    const t = await draw({ verb: 'undo', saidAbove: true })
    expect(t).not.toMatch(/This (undo|save) breaks a reconciled balance\./)
    expect(t).toContain('Liabilities:Card at the end of 2026-11-30')
  })
})
