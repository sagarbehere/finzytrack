// @vitest-environment node
// [CAP-ACCT-DRAWER] [INV-02] [INV-12] The details panel's words, pure (S2007, A-accounts UI1c; A-accounts.md Part A §1
// "The details panel": MR11-MR13, MR2-7, MR2-10, MR2-13, MR3-9, MR4-3, MR5-1, UX-D8, UX-D14, D10; board 2). Every
// figure, verdict, date and count is a server's. Must not pass: the ledger's figure on a failing check worked out from
// the check and its difference (S2007 I2: "Your ledger has" is never shown); a metadata key grouped by its name (I3:
// `account_number` stays under Other details, as written); a list value labelled by a folded match (I4); a pad's
// amount guessed when the server serves none; closed money named while "Show closed accounts" is on; one currency's
// code repeated on every figure; a count worded as lines.
import { describe, expect, it } from 'vitest'

import type {
  AccountBalance,
  AccountDetails,
  AccountItem,
  AccountMark,
  CommodityMark,
  Vocabulary,
} from '../../../../src/api/schemas'
import type { CivilDate } from '../../../../src/domain/brands'
import {
  balanceSection,
  checkLines,
  detailsSection,
  documentWords,
  headerLine,
  reconSection,
  showAllWords,
  spanLine,
  type DetailsFacts,
} from '../../../../src/features/accounts/details'

const MINUS = '−'
/** The verb the words use, kept out of `fails:` literals (the switched-off-test check reads those as a vitest option). */
const FAILS = 'fails'
const d = (s: string) => s as CivilDate

function details(more: Record<string, unknown> = {}): AccountDetails {
  return {
    name: 'Assets:Bank:Checking',
    account_kind: 'Assets',
    declared: true,
    open: { date: '2019-01-01', currencies: ['EUR'], booking: null, meta: [], key_digest: 'k' },
    close: null,
    counts: { lines: 300, transactions: 298, first: '2019-01-02', last: '2026-11-29' },
    checks: { items: [], next_cursor: null, prev_cursor: null, total: null },
    notes: { items: [], next_cursor: null, prev_cursor: null, total: null },
    documents: { items: [], next_cursor: null, prev_cursor: null, total: null },
    recognised: [],
    last_pad: null,
    ...more,
  } as unknown as AccountDetails
}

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

function figure(commodities: Record<string, unknown>[], more: Record<string, unknown> = {}): AccountBalance {
  return {
    name: 'Assets:Bank',
    account_kind: 'Assets',
    basis: 'balance',
    commodities: commodities.map((c) => ({ cleared_units: c['units'], pending_units: '0.00', own_units: null, ...c })),
    in_closed: null,
    document_count: 0,
    ...more,
  } as unknown as AccountBalance
}

const FACTS: DetailsFacts = {
  accounts: new Map(
    [item('Assets:Bank:Checking'), item('Assets:Broker:Old', { close_date: '2024-01-01' })].map((a) => [
      a.name as string,
      a,
    ]),
  ),
  precision: new Map([
    ['EUR', 2],
    ['USD', 2],
    ['VTI', 0],
  ]),
  operating: ['EUR'],
  asOf: d('2026-12-11'),
  periodFrom: d('2026-01-01'),
  today: d('2026-12-11'),
  showClosed: false,
  inTree: new Set(['Assets', 'Assets:Bank', 'Assets:Bank:Checking']),
}

describe('the header', () => {
  it('says the kind and the open date, the close with its reason, or a parent with no open line', () => {
    expect(headerLine(details())).toBe('Assets · open since 2019-01-01')
    expect(
      headerLine(details({ account_kind: 'Liabilities', close: { date: '2024-03-01', reason: 'card cancelled' } })),
    ).toBe('Liabilities · closed on 2024-03-01 (card cancelled)')
    expect(headerLine(details({ close: { date: '2024-03-01', reason: null } }))).toBe('Assets · closed on 2024-03-01')
    expect(headerLine(details({ declared: false, open: null }))).toBe('Assets · a parent with no open line')
  })
})

