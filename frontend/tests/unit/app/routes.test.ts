// [CAP-UI-ROUTER] [ADR-0018] [BL-0102] The workspace routes' rules, pure (S0220; design/specs/verticals/
// A-transactions.md Part B, B.1.3; the technical review's T1): where a path without a usable workspace goes once the
// open workspace is known, what the shell draws for a route, and when a move asks about unsaved edits.
import { describe, expect, it } from 'vitest'
import { createMemoryHistory } from 'vue-router'

import { createAppRouter } from '../../../src/app/router'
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
      expect(rehomeTarget(path, { x: '1' }, OPEN)).toEqual({ path: `/w/${OPEN}/dashboards`, query: {} })
  })

  it('treats a malformed workspace key as no workspace', () => {
    expect(rehomeTarget('/w/xyz/accounts', {}, OPEN)).toEqual({ path: `/w/${OPEN}/dashboards`, query: {} })
    expect(rehomeTarget('/w/AAAAAAAAAAAAAAAA/accounts', {}, OPEN)).toEqual({ path: `/w/${OPEN}/dashboards`, query: {} })
  })

  it("S2538: v0.3's dashboards address opens the same dashboard with its choices", () => {
    const query = { tab: 'year-summary', year: '2025' }
    expect(rehomeTarget('/dashboard', query, OPEN)).toEqual({ path: `/w/${OPEN}/dashboards`, query })
    expect(rehomeTarget(`/w/${OPEN}/dashboard/`, query, OPEN)).toEqual({ path: `/w/${OPEN}/dashboards`, query })
  })

  it('keeps a valid workspace key that names another workspace (an unknown page there goes to its Dashboards)', () => {
    expect(rehomeTarget(`/w/${OTHER}/nope`, {}, OPEN)).toEqual({ path: `/w/${OTHER}/dashboards`, query: {} })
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
    // the router's start, before its first navigation: no workspace named, so never the card (S0221)
    expect(routeView(OPEN, { name: undefined, params: {} })).toBe('rehome')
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

describe('[ADR-0018] S0220 verifier V1, V3: the router and the rehome agree on what a workspace address is', () => {
  it('an upper-case key is no workspace: the router does not match it as a page (V1)', async () => {
    const router = createAppRouter(createMemoryHistory())
    await router.push('/w/AAAAAAAAAAAAAAAA/accounts')
    expect(router.currentRoute.value.name).toBe('rehome')
    expect(routeView(OPEN, router.currentRoute.value)).toBe('rehome')
  })

  it('a trailing slash names the same page, its query kept (V3)', () => {
    expect(rehomeTarget('/accounts/', { search: 'x' }, OPEN)).toEqual({
      path: `/w/${OPEN}/accounts`,
      query: { search: 'x' },
    })
    expect(rehomeTarget(`/w/${OTHER}/accounts/`, {}, OPEN)).toEqual({ path: `/w/${OTHER}/accounts`, query: {} })
  })
})
