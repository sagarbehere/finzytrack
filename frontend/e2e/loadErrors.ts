// The load errors of a workspace a spec's own answers open (S0207): the shell reads `GET /api/w/{ws}/ops/ledger.errors` at
// every open, and a fixture workspace is not one the run's sidecar knows, so a spec that serves its own boot or switch
// answers serves this one too: no errors, in the workspace the path names (the client checks `meta.workspace_id`).
// S0257: the shell also reads the open workspace's Activity alerts (`changes.list` of the agent changes that broke a
// reconciled balance) at every open, so this serves an empty list too. S1068: since S1066 the sidebar reads the
// window's kept draft (`transactions.drafts.get`, for its dot) at every open, so this serves "no draft", as the sidecar
// answers it (`draft: null`).
import type { Page } from '@playwright/test'

export async function noLoadErrors(page: Page): Promise<void> {
  await page.route('**/api/w/*/ops/ledger.errors*', async (route) => {
    const ws = /\/api\/w\/([^/]+)\//.exec(new URL(route.request().url()).pathname)?.[1] ?? null
    await route.fulfill({
      json: {
        data: { total: 0, errors: [] },
        meta: { request_id: 'r', workspace_id: ws, ledger_version: null, config_version: null },
      },
    })
  })
  await page.route('**/api/w/*/ops/changes.list*', async (route) => {
    const ws = /\/api\/w\/([^/]+)\//.exec(new URL(route.request().url()).pathname)?.[1] ?? null
    const page0 = {
      items: [],
      next_cursor: null,
      prev_cursor: null,
      total: 0,
      set_aside: 0,
      clients: [],
      clients_more: 0,
    }
    await route.fulfill({
      json: {
        data: page0,
        meta: { request_id: 'r', workspace_id: ws, ledger_version: null, config_version: null },
      },
    })
  })
  await page.route('**/api/w/*/ops/transactions.drafts.get*', async (route) => {
    const ws = /\/api\/w\/([^/]+)\//.exec(new URL(route.request().url()).pathname)?.[1] ?? null
    await route.fulfill({
      json: {
        data: { draft: null, damaged: [] },
        meta: { request_id: 'r', workspace_id: ws, ledger_version: null, config_version: null },
      },
    })
  })
}
