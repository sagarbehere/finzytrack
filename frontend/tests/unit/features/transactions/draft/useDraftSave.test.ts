// [CAP-TXN-SAVE] [INV-22] S1066 fix round 1 (A-transactions TS18; the verifier's R4, R6, R7, the red team's RT-g, RT-h):
// the page's save over the kept store, with `useProposal` stood in for. The settle outlives the page (V1, RT-C): a
// page left during a save and opened again asks the server about the locked steps; Discard… says "Your ledger has not
// been changed." only of a draft no plan was made of (V5, RT-F); a refusal of the window's own is said in its words and
// never reaches the error path as "quit and open again" (V2); a held discard is a message, never a rejection.
import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, shallowRef, type ShallowRef } from 'vue'

import { AppError } from '../../../../../src/api/errors'

interface Flow {
  source: { propose(): Promise<unknown> }
  state: ShallowRef<{ tag: string }>
  calling: ShallowRef<boolean>
  held: ShallowRef<boolean>
}
const H = vi.hoisted(() => ({
  calls: [] as { op: string; body: unknown }[],
  rev: 1,
  flows: [] as unknown[],
  settle: [] as (string | { last_save: string })[],
  discardCode: null as string | null,
  /** S1078: the discard's answer waits for this, when set. */
  discardGate: null as Promise<void> | null,
  noDraft: false,
  damaged: false,
  asked: [] as { body?: string }[],
  /** S1078: the last question's focus return. */
  returnFocus: null as (() => HTMLElement | null) | null,
  toasts: [] as string[],
  /** S1074 fix round 5: the propose's answer (a refusal), or none (it never answers). */
  propose: null as AppError | null,
}))

function refusal(code: string): AppError {
  return new AppError({
    code: code as never,
    errorClass: 'conflict',
    message: code,
    dataSafe: true,
    nextStep: '',
    issues: [],
    retryable: false,
    retryAfterMs: null,
    details: null,
    correlationId: null,
    status: 409,
    outcome: null,
  })
}
const STEP = {
  id: '00000000-0000-4000-8000-000000000001.0',
  label: 'Narration · 1 txn',
  reached_off_screen: false,
  scope: { kind: 'targets', targets: [{ id: 'a', content_hash: 'h', key_digest: 'k' }] },
  action: { kind: 'set', field: 'narration', value: 'x' },
}

vi.mock('../../../../../src/api/client', () => ({
  useApi: () => ({
    get: (path: string) => {
      H.calls.push({ op: 'get', body: path })
      if (H.noDraft || H.damaged)
        return Promise.resolve({ data: { draft: null, damaged: H.damaged ? ['d-damaged'] : [] } })
      return Promise.resolve({
        data: {
          draft: { draft_id: 'd1', revision: H.rev, steps: { items: [STEP], next_cursor: null, total: 1 } },
          damaged: [],
        },
      })
    },
    post: (path: string, _p: unknown, body: unknown) => {
      const op = path.split('/').pop() ?? ''
      H.calls.push({ op, body })
      if (op.endsWith('settle')) {
        const a = H.settle.shift() ?? { last_save: 'none' }
        if (typeof a === 'string') return Promise.reject(refusal(a))
        return Promise.resolve({ data: { last_save: a.last_save, revision: a.last_save === 'saved' ? null : H.rev } })
      }
      if (op.endsWith('discard') && H.discardGate !== null) {
        const gate = H.discardGate
        return gate.then(() => ({ data: { last_save: 'none' } }))
      }
      if (op.endsWith('discard'))
        return H.discardCode === null
          ? Promise.resolve({ data: { last_save: 'unknown' } })
          : Promise.reject(refusal(H.discardCode))
      if (op.endsWith('propose_changes'))
        return H.propose === null ? new Promise(() => undefined) : Promise.reject(H.propose)
      return Promise.reject(new Error(`unexpected ${op}`))
    },
  }),
}))
vi.mock('../../../../../src/components/app/pageKeys', () => ({ usePageKeys: () => undefined }))
vi.mock('../../../../../src/components/app/table/tablePort', () => ({ useTablePort: () => ({ apple: true }) }))
vi.mock('../../../../../src/components/app/timeZone', () => ({ useTimeZone: () => () => 'UTC' }))
vi.mock('../../../../../src/components/app/useToasts', () => ({
  TOAST_DURATION_MS: 5000,
  showToast: (t: { title: string }) => H.toasts.push(t.title),
}))
vi.mock('../../../../../src/components/app/useConfirm', () => ({
  useConfirm: () => (o: { body?: string }, ask?: { returnFocus?: () => HTMLElement | null }) => {
    H.asked.push(o)
    H.returnFocus = ask?.returnFocus ?? null
    return Promise.resolve(true)
  },
}))
vi.mock('vue-router', () => ({ useRouter: () => ({ push: () => undefined }) }))
vi.mock('../../../../../src/features/changes', async () => {
  const vue = await import('vue')
  return {
    useProposal: (_ws: string, source: unknown) => {
      const calling = vue.shallowRef(false)
      const f = {
        source,
        state: vue.shallowRef({ tag: 'idle' }),
        held: vue.shallowRef(false),
        calling,
        save: () => undefined,
        review: () => undefined,
        discard: () => undefined,
      }
      H.flows.push(f)
      return { ...f, calling: vue.computed(() => calling.value) }
    },
  }
})

