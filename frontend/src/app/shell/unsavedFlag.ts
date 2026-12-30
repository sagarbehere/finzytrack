// Unsaved edits lost to a crash, a reload or a closed window (BL-0097; failure-modes W1, W4; S0202). No draft is kept
// (owner, 2026-11-30: "Say what was lost (Recommended)"). While some unsaved-change guard is dirty and a workspace is
// open, the browser's storage holds the flag `ft/v1/app/unsaved` = `{ workspace: <display name> }` (owner, 2026-12-01:
// "Name the workspace"; a name, never any edit content), written synchronously on each change and removed when the
// edits are saved, left or discarded while the workspace is shown; edits dropped when a switch's or a quit's screen
// takes the page keep it. At the next start the shell reads it once, before any page mounts: a valid flag shows one
// notice in the band, and the key is removed whatever it held. A refused storage
// keeps nothing and shows nothing (the behaviour before BL-0097, a stated limit), and never throws into the page.
// S1066 (round 2, V2-6): steps a page keeps but could not keep yet (`setUnkeptEdits`, by workspace key) count for
// their workspace whichever is shown, so the flag names every such workspace: `{ workspace }` for one, as before, and
// `{ workspaces: [...] }` for several (a name learned while its workspace was shown; never any edit content).
import { watch, type Ref } from 'vue'

import { hasUnsavedChanges, unkeptKeys } from '../../components/app/useUnsavedGuard'
import type { Notices } from '../notices'
import type { Storage } from '../../platform/storage'

type BandNotice = Parameters<Notices['show']>[0]

/** The notice a stored flag gives, or null when it is not a flag (only a non-empty workspace name is read). */
export function lostEditsNotice(flag: unknown): BandNotice | null {
  const names = namesOf(flag)
  if (names === null) return null
  return {
    id: 'unsaved-lost',
    tone: 'warning',
    rank: 'data',
    title: `Unsaved changes in ${listed(names)} were lost.`,
    body: 'The window was closed or reloaded before they were saved.',
  }
}

const isName = (v: unknown): v is string => typeof v === 'string' && v !== ''

/** The workspace names a flag holds: `{ workspace }` or `{ workspaces }` (at least one name, each non-empty). */
function namesOf(flag: unknown): readonly string[] | null {
  if (typeof flag !== 'object' || flag === null) return null
  if ('workspaces' in flag) {
    const all: unknown = flag.workspaces
    return Array.isArray(all) && all.length > 0 && all.every(isName) ? all : null
  }
  return 'workspace' in flag && isName(flag.workspace) ? [flag.workspace] : null
}

/** "A", "A and B", "A, B and C". */
function listed(names: readonly string[]): string {
  if (names.length === 1) return names[0] as string
  return `${names.slice(0, -1).join(', ')} and ${names.at(-1) as string}`
}

/** What the flag holds for these names: none, one (the shape since S0202), or several. */
function flagOf(names: readonly string[]): { workspace: string } | { workspaces: string[] } | null {
  if (names.length === 0) return null
  return names.length === 1 ? { workspace: names[0] as string } : { workspaces: [...names] }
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
  /** Each workspace's display name, learned while it was shown (its key: the shell's open workspace). */
  const names = new Map<string, string>()
  let last: readonly string[] = []
  watch(
    () => [hasUnsavedChanges.value, unkeptKeys.value, workspace(), workspaceKey?.value ?? null] as const,
    ([dirty, unkept, name, key]) => {
      if (name !== null && key !== null) names.set(key, name)
      const lost = new Set<string>()
      if (dirty && name !== null) lost.add(name)
      for (const k of unkept) {
        const known = names.get(k)
        if (known !== undefined) lost.add(known)
      }
      const was = last
      last = [...lost]
      if (name === null) return
      guarded(() => {
        const flag = flagOf(last)
        if (flag !== null) storage.write('unsaved', flag)
        else if (was.length > 0) storage.remove('unsaved')
      })
    },
    { flush: 'sync', immediate: true }, // the shown workspace's name is known from the start
  )
}
