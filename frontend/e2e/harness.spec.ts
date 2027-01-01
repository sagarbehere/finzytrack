// INV-24: the harness's own hard failures, each provoked on purpose (S0030; EP-29: the cases that must not pass). A
// provoked problem is asserted to be recorded and then cleared, so the test itself passes only when the guard caught
// it. The foreign origin is a server each test starts on an OS-assigned loopback port, never the owner's port, so a
// guard regression can never send a real request to the owner's app (S0030 verifier F10).
import { spawnSync } from 'node:child_process'
import { createServer as httpServer } from 'node:http'
import { createServer as netServer, type AddressInfo, type Server } from 'node:net'
import path from 'node:path'

import type { Page, Route } from '@playwright/test'

import { checkA11y, expect, test } from './harness/fixtures'
import { PREVIEW_PORT, runOrigin } from './harness/ports'
import { isCancel } from './harness/requestFailures'
import { guardRoute } from './harness/routeGuard'
import { movedSince, settled, watchMotion } from './keys'

const PAGE = '<html lang="en"><head><title>t</title></head><body><main><h1>t</h1></main></body></html>'

interface Foreign {
  origin: string
  hits: () => number
  close: () => void
}

async function listen(s: Server): Promise<string> {
  await new Promise<void>((resolve) => s.listen(0, '127.0.0.1', resolve))
  return `127.0.0.1:${String((s.address() as AddressInfo).port)}`
}

async function foreignHttp(): Promise<Foreign> {
  let n = 0
  const s = httpServer((_req, res) => {
    n++
    res.end(PAGE)
  })
  const host = await listen(s)
  return { origin: `http://${host}`, hits: () => n, close: () => s.close() }
}

async function foreignSocket(): Promise<Foreign> {
  let n = 0
  const s = netServer((sock) => {
    n++
    sock.destroy()
  })
  const host = await listen(s)
  return { origin: `ws://${host}`, hits: () => n, close: () => s.close() }
}

/** Navigate *page* to the foreign origin, then close it (an aborted navigation leaves an error page behind). */
async function visitForeign(page: Page, f: Foreign): Promise<void> {
  await page.goto(`${f.origin}/x`).catch(() => undefined)
  await page.close()
}

function expectAbortedAndClear(problems: string[], f: Foreign): void {
  expect(f.hits(), 'requests that reached the foreign server').toBe(0)
  expect(problems).toContainEqual(`request to a foreign origin, aborted: ${f.origin}/x`)
  problems.length = 0
}

test('a page request to a foreign origin is aborted and recorded', async ({ page, problems }) => {
  const f = await foreignHttp()
  try {
    // A page without the app's CSP (the test's own about:blank page): the harness's route guard aborts the request.
    await page.setContent(PAGE)
    expect(await page.evaluate(`fetch('${f.origin}/x').then(() => true, () => false)`)).toBe(false)
    expectAbortedAndClear(problems, f)
  } finally {
    f.close()
  }
})

test('under the app CSP a foreign request is refused before the guard, and still recorded', async ({
  page,
  problems,
}) => {
  // S0169: the app's connect-src makes the browser refuse the fetch itself, so the route guard never sees it; the
  // refusal is a console error (Chromium: "... violates the following Content Security Policy directive ...";
  // WebKit: "Refused to connect to ... connect-src ..."), which the harness records as a problem either way.
  const f = await foreignHttp()
  try {
    await page.goto('/')
    expect(await page.evaluate(`fetch('${f.origin}/x').then(() => true, () => false)`)).toBe(false)
    expect(f.hits(), 'requests that reached the foreign server').toBe(0)
    const refused = (p: string) =>
      p === `request to a foreign origin, aborted: ${f.origin}/x` ||
      (p.startsWith('console error: ') && p.includes(`${f.origin}/x`) && /Content Security Policy|connect-src/.test(p))
    await expect.poll(() => problems.some(refused)).toBe(true)
    problems.length = 0
  } finally {
    f.close()
  }
})

