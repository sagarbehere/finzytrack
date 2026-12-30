// Invented proposals for the window-save tests (S0264; INV-23: every account, payee and amount is made up), in the
// shape `transactions.add` answers (`Proposal`, shared-layer §2.4 item 3).
import type { Proposal } from '../../../../src/api/schemas'

type Entry = NonNullable<Proposal['entries']>[number]
type Break = Proposal['breaks_reconciled'][number]
type NewError = Proposal['new_errors'][number]

export const entry = (over: Partial<Entry> = {}): Entry =>
  ({
    change: 'added',
    content_hash: null,
    date: '2026-12-02',
    flag: '*',
    key_digest: 'k-added',
    links: [],
    narration: 'Weekly shop',
    old: null,
    payee: 'Market Hall',
    postings: [
      { account: 'Expenses:Food:Groceries', amount: '70.00', commodity: 'EUR' },
      { account: 'Liabilities:Card', amount: '-70.00', commodity: 'EUR' },
    ],
    tags: [],
    ...over,
  }) as Entry

export const BREAK = {
  key: 'err-balance',
  account: 'Liabilities:Card',
  date: '2026-12-01',
  commodity: 'EUR',
  expected: '-1240.00',
  actual: '-1340.35',
  off_by: '-100.35',
} as Break

export const BALANCE_ERROR = {
  key: 'err-balance',
  type: 'BalanceError',
  message: 'Balance failed for Liabilities:Card',
  account: 'Liabilities:Card',
  date: '2026-12-01',
  advice: false,
} as NewError

export const OTHER_ERROR = {
  key: 'err-other',
  type: 'ValidationError',
  message: 'Account Expenses:Old is closed',
  account: 'Expenses:Old',
  date: '2026-12-02',
  advice: false,
} as NewError

/** Finzytrack's own advice on a plan (S2000): the ledger gets no error; acknowledged as the errors are. */
export const ADVICE = {
  key: 'adv-exists',
  type: 'BalanceCheckExists',
  message: 'This account already has a balance check of EUR at the end of 2026-11-30. Saving adds a second one.',
  account: 'Assets:Bank:Checking',
  date: '2026-12-01',
  advice: true,
} as NewError

export const proposal = (over: Partial<Proposal> = {}): Proposal =>
  ({
    plan_id: 'plan-1',
    preview_hash: 'hash-1',
    summary: 'Add 1 transaction dated 2026-12-02 with 2 postings.',
    net_effect: [
      { account: 'Liabilities:Card', commodity: 'EUR', delta: '-70.00' },
      { account: 'Expenses:Food:Groceries', commodity: 'EUR', delta: '70.00' },
    ],
    entries: [entry()],
    diff: [{ path: 'main.beancount', hunks: ['@@ -1,0 +1,3 @@\n+2026-12-02 * "Market Hall" "Weekly shop"'] }],
    new_errors: [],
    ack_required: false,
    breaks_reconciled: [],
    warnings: [],
    review_reasons: [],
    expires_at: '2026-12-02T15:00:00Z',
    ...over,
  }) as Proposal

/** A proposal that breaks the card's reconciled balance (its balance error is also its one new error). */
export const breaking = (over: Partial<Proposal> = {}): Proposal =>
  proposal({
    breaks_reconciled: [BREAK],
    new_errors: [BALANCE_ERROR],
    ack_required: true,
    ...over,
  })
