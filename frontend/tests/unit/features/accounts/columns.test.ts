// [CAP-ACCT-CUSTOM-ROOTS] [INV-09] The Accounts tree's Account cell (S0329 fix round 1, V4; A-accounts.md Part A §1
// Columns "Account", MR4): a root whose name is not its kind shows the kind muted after it ("Vermoegen · Assets"); a
// root named as its kind, and every row below a root, show none.
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import { h } from 'vue'

import { ACCOUNT_COLUMNS } from '../../../../src/features/accounts/columns'
import type { AccountRow } from '../../../../src/features/accounts/tree'

function row(more: Partial<AccountRow>): AccountRow {
  return {
    name: 'Assets',
    segment: 'Assets',
    kind: 'Assets',
    root: true,
    declared: false,
    openDate: null,
    closeDate: null,
    currencies: null,
    lastLine: null,
    documents: null,
    basis: null,
    balance: null,
    ...more,
  }
}

/** The Account cell's parts, as drawn side by side ("Vermoegen", "· Assets"). */
const accountText = (r: AccountRow): string => {
  const column = ACCOUNT_COLUMNS.find((c) => c.id === 'account')
  if (column === undefined) throw new Error('no Account column')
  return mount({ render: () => h(column.cell, { block: r }) })
    .findAll('.ft-account > span')
    .map((s) => s.text())
    .filter((t) => t !== '') // S0337: the marker's place is empty on a row with no marker
    .join(' ')
}

describe('[CAP-ACCT-CUSTOM-ROOTS] the root’s kind after a name of another word (MR4)', () => {
  it('shows "Vermoegen · Assets" for a root named Vermoegen of the Assets kind', () => {
    expect(accountText(row({ name: 'Vermoegen', segment: 'Vermoegen' }))).toBe('Vermoegen · Assets')
  })
  it('shows no kind for a root named as its kind, nor below a root', () => {
    expect(accountText(row({}))).toBe('Assets')
    expect(accountText(row({ name: 'Vermoegen:Bank', segment: 'Bank', root: false, declared: true }))).toBe('Bank')
  })
})