test('a request the guard is still forwarding when the test ends does not fail the test (S0273)', async ({ page }) => {
  // The app keeps reading /api after a test's last step, so the context can close under a forwarded request (CI:
  // "route.fetch: Test ended." in WebKit). Here the page keeps requests in flight to the end: on the harness before
  // S0273 about half the runs failed so, in Chromium and WebKit.
  await page.goto('/')
  const forwarded = page.waitForRequest((r) => new URL(r.url()).pathname === '/api/boot')
  await page.evaluate(() => {
    const { token } = (window as unknown as { __FT_SHELL__: { token: string } }).__FT_SHELL__
    const loop = async (): Promise<void> => {
      for (;;) await fetch('/api/boot', { headers: { 'X-FT-Token': token } }).catch(() => undefined)
    }
    for (let i = 0; i < 4; i++) void loop()
  })
  await forwarded
})

test('a second page, a popup and a test that uses only the context are guarded too', async ({
  page,
  context,
  problems,
}) => {
  const f = await foreignHttp()
  try {
    await visitForeign(await context.newPage(), f)
    expectAbortedAndClear(problems, f)
    await page.setContent(PAGE)
    const [popup] = await Promise.all([page.waitForEvent('popup'), page.evaluate("window.open('about:blank')")])
    await popup.evaluate("console.error('popup provoked')")
    await expect.poll(() => problems).toContainEqual('console error: popup provoked')
    problems.length = 0
    await popup.close()
  } finally {
    f.close()
  }
})

test('a context-only test is guarded', async ({ context, problems }) => {
  const f = await foreignHttp()
  try {
    await visitForeign(await context.newPage(), f)
    expectAbortedAndClear(problems, f)
    const p = await context.newPage()
    await p.setContent(PAGE)
    await p.evaluate("console.error('context only')")
    await expect.poll(() => problems).toContainEqual('console error: context only')
    problems.length = 0
  } finally {
    f.close()
  }
})

test('contexts and pages the test opens from the browser are guarded', async ({ browser, problems }) => {
  const f = await foreignHttp()
  try {
    const ctx = await browser.newContext()
    await visitForeign(await ctx.newPage(), f)
    expectAbortedAndClear(problems, f)
    await ctx.close()
    await visitForeign(await browser.newPage(), f)
    expectAbortedAndClear(problems, f)
  } finally {
    f.close()
  }
})

test('a WebSocket is refused and recorded', async ({ page, problems }) => {
  const f = await foreignSocket()
  try {
    await page.setContent(PAGE)
    await page.evaluate(
      `new Promise((r) => { const w = new WebSocket('${f.origin}/'); w.onerror = w.onclose = () => r(null) })`,
    )
    expect(f.hits(), 'TCP connections that reached the WebSocket server').toBe(0)
    expect(problems).toContainEqual(`WebSocket refused: ${f.origin}/`)
    problems.length = 0
  } finally {
    f.close()
  }
})

test('console errors and uncaught page errors are recorded', async ({ page, problems }) => {
  await page.goto('/')
  await page.evaluate("console.error('provoked')")
  // An inline script tag (`addScriptTag({ content })`) is refused by the app's CSP (S0169), and a timer runs inside
  // the harness's frozen clock, whose controller catches the throw and logs it as a console error. A MessageChannel
  // message is a real task the clock does not fake: set up through evaluate (outside the page's CSP), its handler
  // throws uncaught in the page.
  await page.evaluate(
    "{ const c = new MessageChannel(); c.port1.onmessage = () => { throw new Error('provoked uncaught') }; c.port2.postMessage(0) }",
  )
  await expect.poll(() => problems).toContainEqual('uncaught page error: provoked uncaught')
  expect(problems).toContainEqual('console error: provoked')
  problems.length = 0
})

test('an HTTP error response is recorded', async ({ page, problems }) => {
  await page.route('**/gone.js', (route) => route.fulfill({ status: 404, body: '' }))
  await page.goto('/')
  expect(await page.evaluate("fetch('/gone.js').then((r) => r.text().then(() => r.status))")).toBe(404)
  await expect.poll(() => problems).toContainEqual(`HTTP 404: ${runOrigin(PREVIEW_PORT)}/gone.js`)
  problems.length = 0
})

