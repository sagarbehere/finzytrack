// [CAP-UI-ROUTER] [ADR-0018] [BL-0102] The workspace routes' rules, pure (S0220; design/specs/verticals/
// A-transactions.md Part B, B.1.3; the technical review's T1): where a path without a usable workspace goes once the
// open workspace is known, what the shell draws for a route, and when a move asks about unsaved edits.
import { describe, expect, it } from 'vitest'

import { leaveAsks, pagePath, rehomeTarget, routeView } from '../../../src/app/routes'
import { pageById } from '../../../src/app/shell/pages'

const OPEN = 'aaaaaaaaaaaaaaaa'
const OTHER = 'bbbbbbbbbbbbbbbb'

describe('[ADR-0018] rehomeTarget: a path without a workspace goes to the open one', () => {
  it('keeps the page and its query (v0.3 links such as /transactions?search=)', () => {
    expect(rehomeTarget('/transactions', { search: 'rent' }, OPEN)).toEqual({
      path: `/w/${OPEN}/transactions`,
      query: { search: 'rent' },
    })
    expect(rehomeTarget('/settings', {}, OPEN)).toEqual({ path: `/w/${OPEN}/settings`, query: {} })
  })

  it('sends /, an unknown page and the cut Query page (/analyze) to Dashboards, without the query', () => {
    for (const path of ['/', '/nope', '/analyze', '/accounts/extra'])
      expect(rehomeTarget(path, { x: '1' }, OPEN)).toEqual({ path: `/w/${OPEN}/dashboard`, query: {} })
  })

  it('treats a malformed workspace key as no workspace', () => {
    expect(rehomeTarget('/w/xyz/accounts', {}, OPEN)).toEqual({ path: `/w/${OPEN}/dashboard`, query: {} })
    expect(rehomeTarget('/w/AAAAAAAAAAAAAAAA/accounts', {}, OPEN)).toEqual({ path: `/w/${OPEN}/dashboard`, query: {} })
  })

  it('keeps a valid workspace key that names another workspace (an unknown page there goes to its Dashboards)', () => {
    expect(rehomeTarget(`/w/${OTHER}/nope`, {}, OPEN)).toEqual({ path: `/w/${OTHER}/dashboard`, query: {} })
  })

  it('pagePath puts the page under the workspace', () => {
    expect(pagePath(pageById('accounts'), OPEN)).toBe(`/w/${OPEN}/accounts`)
  })
})

describe('[ADR-0018] routeView: what the shell draws for a route', () => {
  const page = (ws: string) => ({ name: 'accounts', params: { ws } })

  it("draws the page only when the route's workspace is the open one", () => {
    expect(routeView(OPEN, page(OPEN))).toBe('page')
  })

  it("must not draw the open workspace's page under another workspace's address", () => {
    expect(routeView(OPEN, page(OTHER))).toBe('other-workspace')
  })

  it('rehomes a route with no workspace, and draws nothing while no workspace is open', () => {
    expect(routeView(OPEN, { name: 'rehome', params: {} })).toBe('rehome')
    expect(routeView(null, page(OPEN))).toBe('rehome')
  })
})

describe('[L9.M-3] [ADR-0035] leaveAsks: a move asks about unsaved edits', () => {
  const at = (name: string, ws: string) => ({ name, params: { ws } })

  it('asks when the page changes', () => {
    expect(leaveAsks(at('budgets', OPEN), at('accounts', OPEN))).toBe(true)
  })

  it('must ask when only the workspace in the URL changes (T1: the same page in another workspace)', () => {
    expect(leaveAsks(at('accounts', OTHER), at('accounts', OPEN))).toBe(true)
  })

  it('asks nothing when only the query or hash changes (the page follows its query itself)', () => {
    expect(leaveAsks(at('accounts', OPEN), at('accounts', OPEN))).toBe(false)
  })
})
