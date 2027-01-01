// The acceptance-suite harness fixtures (S0030; review:27 §1(d); PROCESS.md §4 UI testing; INV-24, BL-0024).
//
// Each Playwright worker starts its own run (scripts/acceptance/launcher.py): a fresh temp root, a fresh demo
// workspace, the main sidecar on an OS-assigned loopback port with its folders inside that root and its clock frozen,
// and an OpenAI-compatible LLM stub. The zone is the project's `timezoneId` (west of UTC by default). In every test,
// through the automatic `guard` fixture, on the test's browser context and on every context it opens with
// `browser.newContext()` or `browser.newPage()` (all their pages and popups):
//   - the clock is frozen at the run's instant (Playwright clock), except in the perf project (`realClock`, S0242);
//   - a request to any origin other than the preview server and the run's sidecar is aborted and fails the test, and
//     every WebSocket is refused (the app uses none);
//   - console errors, uncaught page errors, failed requests and HTTP error responses fail the test;
//   - a request to the preview server's own `/api/...` goes to the run's sidecar (S0175), so the page reads the
//     run's backend from its own origin, with the page's own headers and the sidecar's `Host`, each request on a
//     connection of its own (S1536, routeGuard.ts);
//   - a route step that fails once the end-of-test checks are done (the contexts close under a request the app is still
//     making) is let go; before that it fails the test (S0273, routeGuard.ts). A foreign request is always refused,
//     but one that arrives after the last check is recorded where no one reads it, so it no longer fails the test
//     (as before S0273);
//   - every page gets the run's shell token as the desktop window does, `window.__FT_SHELL__ = {token}` before its
//     scripts run (S0194, BL-0115), and so sends it on its API requests (src/api/client.ts);
//   - axe runs on every page still open at the end (call `checkA11y(page)` for pages a flow passes through);
//   - an LLM call with no scripted reply fails the test.
// The `request` fixture follows the same origin rule, and adds the run's token to its requests to the run's sidecar,
// each on a connection of its own. Not covered: `page.request`, `context.request` and raw `fetch` in test code
// (BL-0071). Specs import `test` and `expect` from here, never from '@playwright/test' (lint).
import { spawn, type ChildProcessWithoutNullStreams } from 'node:child_process'
import path from 'node:path'
import { createInterface } from 'node:readline'

import AxeBuilder from '@axe-core/playwright'
import { test as base, expect, type Browser, type BrowserContext, type Page, type Request } from '@playwright/test'

import { movedSince, settled, watchMotion } from '../keys'
import { checkRealClock, parseReady, requestAllowed, type Run } from './policy'
import { failureProblem } from './requestFailures'
import { endTest, guardRoute, OWN_CONNECTION, type Ending } from './routeGuard'

export { expect }

const REPO = path.resolve(import.meta.dirname, '../../..')
const PYTHON = path.join(REPO, 'backend/.venv/bin/python')
const LAUNCHER = path.join(REPO, 'scripts/acceptance/launcher.py')
const READY_TIMEOUT_MS = 60_000
const REQUEST_METHODS = new Set(['delete', 'fetch', 'get', 'head', 'patch', 'post', 'put'])
const EMPTY_PAGE = '<html><head></head><body></body></html>'

interface Launched {
  run: Run
  child: ChildProcessWithoutNullStreams
}

