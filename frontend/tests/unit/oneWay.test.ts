// @vitest-environment node
// [INV-33] [INV-07] BL-1048 (G2 broad review R-58, R-59, R-61, R-62, R-64): one way each in the frontend, held by the
// lint config and by the import pins below.
// - one key listener: `ft/one-key-listener` refuses a key listener added outside the shell's listener, ProposalReview's
//   open dialog, the Accounts tree's input-modality watch and the perf harness (a page binds its keys with
//   `usePageKeys`);
// - one time format: `Intl.DateTimeFormat`, `toLocaleTimeString` and `toLocaleDateString` are refused outside
//   src/platform (times are `domain/dates.ts`'s `localMinute` and `localClock`);
// - one zone and one clipboard: only `app/ports.ts` imports `platform/timeZone` and `platform/clipboard`; every other
//   reader takes the ports it installs (`components/app/timeZone.ts`, `components/app/clipboard.ts`);
// - one roving focus: `rovingIndex` (`components/app/roving.ts`), with Home and End left to a field.
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'
import { fileURLToPath } from 'node:url'

import { ESLint } from 'eslint'
import { beforeAll, describe, expect, it } from 'vitest'

import { LISTENER_FILES } from '../../scripts/keys-rule.mjs'
import { rovingIndex } from '../../src/components/app/roving'

const root = fileURLToPath(new URL('../..', import.meta.url))
const src = join(root, 'src')

let eslint: ESLint
beforeAll(async () => {
  eslint = new ESLint({ cwd: root })
  await eslint.lintText('export {}\n', { filePath: `${root}/src/main.ts` })
})

/** The messages the repo's lint config gives `code` as the text of the existing file `file` (in memory; nothing is
 * written; the typed rules need a file the project knows). */
async function messages(code: string, file: string): Promise<string[]> {
  const [result] = await eslint.lintText(code, { filePath: join(root, file) })
  return (result?.messages ?? []).map((m) => `${m.ruleId ?? 'parse-error'}: ${m.message}`)
}
const ONE_LISTENER = /^ft\/one-key-listener: BL-1048/
const ONE_FORMAT = /^no-restricted-syntax: BL-1048: one time format/

describe('[INV-33] must not pass: a key listener outside the shell’s', () => {
  it.each([
    ['the window’s', "window.addEventListener('keydown', () => undefined)\n"],
    ['the document’s keyup', "document.addEventListener('keyup', () => undefined)\n"],
    ['an element’s keypress', "document.body.addEventListener('keypress', () => undefined, true)\n"],
    ['a template-literal event name', 'window.addEventListener(`keydown`, () => undefined)\n'],
    ['a computed method name', "window['addEventListener']('keydown', () => undefined)\n"],
  ])('refuses %s in a page', async (_label, code) => {
    expect(await messages(code, 'src/features/activity/view.ts')).toEqual(
      expect.arrayContaining([expect.stringMatching(ONE_LISTENER)]),
    )
  })

  // S1041 verifier V1: @vueuse/core (a direct dependency) listens for keys too
  it.each([
    [
      'vueuse useEventListener on the window',
      "import { useEventListener } from '@vueuse/core'\nuseEventListener(window, 'keydown', () => undefined)\n",
    ],
    [
      'vueuse useEventListener with no target',
      "import { useEventListener } from '@vueuse/core'\nuseEventListener('keyup', () => undefined)\n",
    ],
    ['vueuse onKeyStroke', "import { onKeyStroke } from '@vueuse/core'\nonKeyStroke('r', () => undefined)\n"],
    ['vueuse useMagicKeys', "import { useMagicKeys } from '@vueuse/core'\nexport const keys = useMagicKeys()\n"],
  ])('refuses %s in a page', async (_label, code) => {
    expect(await messages(code, 'src/features/activity/view.ts')).toEqual(
      expect.arrayContaining([expect.stringMatching(ONE_LISTENER)]),
    )
  })

  it.each([
    [
      'vueuse useEventListener for a click',
      "import { useEventListener } from '@vueuse/core'\nuseEventListener(window, 'click', () => undefined)\n",
      'src/features/activity/view.ts',
    ],
    ['a click listener', "window.addEventListener('click', () => undefined)\n", 'src/features/activity/view.ts'],
    [
      'the shell’s one listener',
      "window.addEventListener('keydown', () => undefined)\n",
      'src/app/shell/useShortcuts.ts',
    ],
    ['the perf harness', "window.addEventListener('keydown', () => undefined)\n", 'src/app/perf/main.ts'],
  ])('passes %s', async (_label, code, file) => {
    expect((await messages(code, file)).filter((m) => ONE_LISTENER.test(m))).toEqual([])
  })

  it('exempts exactly the shell’s listener, ProposalReview, the input-modality watch and the perf harness', () => {
    expect([...LISTENER_FILES].sort()).toEqual([
      'src/app/perf/**',
      'src/app/shell/useShortcuts.ts',
      'src/features/accounts/modality.ts',
      'src/features/changes/ProposalReview.vue',
    ])
  })
})

