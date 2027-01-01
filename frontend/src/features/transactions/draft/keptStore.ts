// The window's kept draft (S1066, A-transactions TS18; J-D2, owner: "Keep it on disk (Recommended)"; B.2.2 "Staged and
// kept drafts", B.2.3 "Saving" and "The lifetime rule"; owner, 2026-12-30: "Settle from this run's proof (Rec.)"):
// the draft model (`draft.ts`) kept in step with the sidecar's draft (`transactions.drafts.*`).
// - **Staged as made.** Each step the user makes is one stage call, its `request_id` the step's own id less its `.0`
//   (the server gives a step the id `<request_id>.<n>`, S1012), sent in the order made, one at a time, at the revision
//   the last answer gave; a step's Undo is a stage that removes its id (its own request id). A call that fails keeps
//   its step here, unstaged, says so once (`NOT_KEPT`), and is sent again with the same request id by the next flush
//   (a repeat the server answers once). `DRAFT_STALE` (a second tab) and `DRAFT_UNKNOWN` (the draft ended elsewhere)
//   read the draft again; the steps not yet staged stay.
// - **A save.** `beginSave` flushes, then names the draft at its revision; every step is then *sent*: locked (the
//   rows read-only, an Undo refused, `LOCKED`). A proposed draft takes no stage (owner's policy A), so a step made
//   meanwhile waits here, unstaged (the lost-edits flag is up meanwhile: a closed window says so at the next start).
// - **The settle** (`transactions.drafts.settle`, the server's proof from this run's plan store, never the window's
//   memory): `none` or `not_saved` unlocks the sent steps; `saved` removes them (a proposed draft took no stage after
//   its plan, so they are all the draft held) and the steps made meanwhile start a new draft; `DRAFT_HELD` (a save
//   runs now) and any answer that is not the server's (a lost connection) keep them locked and ask again after a
//   pause, the lost answer with the same request id; `DRAFT_UNSETTLED` (this run cannot tell) keeps them locked for
//   good: Discard… is the way out (the owner's accepted cost).
// - **Read back on open** (`load`): every page of the kept draft, each step decoded whole (`decodeStep`), then the
//   settle before any step unlocks or leaves ("the held outcome read first").
// - **Discard… waits its turn** (S1078, BL-1199; EP-33: one request at a time per draft, the server asked again, never
//   inferred): while it runs no call starts and a step, an Undo or a save is refused (`DISCARDING`); it waits for the
//   stage (or settle) in flight, then ends the draft the server holds. With no draft id after that (the first stage's
//   answer lost), the first stage is sent again with its own request id: the server answers a repeat with its first
//   answer, the draft's id, in the creation turn behind a create still under way (a read of the draft takes no turn,
//   so it could run before that create). `DRAFTS_FULL` says the create is in no open draft: nothing to end. Any other
//   failure refuses the discard and keeps the draft here.
// One store per workspace for the window's life (`keptDraftFor`), so a save's settle and the steps made during it
// outlive the page (leaving never asks, J-D2). Memory: the steps and the calls not yet answered (INV-10).
import { shallowRef, type ShallowRef } from 'vue'

import { AppError, isServerCode } from '../../../api/errors'
import { newRequestId } from '../../../api/requestId'
import type {
  DiscardDraft,
  DraftAnswer,
  DraftDiscarded,
  DraftSettled,
  SettleDraft,
  StageDraft,
  Staged,
} from '../../../api/schemas'
import { setUnkeptEdits } from '../../../components/app/useUnsavedGuard'
import { undo, type Draft, type DraftStep, type Made } from './draft'
import { decodeStep, encodeStep } from './encode'

/** The calls the store makes (the API in the app, a fake in tests). */
export interface KeptIO {
  get(cursor: string | null): Promise<DraftAnswer>
  stage(body: StageDraft): Promise<Staged>
  settle(body: SettleDraft): Promise<DraftSettled>
  discard(body: DiscardDraft): Promise<DraftDiscarded>
}

