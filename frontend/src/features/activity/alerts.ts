// The band's and the bell's words for AI changes that broke a reconciled balance, pure (S0257; S-U2 Part A "The band
// and the bell", board 1; ADR-0073 decision 3, ADR-0076 decision 4, owner: "Yes, this is okay."; INV-12).
// - **Which changes: the server's** (S1015, the broad review's R-1/C-1, C-15, C-16): every change of the server's
//   answer to the band's read (`changes.list` with `flagged: true, reviewed: false`, `useActivityAlerts.ts`), in its
//   order, judged by nothing here. The server's `flagged_of` takes a change that broke one or more reconciled balances,
//   was saved or cannot be told (S0288, INV-22) and that no person undid (S0310, BL-0525: an AI's undo leaves it);
//   "not reviewed" takes every change no person marked or saved, so only an agent's or the AI Assistant's. The count
//   is the server's `total_changes`, not the page's length. "Not reviewed" alone is never counted here.
// - **Every line is true for the change's state, now and later** (S1015 fix round 1, verifier V-1; the change page's
//   rule, `ChangeView.vue` and `balanceWords.ts`: "after this change", "would need", never "now"), so a bell entry,
//   kept as the history of what was told, stays true whatever happens to the change after:
//   - saved (`applied`): "An AI’s change broke a reconciled balance." and each broken balance in the band's short form
//     (`balanceWords.breakNeed`, S0306, BL-0520: "Liabilities:Card at the end of 2026-11-30: after this change your
//     ledger would need +100.35 EUR to agree"; EP-23: nothing added, compared or rounded);
//   - its save cannot be told, or still saving: "If an AI’s change was saved, it broke a reconciled balance." (the
//     page's "If this change was saved, …", in the past so it stays true after a later undo), the balances alike;
//   - undone by an AI, or cannot tell whether undone (only a person's undo unflags it): the saved title, and only the
//     checks it broke ("Liabilities:Card at the end of 2026-11-30"), never a gap, which the undo may have put back.
//   After who and when (the computer's time, ADR-0023) the line names a state that is not plainly saved in the Status
//   column's words (`rows.ts` `markers`: "(Undone)", "(Cannot tell whether it was saved)", "(Saving)", "(Cannot tell
//   whether undone)"). Without the record's balances (its read failed, or it holds none) the line says who, when and
//   the state only. S1027 (the UX red team's UX-12): the band's line ends who, when and the state with a full stop, so
//   its balance part holds the line's one colon ("Claude Desktop (agent), <when>. Liabilities:Card at the end of
//   2026-11-30: after this change your ledger would need +100.35 EUR to agree."). Two or more: "N AI changes broke
//   reconciled balances.", or "… broke, or may have broken, …" when one listed is not saved for certain or the server
//   counts more than the page holds.
// - **The bell:** one entry per change of the page: its title, then who, when, the state and the change's summary.
// Every name and account is ledger or caller text, drawn as text (INV-09); who is `whoText`: the notices take text, so
// an agent's name is followed by the agent mark's words "(agent)" (S0269, BL-0444).
import type { ActivityPageAnswer, ListedChange, RecordedBreak } from '../../api/schemas'
import { breakNeed, checkDay } from '../../components/app/change/balanceWords'
import { localMinute } from '../../domain/dates'
import { formatCount } from '../../domain/format'
import { markers, whoText } from './rows'

export const ALERT_TITLE = 'An AI’s change broke a reconciled balance.'
/** The title of a change whose save cannot be told or is still running (the change page's conditional). */
export const IF_SAVED_TITLE = 'If an AI’s change was saved, it broke a reconciled balance.'

/** A change the band and the bell tell, with its time. */
interface FlaggedChange extends ListedChange {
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

/** Whether the change was saved for certain (its title says "broke"; else "If … was saved"). */
const saved = (c: ListedChange) => c.status === 'applied'

/** One broken balance in words: the band's short form, or only the check when the change may have been undone. */
function breakWords(c: ListedChange, b: RecordedBreak): string {
  return c.undone === false ? breakNeed(b) : `${b.account} ${checkDay(b.date)}`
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
  const title = (c: ListedChange) => (saved(c) ? ALERT_TITLE : IF_SAVED_TITLE)
  const entries = changes.map((c) => ({ changeId: c.change_id, title: title(c), body: `${lead(c)}: ${c.summary}` }))
  const [only] = changes
  if (total > 1) {
    const certain = total === changes.length && changes.every(saved)
    const verb = certain ? 'broke' : 'broke, or may have broken,'
    return {
      band: { title: `${formatCount(total)} AI changes ${verb} reconciled balances.`, body: '', changeId: null },
      entries,
    }
  }
  if (only === undefined) return { band: null, entries }
  const words = (breaks ?? []).map((b) => breakWords(only, b))
  const body = words.length === 0 ? `${lead(only)}.` : `${lead(only)}. ${words.join('; ')}.`
  return { band: { title: title(only), body, changeId: only.change_id }, entries }
}
