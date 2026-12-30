// @vitest-environment node
// The dashboard catalog's `transactions` link page takes exactly the Transactions URL contract's names (S2502, B-core
// BC2; B-core B.1 "Links": "`transactions` with the Transactions URL's names"). The contract's one home is
// `src/domain/transactionFilters.ts`; the checker's copy is the backend catalog, written out as
// `contracts/dashboard-catalog.json` (generated, held by scripts/check_generated.py), so a recipe's link and the page
// it opens never disagree.
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

import { describe, expect, it } from 'vitest'

import { TRANSACTION_FILTERS } from '../../../src/domain/transactionFilters'

const root = fileURLToPath(new URL('../../../..', import.meta.url))

interface CatalogEntry {
  readonly name: string
  readonly args: { readonly properties: Readonly<Record<string, unknown>> } | null
}
interface Catalog {
  readonly sections: readonly { readonly name: string; readonly entries: readonly CatalogEntry[] }[]
}

describe('the catalog of link pages', () => {
  it("names the Transactions URL's parameters exactly", () => {
    const catalog = JSON.parse(readFileSync(`${root}/contracts/dashboard-catalog.json`, 'utf8')) as Catalog
    const pages = catalog.sections.find((s) => s.name === 'pages')
    const transactions = pages?.entries.find((e) => e.name === 'transactions')
    const keys = Object.keys(transactions?.args?.properties ?? {}).sort()
    const names = [...new Set(TRANSACTION_FILTERS.fields.flatMap((f) => [...f.names]))].sort()
    expect(keys).toEqual(names)
    expect(keys.length).toBeGreaterThan(20)
  })
})
