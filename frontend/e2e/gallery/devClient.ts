// The dev server's client opens a WebSocket for hot reload; a gallery spec answers it with a socket that reaches
// nothing (the harness refuses every real WebSocket, INV-24), so the page is never reloaded. Only the run's own dev
// server's socket is answered: its port is the one the kernel gave it (S0305, BL-0481; e2e/harness/ports.ts).
import type { Page } from '@playwright/test'

import { GALLERY_PORT, runOrigin } from '../harness/ports'

export async function quietDevClient(page: Page): Promise<void> {
  const { port } = new URL(runOrigin(GALLERY_PORT))
  await page.routeWebSocket(new RegExp(`^ws://localhost:${port}/`), () => undefined)
}