function launch(tz: string, plantUnfinishedSave: boolean, secondWorkspace: boolean): Promise<Launched> {
  const extra = [
    ...(plantUnfinishedSave ? ['--plant-unfinished-save'] : []),
    ...(secondWorkspace ? ['--second-workspace'] : []),
  ]
  const child = spawn(PYTHON, [LAUNCHER, '--tz', tz, ...extra], { cwd: REPO, stdio: 'pipe' })
  let stderr = ''
  child.stderr.on('data', (chunk: Buffer) => (stderr += chunk.toString()))
  return new Promise((resolve, reject) => {
    const lines = createInterface({ input: child.stdout })
    // On a timeout or a bad ready line the launcher is stopped through its stdin and, failing that, by our own
    // handle, so a failed start leaves no run behind (S0030 verifier F7).
    const fail = (err: Error) => {
      child.stdin.end()
      child.kill()
      reject(err)
    }
    const timer = setTimeout(() => {
      fail(new Error(`harness: no ready line within ${String(READY_TIMEOUT_MS)} ms\n${stderr}`))
    }, READY_TIMEOUT_MS)
    lines.once('line', (line) => {
      clearTimeout(timer)
      try {
        resolve({ run: parseReady(line), child })
      } catch (err) {
        fail(err instanceof Error ? err : new Error(String(err)))
      }
    })
    child.once('exit', (code) => {
      clearTimeout(timer)
      reject(new Error(`harness: the launcher exited (${String(code)}) before it was ready\n${stderr}`))
    })
  })
}

/** Stop the run: closing the launcher's stdin makes it stop its own children and remove its root. */
async function finish({ child }: Launched): Promise<void> {
  if (child.exitCode !== null) return
  const exited = new Promise<void>((resolve) => {
    child.once('exit', () => {
      resolve()
    })
  })
  child.stdin.end()
  const timeout = new Promise<'timeout'>((resolve) => {
    setTimeout(() => {
      resolve('timeout')
    }, 30_000)
  })
  if ((await Promise.race([exited, timeout])) === 'timeout') {
    child.kill() // our own child, by its handle; it did not stop in time
    await exited
  }
}

interface LlmRule {
  match: string
  reply?: string
  tool_calls?: unknown[]
}

/** The harness's options a config may set (`use`). */
export interface HarnessOptions {
  /** S0242: keep the browser's own clock (the perf project only). */
  realClock: boolean
}

export interface Llm {
  /** Replace the stub's script; every call must match a rule (the first `match` found in the last user message). */
  script(rules: LlmRule[]): Promise<void>
  calls(): Promise<{ calls: unknown[]; unscripted: unknown[] }>
}

/** The demo workspace of this run. `key` is the registry key once workspaces exist (BL-0071). */
export interface Demo {
  key: string
  path: string
}

/** axe on the current page: no violations (INV-18). It measures the colours the page settles on: a button that was
 * just enabled fades in from `disabled:opacity-50` (`transition-all`), and axe caught one mid-fade at the guard's
 * end-of-test check in WebKit (S0247: #9e98e4 is the primary at about 0.52 opacity, not the settled 0.5 of a disabled
 * button, which axe skips). `settled` sees only what already moves: an answer that lands after it, while axe is put on
 * the page or runs, enables a button whose fade then starts inside axe's run (S0271, BL-0478: the review's Save after
 * its preview's answer, in full WebKit runs). So a watch (`watchMotion`) spans each axe run, and a run is not judged
 * when a transition or finite animation ran as the watch started (one that began after `settled` returned), started
 * during the run (its `transitionrun` or `animationstart`, or a script's `Element.animate`), or still runs after it:
 * the page settles and axe runs again, at most `AXE_RUNS` times (a count, not a time budget); a page still moving
 * after the last run fails the check. Not caught: an animation a script builds with `new Animation()` and plays during
 * the run, and that ends before the run's end is checked. */
export async function checkA11y(page: Page): Promise<void> {
  for (let run = 1; ; run++) {
    await settled(page)
    await watchMotion(page)
    const results = await new AxeBuilder({ page }).analyze()
    if (!(await movedSince(page))) {
      expect(results.violations, `axe on ${page.url()}`).toEqual([])
      return
    }
    if (run === AXE_RUNS) {
      throw new Error(`axe on ${page.url()}: something started to move during each of ${String(AXE_RUNS)} axe runs`)
    }
  }
}

/** How many axe runs `checkA11y` makes on a page that moves during them before it fails. */
const AXE_RUNS = 5

