// [BL-0097] [CAP-UI-UNSAVED-GUARD] Unsaved edits lost to a crash, a reload or a closed window (failure-modes W1, W4;
// S0202). No draft is kept (owner, 2026-11-30: "Say what was lost (Recommended)"): while the page holds unsaved edits
// the browser's storage holds only the open workspace's display name under `ft/v1/app/unsaved` (owner, 2026-12-01:
// "Name the workspace"), and the next start says so once in the notice band: "Unsaved changes in <workspace> were
// lost." / "The window was closed or reloaded before they were saved." Storage that is refused writes nothing and
// shows nothing.
import { afterEach, describe, expect, it } from 'vitest'
import { effectScope, ref, type EffectScope } from 'vue'

import { createNotices } from '../../../src/app/notices'
import { lostEditsNotice, useUnsavedFlag } from '../../../src/app/shell/unsavedFlag'
import { discardEdits, setUnkeptEdits, useUnsavedGuard } from '../../../src/components/app/useUnsavedGuard'
import { browserStorage, type Storage } from '../../../src/platform/storage'

const scopes: EffectScope[] = []
afterEach(() => {
  for (const s of scopes.splice(0)) s.stop()
  window.localStorage.clear()
})

function memory(data: Record<string, unknown> = {}): Storage & { data: Record<string, unknown> } {
  return {
    data,
    read: (k) => data[k],
    write: (k, v) => {
      data[k] = v
    },
    remove: (k) => {
      Reflect.deleteProperty(data, k)
    },
  }
}

/** Run `f` in a scope stopped after the test (a component's life). */
function live<T>(f: () => T): T {
  const scope = effectScope()
  scopes.push(scope)
  const out = scope.run(f)
  if (out === undefined) throw new Error('scope')
  return out
}

function start(storage: Storage, workspace: () => string | null = () => 'Home Books') {
  const notices = createNotices()
  live(() => {
    useUnsavedFlag(storage, notices, workspace)
    return true
  })
  return notices
}

describe('[BL-0097] the notice at the next start', () => {
  it('a flag left by the last run shows one warning notice naming the workspace, and the flag is gone', () => {
    const storage = memory({ unsaved: { workspace: 'Home Books' } })
    const notices = start(storage)
    expect(notices.band.value).toEqual([
      {
        id: 'unsaved-lost',
        tone: 'warning',
        rank: 'data', // S0212 fix round 2: lost edits are about the ledger's data
        title: 'Unsaved changes in Home Books were lost.',
        body: 'The window was closed or reloaded before they were saved.',
      },
    ])
    expect('unsaved' in storage.data).toBe(false)
    const again = start(storage) // the next start after that
    expect(again.band.value).toEqual([])
  })

  it('no flag: no notice', () => {
    expect(start(memory()).band.value).toEqual([])
  })

  it.each([[true], ['Home Books'], [{}], [{ workspace: '' }], [{ workspace: 3 }], [null], [[1]]])(
    'a malformed flag (%j) shows nothing and is removed',
    (value) => {
      const storage = memory({ unsaved: value })
      expect(start(storage).band.value).toEqual([])
      expect('unsaved' in storage.data).toBe(false)
    },
  )

  it('lostEditsNotice reads only a workspace name', () => {
    expect(lostEditsNotice({ workspace: 'Family 2025' })?.title).toBe('Unsaved changes in Family 2025 were lost.')
    expect(lostEditsNotice(undefined)).toBeNull()
  })
})

describe('[BL-0097] a value that is not JSON', () => {
  // S0202 verifier round 1, V2: the browser storage reads it as nothing, so it was never removed.
  it('is removed at the start with no notice (R-malformed)', () => {
    window.localStorage.setItem('ft/v1/app/unsaved', '{not json')
    expect(start(browserStorage()).band.value).toEqual([])
    expect(window.localStorage.getItem('ft/v1/app/unsaved')).toBeNull()
  })
})

