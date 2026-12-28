// @vitest-environment node
// [INV-12] A component's script holds its wiring, not its logic (S1049, BL-1046; the G2 broad review's R-24, C-7): the
// lint caps every src SFC's script (all its `<script>` blocks together) at SCRIPT_CAP lines (`ft/sfc-script-cap`), holds
// each component over it at its length when the cap came (SCRIPT_EXEMPT, `scripts/sfc-script-cap.mjs`), and the list
// only shrinks: an entry that was not on the first list, a ceiling above its first one, an entry whose file is under the
// cap or shorter than its ceiling are refused here, so the list is lowered or emptied in the change that shrinks a file.
// No lint directive in src may switch the cap off: one that names it, or one that names no rule (verifier F1).
import { readdirSync, readFileSync } from 'node:fs'
import { join, relative } from 'node:path'
import { fileURLToPath } from 'node:url'

import { ESLint } from 'eslint'
import { beforeAll, describe, expect, it } from 'vitest'

import { SCRIPT_CAP, SCRIPT_EXEMPT, scriptLengths } from '../../scripts/sfc-script-cap.mjs'

const root = fileURLToPath(new URL('../..', import.meta.url))
const RULE = 'ft/sfc-script-cap'
/** The list when the cap came (S1049): an entry may leave or lower its ceiling, never join or rise. */
const FIRST_LIST: Readonly<Record<string, number>> = {
  'src/features/activity/ActivityPage.vue': 501,
  'src/app/shell/AppShell.vue': 479,
  'src/features/activity/ChangeDetailPage.vue': 254,
  'src/features/accounts/AccountsPage.vue': 312,
  'src/app/gallery/TablePage.vue': 260,
}

let eslint: ESLint
beforeAll(async () => {
  eslint = new ESLint({ cwd: root })
  await eslint.lintText('export {}\n', { filePath: `${root}/src/main.ts` })
})

function files(dir: string, ext: RegExp): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((d) => {
    const path = join(dir, d.name)
    if (d.isDirectory()) return files(path, ext)
    return ext.test(d.name) ? [relative(root, path)] : []
  })
}
const total = (path: string) => scriptLengths(readFileSync(join(root, path), 'utf8')).reduce((a, b) => a + b, 0)
const block = (tag: string, lines: number) =>
  `${tag}\n${Array.from({ length: lines }, (_, i) => `// line ${String(i + 1)}`).join('\n')}\n</script>\n`
/** An SFC whose script has `lines` lines. */
const sfc = (lines: number) => `${block('<script setup lang="ts">', lines)}\n<template><p>x</p></template>\n`
/** An SFC with a `<script>` of `a` lines and a `<script setup>` of `b`. */
const twoBlocks = (a: number, b: number) =>
  `${block('<script lang="ts">', a)}\n${block('<script setup lang="ts">', b)}\n<template><p>x</p></template>\n`

/** The lint directives in a file's text that could switch the cap off: one naming it, or one naming no rule. */
function capSwitches(text: string): string[] {
  const out: string[] = []
  for (const m of text.matchAll(/eslint-disable(?:-next-line|-line)?([^\n]*)/g)) {
    const rules = (m[1] ?? '').split(/\s--\s|\*\/|-->/)[0]?.trim() ?? ''
    if (rules === '' || rules.includes('sfc-script-cap')) out.push(m[0])
  }
  for (const m of text.matchAll(/\beslint\s[^\n]*sfc-script-cap[^\n]*/g)) out.push(m[0])
  return out
}

async function ruleIds(code: string, path: string): Promise<string[]> {
  // The text replaces the file's content in memory; nothing is written to disk.
  const [result] = await eslint.lintText(code, { filePath: `${root}/${path}` })
  return (result?.messages ?? []).map((m) => m.ruleId ?? 'parse-error')
}