describe('the Balance section', () => {
  it('names one currency in the heading and writes cleared and pending only when something is pending', () => {
    const s = balanceSection(
      'Assets:Bank:Checking',
      figure([{ commodity: 'EUR', units: '6835.00', cleared_units: '6880.00', pending_units: '-45.00' }]),
      FACTS,
    )
    expect(s.heading).toBe('Balance at the end of 2026-12-11 (EUR)')
    expect(s.rows).toEqual([
      { label: 'Balance', value: '6,835.00' },
      { label: 'Cleared', value: '6,880.00' },
      { label: 'Pending', value: `${MINUS}45.00` },
    ])
    const calm = balanceSection('X', figure([{ commodity: 'EUR', units: '50.00' }]), FACTS)
    expect(calm.rows).toEqual([{ label: 'Balance', value: '50.00' }])
  })

  it('writes every code with several commodities, the operating currency first (D10)', () => {
    const s = balanceSection(
      'X',
      figure([
        { commodity: 'USD', units: '40.00' },
        { commodity: 'EUR', units: '10.00', cleared_units: '15.00', pending_units: '-5.00' },
      ]),
      FACTS,
    )
    expect(s.heading).toBe('Balance at the end of 2026-12-11')
    expect(s.rows).toEqual([
      { label: 'Balance', value: `10.00 EUR · cleared 15.00 EUR · pending ${MINUS}5.00 EUR` },
      { label: '', value: '40.00 USD' },
    ])
  })

  it('heads a period total by its period, and all time by its end', () => {
    const f = figure([{ commodity: 'EUR', units: '540.00' }], { basis: 'period' })
    expect(balanceSection('X', f, FACTS).heading).toBe('Total from 2026-01-01 to 2026-12-11 (EUR)')
    expect(balanceSection('X', f, FACTS).rows[0]?.label).toBe('Total')
    expect(balanceSection('X', f, { ...FACTS, periodFrom: undefined }).heading).toBe('Total up to 2026-12-11 (EUR)')
  })

  it('says a parent’s own postings and its hidden closed accounts, as served (MR2-7)', () => {
    const f = figure([{ commodity: 'EUR', units: '16852.40', own_units: '5.00' }], {
      in_closed: {
        accounts: 1,
        units: [{ commodity: 'EUR', units: '12.40' }],
        items: [
          {
            account: 'Assets:Bank:OldSavings',
            close_date: '2025-06-30',
            units: [{ commodity: 'EUR', units: '12.40' }],
          },
        ],
      },
    })
    const s = balanceSection('Assets:Bank', f, FACTS)
    expect(s.includes).toEqual([
      'Includes 5.00 EUR posted to Assets:Bank itself.',
      'Includes 12.40 EUR in 1 closed account: Assets:Bank:OldSavings.',
    ])
    expect(s.closed).toBe(true)
    // shown closed accounts are rows: no closed line
    const shown = balanceSection('Assets:Bank', f, { ...FACTS, showClosed: true })
    expect(shown.includes).toEqual(['Includes 5.00 EUR posted to Assets:Bank itself.'])
    expect(shown.closed).toBe(false)
    // a closed account drawn in the tree (an open one under it) is no hidden money
    const drawn = balanceSection('Assets:Bank', f, {
      ...FACTS,
      inTree: new Set([...FACTS.inTree, 'Assets:Bank:OldSavings']),
    })
    expect(drawn.closed).toBe(false)
  })

  it('never says own postings of zero or none', () => {
    const s = balanceSection('X', figure([{ commodity: 'EUR', units: '1.00', own_units: '0.00' }]), FACTS)
    expect(s.includes).toEqual([])
  })

  it('names closed accounts whose money sums to zero without a sum of zero (S0324 F4)', () => {
    const f = figure([{ commodity: 'EUR', units: '-1212.65' }], {
      in_closed: {
        accounts: 2,
        units: [{ commodity: 'EUR', units: '0.00' }],
        items: [
          {
            account: 'Liabilities:Card:OldOne',
            close_date: '2024-02-29',
            units: [{ commodity: 'EUR', units: '5.00' }],
          },
          {
            account: 'Liabilities:Card:OldTwo',
            close_date: '2024-03-01',
            units: [{ commodity: 'EUR', units: '-5.00' }],
          },
        ],
      },
    })
    expect(balanceSection('Liabilities:Card', f, FACTS).includes).toEqual([
      `Includes 2 closed accounts still holding money: Liabilities:Card:OldOne (5.00 EUR), Liabilities:Card:OldTwo (${MINUS}5.00 EUR).`,
    ])
  })
})