describe('[INV-07] must not pass: a time written in the computer’s locale', () => {
  it.each([
    ['Intl.DateTimeFormat', "export const f = new Intl.DateTimeFormat(undefined, { hour: '2-digit' })\n"],
    ['DateTimeFormat by a literal key', "export const f = Intl['DateTimeFormat']\n"],
    ['toLocaleTimeString', 'export const t = (d: { toLocaleTimeString(): string }) => d.toLocaleTimeString()\n'],
    ['toLocaleDateString', 'export const t = (d: { toLocaleDateString(): string }) => d.toLocaleDateString()\n'],
    // S1041 verifier V3
    ['DateTimeFormat taken out of Intl', 'const { DateTimeFormat } = Intl\nexport const f = new DateTimeFormat()\n'],
    ['Intl.RelativeTimeFormat', 'export const f = new Intl.RelativeTimeFormat()\n'],
  ])('refuses %s in a component', async (_label, code) => {
    expect(await messages(code, 'src/components/app/roving.ts')).toEqual(
      expect.arrayContaining([expect.stringMatching(ONE_FORMAT)]),
    )
  })

  it('passes it in src/platform, where the system’s zone is read', async () => {
    const code = 'export const zone = () => Intl.DateTimeFormat().resolvedOptions().timeZone\n'
    expect((await messages(code, 'src/platform/timeZone.ts')).filter((m) => ONE_FORMAT.test(m))).toEqual([])
  })
})

describe('must not pass: a copy outside the one clipboard route (S1041 verifier V2)', () => {
  const ONE_CLIPBOARD = /^no-restricted-syntax: BL-1048: one clipboard route/
  it.each([
    ['navigator.clipboard.writeText', 'export const c = (t: string) => navigator.clipboard.writeText(t)\n'],
    ['by a literal key', "export const c = (t: string) => navigator['clipboard'].writeText(t)\n"],
  ])('refuses %s in a page', async (_label, code) => {
    expect(await messages(code, 'src/features/activity/view.ts')).toEqual(
      expect.arrayContaining([expect.stringMatching(ONE_CLIPBOARD)]),
    )
  })

  it('passes it in src/platform', async () => {
    const code = 'export const c = (t: string) => navigator.clipboard.writeText(t)\n'
    expect((await messages(code, 'src/platform/timeZone.ts')).filter((m) => ONE_CLIPBOARD.test(m))).toEqual([])
  })
})

