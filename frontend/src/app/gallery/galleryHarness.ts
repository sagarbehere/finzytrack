// The gallery's shell harness, mounted (S0233; A-transactions.md Part B, B.1.11, T6): its own app at
// `/dev/gallery/table`, with a memory router whose routes are the shell's (`/w/<key>/<page>`, every page of
// `ALL_PAGES`): Transactions draws the gallery's table page, every other page only its heading. The router's guard is
// the app's own rule (`leaveAsks`, `confirmLeaveAll`): leaving a page with unsaved edits asks first, a query change
// asks nothing. Dev only (main.ts; tests/unit/app/galleryBuild.test.ts).
// S0224: the `return` mode (`/dev/gallery/return/…`) has a web history under that base, so Back and Forward are the
// browser's, and Dashboards draws figures that drill into Transactions (`ReturnSource.vue`), for return focus. Both
// modes install the app's return-focus port (`installReturnFocus`), as the shell app does.
import { createApp, defineComponent, h } from 'vue'
import { createMemoryHistory, createRouter, createWebHistory, type Router } from 'vue-router'

import { confirmLeaveAll } from '../../components/app/useUnsavedGuard'
import { installFoundations, type Foundations } from '../install'
import { leaveAsks } from '../routes'
import { installReturnFocus } from '../returnFocus'
import { ALL_PAGES } from '../shell/pages'
import { installPlatform } from '../shell/platform'
import GalleryShell from './GalleryShell.vue'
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
export type HarnessMode = 'table' | 'return'
export const RETURN_BASE = '/dev/gallery/return/'

export function harnessRouter(mode: HarnessMode = 'table'): Router {
  const own = (id: string) => id === 'transactions' || (mode === 'return' && id === 'dashboards')
  const router = createRouter({
    history: mode === 'return' ? createWebHistory(RETURN_BASE) : createMemoryHistory(),
    routes: [
      ...ALL_PAGES.map((p) => ({
        path: `/w/:ws${p.path}`,
        name: p.id,
        component: p.id === 'transactions' ? TablePage : own(p.id) ? ReturnSource : Heading,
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
  installFoundations(app, options)
  installPlatform(app, { apple })
  const router = harnessRouter(mode)
  app.use(router)
  installReturnFocus(app, router)
  // the memory router starts on Transactions; the web history on the address bar's own page
  if (mode === 'table') await router.push(`/w/${HARNESS_WORKSPACE}/transactions`)
  else await router.isReady()
  app.mount(el)
}
