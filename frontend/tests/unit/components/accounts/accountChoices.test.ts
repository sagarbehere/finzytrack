// [BL-0420] [INV-15] [CAP-UI-PICKERS] The account combobox's choices (S0241; A-transactions.md Part B, B.1.9): the
// declared accounts only (INV-15: the typed text is never a choice), filtered by any part of the name with case ignored
// and the same Unicode form on both sides; `openOn` keeps the accounts open on that date by Beancount 3.2.0's rule
// (`validate_active_accounts` over its sort order: an `open` sorts before the day's transactions and a `close` after
// them, so an account is open from its open date through its close date) plus the value already held, marked; with no
// `openOn` (a filter) every account is listed and a closed one is marked "closed".
// S0245 (BL-0421's lane follow-up; owner, 2026-12-05: "Parents in the list (Recommended)"): the use is a required,
// typed choice. A filter (`use: 'filter'`) also lists each parent `accounts.list` answers (`declared: false`, no dates),
// unmarked, as "X (and sub-accounts)"; a posting (`use: 'posting'`) never lists a parent, not when typed exactly, not
// when held (INV-15).
// Must not pass: the typed text becomes a choice; a closed account dropped from a filter's list; an account closed the
// day before `openOn` listed unmarked; the held value dropped; a parent offered for a posting; a parent marked.
import { describe, expect, it } from 'vitest'

import type { CatalogAccount } from '../../../../src/catalog/accounts'
import {
  accountChoices,
  isOpenOn,
  noMatchText,
  postingNoMatch,
  NO_ACCOUNT_MATCHES,
} from '../../../../src/components/app/accounts/choices'
import { parseCivilDate, type CivilDate } from '../../../../src/domain/brands'

const d = (s: string) => parseCivilDate(s) as CivilDate
const acc = (name: string, open = '2020-01-01', close: string | null = null): CatalogAccount =>
  ({ name, account_kind: 'Kind', declared: true, open_date: open, close_date: close }) as unknown as CatalogAccount

const LIST = [
  acc('Assets:Bank:Checking'),
  acc('Assets:Old Savings', '2019-03-01', '2024-06-30'),
  acc('Expenses:Cafe\u0301'), // "Caf\u00e9" written with a combining accent
  acc('Expenses:Food:Groceries'),
  acc('Expenses:New Hobby', '2026-11-01'),
]
const names = (cs: readonly { name: string }[]) => cs.map((c) => c.name)

describe('accountChoices: search', () => {
  it('lists every account, in the list’s order, when nothing is typed', () => {
    expect(names(accountChoices(LIST, { use: 'filter', search: '' }))).toEqual(LIST.map((a) => a.name))
  })

  it('matches any part of the name with case ignored', () => {
    expect(names(accountChoices(LIST, { use: 'filter', search: 'food' }))).toEqual(['Expenses:Food:Groceries'])
    expect(names(accountChoices(LIST, { use: 'filter', search: 'BANK:CH' }))).toEqual(['Assets:Bank:Checking'])
    expect(names(accountChoices(LIST, { use: 'filter', search: 'S:' }))).toEqual([
      'Assets:Bank:Checking',
      'Assets:Old Savings',
      'Expenses:Cafe\u0301',
      'Expenses:Food:Groceries',
      'Expenses:New Hobby',
    ])
  })

  it('finds a name written with a combining accent from the composed letter, and the other way round', () => {
    expect(names(accountChoices(LIST, { use: 'filter', search: 'caf\u00e9' }))).toEqual(['Expenses:Cafe\u0301'])
    const composed = [acc('Expenses:Caf\u00e9')]
    expect(names(accountChoices(composed, { use: 'filter', search: 'cafe\u0301' }))).toEqual(['Expenses:Caf\u00e9'])
  })

  it('never offers the typed text as a choice (INV-15): no match gives no choice', () => {
    expect(accountChoices(LIST, { use: 'filter', search: 'Expenses:Invented' })).toEqual([])
    expect(accountChoices([], { use: 'filter', search: '' })).toEqual([])
  })

  it('a surrounding space is part of the search, not dropped (nothing is guessed)', () => {
    expect(names(accountChoices(LIST, { use: 'filter', search: ' Savings' }))).toEqual(['Assets:Old Savings'])
    expect(accountChoices(LIST, { use: 'filter', search: 'Savings ' })).toEqual([])
  })

  it('says what was typed when nothing matches', () => {
    expect(noMatchText('xyz')).toBe('No account matches “xyz”.')
  })
})

