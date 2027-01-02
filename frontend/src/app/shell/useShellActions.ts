// What the shell's buttons and shortcuts do (S0175), in one place so a key and a button never differ: open a page,
// go back or forward in the window's history (the desktop window has no browser chrome, CAP-UI-HISTORY-BUTTONS), and
// refresh. With unsaved edits, a page change asks first (the router's guard; S0202, L9.M-3). Refresh (⌘R and the top
// bar's ↻) reads the data on screen again: every query a screen shows, joining a read already running (the owner's
// pick E10a on the batch 5 mock-up, 2026-12-01, S0203). The window, its messages and unsaved edits stay, so it asks
// nothing (S0202's question on ⌘R went with the window reload, its D11); while it reads, a page shows "Updating…"
// and its bar (E3). S0206 (BL-0323; the owner's "F2: on focus and ⌘R (Recommended)", 2026-12-01): Refresh first asks
// the focus check whether the ledger on disk changed (joining a check already running), then reads; a check that
// fails is shown through the error path and the re-read still runs (the screens read what the app has).
import { useQueryClient } from '@tanstack/vue-query'
import { isNavigationFailure, NavigationFailureType, useRouter } from 'vue-router'

import { provideReadAgain } from '../../components/app/readAgain'
import { useFocusCheck } from '../focusCheck'
import { pagePath } from '../routes'
import { useOpenWorkspace } from './openWorkspace'
import { pageById, type PageId } from './pages'

/** `open`: the open workspace's key; by default the shell's (`useOpenWorkspace`), which the shell itself passes, since
 * a component cannot read what it provides. */
export function useShellActions(open?: () => string | null) {
  const shellKey = useOpenWorkspace()
  const openKey = open ?? (() => shellKey.value)
  const router = useRouter()
  const client = useQueryClient()
  const check = useFocusCheck()
  const refresh = (): void => {
    void check.run('refresh').then(() => client.refetchQueries({ type: 'active' }, { cancelRefetch: false }))
  }
  // S2538: the shell itself (it gives `open`) lets its pages press the same Refresh
  if (open !== undefined) provideReadAgain(refresh)
  return {
    /** Open `page`; true once it is open, false when the move was refused (the user kept unsaved edits). */
    async goTo(page: PageId): Promise<boolean> {
      const key = openKey()
      const failure = await router.push(key === null ? pageById(page).path : pagePath(pageById(page), key))
      return !(
        isNavigationFailure(failure, NavigationFailureType.aborted) ||
        isNavigationFailure(failure, NavigationFailureType.cancelled)
      )
    },
    back(): void {
      router.back()
    },
    forward(): void {
      router.forward()
    },
    refresh,
  }
}
