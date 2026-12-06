// The dev launcher's Vite plugin (S0216, BL-0380; design/specs/shared-layer.md §8 row 1). Inert unless
// scripts/dev_launch.py started this Vite: it then passes the sidecar's port and the shell token in two environment
// variables (never in argv, which other local users can list, and never in a URL; ADR-0040, INV-23), and the page's
// port in a third (S0253).
//
// With both set, on the dev server only (never a build, never `vite preview`, which the acceptance harness uses):
// - the page gets the token before any of its own scripts, as `window.__FT_SHELL__ = {token}`, frozen: what the desktop
//   window's initialization script will do (BL-0095) and the harness's `addInitScript` does (e2e/harness/fixtures.ts);
// - /api, /health and /mcp go to the sidecar on loopback; `changeOrigin` gives the sidecar its own `Host`, which its
//   caller gate requires (app.api.callers), and the page's own `X-FT-Token` header passes through;
// - Vite listens on 127.0.0.1 on the port the launcher names in a third variable (S0253): one the OS picked for it just
//   before, which the sidecar is told as the page's origin (`--ui-origin`, the links to changes), with `strictPort`
//   (taken meanwhile: Vite does not start); it prints one line, `FT_VITE_READY {"port":N}`, once it listens, so the
//   launcher never guesses a port and never touches the owner's running app (ADR-0065);
// - `server.allowedHosts` is left at Vite's default (only localhost names: a DNS-rebinding page is refused) and CORS is
//   off: Vite's default answers CORS for every localhost origin, so another local server's page could read this page,
//   token and all.
// The token variable is removed from the environment as soon as it is read, so no child of Vite inherits it; the token
// is kept only in the plugin's closure, never in the configuration Vite may print.

export const PORT_VAR = 'FT_DEV_SIDECAR_PORT'
export const TOKEN_VAR = 'FT_DEV_SHELL_TOKEN'
export const UI_PORT_VAR = 'FT_DEV_VITE_PORT'
const READY = 'FT_VITE_READY '
// app.api.callers' shape for the shell token: 32 to 128 characters of base64url
const SHELL_KEY_SHAPE = new RegExp('^[A-Za-z0-9_-]{32,128}$')
const OWNER_PORT = 8001 // the owner's running v0.3 app (scripts/acceptance/launcher.py OWNER_PORT)
const ROUTES = '^/(?:api|health|mcp)(?:[/?]|$)'

/** A port the launcher hands over: above 1024, at most 65535, never the owner's running app's; else null. */
function launcherPort(text) {
  const port = typeof text === 'string' && /^[1-9][0-9]{0,4}$/.test(text) ? Number(text) : NaN
  return port > 1024 && port <= 65535 && port !== OWNER_PORT ? port : null
}

function sidecarPort(text) {
  const port = launcherPort(text)
  if (port === null) throw new Error(`${PORT_VAR}=${JSON.stringify(text)} is not the sidecar's port`)
  return port
}

function pagePort(text) {
  const port = launcherPort(text)
  if (port === null) throw new Error(`${UI_PORT_VAR}=${JSON.stringify(text ?? null)} is not the page's port`)
  return port
}

/**
 * The plugin, or null when the launcher did not start this Vite.
 * @param {Record<string, string | undefined>} env the environment (process.env); the token variable is removed from it
 * @param {(line: string) => void} print where the ready line goes (stdout)
 */
export function devLaunch(env = process.env, print = (line) => process.stdout.write(`${line}\n`)) {
  const portText = env[PORT_VAR]
  const token = env[TOKEN_VAR]
  if (portText === undefined || token === undefined) return null
  Reflect.deleteProperty(env, TOKEN_VAR)
  if (!SHELL_KEY_SHAPE.test(token)) throw new Error(`${TOKEN_VAR} is not a shell token`) // never echoes the value
  const port = sidecarPort(portText)
  const listen = pagePort(env[UI_PORT_VAR])
  return {
    name: 'finzytrack-dev-launch',
    apply: (_config, { command, isPreview }) => command === 'serve' && isPreview !== true,
    config: () => ({
      server: {
        host: '127.0.0.1',
        port: listen,
        strictPort: true,
        open: false,
        cors: false,
        proxy: { [ROUTES]: { target: `http://127.0.0.1:${String(port)}`, changeOrigin: true, ws: false } },
      },
    }),
    configureServer(server) {
      server.httpServer?.once('listening', () => {
        const address = server.httpServer?.address()
        if (address !== null && typeof address === 'object') print(READY + JSON.stringify({ port: address.port }))
      })
    },
    transformIndexHtml: () => [
      {
        tag: 'script',
        // The token is base64url (checked above), so its JSON text cannot close the script or break out of the string
        children: `Object.defineProperty(window, '__FT_SHELL__', { value: Object.freeze({ token: ${JSON.stringify(token)} }) })`,
        injectTo: 'head-prepend',
      },
    ],
  }
}
