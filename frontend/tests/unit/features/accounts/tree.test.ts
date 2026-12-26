// @vitest-environment node
// [CAP-ACCT-TREE] [INV-02] [INV-15] The Accounts page's tree, pure (S0329; A-accounts.md Part A §1 "The Accounts page",
// "Closed accounts", Columns "Balance"; Finance meaning 1-5; conventions §3; B.5 row "The tree and its reads"; boards
// 1 and 11). The tree is the list's: parents and the part of a name a row shows come from the server, never from
// taking a name apart; roots in the server's order. Closed accounts hide unless shown, and a parent no `open` names
// hides with them. The "incl." words name what a drawn row's figure holds that its drawn rows do not show, from served
// figures only: never a sum made here (B.5's must-not-pass "a balance summed in the window").
import { describe, expect, it } from 'vitest'

import type { AccountBalance, AccountItem } from '../../../../src/api/schemas'
import type { TreeNode } from '../../../../src/components/app/table/tree'
import {
  balanceWords,
  buildTree,
  commodityOrder,
  inclNotes,
  type AccountRow,
  type AccountTree,
  type TreeInput,
} from '../../../../src/features/accounts/tree'

const MINUS = '−'

type Item = AccountItem
type Fig = AccountBalance

function item(name: string, parent: string | null, segment: string, more: Record<string, unknown> = {}): Item {
  return {
    name,
    account_kind: 'Assets',
    declared: true,
    open_date: '2019-01-01',
    close_date: null,
    currencies: null,
    last_line: null,
    bank_ids: [],
    parent,
    segment,
    ...more,
  } as unknown as Item
}
const group = (name: string, parent: string | null, segment: string, kind = 'Assets'): Item =>
  item(name, parent, segment, { declared: false, open_date: null, account_kind: kind })

function fig(
  name: string,
  commodities: [string, string, string?, string?][],
  inClosed: AccountBalance['in_closed'] = null,
  more: Partial<Fig> = {},
): Fig {
  return {
    name,
    account_kind: 'Assets',
    basis: 'balance',
    commodities: commodities.map(([commodity, units, pending, own]) => ({
      commodity,
      units,
      cleared_units: units,
      pending_units: pending ?? '0.00',
      own_units: own ?? null,
    })),
    in_closed: inClosed,
    document_count: 0,
    ...more,
  } as unknown as Fig
}

// Board 1's Assets: Bank with its own 5.00 and a closed OldSavings (12.40), Checking with a pending −45.00
const ACCOUNTS: Item[] = [
  group('Assets', null, 'Assets'),
  item('Assets:Bank', 'Assets', 'Bank'),
  item('Assets:Bank:Checking', 'Assets:Bank', 'Checking'),
  item('Assets:Bank:OldSavings', 'Assets:Bank', 'OldSavings', { close_date: '2025-06-30' }),
  item('Assets:Bank:Savings', 'Assets:Bank', 'Savings'),
  item('Assets:Cash', 'Assets', 'Cash'),
  group('Expenses', null, 'Expenses', 'Expenses'),
  group('Expenses:Old', 'Expenses', 'Old', 'Expenses'),
  item('Expenses:Old:Gone', 'Expenses:Old', 'Gone', { close_date: '2024-01-01', account_kind: 'Expenses' }),
  item('Expenses:Food', 'Expenses', 'Food', { account_kind: 'Expenses' }),
]
const OLD = {
  account: 'Assets:Bank:OldSavings',
  close_date: '2025-06-30',
  units: [{ commodity: 'EUR', units: '12.40' }],
}
const IN_OLD = {
  accounts: 1,
  units: [{ commodity: 'EUR', units: '12.40' }],
  items: [OLD],
} as AccountBalance['in_closed']
const FIGS = new Map<string, Fig>(
  [
    fig('Assets', [['EUR', '16902.40', '-45.00', '0.00']], IN_OLD),
    fig('Assets:Bank', [['EUR', '16852.40', '-45.00', '5.00']], IN_OLD),
    fig('Assets:Bank:Checking', [['EUR', '6835.00', '-45.00']]),
    fig('Assets:Bank:OldSavings', [['EUR', '12.40']]),
    fig('Assets:Bank:Savings', [['EUR', '10000.00']]),
    fig('Assets:Cash', [['EUR', '50.00']]),
    fig('Expenses', [], null),
    fig('Expenses:Old', []),
    fig('Expenses:Old:Gone', []),
    fig('Expenses:Food', [['EUR', '12.50']]),
  ].map((f) => [f.name, f]),
)
const PRECISION = new Map([
  ['EUR', 2],
  ['INR', 2],
  ['USD', 2],
  ['VOO', 0],
  ['ZEN', 3],
])

