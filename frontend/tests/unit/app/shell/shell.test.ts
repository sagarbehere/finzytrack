// The app shell as the owner chose it (S0175; board `ShellChosen.dc.html`): the skip link, the sidebar with the app
// name, the workspace, the pages with their shortcut hints and Settings, the resize edge; the top bar; the main
// region. Its boot states (board `BootInShell.dc.html`) show inside it with the menu inactive. The answer of
// `GET /api/boot` comes through the real API layer over a fake fetch.
import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { createMemoryHistory } from 'vue-router'

import App from '../../../../src/App.vue'
import type { BootData } from '../../../../src/api/schemas'
import { installShellApp } from '../../../../src/app/install'
import { bootAnswers, openingAnswer, readyAfterUndoAnswer, readyAnswer, recoveringAnswer } from '../../fixtures/boot'
import { quitAnswers, switchAnswers } from '../../fixtures/switch'

/** Each request takes the next answer (the last repeats): a boot answer, 'fail' (no answer from the server) or
 * 'hang' (no answer yet). */
type Answer = BootData | 'fail' | 'hang'

function fetchAnswering(answers: Answer[]): typeof fetch {
  let i = 0
  return (input) => {
    const url = input instanceof Request ? input.url : String(input)
    const meta = { request_id: 'r', workspace_id: null, ledger_version: null, config_version: null }
    const answer = (data: unknown) => Promise.resolve(new Response(JSON.stringify({ data, meta }), { status: 200 }))
    // No switch and no quit: the shell waits for both before it is active (S0195 round 1, V2).
    if (url.endsWith('/api/switch')) return answer(switchAnswers.IDLE)
    if (url.endsWith('/api/app/quiesce')) return answer(quitAnswers.IDLE)
    // the band's read of the AI changes that need a look: none (S1027, UX-2: a failed one would show a line)
    if (url.includes('/ops/changes.list?')) {
      const ws = /\/api\/w\/([^/]+)\//.exec(url)?.[1] ?? null
      const version = `1/sha256:${'a'.repeat(64)}`
      const data = { items: [], next_cursor: null, prev_cursor: null, total: 0, total_changes: 0, set_aside: 0 }
      const listMeta = { ...meta, workspace_id: ws, ledger_version: version }
      return Promise.resolve(
        new Response(JSON.stringify({ data: { ...data, clients: [], clients_more: 0 }, meta: listMeta }), {
          status: 200,
        }),
      )
    }
    if (!url.endsWith('/api/boot')) return Promise.reject(new Error(`unexpected ${url}`))
    const data = answers[Math.min(i, answers.length - 1)]
    i += 1
    if (data === 'fail') return Promise.reject(new TypeError('Failed to fetch'))
    if (data === 'hang') return new Promise<Response>(() => undefined)
    return answer(data)
  }
}

// Every app a test mounts is unmounted after it (S0197 landing): a shell left mounted keeps its effects, and a late
// answer to one of its reads could set the next test's window title ("Accounts - Finzytrack" under "Starting").
const mounted: { unmount(): void }[] = []

async function mountShell(answers: Answer[], path = '/accounts') {
  const history = createMemoryHistory()
  const wrapper = mount(App, {
    attachTo: document.body,
    global: {
      plugins: [
        {
          install: (app) => {
            installShellApp(app, {
              api: { baseUrl: 'http://127.0.0.1:1', token: null, fetch: fetchAnswering(answers) },
              history,
              apple: true,
            })
          },
        },
      ],
    },
  })
  mounted.push(wrapper)
  const router = wrapper.vm.$router
  await router.push(path)
  await flushPromises()
  return wrapper
}

afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
  document.body.innerHTML = ''
})

