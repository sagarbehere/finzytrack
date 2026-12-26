// @vitest-environment node
// [CAP-RECON-THROUGH] [INV-02] [INV-15] The reconciliation marker, pure (S0337; A-accounts.md Part A §1 "The
// reconciliation marker" (MR5, MR6, MR2-5, MR3-4, MR5-1, UX-D8, JA-7), Finance meaning 7, UI1b's row with S0328's and
// S0334's notes; board 1). Every verdict, date and count is `reconcile.status`'s: the window works out no part of the
// subtree rule. It decides only which row shows what was served, the words, which hidden row under a collapsed parent
// fails; and ⌥J's order. Must not pass: a ✓ drawn without its "Reconciled through" date and count (RF-7); a marker on
// a kind a statement does not reconcile; a calm state shown on a collapsed parent from below; a count worded "N
// transactions since" (S0334 V3-3/RT2-5); a closed hidden account counted under a collapsed parent.
import { describe, expect, it } from 'vitest'

import type { AccountItem, AccountMark, CommodityMark } from '../../../../src/api/schemas'
import type { TreeNode } from '../../../../src/components/app/table/tree'
import type { CivilDate, UntrustedText } from '../../../../src/domain/brands'
import {
  collapsedMarker,
  failingUnder,
  markerOf,
  nextNeedingYou,
  treeOrder,
  type Marker,
  type MarkerFacts,
} from '../../../../src/features/accounts/marker'

const MINUS = '−'
/** The verb the marker's words use, kept out of `fails:` literals (the switched-off-test check reads those as a vitest option). */
const FAILS = 'fails'
const d = (s: string) => s as CivilDate
const t = (s: string) => s as UntrustedText

function item(name: string, more: Record<string, unknown> = {}): AccountItem {
  return {
    name,
    account_kind: 'Assets',
    reconciled_kind: true,
    declared: true,
    open_date: '2019-01-01',
    close_date: null,
    currencies: null,
    last_line: null,
    bank_ids: [],
    parent: null,
    segment: name,
    ...more,
  } as unknown as AccountItem
}

function cm(commodity: string, more: Partial<CommodityMark> = {}): CommodityMark {
  return {
    commodity,
    state: 'reconciled',
    reconciled_through: d('2026-11-30'),
    through_account: null,
    through_check: { target: null, amount: '6992.00', pad: null },
    newest_failing: null,
    older_failing: 0,
    transactions_since: 4,
    pending_after_through: 0,
    failing_below: 0,
    unchecked_holders: 0,
    ...more,
  } as unknown as CommodityMark
}

function mark(account: string, state: AccountMark['state'], commodities: CommodityMark[]): AccountMark {
  // a commodity's own check names its own account (S0334: `through_account` is this account when its check dates it)
  const own = commodities.map((c) =>
    c.reconciled_through !== null && c.through_account === null ? { ...c, through_account: account } : c,
  )
  return { account, state, commodities: own } as unknown as AccountMark
}

const ACCOUNTS = [
  item('Assets:Bank:Checking'),
  item('Assets:Broker'),
  item('Assets:Broker:Old', { close_date: '2024-01-01' }),
  item('Assets:Broker:Joint'),
  item('Assets:Group', { declared: false }),
]
const FACTS: MarkerFacts = {
  accounts: new Map(ACCOUNTS.map((a) => [a.name as string, a])),
  precision: new Map([
    ['EUR', 2],
    ['USD', 2],
    ['VTI', 0],
  ]),
  asOf: d('2026-12-11'),
  today: d('2026-12-11'),
}
const of = (a: AccountItem, m: AccountMark | undefined, facts: MarkerFacts = FACTS) => markerOf(a, m, facts)
const CHECKING = item('Assets:Bank:Checking')

describe('which rows take a marker (MR6; the signal is bank ids or a check, never a name, INV-15)', () => {
  it('none on a kind a statement does not reconcile, even with a check (the server says the kind)', () => {
    const equity = item('Equity:Opening', { account_kind: 'Equity', reconciled_kind: false })
    expect(of(equity, mark('Equity:Opening', 'reconciled', [cm('EUR')]))).toBeNull()
  })
  it('none on an Assets account with no check and no bank ids (cash, a holding account)', () => {
    expect(of(item('Assets:Cash'), undefined)).toBeNull()
  })
  it('○ "Never reconciled" on an account with bank ids and no check', () => {
    const fd = item('Assets:India:FD', { bank_ids: [{ key: 'account_number', value: '123' }] })
    expect(of(fd, undefined)).toEqual<Marker>({
      state: 'unreconciled',
      title: 'Not reconciled yet',
      below: null,
      checkFails: false,
      lines: ['Never reconciled'],
    })
  })
})