function input(more: Partial<TreeInput> = {}): TreeInput {
  return {
    accounts: ACCOUNTS,
    balances: FIGS,
    rootOrder: ['Assets', 'Expenses'],
    precision: PRECISION,
    operating: ['EUR'],
    showClosed: false,
    matches: null,
    ...more,
  }
}
const names = (nodes: readonly TreeNode<AccountRow>[]): string[] => nodes.flatMap((n) => [n.id, ...names(n.children)])

describe('[CAP-ACCT-TREE] the tree from the list', () => {
  it('puts each account under the parent the server names, rows showing the server’s segment', () => {
    const t = buildTree(input({ showClosed: true }))
    expect(names(t.roots)).toEqual([
      'Assets',
      'Assets:Bank',
      'Assets:Bank:Checking',
      'Assets:Bank:OldSavings',
      'Assets:Bank:Savings',
      'Assets:Cash',
      'Expenses',
      'Expenses:Old',
      'Expenses:Old:Gone',
      'Expenses:Food',
    ])
    const bank = t.roots[0]?.children[0]?.block
    expect(bank?.segment).toBe('Bank')
    expect(bank?.root).toBe(false)
    expect(t.roots[0]?.block.root).toBe(true)
  })

  it('orders the roots as the server does (the kinds’ order), never by name', () => {
    const t = buildTree(input({ rootOrder: ['Expenses', 'Assets'] }))
    expect(t.roots.map((r) => r.id)).toEqual(['Expenses', 'Assets'])
    // without the figures, the list's order
    expect(buildTree(input({ rootOrder: [], balances: null })).roots.map((r) => r.id)).toEqual(['Assets', 'Expenses'])
  })

  it('draws an account whose parent the list does not hold as a root, never loses it', () => {
    const t = buildTree(input({ accounts: [item('Assets:Lost', 'Assets', 'Lost')] }))
    expect(t.roots.map((r) => r.id)).toEqual(['Assets:Lost'])
  })

  it('must not pass: a parent taken from the name: a parent the server does not name is not one', () => {
    // `Assets:Bank-X` starts like `Assets:Bank`, and the server places it under Assets
    const t = buildTree(
      input({
        accounts: [
          group('Assets', null, 'Assets'),
          item('Assets:Bank', 'Assets', 'Bank'),
          item('Assets:Bank-X', 'Assets', 'Bank-X'),
        ],
        balances: null,
      }),
    )
    expect(t.roots[0]?.children.map((c) => c.id)).toEqual(['Assets:Bank', 'Assets:Bank-X'])
  })
})

describe('[CAP-ACCT-TREE] closed accounts (MR2-6, MR3-1)', () => {
  it('hides a closed account, and a parent no open names whose accounts are all closed, unless shown', () => {
    const hidden = buildTree(input())
    expect(names(hidden.roots)).not.toContain('Assets:Bank:OldSavings')
    expect(names(hidden.roots)).not.toContain('Expenses:Old')
    expect(names(hidden.roots)).toContain('Assets:Bank')
    expect(hidden.closedCount).toBe(2)
    const shown = buildTree(input({ showClosed: true }))
    expect(names(shown.roots)).toContain('Assets:Bank:OldSavings')
    expect(names(shown.roots)).toContain('Expenses:Old:Gone')
  })

  it('keeps a declared parent whose accounts are all closed: it is open itself', () => {
    const t = buildTree(
      input({
        accounts: [
          group('Assets', null, 'Assets'),
          item('Assets:Bank', 'Assets', 'Bank'),
          item('Assets:Bank:Old', 'Assets:Bank', 'Old', { close_date: '2025-01-01' }),
        ],
        balances: null,
      }),
    )
    expect(names(t.roots)).toEqual(['Assets', 'Assets:Bank'])
  })
})

