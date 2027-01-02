// The acceptance harness's browser-side rules (S0030; review:27 §1(d); INV-24, BL-0024): which requests a page under
// test may make, and which launcher handshakes the worker accepts. Each rule sits beside the cases that must not pass.
import { describe, expect, it } from 'vitest'

import { apiForward, checkRealClock, OWNER_PORT, parseReady, requestAllowed } from '../../e2e/harness/policy'
import { type FailedRequest, failureProblem, isCancel } from '../../e2e/harness/requestFailures'
import { endTest, guardRoute, type RouteLike } from '../../e2e/harness/routeGuard'

const ours = ['http://localhost:4173', 'http://127.0.0.1:51234']

describe('requests a page may make', () => {
  it('allows the preview server, the harness sidecar and in-page URLs', () => {
    for (const url of [
      'http://localhost:4173/',
      'http://localhost:4173/assets/index-abc.js',
      'http://127.0.0.1:51234/api/boot',
      'data:image/png;base64,AAAA',
      'blob:http://localhost:4173/1234',
      'about:blank',
    ]) {
      expect(requestAllowed(url, ours), url).toBe(true)
    }
  })

  it("refuses the owner's app, other ports, other hosts and other schemes", () => {
    for (const url of [
      `http://127.0.0.1:${String(OWNER_PORT)}/api/transactions`,
      `http://localhost:${String(OWNER_PORT)}/`,
      'http://127.0.0.1:51235/api/boot',
      'http://localhost:51234/api/boot', // the sidecar's port under another host name is not the sidecar's origin
      'https://localhost:4173/',
      'http://example.com/',
      'https://api.openai.com/v1/chat/completions',
      'ws://127.0.0.1:51234/',
      'blob:http://example.com/1234', // a blob URL carries its creator's origin
      'file:///etc/passwd',
      ['http://localhost:4173', 'evil.example/'].join('@'), // userinfo-shaped: the host is evil.example
      'not a url',
    ]) {
      expect(requestAllowed(url, ours), url).toBe(false)
    }
  })

  it("never allows the owner's port, even when it is listed as ours", () => {
    expect(requestAllowed(`http://127.0.0.1:${String(OWNER_PORT)}/`, [`http://127.0.0.1:${String(OWNER_PORT)}`])).toBe(
      false,
    )
  })
})

const ready = {
  backend: 'http://127.0.0.1:51234',
  llm: 'http://127.0.0.1:51300/v1',
  root: '/tmp/ft-acceptance-abc',
  workspace: '/tmp/ft-acceptance-abc/workspace',
  tz: 'America/Los_Angeles',
  frozenAt: '2026-03-31T21:30:00-07:00',
  today: '2026-03-31',
  version: '0.4.0.dev0',
  token: 'A'.repeat(43),
}

describe('the launcher handshake', () => {
  it('accepts a run on loopback ports of its own', () => {
    expect(parseReady(`FT_HARNESS_READY ${JSON.stringify(ready)}`)).toEqual(ready)
  })

  it("refuses the owner's port, non-loopback hosts, a workspace outside the root and malformed lines", () => {
    const bad: Record<string, unknown>[] = [
      { ...ready, backend: `http://127.0.0.1:${String(OWNER_PORT)}` },
      { ...ready, llm: `http://127.0.0.1:${String(OWNER_PORT)}/v1` },
      { ...ready, backend: 'http://0.0.0.0:51234' },
      { ...ready, backend: 'http://192.168.1.5:51234' },
      { ...ready, backend: 'http://localhost:51234' },
      { ...ready, backend: 'http://127.0.0.1:80' },
      { ...ready, backend: 'http://127.0.0.1:51234/api' },
      { ...ready, workspace: '/elsewhere/workspace' },
      { ...ready, workspace: '/tmp/ft-acceptance-abc/../workspace' },
      { ...ready, root: '/tmp/somewhere' },
      { ...ready, frozenAt: '2026-03-31T21:30:00' },
      { ...ready, tz: 'UTC' },
      { ...ready, version: 3 },
      // S0194: the run's shell token, 43 URL-safe characters as the launcher makes it
      { ...ready, token: 'short' },
      { ...ready, token: 'A'.repeat(42) + '=' },
      { ...ready, token: 7 },
    ]
    for (const run of bad) {
      expect(() => parseReady(`FT_HARNESS_READY ${JSON.stringify(run)}`), JSON.stringify(run)).toThrow()
    }
    for (const line of ['', 'FT_HARNESS_READY', 'FT_HARNESS_READY {', `READY ${JSON.stringify(ready)}`]) {
      expect(() => parseReady(line), line).toThrow()
    }
  })
})

