// The focus check's client (BL-0323's obligation from S0205; ADR-0037; the owner's "F2: on focus and ⌘R
// (Recommended)", 2026-12-01; engine-jobs §2, §4): when the window gains focus, and before ⌘R's re-read, the app asks
// `GET /api/w/{ws}/version` whether the ledger on disk changed. One check per open at a time: a second trigger joins
// the running one (one request), and nothing aborts it (the server runs an abandoned check to its end, and a cancel
// on every refocus would restart a long load). Its answer goes to the version tracker, so a changed ledger is read
// again and an unchanged one reads nothing. While it waits, `checking` is true (the pages' E3 "Updating…", S0203).
// Until S0207 decides how a failed check shows (P5): a check that fails on focus shows nothing new; one that fails on
// ⌘R goes to the error path, as any failed request does today. A check of an earlier open is dropped.
import { describe, expect, it } from 'vitest'

import { createApi } from '../../../src/api/client'
import { AppError } from '../../../src/api/errors'
import { createVersionTracker } from '../../../src/api/versions'
import { createErrorSink } from '../../../src/app/errors'
import { createFocusCheck } from '../../../src/app/focusCheck'

const A = 'aaaaaaaaaaaaaaaa'
const B = 'bbbbbbbbbbbbbbbb'
const ver = (n: number) => `${String(n)}/sha256:${'f'.repeat(64)}`

interface Pending {
  ws: string
  signal: AbortSignal | null
  answer(n: number): void
  refuse(status: number, code: string, klass: string): void
}

function setup() {
  const pending: Pending[] = []
  const fetch = ((input: Request) => {
    const ws = /\/api\/w\/([^/]+)\/version$/.exec(new URL(input.url).pathname)?.[1]
    if (ws === undefined) return Promise.reject(new Error(`unexpected ${input.url}`))
    return new Promise<Response>((resolve, reject) => {
      input.signal.addEventListener('abort', () => {
        reject(new DOMException('aborted', 'AbortError'))
      })
      pending.push({
        ws,
        signal: input.signal,
        answer: (n) => {
          const meta = { request_id: 'r', workspace_id: ws, ledger_version: ver(n), config_version: null }
          resolve(new Response(JSON.stringify({ data: { ledger_version: ver(n) }, meta }), { status: 200 }))
        },
        refuse: (status, code, klass) => {
          const error = {
            code,
            class: klass,
            message: `words of ${code}`,
            data_safe: true,
            next_step: 'next',
            issues: [],
            retryable: klass === 'unavailable',
            retry_after_ms: null,
            details: null,
            correlation_id: 'c',
          }
          resolve(new Response(JSON.stringify({ error }), { status }))
        },
      })
    })
  }) as unknown as typeof globalThis.fetch
  const invalidated: string[] = []
  const versions = createVersionTracker((ws) => {
    invalidated.push(ws)
  })
  const api = createApi({ baseUrl: 'http://127.0.0.1:9', token: null, fetch, versions })
  const errors = createErrorSink()
  const check = createFocusCheck({ api, versions, errors })
  check.setOpen(A)
  invalidated.length = 0 // the open's own invalidation
  errors.setOpenWorkspace(A)
  return { check, pending, invalidated, errors, versions }
}

const settle = async () => {
  for (let i = 0; i < 10; i += 1) await new Promise((r) => setTimeout(r, 0))
}

