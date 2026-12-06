// The gallery's shell harness, mounted (S0233; A-transactions.md Part B, B.1.11, T6): its own app at
// `/dev/gallery/table`, with a memory router whose routes are the shell's (`/w/<key>/<page>`, every page of
// `ALL_PAGES`): Transactions draws the gallery's table page, every other page only its heading. The router's guard is
// the app's own rule (`leaveAsks`, `confirmLeaveAll`): leaving a page with unsaved edits asks first, a query change
// asks nothing. Dev only (main.ts; tests/unit/app/galleryBuild.test.ts).
// S0224: the `return` mode (`/dev/gallery/return/…`) has a web history under that base, so Back and Forward are the
// browser's, and Dashboards draws figures that drill into Transactions (`ReturnSource.vue`), for return focus. Both
// modes install the app's return-focus port (`installReturnFocus`), as the shell app does.
// S0226: the `paged` mode (`/dev/gallery/paged`) is the table mode with Transactions drawing the paged page
// (`PagedPage.vue`) and the invented list server (`listServer.ts`) as the API layer's fetch.
// S0227: the `filters` mode (`/dev/gallery/filters/…`) is the paged mode with a web history under that base, so the
// filter bar's URL is the address bar's and Back and Forward are the browser's, and with Dashboards' drill links
// (`ReturnSource.vue`), for the filters and the drill-down. S0241: the server answers `accounts.list` too
// (`?accounts=N|fail|slow`).
// S0249: the `cards` mode (`/dev/gallery/cards`) is the table mode with Transactions drawing the cards page
// (`CardsPage.vue`: invented changes, cards under 640 px).
import { createApp, defineComponent, h } from 'vue'
import { createMemoryHistory, createRouter, createWebHistory, type Router } from 'vue-router'

import { confirmLeaveAll } from '../../components/app/useUnsavedGuard'
import { installFoundations, type Foundations } from '../install'
import { leaveAsks } from '../routes'
import { installReturnFocus } from '../returnFocus'
import { ALL_PAGES } from '../shell/pages'
import { installPlatform } from '../shell/platform'
import GalleryShell from './GalleryShell.vue'
import CardsPage from './CardsPage.vue'
import { createListServer, PAGED_SERVER } from './listServer'
import PagedPage from './PagedPage.vue'
import ReturnSource from './ReturnSource.vue'
import TablePage from './TablePage.vue'
import { HARNESS_WORKSPACE } from './tableSpecimen'

/** Every page but Transactions: its heading, so a test sees which page is shown. */
const Heading = defineComponent({
  props: { title: { type: String, required: true } },
  setup: (props) => () => h('h1', { tabindex: '-1', class: 'text-page-title font-bold px-8 py-6' }, props.title),
})

/** `table`: a memory router (the address bar stays `/dev/gallery/table`); `return`: a web history under
 * `/dev/gallery/return/`, with figures on Dashboards. */
export type HarnessMode = 'table' | 'return' | 'paged' | 'filters' | 'cards'
export const RETURN_BASE = '/dev/gallery/return/'
export const FILTERS_BASE = '/dev/gallery/filters/'

export function harnessRouter(mode: HarnessMode = 'table'): Router {
  const web = mode === 'return' || mode === 'filters'
  const own = (id: string) => id === 'transactions' || (web && id === 'dashboards')
  const paged = mode === 'paged' || mode === 'filters'
  const router = createRouter({
    history: web ? createWebHistory(mode === 'return' ? RETURN_BASE : FILTERS_BASE) : createMemoryHistory(),
    routes: [
      ...ALL_PAGES.map((p) => ({
        path: `/w/:ws${p.path}`,
        name: p.id,
        component:
          p.id === 'transactions'
            ? mode === 'cards'
              ? CardsPage
              : paged
                ? PagedPage
                : TablePage
            : own(p.id)
              ? ReturnSource
              : Heading,
        props: own(p.id) ? false : { title: p.label },
      })),
      { path: '/:rest(.*)*', redirect: `/w/${HARNESS_WORKSPACE}/transactions` },
    ],
  })
  router.beforeEach((to, from) => (leaveAsks(to, from) ? confirmLeaveAll() : true))
  return router
}

export async function mountHarness(
  el: string,
  options: Foundations,
  apple: boolean,
  mode: HarnessMode = 'table',
): Promise<void> {
  const app = createApp(GalleryShell)
  if (mode === 'paged' || mode === 'filters') {
    // the invented server answers the list reads through the real API layer (`?blocks=N`, default 10,000)
    const blocks = Number.parseInt(new URLSearchParams(window.location.search).get('blocks') ?? '10000', 10)
    const delay = Number.parseInt(new URLSearchParams(window.location.search).get('delay') ?? '120', 10)
    // S0241: `?accounts=N` adds N invented accounts (a long list); `fail`: the first two accounts reads fail; `slow`: it
    // takes 4 s ("Loading accounts…")
    const accountsParam = new URLSearchParams(window.location.search).get('accounts') ?? ''
    const extra = Number.parseInt(accountsParam, 10)
    const server = createListServer({
      count: Math.max(0, Math.min(50_000, blocks || 0)),
      delay: Math.max(0, Math.min(10_000, delay || 0)),
      accounts: Math.max(0, Math.min(20_000, extra || 0)),
    })
    // `fail`: the page's own read and the one the field's first opening makes both fail (opening after a failure reads
    // again, S0241 fix round 1), so the field shows the failure; the next read (Try again, or opening again) succeeds
    if (accountsParam === 'fail') server.failAccounts(2)
    if (accountsParam === 'slow') server.accountsTake(4000)
    // `?totals=slow`: the first totals read takes 4 s (P10: the rows are drawn meanwhile); `?totals=fail`: it fails
    const totals = new URLSearchParams(window.location.search).get('totals')
    if (totals === 'slow') server.totalsTake(4000)
    if (totals === 'fail') server.failTotals(1)
    app.provide(PAGED_SERVER, server)
    const { versions, errors } = installFoundations(app, { ...options, api: { ...options.api, fetch: server.respond } })
    // the invented workspace is open, as the shell's boot makes the real one: a newer ledger version seen by one read
    // invalidates the others (the totals after the list restarted), as in the app (BL-0323), and an error of this
    // workspace would be shown as a toast (so "no toast" is a real check)
    versions.setOpen(HARNESS_WORKSPACE)
    errors.setOpenWorkspace(HARNESS_WORKSPACE)
  } else installFoundations(app, options)
  installPlatform(app, { apple })
  const router = harnessRouter(mode)
  app.use(router)
  installReturnFocus(app, router)
  // the memory router starts on Transactions; the web history on the address bar's own page
  if (mode === 'table' || mode === 'paged' || mode === 'cards')
    await router.push(`/w/${HARNESS_WORKSPACE}/transactions`)
  else await router.isReady()
  app.mount(el)
}
