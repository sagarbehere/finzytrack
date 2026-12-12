// @vitest-environment node
// [BL-0481] Each browser run on ports the kernel gives it (S0305): two checkouts' runs at once never meet on a port.
// (1) The configs: every web server of `playwright.config.ts` and `playwright.perf.config.ts` is started with
// `--port 0` and waits for the port it prints, with no `url` or `port` of its own (Playwright would probe that fixed
// address); every project's baseURL is the printed port's origin; no fixed loopback port is left in the configs, the
// perf build plugin or any e2e file. (2) The wait's pattern reads the port from a real Vite dev server's own output,
// and two servers started at once with the gallery command's arguments get two ports and each answers: the nearest honest proof
// that two runs do not collide, short of two whole runs (the one-off run of that is in the S0305 journal). (3) The
// run's port is refused when it is not a number, privileged, or the owner's running app (8001, INV-24).
// Must not pass: a fixed port in a config or a spec; a web server Playwright probes at a fixed URL; a pattern that
// misses Vite's line; two servers on one port; a run's origin on port 8001.
import { spawn, type ChildProcess } from 'node:child_process'
import { mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { stripVTControlCharacters } from 'node:util'

import type { PlaywrightTestConfig } from '@playwright/test'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { OWNER_PORT } from '../../../e2e/harness/policy'
import { GALLERY_PORT, PERF_PORT, PREVIEW_PORT, printedPort, runOrigin, serverOrigin } from '../../../e2e/harness/ports'

const root = fileURLToPath(new URL('../../..', import.meta.url))

type WebServer = NonNullable<Extract<PlaywrightTestConfig['webServer'], readonly unknown[]>>[number]

/** A config read with the given run ports in the environment (as a worker reads it); the test process's TZ, which
 * the default config sets, is put back. */
async function config(file: string, env: Record<string, string | undefined>): Promise<PlaywrightTestConfig> {
  const saved = { ...process.env }
  vi.resetModules()
  try {
    for (const [k, v] of Object.entries(env)) {
      if (v === undefined) Reflect.deleteProperty(process.env, k)
      else process.env[k] = v
    }
    return ((await import(/* @vite-ignore */ join(root, file))) as { default: PlaywrightTestConfig }).default
  } finally {
    for (const k of Object.keys(process.env)) if (!(k in saved)) Reflect.deleteProperty(process.env, k)
    Object.assign(process.env, saved)
  }
}
const servers = (c: PlaywrightTestConfig): WebServer[] =>
  c.webServer === undefined ? [] : Array.isArray(c.webServer) ? c.webServer : [c.webServer]

const PORTS = { [PREVIEW_PORT]: '41001', [GALLERY_PORT]: '41002', [PERF_PORT]: '41003' }

describe('[BL-0481] the configs start every server on a port the kernel gives it', () => {
  it('the default config: two servers, each on port 0, each waiting for its printed port; baseURLs follow', async () => {
    const c = await config('playwright.config.ts', PORTS)
    const s = servers(c)
    expect(s.map((x) => [x.url, x.port])).toEqual([
      [undefined, undefined],
      [undefined, undefined],
    ])
    expect(s.map((x) => x.command)).toEqual([
      'pnpm build && pnpm exec vite preview --port 0 --strictPort',
      'pnpm exec vite --port 0 --strictPort',
    ])
    expect(s.map((x) => String(x.wait?.stdout))).toEqual([
      String(printedPort(PREVIEW_PORT)),
      String(printedPort(GALLERY_PORT)),
    ])
    expect(c.use?.baseURL).toBe('http://localhost:41001')
    const bases: Record<string, string | undefined> = {}
    for (const p of c.projects ?? []) bases[p.name ?? ''] = p.use?.baseURL ?? c.use?.baseURL
    expect(bases).toEqual({
      chromium: 'http://localhost:41001',
      webkit: 'http://localhost:41001',
      'chromium-kolkata': 'http://localhost:41001',
      'gallery-chromium': 'http://localhost:41002',
      'gallery-webkit': 'http://localhost:41002',
      'gallery-kolkata': 'http://localhost:41002',
    })
  })

  it('the perf config: its server on port 0, waiting for its printed port; its baseURL follows', async () => {
    const c = await config('playwright.perf.config.ts', PORTS)
    const s = servers(c)
    expect(s.map((x) => [x.url, x.port, x.command, String(x.wait?.stdout)])).toEqual([
      [
        undefined,
        undefined,
        'pnpm exec vite build --mode perf --logLevel warn && pnpm exec vite preview --mode perf --port 0 --strictPort',
        String(printedPort(PERF_PORT)),
      ],
    ])
    expect(c.projects?.map((p) => p.use?.baseURL)).toEqual(['http://localhost:41003'])
  })

  it('before a server has printed its port (the main process`s first read) no baseURL is made up', async () => {
    const none = { [PREVIEW_PORT]: undefined, [GALLERY_PORT]: undefined, [PERF_PORT]: undefined }
    const c = await config('playwright.config.ts', none)
    expect([c.use?.baseURL, ...(c.projects ?? []).map((p) => p.use?.baseURL)].filter(Boolean)).toEqual([])
    const perf = await config('playwright.perf.config.ts', none)
    expect((perf.projects ?? []).map((p) => p.use?.baseURL).filter(Boolean)).toEqual([])
  })

  it('must not pass: a fixed loopback port in a config, the perf plugin or any e2e file', () => {
    const files = ['playwright.config.ts', 'playwright.perf.config.ts', 'scripts/perf-build.mjs']
    const walk = (dir: string): string[] =>
      readdirSync(join(root, dir), { withFileTypes: true }).flatMap((e) =>
        e.isDirectory() ? walk(join(dir, e.name)) : e.name.endsWith('.ts') ? [join(dir, e.name)] : [],
      )
    files.push(...walk('e2e'))
    const fixed = files.flatMap((f) =>
      [...readFileSync(join(root, f), 'utf8').matchAll(/(?:localhost|127\.0\.0\.1)\\?:\d{2,5}\b/g)].map(
        (m) => `${f}: ${m[0]}`,
      ),
    )
    expect(fixed).toEqual([])
    expect(readFileSync(join(root, 'scripts/perf-build.mjs'), 'utf8')).not.toMatch(/\bport\s*:/)
  })
})

describe('[BL-0481] the run`s origin', () => {
  it('is the printed port on localhost; none before it is known; refused when not a usable port of our own', () => {
    expect(serverOrigin(PREVIEW_PORT, { [PREVIEW_PORT]: '51125' })).toBe('http://localhost:51125')
    expect(serverOrigin(PREVIEW_PORT, {})).toBeUndefined()
    for (const bad of ['', 'x', '0', '80', '1024', '65536', '4173.5', ' 5000', String(OWNER_PORT)])
      expect(() => serverOrigin(PREVIEW_PORT, { [PREVIEW_PORT]: bad }), bad).toThrow(/not a port of the run/)
  })

  it('inside a test the port must be known', () => {
    const saved = process.env[GALLERY_PORT]
    Reflect.deleteProperty(process.env, GALLERY_PORT)
    try {
      expect(() => runOrigin(GALLERY_PORT)).toThrow(/no port yet/)
      process.env[GALLERY_PORT] = '51126'
      expect(runOrigin(GALLERY_PORT)).toBe('http://localhost:51126')
    } finally {
      if (saved === undefined) Reflect.deleteProperty(process.env, GALLERY_PORT)
      else process.env[GALLERY_PORT] = saved
    }
  })

  it('the pattern takes the Local line only, as Playwright reads it (VT codes stripped), never the Network line', () => {
    const out = '  VITE v8.3.4  ready in 153 ms\n\n  ➜  Local:   http://localhost:51125/\n  ➜  Network: use --host\n'
    const m = printedPort(GALLERY_PORT).exec(out)
    expect(m?.groups).toEqual({ [GALLERY_PORT.toLowerCase()]: '51125' })
    expect(printedPort(GALLERY_PORT).exec('  ➜  Network: http://192.168.1.2:51125/\n')).toBeNull()
  })
})

// Two dev servers by the gallery's own command line, at once, each in a folder of its own under the run's temp folder:
// a dev server in the checkout would write its dependency cache (`node_modules/.vite/deps`), and one stopped while it
// writes leaves no cache, so the next gallery run's pages wait for a reload that never comes (seen in S0305's first
// full run: every gallery test failed). Each is stopped at the end and its folder removed.
const started: { child: ChildProcess; folder: string }[] = []
afterEach(async () => {
  for (const { child, folder } of started.splice(0)) {
    if (child.exitCode === null) {
      const gone = new Promise((r) => child.once('exit', r))
      child.kill()
      await gone
    }
    rmSync(folder, { recursive: true, force: true })
  }
})

/** Starts Vite with `args` (the gallery command's own) in a folder of its own and answers the port its output names,
 * read by the config's pattern from the output with VT codes stripped (as Playwright reads it). */
function serve(args: readonly string[], pattern: RegExp, group: string): Promise<number> {
  const folder = mkdtempSync(join(tmpdir(), 'ft-ports-'))
  writeFileSync(join(folder, 'index.html'), '<!doctype html><title>ports</title>')
  const vite = join(root, 'node_modules/vite/bin/vite.js')
  const child = spawn(process.execPath, [vite, ...args], { cwd: folder, stdio: ['ignore', 'pipe', 'pipe'] })
  started.push({ child, folder })
  return new Promise((resolve, reject) => {
    let out = ''
    child.stdout.on('data', (d: Buffer) => {
      out += stripVTControlCharacters(d.toString())
      pattern.lastIndex = 0
      const port = pattern.exec(out)?.groups?.[group]
      if (port !== undefined) resolve(Number(port))
    })
    child.on('exit', (code) => {
      reject(new Error(`the server ended (${String(code)}) before naming its port:\n${out}`))
    })
  })
}

describe('[BL-0481] two runs at once: each server on its own port', () => {
  it('two dev servers by the gallery command`s arguments get two ports the kernel chose, and each answers', async () => {
    const c = await config('playwright.config.ts', PORTS)
    const gallery = servers(c)[1]
    const pattern = gallery?.wait?.stdout
    if (gallery === undefined || pattern === undefined) throw new Error('no gallery server')
    const prefix = 'pnpm exec vite '
    expect(gallery.command.startsWith(prefix)).toBe(true)
    const args = gallery.command.slice(prefix.length).split(' ')
    const group = GALLERY_PORT.toLowerCase()
    const [a, b] = await Promise.all([serve(args, pattern, group), serve(args, pattern, group)])
    expect(a).not.toBe(b)
    for (const port of [a, b]) {
      expect(port).toBeGreaterThan(1024)
      expect(port).not.toBe(OWNER_PORT)
      expect((await fetch(`http://localhost:${String(port)}/`)).status).toBe(200)
    }
  })
})