describe('an empty figure is worded by its basis (S2007 fix round 1, V1)', () => {
  it('a balance holds nothing, a period total has nothing in the period, an unlisted account has nothing to show', () => {
    expect(balanceSection('X', figure([]), FACTS).rows).toEqual([
      { label: 'Balance', value: 'Nothing held', tone: 'muted' },
    ])
    expect(balanceSection('X', figure([], { basis: 'period' }), FACTS).rows).toEqual([
      { label: 'Total', value: 'Nothing in this period', tone: 'muted' },
    ])
    expect(balanceSection('X', null, FACTS).rows[0]?.value).toBe('Nothing to show')
  })
})

describe('an unread figure’s heading follows the account’s basis (S2007 round 2, V9)', () => {
  it('a period basis from an earlier read heads the section as a total; none known: a neutral heading', () => {
    expect(balanceSection('X', null, FACTS, 'period').heading).toBe('Total from 2026-01-01 to 2026-12-11')
    expect(balanceSection('X', null, FACTS, 'balance').heading).toBe('Balance at the end of 2026-12-11')
    expect(balanceSection('X', null, FACTS).heading).toBe('Balance or total')
  })
})

describe('the count line (MR2-10, MR3-9: what Show Transactions lists)', () => {
  it('counts transactions with their first and last dates', () => {
    expect(spanLine({ total: 298, first: d('2019-01-02'), last: d('2026-11-29') }, null, d('2026-12-11'))).toBe(
      '298 transactions, 2019-01-02 to 2026-11-29',
    )
    expect(spanLine({ total: 2906, first: d('2019-01-02'), last: d('2026-11-29') }, null, d('2026-12-11'))).toBe(
      '2,906 transactions, 2019-01-02 to 2026-11-29',
    )
    expect(spanLine({ total: 1, first: d('2026-03-01'), last: d('2026-03-01') }, null, d('2026-12-11'))).toBe(
      '1 transaction, on 2026-03-01',
    )
  })
  it('says none in the period’s own words', () => {
    expect(spanLine({ total: 0, first: null, last: null }, null, d('2026-12-11'))).toBe(
      'No transactions up to 2026-12-11',
    )
    expect(spanLine({ total: 0, first: null, last: null }, d('2026-01-01'), d('2026-12-11'))).toBe(
      'No transactions from 2026-01-01 to 2026-12-11',
    )
  })
})

function cm(commodity: string, more: Record<string, unknown> = {}): CommodityMark {
  return {
    commodity,
    state: 'reconciled',
    reconciled_through: '2026-11-30',
    through_account: 'Assets:Bank:Checking',
    through_check: { target: null, amount: '6992.00', pad: null },
    newest_failing: null,
    older_failing: 0,
    transactions_since: 23,
    pending_after_through: 0,
    failing_below: 0,
    unchecked_holders: 0,
    ...more,
  } as unknown as CommodityMark
}
const markOf = (state: string, commodities: CommodityMark[]) =>
  ({ account: 'Assets:Bank:Checking', state, commodities }) as unknown as AccountMark
const CHECKING = item('Assets:Bank:Checking', { bank_ids: [{ key: 'account_number', value: '1' }] })