describe('[S1049] the cap on an SFC’s script', () => {
  it('counts each script block’s lines as the lint does (between the tags, blank and comment lines included)', () => {
    expect(scriptLengths(sfc(3))).toEqual([3])
    expect(
      scriptLengths('<script lang="ts">\nexport {}\n</script>\n<script setup lang="ts">\n\nconst a = 1\n\n</script>\n'),
    ).toEqual([1, 3])
  })
  it('every src SFC is within the cap, or within its ceiling on the list', () => {
    const over = files(join(root, 'src'), /\.vue$/)
      .map((path) => [path, total(path)] as const)
      .filter(([path, n]) => n > (SCRIPT_EXEMPT[path] ?? SCRIPT_CAP))
    expect(over).toEqual([])
  })
  it('the list only shrinks: no entry joins, no ceiling rises; each is over the cap and exactly at its ceiling', () => {
    for (const [path, ceiling] of Object.entries(SCRIPT_EXEMPT)) {
      expect(Object.keys(FIRST_LIST), `${path}: was not on the first list`).toContain(path)
      expect(ceiling, `${path}: above its first ceiling`).toBeLessThanOrEqual(FIRST_LIST[path] ?? 0)
      const n = total(path)
      expect(n, `${path}: under the cap now, take it off the list`).toBeGreaterThan(SCRIPT_CAP)
      expect(n, `${path}: lower its ceiling to ${String(n)}`).toBe(ceiling)
    }
  })
  it('the DataTable is not on the list (BL-1046 split it)', () => {
    expect(Object.keys(SCRIPT_EXEMPT)).not.toContain('src/components/app/table/DataTable.vue')
    expect(total('src/components/app/table/DataTable.vue')).toBeLessThanOrEqual(SCRIPT_CAP)
  })
  it('must not pass: a component’s script one line over the cap is refused; at the cap it passes', async () => {
    const path = 'src/components/app/table/DataTable.vue'
    expect(await ruleIds(sfc(SCRIPT_CAP + 1), path)).toContain(RULE)
    expect(await ruleIds(sfc(SCRIPT_CAP), path)).not.toContain(RULE)
  })
  it('must not pass: two script blocks count together (verifier F1)', async () => {
    const path = 'src/components/app/table/DataTable.vue'
    const half = SCRIPT_CAP / 2
    expect(await ruleIds(twoBlocks(half, half + 1), path)).toContain(RULE)
    expect(await ruleIds(twoBlocks(SCRIPT_CAP, SCRIPT_CAP), path)).toContain(RULE)
    expect(await ruleIds(twoBlocks(half, half), path)).not.toContain(RULE)
  })
  it('must not pass: a component on the list one line over its ceiling is refused; at its ceiling it passes', async () => {
    const [path, ceiling] = Object.entries(SCRIPT_EXEMPT)[0] ?? ['', 0]
    expect(await ruleIds(sfc(ceiling + 1), path)).toContain(RULE)
    expect(await ruleIds(sfc(ceiling), path)).not.toContain(RULE)
  })
  it('no lint directive in src switches the cap off (verifier F1)', () => {
    const found = files(join(root, 'src'), /\.(vue|ts|tsx|js|mjs)$/).flatMap((path) =>
      capSwitches(readFileSync(join(root, path), 'utf8')).map((d) => `${path}: ${d}`),
    )
    expect(found).toEqual([])
  })
  it('must not pass: the directive scan sees each way to switch the cap off, and lets a named other rule by', () => {
    for (const text of [
      '<!-- eslint-disable ft/sfc-script-cap -->',
      '<!-- eslint-disable -->',
      '/* eslint-disable */',
      '// eslint-disable-next-line',
      '/* eslint-disable ft/sfc-script-cap -- a reason */',
      '/* eslint ft/sfc-script-cap: off */',
      '<!-- eslint-disable-next-line vue/no-v-html, ft/sfc-script-cap -->',
    ])
      expect(capSwitches(text), text).not.toEqual([])
    for (const text of [
      '<!-- eslint-disable-next-line vuejs-accessibility/click-events-have-key-events -- the table’s keydown -->',
      '// eslint-disable-next-line ft/keys-through-registry -- native: roving focus',
    ])
      expect(capSwitches(text), text).toEqual([])
  })
})