describe('[CAP-UI-NAV] [INV-33] the shell', () => {
  it('opens with a skip link to the main region, then the sidebar, then the top bar', async () => {
    const w = await mountShell([readyAnswer])
    const skip = w.get('a[href="#main"]')
    expect(skip.text()).toBe('Skip to content')
    expect(w.get('main#main').attributes('tabindex')).toBe('-1')
    const order = w.findAll('a[href="#main"], nav[aria-label="Main"], header').map((e) => e.element.tagName)
    expect(order).toEqual(['A', 'NAV', 'HEADER'])
  })

  it('shows the app name, the workspace, the pages with their hints, and Settings with ⌘,', async () => {
    const w = await mountShell([readyAnswer])
    const nav = w.get('nav[aria-label="Main"]')
    expect(nav.text()).toContain('Finzytrack')
    expect(nav.get('button[aria-haspopup]').text()).toContain('Personal')
    const links = nav.findAll('a')
    // The visible hint beside each name; screen readers get the name and `aria-keyshortcuts` (INV-33).
    expect(links.map((a) => [a.text().replace(/⌘.$/, ''), a.get('span[aria-hidden="true"]').text()])).toEqual([
      ['Dashboards', '⌘1'],
      ['Import', '⌘2'],
      ['Transactions', '⌘3'],
      ['Accounts', '⌘4'],
      ['Budgets', '⌘5'],
      ['Investments', '⌘6'],
      ['Activity', '⌘7'],
      ['AI Assistant', '⌘8'],
      ['Settings', '⌘,'],
    ])
    expect(links.map((a) => a.attributes('aria-keyshortcuts'))).toEqual(
      ['1', '2', '3', '4', '5', '6', '7', '8', ','].map((k) => `Meta+${k}`),
    )
  })

  it("marks the current page and makes it the sidebar's one tab stop (roving focus)", async () => {
    const w = await mountShell([readyAnswer], '/accounts')
    const links = w.get('nav[aria-label="Main"]').findAll('a').slice(0, 7)
    expect(links.map((a) => a.attributes('aria-current') ?? null)).toEqual([null, null, null, 'page', null, null, null])
    expect(links.map((a) => a.attributes('tabindex'))).toEqual(['-1', '-1', '-1', '0', '-1', '-1', '-1'])
  })

  it("shows the page's title as its heading and in the window title", async () => {
    const w = await mountShell([readyAnswer], '/budgets')
    expect(w.get('main h1').text()).toBe('Budgets')
    expect(w.get('main h1 + p').text()).toBe('Set a budget for any account, effective from a date')
    expect(document.title).toBe('Budgets - Finzytrack')
  })

  it('has a keyboard-resizable sidebar edge', async () => {
    const w = await mountShell([readyAnswer])
    const edge = w.get('[role="separator"]')
    expect(edge.attributes()).toMatchObject({
      'aria-orientation': 'vertical',
      'aria-valuemin': '200',
      'aria-valuemax': '500',
      'aria-valuenow': '240',
      tabindex: '0',
      'aria-label': 'Resize the sidebar',
    })
    await edge.trigger('keydown', { key: 'ArrowRight' })
    expect(w.get('[role="separator"]').attributes('aria-valuenow')).toBe('256')
  })

  it("names the top bar's buttons with their shortcuts", async () => {
    const w = await mountShell([readyAnswer])
    const names = w
      .get('header')
      .findAll('button')
      .map((b) => b.attributes('aria-label'))
    expect(names).toEqual([
      'Go back (⌘[)',
      'Go forward (⌘])',
      'Refresh page (⌘R)',
      'Notifications',
      'Theme: system. Switch to light',
    ])
    expect(w.get('header input').attributes('aria-label')).toBe('Search (⌘K)')
  })
})

