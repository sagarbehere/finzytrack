// The Transactions page's save (S1066, A-transactions TS18; B.2.3 "Saving", "Discard while a save is under way",
// "The lifetime rule"; Part A "The draft and saving"): the kept draft (`keptStore.ts`, one per workspace for the
// window's life, so a save's settle and the steps made during it outlive the page: leaving never asks, J-D2) and the
// one window save (`useProposal`), joined:
// - **Save** (⌘S anywhere on the page, the bar's Save; from an open cell after its edit is kept, R2-T8): the kept
//   draft flushed and proposed by `{draft_id, expected_revision}`; the screen facts are the draft's (its rows' key
//   digests, a step that reached rows off screen); the Proposal's `review_reasons` open the review (`decideSave`).
// - **The settle**: whenever the flow rests (`mustSettle`) with steps sent, and before a propose of a draft still
//   locked by an earlier plan (Preview again; round 2, V2-1), the page asks the server what became of the plan
//   (owner, 2026-12-30: "Settle from this run's proof (Rec.)"); a Cannot tell keeps the steps locked while
//   `useProposal` holds its plan, and the next Save checks it first.
// - **Saved**: the toast is `useProposal`'s (its counts the Proposal's, B-J2); the "Last save" line is kept until the
//   next save or until the page is left (A-J28); the focused row follows the server's pair (`remapKey`, R2-D7).
// - **Discard…** (S.3, INV-16: asks first, focus on Cancel): while a save calls, disabled with its reason (R2-T6); while
//   its outcome is unknown, only the steps not sent go ("2 steps are kept until …"); else the kept draft ends.
import {
  computed,
  effectScope,
  nextTick,
  onBeforeUnmount,
  onMounted,
  shallowRef,
  watch,
  type ComputedRef,
  type Ref,
  type ShallowRef,
} from 'vue'

import { useRouter } from 'vue-router'

import { useApi, type Api } from '../../../api/client'
import { AppError, clientError } from '../../../api/errors'
import { activityRoute } from '../../../components/app/change/changeLink'
import { KEYS } from '../../../components/app/keyActions'
import { ariaKeys, keysText } from '../../../components/app/keyGroups'
import { usePageKeys } from '../../../components/app/pageKeys'
import type { SaveBarStep } from '../../../components/app/SaveBar.vue'
import { useTablePort } from '../../../components/app/table/tablePort'
import { useTimeZone } from '../../../components/app/timeZone'
import { localClock } from '../../../domain/dates'
import { nowMs } from '../../../platform/clock'
import { setDraftDot } from '../../../components/app/draftDot'
import { useConfirm } from '../../../components/app/useConfirm'
import { showToast, TOAST_DURATION_MS } from '../../../components/app/useToasts'
import { useProposal, type ProposalFlow } from '../../changes'
import { createKeptDraft, DISCARDING, LOCKED, SaveRefused, type KeptDraft, type KeptState } from './keptStore'
import { formatCount } from '../../../domain/format'
import { rowKey, stepsOnRow, type Draft } from './draft'
import {
  barWords,
  draftCount,
  heldKeys,
  lastSaveLine,
  mustSettle,
  refusedReason,
  refusedSaveWords,
  remapKey,
  type BarWords,
} from './saveWords'

const GET = '/api/w/{ws}/ops/transactions.drafts.get' as const
const STAGE = '/api/w/{ws}/ops/transactions.drafts.stage' as const
const SETTLE = '/api/w/{ws}/ops/transactions.drafts.settle' as const
const DISCARD = '/api/w/{ws}/ops/transactions.drafts.discard' as const
const PROPOSE = '/api/w/{ws}/ops/transactions.propose_changes' as const

const SAVE_RUNNING = 'A save is running. Wait for it to finish.'
const CANNOT_TELL_DRAFT =
  'Finzytrack cannot tell whether this save went through. The edits it sent stay in your draft, locked, until it ' +
  'knows. The next Save checks first, so nothing is saved twice.'
const UNSETTLED_DRAFT =
  'Finzytrack cannot tell whether your last save went through. Check Activity, then discard the draft and make the ' +
  'changes again.'
const SAVING = 'Saving…'
const CHECKING = 'Checking the last save…'
/** R2-T6: Discard… while a save's outcome is unknown. */
const keptWords = (n: number): string =>
  `${formatCount(n)} ${n === 1 ? 'step is' : 'steps are'} kept until Finzytrack knows whether ${n === 1 ? 'it was' : 'they were'} saved.`

