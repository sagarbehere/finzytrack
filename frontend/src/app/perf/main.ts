// The perf specimen's entry (S0242, BL-0413; A-transactions.md B.1.13, T6): `perf.html` loads it; `vite build --mode
// perf` builds only that page, into its own folder (`scripts/perf-build.mjs`), and the app's build leaves it out
// (tests/unit/app/galleryBuild.test.ts). It mounts the gallery's shell (`GalleryShell`: the shell's key listener,
// popup layer, toasts and key registry, as the app's shell gives a page) with one page, `PerfPage.vue`, and the
// invented list server (`../gallery/listServer.ts`, INV-23) as the API layer's fetch, wrapped to note each list
// answer's arrival (`record.ts`). Query: `blocks` (default 10,000), `delay` (ms per read, default 20), and the
// controls, ms of busy wait (default 0): `burnData` after each list answer, `burnKey` in each keydown's first
// listener, `burnScroll` in each scroll event (the frame's scroll steps), `burnLate` in a window keydown listener added
// after the recorder's, as the shell's own key listener is.
import '@fontsource-variable/inter/wght.css'
import '../theme.css'

import { preloadFont } from '../fontPreload'

import { createApp } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

import { isApplePlatform } from '../../platform/os'
import { shellToken } from '../../platform/shellToken'
import GalleryShell from '../gallery/GalleryShell.vue'
import { createListServer } from '../gallery/listServer'
import { HARNESS_WORKSPACE } from '../gallery/tableSpecimen'
import { installFoundations } from '../install'
import { installReturnFocus } from '../returnFocus'
import { installPlatform } from '../shell/platform'
import PerfPage from './PerfPage.vue'
import { burn, closeKeyTask, firstBlockDrawn, noteAnswer, startRecord } from './record'

// S1030 (BL-1075): the web font's file is asked for now; rows can still be first laid out in the system font when
// the file is slow (app/fontPreload.ts)
preloadFont()

const params = new URLSearchParams(window.location.search)
/** A whole number from the query, within [0, max], else `fallback`. */
function knob(name: string, fallback: number, max: number): number {
  const value = Number.parseInt(params.get(name) ?? '', 10)
  return Number.isNaN(value) ? fallback : Math.max(0, Math.min(max, value))
}
const burnData = knob('burnData', 0, 1000)
const record = startRecord({ burnKey: knob('burnKey', 0, 1000) })
const burnScroll = knob('burnScroll', 0, 1000)
if (burnScroll > 0)
  document.addEventListener(
    'scroll',
    () => {
      burn(burnScroll)
    },
    { capture: true },
  )
const burnLate = knob('burnLate', 0, 1000)
if (burnLate > 0)
  window.addEventListener('keydown', () => {
    burn(burnLate)
  })
const server = createListServer({ count: knob('blocks', 10_000, 50_000), delay: knob('delay', 20, 10_000) })

async function respond(input: Request): Promise<Response> {
  const response = await server.respond(input)
  const url = new URL(input.url)
  if (url.pathname.endsWith('/transactions.list')) {
    noteAnswer(record, url.searchParams.get('cursor'), firstBlockDrawn)
    if (burnData > 0) burn(burnData)
  }
  return response
}

const app = createApp(GalleryShell)
const { versions, errors } = installFoundations(app, {
  api: { baseUrl: window.location.origin, token: shellToken(), fetch: respond as unknown as typeof globalThis.fetch },
})
// the invented workspace is open, as in the gallery's paged harness (galleryHarness.ts)
versions.setOpen(HARNESS_WORKSPACE)
errors.setOpenWorkspace(HARNESS_WORKSPACE)
installPlatform(app, { apple: isApplePlatform() })
const transactions = `/w/${HARNESS_WORKSPACE}/transactions`
const router = createRouter({
  history: createMemoryHistory(),
  routes: [
    { path: '/w/:ws/transactions', component: PerfPage },
    { path: '/:rest(.*)*', redirect: transactions },
  ],
})
app.use(router)
installReturnFocus(app, router)
void router.push(transactions).then(() => {
  app.mount('#app')
  // after every listener the app adds at mount (the shell's `useShortcuts` among them)
  closeKeyTask()
})
