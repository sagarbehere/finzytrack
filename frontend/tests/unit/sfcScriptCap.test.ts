// @vitest-environment node
// [INV-12] A component's script holds its wiring, not its logic (S1049, BL-1046; the G2 broad review's R-24, C-7): the
// lint caps every src SFC's `<script>` at SCRIPT_CAP lines, holds each component over it at its length when the cap came
// (SCRIPT_EXEMPT, `scripts/sfc-script-cap.mjs`), and the list only shrinks: an entry whose file is under the cap or
// shorter than its ceiling is refused here, so it is lowered or removed in the change that shrinks the file.
import { readdirSync, readFileSync } from 'node:fs'
import { join, relative } from 'node:path'
import { fileURLToPath } from 'node:url'

import { ESLint } from 'eslint'
import { beforeAll, describe, expect, it } from 'vitest'

import { SCRIPT_CAP, SCRIPT_EXEMPT, scriptLengths } from '../../scripts/sfc-script-cap.mjs'

const root = fileURLToPath(new URL('../..', import.meta.url))
const RULE = 'vue/max-lines-per-block'
/** The list's size when the cap came: it may only shrink (a new entry changes this number in review). */
const EXEMPT_WHEN_ADDED = 5

let eslint: ESLint
beforeAll(async () => {
  eslint = new ESLint({ cwd: root })
  await eslint.lintText('export {}\n', { filePath: `${root}/src/main.ts` })
})

function sfcs(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((d) => {
    const path = join(dir, d.name)
    if (d.isDirectory()) return sfcs(path)
    return d.name.endsWith('.vue') ? [relative(root, path)] : []
  })
}
const longest = (path: string) => Math.max(0, ...scriptLengths(readFileSync(join(root, path), 'utf8')))
/** An SFC whose script has `lines` lines. */
const sfc = (lines: number) =>
  `<script setup lang="ts">\n${Array.from({ length: lines }, (_, i) => `// line ${String(i + 1)}`).join('\n')}\n</script>\n\n<template><p>x</p></template>\n`

async function ruleIds(code: string, path: string): Promise<string[]> {
  // The text replaces the file's content in memory; nothing is written to disk.
  const [result] = await eslint.lintText(code, { filePath: `${root}/${path}` })
  return (result?.messages ?? []).map((m) => m.ruleId ?? 'parse-error')
}

describe('[S1049] the cap on an SFC’s script', () => {
  it('counts a script block’s lines as the lint does (between the tags, blank and comment lines included)', () => {
    expect(scriptLengths(sfc(3))).toEqual([3])
    expect(
      scriptLengths('<script lang="ts">\nexport {}\n</script>\n<script setup lang="ts">\n\nconst a = 1\n\n</script>\n'),
    ).toEqual([1, 3])
  })
  it('every src SFC is within the cap, or within its ceiling on the list', () => {
    const over = sfcs(join(root, 'src'))
      .map((path) => [path, longest(path)] as const)
      .filter(([path, n]) => n > (SCRIPT_EXEMPT[path] ?? SCRIPT_CAP))
    expect(over).toEqual([])
  })
  it('the list only shrinks: each entry is over the cap and exactly at its ceiling; it holds no more than it began with', () => {
    expect(Object.keys(SCRIPT_EXEMPT).length).toBeLessThanOrEqual(EXEMPT_WHEN_ADDED)
    for (const [path, ceiling] of Object.entries(SCRIPT_EXEMPT)) {
      const n = longest(path)
      expect(n, `${path}: under the cap now, take it off the list`).toBeGreaterThan(SCRIPT_CAP)
      expect(n, `${path}: lower its ceiling to ${String(n)}`).toBe(ceiling)
    }
  })
  it('the DataTable is not on the list (BL-1046 split it)', () => {
    expect(Object.keys(SCRIPT_EXEMPT)).not.toContain('src/components/app/table/DataTable.vue')
    expect(longest('src/components/app/table/DataTable.vue')).toBeLessThanOrEqual(SCRIPT_CAP)
  })
  it('must not pass: a component’s script one line over the cap is refused; at the cap it passes', async () => {
    const path = 'src/components/app/table/DataTable.vue'
    expect(await ruleIds(sfc(SCRIPT_CAP + 1), path)).toContain(RULE)
    expect(await ruleIds(sfc(SCRIPT_CAP), path)).not.toContain(RULE)
  })
  it('must not pass: a component on the list one line over its ceiling is refused; at its ceiling it passes', async () => {
    const [path, ceiling] = Object.entries(SCRIPT_EXEMPT)[0] ?? ['', 0]
    expect(await ruleIds(sfc(ceiling + 1), path)).toContain(RULE)
    expect(await ruleIds(sfc(ceiling), path)).not.toContain(RULE)
  })
})
