// The gallery's shell harness, mounted (S0233; A-transactions.md Part B, B.1.11, T6): its own app at
// `/dev/gallery/table`, with a memory router whose routes are the shell's (`/w/<key>/<page>`, every page of
// `ALL_PAGES`): Transactions draws the gallery's table page, every other page only its heading. The router's guard is
// the app's own rule (`leaveAsks`, `confirmLeaveAll`): leaving a page with unsaved edits asks first, a query change
// asks nothing. Dev only (main.ts; tests/unit/app/galleryBuild.test.ts).
import { createApp, defineComponent, h } from 'vue'
import { createMemoryHistory, createRouter, type Router } from 'vue-router'

import { confirmLeaveAll } from '../../components/app/useUnsavedGuard'
import { installFoundations, type Foundations } from '../install'
import { leaveAsks } from '../routes'
import { ALL_PAGES } from '../shell/pages'
import { installPlatform } from '../shell/platform'
import GalleryShell from './GalleryShell.vue'
import TablePage from './TablePage.vue'
import { HARNESS_WORKSPACE } from './tableSpecimen'

/** Every page but Transactions: its heading, so a test sees which page is shown. */
const Heading = defineComponent({
  props: { title: { type: String, required: true } },
  setup: (props) => () => h('h1', { tabindex: '-1', class: 'text-page-title font-bold px-8 py-6' }, props.title),
})

export function harnessRouter(): Router {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      ...ALL_PAGES.map((p) => ({
        path: `/w/:ws${p.path}`,
        name: p.id,
        component: p.id === 'transactions' ? TablePage : Heading,
        props: p.id === 'transactions' ? false : { title: p.label },
      })),
      { path: '/:rest(.*)*', redirect: `/w/${HARNESS_WORKSPACE}/transactions` },
    ],
  })
  router.beforeEach((to, from) => (leaveAsks(to, from) ? confirmLeaveAll() : true))
  return router
}

export async function mountHarness(el: string, options: Foundations, apple: boolean): Promise<void> {
  const app = createApp(GalleryShell)
  installFoundations(app, options)
  installPlatform(app, { apple })
  const router = harnessRouter()
  app.use(router)
  await router.push(`/w/${HARNESS_WORKSPACE}/transactions`)
  app.mount(el)
}