// S0279: a read the app ends because its page was left (Vue Query's signal, S0257) is not a failure; anything else is.
// Each case serves its own page and holds its read at the route, so no app read races it.
// the run's preview origin (S0305, BL-0481: its port is the run's own), read when a test runs
const start = () => `${runOrigin(PREVIEW_PORT)}/s0279/start`
const left = () => `${runOrigin(PREVIEW_PORT)}/s0279/left`

async function failedRead(
  page: Page,
  { method, leave, end }: { method: 'GET' | 'POST'; leave: boolean; end: 'cancel' | 'network' },
): Promise<string> {
  const target = '/api/s0279/read'
  let hold: (r: Route) => void = () => undefined
  const reached = new Promise<Route>((resolve) => {
    hold = resolve
  })
  await page.route(start(), (r) => r.fulfill({ body: PAGE, contentType: 'text/html' }))
  await page.route(`${runOrigin(PREVIEW_PORT)}${target}`, (r) => {
    hold(r)
  })
  await page.goto(start())
  await page.evaluate(
    ({ url, m }) => {
      const c = new AbortController()
      ;(window as unknown as { s0279: AbortController }).s0279 = c
      void fetch(url, { method: m, signal: c.signal }).catch(() => undefined)
    },
    { url: target, m: method },
  )
  const route = await reached
  const failed = page.waitForEvent('requestfailed', (r) => r.url().endsWith(target))
  // As the app does: the router changes the URL, then the left page's query ends its fetch, in one task.
  await page.evaluate(
    ({ go, cancel }) => {
      if (go) history.pushState(null, '', '/s0279/left')
      if (cancel) (window as unknown as { s0279: AbortController }).s0279.abort()
    },
    { go: leave, cancel: end === 'cancel' },
  )
  if (end === 'network') await route.abort('failed')
  return (await failed).failure()?.errorText ?? ''
}

function expectRecordedAndClear(problems: string[], at: string): void {
  expect(problems.filter((p) => p.startsWith('request failed: '))).toEqual([
    expect.stringMatching(
      new RegExp(
        `^request failed: ${runOrigin(PREVIEW_PORT)}/api/s0279/read .+ \\(page at start: ${start()}, at failure: ${at}\\)$`,
      ),
    ),
  ])
  problems.length = 0
}

// failedRead returns once the page saw the failure, so the harness's handler (the context's, called first) has run
test('S0279: a read the page ends because it was left is not recorded', async ({ page, problems }) => {
  // the browser's own cancel text is one the rule knows (Chromium's and WebKit's)
  expect(isCancel(await failedRead(page, { method: 'GET', leave: true, end: 'cancel' }))).toBe(true)
  expect(problems).toEqual([])
})

test('S0279: a read the page ends while it stays is recorded, with where it happened', async ({ page, problems }) => {
  await failedRead(page, { method: 'GET', leave: false, end: 'cancel' })
  expectRecordedAndClear(problems, start())
})

test('S0279: a POST the page ends because it was left is recorded', async ({ page, problems }) => {
  await failedRead(page, { method: 'POST', leave: true, end: 'cancel' })
  expectRecordedAndClear(problems, left())
})

test('S0279: a read the network fails after the page was left is recorded', async ({ page, problems, browserName }) => {
  await failedRead(page, { method: 'GET', leave: true, end: 'network' })
  // Chromium also logs the failed load as a console error (the console rule's record), a moment later
  if (browserName === 'chromium') {
    await expect.poll(() => problems).toContainEqual('console error: Failed to load resource: net::ERR_FAILED')
  }
  expectRecordedAndClear(problems, left())
})

test('axe fails on a page with a violation', async ({ page }) => {
  await page.goto('/')
  await page.evaluate("document.body.insertAdjacentHTML('beforeend', '<img id=provoked src=\"data:,\">')")
  await expect(checkA11y(page)).rejects.toThrow(/axe/)
  await page.evaluate("document.getElementById('provoked').remove()")
})

