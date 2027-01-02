// The workspace routes' rules, pure (S0220; ADR-0018; design/specs/verticals/A-transactions.md Part B, B.1.3; the
// technical review's T1). Every page lives at `/w/<workspace key>/<page>`. A path with no usable workspace (`/`, a v0.3
// path such as `/transactions?search=`, a malformed key) is rehomed to the open workspace once it is known: the page
// and its query kept when the path names a page, else Dashboards. A route naming another workspace than the open one
// never shows the open workspace's page. The unsaved-edits question is asked when the page or the workspace changes.
import type { LocationQueryRaw } from 'vue-router'

import { parseWorkspaceKey } from '../domain/brands'
import { ALL_PAGES, pageById, type Page } from './shell/pages'

/** The route parameter's pattern: the registry's key (`domain/brands.ts`). */
export const WORKSPACE_KEY_PATTERN = '[0-9a-f]{16}'

/** The route name of a path with no usable workspace. */
export const REHOME = 'rehome'

type Query = LocationQueryRaw

/** What the rules read of a route. */
export interface RouteFacts {
  readonly name?: unknown
  readonly params: Readonly<Record<string, unknown>>
}

const HOME: Page = pageById('dashboards')

export function pagePath(page: Page, ws: string): string {
  return `/w/${ws}${page.path}`
}

/** Where a path with no usable workspace goes, `open` being the open workspace's key. */
export function rehomeTarget(path: string, query: Query, open: string): { path: string; query: Query } {
  let ws = open
  let rest = path
  const prefixed = /^\/w\/([^/]*)(\/.*)?$/.exec(path)
  if (prefixed !== null) {
    const key = parseWorkspaceKey(prefixed[1] ?? '')
    if (key === null) return { path: pagePath(HOME, open), query: {} }
    ws = key
    rest = prefixed[2] ?? '/'
  }
  // a trailing slash names the same page (S0220 verifier V3): `/accounts/` is `/accounts`
  const bare = rest.length > 1 ? rest.replace(/\/+$/, '') : rest
  // S2538: v0.3's `/dashboard?tab=…` is the dashboards page, `/dashboards` in v0.4 (B-boards "The dashboards page")
  const trimmed = bare === '/dashboard' ? HOME.path : bare
  const page = ALL_PAGES.find((p) => p.path === trimmed)
  return page === undefined ? { path: pagePath(HOME, ws), query: {} } : { path: pagePath(page, ws), query }
}

/** The workspace a route names, or null. */
export function routeWorkspace(route: RouteFacts): string | null {
  const ws = route.params['ws']
  return typeof ws === 'string' ? ws : null
}

export type RouteView = 'page' | 'other-workspace' | 'rehome'

/** What the shell draws for `route` while `open` is the open workspace (null: none yet). */
export function routeView(open: string | null, route: RouteFacts): RouteView {
  const ws = routeWorkspace(route)
  // the rehome route, and the router's start before its first navigation (no route matched yet), name no workspace
  if (open === null || route.name === REHOME || ws === null) return 'rehome'
  return ws === open ? 'page' : 'other-workspace'
}

/** Whether a move from `from` to `to` asks about unsaved edits: another page, or the same page in another workspace
 * (T1). A change of the query or hash on the same page asks nothing (a page whose content follows its query asks
 * itself). */
export function leaveAsks(to: RouteFacts, from: RouteFacts): boolean {
  return to.name !== from.name || routeWorkspace(to) !== routeWorkspace(from)
}