export const LOCKED = 'This row is being saved.'
export const NOT_KEPT =
  'A change to your draft is not kept on this computer yet. Finzytrack tries again with your next change.'
export const READ_FAILED = 'Could not read your kept draft. Finzytrack tries again.'
export const CHECK_FAILED =
  'Finzytrack could not check your last save. Check Activity, then discard the draft and make the changes again.'
/** S1078 fix round 2 (RT2-1, Q-a; the owner's "1: Drop and say so (Recommended)", 2027-01-01): the server no longer
 * holds the window's draft. `here`: it answered this window's own Discard (whose answer had been lost); `elsewhere`:
 * another window ended it (discarded or saved); `unknown`: no answer says which. `n`: the changes made here that the
 * server never confirmed, dropped. */
export function endedWords(by: 'here' | 'elsewhere' | 'unknown', n: number): string {
  const count = `${String(n)} ${n === 1 ? 'change' : 'changes'}`
  if (by === 'here')
    return n === 0
      ? 'Your draft was discarded: your last Discard went through.'
      : `Your draft was discarded: your last Discard went through. ${count} made since then ${n === 1 ? 'was' : 'were'} not kept. Make ${n === 1 ? 'it' : 'them'} again if needed.`
  const lead = by === 'elsewhere' ? 'Your draft was ended in another window.' : 'Your draft has ended.'
  return n === 0
    ? `${lead} Check Activity.`
    : `${lead} ${count} made here could not be confirmed and ${n === 1 ? 'was' : 'were'} not kept. Check Activity, then make ${n === 1 ? 'it' : 'them'} again if needed.`
}
/** The window's words for a draft the server no longer holds (the page shows them as a toast too). */
export const isEndedWords = (p: string | null): boolean =>
  p !== null &&
  (p.startsWith('Your draft was discarded:') ||
    p.startsWith('Your draft was ended') ||
    p.startsWith('Your draft has ended'))
/** The refusals the server gives only after it looked for a repeat of the call (`sessions.create`, `_stage`'s
 * `answer_of`, `_check_removes`, `TooLarge` in `_apply`): a call refused so was never applied, however often it was
 * sent before (fix round 2, V2-1). */
const AFTER_REPEAT: ReadonlySet<string> = new Set(['DRAFT_TOO_LARGE', 'VALIDATION_FAILED', 'DRAFTS_FULL'])
export const UNREADABLE = 'Your kept draft cannot be read by this version of Finzytrack. Discard it to start again.'
export const DISCARDING = 'Finzytrack is discarding your draft.'
const NOTHING_TO_SAVE = 'The draft has no changes to save.'

type KeptPhase = 'loading' | 'checking' | 'ready' | 'unsettled' | 'unreadable'

export interface KeptState {
  readonly phase: KeptPhase
  readonly draftId: string | null
  readonly revision: number | null
  readonly draft: Draft
  /** The steps a plan was made of (locked until the settle). */
  readonly sent: ReadonlySet<string>
  /** The steps made here and not yet staged, in order. */
  readonly unstaged: readonly string[]
  /** Calls not yet answered (steps made and Undos), each a change the disk does not hold yet. */
  readonly unkept: number
  readonly problem: string | null
  /** A discard waits for its turn or its answer (S1078): nothing else changes the draft meanwhile. */
  readonly discarding: boolean
  /** Changes sent with no answer (fix round 2, RT2-2): each may be on the server, so what became of the draft is not
   * known here. */
  readonly unconfirmed: number
}

type Call =
  /** `unsure`: sent, and no answer came (a lost connection, not a refusal): it may be on the server, so it is sent
   * again, never dropped here alone (S1078). Only the first call can be: calls go one at a time and stop at a failure. */
  | { readonly kind: 'append'; readonly step: DraftStep; readonly rid: string; readonly unsure?: true }
  | { readonly kind: 'remove'; readonly stepId: string; readonly rid: string }

