// The harness's rule for a failed request of ours (S0030; S0279). Apart from Playwright, so vitest pins it
// (tests/unit/e2eHarness.test.ts); fixtures.ts applies it to every `requestfailed` of every context it arms.
import { POST_READS } from '../../src/api/postReads'
import { requestAllowed } from './policy'

/**
 * Whether *errorText* is the browser's text for a request the page itself cancelled (an `AbortController`): Chromium's
 * `net::ERR_ABORTED` exactly; WebKit's by the substring `cancelled`, as Playwright's own WebKit code matches it, since
 * WebKit's text differs by port (`cancelled` on macOS; `Load request cancelled` on Linux, S0279 F1). Firefox is not run,
 * so its text is not here.
 */
export function isCancel(errorText: string): boolean {
  return errorText === 'net::ERR_ABORTED' || errorText.includes('cancelled')
}

export interface FailedRequest {
  url: string
  method: string
  /** The browser's failure text (`request.failure().errorText`). */
  errorText: string
  /** The page's URL when the request started; undefined when unknown (no page, or a closed one). */
  pageAtStart: string | undefined
  /** The page's URL when it failed; undefined when unknown. */
  pageAtFailure: string | undefined
}

function isApi(url: string): boolean {
  try {
    return new URL(url).pathname.startsWith('/api/')
  } catch {
    return false
  }
}

/** A `POST` to one of the operations the app itself may abort: a dashboard's run, and nothing else. */
function isRun(method: string, url: string): boolean {
  if (method !== 'POST') return false
  const path = new URL(url).pathname
  return POST_READS.some((p) => path.startsWith('/api/w/') && path.endsWith(p.slice(p.indexOf('/ops/'))))
}

/**
 * What the harness records for a failed request, or null when it records nothing.
 *
 * A foreign origin's failure is not recorded here: the route guard refused it and recorded that (routeGuard.ts).
 * S0279: a read the app ended because its page was left is not a failure. The app passes Vue Query's signal to its
 * reads, so leaving a page cancels a read still running (S0257: the product is right; the next visit reads again). It
 * is accepted only when all hold: a GET, to `/api/`, failed with the browser's cancel, and the page's URL changed
 * between its start and its failure (both known). S2538: a cancelled `dashboards.run` is none either, whatever the URLs:
 * the page ends a run it no longer wants, and WebKit tells of it before it tells of the new URL. Every other failure of ours is recorded, with the page's URL at
 * start and at failure, so a record says where it happened. Stated limits (each a false failure, recorded as before
 * S0279): a read cancelled while the page stays (a query invalidated during its fetch); a read that starts after the
 * URL changed and is cancelled on the same URL; a read started on A and cancelled after A -> B -> A (the URLs at start
 * and failure are equal); a full navigation that ends the old document's reads (WebKit gives the new URL at both;
 * Chromium fires no `requestfailed` for a held read). The app navigates only within the document.
 */
export function failureProblem(r: FailedRequest, ours: readonly string[]): string | null {
  if (!requestAllowed(r.url, ours)) return null
  const left =
    r.method === 'GET' &&
    isApi(r.url) &&
    isCancel(r.errorText) &&
    r.pageAtStart !== undefined &&
    r.pageAtFailure !== undefined &&
    r.pageAtStart !== r.pageAtFailure
  if (left || (isCancel(r.errorText) && isRun(r.method, r.url))) return null
  return `request failed: ${r.url} ${r.errorText} (page at start: ${r.pageAtStart ?? 'unknown'}, at failure: ${r.pageAtFailure ?? 'unknown'})`
}
