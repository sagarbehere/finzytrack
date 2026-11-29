// What the shell's buttons and shortcuts do (S0175), in one place so a key and a button never differ: open a page,
// go back or forward in the window's history (the desktop window has no browser chrome, CAP-UI-HISTORY-BUTTONS), and
// refresh, which reloads the page as v0.3's Refresh did.
import { useRouter } from 'vue-router'

import { pageById, type PageId } from './pages'

export function useShellActions() {
  const router = useRouter()
  return {
    goTo(page: PageId): void {
      void router.push(pageById(page).path)
    },
    back(): void {
      router.back()
    },
    forward(): void {
      router.forward()
    },
    refresh(): void {
      window.location.reload()
    },
  }
}
