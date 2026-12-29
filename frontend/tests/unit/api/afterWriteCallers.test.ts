// @vitest-environment node
// Every window caller of a write the contract declares calls the one refresh for that write (S1057, BL-1043; owner,
// 2026-12-29: "Declared scope + afterWrite (Rec.)": "A test checks every write has its refresh"; verifier round 1,
// F2: tied write by write). In a source file outside src/api, each POST it sends (`.post(` with a path written out, or
// a `const` bound to one in the same file) of a path declared `ledger`, `trail` or `config` must be matched by an
// `afterWrite(` call naming the same path (written out or by the same const). The refresh itself is
// `afterWrite.test.ts`'s; when it runs (after which outcomes) is each caller's own test (`proposalReview.test.ts`,
// `undoHost.test.ts`, `activityPage.test.ts`). The inventory of such files and their writes is pinned (S-U2 Part A
// and S-K: Save and Undo, Mark as reviewed, Set aside, the AI apps' switch and keys, the workspace open), so a scan
// that found nothing fails too.
// What this static check cannot see (stated limits): a path built at run time or bound in another file; an
// `afterWrite(` that is never reached (dead code, or a branch the outcome never takes); a call made before the write.
import { globSync, readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

import { describe, expect, it } from 'vitest'

import { operations } from '../../../src/api/generated/keys.gen'

const root = fileURLToPath(new URL('../../..', import.meta.url))

type Table = Readonly<Record<string, Readonly<Partial<Record<string, { writes: string }>>>>>
const writing = Object.entries(operations as Table)
  .filter(([, methods]) => (methods['post']?.writes ?? 'none') !== 'none')
  .map(([path]) => path)

const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

/** The ways `path` is named in `text`: the quoted literal, and every `const NAME = '<path>'`. */
function namesOf(text: string, path: string): string[] {
  const consts = [...text.matchAll(new RegExp(`const\\s+(\\w+)\\s*=\\s*'${escape(path)}'`, 'g'))].map((m) => m[1] ?? '')
  return [`'${path}'`, ...consts.filter((c) => c !== '')]
}

/** Whether `text` calls `fn` (a regex source) with one of `names` as its first argument. */
const called = (text: string, fn: string, names: string[]) =>
  names.some((n) => new RegExp(`${fn}\\(\\s*${escape(n)}(?![\\w])`).test(text))

interface Writer {
  posted: string[]
  refreshed: string[]
}

function writers(): Map<string, Writer> {
  const out = new Map<string, Writer>()
  for (const rel of globSync('src/**/*.{ts,vue}', { cwd: root }).sort()) {
    if (rel.startsWith('src/api/')) continue // the API layer itself
    const text = readFileSync(`${root}/${rel}`, 'utf8')
    const posted = writing.filter((p) => called(text, '\\.post', namesOf(text, p)))
    if (posted.length === 0) continue
    out.set(rel, { posted, refreshed: writing.filter((p) => called(text, 'afterWrite', namesOf(text, p))) })
  }
  return out
}

describe('[BL-1043] every write the window sends calls afterWrite for that write', () => {
  it('finds the window’s writers and what each posts', () => {
    expect(Object.fromEntries([...writers()].map(([rel, w]) => [rel, w.posted]))).toEqual({
      'src/app/settings/ConnectAppDialog.vue': ['/api/ops/agents.keys.create'],
      'src/app/settings/useAgents.ts': ['/api/ops/agents.allow'],
      'src/app/switch/useSwitch.ts': ['/api/workspaces/{key}/open'],
      'src/features/activity/useMarkReviewed.ts': ['/api/w/{ws}/ops/changes.mark_reviewed'],
      'src/features/activity/useSetAside.ts': ['/api/w/{ws}/ops/changes.set_aside_damaged'],
      'src/features/changes/useProposal.ts': ['/api/w/{ws}/ops/changes.apply'],
      'src/features/changes/useUndo.ts': ['/api/w/{ws}/ops/changes.apply'],
    })
  })

  it.each([...writers()])('%s refreshes each write it posts', (_rel, w) => {
    expect(w.refreshed).toEqual(w.posted)
  })

  // must-not-pass: a file that posts one write and refreshes another is caught
  it('a refresh named for another write does not count', () => {
    const text = [
      "const MARK = '/api/w/{ws}/ops/changes.mark_reviewed' as const",
      "const APPLY = '/api/w/{ws}/ops/changes.apply' as const",
      'api.post(MARK, { path: { ws } }, body)',
      'void afterWrite(APPLY, ws)',
    ].join('\n')
    const mark = '/api/w/{ws}/ops/changes.mark_reviewed'
    expect(called(text, '\\.post', namesOf(text, mark))).toBe(true)
    expect(called(text, 'afterWrite', namesOf(text, mark))).toBe(false)
  })
})