export interface KeptDraft {
  readonly state: Readonly<ShallowRef<KeptState>>
  /** Reads the kept draft back and settles it (J-D2). */
  load(): Promise<void>
  /** A step made by `build` with the id it is given; the refusal's words, or null. */
  make(build: (draft: Draft, id: string) => Made): string | null
  /** A step's own Undo (and ⌘Z on the last): the refusal's words, or null. */
  undoStep(id: string): string | null
  /** Every call not yet answered sent, in order (stops at the first that fails, or while the draft is locked). */
  flush(): Promise<void>
  /** Before a propose: flushed, then the draft at its revision, its steps locked. Throws `SaveRefused`. */
  beginSave(): Promise<{ readonly draft_id: string; readonly expected_revision: number }>
  /** What became of the plan, from the server (the module's comment). */
  settle(): Promise<void>
  /** A page opened, or a save's flow ended while its page was gone: settle when steps are locked (round 1, V1). */
  ensureSettled(): void
  /** Discard… : after the call in flight, the draft the server holds ended there and here; its answer's `last_save`.
   * A second call while one runs is that one. Throws when the server could not be reached (the draft stays). */
  discard(): Promise<DraftDiscarded['last_save']>
  /** Discard… while a save's outcome is unknown (R2-T6): only the steps not sent leave; how many. */
  dropUnsent(): number
  stop(): void
}

export class SaveRefused extends Error {}

const EMPTY: KeptState = {
  phase: 'ready',
  draftId: null,
  revision: null,
  draft: { steps: [], bases: new Map() },
  sent: new Set(),
  unstaged: [],
  unkept: 0,
  problem: null,
  discarding: false,
  unconfirmed: 0,
}

const without = (d: Draft, ids: ReadonlySet<string>): Draft => ({
  steps: d.steps.filter((s) => !ids.has(s.id)),
  bases: d.bases,
})

const codeOf = (e: unknown): string | null => (e instanceof AppError ? e.code : null)