describe('✓: never without its date and its count (RF-7)', () => {
  it('its own check: "Reconciled through … · 4 not yet checked since", never "4 transactions since"', () => {
    const m = of(CHECKING, mark('Assets:Bank:Checking', 'reconciled', [cm('EUR')]))
    expect(m).toEqual<Marker>({
      state: 'reconciled',
      title: 'Reconciled',
      below: null,
      checkFails: false,
      lines: ['Reconciled through 2026-11-30 · 4 not yet checked since'],
    })
    expect(m?.lines.join(' ')).not.toMatch(/transactions? since/)
  })
  it('zero and one: "0 not yet checked since", and pending transactions after it', () => {
    const m = of(
      CHECKING,
      mark('Assets:Bank:Checking', 'reconciled', [cm('EUR', { transactions_since: 1, pending_after_through: 1 })]),
    )
    expect(m?.lines).toEqual([
      'Reconciled through 2026-11-30 · 1 not yet checked since · 1 pending transaction after it',
    ])
    const zero = of(
      CHECKING,
      mark('Assets:Bank:Checking', 'reconciled', [cm('EUR', { transactions_since: 0, pending_after_through: 2 })]),
    )
    expect(zero?.lines).toEqual([
      'Reconciled through 2026-11-30 · 0 not yet checked since · 2 pending transactions after it',
    ])
  })
  it('a padded check names its pad and its amount with the code (MR5-1, MR4-3)', () => {
    const pad = { date: '2026-10-01', source: 'Equity:Adjustments', units: '12' }
    const m = of(
      CHECKING,
      mark('Assets:Bank:Checking', 'reconciled', [
        cm('EUR', { through_check: { target: null, amount: '100.00', pad } as CommodityMark['through_check'] }),
      ]),
    )
    expect(m?.lines).toEqual([
      'Reconciled through 2026-11-30 · 4 not yet checked since · padded 12.00 EUR from Equity:Adjustments',
    ])
  })
  it('a pad whose amount cannot be told is named without one', () => {
    const pad = { date: '2026-10-01', source: 'Equity:Adjustments', units: null }
    const m = of(
      CHECKING,
      mark('Assets:Bank:Checking', 'reconciled', [
        cm('EUR', { through_check: { target: null, amount: '100.00', pad } as CommodityMark['through_check'] }),
      ]),
    )
    expect(m?.lines[0]).toMatch(/ · padded from Equity:Adjustments$/)
  })
  it('checked on its sub-accounts: the dating check names its account (S0334, Finance meaning 7)', () => {
    const m = of(
      item('Assets:Broker'),
      mark('Assets:Broker', 'reconciled', [
        cm('USD', { reconciled_through: d('2026-11-30'), transactions_since: 0 }),
        cm('VTI', {
          reconciled_through: d('2020-12-31'),
          through_account: t('Assets:Broker:Joint'),
          transactions_since: 1,
        }),
      ]),
    )
    expect(m?.lines).toEqual([
      'USD: reconciled through 2026-11-30 · 0 not yet checked since',
      'VTI: checked on its sub-accounts · Reconciled through 2020-12-31 · on Assets:Broker:Joint · 1 not yet checked since',
    ])
  })
  it('the dating account closed: "(closed)", as text (S0334 V1-3)', () => {
    const m = of(
      item('Assets:Broker'),
      mark('Assets:Broker', 'reconciled', [
        cm('VTI', { through_account: t('Assets:Broker:Old'), transactions_since: 1 }),
      ]),
    )
    expect(m?.lines).toEqual([
      'Checked on its sub-accounts · Reconciled through 2026-11-30 · on Assets:Broker:Old (closed) · 1 not yet checked since',
    ])
  })
  it('the dating account not opened (a misspelt name, or a parent no `open` names): "(not opened: see ledger errors)" (RT-5)', () => {
    for (const name of ['Assets:Broker:Typo', 'Assets:Group']) {
      const m = of(
        item('Assets:Broker'),
        mark('Assets:Broker', 'reconciled', [cm('VTI', { through_account: t(name) })]),
      )
      expect(m?.lines[0]).toContain(`on ${name} (not opened: see ledger errors) · 4 not yet checked since`)
    }
  })
  it('must not pass: a commodity the server calls reconciled with no date is never drawn as ✓', () => {
    const m = of(
      CHECKING,
      mark('Assets:Bank:Checking', 'reconciled', [cm('EUR', { reconciled_through: null, transactions_since: null })]),
    )
    expect(m?.state).not.toBe('reconciled')
    expect(m?.lines.join(' ')).not.toMatch(/Reconciled through/)
  })
  it('a past period says the date the marker is read at (Finance meaning 7)', () => {
    const m = of(CHECKING, mark('Assets:Bank:Checking', 'reconciled', [cm('EUR')]), {
      ...FACTS,
      asOf: d('2026-06-30'),
    })
    expect(m?.lines.at(-1)).toBe('As at the end of 2026-06-30.')
  })
})

