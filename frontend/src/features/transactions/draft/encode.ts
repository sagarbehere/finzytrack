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
import { effectiveSteps, type Draft, type DraftStep } from './draft'

export const NOT_SENT_YET = 'Drop my edit and Apply my edit are not sent to the draft yet.'
export const UNKNOWN_STEP = 'The draft holds a step this version cannot read.'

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

/** Each part of a step by its contract schema name: the fields it requires and the parts it holds, by field (a list
 * of parts as `[name]`). A test holds `required` equal to the contract's (`contracts/openapi.json`), so a part the
 * server requires is never read back missing (F5: a required part answered null refuses the step whole). */
export const SHAPES: Readonly<
  Record<
    string,
    { readonly required: readonly string[]; readonly parts?: Readonly<Record<string, string | readonly [string]>> }
  >
> = {
  SetField: { required: ['kind', 'field', 'value'] },
  AppendText: { required: ['kind', 'field', 'text'] },
  TagsEdit: { required: ['kind'] },
  LinksEdit: { required: ['kind'] },
  PostingEdit: { required: ['kind', 'source_index'], parts: { set: 'PostingSet' } },
  PostingSet: { required: [], parts: { cost: 'CostSpec', price: 'PriceSpec' } },
  CostSpec: { required: ['form'] },
  PriceSpec: { required: ['form', 'number', 'currency'] },
  PostingAdd: { required: ['kind', 'posting'], parts: { posting: 'PostingSpec' } },
  PostingSpec: { required: ['account'], parts: { cost: 'CostSpec', price: 'PriceSpec', meta: ['MetaValue'] } },
  MetaValue: { required: ['key', 'type', 'value'] },
  PostingRemove: { required: ['kind', 'source_index'] },
  ReplaceAccount: { required: ['kind', 'to_account'] },
  MetaEdit: { required: ['kind', 'op', 'key'] },
  DeleteAction: { required: ['kind'] },
  KeepAction: { required: ['kind'] },
  AddAction: { required: ['kind', 'transaction'], parts: { transaction: 'NewTransaction' } },
  NewTransaction: {
    required: ['date', 'narration', 'postings'],
    parts: { postings: ['PostingSpec'], meta: ['MetaValue'] },
  },
  TargetsScope: { required: ['kind', 'targets'], parts: { targets: ['HeldTarget'] } },
  AllScope: { required: ['kind', 'filters', 'at_step'], parts: { at_step: 'AtStep', excluded: ['HeldTarget'] } },
  HeldTarget: { required: ['id', 'content_hash', 'key_digest'] },
  AtStep: { required: ['ledger_version', 'count'] },
}

/** The schema of each action kind and scope kind. */
export const ACTION_SHAPES: Readonly<Record<string, string>> = {
  set: 'SetField',
  append: 'AppendText',
  tags: 'TagsEdit',
  links: 'LinksEdit',
  posting: 'PostingEdit',
  posting_add: 'PostingAdd',
  posting_remove: 'PostingRemove',
  replace_account: 'ReplaceAccount',
  meta: 'MetaEdit',
  delete: 'DeleteAction',
  keep: 'KeepAction',
  add: 'AddAction',
}
const SCOPE_SHAPES: Readonly<Record<string, string>> = { targets: 'TargetsScope', all: 'AllScope' }

/** Whether `value` (nulls already taken out) holds every part its schema requires, all the way down. */
function whole(value: unknown, shape: string): boolean {
  const s = SHAPES[shape]
  if (s === undefined || value === null || typeof value !== 'object' || Array.isArray(value)) return false
  const v = value as Record<string, unknown>
  if (!s.required.every((k) => k in v)) return false
  for (const [k, part] of Object.entries(s.parts ?? {})) {
    if (!(k in v)) continue
    const child = v[k]
    if (typeof part === 'string') {
      if (!whole(child, part)) return false
    } else if (!Array.isArray(child) || !child.every((c) => whole(c, part[0]))) return false
  }
  return true
}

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
  if (typeof action?.kind !== 'string' || !(action.kind in ACTION_SHAPES)) return { ok: false, why: UNKNOWN_STEP }
  if (scope != null && (typeof scope.kind !== 'string' || !(scope.kind in SCOPE_SHAPES)))
    return { ok: false, why: UNKNOWN_STEP }
  if ((scope == null) !== (action.kind === 'add')) return { ok: false, why: UNKNOWN_STEP }
  if (
    typeof raw['id'] !== 'string' ||
    typeof raw['label'] !== 'string' ||
    typeof raw['reached_off_screen'] !== 'boolean'
  )
    return { ok: false, why: UNKNOWN_STEP }
  const isSet = action.kind === 'set'
  const cleaned = given(action, (p) => isSet && p.length === 1 && p[0] === 'value')
  const kept = scope == null ? null : given(scope, () => false)
  if (!whole(cleaned, ACTION_SHAPES[action.kind] as string)) return { ok: false, why: UNKNOWN_STEP }
  if (scope != null && !whole(kept, SCOPE_SHAPES[scope.kind as string] as string))
    return { ok: false, why: UNKNOWN_STEP }
  return {
    ok: true,
    step: {
      id: answer.id,
      label: answer.label,
      scope: kept as DraftStep['scope'],
      action: cleaned as DraftStep['action'],
      reachedOffScreen: answer.reached_off_screen,
    },
  }
}

/** What a save sends for the draft (RT-G): its steps as the later `drop_mine` and `rebase` leave them (`effectiveSteps`),
 * never the steps as made: a dropped row is not named, a rebased row is named at its new key digest, and a step left
 * with no row is not sent. */
export function inputsToSend(draft: Draft): readonly StepInput[] {
  const out: StepInput[] = []
  for (const e of effectiveSteps(draft)) {
    const scope = e.step.scope
    let now: DraftStep['scope'] = scope
    if (scope?.kind === 'targets') {
      if (e.targets === null || e.targets.length === 0) continue
      now = { kind: 'targets', targets: [...e.targets] }
    } else if (scope?.kind === 'all' && scope.excluded !== undefined) {
      now = { ...scope, excluded: [...(e.excluded ?? [])] }
    }
    const sent = encodeStep({ ...e.step, scope: now })
    if (sent.ok) out.push(sent.input)
  }
  return out
}
