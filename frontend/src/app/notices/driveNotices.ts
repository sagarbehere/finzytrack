// The open's drive notices (CAP-NOTIFY-SERVER, CAP-DATA-ENGINE-JOBS; S0212, BL-0166; engine-jobs §6.8, §11). When a
// workspace opens on a drive where saves are best effort (a USB stick, an old Mac disk, every Windows drive, a network
// share), the server's answer that opened it (`GET /api/boot`'s workspace, `GET /api/switch`'s end) carries its
// notices, keyed and in the server's words (ADR-0039); the band shows each, the first sentence in bold. Dismiss hides
// one until Finzytrack quits (owner, 2026-12-02: "This session only"; the band's own Dismiss, nothing stored).
// A notice belongs to the workspace the shell shows: its id names the key, and when the shell shows another workspace
// or none (a switch's screen), it leaves the band, its dismissal kept (A→B→A keeps it). The notices each workspace's
// last opening answer told are kept for the session (one short list per registry key), because a switch that ends with
// the old workspace still open ("stayed", or Stay after "needs the user") brings it back with an answer that tells none.
import type { DriveNotice } from '../../api/schemas'
import { splitSentence } from '../switch/view'
import type { BandNotice, Notices } from './index'

/** The band's notices for workspace `ws`, in the server's order. */
export function driveBandNotices(ws: string, told: readonly DriveNotice[]): BandNotice[] {
  return told.map((n) => {
    const words = splitSentence(n.text)
    return {
      id: `drive:${ws}:${n.key}`,
      tone: 'warning',
      rank: 'advice',
      title: words.title,
      body: words.body,
      signature: n.key,
    }
  })
}

export interface DriveNotices {
  /** The shell shows workspace `ws` (null: none); `told` is what the answer that opened it says, or null when the
   * answer says nothing of it (the workspace stayed open), so the last ones told for `ws` are shown. */
  open(ws: string | null, told: readonly DriveNotice[] | null): void
}

export function createDriveNotices(notices: Notices): DriveNotices {
  const known = new Map<string, readonly BandNotice[]>()
  let shown: readonly BandNotice[] = []
  return {
    open(ws, told) {
      if (ws !== null && told !== null) known.set(ws, driveBandNotices(ws, told))
      const next = ws === null ? [] : (known.get(ws) ?? [])
      for (const n of shown) if (!next.some((m) => m.id === n.id)) notices.withdraw(n.id)
      for (const n of next) notices.show(n)
      shown = next
    },
  }
}