// S0271 (BL-0478): an answer that enables a button after `settled` returns starts its fade inside axe's run, and axe
// measured it half faded (the review's Save in full WebKit runs). Here the button is enabled the moment axe is put on
// the page, so its fade starts inside the first run: a CSS transition (its `transitionrun` is seen) or a script's
// animation (no event; it still runs after axe); resting, it passes. Must-not-pass: the base's `checkA11y`.
for (const fade of ['a CSS transition', 'a script animation'] as const)
  test(`axe measures again when a colour starts to change during its run: ${fade} (S0271)`, async ({ page }) => {
    await page.setContent(
      '<html lang="en"><head><title>t</title><style>button{background:#4338ca;color:#fff;border:0;' +
        'transition:opacity 400ms}button:disabled{opacity:.5}</style></head><body><main><h1>t</h1>' +
        '<button id="b" disabled>Save</button></main></body></html>',
    )
    await page.evaluate((script) => {
      let axe: unknown
      Object.defineProperty(window, 'axe', {
        configurable: true,
        get: () => axe,
        set: (v: unknown) => {
          axe = v
          const b = document.getElementById('b') as HTMLButtonElement
          if (!b.disabled) return
          if (script) {
            b.style.transition = 'none'
            b.animate([{ opacity: 0.5 }, { opacity: 1 }], 400)
          }
          b.disabled = false
        },
      })
    }, fade === 'a script animation')
    await checkA11y(page)
    // the fade did start inside axe's run: the button was enabled only by putting axe on the page
    await expect(page.locator('#b')).toBeEnabled()
  })

// A page that moves during every axe run is refused by the check; it never passes on an unmeasured colour.
test('axe fails on a page that keeps moving through its runs (S0271)', async ({ page }) => {
  await page.setContent(
    '<html lang="en"><head><title>t</title><style>button{background:#4338ca;color:#fff;border:0;' +
      'transition:opacity 400ms}button.dim{opacity:.5}</style></head><body><main><h1>t</h1>' +
      '<button id="b" class="dim">Save</button></main></body></html>',
  )
  await page.evaluate(() => {
    let axe: unknown
    Object.defineProperty(window, 'axe', {
      configurable: true,
      get: () => axe,
      set: (v: unknown) => {
        axe = v
        document.getElementById('b')?.classList.toggle('dim')
      },
    })
  })
  await expect(checkA11y(page)).rejects.toThrow(/started to move during each of 5 axe runs/)
  await page.evaluate(() => {
    Object.defineProperty(window, 'axe', { configurable: true, writable: true, value: undefined })
  })
})

// S0271 fix round 1 (verifier F1, F2): fades whose timing the tests set, not the machine. A held fade keeps the button
// at half its opacity (`steps(1, end)` over 60 s, or keyframes that hold 0.5), so axe measures 2.5:1 whenever it runs
// during it; the test then ends it at a chosen point. `dim` is the button's class or its `disabled` state.
const HELD = 'opacity 60s steps(1,end)'
async function heldFadePage(page: Page, dim: 'class' | 'disabled'): Promise<void> {
  const rule = dim === 'class' ? 'button.dim{opacity:.5}' : 'button:disabled{opacity:.5}'
  const attr = dim === 'class' ? 'class="dim"' : 'disabled'
  await page.setContent(
    '<html lang="en"><head><title>t</title><style>button{background:#4338ca;color:#fff;border:0;' +
      `transition:${HELD}}${rule}</style></head><body><main><h1>t</h1>` +
      `<button id="b" ${attr}>Save</button></main></body></html>`,
  )
}

/** Hooks axe's measurement on the page (`axe.runPartial`, which `@axe-core/playwright` calls in each frame; wrapped
 * when it is read, since axe defines it only after it is put on the page). `start`: what putting axe on the page does
 * to the disabled Save, once: nothing, or enable it with a held fade (a CSS transition, a script's `Element.animate`,
 * or an animation built with `new Animation()`, which fires no event and is not `Element.animate`). `end`: when every
 * finite animation ends: inside the run, once axe has measured and two frames have passed (any start event is sent),
 * or only once the check has looked at the page after the run (its first `getAnimations` after axe measured). */