type Save = Awaited<
  ReturnType<typeof import('../../../../../src/features/transactions/draft/useDraftSave').useDraftSave>
>
async function page(
  ws: string,
  extra: Partial<
    Parameters<typeof import('../../../../../src/features/transactions/draft/useDraftSave').useDraftSave>[1]
  > = {},
) {
  const { useDraftSave } = await import('../../../../../src/features/transactions/draft/useDraftSave')
  const out: { ds: Save | null } = { ds: null }
  const P = defineComponent({
    setup() {
      out.ds = useDraftSave(ws, { root: shallowRef(null), ...extra })
      return () => h('div')
    },
  })
  const w = mount(P)
  await flushPromises()
  return { w, ds: () => out.ds as Save, flow: () => H.flows.at(-1) as Flow, P }
}
const settles = () => H.calls.filter((c) => c.op.endsWith('settle')).length

beforeEach(() => {
  H.settle = []
  H.discardCode = null
  H.discardGate = null
  H.noDraft = false
  H.damaged = false
  H.toasts = []
  H.propose = null
})

describe('[CAP-TXN-SAVE] the settle outlives the page (round 1, V1, RT-C)', () => {
  it('a page left while its save ran, opened again: the locked steps are asked about at once', async () => {
    const a = await page('ws-remount')
    expect(a.ds().state.value.sent.size).toBe(0) // read back and settled: unlocked
    a.flow().state.value = { tag: 'proposing' } // the flow's own state while its propose runs
    a.flow().calling.value = true
    void a
      .flow()
      .source.propose()
      .catch(() => undefined)
    await flushPromises()
    expect(a.ds().state.value.sent.size).toBe(1)
    a.w.unmount()
    const before = settles()
    H.settle = [{ last_save: 'saved' }]
    const b = await page('ws-remount')
    expect(settles() - before).toBe(1)
    expect(b.ds().state.value.sent.size).toBe(0)
    expect(b.ds().state.value.draft.steps).toEqual([]) // saved: the steps left, never "nothing is saved yet"
  })
})

