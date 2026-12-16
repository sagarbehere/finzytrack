// @vitest-environment node
// [BL-1002] A run under the heavy-run gate (scripts/heavy_gate.py, S1002) uses the slot's worker count; an ungated run
// keeps the runner's own default. The gate gives its command FT_HEAVY_WORKERS and VITEST_MAX_WORKERS (the pre-push
// hook exports the same): Playwright reads ours in playwright.config.ts (it has no variable of its own), and vitest
// reads its own, which it applies over its command line and config.
// Must not pass: a gated Playwright or vitest run with more workers than the slot's count; an ungated run changed.
// Read from the runners themselves: Playwright's resolved config (`--list`, no browser, no server), and the pool IDs
// a real vitest run's workers report.
import { execFile } from 'node:child_process'
import { mkdirSync, mkdtempSync, readdirSync, rmSync, writeFileSync } from 'node:fs'
import { cpus } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { promisify } from 'node:util'

import { afterAll, describe, expect, it } from 'vitest'

const root = fileURLToPath(new URL('../../..', import.meta.url))
// under node_modules/, so its test files resolve `vitest` from the frontend's own install; removed afterwards. A fresh
// install has no `.cache` folder (S1004: CI's runner), so the test makes it first.
const cache = join(root, 'node_modules', '.cache')
mkdirSync(cache, { recursive: true })
const scratch = mkdtempSync(join(cache, 'ft-heavy-workers-'))
afterAll(() => {
  rmSync(scratch, { recursive: true, force: true })
})

/** This process's environment without the gate's count and without the variables vitest sets for its own workers. */
function ungated(): NodeJS.ProcessEnv {
  const env: NodeJS.ProcessEnv = {}
  for (const [k, v] of Object.entries(process.env)) {
    if (k !== 'FT_HEAVY_WORKERS' && !k.startsWith('VITEST')) env[k] = v
  }
  return env
}

async function playwrightWorkers(env: NodeJS.ProcessEnv): Promise<number> {
  const { stdout } = await promisify(execFile)(
    process.execPath,
    [join(root, 'node_modules/@playwright/test/cli.js'), 'test', '--list', '--reporter=json'],
    { cwd: root, env: { ...env, TMPDIR: scratch }, maxBuffer: 64 * 1024 * 1024 },
  )
  const report = JSON.parse(stdout) as { config: { workers: number }; errors: unknown[] }
  expect(report.errors).toEqual([])
  return report.config.workers
}

describe('[BL-1002] Playwright: the slot count under the gate, its own default otherwise', () => {
  // Playwright's default (half the cores, at least one), from the same cores Playwright reads
  const playwrightDefault = Math.max(1, Math.floor(cpus().length / 2))

  it('FT_HEAVY_WORKERS sets the worker count', async () => {
    // one more than the default, so a config that ignores the variable fails on any machine (verifier F1)
    const count = playwrightDefault + 1
    expect(await playwrightWorkers({ ...ungated(), FT_HEAVY_WORKERS: String(count) })).toBe(count)
  })

  // @regression-guard (S1002): the must-pass beside the test above
  it('without it, Playwright keeps its default (half the cores, at least one)', async () => {
    expect(await playwrightWorkers(ungated())).toBe(playwrightDefault)
  })
})

/** The distinct pool IDs of a real vitest run over six test files that each hold their worker a moment. */
async function vitestPoolIds(env: NodeJS.ProcessEnv, extra: string[]): Promise<Set<string>> {
  const project = mkdtempSync(join(scratch, 'vitest-'))
  const seen = join(project, 'seen')
  mkdirSync(seen)
  for (let i = 0; i < 6; i++) {
    writeFileSync(
      join(project, `w${String(i)}.test.ts`),
      `import { writeFileSync } from 'node:fs'\nimport { join } from 'node:path'\nimport { it } from 'vitest'\n` +
        `it('holds a worker', async () => {\n` +
        `  writeFileSync(join(process.env['SEEN'] ?? '', '${String(i)}-' + String(process.env['VITEST_POOL_ID'])), '')\n` +
        `  await new Promise((r) => setTimeout(r, 300))\n})\n`,
    )
  }
  writeFileSync(join(project, 'vitest.config.ts'), 'export default {}\n')
  await promisify(execFile)(
    process.execPath,
    [join(root, 'node_modules/vitest/vitest.mjs'), 'run', '--root', project, ...extra],
    { cwd: project, env: { ...env, SEEN: seen } },
  )
  return new Set(readdirSync(seen).map((name) => name.slice(name.indexOf('-') + 1)))
}

// @characterization (S1002): vitest's own variable, which the gate sets (scripts/tests/test_heavy_gate.py); these pin
// that vitest still reads it, so an upgrade that renames it turns them red. They pass on the base commit.
describe('[BL-1002] vitest: the slot count under the gate caps every run, its own default otherwise', () => {
  it('VITEST_MAX_WORKERS caps the workers, over a larger count on the command line', async () => {
    const ids = await vitestPoolIds({ ...ungated(), FT_HEAVY_WORKERS: '1', VITEST_MAX_WORKERS: '1' }, [
      '--maxWorkers',
      '4',
    ])
    expect(ids).toEqual(new Set(['1']))
  })

  it('without it, the command line count holds (vitest runs as it always did)', async () => {
    expect(await vitestPoolIds(ungated(), ['--maxWorkers', '2'])).toEqual(new Set(['1', '2']))
  })
})
