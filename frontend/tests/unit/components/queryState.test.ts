// [L9-14] [BL-0092] [INV-33] [INV-12] One read's states on a page (ADR-0035's QueryState; S0203, the owner's picks on
// the batch 5 mock-up, 2026-12-01): E1a skeleton rows in the table's card, E2a nothing for 300 ms then at least 500 ms
// and "Still working…" after 2 s, E3 "E3a plus a bar" (data kept, a bar across the card's top), E4a the empty state,
// E5a a first read that fails in place of the card, E6a a failed re-read keeps the data under a strip with the time it
// was read. Decided from the query only. Must not pass: a flash of the loading look for a 100 ms read; old data with
// no notice after a failed re-read; the loading look kept after an error; two requests from a double press.
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, nextTick, shallowRef, type App, type VNodeChild } from 'vue'

import { clientError, decodeError } from '../../../src/api/errors'
import EmptyState from '../../../src/components/app/EmptyState.vue'
import { UNEXPECTED } from '../../../src/components/app/errorFacts'
import QueryState from '../../../src/components/app/QueryState.vue'
import { provideTimeZone } from '../../../src/components/app/timeZone'
import { DISPLAY_DELAY_MS, LOADING_DELAY_MS, LOADING_MIN_MS, STILL_WORKING } from '../../../src/components/app/timing'
import { useQueryState, type QueryLike, type QueryStateView } from '../../../src/components/app/useQueryState'

type Rows = readonly string[]

/** A query the test drives by hand: what a Vue Query result has, and a count of reads. */
function fakeQuery() {
  const q = {
    data: shallowRef<Rows | undefined>(undefined),
    error: shallowRef<unknown>(null),
    isFetching: shallowRef(true),
    dataUpdatedAt: shallowRef(0),
    errorUpdatedAt: shallowRef(0),
    reads: 0,
    refetch(options?: { cancelRefetch?: boolean }) {
      // as Vue Query: with cancelRefetch false, a read already running is joined
      if (!(q.isFetching.value && options?.cancelRefetch === false)) q.reads += 1
      q.isFetching.value = true
      return Promise.resolve()
    },
  }
  return q satisfies QueryLike<Rows> & { reads: number }
}

const mounted: VueWrapper[] = []
beforeEach(() => {
  vi.useFakeTimers()
})
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
  document.body.innerHTML = ''
  vi.useRealTimers()
})

/** The app's time zone port (BL-1048): the stale strip writes the time it was read in it. */
const ZONE = {
  plugins: [
    {
      install: (app: App) => {
        provideTimeZone(app, () => 'UTC')
      },
    },
  ],
}

const component = (setup: () => () => VNodeChild) => defineComponent({ setup })

function page(q: ReturnType<typeof fakeQuery>) {
  let state: QueryStateView<Rows> | undefined
  let cleared = 0
  const wrapper = mount(
    component(() => {
      state = useQueryState<Rows>(q, { isEmpty: (rows) => rows.length === 0 })
      const view = state
      return () =>
        h('main', [
          h('h1', { tabindex: '-1' }, 'Accounts'),
          h(
            QueryState<Rows>,
            { state: view, noun: 'accounts', columns: 2 },
            {
              head: () => h('tr', [h('th', 'Account'), h('th', 'Balance')]),
              empty: () =>
                h(EmptyState, {
                  title: 'No accounts match this filter.',
                  body: 'Clear the filter to see all accounts.',
                  action: 'Clear filter',
                  onAction: () => (cleared += 1),
                }),
              default: ({ data }: { data: Rows }) => data.map((r) => h('tr', { key: r }, [h('td', r), h('td', '1')])),
            },
          ),
        ])
    }),
    {
      attachTo: document.body,
      // the app's time zone port (BL-1048): a zone this machine is not in
      global: {
        plugins: [
          {
            install: (app: App) => {
              provideTimeZone(app, () => 'Asia/Tokyo')
            },
          },
        ],
      },
    },
  )
  mounted.push(wrapper)
  if (!state) throw new Error('no state')
  return { wrapper, state, cleared: () => cleared }
}

