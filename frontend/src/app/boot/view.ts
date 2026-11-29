// What the shell shows for one answer of `GET /api/boot` (CAP-DATA-BOOT; S0175; the board `BootInShell.dc.html`).
// The screens decide nothing the server decides (INV-12): the shell opens only when the server says the workspace is
// READY with no engine problem, and a problem is shown in the server's own words (its message, cause sentence and
// next step; app.api.boot, app.boot.text). An engine problem comes first: it is why the saves could not be checked,
// and the workspace's "could not check" problem would only repeat it. The frontend boot machine of ARCHITECTURE.md §7
// arrives with the boot's first user event (Retry, BL-0154, BL-0333); today the boot has none, only a poll.
import type { BootData } from '../../api/schemas'

export interface BootWorkspace {
  readonly name: string
  readonly path: string
}

export type BootView =
  | { kind: 'ready'; workspace: BootWorkspace }
  | { kind: 'recovering' }
  | { kind: 'welcome' }
  | {
      kind: 'problem'
      code: string
      message: string
      cause: string | null
      nextStep: string
      workspace: BootWorkspace | null
    }

/** How often the shell asks again while the boot is recovering (it answers at once, from memory; S0173). */
export const BOOT_POLL_MS = 500

export function bootView(data: BootData): BootView {
  if (data.app.phase === 'RECOVERING') return { kind: 'recovering' }
  const workspace = data.workspace === null ? null : { name: data.workspace.name, path: data.workspace.path }
  const problem = data.engine ?? data.workspace?.problem ?? null
  if (problem !== null) {
    return {
      kind: 'problem',
      code: problem.code,
      message: problem.message,
      cause: problem.cause,
      nextStep: problem.next_step,
      workspace,
    }
  }
  if (workspace !== null && data.workspace?.phase === 'READY') return { kind: 'ready', workspace }
  return { kind: 'welcome' }
}

/** The poll interval for the answer last seen: only while the boot is recovering. */
export function bootPollMs(data: BootData | undefined): number | false {
  return data?.app.phase === 'RECOVERING' ? BOOT_POLL_MS : false
}
