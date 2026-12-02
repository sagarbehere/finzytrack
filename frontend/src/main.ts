import { createApp, defineAsyncComponent } from 'vue'

// S0174 (BL-0328): Inter, the visual language's face, served by the app itself: the build bundles its weight-axis
// files (upright only; the app draws no italic) and serves them from its own origin under the CSP's
// `default-src 'self'`. Nothing is fetched from outside (tests/unit/app/galleryBuild.test.ts).
import '@fontsource-variable/inter/wght.css'
import './app/theme.css'

import { createWebHistory } from 'vue-router'

import App from './App.vue'
import { installFoundations, installShellApp } from './app/install'
import { isApplePlatform } from './platform/os'
import { shellToken } from './platform/shellToken'

// The app's foundations (S0166): one error sink, one API layer, one bounded QueryClient, the notices (S0207); for the
// shell (S0175) also the router and the theme (app/install.ts). The backend's origin is the page's own: the sidecar serves the
// bundle (BL-0324), and the acceptance harness sends the preview origin's /api to its sidecar; the desktop shell
// injects its port with the first shell slice (ARCHITECTURE.md §5). Every request carries the shell token its host set
// (S0194, `platform/shellToken.ts`).
// S0170: the design gallery is a dev-server page (`pnpm dev`, then /dev/gallery). A production build makes
// `import.meta.env.DEV` false, so this branch and the gallery's chunk are dropped (tests/unit/app/galleryBuild.test.ts).
const gallery = import.meta.env.DEV && window.location.pathname === '/dev/gallery'
const options = { api: { baseUrl: window.location.origin, token: shellToken() } }
if (gallery) {
  const app = createApp(defineAsyncComponent(() => import('./app/gallery/GalleryPage.vue')))
  installFoundations(app, options)
  app.mount('#app')
} else {
  const app = createApp(App)
  installShellApp(app, { ...options, history: createWebHistory(), apple: isApplePlatform() })
  app.mount('#app')
}
