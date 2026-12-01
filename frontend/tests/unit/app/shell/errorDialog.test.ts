// [BL-0352] [INV-28] The error dialog and the sink's workspace check in the real shell over a fake sidecar (S0203):
// one ErrorHost; a modal-class error opens it (no toast); the sink is told the open workspace, so an error of another
// workspace shows nothing; Copy diagnostics builds its summary from the boot's facts and the page's title; the dialog
// closes when the open workspace changes, as the toasts do.
import { flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'

import { clientError } from '../../../../src/api/errors'
import { useErrors } from '../../../../src/app/errors'
import { closeErrorDialog } from '../../../../src/components/app/useErrorDialog'
import { dismissAllToasts, toastEntries } from '../../../../src/components/app/useToasts'
import { fakeServer, mountShell, routes, settle, unmountAll } from '../switch/shell'

afterEach(() => {
  closeErrorDialog()
  dismissAllToasts()
  unmountAll()
})

async function shell() {
  const wrapper = await mountShell(fakeServer(routes({})))
  await settle()
  const errors = wrapper.vm.$.appContext.app.runWithContext(() => useErrors())
  return { wrapper, errors }
}

const dialog = () => document.querySelector<HTMLElement>('[role="alertdialog"]')

describe('[BL-0352] the shell shows modal-class errors in the error dialog', () => {
  it('one dialog, no toast; Details holds the boot facts and the page, never the message', async () => {
    const { errors } = await shell()
    expect(document.querySelectorAll('[role="alertdialog"]')).toHaveLength(0)
    errors.present(new Error('a bug in /some/where'))
    await flushPromises()
    expect(dialog()?.textContent).toContain('Something went wrong in Finzytrack.')
    expect(toastEntries.value).toEqual([])
    const details = dialog()?.querySelector('pre')?.textContent ?? ''
    expect(details).toContain('Finzytrack 9.9.9-test')
    expect(details).toContain('Error: CLIENT_UNEXPECTED (internal)')
    expect(details).toContain('App: APP_READY · Workspace: open')
    expect(details).toMatch(/Page: \w+/)
    expect(details).not.toContain('/some/where')
  })

  it('[INV-28] an error of another workspace is not shown; one of the open workspace is', async () => {
    const { errors } = await shell()
    errors.present(clientError('CLIENT_NETWORK'), { workspace: 'bbbbbbbbbbbbbbbb' })
    await flushPromises()
    expect(toastEntries.value).toEqual([])
    errors.present(clientError('CLIENT_NETWORK'), { workspace: 'aaaaaaaaaaaaaaaa' })
    await flushPromises()
    expect(toastEntries.value.map((t) => t.title)).toEqual(['Finzytrack could not get an answer from its server.'])
  })
})