describe("the preview origin's /api is the run's sidecar (S0175)", () => {
  const preview = 'http://localhost:4173'
  const backend = 'http://127.0.0.1:52345'

  it("forwards the preview origin's /api/... to the run's sidecar, path and query kept", () => {
    expect(apiForward(`${preview}/api/boot`, preview, backend)).toBe(`${backend}/api/boot`)
    expect(apiForward(`${preview}/api/w/demo/x?a=1&b=2`, preview, backend)).toBe(`${backend}/api/w/demo/x?a=1&b=2`)
  })

  it("forwards nothing else: other paths, other origins, look-alike paths, the owner's port, bad URLs", () => {
    for (const url of [
      `${preview}/`,
      `${preview}/accounts`,
      `${preview}/health`,
      `${preview}/apix/boot`,
      `${preview}/api`,
      'http://localhost:4174/api/boot',
      'http://127.0.0.1:4173/api/boot',
      `${backend}/api/boot`,
      'not a url',
    ])
      expect(apiForward(url, preview, backend), url).toBeNull()
    expect(apiForward(`${preview}/api/boot`, preview, `http://127.0.0.1:${String(OWNER_PORT)}`)).toBeNull()
  })
})

describe('[BL-0413] the browser clock is for the perf project only (S0242 fix round, verifier F2)', () => {
  it('lets the perf project keep the browser clock, and every project the frozen one', () => {
    expect(() => {
      checkRealClock('perf', true)
    }).not.toThrow()
    for (const project of ['perf', 'chromium', 'webkit', 'gallery-chromium'])
      expect(() => {
        checkRealClock(project, false)
      }).not.toThrow()
  })

  it('refuses realClock in any other project, however it is set (must not pass: a spec that unfreezes the clock)', () => {
    for (const project of ['chromium', 'webkit', 'chromium-kolkata', 'gallery-chromium', 'gallery-webkit', 'Perf', ''])
      expect(() => {
        checkRealClock(project, true)
      }).toThrow(/perf project only/)
  })
})

describe('S0273: a route still in flight when the test ends', () => {
  const preview = 'http://localhost:4173'
  const backend = 'http://127.0.0.1:52345'
  const forward = { preview, backend }
  const ours = [preview, backend]
  const ended = new Error('route.fetch: Test ended.')

  /** A route whose every step is refused, as each is once the test's context is closing. */
  function closing(url: string): RouteLike & { aborted: string[] } {
    const aborted: string[] = []
    return {
      aborted,
      request: () => ({ url: () => url, allHeaders: () => Promise.resolve({ host: 'localhost:4173' }) }),
      fetch: () => Promise.reject(ended),
      fulfill: () => Promise.reject(ended),
      fallback: () => Promise.reject(ended),
      abort: (code) => {
        aborted.push(code ?? '')
        return Promise.reject(ended)
      },
    }
  }

  it('lets a forwarded, passed-on or refused request fail quietly once the test has ended', async () => {
    for (const url of [`${preview}/api/boot`, `${preview}/assets/index.js`]) {
      const problems: string[] = []
      await expect(guardRoute(closing(url), { ours, forward, problems, ending: { ended: true } })).resolves.toBe(
        undefined,
      )
      expect(problems, url).toEqual([])
    }
  })

  it('still refuses and records a foreign request after the end (must not pass: a hidden foreign request)', async () => {
    const problems: string[] = []
    const route = closing('http://example.com/x')
    await guardRoute(route, { ours, forward, problems, ending: { ended: true } })
    expect(route.aborted).toEqual(['blockedbyclient'])
    expect(problems).toEqual(['request to a foreign origin, aborted: http://example.com/x'])
  })

  it('fails the test on the same error before the end (must not pass: a real routing failure)', async () => {
    for (const url of [`${preview}/api/boot`, `${preview}/assets/index.js`, 'http://example.com/x']) {
      const problems: string[] = []
      await expect(guardRoute(closing(url), { ours, forward, problems, ending: { ended: false } }), url).rejects.toBe(
        ended,
      )
    }
  })

  it('judges the end at the moment the step is refused, not when the request arrived', async () => {
    let release = (): void => undefined
    const ending = { ended: false }
    const route = closing(`${preview}/api/boot`)
    route.fetch = () =>
      new Promise((_resolve, reject) => {
        release = () => {
          reject(ended)
        }
      })
    const handled = guardRoute(route, { ours, forward, problems: [], ending })
    await Promise.resolve()
    ending.ended = true
    release()
    await expect(handled).resolves.toBe(undefined)
  })
})

describe("S0273: the guard's end of a test", () => {
  it('marks the end only after the checks have run (must not pass: the end marked before the a11y check)', async () => {
    const ending = { ended: false }
    const seen: boolean[] = []
    await endTest(ending, () => {
      seen.push(ending.ended)
      return Promise.resolve()
    })
    expect(seen).toEqual([false])
    expect(ending.ended).toBe(true)
  })

  it('marks the end when a check throws, and passes the failure on', async () => {
    const ending = { ended: false }
    const failed = new Error('axe on http://localhost:4173/')
    const seen: boolean[] = []
    await expect(
      endTest(ending, async () => {
        await Promise.resolve()
        seen.push(ending.ended)
        throw failed
      }),
    ).rejects.toBe(failed)
    expect(seen).toEqual([false])
    expect(ending.ended).toBe(true)
  })
})