async function hookAxe(
  page: Page,
  start: 'nothing' | 'a CSS transition' | 'Element.animate' | 'new Animation()',
  end: 'after measuring' | 'after the check looked',
): Promise<void> {
  await page.evaluate(
    ([start, end]) => {
      interface Axe {
        runPartial: (...args: unknown[]) => Promise<unknown>
      }
      const b = document.getElementById('b') as HTMLButtonElement
      const endAll = () => {
        for (const a of document.getAnimations()) if (a.effect?.getTiming().iterations !== Infinity) a.finish()
      }
      let measured = false
      const own = document.getAnimations.bind(document)
      document.getAnimations = () => {
        const all = own()
        if (measured && end === 'after the check looked') {
          measured = false
          for (const a of all) a.finish()
        }
        return all
      }
      let axe: Axe | undefined
      let hooked: Axe | undefined
      Object.defineProperty(window, 'axe', {
        configurable: true,
        get: () => {
          if (axe !== undefined && axe !== hooked && typeof axe.runPartial === 'function') {
            hooked = axe
            const measure = axe.runPartial.bind(axe)
            axe.runPartial = async (...args: unknown[]) => {
              const partial = await measure(...args)
              measured = true
              if (end === 'after measuring') {
                await new Promise<void>((resolve) => {
                  requestAnimationFrame(() => {
                    requestAnimationFrame(() => {
                      resolve()
                    })
                  })
                })
                endAll()
              }
              return partial
            }
          }
          return axe
        },
        set: (v: Axe) => {
          axe = v
          if (start === 'nothing' || !b.disabled) return
          if (start !== 'a CSS transition') b.style.transition = 'none'
          const held = [{ opacity: 0.5 }, { opacity: 0.5 }]
          if (start === 'Element.animate') b.animate(held, 60_000)
          if (start === 'new Animation()') new Animation(new KeyframeEffect(b, held, 60_000), document.timeline).play()
          b.disabled = false
        },
      })
    },
    [start, end] as const,
  )
}

// F2: a fade that starts inside axe's run and ends inside it too, after axe measured it: nothing still runs when the
// run is checked, so only its start tells (a CSS transition's `transitionrun`; a script's `Element.animate`, which
// fires no event). Must-not-pass: a check that looks only at what still runs.
for (const fade of ['a CSS transition', 'Element.animate'] as const)
  test(`axe measures again when a fade starts and ends inside its run: ${fade} (S0271 F2)`, async ({ page }) => {
    await heldFadePage(page, 'disabled')
    await hookAxe(page, fade, 'after measuring')
    await checkA11y(page)
    await expect(page.locator('#b')).toBeEnabled()
  })

// F2: a script builds an animation with `new Animation()` (no event, no `Element.animate`) inside axe's run, and it
// still runs when the run is checked: only "still runs" tells. Must-not-pass: a check that counts only starts.
test('axe measures again when an animation built with new Animation() still runs after its run (S0271 F2)', async ({
  page,
}) => {
  await heldFadePage(page, 'disabled')
  await hookAxe(page, 'new Animation()', 'after the check looked')
  await checkA11y(page)
  await expect(page.locator('#b')).toBeEnabled()
})

// F1: an answer lands after `settled` last looked and starts a fade, and its `transitionrun` goes out before the watch
// listens (a frame passes between the two); the fade then ends during the measurement. Nothing starts during the watch
// and nothing runs at its end, so only what already ran at its start tells. Must-not-pass: the watch of 130000b4.
test('the watch counts a fade that began before it and ends while it lasts (S0271 F1)', async ({ page }) => {
  await heldFadePage(page, 'class')
  await settled(page)
  await page.evaluate(async () => {
    const b = document.getElementById('b') as HTMLButtonElement
    b.classList.remove('dim')
    getComputedStyle(b).getPropertyValue('opacity') // brings style up to date: the fade starts now
    await new Promise<void>((resolve) => {
      requestAnimationFrame(() => {
        requestAnimationFrame(() => {
          resolve()
        })
      })
    })
  })
  await watchMotion(page)
  // the measurement, during which the fade ends
  await page.evaluate(() => {
    for (const a of document.getAnimations()) a.finish()
  })
  expect(await movedSince(page)).toBe(true)
})

