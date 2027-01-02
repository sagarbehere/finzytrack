// An invented sidecar for the dashboards page (S2538; INV-23: everything here is made up): `dashboards.list`, `get` and
// `run` in the sidecar's envelope. Each request is recorded with its signal. A run answers at once, or, held, when the
// test answers it: as a real fetch does, it ends with its signal unless `ignoresAbort` is on. What a run says of its
// parameters follows the backend's rule (`app.recipes.core.params`): a value given, or the default with its
// generator's words; a value its list does not hold is rejected. Today is 14 December 2026.
import { HARNESS_WORKSPACE } from '../../../../src/app/gallery/tableSpecimen'

export const WS = HARNESS_WORKSPACE
type Json = Readonly<Record<string, unknown>>

const YEAR = { name: 'year', label: 'Year', type: 'select', optionsFrom: 'years', default: { $gen: 'currentYear' } }
const MONTH = {
  name: 'month',
  label: 'Month',
  type: 'select',
  options: { $gen: 'monthOptions' },
  default: { $gen: 'currentMonth' },
}
const CURRENCY = {
  name: 'currency',
  label: 'Currency',
  type: 'select',
  optionsFrom: 'currencies',
  default: { $gen: 'defaultCurrency' },
}
const FOLLOWS = { ...CURRENCY, inherits: true }
const card = (id: string, title: string, params: readonly Json[] = []) => ({
  id,
  title,
  area: '1 / 1 / 2 / 3',
  params,
})

export const YEAR_SUMMARY: Json = {
  schemaVersion: 3,
  id: 'year-summary',
  title: 'Year Summary',
  description: 'A year, month by month.',
  params: [CURRENCY, YEAR],
  period: { year: 'year' },
  widgets: [card('income', 'Total Income'), card('bars', 'Monthly bars', [FOLLOWS]), card('pivot', 'Pivot', [FOLLOWS])],
}
export const MONTH_SUMMARY: Json = {
  schemaVersion: 3,
  id: 'month-summary',
  title: 'Month Summary',
  description: 'One month.',
  params: [YEAR, MONTH],
  period: { year: 'year', month: 'month' },
  widgets: [card('tree', 'Expense Treemap')],
}
export const TRAVEL: Json = {
  ...YEAR_SUMMARY,
  id: 'travel',
  title: 'Travel',
  description: 'Trips.',
  params: [],
  widgets: [],
}

const MONTHS = 'January February March April May June July August September October November December'.split(' ')
const LISTS = [
  { options: ['2027', '2026', '2025', '2024'].map((y) => ({ value: Number(y), label: y })), cut: false },
  { options: MONTHS.map((label, i) => ({ value: i + 1, label })), cut: false },
  { options: ['USD', 'INR'].map((c) => ({ value: c, label: c })), cut: false },
]
const NAMES = ['year', 'month', 'currency']
const defaultsOn = (
  today: string,
  currency: string | null,
): Readonly<Record<string, { value: string | number; label: string }>> => ({
  year: { value: Number(today.slice(0, 4)), label: 'Current year' },
  month: { value: Number(today.slice(5, 7)), label: 'Current month' },
  ...(currency === null ? {} : { currency: { value: currency, label: 'Default currency' } }),
})

interface RunBody {
  readonly id: string
  readonly params: Readonly<Record<string, string>>
  readonly widgets?: readonly string[]
  readonly check_only?: boolean
  readonly widget_params?: Readonly<Record<string, Readonly<Record<string, string>>>>
}
interface SeenRun {
  readonly body: RunBody
  readonly signal: AbortSignal
  /** Answers a held run. */
  answer(): void
}

const SHA = 'd'.repeat(64)
const envelope = (data: unknown) => ({
  data,
  meta: { request_id: 'r', workspace_id: WS, ledger_version: `1/sha256:${SHA}`, config_version: null },
})
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