// S0329 fix round 1, V1: Beancount lets an account stay open under a closed one (a `close` on a parent leaves its
// children open unless the close_tree plugin runs). Its money must sit on a row: the closed parent stays drawn,
// marked closed, while something open is under it (A-accounts §1 "Closed accounts are hidden", never open ones).
const UNDER_CLOSED: Item[] = [
  group('Assets', null, 'Assets'),
  item('Assets:OldBank', 'Assets', 'OldBank', { close_date: '2025-06-30' }),
  item('Assets:OldBank:Savings', 'Assets:OldBank', 'Savings'),
  item('Assets:OldBank:Gone', 'Assets:OldBank', 'Gone', { close_date: '2025-06-30' }),
]

describe('[CAP-ACCT-TREE] an open account under a closed one (S0329 fix round 1, V1)', () => {
  it('is drawn while closed accounts are hidden, under its closed parent marked closed', () => {
    const t = buildTree(input({ accounts: UNDER_CLOSED, balances: null }))
    expect(names(t.roots)).toEqual(['Assets', 'Assets:OldBank', 'Assets:OldBank:Savings'])
    expect(t.roots[0]?.children[0]?.block.closeDate).toBe('2025-06-30')
    expect(t.closedCount).toBe(2)
  })

  it('a search that finds it draws it; only a closed match that is not drawn is counted as hidden (MR3-11)', () => {
    const found = buildTree(
      input({ accounts: UNDER_CLOSED, balances: null, matches: new Set(['Assets:OldBank:Savings']) }),
    )
    expect(names(found.roots)).toEqual(['Assets', 'Assets:OldBank', 'Assets:OldBank:Savings'])
    expect(found.hiddenClosedMatches).toBe(0)
    // the closed parent matches and is drawn (an open account is under it): not hidden; its closed child is
    const parent = buildTree(
      input({ accounts: UNDER_CLOSED, balances: null, matches: new Set(['Assets:OldBank', 'Assets:OldBank:Gone']) }),
    )
    expect(names(parent.roots)).toEqual(['Assets', 'Assets:OldBank', 'Assets:OldBank:Savings'])
    expect(parent.hiddenClosedMatches).toBe(1)
  })

  it('must not pass: money on no row: the drawn closed parent says its own part itself, never as hidden money', () => {
    const gone = {
      account: 'Assets:OldBank:Gone',
      close_date: '2025-06-30',
      units: [{ commodity: 'EUR', units: '2.00' }],
    }
    const own = { account: 'Assets:OldBank', close_date: '2025-06-30', units: [{ commodity: 'EUR', units: '3.00' }] }
    const inAssets = {
      accounts: 2,
      units: [{ commodity: 'EUR', units: '5.00' }],
      items: [own, gone],
    } as AccountBalance['in_closed']
    const inBank = {
      accounts: 1,
      units: [{ commodity: 'EUR', units: '2.00' }],
      items: [gone],
    } as AccountBalance['in_closed']
    const figs = new Map<string, Fig>(
      [
        fig('Assets', [['EUR', '1005.00', '0.00', '0.00']], inAssets),
        fig('Assets:OldBank', [['EUR', '1005.00', '0.00', '3.00']], inBank),
        fig('Assets:OldBank:Savings', [['EUR', '1000.00']]),
        fig('Assets:OldBank:Gone', [['EUR', '2.00']]),
      ].map((f) => [f.name, f]),
    )
    const t = buildTree(input({ accounts: UNDER_CLOSED, balances: figs }))
    const shown = names(t.roots)
    const n = notesOf(t, shown, figs, false, UNDER_CLOSED)
    expect(n.get('Assets:OldBank')?.words).toBe('incl. 3.00 EUR on OldBank itself, 2.00 EUR in 1 closed account')
    // Assets says nothing: OldBank is a row, Gone is said on it; never "5.00 EUR in 2 closed accounts"
    expect(n.has('Assets')).toBe(false)
  })
})