describe('[CAP-TXN-SAVE] Discard… words per state (round 1, V5, RT-F)', () => {
  it('this run cannot tell: the question never says the ledger was not changed', async () => {
    H.settle = ['DRAFT_UNSETTLED']
    const a = await page('ws-unsettled')
    expect(a.ds().state.value.phase).toBe('unsettled')
    await a.ds().discard()
    expect(H.asked.at(-1)?.body).not.toContain('Your ledger has not been changed')
    expect(H.asked.at(-1)?.body).toContain('cannot tell')
  })

  it('a draft no plan was made of: "Your ledger has not been changed."', async () => {
    const a = await page('ws-open')
    await a.ds().discard()
    expect(H.asked.at(-1)?.body).toContain('Your ledger has not been changed.')
  })

  it('a discard refused while a save runs is a message, never an unhandled rejection', async () => {
    H.discardCode = 'DRAFT_HELD'
    const a = await page('ws-held-discard')
    await expect(a.ds().discard()).resolves.toBeUndefined()
    expect(H.toasts).toContain('A save is running. Wait for it to finish.')
  })
})

describe('[CAP-TXN-SAVE] [INV-22] S1078 (BL-1199; EP-33): one request at a time while a discard waits', () => {
  it('must not pass: Save, Review… or Discard… can act while the discard waits (each disabled with its reason)', async () => {
    const { DISCARDING } = await import('../../../../../src/features/transactions/draft/keptStore')
    let open = (): void => undefined
    H.discardGate = new Promise<void>((r) => {
      open = r
    })
    const a = await page('ws-discarding')
    const asked = H.asked.length
    const sent = H.calls.filter((c) => c.op.endsWith('discard')).length
    const done = a.ds().discard()
    await flushPromises()
    expect(a.ds().saveDisabled.value).toBe(DISCARDING)
    expect(a.ds().reviewDisabled.value).toBe(DISCARDING)
    expect(a.ds().discardDisabled.value).toBe(DISCARDING)
    expect(a.ds().bar.value?.saveDisabled).toBe(DISCARDING)
    await a.ds().discard() // a second press asks nothing and sends nothing
    expect(H.asked.length).toBe(asked + 1)
    expect(H.calls.filter((c) => c.op.endsWith('discard')).length).toBe(sent + 1)
    open()
    await done
    await flushPromises()
    expect(a.ds().bar.value).toBeNull()
    expect(a.ds().discardDisabled.value).toBeNull()
  })
})

describe('[CAP-TXN-SAVE] [INV-33] S1078 (BL-1202): the focus when the bar goes', () => {
  function home() {
    const cell = document.createElement('td')
    const moved: string[] = []
    return {
      cell,
      moved,
      home: {
        cell: () => cell,
        focus: () => {
          moved.push('home')
          return Promise.resolve()
        },
      },
    }
  }

  it('must not pass: the bar gone from under the focus moves a focus something else took meanwhile', async () => {
    const h1 = home()
    const a = await page('ws-focus-taken', { home: h1.home })
    const input = document.createElement('input')
    document.body.append(input)
    input.focus() // e.g. a dialog the same change opened
    await a.ds().focusLost()
    expect(h1.moved).toEqual([])
    input.remove()
    ;(document.activeElement as HTMLElement | null)?.blur()
    await a.ds().focusLost() // the focus on nothing: to the grid's active cell
    expect(h1.moved).toEqual(['home'])
  })

  it('must not pass: "Discard the draft?" closing after the draft ended returns the focus to a button gone', async () => {
    const h1 = home()
    let open = (): void => undefined
    H.discardGate = new Promise<void>((r) => {
      open = r
    })
    const a = await page('ws-discard-return', { home: h1.home })
    const done = a.ds().discard()
    await flushPromises()
    expect(H.returnFocus?.()).toBeNull() // the bar is still there: back to Discard… as usual
    open()
    await done
    await flushPromises()
    expect(a.ds().bar.value).toBeNull()
    expect(H.returnFocus?.()).toBe(h1.cell) // the bar gone first: the grid's active cell
  })
})

