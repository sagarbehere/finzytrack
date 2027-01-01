// [CAP-TXN-SAVE] [INV-22] S1078 (BL-1199; EP-33): a Discard ends what the server holds, whatever is in flight. One
// request at a time per draft: the discard waits for the stage in flight; with no draft id after it, the first stage
// is sent again with its own request id, and the server's answer to that repeat names the draft to end (never a read,
// which takes no turn and could run before a create still under way). Must not pass: a Discard pressed while the first
// stage is unanswered ends nothing on the server (the row's probe); the same with the first stage's answer lost; a
// discard sent while a later stage is in flight; a step made while the discard waits dropped without a word; a failed
// discard that empties the window while the server keeps the draft.
import { afterEach, describe, expect, it } from 'vitest'

import { AppError } from '../../../../../src/api/errors'
import { addNew, type Draft, type Made } from '../../../../../src/features/transactions/draft/draft'
import { createKeptDraft, DISCARDING, type KeptIO } from '../../../../../src/features/transactions/draft/keptStore'

const ADD = {
  kind: 'add' as const,
  transaction: {
    date: '2026-12-01',
    flag: '*',
    narration: 'New',
    postings: [{ account: 'Expenses:Food', units: '5.00', commodity: 'EUR' }, { account: 'Assets:Bank' }],
  },
}
const add =
  (label: string) =>
  (draft: Draft, id: string): Made =>
    addNew(draft, { id, label, action: ADD })

function refusal(code: string): AppError {
  return new AppError({
    code: code as never,
    errorClass: 'conflict',
    dataSafe: true,
    nextStep: '',
    issues: [],
    retryable: false,
    retryAfterMs: null,
    details: null,
    correlationId: null,
    status: 409,
    outcome: null,
    message: code,
  })
}

/** How the fake network treats the next stage call: answered, applied but its answer lost, lost before the server
 * saw it, or held until the test lets it go (then answered or lost). */
type Fate = 'answer' | 'lose-answer' | 'lose-call' | 'hold'

/** A fake sidecar with the server's rules that matter here: one open draft of the window (a second create is
 * `DRAFTS_FULL`), a repeated request id answered with its first answer (creates included), a stage into an ended
 * draft `DRAFT_UNKNOWN`, calls applied in the order they reach it. */
function server() {
  const log: { op: string; rid: string; draftId?: string }[] = []
  const drafts = new Map<string, { revision: number; steps: string[]; open: boolean }>()
  const answers = new Map<string, { draft_id: string; revision: number; added: string[] }>()
  let next = 1
  const fates: Fate[] = []
  const held: { run: (f: 'answer' | 'lose-answer') => void }[] = []
  const open = () => [...drafts.entries()].find(([, d]) => d.open)

  function apply(body: Parameters<KeptIO['stage']>[0]): { draft_id: string; revision: number; added: string[] } {
    const earlier = answers.get(body.request_id)
    if (earlier !== undefined && (body.draft_id === undefined || drafts.get(earlier.draft_id)?.open === true))
      return earlier
    const added = (body.append ?? []).map((_s, i) => `${body.request_id}.${String(i)}`)
    let id = body.draft_id ?? null
    if (id === null) {
      if (open() !== undefined) throw refusal('DRAFTS_FULL')
      id = `d${String(next++)}`
      drafts.set(id, { revision: 0, steps: [], open: true })
    }
    const d = drafts.get(id)
    if (d?.open !== true) throw refusal('DRAFT_UNKNOWN')
    if (body.expected_revision != null && body.expected_revision !== d.revision) throw refusal('DRAFT_STALE')
    d.revision += 1
    d.steps = [...d.steps.filter((s) => !(body.remove ?? []).includes(s)), ...added]
    const answer = { draft_id: id, revision: d.revision, added }
    answers.set(body.request_id, answer)
    return answer
  }

  const io: KeptIO = {
    get: () => {
      log.push({ op: 'get', rid: '' })
      const o = open()
      return Promise.resolve({
        draft:
          o === undefined
            ? null
            : { draft_id: o[0], revision: o[1].revision, steps: { items: [], next_cursor: null, total: 0 } },
        damaged: [],
      }) as never
    },
    stage: (body) => {
      log.push({ op: 'stage', rid: body.request_id, ...(body.draft_id ? { draftId: body.draft_id } : {}) })
      const fate = fates.shift() ?? 'answer'
      if (fate === 'lose-call') return Promise.reject(new TypeError('lost'))
      const go = (f: 'answer' | 'lose-answer') =>
        new Promise<never>((resolve, reject) => {
          try {
            const a = apply(body)
            log.push({ op: 'answered', rid: body.request_id })
            if (f === 'lose-answer') reject(new TypeError('lost'))
            else resolve(a as never)
          } catch (e) {
            reject(e instanceof Error ? e : new Error(String(e)))
          }
        })
      if (fate !== 'hold') return go(fate)
      return new Promise((resolve, reject) => {
        held.push({
          run: (f) => {
            go(f).then(resolve, reject)
          },
        })
      })
    },
    settle: () => Promise.reject(new TypeError('not used')),
    discard: (body) => {
      log.push({ op: 'discard', rid: body.request_id, draftId: body.draft_id })
      const d = drafts.get(body.draft_id)
      if (d?.open !== true) return Promise.reject(refusal('DRAFT_UNKNOWN'))
      d.open = false
      return Promise.resolve({ last_save: 'none' })
    },
  }
  return {
    io,
    log,
    /** The server's open draft id, or null. */
    openDraft: () => open()?.[0] ?? null,
    /** Another draft of the window's, made elsewhere (a second tab). */
    seedOther() {
      drafts.set('other', { revision: 1, steps: ['x.0'], open: true })
    },
    next(...f: Fate[]) {
      fates.push(...f)
    },
    /** Let the oldest held stage go. */
    release(f: 'answer' | 'lose-answer' = 'answer') {
      held.shift()?.run(f)
    },
    ops: () => log.map((l) => l.op),
  }
}

