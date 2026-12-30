// The shell over a fake sidecar for the switch, blocked and quit screens' tests (S0195): the real API layer and Vue
// Query, a fake `fetch` that answers each route from a list of the backend's own answers (the last repeats), and
// helpers to press keys and read focus.
import { flushPromises, mount } from '@vue/test-utils'
import { onTestFinished } from 'vitest'
import { createMemoryHistory } from 'vue-router'

import App from '../../../../src/App.vue'
import type { BootData, QuitData, SwitchData, WorkspacesData } from '../../../../src/api/schemas'
import { installShellApp } from '../../../../src/app/install'
import { readyAnswer } from '../../fixtures/boot'
import { OPEN_READ_OPS, OPEN_READS, type OpenRead } from '../../fixtures/openReads'
import { quitAnswers as Q, switchAnswers as S } from '../../fixtures/switch'
import { workspacesAnswers as W } from '../../fixtures/workspaces'

export type Body =
  | BootData
  | SwitchData
  | QuitData
  | WorkspacesData
  | { ledger_version: string }
  | (typeof OPEN_READS)[OpenRead] // the shell's reads at every open (S1068), as a workspace with nothing to show
  | ((typeof OPEN_READS)['changes.list'] & { ledger_version: string })
  | { total: number; errors: object[] } // the load errors (S0207): their text fields are branded in the types
  | { status: number; error: object }

interface Sent {
  method: string
  path: string
  body: unknown
}

/** An answer the test releases later (a request in flight): `release(body)` answers it. Like a real `fetch`, it is
 * dropped with an `AbortError` if the request's signal aborts first. */
export interface Held {
  readonly held: Promise<Body>
  release(body: Body): void
}

export function held(): Held {
  let release: (body: Body) => void = () => undefined
  const promise = new Promise<Body>((resolve) => {
    release = resolve
  })
  return {
    held: promise,
    release: (body) => {
      release(body)
    },
  }
}

/** A route's answer: a body, one held until the test releases it, or a network failure (an `Error`). */
type Answer = Body | Held | Error

const isHeld = (a: Answer): a is Held => !(a instanceof Error) && 'held' in a

/** A fake sidecar: each route answers from its list (the last repeats); every request is recorded. A route with no
 * answer is a network failure; a shell mounted over this server fails its test on one (S1068: the shell swallows some
 * failed reads, such as the sidebar's draft dot, so a missing fake answer would otherwise pass unseen), unless the test
 * names it in `unanswered` (a page it opens only to check where it lands, whose reads it does not look at). */
export function fakeServer(routes: Record<string, Answer[]>, unanswered: readonly string[] = []) {
  const sent: Sent[] = []
  const unknown: string[] = []
  /** Every request's whole URL, its query included (S0207). */
  const urls: string[] = []
  const counts = new Map<string, number>()
  const fetch: typeof globalThis.fetch = async (input, init) => {
    const request = input instanceof Request ? input : new Request(String(input), init)
    const path = new URL(request.url).pathname
    const route = `${request.method} ${path}`
    const text = request.method === 'POST' ? await request.text() : ''
    urls.push(request.url)
    sent.push({
      method: request.method,
      path,
      body: text === '' ? undefined : (JSON.parse(text) as unknown),
    })
    const answers = routes[route]
    if (answers === undefined) {
      if (!unanswered.includes(route)) unknown.push(route)
      return Promise.reject(new Error(`unexpected ${route}`))
    }
    const n = counts.get(route) ?? 0
    counts.set(route, n + 1)
    const next = answers[Math.min(n, answers.length - 1)]
    if (next instanceof Error) return Promise.reject(next)
    const signal = init?.signal ?? request.signal
    const answer =
      next !== undefined && isHeld(next)
        ? await new Promise<Body>((resolve, reject) => {
            signal.addEventListener('abort', () => {
              reject(new DOMException('aborted', 'AbortError'))
            })
            void next.held.then(resolve)
          })
        : next
    // A workspace route answers as the open workspace named in its path, with its ledger version (S0206).
    const ws = /^\/api\/w\/([^/]+)\//.exec(path)?.[1] ?? null
    const version = ws !== null && answer !== undefined && 'ledger_version' in answer ? answer.ledger_version : null
    const meta = { request_id: 'r', workspace_id: ws, ledger_version: version, config_version: null }
    if (answer !== undefined && 'error' in answer && 'status' in answer)
      return new Response(JSON.stringify({ error: answer.error }), { status: answer.status })
    return new Response(JSON.stringify({ data: answer, meta }), { status: 200 })
  }
  const posts = () => sent.filter((s) => s.method === 'POST')
  const gets = (path: string) => sent.filter((s) => s.method === 'GET' && s.path === path).length
  return { fetch, sent, urls, posts, gets, unknown }
}

