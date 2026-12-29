// [INV-33] [CAP-MCP-AGENT-SWITCH] Settings' "Allow AI agents" by the keyboard alone (S0248, BL-0392; shared-layer
// §4.2): off by default; Space turns it on through the real sidecar (`agents.allow`, S1038), the one-time Claude
// Desktop setup shows the config the sidecar built for this install, Enter on Copy copies exactly it and says so;
// turning it off hides the setup. A failed save shows the server's words and the box off. Both themes pass axe; the
// section fits a 360 px window. The clipboard is the page's own stub (no real clipboard is touched); the run's
// sidecar is shared by the worker's tests, so each test leaves agents off.
import type { Page } from '@playwright/test'

import { checkA11y, expect, test } from './harness/fixtures'

const BOX = { name: 'Allow AI agents' }

async function stubClipboard(page: Page, works: boolean): Promise<void> {
  await page.addInitScript((ok: boolean) => {
    const copied: string[] = []
    Object.defineProperty(window, '__copied', { value: copied })
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: {
        writeText: (text: string) => {
          if (!ok) return Promise.reject(new Error('refused'))
          copied.push(text)
          return Promise.resolve()
        },
      },
    })
  }, works)
}

async function copied(page: Page): Promise<string[]> {
  return page.evaluate(() => (window as unknown as { __copied: string[] }).__copied)
}

async function openSettings(page: Page): Promise<void> {
  await page.emulateMedia({ colorScheme: 'light' })
  await page.goto('/settings')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Settings')
  await expect(page.getByRole('checkbox', BOX)).toBeEnabled()
}

/** From the skip link to the page, then Tab: the first stop in the page is the box. */
async function tabToBox(page: Page): Promise<void> {
  await page.keyboard.press('Tab')
  await expect(page.getByRole('link', { name: 'Skip to content' })).toBeFocused()
  await page.keyboard.press('Enter')
  await page.keyboard.press('Tab')
  await expect(page.getByRole('checkbox', BOX)).toBeFocused()
}

test.describe('[INV-33] [CAP-MCP-AGENT-SWITCH] Allow AI agents by keyboard alone', () => {
  test.afterEach(async ({ request, run }) => {
    const r = await request.post(`${run.backend}/api/ops/agents.allow`, {
      data: { request_id: crypto.randomUUID(), allowed: false },
    })
    expect(r.status()).toBe(200)
  })

  test('off by default; Space turns it on and shows the setup; Enter on Copy copies the config; Space turns it off', async ({
    page,
    request,
    run,
  }) => {
    await stubClipboard(page, true)
    await openSettings(page)
    const box = page.getByRole('checkbox', BOX)
    await expect(box).not.toBeChecked()
    await expect(page.getByRole('region', { name: 'Claude Desktop config' })).toHaveCount(0)
    await tabToBox(page)
    await page.keyboard.press('Space')
    await expect(box).toBeChecked()
    await expect(box).toBeFocused()
    const config = page.getByRole('region', { name: 'Claude Desktop config' })
    await expect(config).toBeVisible()
    const shown = (await config.textContent()) ?? ''
    const parsed = JSON.parse(shown) as { mcpServers: { finzytrack: { command: string; args: string[] } } }
    expect(parsed.mcpServers.finzytrack.args.slice(0, 4)).toEqual(['-I', '-m', 'app.mcp.bridge', '--app-local-data'])
    const served = (await (await request.get(`${run.backend}/api/ops/agents.get`)).json()) as {
      data: { allowed: boolean; desktop_config: string }
    }
    expect(served.data).toEqual({ allowed: true, desktop_config: shown })
    await page.keyboard.press('Tab')
    await expect(config).toBeFocused()
    await page.keyboard.press('Tab')
    const copy = page.getByRole('button', { name: 'Copy' })
    await expect(copy).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(page.getByRole('status').filter({ hasText: 'Copied.' })).toBeVisible()
    expect(await copied(page)).toEqual([shown])
    await checkA11y(page)
    await page.emulateMedia({ colorScheme: 'dark' })
    // S0248 round 1 (CI, chromium-kolkata): axe measured the Copy button between the two themes; wait for the page to
    // be in the dark theme (its class set) before measuring, so the fade that follows is the one axe waits out
    await expect(page.locator('html')).toHaveClass(/(^|\s)dark(\s|$)/)
    await checkA11y(page)
    await page.keyboard.press('Shift+Tab')
    await page.keyboard.press('Shift+Tab')
    await expect(box).toBeFocused()
    await page.keyboard.press('Space')
    await expect(box).not.toBeChecked()
    await expect(config).toHaveCount(0)
    const after = (await (await request.get(`${run.backend}/api/ops/agents.get`)).json()) as {
      data: { allowed: boolean }
    }
    expect(after.data.allowed).toBe(false)
  })

  test('a copy the system refuses says how to copy by hand, never "Copied."', async ({ page }) => {
    await stubClipboard(page, false)
    await openSettings(page)
    await tabToBox(page)
    await page.keyboard.press('Space')
    await expect(page.getByRole('checkbox', BOX)).toBeChecked()
    await page.getByRole('button', { name: 'Copy' }).focus()
    await page.keyboard.press('Enter')
    await expect(page.getByRole('status').filter({ hasText: 'Select the text above and copy it.' })).toBeVisible()
    await expect(page.getByRole('status').filter({ hasText: 'Copied.' })).toHaveCount(0)
  })

  test("a save that failed shows the server's words and the box stays off", async ({ page, problems }) => {
    await page.route('**/api/ops/agents.allow', async (route) => {
      if (route.request().method() !== 'POST') {
        await route.fallback()
        return
      }
      await route.fulfill({
        status: 503,
        json: {
          error: {
            code: 'AGENT_SWITCH_NOT_SAVED',
            class: 'unavailable',
            message: 'Finzytrack could not save the Allow AI agents setting. AI agents are off for now.',
            data_safe: true,
            next_step: "Try again. If it keeps failing, check that Finzytrack's app data folder can be written.",
            issues: [],
            retryable: true,
            retry_after_ms: null,
            details: null,
            correlation_id: 'req-1',
            outcome: null, // S1052: the server's outcome for the code
          },
          meta: { request_id: 'req-1', workspace_id: null, ledger_version: null, config_version: null },
        },
      })
    })
    await openSettings(page)
    await tabToBox(page)
    await page.keyboard.press('Space')
    await expect(page.getByText('AI agents are off for now.')).toBeVisible()
    await expect(page.getByRole('checkbox', BOX)).not.toBeChecked()
    await expect(page.getByRole('region', { name: 'Claude Desktop config' })).toHaveCount(0)
    // the refused save's own 503, and nothing else
    expect(problems.filter((p) => !p.includes('/api/ops/agents.allow') && !p.includes('503'))).toEqual([])
    problems.length = 0
  })

  test('the section fits a 360 px window: the config scrolls in its own box, the page never sideways', async ({
    page,
  }) => {
    await page.setViewportSize({ width: 360, height: 800 })
    await openSettings(page)
    await page.getByRole('checkbox', BOX).focus()
    await page.keyboard.press('Space')
    const config = page.getByRole('region', { name: 'Claude Desktop config' })
    await expect(config).toBeVisible()
    const box = await config.boundingBox()
    expect(box).not.toBeNull()
    expect((box?.x ?? 0) + (box?.width ?? 0)).toBeLessThanOrEqual(360)
    const copy = await page.getByRole('button', { name: 'Copy' }).boundingBox()
    expect((copy?.x ?? 0) + (copy?.width ?? 0)).toBeLessThanOrEqual(360)
  })
})

