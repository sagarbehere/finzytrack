// The window save (S0264, S-U2 U2-8; B.4 `features/changes/`): `useProposal`, the one window path for every write
// (lane A's ⌘S on the draft, Register in Import, a dialog's Save), and its review dialog, ProposalReview. S0280 (U2-10):
// Undo: the shell's `UndoHost` (one per open workspace) and the ways in (`requestUndo`, `requestUndoChain`), with the
// words a disabled Undo says (`undoReason`, `UNDO_RUNNING`) and whether an undo runs (`undoRunning`).
export { default as ProposalReview } from './ProposalReview.vue'
export { default as UndoHost } from './UndoHost.vue'
export type { ApplyOutcome } from './applyOutcome'
export type { ScreenFacts } from './decideSave'
export { requestUndo, requestUndoChain, tellUndoBlocked, undoRunning } from './undoRequests'
export { undoReason, UNDO_RUNNING } from './undoWords'
export { useProposal, type ProposalFlow } from './useProposal'
