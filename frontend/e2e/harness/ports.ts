// The run's own ports (S0305, BL-0481): every server a Playwright run starts (the preview server, the gallery's dev
// server, the perf preview) is started with `--port 0`, so the kernel gives it a free port when it binds, and two runs
// (two checkouts, or two runs of one) never meet on a port. Each is started through `scripts/e2e-serve.mjs`, which
// reads the port from Vite's Local line, asks the server for its page until it answers 200 (the base's `url` probe,
// kept: S0305 fix round 2), then prints "e2e-serve ready: http://localhost:N/"; the web server's `wait.stdout`
// (`printedPort`) reads that line, and Playwright stores the named group, upper-cased, in the
// main process's environment before any worker starts. Each worker (forked after the servers are up) reads the
// config again with it, and so does any run a test starts (the harness self-test). A stale value in the shell is
// overwritten by the printed one; before a server has printed its port the config names no baseURL.
// The owner's running app (8001, INV-24) is never a run's port: the kernel gives ports from its ephemeral range, and
// `serverOrigin` refuses it anyway; `policy.ts` refuses every request to it whatever the origin list says.
import { OWNER_PORT } from './policy'

export const PREVIEW_PORT = 'FT_E2E_PREVIEW_PORT'
export const GALLERY_PORT = 'FT_E2E_GALLERY_PORT'
export const PERF_PORT = 'FT_E2E_PERF_PORT'
export type PortName = typeof PREVIEW_PORT | typeof GALLERY_PORT | typeof PERF_PORT

/** A web server's `wait.stdout`: `scripts/e2e-serve.mjs`'s ready line, printed once the server's page answered; its
 * group, upper-cased by Playwright, is `name`. */
export function printedPort(name: PortName): RegExp {
  return new RegExp(`e2e-serve ready: http://localhost:(?<${name.toLowerCase()}>\\d+)/`)
}

/** The origin of the run's server `name`, or undefined while its port is not known. A value that is not an
 * unprivileged port of our own (8001 is the owner's app) is refused. */
export function serverOrigin(name: PortName, env: Readonly<Record<string, string | undefined>> = process.env) {
  const value = env[name]
  if (value === undefined) return undefined
  const port = /^\d+$/.test(value) ? Number(value) : NaN
  if (!(port > 1024 && port <= 65535) || port === OWNER_PORT)
    throw new Error(`harness: ${name}=${JSON.stringify(value)} is not a port of the run`)
  return `http://localhost:${String(port)}`
}

/** The same inside a test, where the run's servers are up: their port must be known. */
export function runOrigin(name: PortName): string {
  const origin = serverOrigin(name)
  if (origin === undefined) throw new Error(`harness: no port yet for ${name} (its server has not printed one)`)
  return origin
}
