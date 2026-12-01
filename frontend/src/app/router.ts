// The shell's routes (CAP-UI-NAV, CAP-UI-ROUTER; S0175): the eight pages and Settings at v0.3's paths, each an empty
// page template until its vertical builds it; `/` and any unknown path open Dashboards. The window title is set by the
// shell (AppShell.vue: "<page> - Finzytrack", or the boot screen's heading). No data is loaded in routes (ADR-0050
// item 10). The `/w/:ws/` prefix of ARCHITECTURE.md §3.1 arrives with workspace keys (BL-0102): nothing names a
// workspace in a URL until a workspace can be switched. Leaving a page with unsaved edits asks first (S0202, L9.M-3):
// the one router guard below, never a page's own `onBeforeRouteLeave` (every page shares one component, so a
// per-component hook would stay on the first page). It asks when the page changes; a change of the query or hash on the
// same page remounts nothing and asks nothing (a page whose content follows its query asks itself, as BL-0065's Apply
// filter will).
import { createRouter, type Router, type RouterHistory } from 'vue-router'

import { confirmLeaveAll } from '../components/app/useUnsavedGuard'

import EmptyPage from './pages/EmptyPage.vue'
import { ALL_PAGES, PAGES } from './shell/pages'

declare module 'vue-router' {
  interface RouteMeta {
    title?: string
    description?: string
    pageId?: string
  }
}

const home = PAGES[0]?.path ?? '/'

export function createAppRouter(history: RouterHistory): Router {
  const router = createRouter({
    history,
    routes: [
      { path: '/', redirect: home },
      ...ALL_PAGES.map((p) => ({
        path: p.path,
        name: p.id,
        component: EmptyPage,
        meta: { title: p.label, description: p.description, pageId: p.id },
      })),
      { path: '/:rest(.*)*', redirect: home },
    ],
  })
  router.beforeEach((to, from) => (to.name === from.name ? true : confirmLeaveAll()))
  return router
}
