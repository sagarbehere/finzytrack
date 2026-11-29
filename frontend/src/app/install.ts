// The app's plugins, in one place (S0166, S0175): the error sink, the API layer and the bounded QueryClient for every
// page; the router, the theme and the notices for the shell. `main.ts` installs them on the real app; tests install
// them with a memory history and a fake fetch.
import type { App } from 'vue'
import type { RouterHistory } from 'vue-router'

import { createApi, installApi, type ApiOptions } from '../api/client'
import { browserStorage } from '../platform/storage'
import { createErrorSink, installErrors } from './errors'
import { createNotices, installNotices } from './notices'
import { createAppQueryClient, DESKTOP_CACHE_BOUNDS, installQueryClient } from './queryClient'
import { createAppRouter } from './router'
import { installPlatform } from './shell/platform'
import { createTheme, installTheme } from './shell/theme'

export interface Foundations {
  /** The backend's origin, and for tests the fetch to use. */
  api: ApiOptions
}

export function installFoundations(app: App, options: Foundations): void {
  const errors = createErrorSink()
  installErrors(app, errors)
  installApi(app, createApi(options.api))
  installQueryClient(app, createAppQueryClient(DESKTOP_CACHE_BOUNDS, errors))
}

export interface ShellOptions extends Foundations {
  history: RouterHistory
  /** ⌘ (Apple systems) or Ctrl (Windows, Linux) for shortcuts. */
  apple: boolean
}

export function installShellApp(app: App, options: ShellOptions): void {
  installFoundations(app, options)
  app.use(createAppRouter(options.history))
  installTheme(
    app,
    createTheme({
      storage: browserStorage(),
      media: window.matchMedia('(prefers-color-scheme: dark)'),
      root: document.documentElement,
    }),
  )
  installNotices(app, createNotices())
  installPlatform(app, { apple: options.apple })
}