export function createDashboardsServer(documents: readonly Json[]) {
  const sources = new Map<string, 'shipped' | 'edited' | 'yours'>()
  const broken = new Set<string>()
  const runs: SeenRun[] = []
  let held = false
  let ignoresAbort = false
  let failures = 0
  let docs = documents
  let today = '2026-12-14'
  let currency: string | null = 'USD'
  /** Files of the folder the list cannot show, as it gives them: by their names alone. */
  const unread = new Set<string>()

  const item = (d: Json) => ({
    id: d['id'],
    source: sources.get(String(d['id'])) ?? 'shipped',
    path: `${String(d['id'])}.json`,
    title: d['title'],
    description: d['description'],
    origin: null,
    version: 1,
    newer_shipped: null,
    format: 3,
    status: 'ok',
    issue_counts: { errors: 0, warnings: 0, notes: 0 },
    sha256: null,
    shipped_sha256: null,
    duplicate_of: null,
    unreadable: null,
    not_shown: null,
  })
  const issue = (template: string, args: Json) => ({
    severity: 'error',
    code: 'BAD_VALUE',
    template,
    args,
    path: '',
    widget: null,
    step: null,
    line: null,
    column: null,
    suggestion: null,
  })

  function said(params: readonly Json[], given: Json, above: ReadonlyMap<string, unknown>) {
    return params.map((p) => {
      const name = String(p['name'])
      const at = NAMES.indexOf(name)
      const fits = (v: unknown) => LISTS[at]?.options.find((o) => String(o.value) === String(v))
      const own = given[name]
      const chosen = own === undefined ? undefined : fits(own)
      const fallback = defaultsOn(today, currency)[name]
      const inherited = p['inherits'] === true ? above.get(name) : undefined
      return {
        name,
        value: chosen?.value ?? inherited ?? fallback?.value ?? null,
        options: at < 0 ? null : at,
        generated:
          chosen === undefined && inherited === undefined && fallback !== undefined
            ? { gen: (p['default'] as { $gen: string }).$gen, label: fallback.label }
            : null,
        rejected: own !== undefined && chosen === undefined,
      }
    })
  }
  function answerTo(body: RunBody) {
    const d = docs.find((x) => x['id'] === body.id) ?? {}
    const params = said(d['params'] as readonly Json[], body.params, new Map())
    const above = new Map(params.map((p) => [p.name, p.value] as const))
    const widgets = (d['widgets'] as readonly Json[]).filter((w) => body.widgets?.includes(String(w['id'])) ?? true)
    return envelope({
      today,
      kinds: [],
      option_lists: LISTS,
      params,
      widgets: widgets.map((w) => ({
        id: w['id'],
        status: 'ok',
        frame: null,
        issues: [],
        issues_total: 0,
        params: said(w['params'] as readonly Json[], body.widget_params?.[String(w['id'])] ?? {}, above),
        help: null,
      })),
      issues: [],
      issues_total: 0,
    })
  }
  const unavailable = () =>
    json(
      {
        error: {
          code: 'RUN_BUSY',
          class: 'unavailable',
          message: 'Other dashboards are running.',
          data_safe: true,
          next_step: 'Try again.',
          issues: [],
          retryable: true,
          retry_after_ms: null,
          details: null,
          correlation_id: 'r',
          outcome: null,
        },
        meta: envelope(null).meta,
      },
      503,
    )

  async function respond(request: Request): Promise<Response> {
    const url = new URL(request.url)
    const op = url.pathname.split('/ops/')[1]
    if (op === 'dashboards.list')
      return json(
        envelope({
          dashboards: [
            ...docs.filter((d) => !unread.has(String(d['id']))).map(item),
            ...[...unread].map((id) => ({
              ...item({ id: null, title: null, description: null }),
              source: null,
              path: `${id}.json`,
              not_shown: {
                code: 'NO_ID',
                template: 'This file has no id Finzytrack can read, so it is not shown.',
                next_step: 'Give it an id.',
                args: {},
              },
            })),
          ],
        }),
      )
    if (op === 'dashboards.get') {
      const d = docs.find((x) => x['id'] === url.searchParams.get('id')) ?? {}
      const bad = broken.has(String(d['id']))
      return json(
        envelope({
          dashboard: item(d),
          text: JSON.stringify(d),
          document: bad ? null : JSON.stringify(d),
          issues: bad ? [issue('"{key}" is missing.', { key: 'layout' })] : [],
          issues_total: bad ? 1 : 0,
          param_deps: null,
        }),
      )
    }
    if (op !== 'dashboards.run') throw new Error(`unexpected ${request.url}`)
    const body = (await request.json()) as RunBody
    return new Promise<Response>((resolve, reject) => {
      const answer = () => {
        if (failures > 0) {
          failures -= 1
          resolve(unavailable())
        } else resolve(json(answerTo(body)))
      }
      runs.push({ body, signal: request.signal, answer })
      if (!ignoresAbort)
        request.signal.addEventListener('abort', () => {
          reject(new DOMException('The operation was aborted.', 'AbortError'))
        })
      if (!held) answer()
    })
  }
  return {
    respond: respond as unknown as typeof globalThis.fetch,
    runs,
    hold(on = true) {
      held = on
    },
    ignoreAborts() {
      ignoresAbort = true
    },
    failRuns(n: number) {
      failures = n
    },
    /** A mistake in the JSON of `id`'s file (or, `on` false, mended). */
    garble(id: string, on = true) {
      if (on) unread.add(id)
      else unread.delete(id)
    },
    setToday(day: string) {
      today = day
    },
    setCurrency(code: string | null) {
      currency = code
    },
    breakFile(id: string) {
      broken.add(id)
    },
    setSource(id: string, source: 'shipped' | 'edited' | 'yours') {
      sources.set(id, source)
    },
    setDocuments(next: readonly Json[]) {
      docs = next
    },
  }
}