/** Every promise job run (the store's awaits chain only on already-settled promises here). */
const drain = async () => {
  for (let i = 0; i < 20; i++) await Promise.resolve()
}

let stops: (() => void)[] = []
afterEach(() => {
  for (const s of stops) s()
  stops = []
})
function kept(s: ReturnType<typeof server>) {
  const k = createKeptDraft(s.io)
  stops.push(() => {
    k.stop()
  })
  return k
}

describe('[CAP-TXN-SAVE] [INV-22] S1078 (BL-1199): a Discard ends what the server holds', () => {
  it('must not pass (BL-1199, the row’s probe): Discard while the first stage is unanswered ends the server’s draft', async () => {
    const s = server()
    const k = kept(s)
    s.next('hold')
    k.make(add('one'))
    await drain()
    const done = k.discard()
    await drain()
    expect(s.ops()).not.toContain('discard') // one request at a time: it waits for the stage in flight
    s.release()
    await done
    expect(s.openDraft()).toBeNull()
    expect(s.log.find((l) => l.op === 'discard')?.draftId).toBe('d1')
    expect(k.state.value.draft.steps).toEqual([])
    expect(k.state.value.draftId).toBeNull()
    expect(k.state.value.discarding).toBe(false)
  })

  it('must not pass (BL-1199): the first stage applied but its answer lost, then Discard: the server’s draft ends', async () => {
    const s = server()
    const k = kept(s)
    s.next('lose-answer')
    k.make(add('one'))
    await k.flush()
    expect(k.state.value.draftId).toBeNull() // the window never learnt the id
    expect(s.openDraft()).toBe('d1')
    await k.discard()
    expect(s.openDraft()).toBeNull()
    // the repeat of the first stage, with its own request id, named the draft (no second draft made)
    const stages = s.log.filter((l) => l.op === 'stage')
    expect(stages).toHaveLength(2)
    expect(stages[1]?.rid).toBe(stages[0]?.rid)
    expect(s.log.find((l) => l.op === 'discard')?.draftId).toBe('d1')
    expect(k.state.value.draft.steps).toEqual([])
  })

  it('must not pass (BL-1199): Discard while the first stage is unanswered, its answer then lost: the draft ends', async () => {
    const s = server()
    const k = kept(s)
    s.next('hold')
    k.make(add('one'))
    await drain()
    const done = k.discard()
    await drain()
    s.release('lose-answer')
    await done
    expect(s.openDraft()).toBeNull()
    expect(s.log.find((l) => l.op === 'discard')?.draftId).toBe('d1')
  })

  it('a first stage the server never saw: the repeat makes the draft and the discard ends it', async () => {
    const s = server()
    const k = kept(s)
    s.next('lose-call')
    k.make(add('one'))
    await k.flush()
    expect(s.openDraft()).toBeNull()
    await k.discard()
    expect(s.openDraft()).toBeNull()
    expect(k.state.value.draft.steps).toEqual([])
  })

  it('DRAFTS_FULL states the window’s create is in no open draft: nothing is ended, the other draft stays', async () => {
    const s = server()
    s.seedOther()
    const k = kept(s)
    k.make(add('one'))
    await k.flush() // refused: DRAFTS_FULL, the step stays here
    await k.discard()
    expect(s.ops()).not.toContain('discard')
    expect(s.openDraft()).toBe('other')
    expect(k.state.value.draft.steps).toEqual([])
  })

  it('must not pass: a discard sent while a later stage is in flight (it waits for that stage’s answer)', async () => {
    const s = server()
    const k = kept(s)
    k.make(add('one'))
    await k.flush()
    s.next('hold')
    k.make(add('two'))
    await drain()
    const done = k.discard()
    await drain()
    expect(s.ops()).not.toContain('discard')
    s.release()
    await done
    const ops = s.ops()
    expect(ops.lastIndexOf('answered')).toBeLessThan(ops.indexOf('discard'))
    expect(s.openDraft()).toBeNull()
  })

  it('must not pass: a step made or undone while the discard waits is dropped without a word (it is refused)', async () => {
    const s = server()
    const k = kept(s)
    s.next('hold')
    k.make(add('one'))
    await drain()
    const [first] = k.state.value.draft.steps
    const done = k.discard()
    await drain()
    expect(k.state.value.discarding).toBe(true)
    expect(k.make(add('two'))).toBe(DISCARDING)
    expect(k.undoStep(first?.id ?? '')).toBe(DISCARDING)
    await expect(k.beginSave()).rejects.toThrow(DISCARDING)
    expect(k.state.value.draft.steps).toHaveLength(1)
    s.release()
    await done
    expect(s.log.filter((l) => l.op === 'stage')).toHaveLength(1)
  })

  it('a second Discard while one waits is the same discard: one discard call', async () => {
    const s = server()
    const k = kept(s)
    s.next('hold')
    k.make(add('one'))
    await drain()
    const a = k.discard()
    const b = k.discard()
    s.release()
    await Promise.all([a, b])
    expect(s.log.filter((l) => l.op === 'discard')).toHaveLength(1)
  })

  it('must not pass: a discard that cannot reach the server empties the window while the server keeps the draft', async () => {
    const s = server()
    const k = kept(s)
    s.next('lose-answer', 'lose-call')
    k.make(add('one'))
    await k.flush()
    await expect(k.discard()).rejects.toThrow('lost')
    expect(s.openDraft()).toBe('d1')
    expect(k.state.value.draft.steps).toHaveLength(1) // kept here: the user tries again
    expect(k.state.value.discarding).toBe(false)
    await k.discard()
    expect(s.openDraft()).toBeNull()
    expect(k.state.value.draft.steps).toEqual([])
  })

  it('after a refused discard the store takes steps again and stages them', async () => {
    const s = server()
    const k = kept(s)
    s.next('lose-answer', 'lose-call')
    k.make(add('one'))
    await k.flush()
    await expect(k.discard()).rejects.toThrow('lost')
    expect(k.make(add('two'))).toBeNull()
    await k.flush()
    expect(k.state.value.unstaged).toEqual([])
    expect(k.state.value.draftId).toBe('d1')
  })

  it('must not pass: a step whose stage answer was lost, undone, then Discard: the server keeps its draft', async () => {
    const s = server()
    const k = kept(s)
    s.next('lose-answer')
    k.make(add('one'))
    await k.flush()
    const [first] = k.state.value.draft.steps
    expect(k.undoStep(first?.id ?? '')).toBeNull()
    expect(k.state.value.draft.steps).toEqual([])
    expect(k.state.value.unstaged).toEqual([]) // not a step of the draft any more
    await k.discard()
    expect(s.openDraft()).toBeNull()
  })

  it('must not pass: a step whose stage answer was lost, undone: it is dropped here while the server holds it', async () => {
    const s = server()
    const k = kept(s)
    s.next('lose-answer')
    k.make(add('one'))
    await k.flush()
    const [first] = k.state.value.draft.steps
    k.undoStep(first?.id ?? '')
    await k.flush()
    // sent again (answered once: the same draft), then removed there
    const stages = s.log.filter((l) => l.op === 'stage')
    expect(stages.map((l) => l.rid).slice(0, 2)).toEqual([stages[0]?.rid, stages[0]?.rid])
    expect(stages).toHaveLength(3)
    expect(k.state.value.draftId).toBe('d1')
    expect(k.state.value.unkept).toBe(0)
  })

  it('a step the server refused, undone, is dropped here and never sent again (a refusal applies nothing)', async () => {
    const s = server()
    s.seedOther()
    const k = kept(s)
    k.make(add('one')) // refused: DRAFTS_FULL
    await k.flush()
    const [first] = k.state.value.draft.steps
    k.undoStep(first?.id ?? '')
    await k.flush()
    expect(s.log.filter((l) => l.op === 'stage')).toHaveLength(1)
    expect(k.state.value.unkept).toBe(0)
  })

  it('must not pass: a stage queued behind the one in flight is sent while the discard waits (one request at a time)', async () => {
    const s = server()
    const k = kept(s)
    s.next('hold')
    k.make(add('one'))
    k.make(add('two')) // queued behind the first
    await drain()
    const done = k.discard()
    s.release()
    await done
    expect(s.log.filter((l) => l.op === 'stage')).toHaveLength(1)
    expect(s.openDraft()).toBeNull()
  })

  it('must not pass: after a refused discard the calls kept here wait for another change (they go on at once)', async () => {
    const s = server()
    const k = kept(s)
    s.next('lose-answer', 'lose-call')
    k.make(add('one'))
    await k.flush()
    await expect(k.discard()).rejects.toThrow('lost')
    await drain()
    expect(k.state.value.draftId).toBe('d1') // the first stage sent again, answered: the window knows its draft
    expect(k.state.value.unkept).toBe(0)
  })
})
