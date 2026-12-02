// The shell's notices (CAP-NOTIFY-PANEL, CAP-NOTIFY-SERVER; S0175): the band under the top bar shows standing notices
// (a ledger with errors, a plugin not loaded), and the bell lists notifications with an unread count. One typed store
// per app (`createNotices`, provided by `installNotices`), never a module-level store (EP-04). Nothing fills it yet:
// the server's notices and the error sink's history are its sources to come (BL-0331), so the band and the bell stay
// empty rather than show invented content.
import {
  computed,
  inject,
  provide,
  readonly,
  shallowRef,
  type App,
  type ComputedRef,
  type InjectionKey,
  type Ref,
} from 'vue'

type NoticeTone = 'warning' | 'error' | 'info'

interface BandNotice {
  readonly id: string
  readonly tone: NoticeTone
  /** One short sentence, shown first in bold. */
  readonly title: string
  readonly body: string
}

interface Notification {
  readonly id: string
  readonly title: string
  readonly body?: string
  readonly read: boolean
}

/** The notifications kept: a bounded history (INV-10). */
const NOTIFICATION_HISTORY = 50

export interface Notices {
  readonly band: Readonly<Ref<readonly BandNotice[]>>
  /** Newest first. */
  readonly items: Readonly<Ref<readonly Notification[]>>
  readonly unread: ComputedRef<number>
  /** Shows `notice` in the band, replacing one with the same id. */
  show(notice: BandNotice): void
  dismiss(id: string): void
  notify(n: Omit<Notification, 'read'>): void
  /** Marks one notification read (a press on its toast: CAP-NOTIFY-TOASTS, S0206); an id it does not hold, nothing. */
  markRead(id: string): void
  markAllRead(): void
}

export function createNotices(limit = NOTIFICATION_HISTORY): Notices {
  const band = shallowRef<readonly BandNotice[]>([])
  const items = shallowRef<readonly Notification[]>([])
  return {
    band: readonly(band),
    items: readonly(items),
    unread: computed(() => items.value.filter((n) => !n.read).length),
    show(notice) {
      band.value = [...band.value.filter((n) => n.id !== notice.id), notice]
    },
    dismiss(id) {
      band.value = band.value.filter((n) => n.id !== id)
    },
    notify(n) {
      items.value = [{ ...n, read: false }, ...items.value].slice(0, limit)
    },
    markRead(id) {
      if (!items.value.some((n) => n.id === id && !n.read)) return
      items.value = items.value.map((n) => (n.id === id ? { ...n, read: true } : n))
    },
    markAllRead() {
      items.value = items.value.map((n) => ({ ...n, read: true }))
    },
  }
}

const noticesKey: InjectionKey<Notices> = Symbol('ft-notices')

export function installNotices(app: App, notices: Notices): void {
  app.provide(noticesKey, notices)
}

/** For a part with its own store (the dev gallery's notice band, S0202): its children read `notices`. */
export function provideNotices(notices: Notices): void {
  provide(noticesKey, notices)
}

export function useNotices(): Notices {
  const notices = inject(noticesKey)
  if (notices === undefined) throw new Error('useNotices: no notices installed')
  return notices
}
