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
    // fix round 2 (the owner's "1"): the draft ended in another window is said so (B, undone, is not counted)
    expect(k.state.value.problem).toBe(endedWords('elsewhere', 0))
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

// S1078 fix round 2 (the red team's RT2-1, RT2-1s, RT2-2; the verifier's V2-1, Q-a; the owner's "1: Drop and say so
// (Recommended)"): a draft the server says has ended takes nothing of this window's into another draft; what the
// server never confirmed is dropped, and the window says so
describe('[CAP-TXN-SAVE] [INV-22] S1078 fix round 2', () => {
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

  it('must not pass (RT2-1): a step applied, its answer lost, the draft ended in another window that started its own: the step goes into that draft', async () => {
    const s = server()
    const k = kept(s)
    k.make(add('P'))
    await k.flush()
    s.next('lose-answer')
    k.make(add('A'))
    await k.flush()
    const a = ids(k)[1] ?? ''
    expect(s.openSteps()).toContain(a) // applied into d1
    await s.io.discard({ request_id: 'other-1', draft_id: 'd1' })
    await otherStage(s, 'other-2') // d2
    k.make(add('B'))
    await drain()
    await k.flush()
    expect(s.openDraft()).toBe('d2')
    expect(s.openSteps()).toEqual(['other-2.0']) // nothing of this window's went into the other window's draft
    expect(ids(k)).toEqual(['other-2.0']) // the window shows the server's draft
    expect(k.state.value.problem).toBe(endedWords('elsewhere', 2)) // A and B: never confirmed, not kept, said so
    expect(k.state.value.unkept).toBe(0)
  })

  it('must not pass (RT2-1s): the same with the draft ended elsewhere and no draft after it: the step is staged into a new draft', async () => {
    const s = server()
    const k = kept(s)
    k.make(add('P'))
    await k.flush()
    s.next('lose-answer')
    k.make(add('A'))
    await k.flush()
    await s.io.discard({ request_id: 'other-1', draft_id: 'd1' }) // or a save there: the draft ends
    k.make(add('B'))
    await drain()
    await k.flush()
    expect(s.openDraft()).toBeNull() // no new draft made of this window's unconfirmed steps
    expect(ids(k)).toEqual([])
    expect(k.state.value.draftId).toBeNull()
    expect(k.state.value.problem).toBe(endedWords('elsewhere', 2))
  })

  it('the draft ended elsewhere with every step confirmed: they go with it, said so', async () => {
    const s = server()
    const k = kept(s)
    k.make(add('P'))
    await k.flush()
    await s.io.discard({ request_id: 'other-1', draft_id: 'd1' })
    k.make(add('B'))
    await drain()
    await k.flush()
    expect(s.openDraft()).toBeNull()
    expect(ids(k)).toEqual([])
    expect(k.state.value.problem).toBe(endedWords('elsewhere', 1)) // B, made here, never confirmed
  })

  it('must not pass (RT2-2): a first stage applied, its answer lost, the draft saved elsewhere: Discard says a clean discard', async () => {
    const s = server()
    const k = kept(s)
    s.next('lose-answer')
    k.make(add('A'))
    await k.flush()
    expect(k.state.value.unconfirmed).toBe(1)
    await s.io.discard({ request_id: 'other-1', draft_id: 'd1' })
    await expect(k.discard()).resolves.toBe('unknown') // d1 may have been saved elsewhere with A in it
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

  it('must not pass (V2-1): a stage with no answer, its repeat refused as too large: Discard fails for good, an Undo never drains', async () => {
    const s = server()
    const k = kept(s)
    s.next('lose-call', 'too-large') // never applied; its repeat refused after the server looked for it (applies nothing)
    k.make(add('A'))
    await k.flush()
    await k.flush()
    expect(k.state.value.unconfirmed).toBe(0) // the refusal came after the repeat's lookup: it was never applied
    const [a] = ids(k)
    expect(k.undoStep(a ?? '')).toBeNull()
    await k.flush()
    expect(k.state.value.unkept).toBe(0)
    await expect(k.discard()).resolves.toBe('none')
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

  it('must not pass (Q-a): a discard applied, its answer lost, then an edit: the old steps vanish with no words', async () => {
    const s = server()
    const k = kept(s)
    k.make(add('A'))
    await k.flush()
    s.loseNextDiscard()
    await expect(k.discard()).rejects.toThrow('lost')
    expect(s.openDraft()).toBeNull() // the server ended it
    k.make(add('B'))
    await drain()
    await k.flush()
    expect(ids(k)).toEqual([])
    expect(s.openDraft()).toBeNull() // B never staged into a new draft
    expect(k.state.value.problem).toBe(endedWords('here', 1)) // the server answered the discard's repeat: ours
  })

  it('must not pass: a Discard waiting while the draft ended elsewhere and another window started one ends that other draft', async () => {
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
    expect(s.openDraft()).toBe('d2') // the other window's draft is not this Discard's
    expect(s.log.filter((l) => l.op === 'discard' && l.draftId === 'd2')).toEqual([])
  })
})