describe('[BL-0097] the flag while the page runs', () => {
  it("holds the open workspace's name while a guard is dirty, nothing else, and is removed when clean", () => {
    const storage = memory()
    start(storage)
    const dirty = ref(false)
    live(() => useUnsavedGuard(dirty))
    expect('unsaved' in storage.data).toBe(false)
    dirty.value = true
    expect(storage.data['unsaved']).toEqual({ workspace: 'Home Books' })
    dirty.value = false
    expect('unsaved' in storage.data).toBe(false)
  })

  it('is removed when the dirty guard unmounts (the user left after Discard)', () => {
    const storage = memory()
    start(storage)
    const scope = effectScope()
    scope.run(() => useUnsavedGuard(ref(true)))
    expect(storage.data['unsaved']).toEqual({ workspace: 'Home Books' })
    scope.stop()
    expect('unsaved' in storage.data).toBe(false)
  })

  it('is removed by a Discard before a reload (the user chose: no notice next time)', () => {
    const storage = memory()
    start(storage)
    live(() => useUnsavedGuard(ref(true)))
    discardEdits()
    expect('unsaved' in storage.data).toBe(false)
  })

  // S0202 verifier round 1, V4: edits dropped when a switch's or a quit's screen takes the page (no workspace shown
  // any more) were not the user's Discard: the flag stays for the next start.
  it('stays when the workspace goes while edits are unsaved, and through the next workspace opening clean', () => {
    const storage = memory()
    const name = ref<string | null>('Home Books')
    start(storage, () => name.value)
    const scope = effectScope()
    scope.run(() => useUnsavedGuard(ref(true)))
    name.value = null // a switch's screen takes the page
    scope.stop() // the page unmounts under it
    expect(storage.data['unsaved']).toEqual({ workspace: 'Home Books' })
    name.value = 'Business' // the switch opened another workspace, with nothing unsaved
    expect(storage.data['unsaved']).toEqual({ workspace: 'Home Books' })
  })

  it('is not written while no workspace is open', () => {
    const storage = memory()
    start(storage, () => null)
    live(() => useUnsavedGuard(ref(true)))
    expect('unsaved' in storage.data).toBe(false)
  })

  it("lives in the browser's storage under ft/v1/app/unsaved as JSON", () => {
    start(browserStorage())
    live(() => useUnsavedGuard(ref(true)))
    expect(window.localStorage.getItem('ft/v1/app/unsaved')).toBe('{"workspace":"Home Books"}')
  })
})

// S1066 round 2 (V2-6): steps a page keeps but could not keep yet (`setUnkeptEdits`, by workspace key) count for their
// own workspace whichever is shown, so one workspace's clean edits never take another's name off the flag.
describe('[BL-0097] steps not kept yet, by workspace (S1066)', () => {
  function shell(storage: Storage) {
    const name = ref<string | null>('Books A')
    const key = ref<string | null>('A')
    const notices = createNotices()
    live(() => {
      useUnsavedFlag(storage, notices, () => name.value, key)
      return true
    })
    const show = (n: string | null, k: string | null) => {
      name.value = n
      key.value = k
    }
    return { show }
  }
  afterEach(() => {
    setUnkeptEdits('A', false)
    setUnkeptEdits('B', false)
  })

  it('must not pass: A holds steps not kept, B keeps its own; the flag loses A', () => {
    const storage = memory()
    const { show } = shell(storage)
    setUnkeptEdits('A', true)
    expect(storage.data['unsaved']).toEqual({ workspace: 'Books A' })
    show(null, null) // the switch's screen
    show('Books B', 'B')
    expect(storage.data['unsaved']).toEqual({ workspace: 'Books A' })
    setUnkeptEdits('B', true) // a step in B waits while its save runs
    expect(storage.data['unsaved']).toEqual({ workspaces: ['Books A', 'Books B'] })
    setUnkeptEdits('B', false) // kept
    expect(storage.data['unsaved']).toEqual({ workspace: 'Books A' })
    setUnkeptEdits('A', false) // A's settle kept them, while B is shown
    expect('unsaved' in storage.data).toBe(false)
  })

  it('V3-2: must not pass: A’s steps kept while the switch screen shows, B opens clean, the flag still names A', () => {
    const storage = memory()
    const { show } = shell(storage)
    setUnkeptEdits('A', true)
    expect(storage.data['unsaved']).toEqual({ workspace: 'Books A' })
    show(null, null) // the switch's screen
    setUnkeptEdits('A', false) // staged meanwhile: kept on this computer
    show('Books B', 'B')
    expect('unsaved' in storage.data).toBe(false)
  })

  it('MU2: names only the workspace whose steps wait, never the one shown with nothing waiting', () => {
    const storage = memory()
    const { show } = shell(storage)
    show(null, null)
    show('Books B', 'B')
    setUnkeptEdits('A', true) // A was shown before: its name is known
    expect(storage.data['unsaved']).toEqual({ workspace: 'Books A' })
  })

  it('the next start names every workspace the flag holds', () => {
    expect(lostEditsNotice({ workspaces: ['Books A', 'Books B'] })?.title).toBe(
      'Unsaved changes in Books A and Books B were lost.',
    )
    expect(lostEditsNotice({ workspaces: ['A', 'B', 'C'] })?.title).toBe('Unsaved changes in A, B and C were lost.')
    for (const bad of [{ workspaces: [] }, { workspaces: [''] }, { workspaces: 'A' }, { workspaces: ['A', 3] }])
      expect(lostEditsNotice(bad)).toBeNull()
  })
})

describe('[BL-0097] refused storage', () => {
  it('no notice, no error, and the guard still works', () => {
    const refused: Storage = {
      read: () => {
        throw new Error('SecurityError')
      },
      write: () => {
        throw new Error('QuotaExceededError')
      },
      remove: () => {
        throw new Error('SecurityError')
      },
    }
    const notices = start(refused)
    expect(notices.band.value).toEqual([])
    const dirty = ref(false)
    expect(() => live(() => useUnsavedGuard(dirty))).not.toThrow()
    expect(() => {
      dirty.value = true
    }).not.toThrow()
  })
})
