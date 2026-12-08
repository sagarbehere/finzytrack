// The shell's notices (CAP-NOTIFY-PANEL, CAP-NOTIFY-SERVER; S0175, S0207): the band under the top bar shows standing
// notices (a ledger with errors, a failed focus check, an undone save), and the bell lists notifications with an
// unread count. One typed store per app (`createNotices`, provided by `installNotices`), never a module-level store
// (EP-04).
// - The band (S0207; the owner's pick P3a): a notice may carry an action (Show details) and a signature, and (S0257)
//   may have no Dismiss (`dismissible: false`: it leaves only when its source withdraws it). Dismiss
//   remembers the dismissed signature per id for the session, so `show` of the same signature shows nothing until it
//   changes (v0.3's "dismissed per session by signature"), unless the caller asks `again` (a press asked for it);
//   a notice with no signature is never remembered. `withdraw` removes a notice its source no longer reports. The band
//   holds notices about the ledger's data first, then advisories, each rank in arrival order (S0212 fix round 2;
//   owner, 2026-12-03: "Data notices first (Recommended)"); the cap applies after that order.
// - The bell (S0207; the owner's pick P4a): each entry has a tone, a time from the injected clock (EP-10, IMP-0101), a
//   body and facts (the code and a reference for a report). A notify of an id it holds replaces that entry, newest
//   first and unread again (a repeat of a toast). Bounded at NOTIFICATION_HISTORY (INV-10) and pruned after
//   NOTIFICATION_MAX_AGE_MS (`prune`, run by the shell every minute).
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

import { nowMs } from '../../platform/clock'

export type NotificationTone = 'info' | 'success' | 'warning' | 'error'

interface NoticeAction {
  readonly label: string
  readonly run: () => void
}

/** Where a band notice ranks (S0212 fix round 2; owner, 2026-12-03: "Data notices first (Recommended)"): `data`, a
 * notice about the ledger's data (load errors, a failed focus check, lost edits, an undone save, what a recovery action
 * did); `advice`, an advisory about the setup (the drive notices: saves there are best effort). Every notice states
 * its own: there is no default. */
type NoticeRank = 'data' | 'advice'
const RANK_ORDER: Readonly<Record<NoticeRank, number>> = { data: 0, advice: 1 }

/** The band's order: data notices, then advisories; within a rank, arrival order (a stable sort). */
function ranked(list: readonly BandNotice[]): readonly BandNotice[] {
  return [...list].sort((a, b) => RANK_ORDER[a.rank] - RANK_ORDER[b.rank])
}

export interface BandNotice {
  readonly id: string
  readonly tone: 'warning' | 'error' | 'info'
  /** Data notices first, then advisories (`NoticeRank`). */
  readonly rank: NoticeRank
  /** One short sentence, shown first in bold. */
  readonly title: string
  readonly body: string
  /** A button before Dismiss (Show details). */
  readonly action?: NoticeAction
  /** What the notice says, for "dismissed per session": a dismissed signature is not shown again. */
  readonly signature?: string
  /** False: the band draws no Dismiss and `dismiss` leaves it (S0257: a broken reconciled balance by an agent leaves
   * the band only when the change is reviewed or undone, S-U2 "The band and the bell"). Default true. */
  readonly dismissible?: boolean
}

interface NotificationFacts {
  readonly code: string
  /** The reference for a report (the answer's correlation id), when there is one. */
  readonly reference: string | null
}

export interface Notification {
  readonly id: string
  readonly tone: NotificationTone
  readonly title: string
  readonly body?: string
  readonly facts?: NotificationFacts
  /** When it was recorded (ms since the epoch, the store's clock). */
  readonly at: number
  readonly read: boolean
}

interface NewNotification {
  readonly id: string
  readonly tone?: NotificationTone
  readonly title: string
  readonly body?: string | undefined
  readonly facts?: NotificationFacts | undefined
  /** Recorded as read (an error the user saw in the error dialog). */
  readonly read?: boolean
}

