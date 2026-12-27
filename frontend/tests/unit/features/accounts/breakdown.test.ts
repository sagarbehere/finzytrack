// @vitest-environment node
// [CAP-ACCT-BREAKDOWN] [INV-06] The balance breakdown, pure (S0337, A-accounts UI1b; parity 6.1-6.6, S.7, MR3-23): the
// cell's order (operating currencies first, then by code) until a column is sorted; a sort on either column, each way,
// then back to the cell's order; the Balance sort exact on the amounts as written (never a float: `compareMoney`); the
// search on the code, ASCII case ignored. Must not pass: "largest first" as the default (S.7); 10 sorted before 9.
import { describe, expect, it } from 'vitest'

import { compareMoney, type Money } from '../../../../src/domain/money'
import { breakdownLines, nextBreakdownSort } from '../../../../src/features/accounts/breakdown'
import type { FigureWords } from '../../../../src/features/accounts/tree'

const m = (s: string) => s as Money
const f = (commodity: string, value: string): FigureWords => ({
  commodity,
  text: `${value} ${commodity}`,
  units: value,
  value: m(value),
  pending: null,
})
const ALL = [f('EUR', '9'), f('USD', '10.5'), f('VTI', '-3'), f('INR', '1234567890123456789012.01')]
const codes = (l: readonly FigureWords[]) => l.map((x) => x.commodity)

describe('[CAP-ACCT-BREAKDOWN] the order and the sort', () => {
  it('keeps the cell’s order with no sort (never largest first)', () => {
    expect(codes(breakdownLines(ALL, '', null))).toEqual(['EUR', 'USD', 'VTI', 'INR'])
  })
  it('sorts by the code and by the amount, each way, exactly', () => {
    expect(codes(breakdownLines(ALL, '', { by: 'commodity', up: true }))).toEqual(['EUR', 'INR', 'USD', 'VTI'])
    expect(codes(breakdownLines(ALL, '', { by: 'balance', up: true }))).toEqual(['VTI', 'EUR', 'USD', 'INR'])
    expect(codes(breakdownLines(ALL, '', { by: 'balance', up: false }))).toEqual(['INR', 'USD', 'EUR', 'VTI'])
  })
  it('a header pressed three times: up, down, the cell’s order; another header starts up', () => {
    const one = nextBreakdownSort(null, 'balance')
    expect(one).toEqual({ by: 'balance', up: true })
    const two = nextBreakdownSort(one, 'balance')
    expect(two).toEqual({ by: 'balance', up: false })
    expect(nextBreakdownSort(two, 'balance')).toBeNull()
    expect(nextBreakdownSort(two, 'commodity')).toEqual({ by: 'commodity', up: true })
  })
})

describe('[CAP-ACCT-BREAKDOWN] the search', () => {
  it('finds a code by any part of it, case ignored; none: empty', () => {
    expect(codes(breakdownLines(ALL, 'us', null))).toEqual(['USD'])
    expect(codes(breakdownLines(ALL, ' v ', null))).toEqual(['VTI'])
    expect(breakdownLines(ALL, 'zzz', null)).toEqual([])
  })
})

describe('compareMoney: exact, on the digits as written', () => {
  it.each<[string, string, number]>([
    ['9', '10', -1],
    ['10.5', '10.50', 0],
    ['-0.00', '0', 0],
    ['-3', '-2.999', -1],
    ['0.1', '0.09', 1],
    ['00012', '12.0', 0],
    ['99999999999999999999.99', '100000000000000000000', -1],
  ])('%s against %s is %i', (a, b, want) => {
    expect(compareMoney(m(a), m(b))).toBe(want)
    expect(compareMoney(m(b), m(a))).toBe(-want || 0)
  })
})
