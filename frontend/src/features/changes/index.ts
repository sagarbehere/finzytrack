// The window save (S0264, S-U2 U2-8; B.4 `features/changes/`): `useProposal`, the one window path for every write
// (lane A's ⌘S on the draft, Register in Import, a dialog's Save), and its review dialog, ProposalReview.
export { default as ProposalReview } from './ProposalReview.vue'
export type { ApplyOutcome } from './applyOutcome'
export type { ScreenFacts } from './decideSave'
export { useProposal } from './useProposal'
