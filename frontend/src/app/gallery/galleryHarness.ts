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
// (`?accounts=N|fail|slow`). S1055: the table mode installs it too, for the cell pickers' `accounts.list` and
// `commodities.list` (`window.__listServer`, dev only).
// S0249: the `cards` mode (`/dev/gallery/cards`) is the table mode with Transactions drawing the cards page
// (`CardsPage.vue`: invented changes, cards under 640 px).
// S0252: the `activity` mode (`/dev/gallery/activity/w/<ws>/activity?…`) has a web history under that base and draws the
// real Activity page (`features/activity`) over the invented Activity server (`activityServer.ts`) as the API layer's
// fetch: `?count=N` changes (default 40), `?trail=damaged|unreadable`, `?setAside=N|unknown`, `?delay=ms`, `?agent=name`
// (repeated; S0255), `?flaggedEvery=n` (S0257) (the harness's own parameters; the page reads only its filter names); the
// shell draws the notice band with the Activity alerts (S0257). A test drives the server through
// `window.__activityServer` (dev only).
// S0264: the `proposal` mode (`/dev/gallery/proposal/w/<ws>/transactions?…`) has a web history under that base and draws
// the gallery's add form (`ProposalPage.vue`: `useProposal` and ProposalReview) on Transactions over the invented
// proposal server (`proposalServer.ts`), whose other paths go to the invented Activity server, so Activity and a
// change's page are there for "Open in Activity": `?case=plain|breaks|error|offscreen|unlisted` (the plan proposed),
// `?delay=ms`. A test drives the server through `window.__proposalServer` (dev only).
// S0312: the `tree` mode (`/dev/gallery/tree`) is the table mode opened on Accounts, which draws the tree page
// (`TreePage.vue`: invented accounts in the DataTable's tree rows).
// S0329: the `accounts` mode (`/dev/gallery/accounts/w/<ws>/accounts?…`) has a web history under that base and draws
// the real Accounts page (`features/accounts`) over the invented accounts server (`accountsServer.ts`) as the API
// layer's fetch; Transactions draws its heading, so a drill lands there with its URL (S0337: Activity too, for ⌥H):
// `?case=board|zero|empty`,
// `?delay=ms` (the harness's own parameters; the page reads only its filter names). A test drives the server through
// `window.__accountsServer` (dev only).
import { createApp, defineComponent, h } from 'vue'
import { createMemoryHistory, createRouter, createWebHistory, type Router } from 'vue-router'

import { confirmLeaveAll } from '../../components/app/useUnsavedGuard'
import { parseLedgerVersion } from '../../domain/brands'
import { installFoundations, type Foundations } from '../install'
import { leaveAsks } from '../routes'
import { installReturnFocus } from '../returnFocus'
import { ALL_PAGES } from '../shell/pages'
import { installPlatform } from '../shell/platform'
import GalleryShell from './GalleryShell.vue'
import { AccountsPage } from '../../features/accounts'
import { ActivityPage, CHANGE_ROUTE, ChangeDetailPage } from '../../features/activity'
import { createAccountsServer } from './accountsServer'
import { createActivityServer } from './activityServer'
import CardsPage from './CardsPage.vue'
import { createListServer, PAGED_SERVER } from './listServer'
import PagedPage from './PagedPage.vue'
import ProposalPage from './ProposalPage.vue'
import { createProposalServer, type ProposalCase } from './proposalServer'
import ReturnSource from './ReturnSource.vue'
import TablePage from './TablePage.vue'
import TreePage from './TreePage.vue'
import { HARNESS_WORKSPACE } from './tableSpecimen'

/** Every page but Transactions: its heading, so a test sees which page is shown. */
const Heading = defineComponent({
  props: { title: { type: String, required: true } },
  setup: (props) => () => h('h1', { tabindex: '-1', class: 'text-page-title font-bold px-8 py-6' }, props.title),
})

/** `table`: a memory router (the address bar stays `/dev/gallery/table`); `return`: a web history under
 * `/dev/gallery/return/`, with figures on Dashboards. */
export type HarnessMode =
  'table' | 'return' | 'paged' | 'filters' | 'cards' | 'activity' | 'proposal' | 'tree' | 'accounts'
export const RETURN_BASE = '/dev/gallery/return/'
export const FILTERS_BASE = '/dev/gallery/filters/'
export const ACTIVITY_BASE = '/dev/gallery/activity/'
export const PROPOSAL_BASE = '/dev/gallery/proposal/'
export const ACCOUNTS_BASE = '/dev/gallery/accounts/'