describe('accountChoices: closed accounts and openOn', () => {
  it('with no openOn (a filter) lists a closed account, marked closed', () => {
    const cs = accountChoices(LIST, { use: 'filter', search: 'savings' })
    expect(cs).toEqual([{ name: 'Assets:Old Savings', mark: 'closed', parent: false }])
    expect(accountChoices(LIST, { use: 'filter', search: 'checking' })).toEqual([
      { name: 'Assets:Bank:Checking', mark: null, parent: false },
    ])
  })

  it('isOpenOn: from the open date through the close date (Beancount 3.2.0)', () => {
    const a = acc('X', '2020-01-10', '2024-06-30')
    expect(isOpenOn(a, d('2020-01-09'))).toBe(false)
    expect(isOpenOn(a, d('2020-01-10'))).toBe(true) // the open sorts before the day's transactions
    expect(isOpenOn(a, d('2024-06-30'))).toBe(true) // the close sorts after them
    expect(isOpenOn(a, d('2024-07-01'))).toBe(false)
    expect(isOpenOn(acc('Y', '2020-01-10'), d('2999-12-31'))).toBe(true)
  })

  it('with openOn lists only the accounts open on that date', () => {
    expect(names(accountChoices(LIST, { use: 'posting', search: '', openOn: d('2025-01-01') }))).toEqual([
      'Assets:Bank:Checking',
      'Expenses:Cafe\u0301',
      'Expenses:Food:Groceries',
    ])
    expect(names(accountChoices(LIST, { use: 'posting', search: '', openOn: d('2024-06-30') }))).toContain(
      'Assets:Old Savings',
    )
    expect(names(accountChoices(LIST, { use: 'posting', search: '', openOn: d('2026-11-01') }))).toContain(
      'Expenses:New Hobby',
    )
  })

  it('keeps the value already held when it is not open on that date, marked', () => {
    const closed = accountChoices(LIST, {
      use: 'posting',
      search: '',
      openOn: d('2025-01-01'),
      held: 'Assets:Old Savings',
    })
    expect(closed).toContainEqual({ name: 'Assets:Old Savings', mark: 'closed', parent: false })
    const early = accountChoices(LIST, {
      use: 'posting',
      search: '',
      openOn: d('2025-01-01'),
      held: 'Expenses:New Hobby',
    })
    expect(early).toContainEqual({ name: 'Expenses:New Hobby', mark: 'not open yet', parent: false })
    // in the list's order
    expect(names(closed)).toEqual([
      'Assets:Bank:Checking',
      'Assets:Old Savings',
      'Expenses:Cafe\u0301',
      'Expenses:Food:Groceries',
    ])
  })

  it('the held value still follows the search', () => {
    const cs = accountChoices(LIST, {
      use: 'posting',
      search: 'food',
      openOn: d('2025-01-01'),
      held: 'Assets:Old Savings',
    })
    expect(names(cs)).toEqual(['Expenses:Food:Groceries'])
  })

  it('a held value open on that date is not marked; one the ledger does not declare is never invented', () => {
    expect(
      accountChoices(LIST, {
        use: 'posting',
        search: 'checking',
        openOn: d('2025-01-01'),
        held: 'Assets:Bank:Checking',
      }),
    ).toEqual([{ name: 'Assets:Bank:Checking', mark: null, parent: false }])
    expect(
      names(accountChoices(LIST, { use: 'posting', search: '', openOn: d('2025-01-01'), held: 'Expenses:Gone' })),
    ).not.toContain('Expenses:Gone')
  })
})

const parent = (name: string): CatalogAccount =>
  ({ name, account_kind: 'Kind', declared: false, open_date: null, close_date: null }) as unknown as CatalogAccount

/** The catalog's order (by name), parents among the declared accounts, as `accounts.list` answers. */
const WITH_PARENTS = [
  parent('Assets'),
  parent('Assets:Bank'),
  acc('Assets:Bank:Checking'),
  acc('Assets:Old Savings', '2019-03-01', '2024-06-30'),
  parent('Expenses'),
  parent('Expenses:Food'),
  acc('Expenses:Food:Groceries'),
]