// [INV-33] [CAP-MCP-KEYS] "Connect an AI app" by the keyboard alone (S0323, BL-0518 K1a;
// `design/specs/verticals/S-K-ai-app-keys.md` §3, §9 boards 4 and 5): the form makes a key through the real sidecar
// (`agents.keys.create`, S1038), the key is shown once with Claude Desktop's config holding it in `env`, Copy key
// copies exactly it, Esc closes and drops it (the form opens empty again), and the list the sidecar answers never
// holds the key. The run's sidecar is shared by the worker's tests, so each test names its key uniquely.
test.describe('[INV-33] [CAP-MCP-KEYS] Connect an AI app by keyboard alone', () => {
  test('Tab to Connect, fill the form, Enter creates; the key is shown once and Copy key copies it', async ({
    page,
    request,
    run,
  }, info) => {
    const name = `Tallyfox ${String(info.workerIndex)}-${String(info.repeatEachIndex)}-${info.project.name}`
    await stubClipboard(page, true)
    await openSettings(page)
    await tabToBox(page)
    await page.keyboard.press('Tab')
    const connect = page.getByRole('button', { name: 'Connect an AI app…' })
    await expect(connect).toBeFocused()
    await page.keyboard.press('Enter')
    const dialog = page.getByRole('dialog', { name: 'Connect an AI app' })
    await expect(dialog).toBeVisible()
    const field = dialog.getByRole('textbox', { name: 'Name' })
    await expect(field).toBeFocused()
    await page.keyboard.type(name)
    await page.keyboard.press('Tab')
    const may = dialog.getByRole('checkbox', { name: 'It may also save changes' })
    await expect(may).toBeFocused()
    await page.keyboard.press('Space')
    await expect(may).toBeChecked()
    await expect(dialog.getByText('Read and change: It can also save changes')).toBeVisible()
    await page.keyboard.press('Tab')
    const limit = dialog.getByRole('textbox', { name: 'Changes per hour' })
    await expect(limit).toBeFocused()
    await expect(limit).toHaveValue('60')
    await checkA11y(page)
    await page.keyboard.press('Enter')
    const shown = page.getByRole('dialog', { name: `Key for ${name}` })
    await expect(shown).toBeVisible()
    const copyKey = shown.getByRole('button', { name: 'Copy key' })
    await expect(copyKey).toBeFocused()
    const key = ((await shown.getByRole('region', { name: 'The key', exact: true }).textContent()) ?? '').trim()
    expect(key).toMatch(/^ftk_[A-Za-z0-9_-]{11}_[A-Za-z0-9_-]{43}$/)
    const config = (await shown.getByRole('region', { name: 'Claude Desktop config with the key' }).textContent()) ?? ''
    const server = (JSON.parse(config) as { mcpServers: { finzytrack: { args: string[]; env: object } } }).mcpServers
      .finzytrack
    expect(server.env).toEqual({ FINZYTRACK_KEY: key })
    expect(server.args.join(' ')).not.toContain(key)
    await page.keyboard.press('Enter')
    await expect(shown.getByRole('status').filter({ hasText: 'Copied.' })).toBeVisible()
    expect(await copied(page)).toEqual([key])
    await checkA11y(page)
    const listed = await request.get(`${run.backend}/api/ops/agents.keys.list`)
    const text = await listed.text()
    expect(text).not.toContain(key)
    const keys = (JSON.parse(text) as { data: { keys: { name: string; may: string; per_hour: number }[] } }).data.keys
    expect(keys.filter((k) => k.name === name).map((k) => [k.may, k.per_hour])).toEqual([['change', 60]])
    await page.keyboard.press('Escape')
    await expect(shown).toHaveCount(0)
    await expect(connect).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(page.getByRole('dialog', { name: 'Connect an AI app' })).toBeVisible()
    await expect(page.getByRole('textbox', { name: 'Name' })).toHaveValue('')
    await expect(page.getByText(key)).toHaveCount(0)
    await page.keyboard.press('Escape')
  })

  test('Done closes the shown key by the keyboard and drops it; the form opens empty again', async ({ page }, info) => {
    // S0323 round 1 (verifier V-1, red team RT-2): Done, not only Esc, takes the dialog's one close path.
    const name = `Donefox ${String(info.workerIndex)}-${String(info.repeatEachIndex)}-${info.project.name}`
    await openSettings(page)
    const connect = page.getByRole('button', { name: 'Connect an AI app…' })
    await connect.focus()
    await page.keyboard.press('Enter')
    const dialog = page.getByRole('dialog', { name: 'Connect an AI app' })
    await expect(dialog.getByRole('textbox', { name: 'Name' })).toBeFocused()
    await page.keyboard.type(name)
    await page.keyboard.press('Enter')
    const shown = page.getByRole('dialog', { name: `Key for ${name}` })
    await expect(shown.getByRole('button', { name: 'Copy key' })).toBeFocused()
    const key = ((await shown.getByRole('region', { name: 'The key', exact: true }).textContent()) ?? '').trim()
    expect(key).toMatch(/^ftk_/)
    await page.keyboard.press('Tab')
    await page.keyboard.press('Tab')
    const done = shown.getByRole('button', { name: 'Done' })
    await expect(done).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(shown).toHaveCount(0)
    await expect(connect).toBeFocused()
    await expect(page.getByText(key)).toHaveCount(0)
    await page.keyboard.press('Enter')
    await expect(page.getByRole('dialog', { name: 'Connect an AI app' })).toBeVisible()
    await expect(page.getByRole('textbox', { name: 'Name' })).toHaveValue('')
    await expect(page.getByText(key)).toHaveCount(0)
    await page.keyboard.press('Escape')
  })

  test("a name already taken shows the server's words and keeps the form", async ({
    page,
    request,
    run,
    problems,
  }, info) => {
    const name = `Taken ${String(info.workerIndex)}-${String(info.repeatEachIndex)}-${info.project.name}`
    const first = await request.post(`${run.backend}/api/ops/agents.keys.create`, {
      data: { request_id: crypto.randomUUID(), name, may: 'read' },
    })
    expect(first.status()).toBe(200)
    await openSettings(page)
    await page.getByRole('button', { name: 'Connect an AI app…' }).click()
    const dialog = page.getByRole('dialog', { name: 'Connect an AI app' })
    await dialog.getByRole('textbox', { name: 'Name' }).fill(name.toUpperCase())
    await expect(dialog.getByRole('textbox', { name: 'Name' })).toBeFocused()
    await page.keyboard.press('Enter')
    const field = dialog.getByRole('textbox', { name: 'Name' })
    await expect(dialog.getByText('Another AI app key already has this name.')).toBeVisible()
    await expect(field).toHaveValue(name.toUpperCase())
    await expect(field).toHaveAttribute('aria-invalid', 'true')
    await expect(page.getByText(/ftk_/)).toHaveCount(0)
    // the refused create's own 409, and nothing else
    expect(problems.filter((p) => !p.includes('/api/ops/agents.keys.create') && !p.includes('409'))).toEqual([])
    problems.length = 0
  })
})
