// What a change's page says in its header (S0263, S-U2 U2-6; Part A "A change's detail page", "Words used on these
// screens", D9, D10; boards 2, 3), pure (INV-12). Status is said as the server says it (INV-22): "Cannot tell" is never
// "Not saved". S0280 (U2-10): whether the change is undone, as the server's undone rule says (`undone`, S0261).
import type { ChangeAnswer } from '../../api/schemas'
import { isAiApp } from '../../components/app/party'
import { whoParts } from './rows'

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
        // S0300 (BL-0463): the registry's words; the code only when this build has none for it
        line: answer.reason ?? (answer.code === null ? null : `Finzytrack’s reason code: ${answer.code}.`),
        checkLedger: false,
      }
    case 'unknown':
      return { text: 'Cannot tell', line: 'Finzytrack cannot tell whether this change was saved.', checkLedger: true }
    case 'queued':
    case 'pending':
      return { text: 'Saving…', line: null, checkLedger: false }
  }
}

/** Who made the change: the proposer, "saved by" the applier when another party saved it (`whoParts`, drawn with the
 * agent mark by `WhoText`), and, for an agent, that its name is as claimed. */
export function whoLines(change: NonNullable<ChangeAnswer['change']>): {
  who: ReturnType<typeof whoParts>
  note: string | null
} {
  const agent = isAiApp(change.proposer) || isAiApp(change.applier)
  return { who: whoParts(change), note: agent ? AS_CLAIMED : null }
}

/** The not-found card's words (BL-0446: the trail's settings are not in `CHANGE_NOT_FOUND` yet, so no number is
 * named). */
export const NOT_FOUND = {
  title: 'This workspace has no record of that change.',
  body: 'Activity keeps only the newest changes, up to a set size. Older changes are removed. The link may also be from another workspace.',
} as const

/** Whether the change is undone (S0280; S0261's rule as `changes.get` answers it): "Undone" with the undo to open, or
 * "Cannot tell whether undone" (an undo of it whose outcome is not known, or a later record by a newer Finzytrack:
 * true of both; the disabled Undo's reason tells them apart, S0300); null when it is not undone. */
export function undoneStatus(
  answer: Pick<ChangeAnswer, 'undone' | 'undone_by'>,
): { readonly text: string; readonly by: string | null } | null {
  if (answer.undone === true) return { text: 'Undone', by: answer.undone_by }
  if (answer.undone === null) return { text: 'Cannot tell whether undone', by: null }
  return null
}