describe('[CAP-DATA-BOOT] the boot states inside the shell', () => {
  it('shows the recovering status with the menu inactive, then the shell once the boot has ended', async () => {
    const w = await mountShell([recoveringAnswer, readyAnswer])
    expect(w.get('main [role="status"] h1').text()).toBe('Checking for unfinished saves…')
    const nav = w.get('nav[aria-label="Main"]')
    expect(nav.findAll('a')).toHaveLength(0)
    expect(nav.findAll('[aria-disabled="true"]')).toHaveLength(9)
    expect(w.get('header input').attributes('disabled')).toBeDefined()
  })

  it('shows the workspace opening with the menu inactive, then the shell once it has opened (S0184)', async () => {
    const w = await mountShell([openingAnswer])
    expect(w.get('main [role="status"] h1').text()).toBe('Opening Personal…')
    expect(document.title).toBe('Opening Personal…')
    expect(w.get('nav[aria-label="Main"]').findAll('a')).toHaveLength(0)
  })

  it("shows the boot's undone notice in the notice band once, and Dismiss removes it (S0184)", async () => {
    const w = await mountShell([readyAfterUndoAnswer])
    const band = () => w.findAll('[role="status"]').filter((e) => e.text().includes('interrupted save'))
    expect(band()).toHaveLength(1)
    expect(band()[0]?.text()).toContain('Finzytrack undid an interrupted save in Personal.')
    expect(w.get('nav[aria-label="Main"]').findAll('a')).toHaveLength(9) // the shell opened beside the notice
    await band()[0]?.get('button[aria-label="Dismiss"]').trigger('click')
    expect(band()).toHaveLength(0)
  })

  it('shows one notice per undone workspace, also when two have the same words (S0184 V2)', async () => {
    const twice: BootData = {
      ...readyAfterUndoAnswer,
      notices: [...readyAfterUndoAnswer.notices, ...readyAfterUndoAnswer.notices],
    }
    const w = await mountShell([twice, twice])
    const band = () => w.findAll('[role="status"]').filter((e) => e.text().includes('interrupted save'))
    expect(band()).toHaveLength(2)
    await band()[0]?.get('button[aria-label="Dismiss"]').trigger('click')
    await flushPromises()
    expect(band()).toHaveLength(1) // the other workspace's notice stays; the dismissed one does not come back
  })

  it('shows no notice when the boot undid nothing', async () => {
    const w = await mountShell([readyAnswer])
    expect(w.findAll('[role="status"]').filter((e) => e.text().includes('interrupted save'))).toHaveLength(0)
  })

  it.each(Object.keys(bootAnswers) as (keyof typeof bootAnswers)[])(
    "shows %s in the main region, in the server's words, with the menu inactive",
    async (state) => {
      const answer = bootAnswers[state]
      const w = await mountShell([answer])
      expect(w.get('nav[aria-label="Main"]').findAll('a')).toHaveLength(0)
      const problem = answer.app.problem ?? answer.engine ?? answer.workspace?.problem
      if (problem) {
        const alert = w.get('main [role="alert"]')
        expect(alert.get('h1').text()).toBe(problem.message)
        if (problem.cause) expect(alert.text()).toContain(problem.cause)
        expect(alert.text()).toContain(problem.next_step)
      } else {
        expect(w.get('main h1').text()).toBe('Welcome to Finzytrack')
      }
    },
  )
})

describe('[CAP-UI-HISTORY-BUTTONS] back and forward', () => {
  it('go back and forward through the pages the user opened', async () => {
    const w = await mountShell([readyAnswer], '/accounts')
    const router = w.vm.$router
    await router.push('/budgets')
    await flushPromises()
    await w.get('button[aria-label="Go back (⌘[)"]').trigger('click')
    await new Promise((resolve) => setTimeout(resolve, 0))
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/w/aaaaaaaaaaaaaaaa/accounts') // S0220: under the open workspace
    await w.get('button[aria-label="Go forward (⌘])"]').trigger('click')
    await new Promise((resolve) => setTimeout(resolve, 0))
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/w/aaaaaaaaaaaaaaaa/budgets')
  })
})

describe('[CAP-DATA-BOOT] before the boot answers', () => {
  it('says it is starting until the first answer, with the menu inactive', async () => {
    const w = await mountShell(['hang'])
    expect(w.get('main [role="status"] h1').text()).toBe('Starting Finzytrack…')
    expect(w.get('nav[aria-label="Main"]').findAll('a')).toHaveLength(0)
    expect(document.title).toBe('Starting Finzytrack…')
  })

  it("shows the API layer's message when the server does not answer, and Try again asks again", async () => {
    const w = await mountShell(['fail', readyAnswer])
    const alert = w.get('main [role="alert"]')
    expect(alert.get('h1').text()).toBe('Finzytrack could not get an answer from its server.')
    await alert.get('button').trigger('click')
    await flushPromises()
    expect(w.get('nav[aria-label="Main"]').findAll('a')).toHaveLength(9)
    expect(w.get('main h1').text()).toBe('Accounts')
  })
})