// F1 through `checkA11y`: the answer lands on `settled`'s last look (its `getAnimations`), the page lets no
// `transitionrun` reach the document (as when it went out before the watch listened), and the fade ends inside axe's
// run, after axe measured the half-faded Save. Must-not-pass: the `checkA11y` of 130000b4 (contrast 2.5).
test('axe measures again when a fade began after settled returned, its start unseen (S0271 F1)', async ({ page }) => {
  await heldFadePage(page, 'class')
  await page.evaluate(() => {
    const b = document.getElementById('b') as HTMLButtonElement
    window.addEventListener(
      'transitionrun',
      (e) => {
        e.stopPropagation()
      },
      true,
    )
    const own = document.getAnimations.bind(document)
    let answered = false
    document.getAnimations = () => {
      const all = own()
      if (!answered && all.length === 0) {
        answered = true
        b.classList.remove('dim')
      }
      return all
    }
  })
  await hookAxe(page, 'nothing', 'after measuring')
  await checkA11y(page)
  await expect(page.locator('#b')).not.toHaveClass(/dim/)
})

test('an LLM call with no scripted reply is recorded; a scripted one is answered', async ({ llm, run }) => {
  const ask = (content: string) =>
    fetch(`${run.llm}/chat/completions`, {
      method: 'POST',
      body: JSON.stringify({ model: 'stub-model', messages: [{ role: 'user', content }] }),
    })
  expect((await ask('unscripted')).status).toBe(500)
  expect((await llm.calls()).unscripted).toHaveLength(1)
  await llm.script([{ match: 'categorize', reply: 'Expenses:Food' }]) // a new script starts a clean record
  const reply = (await (await ask('categorize Corner Bakery')).json()) as {
    choices: { message: { content: string } }[]
  }
  expect(reply.choices[0]?.message.content).toBe('Expenses:Food')
  expect((await llm.calls()).unscripted).toEqual([])
})

test('the request fixture refuses foreign origins', async ({ request, run }) => {
  const f = await foreignHttp()
  try {
    await expect(request.get(`${f.origin}/x`)).rejects.toThrow(/not ours/)
    await expect(request.get('http://example.com/')).rejects.toThrow(/not ours/)
    expect(f.hits()).toBe(0)
    expect((await request.get(`${run.backend}/health`)).status()).toBe(200)
  } finally {
    f.close()
  }
})

test('a problem left at the end of a test fails it', ({}, testInfo) => {
  const frontend = path.resolve(import.meta.dirname, '..')
  const nested = spawnSync(
    path.join(frontend, 'node_modules/.bin/playwright'),
    ['test', '--config', 'e2e/harness/selftest/playwright.config.ts'],
    { cwd: frontend, encoding: 'utf8', env: { ...process.env, FT_SELFTEST_OUT: testInfo.outputPath('nested') } },
  )
  expect(nested.status, nested.stdout).toBe(1)
  for (const marker of [
    'provoked leak',
    'LLM calls with no scripted reply',
    'axe on',
    `request failed: ${runOrigin(PREVIEW_PORT)}/fail.js`,
    '4 failed',
  ]) {
    expect(nested.stdout, nested.stdout).toContain(marker)
  }
})

test("the page's own /api is the run's sidecar (S0175)", async ({ page, request, run }) => {
  await page.goto('/')
  const fromPage = await page.evaluate(async () => {
    // S0194: the sidecar answers only with the shell token, which the page's host set (as the window's does)
    const { token } = (window as unknown as { __FT_SHELL__: { token: string } }).__FT_SHELL__
    const r = await fetch('/api/boot', { headers: { 'X-FT-Token': token } })
    return (await r.json()) as { data: unknown }
  })
  const direct = (await (await request.get(`${run.backend}/api/boot`)).json()) as { data: unknown }
  expect(fromPage.data).toEqual(direct.data)
  // Only /api is forwarded: another path of the preview origin is the preview server's own.
  const other = await page.evaluate(async () => (await fetch('/health')).headers.get('content-type') ?? '')
  expect(other).toContain('text/html')
})

