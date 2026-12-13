// A Playwright web server's command (S0305, BL-0481; the orchestrator's option B after two runs in which every
// gallery page stayed blank): `node scripts/e2e-serve.mjs <page> <vite arguments…>`. It starts Vite with the given
// arguments (`--port 0`: a port the kernel gives it), reads the port from Vite's Local line, asks the server for
// `<page>` until it answers 200, and only then prints the line the config waits for (`readyLine`, read by
// `e2e/harness/ports.ts`'s `printedPort`). On the base Playwright's `url` probe asked for that page before any test, so
// the dev server's dependency crawl began before the tests' own first requests; this keeps that order. Vite's own
// output passes through (its Local line is not the ready line). A Local line that names no localhost port stops Vite
// at once. The wrapper ends when Vite ends, with its code (1 when stopped that way), and stops Vite when it is stopped
// itself.
import { spawn } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { stripVTControlCharacters } from 'node:util'

const LOCAL = /Local:\s+http:\/\/localhost:(\d+)\//

/** The port Vite's Local line names in `text` (colour codes allowed), or null. */
export function vitePort(text) {
  const m = LOCAL.exec(stripVTControlCharacters(text))
  return m === null ? null : Number(m[1])
}

/** The line the config waits for, once `port` has answered. */
export function readyLine(port) {
  return `e2e-serve ready: http://localhost:${String(port)}/\n`
}

/** Asks `url` until it answers 200 (a refused connection or another status: asked again after a pause). Playwright's
 * web server timeout bounds the whole start. */
export async function warmUp(url, { fetch = globalThis.fetch, pause = () => sleep(100) } = {}) {
  for (;;) {
    try {
      if ((await fetch(url)).status === 200) return
    } catch {
      // not listening yet
    }
    await pause()
  }
}

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms))
}

async function main([page, ...args]) {
  if (page === undefined || !page.startsWith('/')) throw new Error('usage: e2e-serve.mjs <page> <vite arguments…>')
  const vite = fileURLToPath(new URL('../node_modules/vite/bin/vite.js', import.meta.url))
  const child = spawn(process.execPath, [vite, ...args], { stdio: ['ignore', 'pipe', 'inherit'] })
  for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, () => child.kill(signal))
  let out = ''
  let port = null
  child.on('exit', (code) => process.exit(code === null || code === 0 ? (port === null ? 1 : 0) : code))
  child.stdout.on('data', (d) => {
    process.stdout.write(d)
    if (port !== null) return
    out += stripVTControlCharacters(d.toString())
    const local = /^.*Local:.*\n/m.exec(out)?.[0]
    if (local === undefined) return
    port = vitePort(local)
    if (port === null) {
      // a Local line this wrapper cannot read (another host): stop at once rather than leave the run waiting
      process.stderr.write(`e2e-serve: Vite's Local line names no localhost port: ${local}`)
      child.kill()
      return
    }
    void warmUp(`http://localhost:${String(port)}${page}`).then(() => process.stdout.write(readyLine(port)))
  })
}

if (process.argv[1] === fileURLToPath(import.meta.url)) await main(process.argv.slice(2))
