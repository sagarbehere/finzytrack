// What the shell's buttons and shortcuts do (S0175), in one place so a key and a button never differ: open a page,
// go back or forward in the window's history (the desktop window has no browser chrome, CAP-UI-HISTORY-BUTTONS), and
// refresh, which reloads the page as v0.3's Refresh did. With unsaved edits, a page change asks first (the router's
// guard), and so does a refresh: "Discard unsaved changes?", reloading only on Discard (S0202, L9.M-3); a refresh after
// Discard leaves no lost-edits notice (the user chose).
import { isNavigationFailure, NavigationFailureType, useRouter } from 'vue-router'

import { confirmLeaveAll, discardForReload } from '../../components/app/useUnsavedGuard'

import { pageById, type PageId } from './pages'

export function useShellActions() {
  const router = useRouter()
  return {
    /** Open `page`; true once it is open, false when the move was refused (the user kept unsaved edits). */
    async goTo(page: PageId): Promise<boolean> {
      const failure = await router.push(pageById(page).path)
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
    async refresh(): Promise<void> {
      if (!(await confirmLeaveAll())) return
      discardForReload()
      window.location.reload()
    },
  }
}
