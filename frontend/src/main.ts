import { createApp, defineAsyncComponent } from 'vue'

// S0174 (BL-0328): Inter, the visual language's face, served by the app itself: the build bundles its weight-axis
// files (upright only; the app draws no italic) and serves them from its own origin under the CSP's
// `default-src 'self'`. Nothing is fetched from outside (tests/unit/app/galleryBuild.test.ts).
import '@fontsource-variable/inter/wght.css'
import './app/theme.css'

import { preloadFont } from './app/fontPreload'

import { createWebHistory } from 'vue-router'

import App from './App.vue'
import { installFoundations, installShellApp } from './app/install'
import { isApplePlatform } from './platform/os'
import { shellToken } from './platform/shellToken'

// S1030 (BL-1075): the web font's file is asked for now; rows can still be first laid out in the system font when
// the file is slow (app/fontPreload.ts)
preloadFont()

// The app's foundations (S0166): one error sink, one API layer, one bounded QueryClient, the notices (S0207); for the
// shell (S0175) also the router and the theme (app/install.ts). The backend's origin is the page's own: the sidecar serves the
// bundle (BL-0324), and the acceptance harness sends the preview origin's /api to its sidecar; the desktop shell
// injects its port with the first shell slice (ARCHITECTURE.md §5). Every request carries the shell token its host set
// (S0194, `platform/shellToken.ts`).
// S0170: the design gallery is a dev-server page (`pnpm dev`, then /dev/gallery). A production build makes
// `import.meta.env.DEV` false, so this branch and the gallery's chunk are dropped (tests/unit/app/galleryBuild.test.ts).
// S0223: `/dev/gallery/table` is the gallery's DataTable page (its own page: it draws up to 20,000 blocks); since S0233
// it runs inside the gallery's shell harness (`app/gallery/galleryHarness.ts`: a memory router, the shell's keys).
// S0224: `/dev/gallery/return/…` is the same harness with a web history, for return focus (Back and Forward).
// S0226: `/dev/gallery/paged` is the same harness with the paged table over an invented list server.
// S0227: `/dev/gallery/filters/…` is the paged harness with a web history, for the filter bar and the drill links.
// S0249: `/dev/gallery/cards` is the same harness with a list of invented changes, drawn as cards under 640 px.
// S0252: `/dev/gallery/activity/…` is the same harness with a web history and the real Activity page over an invented
// Activity server.
// S0264: `/dev/gallery/proposal/…` is the same harness with the gallery's add form, `useProposal` and ProposalReview.
// S0312: `/dev/gallery/tree` is the same harness opened on Accounts, with invented accounts in the DataTable's tree rows.
// S0329: `/dev/gallery/accounts/…` is the same harness with a web history and the real Accounts page over an invented
// accounts server.
const path = window.location.pathname
const options = { api: { baseUrl: window.location.origin, token: shellToken() } }
if (import.meta.env.DEV && path === '/dev/gallery') {
  const app = createApp(defineAsyncComponent(() => import('./app/gallery/GalleryPage.vue')))
  installFoundations(app, options)
  app.mount('#app')
} else if (import.meta.env.DEV && path === '/dev/gallery/table') {
  void import('./app/gallery/galleryHarness').then((h) => h.mountHarness('#app', options, isApplePlatform()))
} else if (import.meta.env.DEV && path === '/dev/gallery/tree') {
  void import('./app/gallery/galleryHarness').then((h) => h.mountHarness('#app', options, isApplePlatform(), 'tree'))
} else if (import.meta.env.DEV && path === '/dev/gallery/cards') {
  void import('./app/gallery/galleryHarness').then((h) => h.mountHarness('#app', options, isApplePlatform(), 'cards'))
} else if (import.meta.env.DEV && path.startsWith('/dev/gallery/activity/')) {
  void import('./app/gallery/galleryHarness').then((h) =>
    h.mountHarness('#app', options, isApplePlatform(), 'activity'),
  )
} else if (import.meta.env.DEV && path.startsWith('/dev/gallery/accounts/')) {
  void import('./app/gallery/galleryHarness').then((h) =>
    h.mountHarness('#app', options, isApplePlatform(), 'accounts'),
  )
} else if (import.meta.env.DEV && path.startsWith('/dev/gallery/proposal/')) {
  void import('./app/gallery/galleryHarness').then((h) =>
    h.mountHarness('#app', options, isApplePlatform(), 'proposal'),
  )
} else if (import.meta.env.DEV && path === '/dev/gallery/paged') {
  void import('./app/gallery/galleryHarness').then((h) => h.mountHarness('#app', options, isApplePlatform(), 'paged'))
} else if (import.meta.env.DEV && path.startsWith('/dev/gallery/filters/')) {
  void import('./app/gallery/galleryHarness').then((h) => h.mountHarness('#app', options, isApplePlatform(), 'filters'))
} else if (import.meta.env.DEV && path.startsWith('/dev/gallery/return/')) {
  void import('./app/gallery/galleryHarness').then((h) => h.mountHarness('#app', options, isApplePlatform(), 'return'))
} else {
  const app = createApp(App)
  installShellApp(app, { ...options, history: createWebHistory(), apple: isApplePlatform() })
  app.mount('#app')
}
