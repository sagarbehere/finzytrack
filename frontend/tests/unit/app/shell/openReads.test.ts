// The shell's reads at every open of a workspace are exactly the shared list (S1068; `tests/unit/fixtures/openReads.ts`),
// which the e2e specs that open the fixtures' workspaces answer from (`e2e/loadErrors.ts`): a new read without its
// answer fails here, not in CI's e2e (S0207, S0257, S1068). And the unit fake's rule: a route it has no answer for fails
// the test.
import { afterEach, describe, expect, it } from 'vitest'

import { OPEN_READ_OPS } from '../../fixtures/openReads'
import { assertAnswered, fakeServer, mountShell, routes, unmountAll } from '../switch/shell'

const A = 'aaaaaaaaaaaaaaaa' // the boot fixture's open workspace

afterEach(() => {
  unmountAll()
})

/** The default routes but `route`. */
const without = (route: string) => Object.fromEntries(Object.entries(routes({})).filter(([r]) => r !== route))

/** The operations the shell read for workspace `ws`, by name. */
const opsRead = (server: ReturnType<typeof fakeServer>, ws: string) =>
  new Set(
    server.sent
      .filter((s) => s.method === 'GET' && s.path.startsWith(`/api/w/${ws}/ops/`))
      .map((s) => s.path.slice(`/api/w/${ws}/ops/`.length)),
  )

describe('[S1068] the shell reads at an open', () => {
  // First in this file: the sidebar's draft dot is read once per workspace per window (module state), so a later test
  // of this file would not see that read.
  it('exactly the shared list of per-open reads, on a page that reads nothing itself', async () => {
    const server = fakeServer(routes({}))
    await mountShell(server)
    expect([...opsRead(server, A)].sort()).toEqual([...OPEN_READ_OPS].sort())
  })

  it('a read the fake server has no answer for fails the test, named', async () => {
    const server = fakeServer(without(`GET /api/w/${A}/ops/ledger.errors`))
    await mountShell(server)
    expect(() => {
      assertAnswered(server)
    }).toThrow(`routes the fake server does not answer: GET /api/w/${A}/ops/ledger.errors`)
    server.unknown.length = 0 // seen: the rule's own check at the test's end passes
  })

  it('a route the test names as unanswered is not one', async () => {
    const route = `GET /api/w/${A}/ops/ledger.errors`
    const server = fakeServer(without(route), [route])
    await mountShell(server)
    expect(server.unknown).toEqual([])
  })
})