describe('[BL-0323] [CAP-DATA-EXTERNAL-EDIT] the focus check', () => {
  it('asks the open workspace, and is `checking` until the answer', async () => {
    const s = setup()
    const done = s.check.run('focus')
    await settle()
    expect(s.pending.map((p) => p.ws)).toEqual([A])
    expect(s.check.checking.value).toBe(true)
    s.pending[0]?.answer(4)
    await done
    expect(s.check.checking.value).toBe(false)
  })

  // must-not-pass: two triggers make two requests, or a refocus aborts the running check
  it('joins a running check: a second focus and a ⌘R send no second request and abort nothing', async () => {
    const s = setup()
    const first = s.check.run('focus')
    await settle()
    const second = s.check.run('focus')
    const third = s.check.run('refresh')
    await settle()
    expect(s.pending).toHaveLength(1)
    expect(s.pending[0]?.signal?.aborted).toBe(false)
    s.pending[0]?.answer(4)
    await Promise.all([first, second, third])
    expect(s.check.checking.value).toBe(false)
  })

  it('a newer version from the check reads the workspace again; the same one reads nothing', async () => {
    const s = setup()
    let done = s.check.run('focus')
    await settle()
    s.pending[0]?.answer(4)
    await done
    done = s.check.run('focus')
    await settle()
    s.pending[1]?.answer(4)
    await done
    expect(s.invalidated).toEqual([])
    done = s.check.run('focus')
    await settle()
    s.pending[2]?.answer(5)
    await done
    expect(s.invalidated).toEqual([A])
  })

  it('a finished check is not joined: the next trigger asks again', async () => {
    const s = setup()
    const done = s.check.run('focus')
    await settle()
    s.pending[0]?.answer(1)
    await done
    void s.check.run('focus')
    await settle()
    expect(s.pending).toHaveLength(2)
  })

  it('asks nothing while no workspace is open', async () => {
    const s = setup()
    s.check.setOpen(null)
    await s.check.run('refresh')
    expect(s.pending).toEqual([])
    expect(s.check.checking.value).toBe(false)
  })

  // must-not-pass: a check of the open switched away keeps `checking` on, is joined by the new open, or moves it
  it('a switch drops the running check: not checking, not joined, its answer ignored', async () => {
    const s = setup()
    const old = s.check.run('focus')
    await settle()
    s.check.setOpen(null)
    expect(s.check.checking.value).toBe(false)
    s.check.setOpen(B)
    const fresh = s.check.run('focus')
    await settle()
    expect(s.pending.map((p) => p.ws)).toEqual([A, B])
    expect(s.pending[0]?.signal?.aborted).toBe(false) // never aborted: the server ends it
    s.pending[0]?.answer(99)
    await old
    expect(s.check.checking.value).toBe(true) // B's check still runs
    s.pending[1]?.answer(1)
    await fresh
    expect(s.invalidated).toEqual([B]) // B's open only: A's late answer moved nothing
  })

  // the interim rule until S0207 (P5): nothing new on focus; the error path on ⌘R
  it('a check that fails on focus shows nothing; on ⌘R it goes to the error path', async () => {
    const s = setup()
    let done = s.check.run('focus')
    await settle()
    s.pending[0]?.refuse(409, 'MIRROR_NOT_UPDATED', 'conflict')
    await done
    expect(s.errors.notices.value).toEqual([])
    done = s.check.run('refresh')
    await settle()
    s.pending[1]?.refuse(409, 'MIRROR_NOT_UPDATED', 'conflict')
    await done
    expect(s.errors.notices.value.map((n) => n.error.code)).toEqual(['MIRROR_NOT_UPDATED'])
  })

  it('a focus check joined by ⌘R shows its failure once, as ⌘R asked', async () => {
    const s = setup()
    const a = s.check.run('focus')
    const b = s.check.run('refresh')
    const c = s.check.run('refresh')
    await settle()
    s.pending[0]?.refuse(503, 'ENGINE_QUEUE_FULL', 'unavailable')
    await Promise.all([a, b, c])
    expect(s.errors.notices.value).toHaveLength(1)
    expect(s.errors.notices.value[0]?.error).toBeInstanceOf(AppError)
  })

  it('a failure of a check of an earlier open is never shown', async () => {
    const s = setup()
    const done = s.check.run('refresh')
    await settle()
    s.check.setOpen(B)
    s.errors.setOpenWorkspace(B)
    s.pending[0]?.refuse(409, 'MIRROR_NOT_UPDATED', 'conflict')
    await done
    expect(s.errors.notices.value).toEqual([])
  })

  // must-not-pass (mutant `dropped-failure-shown`): the sink alone cannot tell A's two opens apart
  it('a failure of a check of an earlier open of the same workspace (A→B→A) is never shown', async () => {
    const s = setup()
    const done = s.check.run('refresh')
    await settle()
    s.check.setOpen(null)
    s.check.setOpen(A) // the sink still says A is open
    s.pending[0]?.refuse(409, 'MIRROR_NOT_UPDATED', 'conflict')
    await done
    expect(s.errors.notices.value).toEqual([])
  })
})
