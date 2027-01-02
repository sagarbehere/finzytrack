// @vitest-environment node
// [INV-33] ADR-0075 (S0295, BL-0508): a handler never compares keys itself; it asks the key registry. The rule
// `ft/keys-through-registry` (scripts/keys-rule.mjs) refuses, in src outside the registry's files, a read of a key
// press's key or modifiers (by the value's type, so `w.key` and `error.code` pass), a KeyChord object literal and a Vue
// template key modifier. Each case is linted on a scratch tree with its own tsconfig (the rule reads types); the
// repo's own native reads (a widget's WAI-ARIA keys, marked on their line) are pinned below.
import { mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join, relative } from 'node:path'

import { ESLint, type Linter } from 'eslint'
import pluginVue from 'eslint-plugin-vue'
import tseslint from 'typescript-eslint'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'

import { keysPlugin, REGISTRY_FILES } from '../../scripts/keys-rule.mjs'

let root = ''
const REGISTRY = `export interface KeyChord { readonly key: string; readonly mod?: boolean; readonly alt?: boolean; readonly shift?: boolean }
export interface Facts { key: string; code: string; metaKey: boolean; ctrlKey: boolean; altKey: boolean; shiftKey: boolean }
export const takes = (c: KeyChord): string => c.key
`

beforeAll(() => {
  root = mkdtempSync(join(tmpdir(), 'ft-keys-rule-'))
  writeFileSync(
    join(root, 'tsconfig.json'),
    JSON.stringify({
      compilerOptions: { target: 'ES2022', lib: ['ES2022', 'DOM'], module: 'ESNext', strict: true, noEmit: true },
      include: ['src/**/*.ts', 'src/**/*.vue'],
    }),
  )
  mkdirSync(join(root, 'src/components/app'), { recursive: true })
  writeFileSync(join(root, 'src/components/app/keyGroups.ts'), REGISTRY)
})
afterAll(() => {
  rmSync(root, { recursive: true, force: true })
})

let n = 0
async function problems(code: string, ext: 'ts' | 'vue' = 'ts'): Promise<string[]> {
  n += 1
  const file = join(root, `src/features/case${String(n)}.${ext}`)
  mkdirSync(dirname(file), { recursive: true })
  writeFileSync(file, code)
  const config: Linter.Config[] = [
    ...pluginVue.configs['flat/base'],
    {
      languageOptions: {
        parserOptions: {
          parser: tseslint.parser,
          projectService: true,
          extraFileExtensions: ['.vue'],
          tsconfigRootDir: root,
        },
      },
    },
    { files: ['**/*.ts'], languageOptions: { parser: tseslint.parser } },
    { plugins: { ft: keysPlugin }, rules: { 'ft/keys-through-registry': 'error' } },
  ]
  const eslint = new ESLint({ cwd: root, overrideConfigFile: true, overrideConfig: config })
  const [result] = await eslint.lintFiles([file])
  return (result?.messages ?? []).map((m) => `${m.ruleId ?? 'parse-error'}: ${m.message}`)
}
const head = "import { takes, type Facts, type KeyChord } from '../components/app/keyGroups'\nvoid takes\n"

describe('must not pass: a key compared outside the registry', () => {
  it.each([
    ['a key press’s key against a literal', "export const f = (e: KeyboardEvent) => e.key === 'Escape'\n"],
    ['a switch on the key', "export function f(e: KeyboardEvent) { switch (e.key) { case 'x': return 1 } return 0 }\n"],
    ['the key destructured', 'export function f(e: KeyboardEvent) { const { key } = e; return key }\n'],
    ['a modifier', 'export const f = (e: KeyboardEvent) => e.altKey\n'],
    ['the key’s place', "export const f = (e: KeyboardEvent) => e.code === 'KeyS'\n"],
    ['a computed read', "export const f = (e: KeyboardEvent) => e['key']\n"],
    ['a template-literal computed read (verifier V2)', 'export const f = (e: KeyboardEvent) => e[`key`] === "x"\n'],
    [
      'a chord spread from a key-only literal',
      `${head}const base = { key: 'Enter' }\nexport const t = takes({ ...base, mod: true } as KeyChord)\n`,
    ],
    ['the legacy key code', 'export const f = (e: KeyboardEvent) => e.keyCode === 13\n'],
    ['a fact type’s code', `${head}export const f = (e: Facts) => e.code === 'KeyC'\n`],
    ['a key press or nothing', 'export const f = (e: KeyboardEvent | null) => e?.metaKey === true\n'],
    ['a chord literal where a chord is asked', `${head}export const k: KeyChord = { key: 'o', alt: true }\n`],
    ['a chord literal passed', `${head}export const t = takes({ key: 'Enter' })\n`],
    ['a chord-shaped literal held as const', "export const NEXT = { key: 'j', alt: true } as const\n"],
  ])('%s is refused', async (_name, code) => {
    const found = await problems(code)
    expect(
      found.some((p) => p.startsWith('ft/keys-through-registry')),
      found.join('\n'),
    ).toBe(true)
  })
  it('a template key modifier is refused (@keydown.enter, @keyup.esc)', async () => {
    for (const on of [
      '@keydown.enter="go"',
      '@keyup.esc.prevent="go"',
      'v-on:keydown.ctrl.s="go"',
      // verifier V2: an inline handler reading the key, as an expression and as a statement
      `@keydown="$event.key === 'Enter' && go()"`,
      `@keydown="(e: KeyboardEvent) => { if (e.altKey) go() }"`,
    ]) {
      const sfc = `<script setup lang="ts">\nconst go = () => undefined\n</script>\n<template><div ${on}>x</div></template>\n`
      const found = await problems(sfc, 'vue')
      expect(
        found.some((p) => p.startsWith('ft/keys-through-registry')),
        on,
      ).toBe(true)
    }
  })
})

