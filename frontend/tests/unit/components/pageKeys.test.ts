// [INV-33] BL-1048 (G2 broad review R-58): a page's keys go through `usePageKeys`, run by the shell's one key listener
// (`useShortcuts`) after its own shortcuts. A press runs the page's action with focus on the page or on nothing; never
// in a field, during an IME composition, under an open dialog or menu, with focus outside the page (the shell's bars),
// after the page is gone, while the shell blocks pages (a switch or a quit), nor without the shell's listener.
import { mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { defineComponent, h, nextTick, shallowRef, useTemplateRef, type App, type Component } from 'vue'

import { useShortcuts } from '../../../src/app/shell/useShortcuts'
import { KEYS } from '../../../src/components/app/keyActions'
import { createPageKeys, installPageKeys, usePageKeys } from '../../../src/components/app/pageKeys'

const K = KEYS.change
const mounted: VueWrapper[] = []
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
  document.body.innerHTML = ''
})

const pageOf = (name: string, ran: string[]): Component => ({
  setup() {
    const root = useTemplateRef<HTMLElement>('root')
    usePageKeys([K.looks_right, K.undo], (a) => ran.push(`${name} ${a === K.looks_right ? 'R' : 'Z'}`), root)
    return () =>
      h('div', { ref: 'root', 'data-page': name }, [
        h('h1', { tabindex: -1 }, name),
        h('input', { 'aria-label': 'Note' }),
        h('button', 'Act'),
      ])
  },
})

function mountShell(options: { shell?: boolean; blocked?: () => boolean; pages?: string[] } = {}) {
  const ran: string[] = []
  const shown = shallowRef(options.pages ?? ['one'])
  const dialog = shallowRef(false)
  const pages = new Map(shown.value.map((n) => [n, pageOf(n, ran)]))
  const Root = defineComponent({
    setup() {
      if (options.shell !== false) useShortcuts(true, () => undefined, options.blocked)
      return () =>
        h('div', [
          h('nav', [h('button', { id: 'sidebar' }, 'Accounts')]),
          ...shown.value.flatMap((n) => {
            const page = pages.get(n)
            return page === undefined ? [] : [h(page, { key: n })]
          }),
          dialog.value ? h('div', { role: 'dialog', 'data-state': 'open' }, [h('button', 'Close')]) : null,
        ])
    },
  })
  // the app's one registry, as `app/ports.ts` installs it (a provide in Root itself would not reach Root's own listener)
  const w = mount(Root, {
    attachTo: document.body,
    global: {
      plugins: [
        {
          install: (app: App) => {
            installPageKeys(app, createPageKeys())
          },
        },
      ],
    },
  })
  mounted.push(w)
  return { w, ran, shown, dialog }
}

/** ⌥R as a Mac sends it (it types ®; the registry matches its place, `KeyR`), from `target`. */
function press(target: Element, init: KeyboardEventInit = {}): KeyboardEvent {
  const e = new KeyboardEvent('keydown', {
    key: '®',
    code: 'KeyR',
    altKey: true,
    bubbles: true,
    cancelable: true,
    ...init,
  })
  target.dispatchEvent(e)
  return e
}
const el = (selector: string) => {
  const found = document.querySelector(selector)
  if (found === null) throw new Error(selector)
  return found as HTMLElement
}

describe('[INV-33] a page key runs through the shell’s one listener', () => {
  it('with focus on the page: its action runs and the press is taken', () => {
    const { ran } = mountShell()
    el('[data-page="one"] h1').focus()
    const e = press(el('[data-page="one"] h1'))
    expect(ran).toEqual(['one R'])
    expect(e.defaultPrevented).toBe(true)
    press(el('[data-page="one"] button'), { key: 'Ω', code: 'KeyZ' })
    expect(ran).toEqual(['one R', 'one Z'])
  })

  it('with focus on nothing (the body): the page’s action runs', () => {
    const { ran } = mountShell()
    press(document.body)
    expect(ran).toEqual(['one R'])
  })

  it('a key the page does not bind passes on, untaken', () => {
    const { ran } = mountShell()
    const e = press(el('[data-page="one"] h1'), { key: 'œ', code: 'KeyQ' })
    expect(ran).toEqual([])
    expect(e.defaultPrevented).toBe(false)
  })
})

