// @vitest-environment node
// [BL-0481] Each browser run on ports the kernel gives it (S0305): two checkouts' runs at once never meet on a port.
// (1) The configs: every web server of `playwright.config.ts` and `playwright.perf.config.ts` is started with
// `--port 0` and waits for the port it prints, with no `url` or `port` of its own (Playwright would probe that fixed
// address); every project's baseURL is the printed port's origin; no fixed loopback port is left in the configs, the
// perf build plugin or any e2e file. (2) The wait patterns read the port from the real servers' ready lines (the
// preview, the gallery's dev server and the perf preview, by the configs' command lines through the warm-up wrapper and
// the app's Vite config, coloured as under Playwright), and four started at once get four ports and each answers: the nearest honest proof
// that two runs do not collide, short of two whole runs (the one-off run of that is in the S0305 journal). (3) The
// run's port is refused when it is not a number, privileged, or the owner's running app (8001, INV-24).
// Must not pass: a fixed port in a config or a spec; a web server Playwright probes at a fixed URL; a pattern that
// misses Vite's line; two servers on one port; a run's origin on port 8001.
import { spawn, type ChildProcess } from 'node:child_process'
import { mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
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
      'pnpm build && node scripts/e2e-serve.mjs / preview --port 0 --strictPort',
      'node scripts/e2e-serve.mjs /dev/gallery --port 0 --strictPort',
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
        'pnpm exec vite build --mode perf --logLevel warn && node scripts/e2e-serve.mjs /perf.html preview --mode perf --port 0 --strictPort',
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

  it('the pattern takes the wrapper`s ready line only, never Vite`s own Local or Network line (S0305 fix round 2)', () => {
    const out =
      '  ➜  Local:   http://localhost:51125/\n  ➜  Network: use --host\ne2e-serve ready: http://localhost:51125/\n'
    const m = printedPort(GALLERY_PORT).exec(out)
    expect(m?.groups).toEqual({ [GALLERY_PORT.toLowerCase()]: '51125' })
    expect(printedPort(GALLERY_PORT).exec('  ➜  Local:   http://localhost:51125/\n')).toBeNull()
    expect(printedPort(GALLERY_PORT).exec('  ➜  Network: http://192.168.1.2:51125/\n')).toBeNull()
  })
})

// The servers by the configs' own command lines (the warm-up wrapper, S0305 fix round 2) and the app's own Vite
// config, as Playwright starts them (its
// `FORCE_COLOR=1`, so the port arrives wrapped in colour codes), each with its dependency cache and preview folder in a
// folder of its own under the run's temp folder (S0305 fix round 1, verifier F2). A Vite started from a test must not
// use the checkout's `node_modules/.vite`: under vitest its config hash differs (NODE_ENV=test), so it removes that
// cache and rebuilds it, and one stopped half-way leaves none (S0305's first full e2e run: every gallery page blank).
const started: { child: ChildProcess; folder: string; output: string[] }[] = []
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

/** The wrapper's arguments in a web server's command (its page, then Vite's): the part after its last `&&` (the build
 * before it is not run here). */
function serverArgs(command: string): string[] {
  const server = command.split('&&').at(-1)?.trim() ?? ''
  const prefix = 'node scripts/e2e-serve.mjs'
  expect(server.startsWith(prefix), command).toBe(true)
  return server.slice(prefix.length).trim().split(/\s+/)
}

/** Starts the wrapper with `args` over the app's own Vite config (its cache and preview folder moved to a folder of its
 * own) and answers the port its ready line names, read by the config's pattern with VT codes stripped (as Playwright
 * reads it): the line comes only after the server's page answered 200. */
function serve(args: readonly string[], pattern: RegExp, group: string): Promise<number> {
  const folder = mkdtempSync(join(tmpdir(), 'ft-ports-'))
  mkdirSync(join(folder, 'out'))
  for (const page of ['index.html', 'perf.html'])
    writeFileSync(join(folder, 'out', page), '<!doctype html><title>ports</title>')
  const wrapper = join(folder, 'vite.config.mjs')
  const at = (p: string) => JSON.stringify(p)
  // BL-1021 (S1084): the dev server watches no file (`server.watch: null`). Its config is written here just before it
  // starts, and on macOS the file watcher can report that write after it began watching: Vite then reads "config
  // changed", restarts and closes the connection being asked (S1080's sighting). The plugin prints the running server's
  // watch setting, so the test reads it from the server itself.
  writeFileSync(
    wrapper,
    `import base from ${at(join(root, 'vite.config.ts'))}\n` +
      `const watch = { name: 'ft-ports-watch', configureServer: (s) => ` +
      `{ console.log('ft-ports watch: ' + JSON.stringify(s.config.server.watch)) } }\n` +
      `export default { ...base, root: ${at(root)}, cacheDir: ${at(join(folder, 'cache'))}, ` +
      `plugins: [...(base.plugins ?? []), watch], server: { ...base.server, watch: null }, ` +
      `build: { ...base.build, outDir: ${at(join(folder, 'out'))} } }\n`,
  )
  const child = spawn(process.execPath, [join(root, 'scripts/e2e-serve.mjs'), ...args, '--config', wrapper], {
    cwd: root,
    env: { ...process.env, FORCE_COLOR: '1' },
    stdio: ['ignore', 'pipe', 'pipe'],
  })
  const output: string[] = []
  started.push({ child, folder, output })
  child.stderr.on('data', (d: Buffer) => output.push(stripVTControlCharacters(d.toString())))
  return new Promise((resolve, reject) => {
    let out = ''
    child.stdout.on('data', (d: Buffer) => {
      output.push(stripVTControlCharacters(d.toString()))
      out += stripVTControlCharacters(d.toString())
      // the wrapper's ready line, whole: the pattern must read the port from it (a line it misses fails here, never
      // waits; a Vite Local line the wrapper cannot read ends the wrapper, which fails below)
      const line = /^.*e2e-serve ready:.*\n/m.exec(out)?.[0]
      if (line === undefined) return
      pattern.lastIndex = 0
      const port = pattern.exec(line)?.groups?.[group]
      if (port === undefined) reject(new Error(`the pattern ${String(pattern)} misses the server's line: ${line}`))
      else resolve(Number(port))
    })
    child.on('exit', (code) => {
      reject(new Error(`the server ended (${String(code)}) before naming its port:\n${out}`))
    })
  })
}

