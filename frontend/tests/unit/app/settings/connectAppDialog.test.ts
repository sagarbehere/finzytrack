// [CAP-MCP-KEYS] The "Connect an AI app" dialog's close paths (S0323 round 1, verifier V-1 and V-2, red team RT-2; from
// the verifier's repro). Spec: `design/specs/verticals/S-K-ai-app-keys.md` §3 ("The window keeps it only in the
// dialog's memory and clears it on close"); DialogShell's contract (ADR-0035, L9-03): every close request takes one
// path, ignored while busy, asking "Discard unsaved changes?" while dirty. Each refusal sits beside the path that must
// close.
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { defineComponent, h, ref } from 'vue'

import { installApi } from '../../../../src/api/client'
import { createErrorSink, installErrors } from '../../../../src/app/errors'
import { createAppQueryClient, DESKTOP_CACHE_BOUNDS, installQueryClient } from '../../../../src/app/queryClient'
import ConnectAppDialog from '../../../../src/app/settings/ConnectAppDialog.vue'
import { installClipboard } from '../../../../src/components/app/clipboard'
import ConfirmHost from '../../../../src/components/app/ConfirmHost.vue'

const KEY = 'ftk_AAAAAAAAAAA_' + 'S'.repeat(43)
const ANSWER = {
  data: {
    entry: {
      id: 'AAAAAAAAAAA',
      name: 'Tallyfox',
      may: 'read',
      per_hour: 60,
      created_at: 't',
      last_used_on: null,
      last_seen_as: null,
      revoked_at: null,
      blocked: false,
    },
    key: KEY,
    desktop_config: '{"env": {"FINZYTRACK_KEY": "' + KEY + '"}}',
  },
}

const mounted: VueWrapper[] = []
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
  document.body.innerHTML = ''
})

async function rig(post: () => Promise<unknown>, copy: (t: string) => Promise<boolean> = () => Promise.resolve(true)) {
  const open = ref(true)
  const posts: unknown[] = []
  const api = {
    post: (...a: unknown[]) => {
      posts.push(a)
      return post()
    },
  }
  const w = mount(
    defineComponent({
      setup: () => () => [
        h(ConnectAppDialog, { open: open.value, 'onUpdate:open': (v: boolean) => (open.value = v) }),
        h(ConfirmHost),
      ],
    }),
    {
      attachTo: document.body,
      global: {
        plugins: [
          {
            install: (app) => {
              installApi(app, api as never)
              installErrors(app, { present: () => undefined } as never)
              // the app's one QueryClient: the create's one refresh (`afterWrite`, S1057) reads it
              installQueryClient(app, createAppQueryClient(DESKTOP_CACHE_BOUNDS, createErrorSink()))
              // the app's one clipboard route, faked (BL-1048, S1041 verifier V2)
              installClipboard(app, copy)
            },
          },
        ],
      },
    },
  )
  mounted.push(w)
  await flushPromises()
  return { open, posts }
}

const input = () => document.querySelector<HTMLInputElement>('input')
const button = (label: string) =>
  [...document.querySelectorAll<HTMLButtonElement>('button')].find((b) => b.textContent.trim() === label)

async function type(name: string): Promise<void> {
  const el = input()
  if (el === null) throw new Error('no name field')
  el.value = name
  el.dispatchEvent(new Event('input', { bubbles: true }))
  await flushPromises()
}

async function fillAndCreate(): Promise<void> {
  await type('Tallyfox')
  button('Create key')?.click()
  await flushPromises()
}

async function press(key: string): Promise<void> {
  document.activeElement?.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true }))
  await flushPromises()
}

describe('[CAP-MCP-KEYS] Done and Esc drop the key (V-1, RT-2)', () => {
  it('after Done the dialog holds no key, even opened again without the opener resetting it', async () => {
    const { open } = await rig(() => Promise.resolve(ANSWER))
    await fillAndCreate()
    expect(document.body.textContent).toContain(KEY)
    button('Done')?.click()
    await flushPromises()
    expect(open.value).toBe(false)
    open.value = true // the parent opens it again without AppKeysSection's reset()
    await flushPromises()
    expect(document.body.textContent).not.toContain(KEY)
    expect(input()?.value).toBe('')
  })

  it('after Esc likewise', async () => {
    const { open } = await rig(() => Promise.resolve(ANSWER))
    await fillAndCreate()
    expect(document.body.textContent).toContain(KEY)
    await press('Escape')
    expect(open.value).toBe(false)
    open.value = true
    await flushPromises()
    expect(document.body.textContent).not.toContain(KEY)
  })
})

