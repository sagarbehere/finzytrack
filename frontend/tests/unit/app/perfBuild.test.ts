// @vitest-environment node
// [BL-0413] The perf build and the perf project are kept apart from the app (A-transactions.md B.1.13; S0242).
// (1) The Vite settings: in the `perf` mode only, the build's one input is `perf.html`, its folder is its own (never
// `dist/`, the desktop bundle's `frontendDist`), and `vite preview` serves it with the app's CSP header, on the port
// its command line names (S0305: none set here, so `--port 0` wins); in every other mode the app's settings are unchanged. Read from Vite's own resolution of the real config.
// (2) The perf project never runs in `pnpm e2e` or a bare `playwright test`: the default config lists no file of
// `e2e/perf/` in any project and has no `perf` project; `playwright.perf.config.ts` lists every perf test under the
// `perf` project only, in Chromium. Read from Playwright's own `--list` (no browser, no server started).
// Must not pass: a perf spec reachable from the default config; a perf build writing into `dist/`; the perf preview
// without the CSP. The real builds (the specimen absent from the app's build, present in the perf build) are in
// galleryBuild.test.ts, which already makes the production build.
import { execFile } from 'node:child_process'
import { mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve, sep } from 'node:path'
import { fileURLToPath } from 'node:url'
import { promisify } from 'node:util'

import { resolveConfig } from 'vite'
import { afterAll, describe, expect, it } from 'vitest'

const root = fileURLToPath(new URL('../../..', import.meta.url))
const csp = (
  JSON.parse(readFileSync(join(root, '../shell/src-tauri/tauri.conf.json'), 'utf8')) as {
    app: { security: { csp: string } }
  }
).app.security.csp

async function resolved(mode: string, command: 'build' | 'serve') {
  return resolveConfig({ root, configFile: join(root, 'vite.config.ts'), mode, logLevel: 'silent' }, command, mode)
}

const inputs = (input: unknown): string[] =>
  input === undefined
    ? []
    : typeof input === 'string'
      ? [input]
      : Array.isArray(input)
        ? input.map(String)
        : Object.values(input as Record<string, string>)

describe('[BL-0413] the perf build has its own entry and folder, under the app CSP', () => {
  it('in the perf mode: perf.html is the only input, the folder is its own, no port of its own, the CSP header kept', async () => {
    const config = await resolved('perf', 'build')
    expect(inputs(config.build.rolldownOptions.input).map((f) => resolve(root, f))).toEqual([join(root, 'perf.html')])
    const out = resolve(root, config.build.outDir)
    expect(out).toBe(join(root, 'node_modules', '.cache', 'ft-perf-build'))
    expect(out.startsWith(join(root, 'dist') + sep) || out === join(root, 'dist')).toBe(false)
    expect(config.build.emptyOutDir).toBe(true)
    // S0305 (BL-0481): the port is the command line's (`--port 0`); Vite's own default stands here
    expect(config.preview.port).toBe((await resolved('production', 'build')).preview.port)
    expect(config.preview.headers['Content-Security-Policy']).toBe(csp)
  })

  it('in every other mode the app is unchanged: index.html, dist/', async () => {
    for (const mode of ['production', 'development']) {
      const config = await resolved(mode, 'build')
      expect(inputs(config.build.rolldownOptions.input), mode).toEqual([])
      expect(resolve(root, config.build.outDir), mode).toBe(join(root, 'dist'))
      expect(config.preview.headers['Content-Security-Policy'], mode).toBe(csp)
    }
  })
})

interface Listed {
  file: string
  project: string
}

/** Every test Playwright lists with `config`: its file (absolute) and project. */
// Playwright keeps a transform cache in the temp folder; each run here gets its own, removed afterwards (BL-0346)
const scratch = mkdtempSync(join(tmpdir(), 'ft-perf-list-'))
afterAll(() => {
  rmSync(scratch, { recursive: true, force: true })
})

async function listed(config: string | null): Promise<{ tests: Listed[]; projects: string[] }> {
  const args = [join(root, 'node_modules/@playwright/test/cli.js'), 'test', '--list', '--reporter=json']
  if (config !== null) args.push('--config', config)
  const { stdout } = await promisify(execFile)(process.execPath, args, {
    cwd: root,
    env: { ...process.env, TMPDIR: scratch },
    maxBuffer: 64 * 1024 * 1024,
  })
  interface Suite {
    specs: { file: string; tests: { projectName: string }[] }[]
    suites?: Suite[]
  }
  const report = JSON.parse(stdout) as {
    config: { rootDir: string; projects: { name: string }[] }
    suites: Suite[]
    errors: unknown[]
  }
  expect(report.errors).toEqual([])
  const tests: Listed[] = []
  const collect = (suite: Suite) => {
    for (const spec of suite.specs)
      for (const t of spec.tests) tests.push({ file: join(report.config.rootDir, spec.file), project: t.projectName })
    for (const s of suite.suites ?? []) collect(s)
  }
  report.suites.forEach(collect)
  return { tests, projects: report.config.projects.map((p) => p.name) }
}

const perfDir = join(root, 'e2e', 'perf') + sep

describe('[BL-0413] the perf project is kept out of pnpm e2e and a bare playwright test', () => {
  it('the default config lists no perf test and has no perf project', async () => {
    const { tests, projects } = await listed(null)
    expect(tests.length).toBeGreaterThan(0)
    expect(projects).not.toContain('perf')
    expect(tests.filter((t) => t.file.startsWith(perfDir))).toEqual([])
  })

  it('the perf config lists every perf test, in the perf project only, and nothing else', async () => {
    const { tests, projects } = await listed('playwright.perf.config.ts')
    expect(projects).toEqual(['perf'])
    expect(tests.length).toBeGreaterThanOrEqual(7)
    expect(tests.filter((t) => !t.file.startsWith(perfDir))).toEqual([])
    expect(new Set(tests.map((t) => t.project))).toEqual(new Set(['perf']))
  })

  it('the perf project is Chromium, one worker, with no per-test time limit, on the browser clock', async () => {
    const config = (await import('../../../playwright.perf.config')).default
    expect(config.workers).toBe(1)
    expect(config.fullyParallel).toBe(false)
    expect(config.timeout).toBe(0)
    expect(
      config.projects?.map((p) => [p.name, p.use?.browserName ?? p.use?.defaultBrowserType, p.use?.realClock]),
    ).toEqual([['perf', 'chromium', true]])
  })

  it('every other project keeps the harness frozen clock (must not pass: realClock outside the perf config)', () => {
    // the harness's default is the frozen clock; the default config never names the option (read as text: importing
    // it would set the test process's TZ)
    expect(readFileSync(join(root, 'e2e/harness/fixtures.ts'), 'utf8')).toMatch(
      /realClock: \[false, \{ scope: 'worker', option: true \}\]/,
    )
    expect(readFileSync(join(root, 'playwright.config.ts'), 'utf8')).not.toMatch(/realClock/)
    // and the harness refuses it in any other project, however it is set (a spec's `test.use` too; verifier F2): its
    // guard, which runs on every test, checks it first (`checkRealClock`, tests/unit/e2eHarness.test.ts)
    expect(readFileSync(join(root, 'e2e/harness/fixtures.ts'), 'utf8')).toMatch(
      /use, testInfo\) => \{\n\s+checkRealClock\(testInfo\.project\.name, realClock\)/,
    )
  })
})
