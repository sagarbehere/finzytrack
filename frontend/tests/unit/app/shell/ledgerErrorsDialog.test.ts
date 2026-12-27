// [CAP-NOTIFY-SERVER] BL-1048 (S1041 verifier V2): the load-errors dialog's Copy goes through the app's one clipboard
// route (`useClipboard`); "Errors copied" only when the port says the copy was made. Invented errors only (INV-23).
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { h, type App } from 'vue'

import type { LedgerErrorsData } from '../../../../src/api/schemas'
import LedgerErrorsDialog from '../../../../src/app/shell/LedgerErrorsDialog.vue'
import { installClipboard } from '../../../../src/components/app/clipboard'
import { dismissAllToasts, toastEntries } from '../../../../src/components/app/useToasts'
import { parseUntrustedText } from '../../../../src/domain/brands'

const ERRORS: LedgerErrorsData = {
  total: 2,
  errors: [
    {
      id: 1,
      source_file: parseUntrustedText('main.beancount'),
      line_number: 12,
      message: parseUntrustedText('Invented error one'),
      error_type: parseUntrustedText('ParserError'),
    },
    {
      id: 2,
      source_file: null,
      line_number: null,
      message: parseUntrustedText('Invented error two'),
      error_type: parseUntrustedText('ValidationError'),
    },
  ],
}
const mounted: VueWrapper[] = []
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
  dismissAllToasts()
  document.body.innerHTML = ''
})

async function openWith(copy: (t: string) => Promise<boolean>): Promise<void> {
  const w = mount(
    { setup: () => () => h(LedgerErrorsDialog, { errors: ERRORS, workspace: 'Demo', copyKey: '⌘C', open: true }) },
    {
      attachTo: document.body,
      global: {
        plugins: [
          {
            install: (app: App) => {
              installClipboard(app, copy)
            },
          },
        ],
      },
    },
  )
  mounted.push(w)
  await flushPromises()
  const button = [...document.querySelectorAll<HTMLButtonElement>('button')].find(
    (b) => b.textContent.trim() === 'Copy',
  )
  button?.click()
  await flushPromises()
}

describe('[BL-1048] Copy in the load-errors dialog', () => {
  it('copies the listed lines through the port and says "Errors copied"', async () => {
    const copied: string[] = []
    await openWith((t) => {
      copied.push(t)
      return Promise.resolve(true)
    })
    expect(copied).toHaveLength(1)
    expect(copied[0]).toContain('Invented error one')
    expect(copied[0]).toContain('Invented error two')
    expect(toastEntries.value.map((t) => t.title)).toEqual(['Errors copied'])
  })

  it('must not pass: a refused copy claims nothing and names the copy key', async () => {
    await openWith(() => Promise.resolve(false))
    expect(toastEntries.value.map((t) => t.title)).toEqual(['Finzytrack could not copy the errors.'])
    expect(toastEntries.value[0]?.body).toBe('Select the list and copy it with ⌘C.')
  })
})