describe('[CAP-MCP-KEYS] Cancel takes the shell path (V-2)', () => {
  it('Cancel on a filled form asks "Discard unsaved changes?" and keeps the dialog', async () => {
    const { open } = await rig(() => new Promise(() => undefined))
    await type('Tallyfox')
    button('Cancel')?.click()
    await flushPromises()
    expect(document.querySelector('[role="alertdialog"]')).not.toBeNull()
    expect(open.value).toBe(true)
    expect(input()?.value).toBe('Tallyfox')
  })

  it('Discard then closes, and the dialog opens again empty (V2-5)', async () => {
    const { open } = await rig(() => new Promise(() => undefined))
    await type('Tallyfox')
    button('Cancel')?.click()
    await flushPromises()
    expect(document.querySelector('[role="alertdialog"]')).not.toBeNull()
    button('Discard')?.click()
    await flushPromises()
    expect(document.querySelector('[role="alertdialog"]')).toBeNull()
    expect(open.value).toBe(false)
    open.value = true // without the opener's reset()
    await flushPromises()
    expect(input()?.value).toBe('')
  })

  it('a create that failed leaves the dialog closable, with what was typed (V2-5)', async () => {
    const { open, posts } = await rig(() => Promise.reject(new Error('not saved')))
    await fillAndCreate()
    expect(posts.length).toBe(1)
    expect(input()?.value).toBe('Tallyfox')
    expect(button('Cancel')?.disabled).toBe(false)
    await press('Escape')
    expect(document.querySelector('[role="alertdialog"]')).not.toBeNull()
    expect(open.value).toBe(true)
    button('Discard')?.click()
    await flushPromises()
    expect(open.value).toBe(false)
  })

  it('Cancel on an empty form closes at once', async () => {
    const { open } = await rig(() => new Promise(() => undefined))
    button('Cancel')?.click()
    await flushPromises()
    expect(document.querySelector('[role="alertdialog"]')).toBeNull()
    expect(open.value).toBe(false)
  })

  it('while the create is in flight, Cancel and Esc close nothing, and the key the server made is shown', async () => {
    let resolve: (v: unknown) => void = () => undefined
    const { open, posts } = await rig(
      () =>
        new Promise((r) => {
          resolve = r
        }),
    )
    await fillAndCreate()
    expect(posts.length).toBe(1)
    expect(button('Cancel')?.disabled).toBe(true)
    button('Cancel')?.click()
    await flushPromises()
    await press('Escape')
    expect(open.value).toBe(true)
    resolve(ANSWER)
    await flushPromises()
    expect(open.value).toBe(true)
    expect(document.body.textContent).toContain(KEY)
  })
})

describe('[CAP-MCP-KEYS] Create calls the window-only operation (S1038, BL-1036)', () => {
  it('posts agents.keys.create once, with a new request id per press', async () => {
    const { posts } = await rig(() => Promise.resolve(ANSWER))
    await fillAndCreate()
    expect(posts.length).toBe(1)
    const [path, params, body] = posts[0] as [string, unknown, Record<string, unknown>]
    expect(path).toBe('/api/ops/agents.keys.create')
    expect(params).toEqual({})
    expect(body).toMatchObject({ name: 'Tallyfox', may: 'read' })
    expect(body['request_id']).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/)
  })
})

describe('[BL-1048] Copy key and Copy config go through the app’s one clipboard', () => {
  it('a copy the system allows says "Copied."; the port got exactly the key, then the config', async () => {
    const copied: string[] = []
    await rig(
      () => Promise.resolve(ANSWER),
      (t) => {
        copied.push(t)
        return Promise.resolve(true)
      },
    )
    await fillAndCreate()
    button('Copy key')?.click()
    await flushPromises()
    expect(document.querySelector('[role="status"]')?.textContent).toBe('Copied.')
    button('Copy config')?.click()
    await flushPromises()
    expect(copied).toEqual([KEY, ANSWER.data.desktop_config])
  })

  it('must not pass: a refused copy claims nothing and says how to copy by hand', async () => {
    await rig(
      () => Promise.resolve(ANSWER),
      () => Promise.resolve(false),
    )
    await fillAndCreate()
    button('Copy key')?.click()
    await flushPromises()
    expect(document.querySelector('[role="status"]')?.textContent).toBe(
      'Finzytrack could not copy it. Select the text above and copy it.',
    )
  })
})