const card = () => document.querySelector('div[aria-busy]')
const text = () => document.body.textContent
const skeleton = () => document.querySelectorAll('tbody[aria-hidden="true"] tr').length
const advance = async (ms: number) => {
  await vi.advanceTimersByTimeAsync(ms)
  await nextTick()
}
const arrive = async (q: ReturnType<typeof fakeQuery>, rows: Rows, at = 1_000) => {
  q.data.value = rows
  q.dataUpdatedAt.value = at
  q.error.value = null
  q.isFetching.value = false
  await nextTick()
}
const fail = async (q: ReturnType<typeof fakeQuery>, error: unknown = clientError('CLIENT_NETWORK')) => {
  q.error.value = error
  q.errorUpdatedAt.value = 2_000
  q.isFetching.value = false
  await nextTick()
}

describe('[L9-14] the loading look (E1a, E2a)', () => {
  it('shows nothing for a read under 300 ms (no flash), then the data', async () => {
    const q = fakeQuery()
    page(q)
    await advance(100)
    expect(skeleton()).toBe(0)
    expect(card()?.getAttribute('aria-busy')).toBe('false')
    await arrive(q, ['Assets:Bank'])
    await advance(LOADING_DELAY_MS + LOADING_MIN_MS)
    expect(skeleton()).toBe(0)
    expect(text()).toContain('Assets:Bank')
  })

  it('after 300 ms shows skeleton rows under the kept header, busy, and says "Loading accounts…" to readers', async () => {
    const q = fakeQuery()
    page(q)
    await advance(LOADING_DELAY_MS)
    expect(skeleton()).toBe(5)
    expect(document.querySelector('thead')?.textContent).toBe('AccountBalance')
    expect(card()?.getAttribute('aria-busy')).toBe('true')
    expect(document.querySelector('[role="status"].sr-only')?.textContent.trim()).toBe('Loading accounts…')
  })

  it('keeps the look at least 500 ms once shown, then the data', async () => {
    const q = fakeQuery()
    page(q)
    await advance(LOADING_DELAY_MS)
    await arrive(q, ['Assets:Bank'])
    expect(skeleton()).toBe(5)
    await advance(LOADING_MIN_MS - 1)
    expect(skeleton()).toBe(5)
    await advance(1)
    expect(skeleton()).toBe(0)
    expect(text()).toContain('Assets:Bank')
  })

  it('says "Still working…" after the display delay, and ends nothing by a clock', async () => {
    const q = fakeQuery()
    page(q)
    await advance(DISPLAY_DELAY_MS - 1)
    expect(text()).not.toContain('Still working…')
    await advance(1)
    expect(text()).toContain('Still working…')
    await advance(60_000)
    expect(skeleton()).toBe(5)
    expect(q.reads).toBe(0)
  })

  it('does not keep the loading look after an error (past its minimum)', async () => {
    const q = fakeQuery()
    page(q)
    await advance(LOADING_DELAY_MS)
    await fail(q)
    await advance(LOADING_MIN_MS)
    expect(skeleton()).toBe(0)
    expect(document.querySelector('[role="alert"]')?.textContent).toContain(
      'Finzytrack could not get an answer from its server.',
    )
  })
})

describe('[L9-14] empty and data', () => {
  it('shows the empty state in the card under its header, whose one button runs (E4a)', async () => {
    const q = fakeQuery()
    const { cleared } = page(q)
    await arrive(q, [])
    expect(document.querySelector('thead')?.textContent).toBe('AccountBalance')
    expect(text()).toContain('No accounts match this filter.')
    const button = [...document.querySelectorAll('button')].find((b) => b.textContent.trim() === 'Clear filter')
    button?.click()
    expect(cleared()).toBe(1)
  })
})

