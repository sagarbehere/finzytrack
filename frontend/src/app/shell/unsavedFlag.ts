// Unsaved edits lost to a crash, a reload or a closed window (BL-0097; failure-modes W1, W4; S0202). No draft is kept
// (owner, 2026-11-30: "Say what was lost (Recommended)"). While some unsaved-change guard is dirty and a workspace is
// open, the browser's storage holds the flag `ft/v1/app/unsaved` = `{ workspace: <display name> }` (owner, 2026-12-01:
// "Name the workspace"; a name, never any edit content), written synchronously on each change and removed when the
// edits are saved, left or discarded while the workspace is shown; edits dropped when a switch's or a quit's screen
// takes the page keep it. At the next start the shell reads it once, before any page mounts: a valid flag shows one
// notice in the band, and the key is removed whatever it held. A refused storage
// keeps nothing and shows nothing (the behaviour before BL-0097, a stated limit), and never throws into the page.
import { watch, type Ref } from 'vue'

import { hasUnkeptIn, hasUnsavedChanges } from '../../components/app/useUnsavedGuard'
import type { Notices } from '../notices'
import type { Storage } from '../../platform/storage'

type BandNotice = Parameters<Notices['show']>[0]

/** The notice a stored flag gives, or null when it is not a flag (only a non-empty workspace name is read). */
export function lostEditsNotice(flag: unknown): BandNotice | null {
  if (typeof flag !== 'object' || flag === null || !('workspace' in flag)) return null
  const name = flag.workspace
  if (typeof name !== 'string' || name === '') return null
  return {
    id: 'unsaved-lost',
    tone: 'warning',
    rank: 'data',
    title: `Unsaved changes in ${name} were lost.`,
    body: 'The window was closed or reloaded before they were saved.',
  }
}

function guarded(f: () => void): void {
  try {
    f()
  } catch {
    // storage refused: the flag is not kept, so no notice will claim anything
  }
}

/** At the shell's start: say what the last run lost, then keep the flag while there are unsaved edits. */
export function useUnsavedFlag(
  storage: Storage,
  notices: Notices,
  workspace: () => string | null,
  /** The shown workspace's key: its kept-but-not-yet-kept edits count (S1066; round 1, V3). */
  workspaceKey: Readonly<Ref<string | null>> | null = null,
): void {
  let flag: unknown
  guarded(() => {
    flag = storage.read('unsaved')
  })
  // Removed whatever it held: a value that is not JSON reads as nothing (S0202 verifier V2).
  guarded(() => {
    storage.remove('unsaved')
  })
  const notice = lostEditsNotice(flag)
  if (notice !== null) notices.show(notice)
  // Written and removed only while a workspace is shown: edits dropped when a switch's or a quit's screen takes the
  // page were not discarded by the user, so their flag stays for the next start (S0202 verifier V4).
  watch(
    () => [hasUnsavedChanges.value || hasUnkeptIn(workspaceKey?.value ?? null), workspace()] as const,
    ([dirty, name], [wasDirty]) => {
      if (name === null) return
      guarded(() => {
        if (dirty) storage.write('unsaved', { workspace: name })
        else if (wasDirty) storage.remove('unsaved')
      })
    },
    { flush: 'sync' },
  )
}