describe('[CAP-TXN-SAVE] [INV-22] S1078 fix round 2 (RT2-2, RT2-1; the owner’s "1: Drop and say so")', () => {
  it('must not pass (RT2-2): "Your ledger has not been changed." asked of a draft holding a change with no answer', async () => {
    const { addNew } = await import('../../../../../src/features/transactions/draft/draft')
    H.noDraft = true
    const a = await page('ws-unconfirmed')
    // a new step whose stage gets no answer (the mock answers no stage): it may be on the server, unconfirmed
    a.ds().make((d, id) =>
      addNew(d, {
        id,
        label: 'New',
        action: {
          kind: 'add',
          transaction: {
            date: '2026-12-01',
            flag: '*',
            narration: 'New',
            postings: [{ account: 'Expenses:Food', units: '5.00', commodity: 'EUR' }, { account: 'Assets:Bank' }],
          },
        },
      }),
    )
    await flushPromises()
    expect(a.ds().state.value.unconfirmed).toBe(1)
    await a.ds().discard()
    expect(H.asked.at(-1)?.body).not.toContain('Your ledger has not been changed')
    expect(H.asked.at(-1)?.body).toContain('Some of these changes may already be saved: check Activity.')
  })

  it('must not pass (RT2-1; the owner’s "2"): the dead stop without its words and a Reload in the bar, or with every act still open', async () => {
    const { endedWords } = await import('../../../../../src/features/transactions/draft/keptStore')
    H.settle = ['DRAFT_UNKNOWN']
    const a = await page('ws-ended') // read back with a sent step: the settle says the draft ended elsewhere
    const words = endedWords('elsewhere', 0)
    expect(a.ds().state.value.phase).toBe('ended')
    expect(a.ds().bar.value?.status).toBe(words)
    expect(a.ds().saveDisabled.value).toBe(words)
    expect(a.ds().reviewDisabled.value).toBe(words)
    expect(a.ds().discardDisabled.value).toBe(words)
    const before = H.toasts.length
    const reads = H.calls.filter((c) => c.op === 'get').length
    const reload = a.ds().bar.value?.action
    expect(reload?.label).toBe('Reload')
    reload?.run()
    await flushPromises()
    expect(H.calls.filter((c) => c.op === 'get').length).toBe(reads + 1) // read afresh, as opening the page
    expect(a.ds().state.value.phase).toBe('ready')
    expect(H.toasts.slice(before)).toEqual([]) // said in the bar only (Q1: never twice)
  })
})

describe('[CAP-TXN-SAVE] a refusal of the window’s own (round 1, V2)', () => {
  it('a propose of an empty draft says its own words and reaches the error path as a cancelled request', async () => {
    H.noDraft = true
    const a = await page('ws-empty')
    const err = await a
      .flow()
      .source.propose()
      .then(
        () => null,
        (e: unknown) => e,
      )
    expect(err).toBeInstanceOf(AppError)
    expect((err as AppError).code).toBe('CLIENT_ABORTED')
    expect(H.toasts).toContain('The draft has no changes to save.')
  })

  it('⌘S with nothing to save says so and saves nothing', async () => {
    H.noDraft = true
    const a = await page('ws-empty-2')
    a.ds().save()
    expect(H.toasts).toContain('Nothing to save.')
  })
})

describe('[CAP-TXN-SAVE] a draft that cannot be read (round 2, V2-3)', () => {
  it('must not pass: a settle refused DRAFT_UNREADABLE leaves a Discard… that never discards', async () => {
    H.settle = ['DRAFT_UNREADABLE']
    const a = await page('ws-unreadable-settle')
    expect(a.ds().state.value.phase).toBe('unreadable')
    expect(a.ds().bar.value?.status).toContain('Discard it to start again')
    H.asked.length = 0
    const before = H.calls.filter((c) => c.op.endsWith('discard')).length
    await a.ds().discard()
    expect(H.asked).toHaveLength(1) // the question, its words never "Your ledger has not been changed."
    expect(H.asked[0]?.body).not.toContain('Your ledger has not been changed')
    expect(H.calls.filter((c) => c.op.endsWith('discard')).length).toBe(before + 1)
    expect(a.ds().state.value.phase).toBe('ready')
    expect(a.ds().state.value.draft.steps).toEqual([])
    expect(a.ds().bar.value).toBeNull()
  })

  it('a kept draft that cannot be read on open: the bar shows, and its Discard… discards it', async () => {
    H.damaged = true
    const a = await page('ws-unreadable-open')
    expect(a.ds().state.value.phase).toBe('unreadable')
    expect(a.ds().bar.value?.summary).toBe('cannot be read')
    H.asked.length = 0
    H.damaged = false
    H.noDraft = true
    await a.ds().discard()
    expect(H.asked).toHaveLength(1)
    expect(H.calls.at(-1)?.body).toMatchObject({ draft_id: 'd-damaged' })
    expect(a.ds().bar.value).toBeNull()
  })
})

