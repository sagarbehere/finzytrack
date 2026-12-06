// @vitest-environment node
// The dev launcher's Vite plugin (S0216, BL-0380; design/specs/shared-layer.md §8 row 1). scripts/dev_launch.py starts
// Vite with two variables: the sidecar's port and the shell token. The plugin then serves the page on loopback with the
// token as `window.__FT_SHELL__` (as the desktop window's initialization script will, BL-0095), proxies /api, /health
// and /mcp to the sidecar, and answers no CORS (another localhost origin must not read the page). Without both variables,
// and in `vite preview` or a build, it does nothing. The token is never in a URL, argv or a log (INV-23, ADR-0040).
import { runInNewContext } from 'node:vm'

import { describe, expect, it } from 'vitest'

import { devLaunch, PORT_VAR, TOKEN_VAR, UI_PORT_VAR } from '../../scripts/dev-launch.mjs'

const TOKEN = 'A'.repeat(20) + '_b-c'.repeat(6) // 44 characters of base64url, as secrets.token_urlsafe(32) gives

function env(extra: Record<string, string> = {}): Record<string, string | undefined> {
  return { [PORT_VAR]: '43123', [TOKEN_VAR]: TOKEN, [UI_PORT_VAR]: '51234', ...extra }
}

type Hook = (...args: unknown[]) => unknown
function hook(plugin: unknown, name: string): Hook {
  const h = (plugin as Record<string, unknown>)[name]
  if (typeof h === 'function') return h as Hook
  if (typeof h === 'object' && h !== null && 'handler' in h) return (h as { handler: Hook }).handler
  throw new Error(`no ${name} hook`)
}

describe('[S0216] the dev launcher plugin', () => {
  it('is absent without the launcher’s variables', () => {
    expect(devLaunch({})).toBeNull()
    expect(devLaunch({ [PORT_VAR]: '43123' })).toBeNull()
    expect(devLaunch({ [TOKEN_VAR]: TOKEN })).toBeNull()
  })

  it('applies to the dev server only, never to a build or vite preview', () => {
    const plugin = devLaunch(env())
    const apply = (plugin as { apply: Hook }).apply
    expect(apply({}, { command: 'serve', mode: 'development', isPreview: false })).toBe(true)
    expect(apply({}, { command: 'serve', mode: 'development', isPreview: true })).toBe(false)
    expect(apply({}, { command: 'build', mode: 'production', isPreview: false })).toBe(false)
  })

  it('puts the token in the page before any other script, as window.__FT_SHELL__', () => {
    const tags = hook(devLaunch(env()), 'transformIndexHtml')('<html></html>') as {
      tag: string
      children: string
      injectTo: string
    }[]
    expect(tags).toHaveLength(1)
    const [tag] = tags
    expect(tag?.tag).toBe('script')
    expect(tag?.injectTo).toBe('head-prepend')
    // The script defines the value exactly as the harness's init script does (frontend/e2e/harness/fixtures.ts)
    const window: Record<string, unknown> = {}
    runInNewContext(tag?.children ?? '', { window })
    expect(window['__FT_SHELL__']).toEqual({ token: TOKEN })
    expect(Object.isFrozen(window['__FT_SHELL__'])).toBe(true)
  })

  it('serves on loopback, with no CORS, the default allowedHosts and the three proxy routes', () => {
    const config = hook(devLaunch(env()), 'config')({}, { command: 'serve' }) as {
      server: Record<string, unknown>
    }
    const server = config.server
    expect(server['host']).toBe('127.0.0.1')
    expect(server['port']).toBe(51234) // the launcher's choice, told to the sidecar as its UI origin (S0253)
    expect(server['strictPort']).toBe(true)
    expect(server['cors']).toBe(false)
    expect(server['open']).toBe(false)
    expect('allowedHosts' in server).toBe(false)
    const proxy = server['proxy'] as Record<string, { target: string; changeOrigin: boolean; ws: boolean }>
    const keys = Object.keys(proxy)
    expect(keys).toHaveLength(1)
    const route = new RegExp(keys[0] ?? '')
    for (const path of ['/api/boot', '/api', '/health', '/mcp', '/api/w/x/ops/ledger.errors?a=1', '/health?x']) {
      expect(route.test(path), path).toBe(true)
    }
    for (const path of ['/', '/apix', '/healthz', '/mcpx', '/src/main.ts', '/x/api/boot', '/@vite/client']) {
      expect(route.test(path), path).toBe(false)
    }
    const target = proxy[keys[0] ?? '']
    expect(target).toEqual({ target: 'http://127.0.0.1:43123', changeOrigin: true, ws: false })
  })

  it('never holds the token in its configuration (Vite can print that)', () => {
    const config = hook(devLaunch(env()), 'config')({}, { command: 'serve' })
    expect(JSON.stringify(config)).not.toContain(TOKEN)
  })

  it('removes the token variable from the environment once read, so no child of Vite inherits it', () => {
    const e = env()
    devLaunch(e)
    expect(TOKEN_VAR in e).toBe(false)
    expect(e[PORT_VAR]).toBe('43123')
  })

  it('refuses a token or a port that is not one the launcher makes, without echoing the token', () => {
    for (const bad of [
      'short',
      'x'.repeat(129),
      'has space'.padEnd(40, 'a'),
      "quote'".padEnd(40, 'a'),
      '</script>'.padEnd(40, 'a'),
    ]) {
      expect(() => devLaunch(env({ [TOKEN_VAR]: bad }))).toThrow(/not a shell token/)
      try {
        devLaunch(env({ [TOKEN_VAR]: bad }))
      } catch (e) {
        expect(String(e)).not.toContain(bad)
      }
    }
    for (const bad of ['0', '8001', '1023', '65536', 'x', '43123 ', '-1']) {
      expect(() => devLaunch(env({ [PORT_VAR]: bad })), bad).toThrow(/not the sidecar's port/)
    }
  })

  it('[S0253] listens on the port the launcher chose, and refuses one that is not a port it chooses', () => {
    for (const bad of ['0', '8001', '1023', '65536', 'x', '51234 ', '-1', '']) {
      expect(() => devLaunch(env({ [UI_PORT_VAR]: bad })), bad).toThrow(/not the page's port/)
    }
    const e = env()
    Reflect.deleteProperty(e, UI_PORT_VAR)
    expect(() => devLaunch(e)).toThrow(/not the page's port/)
  })

  it('prints a ready line with its own port once it listens, and nothing else', () => {
    const lines: string[] = []
    const listeners: Record<string, () => void> = {}
    const server = {
      httpServer: {
        once: (event: string, fn: () => void) => (listeners[event] = fn),
        address: () => ({ port: 51234, address: '127.0.0.1', family: 'IPv4' }),
      },
    }
    const plugin = devLaunch(env(), (line: string) => lines.push(line))
    hook(plugin, 'configureServer')(server)
    expect(lines).toEqual([])
    listeners['listening']?.()
    expect(lines).toEqual(['FT_VITE_READY {"port":51234}'])
  })
})