describe('accountChoices: parents (S0245)', () => {
  it('a filter lists every parent in the list’s order, unmarked, as a parent', () => {
    const cs = accountChoices(WITH_PARENTS, { use: 'filter', search: '' })
    expect(cs).toEqual([
      { name: 'Assets', mark: null, parent: true },
      { name: 'Assets:Bank', mark: null, parent: true },
      { name: 'Assets:Bank:Checking', mark: null, parent: false },
      { name: 'Assets:Old Savings', mark: 'closed', parent: false },
      { name: 'Expenses', mark: null, parent: true },
      { name: 'Expenses:Food', mark: null, parent: true },
      { name: 'Expenses:Food:Groceries', mark: null, parent: false },
    ])
  })

  it('a filter finds a parent by any part of its name', () => {
    expect(names(accountChoices(WITH_PARENTS, { use: 'filter', search: 'food' }))).toEqual([
      'Expenses:Food',
      'Expenses:Food:Groceries',
    ])
    expect(names(accountChoices(WITH_PARENTS, { use: 'filter', search: 'expenses' }))[0]).toBe('Expenses')
  })

  it('must not pass: a posting is offered a parent (typed exactly, held, with and without openOn; INV-15)', () => {
    const declared = ['Assets:Bank:Checking', 'Assets:Old Savings', 'Expenses:Food:Groceries']
    expect(names(accountChoices(WITH_PARENTS, { use: 'posting', search: '' }))).toEqual(declared)
    expect(accountChoices(WITH_PARENTS, { use: 'posting', search: 'Expenses:Food', held: 'Expenses:Food' })).toEqual([
      { name: 'Expenses:Food:Groceries', mark: null, parent: false },
    ])
    expect(
      names(accountChoices(WITH_PARENTS, { use: 'posting', search: '', openOn: d('2025-01-01'), held: 'Expenses' })),
    ).toEqual(['Assets:Bank:Checking', 'Expenses:Food:Groceries'])
    expect(
      accountChoices(WITH_PARENTS, { use: 'posting', search: '', openOn: d('2025-01-01') }).some((c) => c.parent),
    ).toBe(false)
  })

  it('a posting’s held name that became a parent in the new ledger version leaves the choices, unmarked', () => {
    // version 1: `Expenses:Food` opened; version 2: its `open` removed, so it comes back as a parent
    const v1 = accountChoices([acc('Expenses:Food')], { use: 'posting', search: '', held: 'Expenses:Food' })
    expect(v1).toEqual([{ name: 'Expenses:Food', mark: null, parent: false }])
    const v2 = accountChoices([parent('Expenses:Food'), acc('Expenses:Food:Groceries')], {
      use: 'posting',
      search: '',
      openOn: d('2025-01-01'),
      held: 'Expenses:Food',
    })
    expect(names(v2)).toEqual(['Expenses:Food:Groceries'])
  })

  it('one name answered both as a parent and declared (a broken answer) gives one declared choice', () => {
    const both = [parent('Expenses:Food'), acc('Expenses:Food'), acc('Expenses:Food:Groceries')]
    expect(accountChoices(both, { use: 'filter', search: 'food' })).toEqual([
      { name: 'Expenses:Food', mark: null, parent: false },
      { name: 'Expenses:Food:Groceries', mark: null, parent: false },
    ])
    const after = [acc('Expenses:Food'), parent('Expenses:Food')]
    expect(accountChoices(after, { use: 'filter', search: '' })).toEqual([
      { name: 'Expenses:Food', mark: null, parent: false },
    ])
  })

  it('isOpenOn: an account with no open date is never open (a parent, or a declared row the server sent without one)', () => {
    expect(isOpenOn(parent('Expenses'), d('2025-01-01'))).toBe(false)
    const broken = { ...acc('Assets:Odd'), open_date: null } as CatalogAccount
    expect(isOpenOn(broken, d('2025-01-01'))).toBe(false)
    expect(names(accountChoices([broken], { use: 'posting', search: '', openOn: d('2025-01-01') }))).toEqual([])
    expect(accountChoices([broken], { use: 'filter', search: '' })).toEqual([
      { name: 'Assets:Odd', mark: null, parent: false },
    ])
  })
})

// S1055 (A-transactions TS15; Part A "Editing", Account: R2-D10, JA-2/JB-19): a posting's field with nothing matching
describe('postingNoMatch (R2-D10; JA-2’s second case, without its link)', () => {
  const on = d('2025-01-15')
  it('nothing of that name: R2-D10’s words', () => {
    expect(NO_ACCOUNT_MATCHES).toBe('No account matches. Open new accounts before categorising (Accounts page).')
    expect(postingNoMatch('Expenses:Pets', LIST, on)).toBe(NO_ACCOUNT_MATCHES)
  })
  it('the exact name of an account that opens after the row’s date says when it opens', () => {
    expect(postingNoMatch('Expenses:New Hobby', LIST, on)).toBe(
      'Expenses:New Hobby opens on 2026-11-01, after this line.',
    )
  })
  it('the exact name of an account closed before the row’s date says when it closed', () => {
    expect(postingNoMatch('Assets:Old Savings', LIST, on)).toBe(
      'Assets:Old Savings closed on 2024-06-30, before this line.',
    )
  })
  it('the name compared in NFC on both sides (a combining accent typed precomposed is the same name)', () => {
    const later = [acc('Expenses:Cafe\u0301', '2026-01-01')]
    expect(postingNoMatch('Expenses:Caf\u00e9', later, on)).toBe(
      'Expenses:Cafe\u0301 opens on 2026-01-01, after this line.',
    )
  })
  it('must not pass: a near name (case, a part, spaces around) or a parent is not that account', () => {
    for (const typed of ['expenses:new hobby', 'New Hobby', ' Expenses:New Hobby', 'Expenses'])
      expect(postingNoMatch(typed, [...LIST, parent('Expenses')], on), typed).toBe(NO_ACCOUNT_MATCHES)
  })
  it('with no date to bound the list, R2-D10’s words', () => {
    expect(postingNoMatch('Expenses:New Hobby', LIST, undefined)).toBe(NO_ACCOUNT_MATCHES)
  })
})