describe("must not pass: a caller’s kind compared with 'agent' outside party.ts (S1048, BL-1138)", () => {
  const ONE_KIND = /^(vue\/)?no-restricted-syntax: BL-1138: an outside AI app is isAiApp/
  it.each([
    ['=== agent', "export const f = (p: { kind: string }) => p.kind === 'agent'\n"],
    ['!== agent', "export const f = (p: { kind: string }) => p.kind !== 'agent'\n"],
    ['reversed', "export const f = (p: { kind: string }) => 'agent' === p.kind\n"],
    ['loose ==', "export const f = (p: { kind: string }) => p.kind == 'agent'\n"],
    [
      'a switch case',
      "export const f = (k: string) => {\n  switch (k) {\n    case 'agent':\n      return 1\n  }\n  return 0\n}\n",
    ],
    ['a template literal', 'export const f = (p: { kind: string }) => p.kind === `agent`\n'],
  ])('refuses %s in a page', async (_label, code) => {
    expect(await messages(code, 'src/features/activity/view.ts')).toEqual(
      expect.arrayContaining([expect.stringMatching(ONE_KIND)]),
    )
  })

  // S1048 verifier F2: the other shapes a comparison takes, and every folder of src (src/api and src/platform repeat
  // their own lists, since later config replaces a rule's options)
  it.each([
    ['Object.is', "export const f = (p: { kind: string }) => Object.is(p.kind, 'agent')\n"],
    ['startsWith', "export const f = (p: { kind: string }) => p.kind.startsWith('agent')\n"],
    ['an array of kinds', "export const f = (p: { kind: string }) => ['agent'].includes(p.kind)\n"],
    ['a set of kinds', "export const f = (p: { kind: string }) => new Set(['agent']).has(p.kind)\n"],
    ['a named constant', "const AGENT = 'agent'\nexport const f = (p: { kind: string }) => p.kind === AGENT\n"],
  ])('refuses %s in a page', async (_label, code) => {
    expect(await messages(code, 'src/features/activity/view.ts')).toEqual(
      expect.arrayContaining([expect.stringMatching(ONE_KIND)]),
    )
  })

  it.each([
    'src/api/client.ts',
    'src/platform/clock.ts',
    'src/platform/timeZone.ts',
    'src/domain/money.ts',
    'src/domain/format.ts',
  ])('refuses it in %s', async (file) => {
    const code = "export const f = (p: { kind: string }) => p.kind === 'agent'\n"
    expect(await messages(code, file)).toEqual(expect.arrayContaining([expect.stringMatching(ONE_KIND)]))
  })

  it('refuses it in a component and in the gallery', async () => {
    const code = "export const f = (p: { kind: string }) => p.kind === 'agent'\n"
    for (const file of ['src/components/app/roving.ts', 'src/app/gallery/activityServer.ts'])
      expect(await messages(code, file)).toEqual(expect.arrayContaining([expect.stringMatching(ONE_KIND)]))
  })

  it('refuses it in a template', async () => {
    const code =
      '<script setup lang="ts">\ndefineProps<{ p: { kind: string } }>()\n</script>\n<template>\n  <p v-if="p.kind === \'agent\'">x</p>\n</template>\n'
    expect(await messages(code, 'src/features/activity/ActivityPage.vue')).toEqual(
      expect.arrayContaining([expect.stringMatching(ONE_KIND)]),
    )
  })

  it('passes it in party.ts, the kind’s one reader, and passes the other kinds and the predicate', async () => {
    const own = "export const isAiApp = (p: { kind: string }) => p.kind === 'agent'\n"
    expect((await messages(own, 'src/components/app/party.ts')).filter((m) => ONE_KIND.test(m))).toEqual([])
    const others =
      "import { isAiApp } from '../../components/app/party'\nexport const f = (p: { kind: 'window' | 'agent' | 'assistant' }) => p.kind === 'window' || isAiApp(p)\n"
    expect((await messages(others, 'src/features/activity/view.ts')).filter((m) => ONE_KIND.test(m))).toEqual([])
  })
})

describe('one zone and one clipboard: the platform’s are imported by app/ports.ts only', () => {
  const files = (dir: string): string[] =>
    readdirSync(dir).flatMap((name) => {
      const p = join(dir, name)
      return statSync(p).isDirectory() ? files(p) : /\.(ts|vue)$/.test(name) ? [p] : []
    })
  const importers = (module: string) =>
    files(src)
      .filter((f) => !relative(src, f).startsWith('platform/'))
      .filter((f) => new RegExp(`from '[./]*platform/${module}'`).test(readFileSync(f, 'utf8')))
      .map((f) => relative(src, f))

  it('platform/timeZone', () => {
    expect(importers('timeZone')).toEqual(['app/ports.ts'])
  })

  it('platform/clipboard', () => {
    expect(importers('clipboard')).toEqual(['app/ports.ts'])
  })
})

describe('one roving focus', () => {
  it('↑ ↓ wrap, Home and End go to the ends', () => {
    expect([rovingIndex(2, 'ArrowDown', 3), rovingIndex(0, 'ArrowUp', 3)]).toEqual([0, 2])
    expect([rovingIndex(1, 'Home', 3), rovingIndex(1, 'End', 3)]).toEqual([0, 2])
  })

  it('in a field, Home and End are the field’s own; ↑ ↓ still move', () => {
    expect([rovingIndex(1, 'Home', 3, true), rovingIndex(1, 'End', 3, true)]).toEqual([null, null])
    expect(rovingIndex(1, 'ArrowDown', 3, true)).toBe(2)
  })

  it('an empty list moves nowhere', () => {
    expect(rovingIndex(-1, 'ArrowDown', 0)).toBeNull()
  })
})