describe('[L9-14] [BL-0092] a first read that fails (E5a)', () => {
  it('shows the error in place of the card, in the server words, with the safe sentence only when the server said so', async () => {
    const q = fakeQuery()
    page(q)
    await fail(
      q,
      decodeError(503, {
        error: {
          code: 'ENGINE_STOPPED',
          class: 'unavailable',
          message: 'The ledger engine stopped while working on this.',
          data_safe: true,
          next_step: 'Try again. If it happens again, copy the diagnostics and report a problem.',
          issues: [],
          retryable: true,
          retry_after_ms: null,
          details: { reason: 'crashed' },
          correlation_id: 'r1',
          outcome: 'not_saved', // S1052: the server's outcome for the code
        },
        meta: { request_id: 'r1', workspace_id: null, ledger_version: null, config_version: null },
      }),
    )
    expect(card()).toBeNull()
    const alert = document.querySelector('[role="alert"]')?.textContent ?? ''
    expect(alert).toContain('The ledger engine stopped while working on this.')
    expect(alert).toContain('Your ledger files are safe.')
    expect(alert).toContain('Try again. If it happens again')
  })

  it('never says the files are safe for a client code (the client cannot know)', async () => {
    const q = fakeQuery()
    page(q)
    await fail(q, clientError('CLIENT_NETWORK'))
    expect(text()).not.toContain('safe')
  })

  it("a thrown value that is no app error shows CLIENT_UNEXPECTED's words (held equal to src/api)", async () => {
    const unexpected = clientError('CLIENT_UNEXPECTED')
    expect([UNEXPECTED.message, UNEXPECTED.nextStep, UNEXPECTED.errorClass]).toEqual([
      unexpected.message,
      unexpected.nextStep,
      unexpected.errorClass,
    ])
    const q = fakeQuery()
    page(q)
    await fail(q, new Error('a bug: /some/where'))
    expect(document.querySelector('[role="alert"]')?.textContent).toContain(unexpected.message)
    expect(text()).not.toContain('/some/where')
  })

  it('[INV-33] does not take focus; Try again moves focus to the heading, then back to Try again if it fails again', async () => {
    const q = fakeQuery()
    page(q)
    const before = document.activeElement
    await fail(q)
    expect(document.activeElement).toBe(before)
    const tryAgain = () => [...document.querySelectorAll('button')].find((b) => b.textContent.trim() === 'Try again')
    tryAgain()?.click()
    await nextTick()
    await nextTick()
    expect(document.activeElement?.tagName).toBe('H1')
    expect(q.reads).toBe(1)
    await fail(q)
    await advance(LOADING_DELAY_MS + LOADING_MIN_MS)
    await flushPromises()
    expect(document.activeElement).toBe(tryAgain())
  })

  it('a double press while the read runs makes one request', async () => {
    const q = fakeQuery()
    page(q)
    await fail(q)
    const button = [...document.querySelectorAll('button')].find((b) => b.textContent.trim() === 'Try again')
    button?.click()
    button?.click()
    expect(q.reads).toBe(1)
  })
})

describe('[L9-14] reading again with data on screen (E3, E6a)', () => {
  it('keeps the data and shows the bar and Updating once the re-read passes the delay', async () => {
    const q = fakeQuery()
    const { state } = page(q)
    await arrive(q, ['Assets:Bank'])
    q.isFetching.value = true
    await nextTick()
    expect(document.querySelector('[role="progressbar"]')).toBeNull() // under the delay: no flash
    await advance(LOADING_DELAY_MS)
    expect(document.querySelector('[role="progressbar"]')?.getAttribute('aria-label')).toBe('Updating the accounts')
    expect(state.updating.value).toBe(true)
    expect(text()).toContain('Assets:Bank')
  })

  it('a failed re-read keeps the data under a strip with the time it was read, and Try again reads once', async () => {
    const q = fakeQuery()
    page(q)
    await arrive(q, ['Assets:Bank'], 1_796_135_520_000)
    q.isFetching.value = true
    await fail(q)
    expect(text()).toContain('Assets:Bank')
    const strip = document.querySelector('[role="alert"]')?.textContent ?? ''
    // 2026-12-01 14:32 UTC in the app's time zone (Tokyo, UTC+9; BL-1048: the injected zone, never the computer's)
    expect(strip).toContain('read at 23:32.')
    const button = [...document.querySelectorAll('button')].find((b) => b.textContent.trim() === 'Try again')
    button?.click()
    button?.click()
    expect(q.reads).toBe(1)
    await arrive(q, ['Assets:Bank', 'Assets:Cash'])
    expect(text()).not.toContain('Could not update')
  })
})

