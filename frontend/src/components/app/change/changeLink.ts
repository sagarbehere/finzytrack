// Where a change is shown (S0263, S-U2 U2-6; B.2 "Routes (frontend)": `/w/:ws/activity/:changeId`; ADR-0018): the change
// page's route name, its path under a workspace, and the location of one change; and the Activity list's location. They
// live with ChangeView (S0264), so any feature that shows a change's outcome (ProposalReview's "Open in Activity") links
// to it without reaching into the Activity feature; `features/activity/changeRoute.ts` re-exports them. The page
// belongs to Activity (the sidebar marks Activity, the window title says "Activity"); the shell and the gallery's
// harness both add it.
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

/** The Activity list of workspace `ws` (its route is the page's, named by its page id). */
export function activityRoute(ws: string): RouteLocationRaw {
  return { name: CHANGE_ROUTE.pageId, params: { ws } }
}