const stores = new Map<string, { kept: KeptDraft; loaded: boolean }>()

/** The workspace's kept draft, one per window (its calls go to `ws`, INV-28). */
function keptDraftFor(api: Api, ws: string): { kept: KeptDraft; loaded: boolean } {
  let held = stores.get(ws)
  if (held === undefined) {
    const kept = createKeptDraft(
      {
        get: async (cursor) =>
          (await api.get(GET, { path: { ws }, query: cursor === null ? { limit: 500 } : { limit: 500, cursor } })).data,
        stage: async (body) => (await api.post(STAGE, { path: { ws } }, body)).data,
        settle: async (body) => (await api.post(SETTLE, { path: { ws } }, body)).data,
        discard: async (body) => (await api.post(DISCARD, { path: { ws } }, body)).data,
      },
      { key: ws },
    )
    effectScope(true).run(() => {
      watch(
        () => kept.state.value.draft.steps.length > 0,
        (on) => {
          setDraftDot(ws, on)
        },
      )
    })
    held = { kept, loaded: false }
    stores.set(ws, held)
  }
  return held
}

interface BarProps {
  readonly stepsLabel: string
  readonly summary: string
  readonly steps: readonly SaveBarStep[]
  readonly saveLabel: string
  readonly saveKeys: { readonly text: string; readonly aria: string }
  readonly saveDisabled: string | null
  readonly reviewDisabled: string | null
  readonly discardDisabled: string | null
  readonly status: string | null
  readonly statusTone: 'muted' | 'warning'
  readonly action: { readonly label: string; readonly run: () => void } | null
  /** Show changes' state (S1067, R2-T25). */
  readonly showChanges: boolean
  /** Show draft only's state (R2-D8), or undefined while no draft row is hidden and it is off. */
  readonly draftOnly: boolean | undefined
}

export interface DraftSave {
  readonly flow: ProposalFlow
  readonly state: Readonly<ShallowRef<KeptState>>
  readonly words: ComputedRef<BarWords>
  readonly lastSave: Readonly<ShallowRef<{ readonly text: string; readonly changeId: string } | null>>
  /** The bar's status line and its tone. */
  readonly status: ComputedRef<{ readonly text: string; readonly tone: 'muted' | 'warning' } | null>
  readonly saveDisabled: ComputedRef<string | null>
  readonly reviewDisabled: ComputedRef<string | null>
  readonly discardDisabled: ComputedRef<string | null>
  /** The bottom bar's props (`SaveBar`), or null while the draft has no steps. */
  readonly bar: ComputedRef<BarProps | null>
  /** The table's `remapFocus`: where a row went in the last save (the server's pairs only; R2-D7, RT-K). */
  remap(oldId: string): string | null
  save(): void
  review(): void
  discard(): Promise<void>
  /** S1078 (BL-1202, INV-33): the bar went while it held the focus: the focus to the page's home (the grid's active
   * cell), unless something else took it in the same change (a dialog). */
  focusLost(): Promise<void>
  undoStep(id: string): void
  /** S1067: a step made by `build` (the kept draft's `make`); the refusal's words, or null. */
  make(build: Parameters<KeptDraft['make']>[0]): string | null
}