/** The URL of the page a request belongs to, or undefined when it has none (a service worker) or it is closed. */
function pageUrl(req: Request): string | undefined {
  try {
    const page = req.frame().page()
    return page.isClosed() ? undefined : page.url()
  } catch {
    return undefined
  }
}

async function arm(
  context: BrowserContext,
  ours: string[],
  run: Run,
  problems: string[],
  forward: { preview: string; backend: string },
  realClock: boolean,
  ending: Ending,
): Promise<void> {
  // S0242 (BL-0413): only the perf project (playwright.perf.config.ts) keeps the browser's own clock: Playwright's clock
  // replaces `performance`, `requestAnimationFrame` and the timers with its own, so a frame or a time measured under it
  // is not the browser's. Every other project freezes it (tests/unit/app/perfBuild.test.ts holds that).
  if (!realClock) await context.clock.setFixedTime(new Date(run.frozenAt))
  // S0194: what the desktop window's initialization script does (BL-0095)
  await context.addInitScript((token: string) => {
    Object.defineProperty(window, '__FT_SHELL__', { value: Object.freeze({ token }) })
  }, run.token)
  // S0273: routeGuard.ts (forwarding /api, refusing and recording foreign origins, letting a step go once the test ended)
  await context.route('**/*', (route) => guardRoute(route, { ours, forward, problems, ending }))
  await context.routeWebSocket(
    () => true,
    async (ws) => {
      // The same rule as for requests; a ws: URL never matches an http origin, so every WebSocket is refused.
      if (requestAllowed(ws.url(), ours)) {
        ws.connectToServer()
      } else {
        problems.push(`WebSocket refused: ${ws.url()}`)
        await ws.close()
      }
    },
  )
  context.on('console', (msg) => {
    if (msg.type() === 'error') problems.push(`console error: ${msg.text()}`)
  })
  context.on('weberror', (err) => problems.push(`uncaught page error: ${err.error().message}`))
  // S0279: a read the app ended because its page was left is not a failure (requestFailures.ts); the page's URL at
  // each request's start is kept for that, and every record names it
  const startedOn = new WeakMap<Request, string>()
  context.on('request', (req) => {
    const at = pageUrl(req)
    if (at !== undefined) startedOn.set(req, at)
  })
  context.on('requestfailed', (req) => {
    const problem = failureProblem(
      {
        url: req.url(),
        method: req.method(),
        errorText: req.failure()?.errorText ?? '',
        pageAtStart: startedOn.get(req),
        pageAtFailure: pageUrl(req),
      },
      ours,
    )
    if (problem !== null) problems.push(problem)
  })
  context.on('response', (res) => {
    if (res.status() >= 400) problems.push(`HTTP ${String(res.status())}: ${res.url()}`)
  })
}

async function llmCalls(run: Run): Promise<{ calls: unknown[]; unscripted: unknown[] }> {
  return (await (await fetch(`${run.llm.replace(/\/v1$/, '/__harness')}/calls`)).json()) as {
    calls: unknown[]
    unscripted: unknown[]
  }
}

async function setScript(run: Run, rules: LlmRule[]): Promise<void> {
  const r = await fetch(`${run.llm.replace(/\/v1$/, '/__harness')}/script`, {
    method: 'PUT',
    body: JSON.stringify({ rules }),
  })
  expect(r.status, 'LLM stub script').toBe(200)
}

type NewContext = Browser['newContext']

export const test = base.extend<
  { demo: Demo; llm: Llm; problems: string[]; guard: undefined },
  {
    run: Run
    launched: Launched
    plantUnfinishedSave: boolean
    secondWorkspace: boolean
    realClock: boolean
    ownRun: boolean
  }