describe('[BL-0092] one text for "Still working…"', () => {
  it("is engine-jobs §11's msg:still_working, as the backend renders it (design/generated/engine-job-texts.md)", () => {
    const texts = readFileSync(resolve(import.meta.dirname, '../../../../design/generated/engine-job-texts.md'), 'utf8')
    const row = texts.split('\n').find((line) => line.startsWith('| `msg:still_working` |'))
    expect(row?.split('|').at(-2)?.trim()).toBe(STILL_WORKING)
  })
})

describe('[L9-14] S0203 round 1', () => {
  const unmendable = () =>
    decodeError(503, {
      error: {
        code: 'ENGINE_UNAVAILABLE',
        class: 'unavailable',
        message: 'This installation is damaged.',
        data_safe: true,
        next_step: 'Please reinstall Finzytrack.',
        issues: [],
        retryable: false,
        retry_after_ms: null,
        details: { reason: 'incompatible' },
        correlation_id: 'r1',
        outcome: 'not_saved', // S1052: the server's outcome for the code
      },
      meta: { request_id: 'r1', workspace_id: null, ledger_version: null, config_version: null },
    })

  it('V3: a failed re-read Try again cannot mend offers no Try again; the strip says the server words', async () => {
    const q = fakeQuery()
    page(q)
    await arrive(q, ['Assets:Bank'])
    q.isFetching.value = true
    await fail(q, unmendable())
    const buttons = [...document.querySelectorAll('button')].map((b) => b.textContent.trim())
    expect(buttons).not.toContain('Try again')
    const strip = document.querySelector('[role="alert"]')?.textContent ?? ''
    expect(strip).toContain('This installation is damaged. Your ledger files are safe. Please reinstall Finzytrack.')
    expect(text()).toContain('Assets:Bank')
  })

  it('V4: a query that does not read (enabled: false) and has nothing shows nothing, never "Still working…"', async () => {
    const q = fakeQuery()
    q.isFetching.value = false // Vue Query's state for `enabled: false`
    page(q)
    await advance(60_000)
    expect(text()).not.toContain(STILL_WORKING)
    expect(skeleton()).toBe(0)
    expect(card()?.getAttribute('aria-busy')).toBe('false')
  })
})

describe('[L9-14] S0233: the table mode (the DataTable is the content)', () => {
  function tablePage(q: ReturnType<typeof fakeQuery>) {
    const wrapper = mount(
      component(() => {
        const view = useQueryState<Rows>(q, { isEmpty: (rows) => rows.length === 0 })
        return () =>
          h('main', [
            h('h1', { tabindex: '-1' }, 'Transactions'),
            h(
              QueryState<Rows>,
              { state: view, noun: 'transactions', columns: 7, table: true },
              {
                // the own card's slots are typed as present; table mode never draws them
                head: () => null,
                empty: () => null,
                default: () => null,
                table: () => h('div', { id: 'the-table' }, `kind ${view.kind.value}`),
              },
            ),
          ])
      }),
      { attachTo: document.body, global: ZONE },
    )
    mounted.push(wrapper)
  }
  const table = () => document.querySelector('#the-table')

  it('draws the table slot in every state but the error, and none of its own card', async () => {
    const q = fakeQuery()
    tablePage(q)
    await advance(LOADING_DELAY_MS)
    expect(table()?.textContent).toBe('kind loading')
    expect(card()).toBeNull()
    expect(document.querySelector('table')).toBeNull()
    await arrive(q, [])
    await advance(LOADING_MIN_MS) // the loading look is kept its minimum
    expect(table()?.textContent).toBe('kind empty')
    await arrive(q, ['t1'])
    expect(table()?.textContent).toBe('kind data')
  })
  it('keeps the stale strip above the table after a failed re-read', async () => {
    const q = fakeQuery()
    tablePage(q)
    await arrive(q, ['t1'])
    q.isFetching.value = true
    await fail(q)
    expect(table()).not.toBeNull()
    expect(document.querySelector('[role="alert"]')?.textContent).toContain('Could not update the transactions.')
  })
  it('a first read that fails shows the error in place of the table', async () => {
    const q = fakeQuery()
    tablePage(q)
    await fail(q)
    await advance(LOADING_MIN_MS)
    expect(table()).toBeNull()
    expect(text()).toContain('Try again')
  })
})