export function harnessRouter(mode: HarnessMode = 'table'): Router {
  const activity = mode === 'activity' || mode === 'proposal'
  const web = mode === 'return' || mode === 'filters' || activity || mode === 'accounts'
  const own = (id: string) => id === 'transactions' || (web && !activity && id === 'dashboards')
  const paged = mode === 'paged' || mode === 'filters'
  const base =
    mode === 'return'
      ? RETURN_BASE
      : mode === 'activity'
        ? ACTIVITY_BASE
        : mode === 'proposal'
          ? PROPOSAL_BASE
          : mode === 'accounts'
            ? ACCOUNTS_BASE
            : FILTERS_BASE
  const router = createRouter({
    history: web ? createWebHistory(base) : createMemoryHistory(),
    routes: [
      ...ALL_PAGES.map((p) => ({
        path: `/w/:ws${p.path}`,
        name: p.id,
        meta: { title: p.label, description: p.description, pageId: p.id },
        component:
          p.id === 'activity' && mode !== 'accounts'
            ? ActivityPage
            : mode === 'accounts' && p.id === 'accounts'
              ? AccountsPage
              : mode === 'tree' && p.id === 'accounts'
                ? TreePage
                : p.id === 'transactions'
                  ? mode === 'proposal'
                    ? ProposalPage
                    : mode === 'cards'
                      ? CardsPage
                      : paged
                        ? PagedPage
                        : TablePage
                  : own(p.id)
                    ? ReturnSource
                    : Heading,
        props:
          own(p.id) ||
          (p.id === 'activity' && mode !== 'accounts') ||
          ((mode === 'tree' || mode === 'accounts') && p.id === 'accounts')
            ? false
            : { title: p.label },
      })),
      // S0263: a change's page, in the activity mode (S0264: and the proposal mode)
      ...(activity
        ? [
            {
              path: `/w/:ws${CHANGE_ROUTE.path}`,
              name: CHANGE_ROUTE.name,
              component: ChangeDetailPage,
              meta: { title: 'Activity', pageId: CHANGE_ROUTE.pageId },
            },
          ]
        : []),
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
    // again, S0241 fix round 1), so the field shows the failure; the next read (Try again, or opening again) succeeds.
    // A test opens the field only once the page's read has failed (`#accounts-read` says `error`; S0271, BL-0479):
    // opened while that read is still out, the field reads nothing, and its next read would be the second failure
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
  } else if (mode === 'activity') {
    const q = new URLSearchParams(window.location.search)
    const count = Number.parseInt(q.get('count') ?? '40', 10)
    const trail = q.get('trail')
    const setAside = q.get('setAside')
    const server = createActivityServer({
      count: Math.max(0, Math.min(5000, count || 0)),
      delay: Math.max(0, Math.min(10_000, Number.parseInt(q.get('delay') ?? '60', 10) || 0)),
      state: trail === 'damaged' || trail === 'unreadable' ? trail : 'ok',
      setAside: setAside === 'unknown' ? null : Math.max(0, Number.parseInt(setAside ?? '0', 10) || 0),
      // `agent=` (each, in turn; S0255): the names the agents claim, such as a hostile one for the Who rule
      ...(q.getAll('agent').length === 0 ? {} : { agents: q.getAll('agent').slice(0, 10) }),
      // `flaggedEvery=n` (S0257): only every n-th agent change broke a reconciled balance
      flaggedEvery: Math.max(1, Math.min(1000, Number.parseInt(q.get('flaggedEvery') ?? '1', 10) || 1)),
      // `newer=1` (S1029): a record by a newer Finzytrack after the first change, for its Status words
      newer: q.get('newer') === '1',
    })
    ;(window as unknown as { __activityServer?: unknown }).__activityServer = server
    const { versions, errors } = installFoundations(app, { ...options, api: { ...options.api, fetch: server.respond } })
    versions.setOpen(HARNESS_WORKSPACE)
    errors.setOpenWorkspace(HARNESS_WORKSPACE)
    // S1027 (BL-1067): the news of the server's ledger version now, as an answer to any read would bring it (the
    // window then reads its ledger queries again: the Activity list's first page after the 1 s pause)
    ;(window as unknown as { __ledgerNews?: () => void }).__ledgerNews = () => {
      const ticket = versions.begin(HARNESS_WORKSPACE)
      const version = parseLedgerVersion(server.version())
      if (ticket !== null && version !== null) versions.observe(ticket, version, null)
    }
  } else if (mode === 'proposal') {
    const q = new URLSearchParams(window.location.search)
    const delay = Math.max(0, Math.min(10_000, Number.parseInt(q.get('delay') ?? '60', 10) || 0))
    const activityServer = createActivityServer({ count: 12, delay })
    const kase = q.get('case')
    const cases: readonly ProposalCase[] = ['plain', 'breaks', 'error', 'offscreen', 'unlisted']
    const server = createProposalServer({
      delay,
      fallback: (input) => activityServer.respond(input),
      defaultCase: cases.find((c) => c === kase) ?? 'plain',
    })
    ;(window as unknown as { __proposalServer?: unknown }).__proposalServer = server
    const { versions, errors } = installFoundations(app, { ...options, api: { ...options.api, fetch: server.respond } })
    versions.setOpen(HARNESS_WORKSPACE)
    errors.setOpenWorkspace(HARNESS_WORKSPACE)
  } else if (mode === 'accounts') {
    const q = new URLSearchParams(window.location.search)
    const kase = q.get('case')
    const server = createAccountsServer({
      delay: Math.max(0, Math.min(10_000, Number.parseInt(q.get('delay') ?? '40', 10) || 0)),
      case: kase === 'zero' || kase === 'empty' ? kase : 'board',
    })
    ;(window as unknown as { __accountsServer?: unknown }).__accountsServer = server
    const { versions, errors } = installFoundations(app, { ...options, api: { ...options.api, fetch: server.respond } })
    versions.setOpen(HARNESS_WORKSPACE)
    errors.setOpenWorkspace(HARNESS_WORKSPACE)
  } else if (mode === 'table') {
    // S1055: the cell pickers read `accounts.list` and `commodities.list` from the invented list server
    const server = createListServer({ count: 0, delay: 40, accounts: 0 })
    ;(window as unknown as { __listServer?: unknown }).__listServer = server
    const { versions, errors } = installFoundations(app, { ...options, api: { ...options.api, fetch: server.respond } })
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
  else if (mode === 'tree') await router.push(`/w/${HARNESS_WORKSPACE}/accounts`)
  else await router.isReady()
  app.mount(el)
}