describe('[INV-33] must not pass: where a page key stays silent', () => {
  it('in a field the user types in', () => {
    const { ran } = mountShell()
    const e = press(el('[data-page="one"] input'))
    expect(ran).toEqual([])
    expect(e.defaultPrevented).toBe(false)
  })

  it('during an IME composition (isComposing, or WebKit’s key code 229)', () => {
    const { ran } = mountShell()
    press(el('[data-page="one"] h1'), { isComposing: true })
    const e = new KeyboardEvent('keydown', { key: '®', code: 'KeyR', altKey: true, bubbles: true, cancelable: true })
    Object.defineProperty(e, 'keyCode', { value: 229 })
    el('[data-page="one"] h1').dispatchEvent(e)
    expect(ran).toEqual([])
  })

  it('under an open dialog, even with focus on the body', async () => {
    const { ran, dialog } = mountShell()
    dialog.value = true
    await nextTick()
    press(document.body)
    press(el('[role="dialog"] button'))
    expect(ran).toEqual([])
  })

  it('with focus in the shell’s bars, outside the page', () => {
    const { ran } = mountShell()
    press(el('#sidebar'))
    expect(ran).toEqual([])
  })

  it('a press another listener already took', () => {
    const { ran } = mountShell()
    const h1 = el('[data-page="one"] h1')
    h1.addEventListener('keydown', (e) => {
      e.preventDefault()
    })
    press(h1)
    expect(ran).toEqual([])
  })

  it('after the page is gone', async () => {
    const { ran, shown } = mountShell()
    shown.value = []
    await nextTick()
    press(document.body)
    expect(ran).toEqual([])
  })

  it('while the shell blocks pages (a switch or a quit runs)', () => {
    let blocked = true
    const { ran } = mountShell({ blocked: () => blocked })
    press(el('[data-page="one"] h1'))
    expect(ran).toEqual([])
    blocked = false
    press(el('[data-page="one"] h1'))
    expect(ran).toEqual(['one R'])
  })

  it('without the shell’s listener: the page adds none of its own', () => {
    const { ran } = mountShell({ shell: false })
    press(el('[data-page="one"] h1'))
    expect(ran).toEqual([])
  })

  it('a page with no registry installed refuses at setup', () => {
    const Lonely = pageOf('lonely', [])
    expect(() => mount(Lonely)).toThrow(/No page keys are installed/)
  })
})

describe('two pages at once (a route transition)', () => {
  it('focus in the older page runs the older page’s; focus on the body runs the newest’s', () => {
    const { ran } = mountShell({ pages: ['old', 'new'] })
    press(el('[data-page="old"] button'))
    press(document.body)
    expect(ran).toEqual(['old R', 'new R'])
  })
})

describe('an action that throws', () => {
  it('the press is taken before the action runs, and the error reaches the caller', () => {
    const keys = createPageKeys()
    const root = document.createElement('div')
    document.body.append(root)
    keys.add({
      actions: [K.looks_right],
      run: () => {
        throw new Error('boom')
      },
      root: () => root,
    })
    const e = new KeyboardEvent('keydown', { key: '®', code: 'KeyR', altKey: true, cancelable: true })
    Object.defineProperty(e, 'target', { value: root })
    expect(() => keys.press(e, true)).toThrow('boom')
    expect(e.defaultPrevented).toBe(true)
  })
})

describe('S1066: an action a page names `inField` also runs from a field (⌘S, A-transactions Δ1)', () => {
  function from(field: HTMLElement, inField: readonly (typeof KEYS.transactions.save)[]) {
    const keys = createPageKeys()
    const root = document.createElement('div')
    root.append(field)
    document.body.append(root)
    const ran: string[] = []
    keys.add({
      actions: [KEYS.transactions.save, K.looks_right],
      inField,
      run: (a) => ran.push(a.id),
      root: () => root,
    })
    return { keys, ran }
  }
  const pressOn = (target: Element, init: KeyboardEventInit) => {
    const e = new KeyboardEvent('keydown', { cancelable: true, ...init })
    Object.defineProperty(e, 'target', { value: target })
    return e
  }

  it('⌘S from the search field saves; must not pass: another page key from a field', () => {
    const input = document.createElement('input')
    const { keys, ran } = from(input, [KEYS.transactions.save])
    expect(keys.press(pressOn(input, { key: 's', code: 'KeyS', metaKey: true }), true)).toBe(true)
    expect(keys.press(pressOn(input, { key: '®', code: 'KeyR', altKey: true }), true)).toBe(false)
    expect(ran).toEqual(['transactions.save'])
  })

  it('without `inField`, a field keeps every key (BL-1048 unchanged)', () => {
    const input = document.createElement('input')
    const { keys, ran } = from(input, [])
    expect(keys.press(pressOn(input, { key: 's', code: 'KeyS', metaKey: true }), true)).toBe(false)
    expect(ran).toEqual([])
  })
})