describe('Check fails (MR2-5, UX-D8, JA-7)', () => {
  const failing = (more: Partial<CommodityMark> = {}) =>
    cm('EUR', {
      state: 'fails',
      reconciled_through: d('2026-10-31'),
      transactions_since: 23,
      newest_failing: { target: null, day_end: d('2026-11-30'), expected: '6992.00', off_by: '-157.00' },
      ...more,
    } as Partial<CommodityMark>)
  it('the newest failing check, what the ledger needs, the last agreement', () => {
    const m = of(CHECKING, mark('Assets:Bank:Checking', 'fails', [failing()]))
    expect(m).toEqual<Marker>({
      state: 'fails',
      title: 'Check fails',
      below: null,
      checkFails: true,
      lines: [
        `The check at the end of 2026-11-30 ${FAILS}: to agree, your ledger needs +157.00 EUR. Last agreed at the end of 2026-10-31.`,
      ],
    })
  })
  it('a ledger above the check needs a minus; older failing checks are counted; never agreed says nothing of it', () => {
    const m = of(
      CHECKING,
      mark('Assets:Bank:Checking', 'fails', [
        failing({
          reconciled_through: null,
          transactions_since: null,
          older_failing: 2,
          newest_failing: { target: null, day_end: d('2026-11-30'), expected: '10', off_by: '5' },
        } as Partial<CommodityMark>),
      ]),
    )
    expect(m?.lines).toEqual([
      `The check at the end of 2026-11-30 ${FAILS}: to agree, your ledger needs ${MINUS}5.00 EUR. 2 older checks also fail.`,
    ])
  })
  it('a check that agrees in amount and still fails (a negative tolerance option, RF-6)', () => {
    const m = of(
      CHECKING,
      mark('Assets:Bank:Checking', 'fails', [
        failing({
          reconciled_through: null,
          newest_failing: { target: null, day_end: d('2026-11-30'), expected: '10.00', off_by: '0.00' },
        } as Partial<CommodityMark>),
      ]),
    )
    expect(m?.lines[0]).toBe(
      'The check at the end of 2026-11-30 fails though the amounts agree: the ledger’s tolerance option is negative, so Beancount fails it.',
    )
  })
  it('failing only below: counted, and pointed to the ledger errors (S0328 V2-5)', () => {
    const m = of(
      item('Assets:Broker'),
      mark('Assets:Broker', 'fails', [
        cm('USD', { state: 'fails', reconciled_through: null, transactions_since: null, failing_below: 2 }),
      ]),
    )
    expect(m?.lines).toEqual(['A check fails on 2 accounts below this one: see the ledger errors.'])
    const both = of(CHECKING, mark('Assets:Bank:Checking', 'fails', [failing({ failing_below: 1 })]))
    expect(both?.lines[0]).toMatch(/ A check also fails on 1 account below this one: see the ledger errors\.$/)
  })
  it('several commodities: the state that most needs you, a line each with its code', () => {
    const m = of(
      item('Assets:Broker'),
      mark('Assets:Broker', 'fails', [
        cm('USD'),
        failing({ commodity: 'VTI' }),
        cm('ZEN', { state: 'never_checked', reconciled_through: null, transactions_since: null, unchecked_holders: 1 }),
      ]),
    )
    expect(m?.state).toBe('fails')
    expect(m?.lines.map((l) => l.split(':')[0])).toEqual(['USD', 'VTI', 'ZEN'])
    expect(m?.lines[2]).toBe('ZEN: no check')
  })
})

describe('○ for a commodity with no check (MR3-4)', () => {
  it('"VTI: no check" beside the commodities that agree', () => {
    const m = of(
      item('Assets:Broker'),
      mark('Assets:Broker', 'not_reconciled', [
        cm('USD', { transactions_since: 0 }),
        cm('VTI', { state: 'never_checked', reconciled_through: null, transactions_since: null, unchecked_holders: 1 }),
      ]),
    )
    expect(m).toEqual<Marker>({
      state: 'unreconciled',
      title: 'Not reconciled yet',
      below: null,
      checkFails: false,
      lines: ['USD: reconciled through 2026-11-30 · 0 not yet checked since', 'VTI: no check'],
    })
  })
  it('one commodity with no check says its code', () => {
    const m = of(
      CHECKING,
      mark('Assets:Bank:Checking', 'not_reconciled', [
        cm('EUR', { state: 'never_checked', reconciled_through: null, transactions_since: null }),
      ]),
    )
    expect(m?.lines).toEqual(['No check in EUR'])
  })
})

