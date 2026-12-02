// What the shell shows for one answer of `GET /api/boot` (CAP-DATA-BOOT; S0175; the board `BootInShell.dc.html`).
// The screens decide nothing the server decides (INV-12): the shell opens only when the server says the workspace is
// READY with no engine problem, and a problem is shown in the server's own words (its message, cause sentence and
// next step; app.api.boot, app.boot.text). The app's own problem comes first (S0183: a refused workspace registry; no
// workspace was assessed then, and no Retry in the app can help it). Then an engine problem: it is why the saves could
// not be checked, and the workspace's "could not check" problem would only repeat it. Only APP_READY with a READY
// workspace opens the shell (no WARMING since S0205: an open whose mirror could not be published is NOT_OPENED); while
// the workspace opens (OPENING) the shell says so. The frontend boot machine of ARCHITECTURE.md §7
// arrives with the boot's first user event (Retry, BL-0154, BL-0333); today the boot has none, only a poll.
import { problemNextStep } from '../../components/app/errorFacts'
import type { BootData, DriveNotice } from '../../api/schemas'

export interface BootWorkspace {
  readonly name: string
  readonly path: string
}

export type BootView =
  /** `drives`: the open's drive notices (S0212), shown in the band. */
  | { kind: 'ready'; workspace: BootWorkspace; drives: readonly DriveNotice[] }
  | { kind: 'recovering' }
  | { kind: 'opening'; workspace: BootWorkspace }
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
  const problem = data.app.problem ?? data.engine ?? data.workspace?.problem ?? null
  if (problem !== null) {
    return {
      kind: 'problem',
      code: problem.code,
      message: problem.message,
      cause: problem.cause,
      // S0203: the safe sentence only on a workspace problem the base worded with it (`problemNextStep`)
      nextStep: problem === data.workspace?.problem ? problemNextStep(problem) : problem.next_step,
      workspace,
    }
  }
  const phase = data.workspace?.phase
  if (data.app.phase === 'APP_READY' && workspace !== null && phase === 'READY') {
    return { kind: 'ready', workspace, drives: data.workspace?.drive_notices ?? [] }
  }
  if (data.app.phase === 'APP_READY' && workspace !== null && phase === 'OPENING') {
    return { kind: 'opening', workspace }
  }
  return { kind: 'welcome' }
}

/** The poll interval for the answer last seen: only while the boot recovers or opens its workspace. */
export function bootPollMs(data: BootData | undefined): number | false {
  if (data === undefined) return false
  return data.app.phase === 'RECOVERING' || data.workspace?.phase === 'OPENING' ? BOOT_POLL_MS : false
}

/** The notices the boot asks for (S0184: one per workspace whose interrupted save it undid), in its own words. */
export function bootNotices(data: BootData | undefined): readonly string[] {
  return data?.notices.map((n) => n.text) ?? []
}