/**
 * A sidecar that resets a connection as soon as request number `resetAt` arrives on it: 2 is the moment of BL-2548
 * (the sidecar closes an idle connection just as it is used again) without waiting for it, 1 a sidecar that drops a
 * connection in the middle of a request. Asked to close, it says so in its answer, as uvicorn does, but leaves the
 * closing to the client. It gives the requests each connection got, and how many connections are still open.
 */
async function resettingSidecar(resetAt: number) {
  const requests: string[][] = []
  let open = 0
  const s = netServer((sock) => {
    const mine: string[] = []
    requests.push(mine)
    open++
    sock.on('error', () => undefined) // the reset itself
    sock.on('close', () => open--)
    sock.on('data', (chunk) => {
      const head = chunk.toString()
      const method = /^(GET|POST) /.exec(head)?.[1]
      if (method === undefined) return // the rest of a body
      mine.push(method)
      if (mine.length === resetAt) sock.resetAndDestroy()
      else {
        const close = /^connection: close\r$/im.test(head) ? 'connection: close\r\n' : ''
        sock.write(`HTTP/1.1 200 OK\r\n${close}content-length: 2\r\n\r\n{}`)
      }
    })
  })
  const host = await listen(s)
  const rule = {
    ours: [],
    forward: { preview: runOrigin(PREVIEW_PORT), backend: `http://${host}` },
    problems: [],
    ending: { ended: false },
  }
  return { rule, requests, open: () => open, close: () => s.close() }
}

/** One request of the page to its own /api: the answer's text. */
function askApi(page: Page, method: 'GET' | 'POST'): Promise<string> {
  return page.evaluate(
    async (m) => (await fetch('/api/x', { method: m, ...(m === 'POST' ? { body: '{}' } : {}) })).text(),
    method,
  )
}

test('[BL-2548] each forwarded request has a connection of its own, closed after its answer', async ({ page }) => {
  const sidecar = await resettingSidecar(2)
  try {
    await page.goto('/')
    await page.route('**/api/x', (route) => guardRoute(route, sidecar.rule))
    for (const method of ['GET', 'POST', 'GET'] as const) expect(await askApi(page, method)).toBe('{}')
    expect(sidecar.requests).toEqual([['GET'], ['POST'], ['GET']])
    await expect.poll(sidecar.open, 'connections kept open').toBe(0)
  } finally {
    sidecar.close()
  }
})

test('[BL-2548] a sidecar that resets a connection during a request still fails the test, and is asked once', async ({
  page,
}) => {
  // must not pass: a retry, which would hide a sidecar that drops connections and could do a POST twice
  const sidecar = await resettingSidecar(1)
  try {
    await page.goto('/')
    const thrown: string[] = []
    await page.route('**/api/x', async (route) => {
      // what the guard throws here fails the test when it is the harness's own handler (Playwright reports it)
      await guardRoute(route, sidecar.rule).catch((err: unknown) => thrown.push(String(err)))
      await route.fulfill({ body: 'no answer' }) // the page goes on without a problem of its own
    })
    for (const method of ['GET', 'POST'] as const) expect(await askApi(page, method)).toBe('no answer')
    expect(thrown).toEqual([expect.stringContaining('ECONNRESET'), expect.stringContaining('ECONNRESET')])
    expect(sidecar.requests).toEqual([['GET'], ['POST']])
  } finally {
    sidecar.close()
  }
})

test("[BL-2548] the request fixture's requests to the sidecar each have a connection of their own", async ({
  request,
  run,
}) => {
  // the sidecar answers `connection: close` only to a request that asked for it
  expect((await request.get(`${run.backend}/health`)).headers()['connection']).toBe('close')
  const asked = await request.get(`${run.backend}/health`, { headers: { connection: 'keep-alive' } })
  expect(asked.headers()['connection']).toBe('close')
})

test("S0194: the app's own API requests carry the run's shell token", async ({ page, run }) => {
  const boot = page.waitForRequest((r) => new URL(r.url()).pathname === '/api/boot')
  await page.goto('/')
  expect((await boot).headers()['x-ft-token']).toBe(run.token)
})