describe('S0279: a read the app ended because its page was left', () => {
  const preview = 'http://localhost:4173'
  const sidecar = 'http://127.0.0.1:51234'
  const start = 'http://localhost:4173/activity'
  const left = 'http://localhost:4173/assistant'
  const read = `${preview}/api/w/demo/ops/accounts.list?limit=1000`
  const base: FailedRequest = {
    url: read,
    method: 'GET',
    errorText: 'net::ERR_ABORTED',
    pageAtStart: start,
    pageAtFailure: left,
  }

  it("is no problem: a GET /api read the browser cancelled after the page's URL changed, in each browser", () => {
    // Chromium; WebKit on macOS; WebKit on Linux (WebKitGTK/WPE, as CI runs it; S0279 F1)
    for (const errorText of ['net::ERR_ABORTED', 'cancelled', 'Load request cancelled']) {
      expect(isCancel(errorText), errorText).toBe(true)
      expect(failureProblem({ ...base, errorText }, ours), errorText).toBeNull()
    }
    // the sidecar's own origin too, and a change of the query string alone is a new URL (a filter's read ended)
    expect(failureProblem({ ...base, url: `${sidecar}/api/boot` }, ours)).toBeNull()
    expect(failureProblem({ ...base, pageAtFailure: `${start}?kind=agent` }, ours)).toBeNull()
  })

  it('S2538: nor is a dashboard’s run, a POST that only reads; any other POST is one', () => {
    const run = `${preview}/api/w/demo/ops/dashboards.run`
    expect(failureProblem({ ...base, method: 'POST', url: run }, ours)).toBeNull()
    // WebKit tells of the cancel before it tells of the new URL (fix round 1, F9)
    expect(failureProblem({ ...base, method: 'POST', url: run, pageAtFailure: start }, ours)).toBeNull()
    for (const errorText of ['net::ERR_FAILED', 'Load request failed', ''])
      expect(failureProblem({ ...base, method: 'POST', url: run, errorText }, ours)).not.toBeNull()
    expect(failureProblem({ ...base, method: 'PUT', url: run }, ours)).not.toBeNull()
    for (const op of ['changes.apply', 'transactions.drafts.stage', 'x.dashboards.run'])
      expect(failureProblem({ ...base, method: 'POST', url: `${preview}/api/w/demo/ops/${op}` }, ours)).not.toBeNull()
  })

  it('names the page at start and at failure in what it records', () => {
    expect(failureProblem({ ...base, pageAtFailure: start }, ours)).toBe(
      `request failed: ${read} net::ERR_ABORTED (page at start: ${start}, at failure: ${start})`,
    )
    expect(failureProblem({ ...base, pageAtStart: undefined, pageAtFailure: undefined }, ours)).toBe(
      `request failed: ${read} net::ERR_ABORTED (page at start: unknown, at failure: unknown)`,
    )
  })

  it('must not pass: every other failure of ours is still a problem', () => {
    const cases: [string, Partial<FailedRequest>][] = [
      ['the page stayed', { pageAtFailure: start }],
      ['a POST', { method: 'POST' }],
      ['a PUT', { method: 'PUT' }],
      ['a DELETE', { method: 'DELETE' }],
      ["a lower-case get is not the browser's GET", { method: 'get' }],
      ['a network failure', { errorText: 'net::ERR_FAILED' }],
      ['a refused connection', { errorText: 'net::ERR_CONNECTION_REFUSED' }],
      ['no failure text', { errorText: '' }],
      ["Firefox's cancel (Firefox is not run)", { errorText: 'NS_BINDING_ABORTED' }],
      ['a WebKit failure that is not a cancel', { errorText: 'Load request failed' }],
      ["Chromium's abort inside a longer text", { errorText: 'net::ERR_ABORTED_X' }],
      ['a cancelled asset, not /api/', { url: `${preview}/assets/index-abc.js` }],
      ['a look-alike path', { url: `${preview}/apix/boot` }],
      ['/api without its slash', { url: `${preview}/api` }],
      ['/api/ in the query only', { url: `${preview}/assets/x.js?next=/api/boot` }],
      ['an unknown start page', { pageAtStart: undefined }],
      ['an unknown failure page (closed, or no frame)', { pageAtFailure: undefined }],
      ['both unknown', { pageAtStart: undefined, pageAtFailure: undefined }],
    ]
    for (const [what, change] of cases) {
      expect(failureProblem({ ...base, ...change }, ours), what).toMatch(/^request failed: /)
    }
  })

  it("leaves a foreign origin's failure to the route guard, as before (it records the refusal)", () => {
    for (const url of ['http://example.com/api/boot', `http://127.0.0.1:${String(OWNER_PORT)}/api/boot`]) {
      expect(failureProblem({ ...base, url, pageAtFailure: start }, ours), url).toBeNull()
    }
  })
})