describe('must pass: the same names on other types, events without keys, and marked native reads', () => {
  it.each([
    ['a workspace’s key', 'export const f = (w: { key: string }) => w.key === "a"\n'],
    ['an error’s code', 'export const f = (e: { code: string; message: string }) => e.code === "X"\n'],
    ['a mouse event’s modifiers', 'export const f = (e: MouseEvent) => e.altKey || e.metaKey\n'],
    ['a key press passed whole', 'export const f = (e: KeyboardEvent, g: (e: KeyboardEvent) => void) => { g(e) }\n'],
    ['composition and repeat', 'export const f = (e: KeyboardEvent) => e.isComposing || e.repeat\n'],
    [
      'a native read marked on its line',
      'export function f(e: KeyboardEvent) {\n  // eslint-disable-next-line ft/keys-through-registry -- native: roving focus\n  return e.key\n}\n',
    ],
  ])('%s passes', async (_name, code) => {
    expect(await problems(code)).toEqual([])
  })
  it('event modifiers in a template (.prevent, .stop) pass', async () => {
    const sfc =
      '<script setup lang="ts">\nconst go = () => undefined\n</script>\n<template><div @keydown.prevent.stop="go">x</div></template>\n'
    expect(await problems(sfc, 'vue')).toEqual([])
  })
})

// The registry's own files read keys; every other file in src goes through them (eslint.config.js ignores only these).
describe('the rule’s place in the repo', () => {
  it('exempts exactly the registry, its catalogue and the gallery’s key list', () => {
    expect([...REGISTRY_FILES].sort()).toEqual([
      'src/app/gallery/galleryKeys.ts',
      'src/components/app/keyActions.ts',
      'src/components/app/keyGroups.ts',
    ])
  })
  // The native inventory (S0295 brief: a widget's own WAI-ARIA or HTML keys). A new line here is a reviewed change.
  it('the native reads in src are exactly these, each naming its widget pattern', () => {
    const src = join(import.meta.dirname, '../../src')
    const files = (dir: string): string[] =>
      readdirSync(dir).flatMap((name) => {
        const p = join(dir, name)
        return statSync(p).isDirectory() ? files(p) : /\.(ts|vue)$/.test(name) ? [p] : []
      })
    const marked: Record<string, number> = {}
    for (const file of files(src)) {
      const lines = readFileSync(file, 'utf8').split('\n')
      for (const line of lines) {
        // a disable that names no rule switches this one off too
        expect(line, relative(src, file)).not.toMatch(/eslint-disable(-next-line|-line)?\s*(\*\/|-->|$)/)
        // every way to switch the rule off: a file-wide or a block disable is refused, a line disable must say native
        if (!/eslint-(disable|enable)/.test(line) || !line.includes('keys-through-registry')) continue
        expect(line, relative(src, file)).toMatch(/eslint-disable-next-line ft\/keys-through-registry -- native: \S/)
        const rel = relative(src, file)
        marked[rel] = (marked[rel] ?? 0) + 1
      }
    }
    expect(marked).toEqual(NATIVE)
  })
})

const NATIVE: Record<string, number> = {
  'app/shell/AppSidebar.vue': 1,
  'app/shell/WorkspaceMenu.vue': 1,
  'app/shell/useSidebarEdge.ts': 1,
  'app/switch/BlockedChoices.vue': 1,
  'components/app/DateField.vue': 2,
  'components/app/MoneyInput.vue': 1,
  'components/app/PageTabs.vue': 2,
  'components/app/SaveBar.vue': 1, // S1066 round 1 (V8): the Steps popover's ↑ ↓ (roving focus)
  'components/app/accounts/AccountCombobox.vue': 6,
  'components/app/editors/CellCombobox.vue': 2,
  'components/app/editors/ChipsCellEditor.vue': 1,
  'components/app/filters/AddFilter.vue': 1,
  'components/app/filters/FilterBar.vue': 1,
  'components/app/filters/PeriodControl.vue': 1,
  'components/app/useFieldErrors.ts': 2,
  'features/dashboards/ParamControl.vue': 1,
}