describe('[CAP-TXN-SAVE] [INV-33] a refused save\'s "Show it" (S1074 fix round 5, the owner\'s "2")', () => {
  const TARGET = { id: 'a', content_hash: 'h' }
  const notRead = (issues: { path: string; message: string }[] = []) =>
    new AppError({
      code: 'TRANSACTION_NOT_READ',
      errorClass: 'invalid',
      message: 'Beancount would not read this transaction as the change asked for.',
      dataSafe: true,
      nextStep: '',
      issues,
      retryable: false,
      retryAfterMs: null,
      details: { target: TARGET, date: '2026-03-31', payee: 'Riverside Books', narration: 'Household items' },
      correlationId: null,
      status: 422,
      outcome: null,
    })
  /** The grid's answer to a press (true: shown; false: not held; null: an editor is open, nothing moved), and
   * (fix round 6) why it does not hold the row now, as the page derives it (null: it holds it). */
  async function refused(ws: string, shown: boolean | null, hidden: () => string | null = () => 'Not held.') {
    const asked: unknown[] = []
    const a = await page(ws, {
      reveal: {
        show: (t) => {
          asked.push(t)
          return Promise.resolve(shown)
        },
        hidden,
      },
    })
    H.propose = notRead()
    await a
      .flow()
      .source.propose()
      .catch(() => undefined)
    await flushPromises()
    return { a, asked }
  }

  it('must not pass (S1079): the reason the server states is not the bar’s words, exactly as sent', async () => {
    const a = await page('ws-stated', { reveal: { show: () => Promise.resolve(true), hidden: () => null } })
    H.propose = notRead([{ path: '', message: 'A total price or cost cannot be spread over zero units.' }])
    await a
      .flow()
      .source.propose()
      .catch(() => undefined)
    await flushPromises()
    expect(a.ds().bar.value?.status).toBe(
      'Not saved. 2026-03-31 Riverside Books: A total price or cost cannot be spread over zero units. Change it and save again.',
    )
  })

  it('must not pass: the refusal moves to the row on its own; "Show it" asks for the exact reference only when pressed', async () => {
    const { a, asked } = await refused('ws-show', true)
    expect(a.ds().bar.value?.status).toContain('Not saved. 2026-03-31 Riverside Books:')
    expect(asked).toEqual([])
    const action = a.ds().bar.value?.action
    expect(action?.label).toBe('Show it')
    action?.run()
    await flushPromises()
    expect(asked).toEqual([TARGET])
    expect(H.toasts).toEqual([])
  })

  it('must not pass: "Show it" on a row the grid does not hold says nothing, or says it over the bar', async () => {
    const WHY = 'That transaction is not in the rows shown. Clear the search or filters to see it.'
    const { a } = await refused('ws-show-hidden', false, () => WHY)
    a.ds().bar.value?.action?.run()
    await flushPromises()
    // in the bar's own line, after the refusal's words (a toast would cover the bar's buttons)
    expect(a.ds().bar.value?.status).toMatch(
      /^Not saved\. 2026-03-31 Riverside Books: .* That transaction is not in the rows shown\. Clear the search or filters to see it\.$/,
    )
    expect(H.toasts).toEqual([])
    expect(a.ds().bar.value?.action?.label).toBe('Show it') // still offered, for after the search is cleared
  })

  it('must not pass: a "Show it" answered after a new save began brings the old refusal back', async () => {
    let answer: (shown: boolean) => void = () => undefined
    const a = await page('ws-show-late', {
      reveal: {
        show: () =>
          new Promise<boolean>((resolve) => {
            answer = resolve
          }),
        hidden: () => 'Not held.',
      },
    })
    H.propose = notRead()
    await a
      .flow()
      .source.propose()
      .catch(() => undefined)
    await flushPromises()
    a.ds().bar.value?.action?.run() // pressed; the grid answers late
    H.propose = null // the next propose is out, unanswered
    void a.flow().source.propose()
    await flushPromises()
    answer(false)
    await flushPromises()
    expect(a.ds().bar.value?.status ?? '').not.toContain('Not saved.')
  })

  it('must not pass: another warning offers "Show it" (it keeps "Open in Activity")', async () => {
    const a = await page('ws-held')
    a.flow().held.value = true // a save whose outcome cannot be told: its words and Activity
    await flushPromises()
    expect(a.ds().bar.value?.statusTone).toBe('warning')
    expect(a.ds().bar.value?.action?.label).toBe('Open in Activity')
  })

  // fix round 6 (RT6-1, V6-F1, V6-F4): the sentence is what the grid holds now, never the last press's answer kept
  it('must not pass (RT6-1): the not-shown sentence stays once the grid holds the row (the search cleared)', async () => {
    const why = shallowRef<string | null>(
      'That transaction is not in the rows shown. Clear the search or filters to see it.',
    )
    const { a } = await refused('ws-show-cleared', false, () => why.value)
    a.ds().bar.value?.action?.run()
    await flushPromises()
    expect(a.ds().bar.value?.status).toContain('Clear the search or filters to see it.')
    // the words fit the cause as it changes (V6-F2): the filters now select it, only it is not loaded
    why.value = 'That transaction is not loaded yet. Scroll the list to load more rows.'
    await flushPromises()
    expect(a.ds().bar.value?.status).toContain('Scroll the list to load more rows.')
    expect(a.ds().bar.value?.status).not.toContain('Clear the search')
    why.value = null // the search cleared: the grid holds the row
    await flushPromises()
    expect(a.ds().bar.value?.status).toMatch(/^Not saved\. 2026-03-31 Riverside Books: .* Change it and save again\.$/)
    expect(a.ds().bar.value?.action?.label).toBe('Show it')
  })

  it('must not pass: a sentence before a press, or after a later press found the row, whatever the grid holds then', async () => {
    const why = shallowRef<string | null>('That transaction is not in the rows shown.')
    let shown = false
    const a = await page('ws-show-found', {
      reveal: { show: () => Promise.resolve(shown), hidden: () => why.value },
    })
    H.propose = notRead()
    await a
      .flow()
      .source.propose()
      .catch(() => undefined)
    await flushPromises()
    expect(a.ds().bar.value?.status).not.toContain('not in the rows shown') // never before a press
    a.ds().bar.value?.action?.run() // missed
    await flushPromises()
    expect(a.ds().bar.value?.status).toContain('not in the rows shown')
    why.value = null // the search cleared
    shown = true
    a.ds().bar.value?.action?.run() // found
    await flushPromises()
    why.value = 'That transaction is not in the rows shown.' // searched away again, with no press
    await flushPromises()
    expect(a.ds().bar.value?.status).not.toContain('not in the rows shown')
  })

  it('must not pass (RT6-2): a press the grid did not act on (an editor open) says the row is not shown', async () => {
    const { a, asked } = await refused('ws-show-editing', null)
    a.ds().bar.value?.action?.run()
    await flushPromises()
    expect(asked).toEqual([TARGET])
    expect(a.ds().bar.value?.status).toMatch(/Change it and save again\.$/)
    expect(H.toasts).toEqual([])
  })
})
