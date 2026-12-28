// [L9-05] [L9.M-6] The icon-only button (ADR-0035's `IconButton`, "label required"; S0175, S0200). Its name is required
// and never blank; it comes in the shell's two sizes; it can be another component's trigger (the bell's popover), so
// every icon-only button in app code is this one (the lint refuses an icon-size Button elsewhere: gates.test.ts).
// L9.M-6: its tooltip is drawn in the popup layer of its landmark or dialog (`data-slot="ft-popups"`, outside any scroller
// there, so it is not clipped), and in place where no layer is given.
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, type VNodeChild } from 'vue'

import DialogShell from '../../../src/components/app/DialogShell.vue'
import IconButton from '../../../src/components/app/IconButton.vue'
import PopupLayer from '../../../src/components/app/PopupLayer.vue'
import { Popover, PopoverContent, PopoverTrigger } from '../../../src/components/ui/popover'
import { TooltipProvider } from '../../../src/components/ui/tooltip'

const mounted: VueWrapper[] = []
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
  document.body.innerHTML = ''
  vi.restoreAllMocks()
})

// One component call site in this file (vue/one-component-per-file).
const attach = (render: () => VNodeChild): VueWrapper => {
  const wrapper = mount(defineComponent({ setup: () => render }), { attachTo: document.body })
  mounted.push(wrapper)
  return wrapper
}

const iconButton = (props: {
  label: string
  size?: 'icon' | 'icon-sm'
  class?: string
  outOfTabOrder?: boolean
  keepsFocus?: boolean
}) => h(IconButton, props, () => h('svg', { 'aria-hidden': 'true' }))
const button = (name: string): HTMLElement => {
  const found = document.querySelector<HTMLElement>(`button[aria-label="${name}"]`)
  if (!found) throw new Error(`no button ${name}`)
  return found
}
/** Opens the tooltip the way a keyboard user does: focus on the trigger. */
async function showTooltip(name: string): Promise<HTMLElement> {
  button(name).dispatchEvent(new FocusEvent('focus'))
  button(name).focus()
  await flushPromises()
  const tip = document.querySelector<HTMLElement>('[data-slot="ft-tooltip"]')
  if (!tip) throw new Error('no tooltip shown')
  return tip
}

describe('[L9-05] the icon button', () => {
  it('comes in the two icon sizes, icon by default', () => {
    attach(() =>
      h(TooltipProvider, () => [iconButton({ label: 'Back' }), iconButton({ label: 'Dismiss', size: 'icon-sm' })]),
    )
    expect(button('Back').getAttribute('data-size')).toBe('icon')
    expect(button('Dismiss').getAttribute('data-size')).toBe('icon-sm')
  })

  it.each(['', '   '])('refuses a blank label (%j)', (label) => {
    vi.spyOn(console, 'warn').mockImplementation(() => undefined)
    expect(() => attach(() => h(TooltipProvider, () => iconButton({ label })))).toThrow('IconButton needs a label')
  })

  // S0200 verifier V8: a shipped build does not stop rendering over a missing name; it logs it.
  it('in a shipped build, logs a blank label and draws a stand-in name instead of throwing', () => {
    vi.stubEnv('DEV', false)
    const logged = vi.spyOn(console, 'error').mockImplementation(() => undefined)
    try {
      attach(() => h(TooltipProvider, () => iconButton({ label: ' ' })))
      expect(button('Unnamed button')).toBeTruthy()
      expect(logged).toHaveBeenCalledWith('IconButton needs a label: an icon-only button must have a name')
    } finally {
      vi.unstubAllEnvs()
    }
  })

  it("keeps the caller's class after its own", () => {
    attach(() => h(TooltipProvider, () => iconButton({ label: 'Dismiss', class: 'text-notice-warning-foreground' })))
    expect(button('Dismiss').classList).toContain('text-notice-warning-foreground')
    expect(button('Dismiss').classList).not.toContain('text-muted-foreground')
  })

  it("is a popover's trigger: the popover's state and its press reach the button", async () => {
    attach(() =>
      h(TooltipProvider, () =>
        h(Popover, null, () => [
          h(PopoverTrigger, { asChild: true }, () => iconButton({ label: 'Notifications' })),
          h(PopoverContent, { 'aria-label': 'Notifications' }, () => h('p', 'No notifications.')),
        ]),
      ),
    )
    const bell = button('Notifications')
    expect(bell.getAttribute('aria-expanded')).toBe('false')
    expect(bell.getAttribute('aria-haspopup')).toBe('dialog')
    bell.click()
    await flushPromises()
    expect(bell.getAttribute('aria-expanded')).toBe('true')
    expect(document.body.textContent).toContain('No notifications.')
  })
})