describe('[CAP-ACCT-FILTERS] the search (matches, their ancestors and what is under them)', () => {
  it('draws the matches with their ancestors and everything under a match', () => {
    const t = buildTree(input({ matches: new Set(['Assets:Bank']) }))
    expect(names(t.roots)).toEqual(['Assets', 'Assets:Bank', 'Assets:Bank:Checking', 'Assets:Bank:Savings'])
    const leaf = buildTree(input({ matches: new Set(['Assets:Cash']) }))
    expect(names(leaf.roots)).toEqual(['Assets', 'Assets:Cash'])
  })

  it('counts matches hidden as closed, so the page can say a closed account matches (MR3-11)', () => {
    const t = buildTree(input({ matches: new Set(['Assets:Bank:OldSavings']) }))
    expect(t.roots).toEqual([])
    expect(t.hiddenClosedMatches).toBe(1)
    const shown = buildTree(input({ matches: new Set(['Assets:Bank:OldSavings']), showClosed: true }))
    expect(names(shown.roots)).toEqual(['Assets', 'Assets:Bank', 'Assets:Bank:OldSavings'])
    expect(shown.hiddenClosedMatches).toBe(0)
  })
})

describe('[CAP-ACCT-TREE] [L3-08] the Balance cell’s words (Finance meaning 1-5; UX-D29, MR2-3, MR3-23)', () => {
  it('shows each amount with its code at its display precision, padded and never rounded', () => {
    const w = balanceWords(
      fig('X', [
        ['EUR', '1234.5'],
        ['ZEN', '12.3456'],
      ]),
      PRECISION,
      ['EUR'],
    )
    expect(w.shown.map((f) => f.text)).toEqual(['1,234.50 EUR', '12.3456 ZEN'])
  })

  it('says the pending part inside the balance: "incl. −45.00 EUR pending"', () => {
    const w = balanceWords(fig('X', [['EUR', '6835.00', '-45.00']]), PRECISION, ['EUR'])
    expect(w.shown[0]?.pending).toBe(`incl. ${MINUS}45.00 EUR pending`)
    expect(balanceWords(fig('X', [['EUR', '6835.00', '0']]), PRECISION, ['EUR']).shown[0]?.pending).toBeNull()
  })

  it('shows two commodities, the operating currencies first in the ledger’s order, then "+N more" (S.7, 2.10)', () => {
    const w = balanceWords(
      fig('X', [
        ['EUR', '1.00'],
        ['INR', '2293687.30'],
        ['USD', '40.00'],
        ['VOO', '25'],
        ['ZEN', '12.345'],
      ]),
      PRECISION,
      ['USD', 'INR'],
    )
    expect(w.shown.map((f) => f.text)).toEqual(['40.00 USD', '22,93,687.30 INR'])
    expect(w.more).toBe('+3 more')
    expect(w.all.map((f) => f.commodity)).toEqual(['USD', 'INR', 'EUR', 'VOO', 'ZEN'])
  })

  it('shows a zero as the server sends it, with no sign, and nothing for no posting in scope', () => {
    expect(balanceWords(fig('X', [['EUR', '0.00']]), PRECISION, []).shown[0]?.text).toBe('0.00 EUR')
    expect(balanceWords(fig('X', []), PRECISION, []).shown).toEqual([])
    expect(balanceWords(null, PRECISION, []).shown).toEqual([])
  })

  it('reads no meaning from a kind: a negative card balance and income as stored (MR14)', () => {
    expect(balanceWords(fig('X', [['EUR', '-1212.65']]), PRECISION, []).shown[0]?.text).toBe(`${MINUS}1,212.65 EUR`)
  })

  it('draws a commodity whose display precision is over 20 decimals, never failing the tree (V5)', () => {
    const f = fig('Assets:Wallet', [['DUST', '1.5']])
    expect(balanceWords(f, new Map([['DUST', 21]]), []).shown[0]?.text).toBe(`1.5${'0'.repeat(19)} DUST`)
  })

  it('orders codes with no operating currency by code', () => {
    expect(commodityOrder(['VOO', 'EUR', 'USD'], [])).toEqual(['EUR', 'USD', 'VOO'])
  })
})

const segments = (n: string) => ACCOUNTS.find((a) => a.name === n)?.segment ?? n
/** The notes of the rows `shown` (the rows on screen, after a collapse) of the tree `t`. */
function notesOf(
  t: AccountTree,
  shown: readonly string[],
  figs: ReadonlyMap<string, Fig>,
  showClosed: boolean,
  accounts = ACCOUNTS,
) {
  return inclNotes({
    shown,
    inTree: t.inTree,
    figures: figs,
    parentOf: t.parentOf,
    segmentOf: (n) => accounts.find((a) => a.name === n)?.segment ?? n,
    showClosed,
    precision: PRECISION,
    operating: ['EUR'],
  })
}
const notesFor = (shown: string[], figs = FIGS, showClosed = false) =>
  notesOf(buildTree(input({ showClosed, balances: figs })), shown, figs, showClosed)