export function useDraftSave(
  ws: string,
  page: {
    /** The page's root: ⌘S anywhere in it, a field included (Δ1). */
    readonly root: Readonly<Ref<HTMLElement | null>>
    /** S1067 (R2-D8): how many draft rows the filters do not select, from the server's answer. */
    readonly hidden?: Readonly<Ref<number>>
    /** S1067: Show changes (R2-T25) and Show draft only (R2-D8), the bar's toggles. */
    readonly showChanges?: Readonly<Ref<boolean>>
    readonly draftOnly?: Readonly<Ref<boolean>>
    /** S1067: ⌘Z with no cell open (J-D4), bound with ⌘S on the page's root. */
    readonly undoLast?: () => void
    /** S1074 fix round 5 (the owner's "2", 2027-01-01): `show` makes the refused transaction's row the active one, by
     * the reference the server sends, when the user presses the bar's "Show it" (never on its own: the user may be
     * typing elsewhere when the refusal arrives, RT5-1): true when shown, false when the grid does not hold the row,
     * null when it did nothing because a cell's editor stays open (fix round 6, RT6-2: the grid never moves under an
     * open editor). `hidden`: why the grid does not hold the row now, or null when it does (fix round 6, RT6-1,
     * V6-F2: read as the rows, search and filters change, so the words are never the last press's answer kept). */
    readonly reveal?: {
      readonly show: (target: { readonly id: string; readonly content_hash: string }) => Promise<boolean | null>
      readonly hidden: (target: { readonly id: string; readonly content_hash: string }) => string | null
    }
    /** S1078 (BL-1202, INV-33): where the focus goes when the bar goes from under it (the grid's active cell): `cell`
     * read now (a closing question's return), `focus` to move it there once drawn. */
    readonly home?: {
      readonly cell: () => HTMLElement | null
      readonly focus: () => Promise<void>
    }
  },
): DraftSave {
  const api = useApi()
  const held = keptDraftFor(api, ws)
  const kept = held.kept
  const confirm = useConfirm()
  const zone = useTimeZone()
  const port = useTablePort()
  const router = useRouter()
  const lastSave = shallowRef<{ text: string; changeId: string } | null>(null)
  let mounted = false
  let lineTimer: ReturnType<typeof setTimeout> | undefined

  /** The plan just proposed: its `targets` pair each held row with the entry the save makes of it (the server's pairs
   * only), so a changed row's new key digest counts as on screen. */
  let lastPlan: Parameters<typeof heldKeys>[1] = null
  /** The last save the server refused at a transaction (S1074 fix rounds 2, 3): its words and the transaction's
   * reference (fix round 5: the bar's "Show it"), while the refused transaction's steps are unchanged (S1078,
   * BL-1201, the owner's "2": `on`, what the draft did to that row when refused; an edit of another row keeps them,
   * so a press on "Show it" that first keeps another row's open edit still lands, with no hold); until the next
   * save's answer or a discard; `missed`: the last "Show it" found
   * no row on screen, so the line also says why the grid does not hold it, for as long as it does not (fix round 6,
   * RT6-1: read now, never kept), in the same line (a toast would cover the bar, as fix round 2 found for Save). */
  const refusedSave = shallowRef<{
    readonly text: string
    readonly on: string
    readonly target: { readonly id: string; readonly content_hash: string }
    readonly missed?: boolean
  } | null>(null)
  /** What the draft does to the refused row (`stepsOnRow`); for a row no step names by its reference (an added
   * transaction), the whole draft's steps, as before S1078. */
  const onRow = (d: Draft, t: { readonly id: string; readonly content_hash: string }): string =>
    stepsOnRow(d, rowKey(t)) ?? `all ${d.steps.map((x) => x.id).join(' ')}`
  const refusedNow = (): string | null => {
    const r = refusedSave.value
    if (r === null || r.on !== onRow(kept.state.value.draft, r.target)) return null
    const why = r.missed === true ? (page.reveal?.hidden(r.target) ?? null) : null
    return why === null ? r.text : `${r.text} ${why}`
  }
  // the words end at the first change of the refused transaction's steps (an Undo back to them does not bring back an
  // answer about an earlier state)
  watch(
    () => kept.state.value.draft,
    (d) => {
      const r = refusedSave.value
      if (r !== null && r.on !== onRow(d, r.target)) refusedSave.value = null
    },
  )
  const flow = useProposal(ws, {
    propose: async () => {
      let at: Awaited<ReturnType<KeptDraft['beginSave']>>
      try {
        // round 2 (V2-1): a plan made before (a Not saved or Stale review's Preview again, a Save while a settle is
        // asked again) is settled first, from the server's proof; a held plan is never (Save checks it, useProposal)
        if (kept.state.value.sent.size > 0 && !flow.held.value) await kept.settle()
        at = await kept.beginSave()
      } catch (e) {
        // round 1 (V2): a refusal of the window's own says its true words, and nothing else (never "quit"); round 2:
        // none while a plan is held (a check that still cannot tell: the review says so, the steps stay locked)
        // round 3 (V3-3): the phase's own words (Save's disabled reason) when the settle first left one
        if (e instanceof SaveRefused && !flow.held.value)
          showToast({
            tone: 'info',
            title: saveDisabled.value ?? (kept.state.value.phase === 'checking' ? CHECKING : e.message),
          })
        throw e instanceof SaveRefused ? clientError('CLIENT_ABORTED') : e
      }
      refusedSave.value = null // fix round 4 (F2): a new save's answer replaces the last refusal's words
      try {
        return (lastPlan = (
          await api.post(PROPOSE, { path: { ws } }, { draft_id: at.draft_id, expected_revision: at.expected_revision })
        ).data)
      } catch (e) {
        void kept.settle() // a refused propose left the draft as it was; a lost one may have proposed it: ask
        // S1074 fix rounds 2 and 3: a refusal the server names a transaction for says it, in the bar until that
        // transaction's steps change (S1078, BL-1201) (no message over the bar: it would cover Save; no action: nothing in Activity belongs to it); the
        // draft stays as it was
        if (!(e instanceof AppError) || e.code !== 'TRANSACTION_NOT_READ') throw e
        const named = transactionOf(e.details)
        if (named === null) throw e
        refusedSave.value = {
          text: refusedSaveWords(named, refusedReason(e.message, e.issues)),
          on: onRow(kept.state.value.draft, named.target),
          target: named.target,
        }
        throw clientError('CLIENT_ABORTED')
      }
    },
    screen: () => ({
      reachedOffScreen: kept.state.value.draft.steps.some((s) => s.reachedOffScreen),
      heldKeys: heldKeys(kept.state.value.draft, lastPlan),
    }),
    settled: (outcome, proposal) => {
      // round 1 (V1, RT-C): a page left meanwhile has no flow at rest to watch: the store settles now
      if (!mounted) kept.ensureSettled()
      if (outcome.kind !== 'saved') return
      const line = { text: lastSaveLine(proposal, localClock(nowMs(), zone())), changeId: outcome.changeId }
      // A-J28: the line once the toast has closed
      clearTimeout(lineTimer)
      lineTimer = setTimeout(() => {
        lastSave.value = line
      }, TOAST_DURATION_MS)
    },
  })

  watch(
    () =>
      [
        flow.state.value.tag,
        flow.held.value,
        flow.calling.value,
        'canRetry' in flow.state.value && flow.state.value.canRetry,
        kept.state.value.sent.size,
        kept.state.value.phase,
      ] as const,
    ([tag, isHeld, calling, canRetry, sent, phase]) => {
      if (sent > 0 && phase === 'ready' && mustSettle({ tag, held: isHeld, calling, canRetry })) kept.ensureSettled()
    },
  )

  onMounted(() => {
    mounted = true
    if (!held.loaded) {
      held.loaded = true
      void kept.load()
    } else kept.ensureSettled() // round 1 (V1): steps locked by a save made before the page was left
  })
  onBeforeUnmount(() => {
    mounted = false
    clearTimeout(lineTimer)
  })

  const words = computed(() => barWords(kept.state.value.draft, page.hidden?.value ?? 0))
  const status = computed((): { text: string; tone: 'muted' | 'warning' } | null => {
    const s = kept.state.value
    const refused = refusedNow()
    if (refused !== null && !flow.calling.value) return { text: refused, tone: 'warning' }
    const tag = flow.state.value.tag
    if (s.phase === 'unsettled') return { text: s.problem ?? UNSETTLED_DRAFT, tone: 'warning' }
    if (tag === 'checking' || s.phase === 'checking') return { text: CHECKING, tone: 'muted' }
    if (flow.held.value) return { text: CANNOT_TELL_DRAFT, tone: 'warning' }
    if (flow.calling.value) return { text: SAVING, tone: 'muted' }
    if (s.problem !== null) return { text: s.problem, tone: 'warning' }
    return null
  })
  const saveDisabled = computed(() => {
    const s = kept.state.value
    if (s.discarding) return DISCARDING // S1078: one request at a time (EP-33)
    if (s.phase === 'ended') return s.problem ?? UNSETTLED_DRAFT // S1078 fix round 3: the dead stop
    if (s.phase === 'unsettled' || s.phase === 'unreadable') return s.problem ?? UNSETTLED_DRAFT
    if (s.phase === 'loading') return CHECKING
    return null
  })
  const reviewDisabled = computed(
    () =>
      saveDisabled.value ??
      (flow.held.value ? 'Save checks your last save first.' : flow.calling.value ? SAVE_RUNNING : null),
  )
  const discardDisabled = computed(() => {
    const s = kept.state.value
    if (s.phase === 'ended') return s.problem ?? UNSETTLED_DRAFT // S1078 fix round 3: the dead stop
    return s.discarding ? DISCARDING : flow.calling.value ? SAVE_RUNNING : null
  })

  async function discard(): Promise<void> {
    if (discardDisabled.value !== null) return
    const s = kept.state.value
    const unsettled = s.phase === 'unsettled'
    // round 2 (V2-3): a draft that cannot be read is discarded whole, its plan's fate unknown: the bar's one way out
    const unreadable = s.phase === 'unreadable'
    if (!unsettled && !unreadable && (flow.held.value || s.sent.size > 0)) {
      // R2-T6: while a save's outcome is not known, only the steps not sent go
      const unsent = s.unstaged.length
      if (unsent === 0) {
        showToast({ tone: 'info', title: keptWords(s.sent.size) })
        return
      }
      const yes = await confirm({
        title: 'Discard the steps not sent?',
        body:
          `${formatCount(unsent)} ${unsent === 1 ? 'step' : 'steps'} not sent yet will be lost. The steps sent stay ` +
          'until Finzytrack knows whether they were saved.',
        action: 'Discard',
        destructive: true,
      })
      if (!yes) return
      kept.dropUnsent()
      showToast({ tone: 'info', title: keptWords(s.sent.size) })
      return
    }
    const n = draftCount(s.draft)
    const yes = await confirm(
      {
        title: 'Discard the draft?',
        // round 1 (V5, RT-F): "not changed" only for a draft no plan was made of; else R2-D21's honest words
        body: unreadable
          ? 'Finzytrack cannot read this draft, so it cannot tell whether any of it was saved. Check Activity first.'
          : unsettled
            ? 'Finzytrack cannot tell whether your last save went through, so some of these changes may already be in ' +
              'your ledger. Check Activity first.'
            : `${words.value.stepsLabel} and ${formatCount(n)} changed ${n === 1 ? 'transaction' : 'transactions'} ` +
              // fix round 2 (RT2-2): "not changed" is never said of a draft holding a change with no answer
              (s.unconfirmed > 0
                ? 'will be lost. Some of these changes may already be saved: check Activity.'
                : 'will be lost. Your ledger has not been changed.'),
        action: unreadable ? 'Discard the draft' : `Discard ${formatCount(n)} ${n === 1 ? 'change' : 'changes'}`,
        destructive: true,
      },
      // S1078 (BL-1202): read when the question closes: the bar already gone (the draft ended first), the grid's
      // active cell; else back to Discard… as usual, and the bar's going later moves it (`focusLost`)
      { returnFocus: () => (bar.value === null ? (page.home?.cell() ?? null) : null) },
    )
    if (!yes) return
    let last: Awaited<ReturnType<KeptDraft['discard']>>
    try {
      last = await kept.discard()
    } catch (e) {
      const code = e instanceof AppError ? e.code : null
      showToast({
        tone: 'warning',
        title: code === 'DRAFT_HELD' ? SAVE_RUNNING : 'Could not discard the draft. Try again.',
      })
      return
    }
    flow.discard()
    if (last === 'unknown' || last === 'saved')
      showToast({
        tone: 'warning',
        title: 'Draft discarded. Some of its changes may already be saved: check Activity.',
      })
  }

  const SAVE_KEYS = {
    text: keysText(KEYS.transactions.save, port.apple),
    aria: ariaKeys(KEYS.transactions.save, port.apple),
  }
  const bar = computed((): BarProps | null => {
    const s = kept.state.value
    // round 2 (V2-3): a draft that cannot be read shows the bar too, so its Discard… is reachable; S1078 fix round 3:
    // so does the dead stop, for its words and its Reload
    if (s.draft.steps.length === 0 && s.phase !== 'unreadable' && s.phase !== 'ended') return null
    const w =
      s.phase === 'unreadable'
        ? { ...words.value, summary: 'cannot be read' }
        : s.phase === 'ended'
          ? { ...words.value, summary: 'has ended' }
          : words.value
    const st = status.value
    return {
      ...w,
      steps: [...s.draft.steps]
        .reverse()
        .map((x) => ({ id: x.id, label: x.label, undo: s.sent.has(x.id) ? LOCKED : null })),
      saveKeys: SAVE_KEYS,
      saveDisabled: saveDisabled.value,
      reviewDisabled: reviewDisabled.value,
      discardDisabled: discardDisabled.value,
      status: st?.text ?? null,
      statusTone: st?.tone ?? 'muted',
      action: actionOf(st),
      showChanges: page.showChanges?.value ?? false,
      draftOnly:
        (page.hidden?.value ?? 0) > 0 || page.draftOnly?.value === true ? page.draftOnly?.value === true : undefined,
    }
  })

  /** The status line's action: "Show it" on a refused save's words (fix round 5, the owner's "2": the user moves to
   * the row, nothing moves on its own), "Open in Activity" on any other warning. */
  function actionOf(
    st: { readonly text: string; readonly tone: string } | null,
  ): { readonly label: string; readonly run: () => void } | null {
    if (st?.tone !== 'warning') return null
    // S1078 fix round 3 (the owner's "2"): the dead stop's one way on: the store afresh, as opening the page
    if (kept.state.value.phase === 'ended')
      return {
        label: 'Reload',
        run: () => {
          flow.discard()
          void kept.restart()
        },
      }
    const refused = refusedSave.value
    if (st.text !== refusedNow()) return { label: 'Open in Activity', run: () => void router.push(activityRoute(ws)) }
    const reveal = page.reveal
    if (refused === null || reveal === undefined) return null
    return {
      label: 'Show it',
      run: () =>
        void reveal.show(refused.target).then((shown) => {
          // the same refusal still shown (a new save's answer replaces it); a press the grid did not act on (an editor
          // stays open, fix round 6: RT6-2) changes nothing
          const now = refusedSave.value
          if (shown !== null && now?.target === refused.target) refusedSave.value = { ...now, missed: !shown }
        }),
    }
  }

  function save(): void {
    const why = saveDisabled.value
    const st = kept.state.value
    if (why !== null) showToast({ tone: 'info', title: why })
    else if (st.draft.steps.length === 0)
      showToast({ tone: 'info', title: 'Nothing to save.' }) // round 1, V2
    else flow.save() // a held plan is checked first (useProposal); a plan made before is settled first (`propose`)
  }
  // one binding for the page's root (the registry runs the newest binding holding focus, so a second one on the same
  // root would shadow this): ⌘S, also from a field; S1067: ⌘Z, the draft's last step, never from a field (R2-T24)
  const undoLast = page.undoLast
  usePageKeys(
    undoLast === undefined ? [KEYS.transactions.save] : [KEYS.transactions.save, KEYS.transactions.undo],
    (a) => {
      if (a === KEYS.transactions.undo) undoLast?.()
      else save()
    },
    page.root,
    [KEYS.transactions.save],
  )

  return {
    flow,
    bar,
    state: kept.state,
    words,
    lastSave,
    status,
    saveDisabled,
    reviewDisabled,
    discardDisabled,
    save,
    remap: (oldId) => remapKey(lastPlan ?? {}, oldId),
    review: () => {
      if (reviewDisabled.value === null) flow.review()
    },
    discard,
    focusLost: async () => {
      await nextTick()
      const at = document.activeElement
      if (at === null || at === document.body) await page.home?.focus()
    },
    undoStep: (id) => {
      const why = kept.undoStep(id)
      if (why !== null) showToast({ tone: 'info', title: why })
    },
    make: (build) => kept.make(build),
  }
}

/** The transaction `TRANSACTION_NOT_READ`'s details name, or null when they do not read as one. */
function transactionOf(details: unknown): {
  readonly target: { readonly id: string; readonly content_hash: string }
  readonly date: string
  readonly payee: string | null
  readonly narration: string
} | null {
  if (details === null || typeof details !== 'object') return null
  const d = details as Record<string, unknown>
  const payee = d['payee']
  const target = d['target'] as Record<string, unknown> | null | undefined
  if (typeof d['date'] !== 'string' || typeof d['narration'] !== 'string') return null
  if (payee !== null && typeof payee !== 'string') return null
  if (typeof target?.['id'] !== 'string' || typeof target['content_hash'] !== 'string') return null
  return {
    target: { id: target['id'], content_hash: target['content_hash'] },
    date: d['date'],
    payee,
    narration: d['narration'],
  }
}