describe('[L9.M-6] the tooltip is drawn in its region popup layer', () => {
  it('draws it in place when no layer is given', async () => {
    attach(() => h(TooltipProvider, () => h('section', { id: 'region' }, iconButton({ label: 'Back' }))))
    const tip = await showTooltip('Back')
    expect(tip.closest('#region')).not.toBeNull()
  })

  it("draws it in its landmark's layer, outside the scroller that holds the button", async () => {
    attach(() =>
      h(TooltipProvider, () =>
        h(
          'main',
          { id: 'main' },
          h(PopupLayer, () => h('div', { id: 'scroller' }, iconButton({ label: 'Back' }))),
        ),
      ),
    )
    const tip = await showTooltip('Back')
    expect(tip.closest('[data-slot="ft-popups"]')).not.toBeNull()
    expect(tip.closest('#main')).not.toBeNull()
    expect(tip.closest('#scroller')).toBeNull()
  })

  it("draws it inside the dialog, in the dialog's own layer, not in the layer of the region that opened it", async () => {
    attach(() =>
      h(TooltipProvider, () =>
        h(
          'main',
          { id: 'main' },
          h(PopupLayer, () =>
            h(DialogShell, { open: true, title: 'Add price' }, () => iconButton({ label: 'Copy price' })),
          ),
        ),
      ),
    )
    await flushPromises()
    const tip = await showTooltip('Copy price')
    const dialog = document.querySelector('[role="dialog"]')
    expect(dialog?.contains(tip)).toBe(true)
    expect(tip.closest('[data-slot="ft-popups"]')).not.toBeNull()
    expect(tip.closest('[data-slot="ft-dialog-body"]')).toBeNull()
  })
})

describe('[INV-33] S0233: a Tab stop unless told otherwise', () => {
  it('is a Tab stop by default, and not one out of the Tab order (the DataTable’s ⋯)', () => {
    attach(() =>
      h(TooltipProvider, null, () => [
        iconButton({ label: 'Go back' }),
        iconButton({ label: 'Actions for this row', outOfTabOrder: true }),
      ]),
    )
    // must not pass: an absent boolean prop reads false in Vue, which once took every IconButton out of the Tab order
    expect(button('Go back').hasAttribute('tabindex')).toBe(false)
    expect(button('Actions for this row').getAttribute('tabindex')).toBe('-1')
  })
})

describe('[L9-05] keepsFocus (S1051 fix round 2, M2)', () => {
  it('a press does not move focus with keepsFocus, and does without it; the click still runs', () => {
    let clicks = 0
    attach(() =>
      h(TooltipProvider, null, () => [
        h(IconButton, { label: 'Keeps', keepsFocus: true, onClick: () => (clicks += 1) }, () => 'K'),
        h(IconButton, { label: 'Moves' }, () => 'M'),
      ]),
    )
    const press = (name: string) => {
      const e = new MouseEvent('mousedown', { bubbles: true, cancelable: true })
      button(name).dispatchEvent(e)
      return e.defaultPrevented
    }
    expect(press('Keeps')).toBe(true)
    expect(press('Moves')).toBe(false)
    button('Keeps').click()
    expect(clicks).toBe(1)
  })
})

describe('[L9-05] keepsFocus keeps the caller’s own mousedown listener (S1051 round 3, V3-4)', () => {
  it('must not pass: the caller’s listener runs, and the press still keeps focus', () => {
    let downs = 0
    attach(() =>
      h(TooltipProvider, null, () =>
        h(IconButton, { label: 'Keeps', keepsFocus: true, onMousedown: () => (downs += 1) }, () => 'K'),
      ),
    )
    const e = new MouseEvent('mousedown', { bubbles: true, cancelable: true })
    button('Keeps').dispatchEvent(e)
    expect(downs).toBe(1)
    expect(e.defaultPrevented).toBe(true)
  })
})