/** The shell's reads at every open of workspace `ws` (S1068: one list with the e2e specs'), each answered as a
 * workspace with nothing to show; the Activity list at the ledger version `1/sha256:<v×64>` (the fake's meta reads it
 * from the body, S0206). */
const openReads = (ws: string, v: string): Record<string, Answer[]> =>
  Object.fromEntries(
    OPEN_READ_OPS.map((op): [string, Answer[]] => [
      `GET /api/w/${ws}/ops/${op}`,
      [op === 'changes.list' ? { ...OPEN_READS[op], ledger_version: `1/sha256:${v.repeat(64)}` } : OPEN_READS[op]],
    ]),
  )

export function routes(over: Record<string, Answer[]>): Record<string, Answer[]> {
  return {
    'GET /api/boot': [readyAnswer],
    'GET /api/switch': [S.IDLE],
    'GET /api/app/quiesce': [Q.IDLE],
    'GET /api/workspaces': [W.FOUR],
    // the focus check of the fixtures' workspaces (S0206): their ledger never changes here
    'GET /api/w/aaaaaaaaaaaaaaaa/ops/workspace.version': [{ ledger_version: `1/sha256:${'a'.repeat(64)}` }],
    'GET /api/w/bbbbbbbbbbbbbbbb/ops/workspace.version': [{ ledger_version: `1/sha256:${'b'.repeat(64)}` }],
    // the shell's reads at every open (S0207, S0257, S1066; S1068: one list)
    ...openReads('aaaaaaaaaaaaaaaa', 'a'),
    ...openReads('bbbbbbbbbbbbbbbb', 'b'),
    ...over,
  }
}

/** Fails when the shell asked `server` a route it has no answer for, outside the test's `unanswered` (S1068). */
export function assertAnswered(server: { unknown: readonly string[] }): void {
  if (server.unknown.length > 0)
    throw new Error(`routes the fake server does not answer: ${[...new Set(server.unknown)].join(', ')}`)
}

const mounted: { unmount(): void }[] = []

export function unmountAll(): void {
  for (const w of mounted.splice(0)) w.unmount()
  document.body.innerHTML = ''
}

export async function mountShell(server: ReturnType<typeof fakeServer>, path = '/assistant') {
  const wrapper = mount(App, {
    attachTo: document.body,
    global: {
      plugins: [
        {
          install: (app) => {
            installShellApp(app, {
              api: { baseUrl: 'http://127.0.0.1:1', token: null, fetch: server.fetch },
              history: createMemoryHistory(),
              apple: true,
            })
          },
        },
      ],
    },
  })
  mounted.push(wrapper)
  // after the test's own afterEach (S1068): every route the shell asked has a fake answer
  onTestFinished(() => {
    assertAnswered(server)
  })
  // by default a page that reads nothing yet (S0329: Accounts, the page these tests opened, now reads the ledger)
  await wrapper.vm.$router.push(path)
  await settle()
  return wrapper
}

export async function settle(): Promise<void> {
  for (let i = 0; i < 5; i += 1) await flushPromises()
}

export function key(k: string, extra: KeyboardEventInit = {}): void {
  ;(document.activeElement ?? document.body).dispatchEvent(
    new KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true, ...extra }),
  )
}

export const focused = () => document.activeElement
export const mainText = () => document.querySelector('main')?.textContent ?? ''
export const button = (name: string) =>
  [...document.querySelectorAll('button')].find((b) => b.textContent.trim() === name) ?? null

export const CHANGED = {
  status: 409,
  error: {
    code: 'CONFIRMATION_CHANGED',
    class: 'conflict',
    message: 'What you confirmed has changed since you looked at it, so Finzytrack did not do it.',
    data_safe: true,
    next_step: 'Look at the screen again, then choose again.',
    issues: [],
    retryable: false,
    retry_after_ms: null,
    details: null,
    correlation_id: 'c1',
    outcome: null, // S1052: the server's outcome for the code
  },
}
