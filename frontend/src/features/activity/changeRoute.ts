// A change's page route (S0263, S-U2 U2-6; B.2 "Routes (frontend)": `/w/:ws/activity/:changeId`; ADR-0018): its name,
// its path under a workspace, and the location of one change. The page belongs to Activity (the sidebar marks Activity,
// the window title says "Activity"); the shell and the gallery's harness both add it.
import type { RouteLocationRaw } from 'vue-router'

export const CHANGE_ROUTE = {
  name: 'activity-change',
  /** Under `/w/:ws`. */
  path: '/activity/:changeId',
  pageId: 'activity',
} as const

/** Where change `changeId` of workspace `ws` is shown. */
export function changeRoute(ws: string, changeId: string): RouteLocationRaw {
  return { name: CHANGE_ROUTE.name, params: { ws, changeId } }
}