/** The status `url` answers. BL-1021 (S1031): a failed ask is reported with what the k-th server was doing then (ended
 * or not, and all it printed), so a sighting says whether the server had ended or another listener answered. */
async function answer(k: number, url: string): Promise<number> {
  try {
    return (await fetch(url)).status
  } catch (e) {
    const server = started[k]
    // undici's SocketError names the socket's ends: which address answered (Vite listens on one of localhost's)
    const cause = (e as { cause?: { code?: unknown; message?: unknown; socket?: unknown } }).cause
    const state =
      server === undefined
        ? 'no server'
        : `exit code ${String(server.child.exitCode)}, signal ${String(server.child.signalCode)}`
    throw new Error(
      `asking ${url} failed (${String(cause?.code)}: ${String(cause?.message)}; socket ${JSON.stringify(cause?.socket)}); ` +
        `the server then: ${state}; ` +
        `its output:\n${server?.output.join('') ?? ''}`,
      { cause: e },
    )
  }
}

describe('[BL-0481] two runs at once: each server on its own port', () => {
  it('the preview, two gallery and the perf servers, at once, by the configs: each prints a port of its own', async () => {
    const app = servers(await config('playwright.config.ts', PORTS))
    const perf = servers(await config('playwright.perf.config.ts', PORTS))
    const runs = [
      { server: app[0], group: PREVIEW_PORT, path: '/' },
      { server: app[1], group: GALLERY_PORT, path: '/dev/gallery' },
      { server: app[1], group: GALLERY_PORT, path: '/dev/gallery' },
      { server: perf[0], group: PERF_PORT, path: '/perf.html' },
    ].map(({ server, group, path }) => {
      const pattern = server?.wait?.stdout
      if (server === undefined || pattern === undefined) throw new Error(`no server for ${group}`)
      return { port: serve(serverArgs(server.command), pattern, group.toLowerCase()), path }
    })
    const ports = await Promise.all(runs.map((r) => r.port))
    expect(new Set(ports).size).toBe(ports.length)
    for (const [k, port] of ports.entries()) {
      expect(port).toBeGreaterThan(1024)
      expect(port).not.toBe(OWNER_PORT)
      expect(await answer(k, `http://localhost:${String(port)}${runs[k]?.path ?? ''}`)).toBe(200)
    }
  })
})

describe('[BL-1021] the test`s dev server watches no file (S1084)', () => {
  it('must not pass: a gallery server the test starts watches its files, so its config written just before it starts restarts it', async () => {
    const gallery = servers(await config('playwright.config.ts', PORTS))[1]
    const pattern = gallery?.wait?.stdout
    if (gallery === undefined || pattern === undefined) throw new Error('no gallery server')
    await serve(serverArgs(gallery.command), pattern, GALLERY_PORT.toLowerCase())
    expect(started[0]?.output.join('')).toMatch(/^ft-ports watch: null$/m)
  })
})

describe('[BL-1021] a failed ask names what its server was doing', () => {
  it('must not pass: a server that has ended is asked: the failure names its ending and its output, never only "fetch failed"', async () => {
    const preview = servers(await config('playwright.config.ts', PORTS))[0]
    const pattern = preview?.wait?.stdout
    if (preview === undefined || pattern === undefined) throw new Error('no preview server')
    const port = await serve(serverArgs(preview.command), pattern, PREVIEW_PORT.toLowerCase())
    const server = started[0]
    if (server === undefined) throw new Error('not started')
    const gone = new Promise((r) => server.child.once('exit', r))
    server.child.kill()
    await gone
    await expect(answer(0, `http://localhost:${String(port)}/`)).rejects.toThrow(
      /asking http:\/\/localhost:\d+\/ failed \(.*\); the server then: exit code \d+, signal \S+; its output:\n.*e2e-serve ready/s,
    )
  })
})