describe('the Reconciliation section (UX-D14, UX-D8, MR4-3)', () => {
  it('says what the failing check says and what the ledger needs, never the ledger’s figure', () => {
    const s = reconSection(
      CHECKING,
      markOf(FAILS, [
        cm('EUR', {
          state: FAILS,
          reconciled_through: '2026-10-31',
          through_check: {
            target: null,
            amount: '5000.00',
            pad: { date: '2026-10-01', source: 'Equity:Adj', units: '12.00' },
          },
          newest_failing: { target: null, day_end: '2026-11-30', expected: '6992.00', off_by: '-157.00' },
          older_failing: 1,
        }),
      ]),
      FACTS,
    )
    expect(s?.heading).toBe('Reconciliation (EUR)')
    const e = s?.entries[0]
    expect(e?.title).toBe(`The check at the end of 2026-11-30 ${FAILS}`)
    expect(e?.rows).toEqual([
      { label: 'Your check says', value: '6,992.00' },
      { label: 'To agree, your ledger needs', value: '+157.00', tone: FAILS },
      { label: 'Last agreed', value: 'at the end of 2026-10-31, with a pad of 12.00' },
    ])
    expect(e?.notes).toEqual([`1 older check also ${FAILS}.`])
    expect(e?.difference).toBe(true)
    // must not pass: 6,835.00 (6992.00 − 157.00) appears nowhere
    expect(JSON.stringify(s)).not.toContain('6,835')
    expect(JSON.stringify(s)).not.toContain('ledger has')
  })

  it('turns the sign the other way: a ledger 20.00 over needs −20.00', () => {
    const s = reconSection(
      CHECKING,
      markOf(FAILS, [
        cm('EUR', {
          state: FAILS,
          reconciled_through: null,
          newest_failing: { target: null, day_end: '2026-11-30', expected: '100.00', off_by: '20.00' },
        }),
      ]),
      FACTS,
    )
    expect(s?.entries[0]?.rows[1]).toEqual({
      label: 'To agree, your ledger needs',
      value: `${MINUS}20.00`,
      tone: FAILS,
    })
    expect(s?.entries[0]?.rows).toHaveLength(2)
  })

  it('dates a reconciled commodity with its check, its count and its pad', () => {
    const s = reconSection(
      CHECKING,
      markOf('reconciled', [
        cm('EUR', {
          pending_after_through: 1,
          through_check: {
            target: null,
            amount: '6992.00',
            pad: { date: '2026-11-01', source: 'Equity:Adj', units: null },
          },
        }),
      ]),
      FACTS,
    )
    expect(s?.entries[0]).toEqual({
      state: 'reconciled',
      title: 'Reconciled through 2026-11-30',
      rows: [
        { label: 'Your check says', value: '6,992.00 · agrees' },
        { label: 'Since then', value: '23 not yet checked' },
        { label: 'Pending after it', value: '1 transaction' },
        { label: 'Padded', value: 'from Equity:Adj' },
      ],
      notes: [],
      difference: false,
    })
  })

  it('prefixes each commodity and writes codes when there are several; names the dating account', () => {
    const s = reconSection(
      CHECKING,
      markOf('not_reconciled', [
        cm('USD', {
          through_check: { target: null, amount: '40.00', pad: null },
          through_account: 'Assets:Broker:Old',
        }),
        cm('VTI', { state: 'never_checked', reconciled_through: null, through_check: null, transactions_since: null }),
      ]),
      FACTS,
    )
    expect(s?.heading).toBe('Reconciliation')
    expect(s?.entries.map((e) => e.title)).toEqual(['USD: reconciled through 2026-11-30', 'VTI: no check'])
    expect(s?.entries[0]?.rows).toContainEqual({ label: 'Your check says', value: '40.00 USD · agrees' })
    expect(s?.entries[0]?.rows).toContainEqual({ label: 'Checked on', value: 'Assets:Broker:Old (closed)' })
  })

  it('says Never reconciled for bank ids with no check, nothing for an account with neither, nothing off its kinds', () => {
    expect(reconSection(CHECKING, undefined, FACTS)?.entries[0]?.title).toBe('Never reconciled')
    expect(reconSection(item('Assets:Cash'), undefined, FACTS)).toBeNull()
    expect(
      reconSection(item('Income:Pay', { reconciled_kind: false }), markOf('reconciled', [cm('EUR')]), FACTS),
    ).toBeNull()
  })

  it('must not pass: marks not read say so, never Never reconciled (S2007 fix round 1, V2)', () => {
    const failed = reconSection(CHECKING, undefined, FACTS, 'failed')
    expect(failed).toMatchObject({ status: 'Could not read the reconciliation status.', failed: true, entries: [] })
    const reading = reconSection(item('Assets:Cash'), undefined, FACTS, 'reading')
    expect(reading).toMatchObject({ status: 'Reading the reconciliation status…', failed: false, entries: [] })
    expect(JSON.stringify([failed, reading])).not.toContain('Never reconciled')
    // read: an account with a check is worded as before
    expect(reconSection(CHECKING, undefined, FACTS, 'read')?.entries[0]?.title).toBe('Never reconciled')
  })

  it('ends a past period with its date', () => {
    expect(reconSection(CHECKING, undefined, { ...FACTS, asOf: d('2026-06-30') })?.past).toEqual([
      'As at the end of 2026-06-30.',
    ])
  })
})

