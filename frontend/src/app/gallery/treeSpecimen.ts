// The gallery tree page's invented accounts (S0312; INV-23): board 1's tree (Assets with Bank and India, Liabilities,
// Equity, Income, Expenses with Food), each with an invented balance text; `extra` more leaves under Expenses:Spread
// for the virtualisation check. A root is drawn semibold; a parent no account was opened under is muted (board 1's
// "Interest"). The balance is plain text here: the real figures are the Accounts page's (UI1a).
import { h, type FunctionalComponent } from 'vue'

import type { TreeNode } from '../../components/app/table/tree'
import type { CellProps, TableColumn } from '../../components/app/table/types'

export interface GalleryAccount {
  readonly name: string
  readonly leaf: string
  readonly declared: boolean
  readonly root: boolean
  readonly balance: string
}

type Spec = readonly [string, string] | readonly [string, string, readonly Spec[]]

/* eslint-disable no-restricted-syntax -- invented accounts (INV-23): a tree's root names, as the server sends them */
const BOARD: readonly Spec[] = [
  [
    'Assets',
    '16,902.40 EUR',
    [
      [
        'Bank',
        '16,852.40 EUR',
        [
          ['Checking', '6,835.00 EUR'],
          ['Savings', '10,000.00 EUR'],
        ],
      ],
      ['Brokerage', '40.00 USD'],
      ['Cash', '50.00 EUR'],
      [
        'India',
        '22,93,687.30 INR',
        [
          ['FD', '1,50,000.00 INR'],
          ['Savings', '21,43,687.30 INR'],
        ],
      ],
    ],
  ],
  ['Liabilities', '−1,212.65 EUR', [['Card', '−1,212.65 EUR']]],
  [
    'Equity',
    '−2,012.00 EUR',
    [
      ['Adjustments', '−12.00 EUR'],
      ['Opening-Balances', '−2,000.00 EUR'],
    ],
  ],
  [
    'Income',
    '−38,400.00 EUR',
    [
      ['Interest', '−7,987.50 INR', [['FD', '−7,987.50 INR']]],
      ['Salary', '−38,400.00 EUR'],
    ],
  ],
  [
    'Expenses',
    '22,662.35 EUR',
    [
      ['Bank-Fees', '12.00 EUR'],
      [
        'Food',
        '6,450.35 EUR',
        [
          ['Groceries', '5,210.35 EUR'],
          ['Restaurants', '1,240.00 EUR'],
        ],
      ],
      ['Health', '540.00 EUR'],
      ['Housing', '14,400.00 EUR'],
      ['Shopping', '1,260.00 EUR'],
    ],
  ],
]
/* eslint-enable no-restricted-syntax */

function build(spec: Spec, parent: string | null): TreeNode<GalleryAccount> {
  const [leaf, balance] = spec
  const children = spec.length === 3 ? spec[2] : []
  const name = parent === null ? leaf : `${parent}:${leaf}`
  return {
    id: name,
    // a root and board 1's "Interest" have no `open` of their own
    block: { name, leaf, root: parent === null, declared: parent !== null && name !== 'Income:Interest', balance },
    children: children.map((c) => build(c, name)),
  }
}

/** Board 1's tree; with `extra`, that many more leaves under Expenses:Spread (named `Item-00001`…). */
export function makeAccountTree(extra = 0): TreeNode<GalleryAccount>[] {
  const roots = BOARD.map((s) => build(s, null))
  if (extra === 0) return roots
  const spread: TreeNode<GalleryAccount> = {
    id: 'Expenses:Spread',
    block: { name: 'Expenses:Spread', leaf: 'Spread', root: false, declared: false, balance: '' },
    children: Array.from({ length: extra }, (_, i) => {
      const leaf = `Item-${String(i + 1).padStart(5, '0')}`
      const name = `Expenses:Spread:${leaf}`
      return { id: name, block: { name, leaf, root: false, declared: true, balance: '1.00 EUR' }, children: [] }
    }),
  }
  // under the last root (board 1's Expenses)
  return roots.map((r, i) => (i === roots.length - 1 ? { ...r, children: [...r.children, spread] } : r))
}

const AccountCell: FunctionalComponent<CellProps<GalleryAccount, never>> = ({ block }) =>
  h(
    'span',
    {
      class: [
        'ft-account',
        block.root ? 'font-semibold' : '',
        block.declared || block.root ? '' : 'text-muted-foreground',
      ],
    },
    block.leaf,
  )
const BalanceCell: FunctionalComponent<CellProps<GalleryAccount, never>> = ({ block }) =>
  h('span', { class: 'tabular-nums whitespace-nowrap' }, block.balance)

export const TREE_COLUMNS: readonly TableColumn<GalleryAccount, never>[] = [
  {
    id: 'account',
    header: 'Account',
    scope: 'block',
    kind: 'text',
    width: { initial: 420, min: 200 },
    pinned: true,
    hideable: false,
    cell: AccountCell,
    copyText: (a) => a.name,
  },
  {
    id: 'balance',
    header: 'Balance',
    scope: 'block',
    kind: 'text',
    align: 'end',
    width: { initial: 220, min: 120 },
    cell: BalanceCell,
    copyText: (a) => a.balance,
  },
]
