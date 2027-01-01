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
import {
  createKeptDraft,
  DISCARDING,
  endedWords,
  type KeptIO,
} from '../../../../../src/features/transactions/draft/keptStore'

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
type Fate = 'answer' | 'lose-answer' | 'lose-call' | 'hold' | 'refuse' | 'too-large'

/** A fake sidecar with the server's rules that matter here (`app.platform.sessions`): one open draft of the window (a
 * second create is `DRAFTS_FULL`); a repeated request id answered with its first answer only while its draft is open
 * (fix round 1, RT1-4: a create's repeat after its draft ended is a new create, as `sessions.create` answers only
 * from an open draft); a stage into an ended draft `DRAFT_UNKNOWN`, checked before the repeat; a repeat checked before
 * the revision (`DRAFT_STALE`); a removal of an id the draft never added `VALIDATION_FAILED` (`_check_removes`); a
 * discard's own repeat answered after the end, any other call on an ended draft
 * `DRAFT_UNKNOWN` (`_after_end`); calls applied in the order they reach it. */
function server() {
  const log: { op: string; rid: string; draftId?: string }[] = []
  const drafts = new Map<string, { revision: number; steps: string[]; open: boolean; endedBy?: string }>()
  const inputs = new Map<string, unknown>()
  const settles: ((f: 'answer' | 'lose-answer') => void)[] = []
  const discardFates: ('answer' | 'lose-answer')[] = []
  const answers = new Map<string, { draft_id: string; revision: number; added: string[] }>()
  let next = 1
  const fates: Fate[] = []
  const held: { run: (f: 'answer' | 'lose-answer') => void }[] = []
  const open = () => [...drafts.entries()].find(([, d]) => d.open)

  function apply(body: Parameters<KeptIO['stage']>[0]): { draft_id: string; revision: number; added: string[] } {
    const earlier = answers.get(body.request_id)
    if (body.draft_id != null && drafts.get(body.draft_id)?.open !== true) throw refusal('DRAFT_UNKNOWN')
    if (earlier !== undefined && drafts.get(earlier.draft_id)?.open === true) return earlier
    if ((body.remove ?? []).some((r) => !inputs.has(r))) throw refusal('VALIDATION_FAILED')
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
    ;(body.append ?? []).forEach((inp, i) => inputs.set(`${body.request_id}.${String(i)}`, inp))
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
            : {
                draft_id: o[0],
                revision: o[1].revision,
                steps: {
                  items: o[1].steps.map((id) => ({ id, ...(inputs.get(id) as object) })),
                  next_cursor: null,
                  total: o[1].steps.length,
                },
              },
        damaged: [],
      }) as never
    },
    stage: (body) => {
      log.push({ op: 'stage', rid: body.request_id, ...(body.draft_id ? { draftId: body.draft_id } : {}) })
      const fate = fates.shift() ?? 'answer'
      if (fate === 'lose-call') return Promise.reject(new TypeError('lost'))
      if (fate === 'refuse') return Promise.reject(refusal('INTERNAL'))
      if (fate === 'too-large') return Promise.reject(refusal('DRAFT_TOO_LARGE'))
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
    // a settle held until `releaseSettle`: never saved, the draft takes stages again
    settle: (body) => {
      log.push({ op: 'settle', rid: body.request_id, draftId: body.draft_id })
      return new Promise((resolve) => {
        settles.push(() => {
          log.push({ op: 'settled', rid: body.request_id })
          resolve({ last_save: 'not_saved', revision: drafts.get(body.draft_id)?.revision ?? null } as never)
        })
      })
    },
    discard: (body) => {
      log.push({ op: 'discard', rid: body.request_id, draftId: body.draft_id })
      const d = drafts.get(body.draft_id)
      const fate = discardFates.shift() ?? 'answer'
      if (d?.open !== true) {
        if (d?.endedBy === body.request_id) return Promise.resolve({ last_save: 'none' }) // the ending call's repeat
        return Promise.reject(refusal('DRAFT_UNKNOWN'))
      }
      d.open = false
      d.endedBy = body.request_id
      if (fate === 'lose-answer') return Promise.reject(new TypeError('lost'))
      return Promise.resolve({ last_save: 'none' })
    },
  }
  return {
    io,
    log,
    /** The server's open draft id, or null. */
    openDraft: () => open()?.[0] ?? null,
    /** The server's open draft's steps. */
    openSteps: () => open()?.[1].steps ?? [],
    /** A discard's answer lost after the server ended the draft. */
    loseNextDiscard() {
      discardFates.push('lose-answer')
    },
    releaseSettle() {
      settles.shift()?.('answer')
    },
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

  it('DRAFTS_FULL (another window holds the draft): the dead stop; Discard is refused and never ends the other draft', async () => {
    const s = server()
    s.seedOther()
    const k = kept(s)
    k.make(add('one'))
    await k.flush() // refused: DRAFTS_FULL (fix round 3: the dead stop)
    await expect(k.discard()).rejects.toThrow(endedWords('held', 1))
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

// S1078 fix round 1 (the red team's RT1-1 to RT1-5, the verifier's F1 and F3): an undone step never comes back when
// the draft is read again; a discard's retry asks the server with the same request id; a draft another tab ended is
// discarded here; a stage the server refused is never sent again by a discard
describe('[CAP-TXN-SAVE] [INV-22] S1078 fix round 1', () => {
  const ids = (k: ReturnType<typeof kept>) => k.state.value.draft.steps.map((x) => x.id)

  it('must not pass (RT1-1): a step undone while its stage had no answer comes back after another tab ended the draft', async () => {
    const s = server()
    const k = kept(s)
    k.make(add('A'))
    await k.flush()
    s.next('lose-call')
    k.make(add('B'))
    await k.flush()
    const b = ids(k)[1] ?? ''
    await s.io.discard({ request_id: 'other-tab', draft_id: 'd1' })
    expect(k.undoStep(b)).toBeNull()
    await drain()
    await k.flush()
    expect(ids(k)).not.toContain(b)
    expect(s.openSteps()).not.toContain(b)
    expect(k.state.value.unkept).toBe(0) // its removal left too: the server refuses a removal of a step it never added
    // fix round 3 (the owner's "2"): the dead stop; the Undo of B is the one change not confirmed
    expect(k.state.value.problem).toBe(endedWords('elsewhere', 1))
  })

  it('must not pass (RT1-1c): the same when another tab only added a step (DRAFT_STALE)', async () => {
    const s = server()
    const k = kept(s)
    k.make(add('A'))
    await k.flush()
    s.next('lose-call')
    k.make(add('B'))
    await k.flush()
    const b = ids(k)[1] ?? ''
    await s.io.stage({
      request_id: 'tab2',
      draft_id: 'd1',
      expected_revision: 1,
      append: [{ label: 'T2', action: ADD, reached_off_screen: false }],
      remove: [],
    })
    expect(k.undoStep(b)).toBeNull()
    await drain()
    await k.flush()
    expect(ids(k)).not.toContain(b)
    expect(s.openSteps()).not.toContain(b)
    expect(s.openSteps()).toContain('tab2.0') // the other tab's step kept
    expect(k.state.value.unkept).toBe(0)
    expect(k.state.value.problem).toBeNull()
  })

  it('must not pass: a stage with no answer, refused stale, then refused by the server, undone: sent again', async () => {
    const s = server()
    const k = kept(s)
    k.make(add('A'))
    await k.flush()
    s.next('lose-call')
    k.make(add('B'))
    await k.flush() // B unsure
    await s.io.stage({
      request_id: 'tab2',
      draft_id: 'd1',
      expected_revision: 1,
      append: [{ label: 'T2', action: ADD, reached_off_screen: false }],
      remove: [],
    })
    s.next('answer', 'refuse') // B again: stale (the draft read again, proving B never applied), then refused
    await k.flush()
    const b = ids(k).find((x) => x.startsWith(s.log.filter((l) => l.op === 'stage').at(-1)?.rid ?? '?')) ?? ''
    expect(b).not.toBe('')
    const before = s.log.filter((l) => l.op === 'stage').length
    expect(k.undoStep(b)).toBeNull()
    await k.flush()
    expect(s.log.filter((l) => l.op === 'stage')).toHaveLength(before) // never applied: dropped here alone
    expect(ids(k)).not.toContain(b)
  })

  it('must not pass (RT1-1b): a step undone while its stage was in flight, then refused DRAFT_UNKNOWN, comes back', async () => {
    const s = server()
    const k = kept(s)
    k.make(add('A'))
    await k.flush()
    await s.io.discard({ request_id: 'other-tab', draft_id: 'd1' })
    s.next('hold')
    k.make(add('B'))
    await drain()
    const b = ids(k)[1] ?? ''
    expect(k.undoStep(b)).toBeNull()
    s.release()
    await drain()
    await k.flush()
    expect(ids(k)).not.toContain(b)
    expect(s.openSteps()).not.toContain(b)
  })

  it('must not pass (RT1-2): a discard whose answer was lost after the server ended the draft can never complete', async () => {
    const s = server()
    const k = kept(s)
    k.make(add('A'))
    await k.flush()
    s.loseNextDiscard()
    await expect(k.discard()).rejects.toThrow('lost')
    expect(s.openDraft()).toBeNull()
    await expect(k.discard()).resolves.toBe('none') // the same request id: the server's kept answer
    expect(ids(k)).toEqual([])
    const discards = s.log.filter((l) => l.op === 'discard')
    expect(discards[1]?.rid).toBe(discards[0]?.rid)
  })

  it('must not pass (RT1-3): a draft another tab ended cannot be discarded here', async () => {
    const s = server()
    const k = kept(s)
    k.make(add('A'))
    await k.flush()
    await s.io.discard({ request_id: 'other-tab', draft_id: 'd1' })
    await expect(k.discard()).resolves.toBe('unknown') // ended elsewhere: whether it was saved is not this window's
    expect(ids(k)).toEqual([])
  })

  it('RT1-4: a first create never applied, undone, then another step and Discard: nothing left on the server', async () => {
    const s = server()
    const k = kept(s)
    s.next('lose-call')
    k.make(add('A'))
    await k.flush()
    const a = ids(k)[0] ?? ''
    s.next('lose-call', 'lose-call')
    k.undoStep(a)
    await k.flush()
    k.make(add('C'))
    await drain()
    await k.discard()
    expect(s.openDraft()).toBeNull()
    expect(ids(k)).toEqual([])
  })

  it('RT1-4 (stated limit): a repeat of a create whose draft another tab ended makes a new draft, ended by the same discard', async () => {
    const s = server()
    const k = kept(s)
    s.next('lose-answer')
    k.make(add('A'))
    await k.flush()
    await s.io.discard({ request_id: 'other-tab', draft_id: 'd1' })
    await k.discard()
    expect(s.openDraft()).toBeNull()
    expect(s.log.filter((l) => l.op === 'discard').at(-1)?.draftId).toBe('d2')
  })

  it('RT1-5: a held first stage answered lost while another tab made its own draft: that draft is never ended', async () => {
    const s = server()
    const k = kept(s)
    s.next('hold')
    k.make(add('A'))
    await drain()
    const done = k.discard()
    await drain()
    s.release('lose-answer')
    await done
    expect(s.openDraft()).toBeNull()
  })

  for (const code of ['INTERNAL', 'REQUEST_ID_REUSED', 'DRAFT_TOO_LARGE'])
    it(`must not pass (F1): a first stage the server refused (${code}) is sent again by Discard, which then fails for good`, async () => {
      const log: string[] = []
      const io: KeptIO = {
        get: () => Promise.resolve({ draft: null, damaged: [] }),
        stage: (b) => {
          log.push(`stage ${b.request_id}`)
          return Promise.reject(refusal(code))
        },
        settle: () => Promise.reject(new TypeError('not used')),
        discard: () => {
          log.push('discard')
          return Promise.resolve({ last_save: 'none' })
        },
      }
      const k = createKeptDraft(io)
      stops.push(() => {
        k.stop()
      })
      k.make(add('one'))
      await k.flush()
      await expect(k.discard()).resolves.toBe('none')
      expect(log).toHaveLength(1) // the refused stage only: a refusal applied nothing, so there is nothing to end
      expect(k.state.value.draft.steps).toEqual([])
    })

  it('must not pass (F3, M4): a save pressed while the discard waits waits too, instead of being refused at once', async () => {
    const s = server()
    const k = kept(s)
    s.next('hold')
    k.make(add('A'))
    await drain()
    const done = k.discard()
    const said = await Promise.race([
      k.beginSave().then(
        () => 'saved',
        (e: unknown) => (e instanceof Error ? e.message : 'refused'),
      ),
      drain().then(() => 'still waiting'),
    ])
    expect(said).toBe(DISCARDING)
    s.release()
    await done
  })

  it('must not pass (F3, M3): a discard begun while a save waited for its flush lets the save go on', async () => {
    const s = server()
    const k = kept(s)
    s.next('hold')
    k.make(add('A'))
    await drain()
    const save = k.beginSave() // waits for the stage in flight
    const done = k.discard()
    s.release()
    await expect(save).rejects.toThrow(DISCARDING)
    await done
    expect(s.openDraft()).toBeNull()
  })

  it('must not pass (F3, M6): a discard sent while a settle of the draft is unanswered (one request at a time)', async () => {
    const s = server()
    const k = kept(s)
    k.make(add('A'))
    await k.flush()
    await k.beginSave()
    const settled = k.settle() // held by the server
    await drain()
    const done = k.discard()
    await drain()
    expect(s.log.some((l) => l.op === 'discard')).toBe(false)
    s.releaseSettle()
    await settled
    await done
    const ops = s.log.map((l) => l.op)
    expect(ops.indexOf('settled')).toBeLessThan(ops.indexOf('discard'))
    expect(s.openDraft()).toBeNull()
  })
})

// S1078 fix rounds 2 and 3 (the red team's RT2-1, RT2-2, RT3-2 to RT3-6; the verifier's V2-1, Q-a, V3-1 to V3-7; the
// owner's "2: Stop + one-window rule (Recommended)", 2027-01-01): when the server says the draft is no longer this
// window's to stage into, the store stops dead in one step: every change the server never confirmed is counted and
// dropped, every act is refused with the words, nothing is read or staged, and Reload starts it afresh as opening the
// page does
describe('[CAP-TXN-SAVE] [INV-22] S1078 fix round 3: the dead stop', () => {
  const ids = (k: ReturnType<typeof kept>) => k.state.value.draft.steps.map((x) => x.id)
  /** Another window of the same app: one add staged into its draft, or a new one. */
  const otherStage = (
    s: ReturnType<typeof server>,
    rid: string,
    at?: { draft_id: string; expected_revision: number },
  ) =>
    s.io.stage({
      request_id: rid,
      ...(at ?? {}),
      append: [{ label: 'T2', action: ADD, reached_off_screen: false }],
      remove: [],
    })
  const stageOps = (s: ReturnType<typeof server>) => s.log.filter((l) => l.op === 'stage').length
  const getOps = (s: ReturnType<typeof server>) => s.log.filter((l) => l.op === 'get').length
  /** Every act the stopped store refuses, with its words. */
  async function refusesAll(k: ReturnType<typeof kept>, words: string) {
    expect(k.make(add('X'))).toBe(words)
    expect(k.undoStep(k.state.value.draft.steps[0]?.id ?? 'none')).toBe(words)
    await expect(k.beginSave()).rejects.toThrow(words)
    await expect(k.discard()).rejects.toThrow(words)
  }

  it('must not pass (RT2-1, V3-1): a step applied, its answer lost, the draft ended in another window that started its own: anything of this window’s goes into it, or the store reads and carries on', async () => {
    const s = server()
    const k = kept(s)
    k.make(add('P'))
    await k.flush()
    s.next('lose-answer')
    k.make(add('A'))
    await k.flush()
    await s.io.discard({ request_id: 'other-1', draft_id: 'd1' })
    await otherStage(s, 'other-2') // d2
    const gets = getOps(s)
    k.make(add('B'))
    await drain()
    await k.flush()
    expect(s.openSteps()).toEqual(['other-2.0']) // nothing of this window's went into the other window's draft
    expect(getOps(s)).toBe(gets) // nothing read: the stop is one step
    expect(k.state.value.phase).toBe('ended')
    expect(ids(k)).toEqual([])
    expect(k.state.value.problem).toBe(endedWords('elsewhere', 2)) // A and B: never confirmed, said so
    expect(k.state.value.unkept).toBe(0)
    const stages = stageOps(s)
    await refusesAll(k, endedWords('elsewhere', 2)) // V3-1, RT3-3a: a step made now is never staged unseen
    await drain()
    expect(stageOps(s)).toBe(stages)
  })

  it('must not pass (RT2-1s): the draft ended elsewhere with no draft after it: the step is staged into a new draft', async () => {
    const s = server()
    const k = kept(s)
    k.make(add('P'))
    await k.flush()
    s.next('lose-answer')
    k.make(add('A'))
    await k.flush()
    await s.io.discard({ request_id: 'other-1', draft_id: 'd1' })
    k.make(add('B'))
    await drain()
    await k.flush()
    expect(s.openDraft()).toBeNull()
    expect(k.state.value.phase).toBe('ended')
    expect(k.state.value.problem).toBe(endedWords('elsewhere', 2))
  })

  it('must not pass (V3-1b): the same on the settle path: a step made meanwhile is staged after the stop', async () => {
    const s = server()
    const k = kept(s)
    k.make(add('P'))
    await k.flush()
    await k.beginSave()
    k.make(add('meanwhile')) // waits: the draft is proposed
    await s.io.discard({ request_id: 'other-1', draft_id: 'd1' })
    const settled = k.settle()
    s.releaseSettle() // the fake answers a settle of an ended draft as not saved: the stop comes from the stage
    await settled
    await drain()
    await k.flush()
    expect(k.state.value.phase).toBe('ended')
    expect(s.openDraft()).toBeNull()
    expect(k.make(add('later'))).toBe(k.state.value.problem)
  })

  it('must not pass (RT3-6): an Undo queued behind the unconfirmed call is not counted', async () => {
    const s = server()
    const k = kept(s)
    k.make(add('P'))
    await k.flush()
    const [p] = ids(k)
    s.next('lose-answer')
    k.make(add('A'))
    await k.flush()
    await s.io.discard({ request_id: 'other-1', draft_id: 'd1' })
    expect(k.undoStep(p ?? '')).toBeNull() // P's removal, queued behind A
    await k.flush()
    expect(k.state.value.problem).toBe(endedWords('elsewhere', 2)) // A and the Undo of P
  })

  it('the draft ended elsewhere: one change never confirmed is counted; with none, "Reload to continue."', async () => {
    const s = server()
    const k = kept(s)
    k.make(add('P'))
    await k.flush()
    await s.io.discard({ request_id: 'other-1', draft_id: 'd1' })
    s.next('lose-call', 'answer')
    k.make(add('B')) // never reaches the server, then is refused: the draft ended
    await k.flush()
    await k.flush()
    expect(k.state.value.problem).toBe(endedWords('elsewhere', 1))
    expect(endedWords('elsewhere', 0)).toBe('Your draft was ended in another window. Reload to continue.')
  })

  it('must not pass (RT3-2a): Reload starts afresh as opening the page does: the server’s draft, every act again', async () => {
    const s = server()
    const k = kept(s)
    k.make(add('P'))
    await k.flush()
    await s.io.discard({ request_id: 'other-1', draft_id: 'd1' })
    await otherStage(s, 'other-2') // d2
    k.make(add('B'))
    await k.flush()
    expect(k.state.value.phase).toBe('ended')
    const restarted = k.restart()
    await drain()
    s.releaseSettle() // the page-open path settles what it reads back (J-D2)
    await restarted
    expect(k.state.value.phase).toBe('ready')
    expect(k.state.value.problem).toBeNull()
    expect(k.state.value.draftId).toBe('d2')
    expect(ids(k)).toEqual(['other-2.0'])
    expect(k.make(add('C'))).toBeNull()
    await k.flush()
    expect(s.openSteps()).toHaveLength(2) // kept, in the draft the server holds
  })

  it('must not pass (RT3-E2, RT3-4, V3-6): the window’s create refused DRAFTS_FULL (another window holds the draft): every later change is queued and never kept, said once', async () => {
    const s = server()
    const k = kept(s)
    s.next('lose-answer')
    k.make(add('A'))
    await k.flush() // A applied into d1, its answer lost
    await s.io.discard({ request_id: 'other-1', draft_id: 'd1' }) // saved or discarded elsewhere
    await otherStage(s, 'other-2') // d2
    k.make(add('B'))
    await drain()
    await k.flush() // A again: DRAFTS_FULL
    expect(k.state.value.phase).toBe('ended')
    expect(k.state.value.problem).toBe(endedWords('held', 2))
    expect(k.make(add('C'))).toBe(endedWords('held', 2))
    expect(s.openSteps()).toEqual(['other-2.0'])
  })

  it('must not pass (V3-6, RT3-3): DRAFTS_FULL read as proof that the create was never applied', async () => {
    const s = server()
    const k = kept(s)
    s.next('lose-answer')
    k.make(add('A'))
    await k.flush()
    await s.io.discard({ request_id: 'other-1', draft_id: 'd1' }) // A may be saved there
    await otherStage(s, 'other-2')
    await k.flush()
    expect(k.state.value.unconfirmed).toBe(0) // dropped with the stop, never "confirmed as not applied"
    expect(k.state.value.problem).toBe(endedWords('held', 1)) // "may already be saved or discarded"
  })

  it('must not pass (RT2-2): a first stage applied, its answer lost, the draft saved elsewhere: Discard says a clean discard', async () => {
    const s = server()
    const k = kept(s)
    s.next('lose-answer')
    k.make(add('A'))
    await k.flush()
    expect(k.state.value.unconfirmed).toBe(1)
    await s.io.discard({ request_id: 'other-1', draft_id: 'd1' })
    await expect(k.discard()).resolves.toBe('unknown')
    expect(s.openDraft()).toBeNull()
  })

  it('a first stage with no answer, the draft still open: Discard ends it and still says "may already be saved"', async () => {
    const s = server()
    const k = kept(s)
    s.next('lose-answer')
    k.make(add('A'))
    await k.flush()
    await expect(k.discard()).resolves.toBe('unknown')
    expect(s.openDraft()).toBeNull()
  })

  it('must not pass (V3-7, M13): a later stage with no answer in a draft the window holds makes its Discard "may already be saved"', async () => {
    const s = server()
    const k = kept(s)
    k.make(add('A'))
    await k.flush()
    s.next('lose-answer')
    k.make(add('B'))
    await k.flush()
    await expect(k.discard()).resolves.toBe('none') // the draft and everything in it ended by this discard
  })

  it('must not pass (V2-1): a stage with no answer, its repeat refused as too large in the open draft: Discard fails for good, an Undo never drains', async () => {
    const s = server()
    const k = kept(s)
    k.make(add('P'))
    await k.flush()
    s.next('lose-call', 'too-large') // never applied; the repeat refused after the server looked for it
    k.make(add('A'))
    await k.flush()
    await k.flush()
    expect(k.state.value.unconfirmed).toBe(0)
    const a = ids(k)[1]
    expect(k.undoStep(a ?? '')).toBeNull()
    await k.flush()
    expect(k.state.value.unkept).toBe(0)
    await expect(k.discard()).resolves.toBe('none')
  })

  it('must not pass (V3-6): a create’s repeat refused as too large proves nothing (the first may be in a draft that ended)', async () => {
    const s = server()
    const k = kept(s)
    s.next('lose-answer', 'too-large')
    k.make(add('A'))
    await k.flush()
    await k.flush()
    expect(k.state.value.unconfirmed).toBe(1)
  })

  it('a stage with no answer, its repeat refused by a retryable or internal answer: still unconfirmed (it may have been applied)', async () => {
    const s = server()
    const k = kept(s)
    s.next('lose-answer', 'refuse')
    k.make(add('A'))
    await k.flush()
    await k.flush()
    expect(k.state.value.unconfirmed).toBe(1)
  })

  it('must not pass (Q-a, RT3-3b, V3-2): a discard applied, its answer lost, then an edit: the words say who ended it only from the server, and nothing is accepted meanwhile', async () => {
    const s = server()
    const k = kept(s)
    k.make(add('A'))
    await k.flush()
    s.loseNextDiscard()
    await expect(k.discard()).rejects.toThrow('lost')
    k.make(add('B'))
    await k.flush()
    expect(k.state.value.phase).toBe('ended')
    expect(k.make(add('C'))).toBe(k.state.value.problem) // refused at once, counted never (no act after the stop)
    await drain()
    expect(k.state.value.problem).toBe(endedWords('here', 1)) // the discard's repeat answered: ours; B not confirmed
    expect(s.openDraft()).toBeNull()
  })

  it('must not pass (V3-7, M9): the lost discard asked again gets no answer: the words never say who ended it', async () => {
    const s = server()
    const k = kept(s)
    k.make(add('A'))
    await k.flush()
    s.loseNextDiscard()
    await expect(k.discard()).rejects.toThrow('lost')
    const real = s.io.discard.bind(s.io)
    s.io.discard = () => Promise.reject(new TypeError('lost'))
    k.make(add('B'))
    await k.flush()
    await drain()
    expect(k.state.value.problem).toBe(endedWords('unknown', 1))
    s.io.discard = real
  })

  it('a Discard waiting while its draft ended elsewhere ends nothing else and reports "may already be saved"', async () => {
    const s = server()
    const k = kept(s)
    k.make(add('A'))
    await k.flush()
    s.next('hold')
    k.make(add('B'))
    await drain()
    await s.io.discard({ request_id: 'other-1', draft_id: 'd1' })
    await otherStage(s, 'other-2') // d2
    const done = k.discard()
    s.release() // B: DRAFT_UNKNOWN
    await expect(done).resolves.toBe('unknown')
    expect(s.openDraft()).toBe('d2')
    expect(s.log.filter((l) => l.op === 'discard' && l.draftId === 'd2')).toEqual([])
    expect(k.state.value.phase).toBe('ended')
  })

  it('must not pass (V3-7, M7): a settle refused DRAFT_UNKNOWN leaves sent steps locked, a save possible', async () => {
    const f = server()
    const k = kept(f)
    k.make(add('P'))
    await k.flush()
    await k.beginSave()
    await f.io.discard({ request_id: 'other-1', draft_id: 'd1' })
    const real = f.io.settle.bind(f.io)
    f.io.settle = () => Promise.reject(refusal('DRAFT_UNKNOWN'))
    await k.settle()
    expect(k.state.value.phase).toBe('ended')
    expect(k.state.value.sent.size).toBe(0)
    expect(k.state.value.problem).toBe(endedWords('elsewhere', 0))
    f.io.settle = real
  })

  it('must not pass: the lost discard’s late answer, after Reload, writes its words over the fresh store', async () => {
    const s = server()
    const k = kept(s)
    k.make(add('A'))
    await k.flush()
    s.loseNextDiscard()
    await expect(k.discard()).rejects.toThrow('lost')
    const real = s.io.discard.bind(s.io)
    let answer: (() => void) | null = null
    s.io.discard = () =>
      new Promise((resolve) => {
        answer = () => {
          resolve({ last_save: 'none' })
        }
      })
    k.make(add('B'))
    await k.flush() // the dead stop; its discard asked again, unanswered
    expect(k.state.value.problem).toBe(endedWords('unknown', 1))
    await k.restart()
    expect(k.state.value.problem).toBeNull()
    ;(answer as unknown as () => void)()
    await drain()
    expect(k.state.value.problem).toBeNull() // an answer for the store before Reload changes nothing shown now
    s.io.discard = real
  })

  it('must not pass: a settle asked after the stop (a refused propose asks one) is sent and its answer reopens the store', async () => {
    const s = server()
    const k = kept(s)
    k.make(add('P'))
    await k.flush()
    await s.io.discard({ request_id: 'other-1', draft_id: 'd1' })
    k.make(add('B'))
    await k.flush()
    expect(k.state.value.phase).toBe('ended')
    const settles = s.log.filter((l) => l.op === 'settle').length
    const asked = k.settle()
    s.releaseSettle()
    await asked
    expect(s.log.filter((l) => l.op === 'settle')).toHaveLength(settles)
    expect(k.state.value.phase).toBe('ended')
  })
})
