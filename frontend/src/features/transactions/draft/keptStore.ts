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
export const SETTLED_ELSEWHERE =
  'Your draft was settled in another window, so Finzytrack cannot tell here whether the steps it sent were saved. ' +
  'Check Activity.'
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
}

type Call =
  | { readonly kind: 'append'; readonly step: DraftStep; readonly rid: string }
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
  /** The request ids of the stages sent whose answer never came (a lost connection, not a refusal): each may be on the
   * server, so it is sent again, never dropped here alone (S1078). */
  const unsure = new Set<string>()
  let flushing: Promise<void> | null = null
  let settling: Promise<void> | null = null
  let settleRid: string | null = null
  let timer: ReturnType<typeof setTimeout> | undefined
  let stopped = false
  let ending: Promise<DraftDiscarded['last_save']> | null = null

  const set = (patch: Partial<KeptState>): void => {
    const next = { ...state.value, ...patch }
    const inDraft = new Set(next.draft.steps.map((x) => x.id))
    // a step undone whose stage is sent again before its removal (S1078) is not a step of the draft
    const unstaged = calls.flatMap((c) => (c.kind === 'append' && inDraft.has(c.step.id) ? [c.step.id] : []))
    state.value = { ...next, unstaged, unkept: calls.length }
    setUnkeptEdits(flagKey, calls.length > 0) // an Undo not kept counts too (round 1, RT-A)
    const live = new Set(calls.map((c) => c.rid))
    for (const rid of unsure) if (!live.has(rid)) unsure.delete(rid) // INV-10: only the calls still held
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
        if (code === 'DRAFT_STALE' || code === 'DRAFT_UNKNOWN') {
          await reread()
          continue
        }
        if (code === 'DRAFT_PROPOSED') {
          set({ sent: new Set(state.value.draft.steps.filter((x) => !isUnstaged(x.id)).map((x) => x.id)) })
          void settle()
          return
        }
        // no answer (not the server's refusal, nor one refused before it was sent): it may have been applied
        if (!(e instanceof SaveRefused) && !(e instanceof AppError && isServerCode(e.code))) unsure.add(call.rid)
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
    const local = calls.flatMap((c) => (c.kind === 'append' ? [c.step] : []))
    const held = new Set(got.steps.map((s) => s.id))
    calls = calls.filter((c) => c.kind === 'append' || held.has(c.stepId))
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
        // They leave this window, said so; the steps made meanwhile were never in the plan: kept, staged anew.
        settleRid = null
        set({
          draft: without(state.value.draft, state.value.sent),
          draftId: null,
          revision: null,
          sent: new Set(),
          phase: 'ready',
          problem: SETTLED_ELSEWHERE,
        })
        await flush()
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

  /** The discard's turn (the module's comment): what is in flight answered first, then the server's draft ended. */
  async function end(): Promise<DraftDiscarded['last_save']> {
    set({ discarding: true })
    // one request at a time: no call starts now (`locked`), so this waits only for those already sent
    while (flushing !== null || settling !== null)
      await (flushing ?? settling)?.then(
        () => undefined,
        () => undefined, // a failed read after a stale stage: the discard still asks the server below
      )
    const draftId = state.value.draftId ?? (await firstDraft())
    let last: DraftDiscarded['last_save'] = 'none'
    if (draftId !== null) last = (await io.discard({ request_id: newId(), draft_id: draftId })).last_save
    calls = []
    clearTimeout(timer)
    set({ ...EMPTY })
    return last
  }

  /** The draft the window's first stage made, by that stage's repeat (its own request id), or null when it made
   * none: never sent (it does not encode), or `DRAFTS_FULL` (the create is in no open draft of the window). */
  async function firstDraft(): Promise<string | null> {
    const first = calls.find((c): c is Extract<Call, { kind: 'append' }> => c.kind === 'append')
    if (first === undefined) return null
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
      const pending = calls.find((c) => c.kind === 'append' && c.step.id === id)
      // S1078: a stage sent whose answer never came may be on the server: it is sent again (a repeat answered once),
      // then removed, as one in flight is; only a stage never sent is dropped here alone
      if (pending !== undefined && pending !== inFlight && !unsure.has(pending.rid))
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
