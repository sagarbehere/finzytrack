// [CAP-WS-RECOVER-FIRST] [CAP-DATA-BOOT] An interrupted save is undone before the workspace opens (S0184; INV-32;
// engine-jobs §8.1 "Afterwards", §9.2). This run's demo holds a save cut off right before its close (the launcher's
// --plant-unfinished-save: the engine's own durable order, the record left `.open`). The real sidecar's boot runs
// recover-all, which undoes it, then opens the workspace: the shell is active and the notice band says, in the
// server's words, "Finzytrack undid an interrupted save in workspace." (`msg:recovery.undone`, the demo folder's name).
import { checkA11y, expect, test } from './harness/fixtures'

test.use({ plantUnfinishedSave: true })

test.describe('[CAP-WS-RECOVER-FIRST] the boot undoes an interrupted save, then opens', () => {
  test('the notice names the workspace and the shell is active', async ({ page }) => {
    await page.goto('/accounts')
    await expect(page.getByRole('navigation', { name: 'Main' }).getByRole('link')).toHaveCount(9)
    const notice = page.getByRole('status').filter({ hasText: 'Finzytrack undid an interrupted save in workspace.' })
    await expect(notice).toHaveCount(1)
    await checkA11y(page)
  })
})