type Check = AccountDetails['checks']['items'][number]
const check = (more: Record<string, unknown>): Check =>
  ({
    target: null,
    day_end: '2026-11-30',
    commodity: 'EUR',
    amount: '6992.00',
    passes: true,
    off_by: null,
    pad: null,
    tolerance: '0.01',
    ...more,
  }) as unknown as Check

describe('the Balance checks section (UX-D8, MR2-13, MR4-3)', () => {
  it('lists each check’s day, amount and verdict, and its pad always with the amount served', () => {
    const c = checkLines(
      [
        check({ passes: false, off_by: '-157.00' }),
        check({
          day_end: '2026-10-31',
          amount: '5000.00',
          pad: { date: '2026-10-01', source: 'Equity:Adj', units: '12.00' },
        }),
        check({
          day_end: '2026-09-30',
          amount: '4812.20',
          pad: { date: '2026-09-01', source: 'Equity:Adj', units: null },
        }),
      ],
      FACTS,
    )
    expect(c.heading).toBe('Balance checks (EUR)')
    expect(c.lines).toEqual([
      { day: 'End of 2026-11-30', amount: '6,992.00', verdict: 'needs +157.00', failing: true, pad: null },
      {
        day: 'End of 2026-10-31',
        amount: '5,000.00',
        verdict: 'agrees',
        failing: false,
        pad: 'padded 12.00 from Equity:Adj',
      },
      {
        day: 'End of 2026-09-30',
        amount: '4,812.20',
        verdict: 'agrees',
        failing: false,
        pad: 'padded from Equity:Adj',
      },
    ])
  })
  it('writes codes with several commodities, and a failing check with no difference says it fails', () => {
    const c = checkLines([check({ commodity: 'VTI', amount: '25' }), check({ passes: false, off_by: '0.00' })], FACTS)
    expect(c.heading).toBe('Balance checks')
    expect(c.lines.map((l) => [l.amount, l.verdict])).toEqual([
      ['25 VTI', 'agrees'],
      ['6,992.00 EUR', FAILS],
    ])
  })
})

const VOCABULARY = {
  fields: [
    {
      key: 'account-type',
      spellings: ['account-type', 'account_type'],
      label: 'Account type',
      hint: '',
      kind: 'list',
      values: [
        { value: 'savings', label: 'Savings account' },
        { value: 'cd', label: 'CD or fixed deposit' },
      ],
      requires: null,
      applies_to: { kinds: ['Assets'], cash_only: true },
      account_kinds: null,
    },
    {
      key: 'maturity-date',
      spellings: ['maturity-date', 'maturity_date'],
      label: 'Matures on',
      hint: '',
      kind: 'date',
      values: null,
      requires: { key: 'account-type', values: ['cd'] },
      applies_to: { kinds: ['Assets'], cash_only: true },
      account_kinds: null,
    },
  ],
  booking: [
    { method: 'STRICT', label: 'STRICT', line: '', available: true, why_not: null },
    { method: 'FIFO', label: 'FIFO', line: '', available: true, why_not: null },
  ],
  default_booking: 'STRICT',
} as unknown as Vocabulary

