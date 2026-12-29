// The window's draft encoder (S1059, A-transactions TS17; B.2.4 "The window's draft encoder"): a draft step to the
// `StepInput` that `transactions.drafts.stage` appends to the kept draft (S1012), and a step `transactions.drafts.get`
// answers back to a draft step. Pure.
// - **Encode** gives the step itself, field for field: its label, its scope (every target once with its base key digest,
//   a scope's filters, exclusions and `at_step`), its action and whether it reached rows off screen. Nothing is added,
//   dropped or reordered. `drop_mine` and `rebase` are refused: the server takes them with TS20 (the line's next
//   format, S1012), which names `rebase` in the Proposal's review reasons (B-J9); no wire shape is invented here.
// - **Decode** follows the wire's rule (S1012): an optional part answered as null is not given. The one required part
//   that may be null is `set`'s value (`set payee` to null: no payee), which is kept (I10; an inventory test over the
//   contract holds it the only one). A step of a kind or scope this build does not know is refused whole.
import type { StepAnswer, StepInput } from '../../../api/schemas'
import type { DraftStep } from './draft'

export const NOT_SENT_YET = 'Drop my edit and Apply my edit are not sent to the draft yet.'
export const UNKNOWN_STEP = 'The draft holds a step this version does not know.'

export type Encoded = { readonly ok: true; readonly input: StepInput } | { readonly ok: false; readonly why: string }

/** A deep copy of JSON data (a step is JSON: the wire's), so the sent input shares nothing with the draft. */
function copy<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T
}

/** The `StepInput` the stage call sends for `step`. */
export function encodeStep(step: DraftStep): Encoded {
  const a = step.action
  if (a.kind === 'drop_mine' || a.kind === 'rebase') return { ok: false, why: NOT_SENT_YET }
  const input: StepInput = {
    label: step.label,
    action: copy(a),
    reached_off_screen: step.reachedOffScreen,
  }
  if (step.scope !== null) input.scope = copy(step.scope)
  return { ok: true, input }
}

const KINDS = new Set([
  'set',
  'append',
  'tags',
  'links',
  'posting',
  'posting_add',
  'posting_remove',
  'replace_account',
  'meta',
  'delete',
  'keep',
  'add',
])

/** A value with every null part taken out, but where `keep` says (the parts a null means something in). */
function given(value: unknown, keep: (path: readonly string[]) => boolean, path: readonly string[] = []): unknown {
  if (Array.isArray(value)) return value.map((v, i) => given(v, keep, [...path, String(i)]))
  if (value === null || typeof value !== 'object') return value
  const out: Record<string, unknown> = {}
  for (const [k, v] of Object.entries(value)) {
    const at = [...path, k]
    if (v === null && !keep(at)) continue
    out[k] = given(v, keep, at)
  }
  return out
}

export type Decoded = { readonly ok: true; readonly step: DraftStep } | { readonly ok: false; readonly why: string }

/** The draft step for a step `transactions.drafts.get` answered. */
export function decodeStep(answer: StepAnswer): Decoded {
  const raw = answer as unknown as Record<string, unknown>
  const action = raw['action'] as { kind?: unknown } | null | undefined
  const scope = raw['scope'] as { kind?: unknown } | null | undefined
  if (typeof action?.kind !== 'string' || !KINDS.has(action.kind)) return { ok: false, why: UNKNOWN_STEP }
  if (scope != null && scope.kind !== 'targets' && scope.kind !== 'all') return { ok: false, why: UNKNOWN_STEP }
  if ((scope == null) !== (action.kind === 'add')) return { ok: false, why: UNKNOWN_STEP }
  const isSet = action.kind === 'set'
  const cleaned = given(action, (p) => isSet && p.length === 1 && p[0] === 'value') as DraftStep['action']
  return {
    ok: true,
    step: {
      id: answer.id,
      label: answer.label,
      scope: scope == null ? null : (given(scope, () => false) as DraftStep['scope']),
      action: cleaned,
      reachedOffScreen: answer.reached_off_screen,
    },
  }
}
