// The clipboard (BL-1048, G2 broad review R-64): one route for every copy in the window, the table's ⌘C, a page's Copy
// link, Copy diagnostics and Settings' copies. components/app reaches neither the platform nor the app, so the app
// installs the platform's clipboard here (`app/ports.ts`); a test installs its own. A copy answers false when the
// system refused, and the caller never claims a copy then. Without a port nothing is copied, and false is answered.
import { inject, provide, type App, type InjectionKey } from 'vue'

/** Puts `text` on the clipboard; false when the system refused. */
export type CopyText = (text: string) => Promise<boolean>

const KEY: InjectionKey<CopyText> = Symbol('ft-clipboard')

export function installClipboard(app: App, copy: CopyText): void {
  app.provide(KEY, copy)
}

/** A component's own clipboard (a test's or the gallery's root). */
export function provideClipboard(copy: CopyText): void {
  provide(KEY, copy)
}

const REFUSED: CopyText = () => Promise.resolve(false)

export function useClipboard(): CopyText {
  return inject(KEY, REFUSED)
}