>({
  // S0184: a run whose demo holds an interrupted save the boot's recover-all undoes (scripts/acceptance/launcher.py)
  plantUnfinishedSave: [false, { scope: 'worker', option: true }],
  // S0196: a run whose registry holds a second workspace, `<root>/second` (a copy of the demo), for a real switch
  secondWorkspace: [false, { scope: 'worker', option: true }],
  // S0242: the browser's own clock, for the perf project only (see `arm`)
  realClock: [false, { scope: 'worker', option: true }],
  // S1023: a spec that saves changes to the demo (its ledger and its activity trail) sets this, so it runs in a worker
  // of its own and no other spec's run sees them (Playwright gives each set of worker options its own workers); the
  // run itself is like any other, so nothing reads it
  ownRun: [false, { scope: 'worker', option: true }],
  launched: [
    async ({ plantUnfinishedSave, secondWorkspace }, use, workerInfo) => {
      const tz = workerInfo.project.use.timezoneId ?? 'America/Los_Angeles'
      const launched = await launch(tz, plantUnfinishedSave, secondWorkspace)
      try {
        await use(launched)
      } finally {
        await finish(launched)
      }
    },
    { scope: 'worker' },
  ],
  run: [async ({ launched }, use) => use(launched.run), { scope: 'worker' }],
  demo: async ({ run }, use) => use({ key: 'demo', path: run.workspace }),
  llm: async ({ run }, use) => use({ script: (rules) => setScript(run, rules), calls: () => llmCalls(run) }),
  problems: async ({}, use) => use([]),
  guard: [
    async ({ context, browser, run, baseURL, problems, realClock }, use, testInfo) => {
      checkRealClock(testInfo.project.name, realClock)
      const ours = [baseURL ?? '', run.backend].filter(Boolean)
      const forward = { preview: baseURL ?? '', backend: run.backend }
      const ending: Ending = { ended: false }
      const armed = [context]
      await arm(context, ours, run, problems, forward, realClock, ending)
      // A context the test opens itself is armed too; `browser.newPage()` opens its context through this method.
      const original: NewContext = browser.newContext.bind(browser)
      const guarded: NewContext = async (options) => {
        const c = await original(options)
        await arm(c, ours, run, problems, forward, realClock, ending)
        armed.push(c)
        return c
      }
      browser.newContext = guarded
      await setScript(run, [])
      try {
        await use(undefined)
      } finally {
        browser.newContext = original
      }
      // S0273: the checks, then the end is marked (routeGuard.ts endTest); the contexts close next, under any request
      // still in the route guard
      await endTest(ending, async () => {
        for (const page of armed.flatMap((c) => c.pages())) {
          if (!page.isClosed() && (page.url() !== 'about:blank' || (await page.content()) !== EMPTY_PAGE)) {
            await checkA11y(page)
          }
        }
        expect((await llmCalls(run)).unscripted, 'LLM calls with no scripted reply').toEqual([])
        expect(problems, 'console errors, page errors, failed or foreign requests').toEqual([])
      })
    },
    { auto: true },
  ],
  request: async ({ request, baseURL, run }, use) => {
    const ours = [baseURL ?? '', run.backend].filter(Boolean)
    const guarded = new Proxy(request, {
      get(target, prop, receiver): unknown {
        const value: unknown = Reflect.get(target, prop, receiver)
        if (typeof value !== 'function' || !REQUEST_METHODS.has(String(prop))) return value
        const method = value as (...args: unknown[]) => Promise<unknown>
        return async (target_: string | { url(): string }, ...rest: unknown[]) => {
          const url = typeof target_ === 'string' ? new URL(target_, baseURL).href : target_.url()
          if (!requestAllowed(url, ours)) {
            throw new Error(`harness: ${url} is not ours; tests reach only the preview server and the run's sidecar`)
          }
          if (new URL(url).origin === new URL(run.backend).origin) {
            // S0194: the sidecar answers only with the run's token, as the window sends it
            const [options, ...more] = rest as [{ headers?: Record<string, string> } | undefined, ...unknown[]]
            const withToken = {
              ...options,
              headers: { ...options?.headers, 'X-FT-Token': run.token, ...OWN_CONNECTION },
            }
            return method.apply(target, [target_, withToken, ...more])
          }
          return method.apply(target, [target_, ...rest])
        }
      },
    })
    await use(guarded)
  },
})