export function createKeptDraft(
  io: KeptIO,
  options: {
    readonly retryMs?: number
    readonly newId?: () => string
    /** The workspace: the lost-edits flag is per workspace (round 1, V3, RT-B). */
    readonly key?: string
  } = {},
): KeptDraft {
  const retryMs = options.retryMs ?? 1000
  const newId = options.newId ?? newRequestId
  const flagKey = options.key ?? 'transactions'
  const MAX_WAIT_MS = 30_000
  let tries = 0
  const state = shallowRef<KeptState>(EMPTY)
  let calls: Call[] = []
  let inFlight: Call | null = null
  let flushing: Promise<void> | null = null
  let settling: Promise<void> | null = null
  let settleRid: string | null = null
  let timer: ReturnType<typeof setTimeout> | undefined
  let stopped = false
  let ending: Promise<DraftDiscarded['last_save']> | null = null
  /** Fix round 1 (RT1-2; EP-33): the discard of a draft keeps its request id until it is answered, so a retry after
   * a lost answer is the same call, which the server answers from the ending call it kept. */
  let discardOf: { readonly draftId: string; readonly rid: string } | null = null

  const set = (patch: Partial<KeptState>): void => {
    const next = { ...state.value, ...patch }
    const inDraft = new Set(next.draft.steps.map((x) => x.id))
    // a step undone whose stage is sent again before its removal (S1078) is not a step of the draft
    const unstaged = calls.flatMap((c) => (c.kind === 'append' && inDraft.has(c.step.id) ? [c.step.id] : []))
    const unconfirmed = calls.filter((c) => c.kind === 'append' && c.unsure === true).length
    state.value = { ...next, unstaged, unkept: calls.length, unconfirmed }
    setUnkeptEdits(flagKey, calls.length > 0) // an Undo not kept counts too (round 1, RT-A)
  }
  const locked = (): boolean => state.value.sent.size > 0 || state.value.phase !== 'ready' || ending !== null

  async function send(call: Call): Promise<void> {
    const s = state.value
    const at = s.draftId === null ? {} : { draft_id: s.draftId, expected_revision: s.revision }
    if (call.kind === 'append') {
      const encoded = encodeStep(call.step)
      if (!encoded.ok) throw new SaveRefused(encoded.why)
      const answer = await io.stage({ request_id: call.rid, ...at, append: [encoded.input], remove: [] })
      set({ draftId: answer.draft_id, revision: answer.revision })
    } else {
      if (s.draftId === null) return // never staged: nothing to remove
      const answer = await io.stage({ request_id: call.rid, ...at, append: [], remove: [call.stepId] })
      set({ revision: answer.revision })
    }
  }

  async function runCalls(): Promise<void> {
    while (calls.length > 0 && !locked() && !stopped) {
      const call = calls[0] as Call
      inFlight = call
      try {
        await send(call)
        calls = calls.slice(1)
        set(state.value.problem === NOT_KEPT ? { problem: null } : {})
      } catch (e) {
        const code = codeOf(e)
        if (code === 'DRAFT_STALE') {
          await reread()
          continue
        }
        if (code === 'DRAFT_UNKNOWN') {
          await ended() // fix round 2 (RT2-1): nothing of this window's goes into another draft
          return
        }
        if (code === 'DRAFT_PROPOSED') {
          set({ sent: new Set(state.value.draft.steps.filter((x) => !isUnstaged(x.id)).map((x) => x.id)) })
          void settle()
          return
        }
        // no answer (not the server's refusal, nor one refused before it was sent): it may have been applied
        if (call.kind === 'append' && !(e instanceof SaveRefused) && !(e instanceof AppError && isServerCode(e.code)))
          calls = calls.map((c) => (c === call ? { ...call, unsure: true } : c))
        // fix round 2 (V2-1): a refusal given after the server looked for a repeat proves it was never applied
        else if (call.kind === 'append' && code !== null && AFTER_REPEAT.has(code))
          calls = calls.map((c) => (c === call ? { kind: 'append', step: call.step, rid: call.rid } : c))
        set({ problem: NOT_KEPT })
        return
      } finally {
        inFlight = null
      }
    }
  }

  const isUnstaged = (id: string): boolean => calls.some((c) => c.kind === 'append' && c.step.id === id)

  function flush(): Promise<void> {
    flushing ??= runCalls().finally(() => {
      flushing = null
    })
    return flushing
  }

  /** The server's draft read whole, with the steps not yet staged after it (a second tab, or a draft ended there). */
  async function read(): Promise<{ draftId: string | null; revision: number | null; steps: DraftStep[] } | null> {
    const steps: DraftStep[] = []
    let cursor: string | null = null
    let first: DraftAnswer['draft'] = null
    for (;;) {
      const answer = await io.get(cursor)
      if (answer.draft === null) {
        if (answer.damaged.length > 0) {
          set({ phase: 'unreadable', draftId: answer.damaged[0] ?? null, problem: UNREADABLE })
          return null
        }
        return { draftId: null, revision: null, steps }
      }
      first ??= answer.draft
      for (const item of answer.draft.steps.items) {
        const decoded = decodeStep(item)
        if (!decoded.ok) {
          set({ phase: 'unreadable', draftId: answer.draft.draft_id, problem: UNREADABLE })
          return null
        }
        steps.push(decoded.step)
      }
      cursor = answer.draft.steps.next_cursor ?? null
      if (cursor === null) return { draftId: first.draft_id, revision: first.revision, steps }
    }
  }

  async function reread(): Promise<void> {
    const got = await read()
    if (got === null) return
    // fix round 1 (RT1-1): only the steps still in the window's draft stay; an append whose step was undone leaves
    // with its removal. The `DRAFT_STALE` that brought this read proves the first call was not applied (the server
    // answers a repeat before it checks the revision), and the calls behind it were never sent, so no call is unsure
    // any more. (`DRAFT_UNKNOWN` proves nothing of the kind: an applied call's draft may have ended since; `ended`.)
    const mine = new Set(state.value.draft.steps.map((x) => x.id))
    const held = new Set(got.steps.map((s) => s.id))
    calls = calls.flatMap((c): Call[] => {
      if (c.kind === 'remove') return held.has(c.stepId) ? [c] : []
      return mine.has(c.step.id) ? [{ kind: 'append', step: c.step, rid: c.rid }] : []
    })
    const local = calls.flatMap((c) => (c.kind === 'append' ? [c.step] : []))
    set({
      draftId: got.draftId,
      revision: got.revision,
      draft: { steps: [...got.steps, ...local], bases: state.value.draft.bases },
      problem: null,
    })
  }

  async function load(): Promise<void> {
    set({ phase: 'loading' })
    let got: Awaited<ReturnType<typeof read>>
    try {
      got = await read()
    } catch {
      // round 1 (V4, RT-E): never "no draft": still loading (no step is made, nothing created), asked again later
      set({ problem: READ_FAILED })
      clearTimeout(timer)
      if (!stopped) timer = setTimeout(() => void load(), backoff())
      return
    }
    tries = 0
    if (state.value.problem === READ_FAILED) set({ problem: null })
    if (got === null) return
    const sent = new Set(got.steps.map((s) => s.id))
    set({
      draftId: got.draftId,
      revision: got.revision,
      draft: { steps: got.steps, bases: new Map() },
      sent,
      phase: sent.size > 0 ? 'checking' : 'ready',
    })
    if (sent.size > 0) await settle()
  }

  /** The next wait after an answer that was not the server's: doubling from `retryMs`, at most 30 s. */
  function backoff(): number {
    tries += 1
    return Math.min(retryMs * 2 ** (tries - 1), MAX_WAIT_MS)
  }

  function later(ms = retryMs): void {
    clearTimeout(timer)
    if (stopped) return
    timer = setTimeout(() => {
      void settle()
    }, ms)
  }

  async function ask(): Promise<void> {
    // round 2 (V2-4): this ask supersedes a retry armed by an earlier one (it arms its own when needed), so no retry
    // outlives the ask it was for: every way a draft unlocks for a new plan passes through an ask (or a discard)
    clearTimeout(timer)
    const draftId = state.value.draftId
    if (draftId === null) {
      set({ sent: new Set(), phase: 'ready' })
      return
    }
    settleRid ??= newId()
    let answer: DraftSettled
    try {
      answer = await io.settle({ request_id: settleRid, draft_id: draftId })
    } catch (e) {
      const code = codeOf(e)
      if (code === 'DRAFT_HELD') {
        settleRid = null // refused, nothing kept: the next ask is a new call
        set({ phase: 'checking' })
        later()
      } else if (code === 'DRAFT_UNSETTLED') {
        settleRid = null
        set({
          phase: 'unsettled',
          sent: new Set(state.value.draft.steps.filter((s) => !isUnstaged(s.id)).map((s) => s.id)),
        })
      } else if (code === 'DRAFT_UNKNOWN') {
        // round 1 (RT-D): another window ended the draft; what became of the sent steps is not this window's to tell.
        // Fix round 2 (the owner's "1"): they leave with every change made here meanwhile, said so; none is staged
        // into another draft
        settleRid = null
        await ended()
      } else if (code === 'DRAFT_UNREADABLE') {
        settleRid = null
        set({ phase: 'unreadable', problem: UNREADABLE })
      } else if (e instanceof AppError && isServerCode(e.code) && !e.retryable) {
        // round 1 (V6, RT-H): refused for good (a reused request id, an internal error): say so, keep the steps locked
        settleRid = null
        set({ phase: 'unsettled', problem: CHECK_FAILED })
      } else {
        set({ phase: 'checking' }) // no answer about the plan: the same call again later (a repeat is answered once)
        later(backoff())
      }
      return
    }
    settleRid = null
    tries = 0
    if (answer.last_save === 'saved') {
      set({
        draft: without(state.value.draft, state.value.sent),
        draftId: null,
        revision: null,
        sent: new Set(),
        phase: 'ready',
      })
    } else {
      set({ revision: answer.revision ?? state.value.revision, sent: new Set(), phase: 'ready' })
    }
    await flush()
  }

  /** Fix round 2 (RT2-1, Q-a; the owner's "1: Drop and say so (Recommended)", 2027-01-01): the server says it no longer
   * holds the window's draft (`DRAFT_UNKNOWN` to one of its calls). Every change it never confirmed (a stage with no
   * answer, a step not yet sent) is dropped, as are the confirmed ones (the draft they were in has ended): nothing is
   * staged into another draft. A Discard of this draft whose answer was lost is asked again (its own request id):
   * answered, the draft ended by it. The window then shows the server's draft, if it holds one, and says what
   * happened. */
  async function ended(): Promise<void> {
    const gone = state.value.draftId
    const mine = new Set(state.value.draft.steps.map((x) => x.id))
    const n = calls.filter((c) => c.kind === 'append' && mine.has(c.step.id)).length
    let by: 'here' | 'elsewhere' | 'unknown' = 'elsewhere'
    if (discardOf !== null && discardOf.draftId === gone) {
      try {
        await io.discard({ request_id: discardOf.rid, draft_id: gone })
        by = 'here'
      } catch (e) {
        by = codeOf(e) === 'DRAFT_UNKNOWN' ? 'elsewhere' : 'unknown'
      }
      discardOf = null
    }
    calls = []
    let got: Awaited<ReturnType<typeof read>> = { draftId: null, revision: null, steps: [] }
    try {
      got = await read()
    } catch {
      // not read: nothing shown of it; the next change or page open reads it again
    }
    if (got === null) return // a damaged draft: `read` says so (the bar's Discard… is its way out)
    set({
      draftId: got.draftId,
      revision: got.revision,
      draft: { steps: got.steps, bases: state.value.draft.bases },
      sent: new Set(),
      phase: 'ready',
      problem: endedWords(by, n),
    })
  }

  /** The discard's turn (the module's comment): what is in flight answered first, then the server's draft ended. */
  async function end(): Promise<DraftDiscarded['last_save']> {
    set({ discarding: true })
    const asked = state.value.draftId
    // one request at a time: no call starts now (`locked`), so this waits only for those already sent
    while (flushing !== null || settling !== null)
      await (flushing ?? settling)?.then(
        () => undefined,
        () => undefined, // a failed read after a stale stage: the discard still asks the server below
      )
    if (asked !== null && state.value.draftId !== asked) {
      // fix round 2: the draft the user asked to discard ended meanwhile (`ended`); a draft the server holds now is
      // another window's, never this Discard's
      discardOf = null
      calls = []
      clearTimeout(timer)
      set({ ...EMPTY })
      return 'unknown'
    }
    // fix round 2 (RT2-2): a first stage with no answer may have been applied into a draft another window then saved
    const repeated = state.value.draftId === null && calls.some((c) => c.kind === 'append' && c.unsure === true)
    const draftId = state.value.draftId ?? (await firstDraft())
    let last: DraftDiscarded['last_save'] = 'none'
    if (draftId !== null) {
      if (discardOf?.draftId !== draftId) discardOf = { draftId, rid: newId() }
      try {
        last = (await io.discard({ request_id: discardOf.rid, draft_id: draftId })).last_save
      } catch (e) {
        // fix round 1 (RT1-3): the server holds no draft of the window by that id (ended in another window, or by a
        // save there): nothing is left to end here; whether its steps were saved is not this window's to tell
        if (codeOf(e) !== 'DRAFT_UNKNOWN') throw e
        last = 'unknown'
      }
    }
    discardOf = null
    calls = []
    clearTimeout(timer)
    set({ ...EMPTY })
    return repeated ? 'unknown' : last
  }

  /** The draft the window's first stage made, by that stage's repeat (its own request id), or null when it made
   * none: never sent, or answered by a refusal (fix round 1, F1: a refusal applied nothing, so only a stage with no
   * answer is asked again), or `DRAFTS_FULL` (the create is in no open draft of the window). A repeat whose draft
   * ended meanwhile is a new create (`sessions.create` answers a repeat only from an open draft): the draft it makes
   * is ended by this same discard. */
  async function firstDraft(): Promise<string | null> {
    const first = calls.find((c): c is Extract<Call, { kind: 'append' }> => c.kind === 'append')
    if (first?.unsure !== true) return null
    const encoded = encodeStep(first.step)
    if (!encoded.ok) return null
    try {
      return (await io.stage({ request_id: first.rid, append: [encoded.input], remove: [] })).draft_id
    } catch (e) {
      if (codeOf(e) === 'DRAFTS_FULL') return null
      throw e
    }
  }

  function settle(): Promise<void> {
    settling ??= ask().finally(() => {
      settling = null
    })
    return settling
  }

  return {
    state,
    load,
    flush,
    settle,
    ensureSettled() {
      const phase = state.value.phase
      if (state.value.sent.size > 0 && (phase === 'ready' || phase === 'checking')) void settle()
    },
    make(build) {
      if (ending !== null) return DISCARDING
      if (state.value.phase === 'loading' || state.value.phase === 'unreadable') return state.value.problem ?? LOCKED
      const id = `${newId()}.0`
      const made = build(state.value.draft, id)
      if (!made.ok) return made.why
      calls = [...calls, { kind: 'append', step: made.draft.steps.at(-1) as DraftStep, rid: id.slice(0, -2) }]
      set({ draft: made.draft })
      if (!locked()) void flush()
      return null
    },
    undoStep(id) {
      if (ending !== null) return DISCARDING
      if (state.value.sent.has(id)) return LOCKED
      const made = undo(state.value.draft, id)
      if (!made.ok) return made.why
      const pending = calls.find((c): c is Extract<Call, { kind: 'append' }> => c.kind === 'append' && c.step.id === id)
      // S1078: a stage sent whose answer never came may be on the server: it is sent again (a repeat answered once),
      // then removed, as one in flight is; only a stage never sent is dropped here alone
      if (pending !== undefined && pending !== inFlight && pending.unsure !== true)
        calls = calls.filter((c) => c !== pending)
      else calls = [...calls, { kind: 'remove', stepId: id, rid: newId() }]
      set({ draft: made.draft })
      if (!locked()) void flush()
      return null
    },
    async beginSave() {
      if (state.value.discarding) throw new SaveRefused(DISCARDING)
      await flush()
      const s = state.value
      if (s.discarding) throw new SaveRefused(DISCARDING) // a discard began while the flush waited
      if (locked()) throw new SaveRefused(LOCKED)
      if (calls.length > 0) throw new SaveRefused(s.problem ?? NOT_KEPT)
      if (s.draftId === null || s.revision === null || s.draft.steps.length === 0)
        throw new SaveRefused(NOTHING_TO_SAVE)
      set({ sent: new Set(s.draft.steps.map((x) => x.id)) })
      return { draft_id: s.draftId, expected_revision: s.revision }
    },
    discard() {
      ending ??= end().finally(() => {
        ending = null
        if (state.value.discarding) set({ discarding: false })
        if (!locked()) void flush() // refused: the calls kept here go on
      })
      return ending
    },
    dropUnsent() {
      const drop = calls.filter((c): c is Extract<Call, { kind: 'append' }> => c.kind === 'append' && c !== inFlight)
      const ids = new Set(drop.map((c) => c.step.id))
      calls = calls.filter((c) => !(c.kind === 'append' && ids.has(c.step.id)))
      set({ draft: without(state.value.draft, ids) })
      return ids.size
    },
    stop() {
      stopped = true
      clearTimeout(timer)
      setUnkeptEdits(flagKey, false)
    },
  }
}