/** Notes over a parent map the test extends with accounts the list fixture does not hold. */
function notesWith(shown: string[], figs: ReadonlyMap<string, Fig>, parents: Map<string, string | null>) {
  // the closed accounts the test adds are hidden: the tree of the list fixture, closed accounts hidden
  const inTree = buildTree(input({ balances: figs })).inTree
  return inclNotes({
    shown,
    inTree,
    figures: figs,
    parentOf: parents,
    segmentOf: segments,
    showClosed: false,
    precision: PRECISION,
    operating: ['EUR'],
  })
}

describe('[CAP-ACCT-TREE] [INV-02] the "incl." words (MR3-1, MR4-6, MR4-25; conventions §3)', () => {
  const EXPANDED = ['Assets', 'Assets:Bank', 'Assets:Bank:Checking', 'Assets:Bank:Savings', 'Assets:Cash']

  it('names a parent’s own postings and the closed money of its hidden accounts: board 1’s Bank', () => {
    const n = notesFor(EXPANDED)
    expect(n.get('Assets:Bank')?.words).toBe('incl. 5.00 EUR on Bank itself, 12.40 EUR in 1 closed account')
    expect(n.get('Assets:Bank')?.lines).toEqual([
      { label: 'Posted on Bank itself', closed: null, amount: '5.00 EUR' },
      { label: 'Assets:Bank:OldSavings', closed: 'closed 2025-06-30', amount: '12.40 EUR' },
    ])
    expect(n.get('Assets:Bank')?.closed).toBe(true)
    // the closed money is said once, on the nearest drawn parent; Assets' own part is zero
    expect(n.has('Assets')).toBe(false)
    expect(n.has('Assets:Bank:Checking')).toBe(false)
  })

  it('a collapsed parent says what its hidden rows hold that no row shows: board 1’s collapsed Assets (MR4-25)', () => {
    // board 1: "Collapse Assets and its row says the same": Bank's own postings and the closed money
    const n = notesFor(['Assets', 'Expenses'])
    expect(n.get('Assets')?.words).toBe('incl. 5.00 EUR on Bank itself, 12.40 EUR in 1 closed account')
    expect(n.get('Assets')?.lines).toEqual([
      { label: 'Posted on Assets:Bank itself', closed: null, amount: '5.00 EUR' },
      { label: 'Assets:Bank:OldSavings', closed: 'closed 2025-06-30', amount: '12.40 EUR' },
    ])
    // with closed accounts shown, the collapse still hides Bank's own part; OldSavings is a row like Checking
    const shown = notesFor(['Assets', 'Expenses'], FIGS, true)
    expect(shown.get('Assets')?.words).toBe('incl. 5.00 EUR on Bank itself')
    expect(shown.get('Assets')?.closed).toBe(false)
  })

  it('says nothing of the rows a search leaves out: only a collapse hides a row whose own part is said', () => {
    // the search finds Cash: Bank is not in the tree, so Assets does not say Bank's own 5.00
    const t = buildTree(input({ matches: new Set(['Assets:Cash']) }))
    const n = notesOf(t, ['Assets', 'Assets:Cash'], FIGS, false)
    expect(n.get('Assets')?.words).toBe('incl. 12.40 EUR in 1 closed account')
  })

  it('must not pass: a sum made in the window: hidden rows’ own postings of two accounts are counted, not added', () => {
    const figs = new Map(FIGS)
    figs.set('Assets:Cash', fig('Assets:Cash', [['EUR', '50.00', '0.00', '7.00']]))
    const accounts = [...ACCOUNTS, item('Assets:Cash:Purse', 'Assets:Cash', 'Purse')]
    figs.set('Assets:Cash:Purse', fig('Assets:Cash:Purse', [['EUR', '43.00']]))
    const t = buildTree(input({ accounts, balances: figs }))
    const n = notesOf(t, ['Assets', 'Expenses'], figs, false, accounts)
    expect(n.get('Assets')?.words).toBe(
      'incl. money posted directly on 2 parent accounts, 12.40 EUR in 1 closed account',
    )
    expect(n.get('Assets')?.lines.map((l) => `${l.label} ${l.amount}`)).toEqual([
      'Posted on Assets:Bank itself 5.00 EUR',
      'Posted on Assets:Cash itself 7.00 EUR',
      'Assets:Bank:OldSavings 12.40 EUR',
    ])
    expect(n.get('Assets')?.words).not.toMatch(/12\.00/)
  })

  it('says nothing about closed money while closed accounts are shown: they are rows', () => {
    const n = notesFor([...EXPANDED, 'Assets:Bank:OldSavings'], FIGS, true)
    expect(n.get('Assets:Bank')?.words).toBe('incl. 5.00 EUR on Bank itself')
    expect(n.get('Assets:Bank')?.closed).toBe(false)
  })

  it('says a sum of zero as accounts still holding money, never "0.00 EUR in 2 closed accounts" (S0324 RT F4)', () => {
    const items = [
      { account: 'Assets:Bank:OldSavings', close_date: '2025-06-30', units: [{ commodity: 'EUR', units: '5.00' }] },
      { account: 'Assets:Bank:Other', close_date: '2025-07-01', units: [{ commodity: 'EUR', units: '-5.00' }] },
    ]
    const zero = { accounts: 2, units: [{ commodity: 'EUR', units: '0.00' }], items } as AccountBalance['in_closed']
    const figs = new Map(FIGS)
    figs.set('Assets', fig('Assets', [['EUR', '16890.00']], zero))
    figs.set('Assets:Bank', fig('Assets:Bank', [['EUR', '16840.00']], zero))
    const parents = new Map(buildTree(input({ showClosed: true })).parentOf)
    parents.set('Assets:Bank:Other', 'Assets:Bank')
    const n = notesWith(EXPANDED, figs, parents)
    expect(n.get('Assets:Bank')?.words).toBe('incl. 2 closed accounts still holding money')
    expect(n.get('Assets:Bank')?.lines.map((l) => l.amount)).toEqual(['5.00 EUR', `${MINUS}5.00 EUR`])
    expect(n.get('Assets:Bank')?.words).not.toMatch(/0\.00/)
  })

  it('must not pass: a sum made in the window: a row’s share that is not one served sum is counted, not added', () => {
    // Assets holds two closed accounts of its own (Old1, Old2) and Bank's OldSavings: drawn expanded, Bank says
    // OldSavings and Assets' share is Old1 and Old2, which no served figure sums
    const a1 = { account: 'Assets:Old1', close_date: '2025-01-01', units: [{ commodity: 'EUR', units: '1.00' }] }
    const a2 = { account: 'Assets:Old2', close_date: '2025-01-02', units: [{ commodity: 'EUR', units: '2.00' }] }
    const all = {
      accounts: 3,
      units: [{ commodity: 'EUR', units: '15.40' }],
      items: [a1, a2, OLD],
    } as AccountBalance['in_closed']
    const figs = new Map(FIGS)
    figs.set('Assets', fig('Assets', [['EUR', '16905.40']], all))
    const parents = new Map(buildTree(input({ showClosed: true })).parentOf)
    parents.set('Assets:Old1', 'Assets')
    parents.set('Assets:Old2', 'Assets')
    const n = notesWith(EXPANDED, figs, parents)
    expect(n.get('Assets')?.words).toBe('incl. money in 2 closed accounts')
    expect(n.get('Assets')?.lines.map((l) => `${l.label} ${l.amount}`)).toEqual([
      'Assets:Old1 1.00 EUR',
      'Assets:Old2 2.00 EUR',
    ])
    expect(n.get('Assets:Bank')?.words).toBe('incl. 5.00 EUR on Bank itself, 12.40 EUR in 1 closed account')
    // collapsed, Assets' share is every closed account below it: the server's sum
    const collapsed = notesWith(['Assets', 'Expenses'], figs, parents)
    expect(collapsed.get('Assets')?.words).toBe('incl. 5.00 EUR on Bank itself, 15.40 EUR in 3 closed accounts')
  })

  it('lists several commodities of one part joined with "and", operating currencies first', () => {
    const figs = new Map(FIGS)
    figs.set(
      'Assets:Bank',
      fig('Assets:Bank', [
        ['USD', '1.00', '0.00', '3.00'],
        ['EUR', '16852.40', '0.00', '5.00'],
      ]),
    )
    expect(notesFor(EXPANDED, figs, true).get('Assets:Bank')?.words).toBe('incl. 5.00 EUR and 3.00 USD on Bank itself')
  })
})
