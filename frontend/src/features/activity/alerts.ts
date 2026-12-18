// The band's and the bell's words for AI changes that broke a reconciled balance, pure (S0257; S-U2 Part A "The band
// and the bell", board 1; ADR-0073 decision 3, ADR-0076 decision 4, owner: "Yes, this is okay."; INV-12).
// - **Which changes: the server's** (S1015, the broad review's R-1/C-1, C-15, C-16): every change of the server's
//   answer to the band's read (`changes.list` with `flagged: true, reviewed: false`, `useActivityAlerts.ts`), in its
//   order, judged by nothing here. The server's `flagged_of` takes a change that broke one or more reconciled balances,
//   was saved or cannot be told (S0288, INV-22) and that no person undid (S0310, BL-0525: an AI's undo leaves it);
//   "not reviewed" takes every change no person marked or saved, so only an agent's or the AI Assistant's. The count
//   is the server's `total_changes`, not the page's length. "Not reviewed" alone is never counted here.
// - **The band:** one change: "An AI’s change broke a reconciled balance." (conventions §1: text that covers an AI app
//   and the AI Assistant says "an AI") then who, when (the computer's time, ADR-0023), the change's state when it is
//   not plainly saved, in the Status column's words (`rows.ts` `markers`: "(Undone)", "(Cannot tell whether it was
//   saved)", "(Saving)", "(Cannot tell whether undone)"; S1015, INV-22: the band now tells such changes, so it says
//   so), and each broken balance from the change's record, named by the end of the day its check confirms and with
//   the change the ledger would need, the same for every account kind (S0306, BL-0520; S-U2 Part A "The band", UX-D8,
//   MR14, JA-7; `balanceWords.needFigure`): "Liabilities:Card at the end of 2026-11-30: to agree, your ledger would
//   need +100.35 EUR" (EP-23: nothing added, compared or rounded), or "your ledger no longer agrees with the
//   statement" when the server has no number (Beancount may have rounded, shared-layer §3.4). Without the record's
//   balances (its read failed, or it holds none) the line says who, when and the state only. Two or more: "N AI
//   changes broke reconciled balances."
// - **The bell:** one entry per change of the page: the same title, then who, when, the state and the change's summary.
// Every name and account is ledger or caller text, drawn as text (INV-09); who is `whoText`: the notices take text, so
// an agent's name is followed by the agent mark's words "(agent)" (S0269, BL-0444).
import type { ActivityPageAnswer, ListedChange, RecordedBreak } from '../../api/schemas'
import { checkDay, needFigure } from '../../components/app/change/balanceWords'
import { localMinute } from '../../domain/dates'
import { formatCount } from '../../domain/format'
import { markers, whoText } from './rows'

export const ALERT_TITLE = 'An AI’s change broke a reconciled balance.'

/** A change the band and the bell tell, with its time. */
export interface FlaggedChange extends ListedChange {
  readonly at: string
}

/** The changes the band and the bell tell: the page's, in its order, and how many the server counts in all. */
export interface Flagged {
  readonly changes: readonly FlaggedChange[]
  readonly total: number
}

/** The server's answer to the band's read, as the band and the bell tell it: every change of it (an outside row is
 * never in a flagged answer; it is skipped as the type allows it), and the server's count. */
export function flaggedChanges(page: ActivityPageAnswer): Flagged {
  const changes = page.items.flatMap((r) => (r.change === null ? [] : [{ ...r.change, at: r.at }]))
  return { changes, total: Math.max(page.total_changes, changes.length) }
}

/** One broken balance in words. */
function breakWords(b: RecordedBreak): string {
  const at = `${b.account} ${checkDay(b.date)}`
  if (b.off_by === null) return `${at}: your ledger no longer agrees with the statement`
  return `${at}: to agree, your ledger would need ${needFigure(b.off_by, b.commodity)}`
}

interface AlertEntry {
  readonly changeId: string
  readonly title: string
  readonly body: string
}

export interface AlertView {
  /** `changeId`: the one change the line tells of, whose page its Review opens (S0263, BL-0448); null for several. */
  readonly band: { readonly title: string; readonly body: string; readonly changeId: string | null } | null
  readonly entries: readonly AlertEntry[]
}

/** The band's line and the bell's entries for `flagged`; `breaks` is the one change's broken balances (null: not
 * read). */
export function alertView(flagged: Flagged, timeZone: string, breaks: readonly RecordedBreak[] | null): AlertView {
  const { changes, total } = flagged
  const lead = (c: FlaggedChange) => {
    const state = markers(c).filter((m) => m.id !== 'breaks')
    const words = state.length === 0 ? '' : ` (${state.map((m) => m.spoken).join(', ')})`
    return `${whoText(c)}, ${localMinute(c.at, timeZone) ?? c.at}${words}`
  }
  const entries = changes.map((c) => ({ changeId: c.change_id, title: ALERT_TITLE, body: `${lead(c)}: ${c.summary}` }))
  const [only] = changes
  if (total > 1)
    return {
      band: { title: `${formatCount(total)} AI changes broke reconciled balances.`, body: '', changeId: null },
      entries,
    }
  if (only === undefined) return { band: null, entries }
  const words = (breaks ?? []).map(breakWords)
  const body = words.length === 0 ? `${lead(only)}.` : `${lead(only)}: ${words.join('; ')}.`
  return { band: { title: ALERT_TITLE, body, changeId: only.change_id }, entries }
}
