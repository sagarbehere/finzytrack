// The app's plugins, in one place (S0166, S0175): the error sink, the API layer and the bounded QueryClient for every
// page, with the ledger version tracker and the focus check (S0206) and the notices it shows a failed check in (S0207);
// the router and the theme for the shell. `main.ts` installs them on the real app; tests install them with a memory history and a fake fetch.
import type { App } from 'vue'
import type { RouterHistory } from 'vue-router'

import { createApi, installApi, type ApiOptions } from '../api/client'
import { browserStorage } from '../platform/storage'
import { createErrorSink, installErrors } from './errors'
import { createFocusCheck, installFocusCheck } from './focusCheck'
import { createLedgerVersions } from './ledgerVersions'
import { createNotices, installNotices } from './notices'
import { createAppQueryClient, DESKTOP_CACHE_BOUNDS, installQueryClient } from './queryClient'
import { installReturnFocus } from './returnFocus'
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
  const client = createAppQueryClient(DESKTOP_CACHE_BOUNDS, errors)
  // S0206 (BL-0323): one ledger version tracker, over the one QueryClient; the API layer feeds it every ledger answer,
  // and the focus check asks with it.
  const versions = createLedgerVersions(client)
  const api = createApi({ ...options.api, versions })
  installApi(app, api)
  installQueryClient(app, client)
  // S0207: the notices are the app's (the focus check shows a failed check in the band)
  const notices = createNotices()
  installNotices(app, notices)
  installFocusCheck(app, createFocusCheck({ api, versions, errors, notices }))
}

export interface ShellOptions extends Foundations {
  history: RouterHistory
  /** ⌘ (Apple systems) or Ctrl (Windows, Linux) for shortcuts. */
  apple: boolean
}

export function installShellApp(app: App, options: ShellOptions): void {
  installFoundations(app, options)
  const router = createAppRouter(options.history)
  app.use(router)
  // S0224: Back from a drill-down returns focus to the figure (`components/app/returnFocus.ts`)
  installReturnFocus(app, router)
  installTheme(
    app,
    createTheme({
      storage: browserStorage(),
      media: window.matchMedia('(prefers-color-scheme: dark)'),
      root: document.documentElement,
    }),
  )
  installPlatform(app, { apple: options.apple })
}