/** The notifications kept: a bounded history (INV-10). */
const NOTIFICATION_HISTORY = 50
/** Entries older than this are pruned (CAP-NOTIFY-PANEL's one hour). */
export const NOTIFICATION_MAX_AGE_MS = 60 * 60_000
/** The band shows at most this many notices, then "N more notices" (INV-10; P3a). */
export const BAND_CAP = 3

export interface Notices {
  readonly band: Readonly<Ref<readonly BandNotice[]>>
  /** Newest first. */
  readonly items: Readonly<Ref<readonly Notification[]>>
  readonly unread: ComputedRef<number>
  /** Shows `notice` in the band, replacing one with the same id; nothing when its signature was dismissed, unless
   * `again`. */
  show(notice: BandNotice, options?: { again?: boolean }): void
  /** The user dismissed it: its signature, if any, is remembered for the session. */
  dismiss(id: string): void
  /** Its source no longer reports it; with `forget`, a dismissal of it is forgotten too. */
  withdraw(id: string, options?: { forget?: boolean }): void
  notify(n: NewNotification): void
  /** Marks one notification read (a press on its toast: CAP-NOTIFY-TOASTS, S0206); an id it does not hold, nothing. */
  markRead(id: string): void
  markAllRead(): void
  /** Empties the bell (its Clear; a change of the open workspace). */
  clear(): void
  /** Drops the entries older than NOTIFICATION_MAX_AGE_MS. */
  prune(): void
}

export function createNotices(limit = NOTIFICATION_HISTORY, now: () => number = nowMs): Notices {
  const band = shallowRef<readonly BandNotice[]>([])
  const items = shallowRef<readonly Notification[]>([])
  // the last dismissed signature per id: bounded by the ids that carry one (one per workspace, one per source)
  const dismissed = new Map<string, string>()
  return {
    band: readonly(band),
    items: readonly(items),
    unread: computed(() => items.value.filter((n) => !n.read).length),
    show(notice, options) {
      if (options?.again === true) dismissed.delete(notice.id)
      else if (notice.signature !== undefined && dismissed.get(notice.id) === notice.signature) {
        band.value = band.value.filter((n) => n.id !== notice.id)
        return
      }
      const at = band.value.findIndex((n) => n.id === notice.id)
      band.value = ranked(at < 0 ? [...band.value, notice] : band.value.map((n, i) => (i === at ? notice : n)))
    },
    dismiss(id) {
      const notice = band.value.find((n) => n.id === id)
      if (notice === undefined || notice.dismissible === false) return
      if (notice.signature !== undefined) dismissed.set(id, notice.signature)
      band.value = band.value.filter((n) => n.id !== id)
    },
    withdraw(id, options) {
      if (options?.forget === true) dismissed.delete(id)
      if (band.value.some((n) => n.id === id)) band.value = band.value.filter((n) => n.id !== id)
    },
    notify(n) {
      const entry: Notification = {
        id: n.id,
        tone: n.tone ?? 'info',
        title: n.title,
        ...(n.body === undefined ? {} : { body: n.body }),
        ...(n.facts === undefined ? {} : { facts: n.facts }),
        at: now(),
        read: n.read ?? false,
      }
      items.value = [entry, ...items.value.filter((x) => x.id !== n.id)].slice(0, limit)
    },
    markRead(id) {
      if (!items.value.some((n) => n.id === id && !n.read)) return
      items.value = items.value.map((n) => (n.id === id ? { ...n, read: true } : n))
    },
    markAllRead() {
      items.value = items.value.map((n) => ({ ...n, read: true }))
    },
    clear() {
      if (items.value.length > 0) items.value = []
    },
    prune() {
      const oldest = now() - NOTIFICATION_MAX_AGE_MS
      if (items.value.some((n) => n.at < oldest)) items.value = items.value.filter((n) => n.at >= oldest)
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
