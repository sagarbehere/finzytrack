// The app's plugins, in one place (S0166, S0175): the error sink, the API layer and the bounded QueryClient for every
// page, with the ledger version tracker and the focus check (S0206) and the notices it shows a failed check in (S0207);
// the router and the theme for the shell. `main.ts` installs them on the real app; tests install them with a memory history and a fake fetch.
import type { App } from 'vue'
import type { RouterHistory } from 'vue-router'

import { createApi, installApi, type ApiOptions } from '../api/client'
import { installListBounds } from '../api/pages'
import type { VersionTracker } from '../api/versions'
import { browserStorage } from '../platform/storage'
import { createErrorSink, installErrors, type ErrorSink } from './errors'
import { createFocusCheck, installFocusCheck } from './focusCheck'
import { createLedgerVersions } from './ledgerVersions'
import { createNotices, installNotices } from './notices'
import { createAppQueryClient, DESKTOP_CACHE_BOUNDS, installQueryClient } from './queryClient'
import { installPorts, type Ports } from './ports'
import { installReturnFocus } from './returnFocus'
import { createAppRouter } from './router'
import { installPlatform } from './shell/platform'
import { createTheme, installTheme } from './shell/theme'

export interface Foundations {
  /** The backend's origin, and for tests the fetch to use. */
  api: ApiOptions
  /** The time zone and the clipboard, for tests (`app/ports.ts`); the system's by default. */
  ports?: Ports
}

/** Installs the foundations; gives back the ledger version tracker and the error sink (the shell tells them which
 * workspace is open; the gallery's paged harness opens its invented one, S0226). */
export function installFoundations(app: App, options: Foundations): { versions: VersionTracker; errors: ErrorSink } {
  const errors = createErrorSink()
  installErrors(app, errors)
  const client = createAppQueryClient(DESKTOP_CACHE_BOUNDS, errors)
  // S0206 (BL-0323): one ledger version tracker, over the one QueryClient; the API layer feeds it every ledger answer,
  // and the focus check asks with it.
  const versions = createLedgerVersions(client)
  const api = createApi({ ...options.api, versions })
  installApi(app, api)
  installQueryClient(app, client)
  // S0226: the bound on the pages one paged list holds (INV-10), beside the cache's own
  installListBounds(app, DESKTOP_CACHE_BOUNDS.maxListPages)
  // S0207: the notices are the app's (the focus check shows a failed check in the band)
  const notices = createNotices()
  installNotices(app, notices)
  installFocusCheck(app, createFocusCheck({ api, versions, errors, notices }))
  // S0227: the civil "today" of the period presets (INV-07); BL-1048: the time zone, the clipboard and the page keys
  installPorts(app, options.ports)
  return { versions, errors }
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
