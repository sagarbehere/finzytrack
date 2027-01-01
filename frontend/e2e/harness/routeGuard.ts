// The harness's route guard for one request (S0030; S0175, S0194; S0273): fixtures.ts runs it on every request of every
// context it arms. Apart from Playwright, so vitest pins it (tests/unit/e2eHarness.test.ts).
import type { APIResponse } from '@playwright/test'

import { apiForward, requestAllowed } from './policy'

/** The parts of Playwright's `Route` the guard uses. */
export interface RouteLike {
  request(): { url(): string; allHeaders(): Promise<Record<string, string>> }
  fetch(options: { url: string; headers: Record<string, string> }): Promise<APIResponse>
  fulfill(options: { response: APIResponse }): Promise<void>
  fallback(): Promise<void>
  abort(errorCode?: string): Promise<void>
}

/**
 * S1536 (BL-2548, EP-33): each request of the harness to the sidecar has a connection of its own. Playwright's client
 * keeps a connection for the next request, and the sidecar closes one idle for 5 s (uvicorn's default), so a request
 * sent just then was reset. Asked to close, the sidecar says so in its answer, and the client drops the connection
 * (it keeps one whose answer does not say so). Never a retry (`maxRetries`): it could do a POST twice, and would hide
 * a sidecar that drops connections.
 */
export const OWN_CONNECTION = { connection: 'close' }

/** Set by the guard fixture once its end-of-test checks are done: the test's contexts close next. */
export interface Ending {
  ended: boolean
}

/**
 * The guard's end of a test (S0273): run its end-of-test checks, then mark the end, also when a check fails. The end
 * is marked only after the checks, so a route step failing while they run (the a11y check drives the page) still
 * fails the test.
 */
export async function endTest(ending: Ending, checks: () => Promise<void>): Promise<void> {
  try {
    await checks()
  } finally {
    ending.ended = true
  }
}

export interface GuardRule {
  ours: string[]
  forward: { preview: string; backend: string }
  problems: string[]
  ending: Ending
}

/**
 * Forward the preview origin's /api to the run's sidecar, pass our own origins on, and refuse and record any other.
 *
 * S0273: the app keeps reading /api after a test's last step, so its context can close under a request still in
 * this handler; its next step then fails ("route.fetch: Test ended."), which Playwright reports against the test. A
 * step that fails once the guard's checks are done is therefore let go; before that, any failure still fails the
 * test. A foreign request is recorded before it is aborted, so it is still refused and recorded at the end (a record
 * made after the guard's last check is read by no one: the guard's stated limit).
 */
export async function guardRoute(route: RouteLike, { ours, forward, problems, ending }: GuardRule): Promise<void> {
  const url = route.request().url()
  try {
    const sidecarUrl = apiForward(url, forward.preview, forward.backend)
    if (sidecarUrl !== null) {
      // S0175: the page asks its own origin for /api, as it will when the sidecar serves the bundle (BL-0324); here
      // the preview server serves the bundle, so the request goes to this run's sidecar, and only to it.
      // S0194: the page's own headers (its token among them) with the sidecar's own Host, as when it serves the page
      const page = Object.entries(await route.request().allHeaders()).filter(([name]) => name !== 'host')
      const headers = { ...Object.fromEntries(page), ...OWN_CONNECTION }
      await route.fulfill({ response: await route.fetch({ url: sidecarUrl, headers }) })
    } else if (requestAllowed(url, ours)) {
      await route.fallback()
    } else {
      problems.push(`request to a foreign origin, aborted: ${url}`)
      await route.abort('blockedbyclient')
    }
  } catch (err) {
    if (ending.ended) return
    throw err
  }
}
