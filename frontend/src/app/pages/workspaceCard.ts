// What the workspace card says (S0221; ADR-0018; design/specs/verticals/A-transactions.md Part B, B.1.3), pure
// (INV-12): for an address naming `key`, which is not the open workspace, from the app-scoped workspace list
// (`GET /api/workspaces`, the switcher's read). The list names the workspace when it has the key; the key is "not on
// this computer" only when the list answered without it; before the list has answered, when its read failed, or when
// the app's registry has a problem, the card claims neither and names no workspace. A re-read of the list (the
// window shown again, the switcher opened) keeps its last answer, so the card, Open and the focus on it stay (S0221
// verifier F1).
import type { WorkspacesData } from '../../api/schemas'

export type WorkspaceCardView = { kind: 'registered'; name: string } | { kind: 'unregistered' } | { kind: 'unknown' }

export function workspaceCardView(key: string, list: WorkspacesData | undefined, failed: boolean): WorkspaceCardView {
  if (failed || list === undefined || list.problem !== null) return { kind: 'unknown' }
  const entry = list.workspaces.find((w) => w.key === key)
  return entry === undefined ? { kind: 'unregistered' } : { kind: 'registered', name: entry.name }
}
