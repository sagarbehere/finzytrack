// The Accounts page's words, pure (S0329; A-accounts.md Part A §1 "Layout" item 2, "States"; Finance meaning 1, 2,
// 15; boards 1 and 11): the header line, its help, the empty state's count, and the drill to Transactions.
import type { CivilDate } from '../../domain/brands'
import type { TxnFilters } from '../../domain/transactionFilters'
import type { AccountRow } from './tree'

export interface BalancesInput {
  readonly as_of: CivilDate
  readonly period_from?: CivilDate
}

/** "Balances at the end of 2026-12-11 · Income and expenses from 2026-01-01 to 2026-12-11" (All time: "up to"). */
export function headerLine(input: BalancesInput): string {
  const flows =
    input.period_from === undefined
      ? `Income and expenses up to ${input.as_of}`
      : `Income and expenses from ${input.period_from} to ${input.as_of}`
  return `Balances at the end of ${input.as_of} · ${flows}`
}

/** The help's lines (board 1, "The ? next to Balances at the end of…"; Q22). */
export function HELP_TEXT(input: BalancesInput): string[] {
  const span =
    input.period_from === undefined
      ? `the total of everything up to ${input.as_of}`
      : `the total from ${input.period_from} to ${input.as_of}`
  return [
    `Assets, Liabilities and Equity: the balance at the end of ${input.as_of}. Income and Expenses: ${span}.`,
    'The totals do not add to zero: your income and expenses since the ledger began stay under Income and Expenses; reports move them into Equity, this page does not.',
    ...(input.period_from === undefined
      ? []
      : [
          'With a period shorter than all time, Income and Expenses show only that period, so the totals add up even less.',
        ]),
    'A pending transaction (marked ! in your ledger) is part of the balance until it clears: "incl. −45.00 EUR pending".',
  ]
}

/** "1 closed account does." (MR3-11). */
export const noOpenMatch = (n: number): string =>
  n === 1 ? '1 closed account does.' : `${String(n)} closed accounts do.`

/** Show Transactions for a row (Flow 1; CAP-ACCT-DRILL, L8.M-6): the account and its sub-accounts; a balance's rows
 * up to the as-of day, a period's total's rows over the period (the figure's own scope). A row whose figure was not
 * read takes the balance's scope (every transaction up to the as-of day). */
export function drillOf(
  r: Pick<AccountRow, 'name' | 'basis'>,
  input: BalancesInput,
): { filters: Partial<TxnFilters>; from: string } {
  const from = r.basis === 'period' && input.period_from !== undefined ? input.period_from : null
  return {
    filters: { account: { name: r.name, match: 'subtree' }, period: { range: { from, to: input.as_of } } },
    from: 'Accounts',
  }
}
