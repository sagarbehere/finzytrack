// @vitest-environment node
// Every window caller of a write the contract declares calls the one refresh (S1057, BL-1043; owner, 2026-12-29:
// "Declared scope + afterWrite (Rec.)": "A test checks every write has its refresh"). A source file that sends a POST
// (`.post(`) of a path declared `ledger`, `trail` or `config` must call `afterWrite(`; the refresh itself is
// `afterWrite.test.ts`'s. The inventory of such files is pinned (by what each does, S-U2 Part A and S-K: Save and
// Undo, Mark as reviewed, Set aside, the AI apps' switch and keys, the workspace open), so a scan that found nothing
// would fail too. Stated limit: a path built at run time (not written out in the file that posts it) is not seen.
import { globSync, readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

import { describe, expect, it } from 'vitest'

import { operations } from '../../../src/api/generated/keys.gen'

const root = fileURLToPath(new URL('../../..', import.meta.url))

type Table = Readonly<Record<string, Readonly<Partial<Record<string, { writes: string }>>>>>
const writing = Object.entries(operations as Table)
  .filter(([, methods]) => (methods['post']?.writes ?? 'none') !== 'none')
  .map(([path]) => path)

function posters(): Map<string, string[]> {
  const out = new Map<string, string[]>()
  for (const rel of globSync('src/**/*.{ts,vue}', { cwd: root })) {
    if (rel.startsWith('src/api/')) continue // the API layer itself
    const text = readFileSync(`${root}/${rel}`, 'utf8')
    if (!text.includes('.post(')) continue
    const paths = writing.filter((p) => text.includes(`'${p}'`))
    if (paths.length > 0) out.set(rel, paths)
  }
  return out
}

describe('[BL-1043] every write the window sends calls afterWrite', () => {
  it('finds the window’s writers', () => {
    expect([...posters().keys()].sort()).toEqual([
      'src/app/settings/ConnectAppDialog.vue',
      'src/app/settings/useAgents.ts',
      'src/app/switch/useSwitch.ts',
      'src/features/activity/useMarkReviewed.ts',
      'src/features/activity/useSetAside.ts',
      'src/features/changes/useProposal.ts',
      'src/features/changes/useUndo.ts',
    ])
  })

  it.each([...posters().keys()])('%s calls afterWrite', (rel) => {
    expect(readFileSync(`${root}/${rel}`, 'utf8')).toMatch(/\bafterWrite\(/)
  })
})
