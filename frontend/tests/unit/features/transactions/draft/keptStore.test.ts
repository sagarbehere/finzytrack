// [CAP-TXN-SAVE] [INV-22] [INV-10] S1066 (A-transactions TS18; J-D2; B.2.3 "Saving", "The lifetime rule"; owner,
// 2026-12-30: "Settle from this run's proof (Rec.)"): the window's kept draft. Each step is staged once, in the order
// made, at the revision held; a proposed draft takes no stage, so a step made meanwhile waits in the window and is
// staged after the settle; the settle's answer alone decides whether the sent steps leave (saved), unlock (never
// saved) or stay locked (held, cannot tell). Must not pass: a stage sent into a proposed draft; a step lost when a
// stage fails; sent steps unlocked or removed on a held, unknown or failed settle; a saved settle leaving a sent step
// or dropping one made during the save; a step staged twice.
import { afterEach, describe, expect, it, vi } from 'vitest'

import { AppError } from '../../../../../src/api/errors'
import { hasUnkeptEdits } from '../../../../../src/components/app/useUnsavedGuard'
import type { StepAnswer } from '../../../../../src/api/schemas'
import { addNew, type Draft, type Made } from '../../../../../src/features/transactions/draft/draft'
import {
  createKeptDraft,
  LOCKED,
  CHECK_FAILED,
  NOT_KEPT,
  READ_FAILED,
  endedWords,
  UNREADABLE,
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

interface Call {
  readonly op: string
  readonly body: Record<string, unknown>
}

/** A fake server: one draft, its revision, and the settle's answer (a value, or a refusal code). */
function fake(settleAs: () => { last_save: string } | string = () => ({ last_save: 'none' })) {
  const calls: Call[] = []
  let revision = 0
  let draftId: string | null = null
  let failNext = false
  let failAlways = false
  const steps: StepAnswer[] = []
  const io: KeptIO = {
    get: () =>
      Promise.resolve({
        draft:
          draftId === null
            ? null
            : { draft_id: draftId, revision, steps: { items: [...steps], next_cursor: null, total: steps.length } },
        damaged: [],
      }) as never,
    stage: (body) => {
      calls.push({ op: 'stage', body: body })
      if (failNext || failAlways) {
        failNext = false
        return Promise.reject(new TypeError('lost'))
      }
      draftId = draftId ?? 'd1'
      revision += 1
      const added = (body.append ?? []).map((_s, i) => `${body.request_id}.${String(i)}`)
      return Promise.resolve({ draft_id: draftId, revision, added })
    },
    settle: (body) => {
      calls.push({ op: 'settle', body: body })
      const a = settleAs()
      if (typeof a === 'string') return Promise.reject(a === 'lost' ? new TypeError('lost') : refusal(a))
      if (a.last_save === 'saved') {
        draftId = null
        return Promise.resolve({ last_save: 'saved', revision: null })
      }
      revision += 1
      return Promise.resolve({ last_save: a.last_save, revision })
    },
    discard: (body) => {
      calls.push({ op: 'discard', body: body })
      draftId = null
      return Promise.resolve({ last_save: 'none' })
    },
  } as KeptIO
  return {
    io,
    calls,
    stages: () => calls.filter((c) => c.op === 'stage'),
    seed(step: StepAnswer) {
      draftId = 'd1'
      revision = 1
      steps.push(step)
    },
    failNextStage() {
      failNext = true
    },
    failStages(on: boolean) {
      failAlways = on
    },
  }
}

let stops: (() => void)[] = []
afterEach(() => {
  for (const s of stops) s()
  stops = []
  vi.useRealTimers()
})
function kept(f: ReturnType<typeof fake>, retryMs = 1000) {
  const k = createKeptDraft(f.io, { retryMs })
  stops.push(() => {
    k.stop()
  })
  return k
}

describe('[CAP-TXN-SAVE] the kept draft: staged as made (J-D2)', () => {
  it('a step is staged once, its id the stage call’s, and the next one at the revision answered', async () => {
    const f = fake()
    const k = kept(f)
    expect(k.make(add('one'))).toBeNull()
    expect(k.make(add('two'))).toBeNull()
    await k.flush()
    const [a, b] = f.stages()
    expect(a?.body).not.toHaveProperty('draft_id')
    expect(a?.body).not.toHaveProperty('expected_revision')
    expect(b?.body).toMatchObject({ draft_id: 'd1', expected_revision: 1 })
    const ids = k.state.value.draft.steps.map((s) => s.id)
    expect(ids).toEqual([`${a?.body['request_id'] as string}.0`, `${b?.body['request_id'] as string}.0`])
    expect(f.stages()).toHaveLength(2)
    expect(k.state.value.revision).toBe(2)
  })

  it('a step whose stage fails stays in the draft, unstaged, said once, and is staged by the next flush', async () => {
    const f = fake()
    const k = kept(f)
    f.failNextStage()
    k.make(add('one'))
    await k.flush()
    expect(k.state.value.draft.steps).toHaveLength(1)
    expect(k.state.value.unstaged).toHaveLength(1)
    expect(k.state.value.problem).toBe(NOT_KEPT)
    await k.flush()
    expect(k.state.value.unstaged).toHaveLength(0)
    expect(k.state.value.problem).toBeNull()
    expect(f.stages()).toHaveLength(2)
  })

  it('an undo of a staged step stages its removal; of one never sent only drops it here; of one whose answer was lost sends it again, then its removal (S1078)', async () => {
    const f = fake(() => ({ last_save: 'not_saved' }))
    const k = kept(f)
    k.make(add('one'))
    await k.flush()
    const [first] = k.state.value.draft.steps
    expect(k.undoStep(first?.id ?? '')).toBeNull()
    await k.flush()
    expect(f.stages().at(-1)?.body['remove']).toEqual([first?.id])
    // S1078: a stage with no answer may be on the server: sent again (a repeat is answered once), then removed
    f.failNextStage()
    k.make(add('two'))
    await k.flush()
    const [second] = k.state.value.draft.steps
    const before = f.stages().length
    expect(k.undoStep(second?.id ?? '')).toBeNull()
    await k.flush()
    expect(f.stages()).toHaveLength(before + 2)
    expect(f.stages().at(-2)?.body['request_id']).toBe(f.stages().at(-3)?.body['request_id'])
    expect(f.stages().at(-1)?.body['remove']).toEqual([second?.id])
    expect(k.state.value.draft.steps).toEqual([])
    // never sent (made while a save's plan holds the draft): dropped here alone
    k.make(add('three'))
    await k.flush()
    await k.beginSave()
    k.make(add('four'))
    const four = k.state.value.draft.steps.at(-1)
    const sent = f.stages().length
    expect(k.undoStep(four?.id ?? '')).toBeNull()
    await k.settle()
    await k.flush()
    expect(f.stages()).toHaveLength(sent)
    expect(k.state.value.draft.steps.map((x) => x.label)).toEqual(['three'])
  })
})

describe('[CAP-TXN-SAVE] [INV-22] a save and its settle (owner, 2026-12-30)', () => {
  it('a save flushes first and names the draft at its revision; its steps are then locked', async () => {
    const f = fake()
    const k = kept(f)
    k.make(add('one'))
    const at = await k.beginSave()
    expect(at).toEqual({ draft_id: 'd1', expected_revision: 1 })
    const [s] = k.state.value.draft.steps
    expect(k.state.value.sent.has(s?.id ?? '')).toBe(true)
    expect(k.undoStep(s?.id ?? '')).toBe(LOCKED)
  })

  it('must not pass: a step made while the draft is proposed is staged into it; it waits for the settle', async () => {
    const f = fake(() => ({ last_save: 'not_saved' }))
    const k = kept(f)
    k.make(add('one'))
    await k.beginSave()
    k.make(add('two'))
    await k.flush()
    expect(f.stages()).toHaveLength(1)
    expect(k.state.value.unstaged).toHaveLength(1)
    await k.settle()
    expect(k.state.value.sent.size).toBe(0)
    await k.flush()
    expect(f.stages()).toHaveLength(2)
    expect(f.stages()[1]?.body).toMatchObject({ draft_id: 'd1', expected_revision: 2 })
    expect(k.state.value.draft.steps).toHaveLength(2)
  })

  it('a step waiting during a save raises the lost-edits flag (owner, 2026-12-30), cleared once it is kept', async () => {
    const f = fake(() => ({ last_save: 'not_saved' }))
    const k = kept(f)
    k.make(add('one'))
    await k.beginSave()
    expect(hasUnkeptEdits.value).toBe(false)
    k.make(add('two'))
    expect(hasUnkeptEdits.value).toBe(true)
    await k.settle()
    await k.flush()
    expect(hasUnkeptEdits.value).toBe(false)
  })

  it('saved: the sent steps leave; one made during the save stays and starts a new draft', async () => {
    const f = fake(() => ({ last_save: 'saved' }))
    const k = kept(f)
    k.make(add('one'))
    await k.beginSave()
    k.make(add('two'))
    await k.settle()
    await k.flush()
    expect(k.state.value.draft.steps.map((s) => s.label)).toEqual(['two'])
    expect(f.stages().at(-1)?.body).not.toHaveProperty('draft_id')
    expect(k.state.value.unstaged).toHaveLength(0)
  })

  it.each(['DRAFT_UNSETTLED', 'lost'])('must not pass: %s unlocks or removes a sent step', async (answer) => {
    const f = fake(() => answer)
    const k = kept(f, 60_000)
    k.make(add('one'))
    await k.beginSave()
    await k.settle()
    expect(k.state.value.draft.steps).toHaveLength(1)
    expect(k.state.value.sent.size).toBe(1)
  })

  it('a save still running is asked again after a pause, until the server can tell', async () => {
    vi.useFakeTimers()
    let answers = ['DRAFT_HELD', 'DRAFT_HELD']
    const f = fake(() => answers.shift() ?? { last_save: 'saved' })
    const k = kept(f, 1000)
    k.make(add('one'))
    await k.beginSave()
    await k.settle()
    expect(k.state.value.phase).toBe('checking')
    expect(k.state.value.sent.size).toBe(1)
    await vi.advanceTimersByTimeAsync(1000)
    await vi.advanceTimersByTimeAsync(1000)
    expect(k.state.value.draft.steps).toEqual([])
    expect(k.state.value.phase).toBe('ready')
    answers = []
  })

  it('cannot tell after a restart: the steps stay locked and the state says so', async () => {
    const f = fake(() => 'DRAFT_UNSETTLED')
    const k = kept(f)
    k.make(add('one'))
    await k.beginSave()
    await k.settle()
    expect(k.state.value.phase).toBe('unsettled')
  })
})

describe('[CAP-TXN-SAVE] must not pass: a save of a draft the server does not hold whole', () => {
  it('a step that is not kept refuses the save, and nothing is proposed or locked', async () => {
    const f = fake()
    const k = kept(f)
    f.failStages(true)
    k.make(add('one'))
    await expect(k.beginSave()).rejects.toThrow(NOT_KEPT)
    expect(k.state.value.sent.size).toBe(0)
    f.failStages(false)
    await expect(k.beginSave()).resolves.toEqual({ draft_id: 'd1', expected_revision: 1 })
  })
})

describe('[CAP-TXN-SAVE] read back on open (J-D2: the held outcome read first)', () => {
  it('a kept draft is read whole, then settled before its steps unlock', async () => {
    const f = fake(() => 'DRAFT_UNSETTLED')
    f.seed({
      id: '00000000-0000-4000-8000-000000000001.0',
      label: 'New',
      reached_off_screen: false,
      scope: null,
      action: ADD,
    } as unknown as StepAnswer)
    const k = kept(f)
    await k.load()
    expect(k.state.value.draft.steps).toHaveLength(1)
    expect(f.calls.map((c) => c.op)).toEqual(['settle'])
    expect(k.state.value.phase).toBe('unsettled')
    expect(k.state.value.sent.size).toBe(1)
  })

  it('a kept step this build cannot read: the draft is not used (Discard is the way out), nothing settled', async () => {
    const f = fake(() => ({ last_save: 'none' }))
    f.seed({
      id: '00000000-0000-4000-8000-000000000001.0',
      label: 'x',
      reached_off_screen: false,
      scope: null,
      action: { kind: 'newer' },
    } as unknown as StepAnswer)
    const k = kept(f)
    await k.load()
    expect(k.state.value.phase).toBe('unreadable')
    expect(k.state.value.problem).toBe(UNREADABLE)
    expect(k.state.value.draft.steps).toEqual([])
    expect(f.calls).toEqual([])
    expect(k.make(add('one'))).not.toBeNull()
  })

  it('no kept draft: nothing to settle, an empty draft', async () => {
    const f = fake()
    const k = kept(f)
    await k.load()
    expect(f.calls).toEqual([])
    expect(k.state.value.phase).toBe('ready')
  })

  it('a discard ends the draft on the server and here', async () => {
    const f = fake()
    const k = kept(f)
    k.make(add('one'))
    await k.flush()
    await k.discard()
    expect(f.calls.at(-1)?.op).toBe('discard')
    expect(k.state.value.draft.steps).toEqual([])
    expect(k.state.value.draftId).toBeNull()
  })

  it('while a save’s outcome is unknown, Discard drops only the steps not sent (R2-T6)', async () => {
    const f = fake(() => 'lost')
    const k = kept(f, 60_000)
    k.make(add('one'))
    await k.beginSave()
    k.make(add('two'))
    expect(k.dropUnsent()).toBe(1)
    expect(k.state.value.draft.steps.map((s) => s.label)).toEqual(['one'])
    expect(f.calls.some((c) => c.op === 'discard')).toBe(false)
  })
})

describe('[CAP-TXN-SAVE] [INV-22] fix round 1 (S1066): the verifier’s and the red team’s cases', () => {
  it('RT-B: the lost-edits flag is per workspace; one store clearing never clears another’s', async () => {
    const one = fake(() => ({ last_save: 'not_saved' }))
    const two = fake()
    const a = createKeptDraft(one.io, { key: 'ws-a' })
    const b = createKeptDraft(two.io, { key: 'ws-b' })
    stops.push(
      () => {
        a.stop()
      },
      () => {
        b.stop()
      },
    )
    a.make(add('one'))
    await a.beginSave()
    a.make(add('waits'))
    b.make(add('other'))
    await b.flush()
    expect(hasUnkeptEdits.value).toBe(true)
  })

  it('RT-A: an Undo whose remove is not kept yet keeps the flag up and says so', async () => {
    const f = fake()
    const k = kept(f)
    k.make(add('one'))
    await k.flush()
    f.failStages(true)
    const [s] = k.state.value.draft.steps
    k.undoStep(s?.id ?? '')
    await k.flush()
    expect(k.state.value.unkept).toBe(1)
    expect(k.state.value.problem).toBe(NOT_KEPT)
    expect(hasUnkeptEdits.value).toBe(true)
  })

  it('M1: a settle whose answer was lost is asked again with the same request id', async () => {
    vi.useFakeTimers()
    const answers: ({ last_save: string } | string)[] = ['lost', { last_save: 'saved' }]
    const f = fake(() => answers.shift() ?? { last_save: 'none' })
    const k = kept(f, 1000)
    k.make(add('one'))
    await k.beginSave()
    await k.settle()
    await vi.advanceTimersByTimeAsync(1000)
    const ids = f.calls.filter((c) => c.op === 'settle').map((c) => c.body['request_id'])
    expect(ids).toHaveLength(2)
    expect(ids[1]).toBe(ids[0])
    expect(k.state.value.draft.steps).toEqual([])
  })

  it('M5: a stage refused DRAFT_PROPOSED keeps its step and asks the server what became of the plan', async () => {
    const f = fake(() => ({ last_save: 'not_saved' }))
    const k = kept(f)
    k.make(add('one'))
    await k.flush()
    const io = f.io as { stage: KeptIO['stage'] }
    const real = io.stage
    io.stage = () => Promise.reject(refusal('DRAFT_PROPOSED'))
    k.make(add('two'))
    await k.flush()
    expect(f.calls.some((c) => c.op === 'settle')).toBe(true) // asked at once, by the store itself
    expect(k.state.value.problem).not.toBe(NOT_KEPT)
    io.stage = real
    await k.settle()
    await k.flush()
    expect(k.state.value.draft.steps.map((s) => s.label)).toEqual(['one', 'two'])
    expect(k.state.value.unstaged).toEqual([])
  })

  it('M6, RT-D: the draft ended in another window: the sent steps leave said so, never "saved"; S1078 fix rounds 2 and 3 (the owner’s "1", then "2"): a step made meanwhile leaves too, said so, and the store stops', async () => {
    const f = fake(() => 'DRAFT_UNKNOWN')
    const k = kept(f)
    k.make(add('sent'))
    await k.beginSave()
    k.make(add('meanwhile'))
    const stages = f.stages().length
    await k.settle()
    expect(k.state.value.problem).toBe(endedWords('elsewhere', 1))
    expect(k.state.value.phase).toBe('ended') // fix round 3 (the owner's "2"): the dead stop
    expect(k.state.value.draft.steps).toEqual([])
    expect(f.stages()).toHaveLength(stages) // nothing staged into a new draft
    expect(k.state.value.unstaged).toEqual([])
  })

  it('RT-E, V4: a read that fails on open is asked again, and nothing is made meanwhile', async () => {
    vi.useFakeTimers()
    const f = fake()
    let failing = true
    const io = f.io as { get: KeptIO['get'] }
    const real = io.get
    io.get = (c) => (failing ? Promise.reject(new TypeError('lost')) : real(c))
    const k = kept(f, 1000)
    await k.load()
    expect(k.state.value.phase).toBe('loading')
    expect(k.state.value.problem).toBe(READ_FAILED)
    expect(k.make(add('one'))).toBe(READ_FAILED)
    expect(f.stages()).toHaveLength(0)
    failing = false
    await vi.advanceTimersByTimeAsync(1000)
    expect(k.state.value.phase).toBe('ready')
    expect(k.state.value.problem).toBeNull()
  })

  it.each([
    ['DRAFT_UNREADABLE', 'unreadable', UNREADABLE],
    ['REQUEST_ID_REUSED', 'unsettled', CHECK_FAILED],
    ['INTERNAL', 'unsettled', CHECK_FAILED],
  ])('V6, RT-H: a settle refused for good (%s) stops asking and says so', async (code, phase, words) => {
    vi.useFakeTimers()
    const f = fake(() => code)
    const k = kept(f, 1000)
    k.make(add('one'))
    await k.beginSave()
    await k.settle()
    await vi.advanceTimersByTimeAsync(5000)
    expect(f.calls.filter((c) => c.op === 'settle')).toHaveLength(1)
    expect(k.state.value.phase).toBe(phase)
    expect(k.state.value.problem).toBe(words)
    expect(k.state.value.sent.size).toBe(1)
  })

  it('V1: ensureSettled asks only while steps are locked', async () => {
    const f = fake(() => ({ last_save: 'not_saved' }))
    const k = kept(f)
    k.make(add('one'))
    await k.flush()
    k.ensureSettled()
    await k.flush()
    expect(f.calls.some((c) => c.op === 'settle')).toBe(false)
    await k.beginSave()
    k.ensureSettled()
    await k.settle()
    expect(f.calls.filter((c) => c.op === 'settle')).toHaveLength(1)
    expect(k.state.value.sent.size).toBe(0)
  })
})

describe('[CAP-TXN-SAVE] round 2: a settle asked again later', () => {
  const settles = (f: ReturnType<typeof fake>) => f.calls.filter((c) => c.op === 'settle').length

  it('V2-4: must not pass: a retry armed before a settle that succeeded fires during the next plan’s review', async () => {
    vi.useFakeTimers()
    const answers: ({ last_save: string } | string)[] = ['lost', { last_save: 'not_saved' }]
    const f = fake(() => answers.shift() ?? { last_save: 'not_saved' })
    const k = kept(f, 1000)
    k.make(add('one'))
    await k.beginSave() // plan 1, its review closed with Esc
    await k.settle() // the answer is lost: asked again in 1 s
    expect(k.state.value.phase).toBe('checking')
    k.ensureSettled() // ⌘S meanwhile: asked now, and answered
    await vi.advanceTimersByTimeAsync(0)
    expect(k.state.value.sent.size).toBe(0)
    const answered = settles(f)
    await vi.advanceTimersByTimeAsync(5000)
    expect(settles(f)).toBe(answered) // nothing left to ask
    await k.beginSave() // plan 2: its review is on screen
    const before = settles(f)
    await vi.advanceTimersByTimeAsync(5000)
    expect(settles(f)).toBe(before) // plan 2 is never let go by plan 1's retry
    expect(k.state.value.sent.size).toBe(1)
  })

  it('V2-4: a retry for the plan still locked still asks again (only a later plan or ask clears it)', async () => {
    vi.useFakeTimers()
    const f = fake(() => 'DRAFT_HELD')
    const k = kept(f, 1000)
    k.make(add('one'))
    await k.beginSave()
    await k.settle() // a save runs: asked again in 1 s
    const before = settles(f)
    await vi.advanceTimersByTimeAsync(1000)
    expect(settles(f)).toBe(before + 1) // the wait asks again while the plan is the same
  })

  it('MU5: after a settle is answered, the next lost answer waits the first step again, never a doubled wait', async () => {
    vi.useFakeTimers()
    const answers: ({ last_save: string } | string)[] = ['lost', 'lost', { last_save: 'not_saved' }, 'lost']
    const f = fake(() => answers.shift() ?? { last_save: 'not_saved' })
    const k = kept(f, 1000)
    k.make(add('one'))
    await k.beginSave()
    await k.settle() // lost: 1 s
    await vi.advanceTimersByTimeAsync(1000) // lost again: 2 s
    await vi.advanceTimersByTimeAsync(2000) // answered
    expect(k.state.value.sent.size).toBe(0)
    await k.beginSave()
    await k.settle() // lost: 1 s again (the doubling starts over)
    const before = settles(f)
    await vi.advanceTimersByTimeAsync(1000)
    expect(settles(f)).toBe(before + 1)
  })
})
