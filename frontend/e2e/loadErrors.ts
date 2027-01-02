// The reads the shell makes at every open of a workspace a spec's own answers open (S0207, S0257, S1068): a fixture
// workspace is not one the run's sidecar knows, so a spec that serves its own boot or switch answers serves these too,
// each with its "nothing to show" answer, in the workspace the path names (the client checks `meta.workspace_id`). The
// list is the unit shell's too (`tests/unit/fixtures/openReads.ts`), where a unit test checks it is complete.
import type { Page } from '@playwright/test'

import { OPEN_READ_OPS, OPEN_READS } from '../tests/unit/fixtures/openReads'

/** S2538: the first page is Dashboards, which reads its list: none here. */
const ANSWERS: Readonly<Record<string, unknown>> = { ...OPEN_READS, 'dashboards.list': { dashboards: [] } }

export async function noLoadErrors(page: Page): Promise<void> {
  for (const op of [...OPEN_READ_OPS, 'dashboards.list']) {
    await page.route(`**/api/w/*/ops/${op}*`, async (route) => {
      const ws = /\/api\/w\/([^/]+)\//.exec(new URL(route.request().url()).pathname)?.[1] ?? null
      await route.fulfill({
        json: {
          data: ANSWERS[op],
          meta: { request_id: 'r', workspace_id: ws, ledger_version: null, config_version: null },
        },
      })
    })
  }
}
