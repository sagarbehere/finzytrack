// [CAP-NOTIFY-SERVER] [CAP-DATA-ENGINE-JOBS] The open's drive notices in the band (S0212, BL-0166; engine-jobs §11):
// when a workspace opens on a drive where saves are best effort, the server's notices show in the band, in its words
// (bold first sentence, then the rest); Dismiss hides one until Finzytrack quits (owner, 2026-12-02: "This session
// only"); a notice belongs to the workspace the shell shows and leaves the band with it, keeping its dismissal.
import { describe, expect, it } from 'vitest'

import type { DriveNotice } from '../../../src/api/schemas'
import { createNotices } from '../../../src/app/notices'
import { createDriveNotices, driveBandNotices } from '../../../src/app/notices/driveNotices'

// The server's words, as `save_text` holds them (the texts themselves are held to engine-jobs §11 by the backend).
const DRIVE: DriveNotice = {
  key: 'save.best_effort_drive',
  text:
    "This drive (for example a USB stick or network share) can't replace files in one safe step. Finzytrack still " +
    'keeps a backup of every save, but if another program changes the same file while Finzytrack is saving it ' +
    "(usually less than a second, longer for a large file or a slow drive), that program's change can be lost. For " +
    "full protection, keep your ledger on your computer's own disk.",
}
const WINDOWS: DriveNotice = {
  key: 'save.best_effort_windows',
  text:
    "On Windows, Finzytrack can't replace a file in one safe step. It still keeps a backup of every save, but if " +
    'another program changes the same file while Finzytrack is saving it (usually less than a second, longer for a ' +
    "large file or a slow drive), that program's change can be lost. Close other programs that edit your ledger " +
    'while you save in Finzytrack.',
}
const SHARE: DriveNotice = {
  key: 'save.best_effort_share',
  text:
    'Your ledger is on a network drive. If the file server crashes or loses power right after a save, that save, or ' +
    'part of it, can be lost, and a file can even go missing. Finzytrack keeps the previous version in its backup on ' +
    "this computer. For full protection, keep your ledger on your computer's own disk.",
}
const A = 'aaaaaaaaaaaaaaaa'
const B = 'bbbbbbbbbbbbbbbb'

function rig() {
  const notices = createNotices(50, () => 0)
  const drives = createDriveNotices(notices)
  const ids = () => notices.band.value.map((n) => n.id)
  return { notices, drives, ids }
}

describe('[CAP-NOTIFY-SERVER] the drive notices', () => {
  it("keeps the server's words: a bold first sentence, then the rest, nothing added or cut", () => {
    const band = driveBandNotices(A, [WINDOWS, SHARE])
    expect(band.map((n) => n.id)).toEqual([`drive:${A}:save.best_effort_windows`, `drive:${A}:save.best_effort_share`])
    for (const [n, told] of band.map((b, i) => [b, [WINDOWS, SHARE][i]] as const)) {
      expect(`${n.title} ${n.body}`).toBe(told?.text)
      expect(n.tone).toBe('warning')
      expect(n.rank).toBe('advice') // S0212 fix round 2: below the notices about the ledger's data
      expect(n.signature).toBe(told?.key)
      expect(n.action).toBeUndefined() // "Show me how" is BL-0368's
    }
    expect(band[1]?.title).toBe('Your ledger is on a network drive.')
    expect(driveBandNotices(A, [DRIVE])[0]?.title).toBe(
      "This drive (for example a USB stick or network share) can't replace files in one safe step.",
    )
  })

  it("shows the open workspace's notices in the order the server gave", () => {
    const { drives, ids } = rig()
    drives.open(A, [WINDOWS, SHARE])
    expect(ids()).toEqual([`drive:${A}:save.best_effort_windows`, `drive:${A}:save.best_effort_share`])
  })

  it('shows nothing for a workspace on a regular disk, or with none open', () => {
    const { drives, ids } = rig()
    drives.open(A, [])
    expect(ids()).toEqual([])
    drives.open(null, null)
    expect(ids()).toEqual([])
  })

  it('a dismissed notice stays dismissed when the same answer is read again', () => {
    const { notices, drives, ids } = rig()
    drives.open(A, [DRIVE])
    notices.dismiss(`drive:${A}:save.best_effort_drive`)
    for (let i = 0; i < 3; i += 1) drives.open(A, [DRIVE])
    expect(ids()).toEqual([])
  })

  it('a switch takes the notices away and keeps their dismissal: A, then B, then A again', () => {
    const { notices, drives, ids } = rig()
    drives.open(A, [WINDOWS, SHARE])
    notices.dismiss(`drive:${A}:save.best_effort_share`)
    drives.open(null, null) // the switch's screen
    expect(ids()).toEqual([])
    drives.open(B, [WINDOWS])
    expect(ids()).toEqual([`drive:${B}:save.best_effort_windows`]) // never A's while B is shown
    drives.open(A, [WINDOWS, SHARE])
    expect(ids()).toEqual([`drive:${A}:save.best_effort_windows`])
  })

  it('a switch that ends with the old workspace still open shows its notices again, though that answer tells none', () => {
    const { drives, ids } = rig()
    drives.open(A, [DRIVE])
    drives.open(null, null) // checking the target, then "stayed"
    drives.open(A, null)
    expect(ids()).toEqual([`drive:${A}:save.best_effort_drive`])
  })

  it('a workspace whose drive changed kind shows the new notice, even after the old one was dismissed', () => {
    const { notices, drives, ids } = rig()
    drives.open(A, [WINDOWS])
    notices.dismiss(`drive:${A}:save.best_effort_windows`)
    drives.open(A, [WINDOWS, SHARE]) // the ledger moved to a share; Reopen
    expect(ids()).toEqual([`drive:${A}:save.best_effort_share`])
  })

  it('a workspace reopened from a regular disk withdraws its old notices', () => {
    const { drives, ids } = rig()
    drives.open(A, [DRIVE])
    drives.open(A, [])
    expect(ids()).toEqual([])
  })

  it("leaves the band's other notices alone", () => {
    const { notices, drives, ids } = rig()
    notices.show({
      id: `load-errors:${A}`,
      tone: 'warning',
      rank: 'data',
      title: 'Your ledger has 2 errors.',
      body: '',
    })
    drives.open(A, [DRIVE])
    drives.open(null, null)
    expect(ids()).toEqual([`load-errors:${A}`])
  })
})
