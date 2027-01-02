// The shell's routes (CAP-UI-NAV, CAP-UI-ROUTER; S0175, S0220): every page at `/w/<workspace key><its v0.3 path>`
// (ADR-0018: the workspace a page reads comes from its route), each an empty page template until its vertical builds
// it. Any other path (`/`, a v0.3 path such as `/accounts?search=`, an unknown page, a malformed key) is the `rehome`
// route, which the shell replaces with the open workspace's page once one is open (`app/routes.ts`). The window
// title is set by the shell (AppShell.vue: "<page> - Finzytrack", or the boot screen's heading). No data is loaded in
// routes (ADR-0050 item 10). Leaving a page with unsaved edits asks first (S0202, L9.M-3): the one router guard below,
// never a page's own `onBeforeRouteLeave` (every page shares one component, so a per-component hook would stay on the
// first page). It asks when the page changes, or when only the workspace in the URL changes (S0220, the technical
// review's T1: the same page in another workspace); a change of the query or hash on the same page remounts nothing
// and asks nothing (a page whose content follows its query asks itself, as BL-0065's Apply filter will).
import { createRouter, type Router, type RouterHistory } from 'vue-router'

import { confirmLeaveAll } from '../components/app/useUnsavedGuard'
import { AccountsPage } from '../features/accounts'
import { ActivityPage, CHANGE_ROUTE, ChangeDetailPage } from '../features/activity'
import { DashboardsPage } from '../features/dashboards'
import { TransactionsPage } from '../features/transactions'

import EmptyPage from './pages/EmptyPage.vue'
import SettingsPage from './pages/SettingsPage.vue'
import { leaveAsks, REHOME, WORKSPACE_KEY_PATTERN } from './routes'
import { ALL_PAGES } from './shell/pages'

declare module 'vue-router' {
  interface RouteMeta {
    title?: string
    description?: string
    pageId?: string
  }
}

/** The Activity page's title and description, which a change's page shares. */
function activityMeta(): { title: string; description: string } {
  const p = ALL_PAGES.find((x) => x.id === CHANGE_ROUTE.pageId)
  return { title: p?.label ?? '', description: p?.description ?? '' }
}

/** The rehome route's view: nothing (the shell replaces the route as soon as a workspace is open). */
const Nothing = { name: 'RehomePlaceholder', render: () => null }

export function createAppRouter(history: RouterHistory): Router {
  const router = createRouter({
    history,
    // a workspace key is lower-case hex: `/w/<KEY IN UPPER CASE>/…` is no workspace (S0220 verifier V1)
    sensitive: true,
    routes: [
      ...ALL_PAGES.map((p) => ({
        path: `/w/:ws(${WORKSPACE_KEY_PATTERN})${p.path}`,
        name: p.id,
        // S0248: Settings' first section; S0252: the Activity page; S0329: the Accounts page; S1045: Transactions;
        // S2538: Dashboards
        component:
          p.id === 'settings'
            ? SettingsPage
            : p.id === 'activity'
              ? ActivityPage
              : p.id === 'accounts'
                ? AccountsPage
                : p.id === 'transactions'
                  ? TransactionsPage
                  : p.id === 'dashboards'
                    ? DashboardsPage
                    : EmptyPage,
        meta: { title: p.label, description: p.description, pageId: p.id },
      })),
      // S0263: a change's page (S-U2 U2-6), under Activity
      {
        path: `/w/:ws(${WORKSPACE_KEY_PATTERN})${CHANGE_ROUTE.path}`,
        name: CHANGE_ROUTE.name,
        component: ChangeDetailPage,
        meta: { ...activityMeta(), pageId: CHANGE_ROUTE.pageId },
      },
      { path: '/:rest(.*)*', name: REHOME, component: Nothing },
    ],
  })
  router.beforeEach((to, from) => (leaveAsks(to, from) ? confirmLeaveAll() : true))
  return router
}
