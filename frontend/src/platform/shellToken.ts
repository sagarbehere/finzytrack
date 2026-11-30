// The window's shell token (S0194, BL-0115; ADR-0040 amendment of 2026-11-30). The sidecar answers only requests that
// carry it (`X-FT-Token`, sent by `api/client.ts`). The page's host sets it before the page's own scripts run, as
// `window.__FT_SHELL__ = {token}`: the desktop window's initialization script (BL-0095), the acceptance harness's
// `addInitScript` (e2e/harness/fixtures.ts). Anything else is no token, and the sidecar then refuses every call.

interface ShellHost {
  __FT_SHELL__?: unknown
}

export function shellToken(host: ShellHost = window as ShellHost): string | null {
  const shell = host.__FT_SHELL__
  if (typeof shell !== 'object' || shell === null) return null
  const token: unknown = (shell as { token?: unknown }).token
  return typeof token === 'string' && token !== '' ? token : null
}