describe('a collapsed parent: only what needs you (MR2-6; board 1, Bank collapsed)', () => {
  const node = (id: string, children: TreeNode<{ name: string; segment: string }>[] = []) => ({
    id,
    block: { name: id, segment: id.split(':').at(-1) ?? id },
    children,
  })
  const roots = [
    node('Assets', [
      node('Assets:Bank', [node('Assets:Bank:Checking'), node('Assets:Bank:Savings')]),
      node('Assets:India', [node('Assets:India:FD')]),
    ]),
  ]
  const own = new Map<string, Marker | null>([
    ['Assets:Bank:Checking', { state: 'fails', title: 'Check fails', below: null, checkFails: true, lines: ['x'] }],
    ['Assets:Bank:Savings', { state: 'reconciled', title: 'Reconciled', below: null, checkFails: false, lines: ['y'] }],
    [
      'Assets:India:FD',
      { state: 'unreconciled', title: 'Not reconciled yet', below: null, checkFails: false, lines: ['z'] },
    ],
  ])
  it('the failing rows under each row (a closed hidden account is no node, so never counted)', () => {
    const under = failingUnder(roots, own)
    expect(under.get('Assets:Bank')).toEqual([{ name: 'Assets:Bank:Checking', segment: 'Checking' }])
    expect(under.get('Assets')).toEqual([{ name: 'Assets:Bank:Checking', segment: 'Checking' }])
    expect(under.get('Assets:India') ?? []).toEqual([])
  })
  it('"Check fails · Checking"; with two, "Check fails · 2 accounts"', () => {
    const one = collapsedMarker(null, [{ name: 'Assets:Bank:Checking', segment: 'Checking' }], FACTS)
    expect(one).toEqual<Marker>({
      state: 'fails',
      title: 'Check fails',
      below: 'Checking',
      checkFails: false,
      lines: ['A check fails on Assets:Bank:Checking.'],
    })
    const two = collapsedMarker(
      null,
      [
        { name: 'Assets:Bank:Checking', segment: 'Checking' },
        { name: 'Assets:Bank:Savings', segment: 'Savings' },
      ],
      FACTS,
    )
    expect(two?.below).toBe('2 accounts')
    expect(two?.lines).toEqual(['Checks fail on 2 accounts under it: Assets:Bank:Checking, Assets:Bank:Savings.'])
  })
  it('never a calm state from below: nothing failing keeps the row’s own marker (or none)', () => {
    const calm: Marker = { state: 'reconciled', title: 'Reconciled', below: null, checkFails: false, lines: ['own'] }
    expect(collapsedMarker(calm, [], FACTS)).toBe(calm)
    expect(collapsedMarker(null, [], FACTS)).toBeNull()
  })
  it('the row’s own failing words stay, after what fails below', () => {
    const ownFails: Marker = {
      state: 'fails',
      title: 'Check fails',
      below: null,
      checkFails: true,
      lines: ['own words'],
    }
    const m = collapsedMarker(ownFails, [{ name: 'Assets:Bank:Checking', segment: 'Checking' }], FACTS)
    expect(m?.lines).toEqual(['A check fails on Assets:Bank:Checking.', 'own words'])
  })
  it('a calm own marker gives way to what fails below', () => {
    const calm: Marker = {
      state: 'unreconciled',
      title: 'Not reconciled yet',
      below: null,
      checkFails: false,
      lines: ['Never reconciled'],
    }
    const m = collapsedMarker(calm, [{ name: 'Assets:Bank:Checking', segment: 'Checking' }], FACTS)
    expect(m?.state).toBe('fails')
    expect(m?.lines).toEqual(['A check fails on Assets:Bank:Checking.'])
  })
  // S0337 fix round 1, V1 (the verifier's repro): a parent whose own check passes is `fails` by the subtree rule
  // (`failing_below`) when a check fails below it. Counting it too said "2 accounts" where one check fails.
  describe('only the accounts whose own check fails are counted (V1)', () => {
    const joint = item('Assets:Bank:Joint')
    const alice = item('Assets:Bank:Joint:Alice')
    const jointMark = mark('Assets:Bank:Joint', 'fails', [
      cm('EUR', { state: 'fails', reconciled_through: d('2026-11-30'), transactions_since: 0, failing_below: 1 }),
    ])
    const aliceMark = mark('Assets:Bank:Joint:Alice', 'fails', [
      cm('EUR', {
        state: 'fails',
        reconciled_through: null,
        transactions_since: null,
        newest_failing: { target: null, day_end: d('2026-11-30'), expected: '10.00', off_by: '-5.00' },
      } as Partial<CommodityMark>),
    ])
    const tree = [node('Assets', [node('Assets:Bank', [node('Assets:Bank:Joint', [node('Assets:Bank:Joint:Alice')])])])]
    it('must not pass: a parent failing only by what is below it is not counted beside that account', () => {
      const own = new Map<string, Marker | null>([
        ['Assets:Bank:Joint', of(joint, jointMark)],
        ['Assets:Bank:Joint:Alice', of(alice, aliceMark)],
      ])
      expect(own.get('Assets:Bank:Joint')?.checkFails).toBe(false)
      expect(own.get('Assets:Bank:Joint:Alice')?.checkFails).toBe(true)
      const m = collapsedMarker(null, failingUnder(tree, own).get('Assets:Bank') ?? [], FACTS)
      expect(m?.below).toBe('Alice')
      expect(m?.lines[0]).toBe('A check fails on Assets:Bank:Joint:Alice.')
    })
    it('a parent failing by an account the tree does not draw (a closed one) is still counted: nothing failing hides', () => {
      const own = new Map<string, Marker | null>([['Assets:Bank:Joint', of(joint, jointMark)]])
      const noAlice = [node('Assets', [node('Assets:Bank', [node('Assets:Bank:Joint')])])]
      const m = collapsedMarker(null, failingUnder(noAlice, own).get('Assets:Bank') ?? [], FACTS)
      expect(m?.state).toBe('fails')
      expect(m?.below).toBe('Joint')
    })
  })
  // S0337 fix round 1, V2: a collapsed parent read in a past period says when, as every marker does (Finance meaning 7)
  it('a past period: the collapsed parent says the date it is read at (V2)', () => {
    const past = { ...FACTS, asOf: d('2026-06-30') }
    const failingBelow = [{ name: 'Assets:Bank:Checking', segment: 'Checking' }]
    expect(collapsedMarker(null, failingBelow, past)?.lines).toEqual([
      'A check fails on Assets:Bank:Checking.',
      'As at the end of 2026-06-30.',
    ])
    const calm = of(CHECKING, mark('Assets:Bank:Checking', 'reconciled', [cm('EUR')]), past)
    expect(collapsedMarker(calm, failingBelow, past)?.lines.at(-1)).toBe('As at the end of 2026-06-30.')
    const ownFails = of(
      CHECKING,
      mark('Assets:Bank:Checking', 'fails', [
        cm('EUR', {
          state: 'fails',
          newest_failing: { target: null, day_end: d('2026-06-30'), expected: '1.00', off_by: '1.00' },
        } as Partial<CommodityMark>),
      ]),
      past,
    )
    const both = collapsedMarker(ownFails, failingBelow, past)
    expect(both?.lines.filter((l) => l === 'As at the end of 2026-06-30.')).toHaveLength(1) // said once
    expect(collapsedMarker(null, failingBelow, FACTS)?.lines).toEqual(['A check fails on Assets:Bank:Checking.'])
  })
  it('⌥J: every row in the tree’s order, collapsed ones included', () => {
    expect(treeOrder(roots)).toEqual([
      'Assets',
      'Assets:Bank',
      'Assets:Bank:Checking',
      'Assets:Bank:Savings',
      'Assets:India',
      'Assets:India:FD',
    ])
  })
})

describe('⌥J: the next account that needs you', () => {
  const order = ['A', 'B', 'C', 'D']
  const needs = new Set(['B', 'D'])
  it('after the active row, wrapping round', () => {
    expect(nextNeedingYou(order, null, needs)).toBe('B')
    expect(nextNeedingYou(order, 'B', needs)).toBe('D')
    expect(nextNeedingYou(order, 'C', needs)).toBe('D')
    expect(nextNeedingYou(order, 'D', needs)).toBe('B')
  })
  it('none other: null (the page says so)', () => {
    expect(nextNeedingYou(order, 'B', new Set(['B']))).toBeNull()
    expect(nextNeedingYou(order, null, new Set())).toBeNull()
  })
  it('an active row no longer in the order starts from the top', () => {
    expect(nextNeedingYou(order, 'Z', needs)).toBe('B')
  })
})
