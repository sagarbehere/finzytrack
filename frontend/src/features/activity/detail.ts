// What a change's page says in its header (S0263, S-U2 U2-6; Part A "A change's detail page", "Words used on these
// screens", D9, D10; boards 2, 3), pure (INV-12). Status is said as the server says it (INV-22): "Cannot tell" is never
// "Not saved", and nothing here names an undo, which U2-10 adds with its own rules (an undo once per change, S-W2).
import type { ChangeAnswer } from '../../api/schemas'
import { partyName } from './rows'

/** The page's status: its short words, and the line under the header when there is more to say. */
export interface DetailStatus {
  readonly text: string
  readonly line: string | null
  /** "Check the ledger: show these transactions" belongs under the line (D10). */
  readonly checkLedger: boolean
}

const AS_CLAIMED = 'The name the agent gave. Finzytrack cannot check it.'

/** The status of `answer` (a change with no readable record keeps its status; a newer record has its own words). */
export function detailStatus(answer: ChangeAnswer): DetailStatus {
  if (answer.newer && answer.change === null)
    return {
      text: 'Recorded by a newer Finzytrack',
      line: 'A newer version of Finzytrack recorded this change. Open it in that version to see it.',
      checkLedger: false,
    }
  switch (answer.status) {
    case 'applied':
      return { text: 'Saved', line: null, checkLedger: false }
    case 'not_applied':
      return {
        text: 'Not saved',
        line: answer.code === null ? null : `Finzytrack’s reason code: ${answer.code}.`,
        checkLedger: false,
      }
    case 'unknown':
      return { text: 'Cannot tell', line: 'Finzytrack cannot tell whether this change was saved.', checkLedger: true }
    case 'queued':
    case 'pending':
      return { text: 'Saving…', line: null, checkLedger: false }
  }
}

/** Who made the change: the proposer, "saved by" the applier when another party saved it, and, for an agent, that its
 * name is as claimed. */
export function whoLines(change: NonNullable<ChangeAnswer['change']>): { who: string; note: string | null } {
  const a = partyName(change.proposer)
  const b = partyName(change.applier)
  const same = change.proposer.kind === change.applier.kind && change.proposer.client === change.applier.client
  const agent = change.proposer.kind === 'agent' || change.applier.kind === 'agent'
  return { who: same ? a : `${a}, saved by ${b}`, note: agent ? AS_CLAIMED : null }
}

/** The not-found card's words (BL-0446: the trail's settings are not in `CHANGE_NOT_FOUND` yet, so no number is
 * named). */
export const NOT_FOUND = {
  title: 'This workspace has no record of that change.',
  body: 'Activity keeps only the newest changes, up to a set size. Older changes are removed. The link may also be from another workspace.',
} as const