describe('[BL-0442] S0255: the page’s own next step in the stale strip (the S0252 verifier’s F5)', () => {
  const damaged = () =>
    decodeError(503, {
      error: {
        code: 'TRAIL_RECORDS_DAMAGED',
        class: 'unavailable',
        message: 'Finzytrack cannot show its activity list: a change record in it is damaged.',
        data_safe: true,
        next_step: 'Set aside the damaged change records, then show the list again.',
        issues: [],
        retryable: false,
        retry_after_ms: null,
        details: null,
        correlation_id: 'r1',
        outcome: null, // S1052: the server's outcome for the code
      },
      meta: { request_id: 'r1', workspace_id: null, ledger_version: null, config_version: null },
    })
  function actionPage(q: ReturnType<typeof fakeQuery>, busy = false) {
    const pressed: string[] = []
    const wrapper = mount(
      component(() => {
        const view = useQueryState<Rows>(q, { isEmpty: (rows) => rows.length === 0 })
        return () =>
          h('main', [
            h('h1', { tabindex: '-1' }, 'Activity'),
            h(
              QueryState<Rows>,
              {
                state: view,
                noun: 'activity list',
                columns: 6,
                table: true,
                errorAction: (f: { code: string }) =>
                  f.code === 'TRAIL_RECORDS_DAMAGED' ? 'Set aside damaged records…' : null,
                errorActionBusy: busy,
                onErrorAction: (f: { code: string }) => pressed.push(f.code),
              },
              { head: () => null, empty: () => null, default: () => null, table: () => h('div', 'rows') },
            ),
          ])
      }),
      { attachTo: document.body, global: ZONE },
    )
    mounted.push(wrapper)
    return pressed
  }
  const button = (label: string) =>
    [...document.querySelectorAll<HTMLButtonElement>('button')].find((b) => b.textContent.trim() === label)

  it('a stale error with a next step of the page: the strip offers it, and a press says so', async () => {
    const q = fakeQuery()
    const pressed = actionPage(q)
    await arrive(q, ['c1'])
    q.isFetching.value = true
    await fail(q, damaged())
    expect(document.querySelector('[role="alert"]')?.textContent).toContain('a change record in it is damaged')
    const b = button('Set aside damaged records…')
    expect(b).toBeDefined()
    b?.click()
    await nextTick()
    expect(pressed).toEqual(['TRAIL_RECORDS_DAMAGED'])
  })
  // @regression-guard (S0255): the must-pass beside the step above
  it('must not pass: the step offered for a stale error the page has none for', async () => {
    const q = fakeQuery()
    actionPage(q)
    await arrive(q, ['c1'])
    q.isFetching.value = true
    await fail(q)
    expect(button('Set aside damaged records…')).toBeUndefined()
    expect(button('Try again')).toBeDefined()
  })
  it('while the step runs, the button says it is busy, and a press asks nothing more', async () => {
    const q = fakeQuery()
    const pressed = actionPage(q, true)
    await arrive(q, ['c1'])
    q.isFetching.value = true
    await fail(q, damaged())
    expect(button('Set aside damaged records…')?.getAttribute('aria-busy')).toBe('true')
    button('Set aside damaged records…')?.click()
    await nextTick()
    expect(pressed).toEqual([])
  })
})