describe('the Details section (MR13, ADR-0026)', () => {
  it('shows the currencies, the booking method and the ledger’s default', () => {
    expect(detailsSection(details(), VOCABULARY)?.rows).toEqual([
      { label: 'Allowed currencies', value: 'EUR' },
      { label: 'Booking method', value: 'The ledger’s default (STRICT)' },
    ])
    const any = details({ open: { date: '2019-01-01', currencies: null, booking: 'FIFO', meta: [], key_digest: 'k' } })
    expect(detailsSection(any, VOCABULARY)?.rows).toEqual([
      { label: 'Allowed currencies', value: 'Any currency' },
      { label: 'Booking method', value: 'FIFO' },
    ])
  })

  it('labels the recognised keys from the vocabulary and leaves every other key as written', () => {
    const d1 = details({
      open: {
        date: '2019-01-01',
        currencies: ['INR'],
        booking: null,
        meta: [
          { key: 'account_type', value: 'cd' },
          { key: 'maturity-date', value: '2027-03-31' },
          { key: 'account_number', value: '…7731' },
          { key: 'branch-name', value: null },
        ],
        key_digest: 'k',
      },
      recognised: [
        { key: 'account-type', spelling_found: 'account_type', applies: true },
        { key: 'maturity-date', spelling_found: 'maturity-date', applies: true },
      ],
    })
    const s = detailsSection(d1, VOCABULARY)
    expect(s?.investment).toEqual([
      { label: 'Account type', value: 'CD or fixed deposit' },
      { label: 'Matures on', value: '2027-03-31' },
    ])
    // must not pass: a bank key grouped by its name in the window (I3)
    expect(s?.other).toEqual([
      { label: 'account_number', value: '…7731' },
      { label: 'branch-name', value: '(no value)' },
    ])
  })

  it('notes a value Finzytrack does not know (exact match only) and a key that does not apply', () => {
    const d1 = details({
      open: {
        date: '2019-01-01',
        currencies: null,
        booking: null,
        meta: [
          { key: 'account-type', value: 'Savings' },
          { key: 'maturity-date', value: '2027-03-31' },
        ],
        key_digest: 'k',
      },
      recognised: [
        { key: 'account-type', spelling_found: 'account-type', applies: true },
        { key: 'maturity-date', spelling_found: 'maturity-date', applies: false },
      ],
    })
    expect(detailsSection(d1, VOCABULARY)?.investment).toEqual([
      { label: 'Account type', value: 'Savings (not one of Finzytrack’s values)' },
      { label: 'Matures on', value: '2027-03-31 (not used for this account)' },
    ])
  })

  it('has no Details on a parent with no open line', () => {
    expect(detailsSection(details({ declared: false, open: null }), VOCABULARY)).toBeNull()
  })
})

describe('documents and the lists', () => {
  it('names a document by its file and says where a folder one was found', () => {
    const doc = (path: string, source: string) =>
      ({ target: null, date: '2026-11-30', path, source }) as unknown as AccountDetails['documents']['items'][number]
    expect(documentWords(doc('/l/docs/Assets/Bank/checking-2026-11.pdf', 'ledger'))).toEqual({
      name: 'checking-2026-11.pdf',
      source: null,
    })
    expect(documentWords(doc('C:\\l\\docs\\a.pdf', 'folder'))).toEqual({
      name: 'a.pdf',
      source: 'found in the documents folder',
    })
    expect(showAllWords(14, false)).toBe('Show all 14')
    expect(showAllWords(100, true)).toBe('Show all 100+')
  })
})
