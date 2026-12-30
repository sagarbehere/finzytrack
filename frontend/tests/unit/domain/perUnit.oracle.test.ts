// @vitest-environment node
// [INV-06] [INV-02] [CAP-TXN-INLINE-EDIT] The per-unit display's oracle (S1058, A-transactions TS16; R2-T12, S1010
// RF-4; B.2.3 "The per-unit display under `@@`"): every case of `corpora/vectors/per_unit/per_unit.json`, which
// Beancount's own parser and booking computed (`scripts/oracle/gen_per_unit_vectors.py`, held to Beancount by
// `scripts/check_generated.py`), quantized half-even to the written scale. The window's figure must equal each one:
// the expected values are never computed here or read from the window's code.
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

import { describe, expect, it } from 'vitest'

import { perUnitCost, perUnitPrice } from '../../../src/domain/perUnit'
import { parseMoney, type Money } from '../../../src/domain/money'

interface Case {
  kind: 'price' | 'cost'
  units: string
  total: string
  per: string | null
  expected: string
}

const FILE = fileURLToPath(new URL('../../../../corpora/vectors/per_unit/per_unit.json', import.meta.url))
const vectors = JSON.parse(readFileSync(FILE, 'utf8')) as { cases: Case[] }
const money = (text: string): Money => {
  const value = parseMoney(text)
  if (value === null) throw new TypeError(`not Money: ${text}`)
  return value
}

describe("the per-unit figure equals Beancount's, quantized half-even (R2-T12; RF-4)", () => {
  it('the vectors hold enough cases of each kind, ties and compound costs among them', () => {
    const cases = vectors.cases
    expect(cases.filter((c) => c.kind === 'price').length).toBeGreaterThanOrEqual(200)
    expect(cases.filter((c) => c.kind === 'cost').length).toBeGreaterThanOrEqual(200)
    expect(cases.filter((c) => c.per !== null).length).toBeGreaterThanOrEqual(50)
  })
  it('every price case: the total under @@ divided by the units', () => {
    for (const c of vectors.cases.filter((v) => v.kind === 'price'))
      expect(perUnitPrice(money(c.total), money(c.units)), JSON.stringify(c)).toBe(c.expected)
  })
  it('every cost case: a cost total (and its per-unit part) divided by the units', () => {
    for (const c of vectors.cases.filter((v) => v.kind === 'cost'))
      expect(perUnitCost(money(c.units), money(c.total), c.per === null ? null : money(c.per)), JSON.stringify(c)).toBe(
        c.expected,
      )
  })
})
