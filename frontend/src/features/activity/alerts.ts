// The band's and the bell's words for agent changes that broke a reconciled balance, pure (S0257; S-U2 Part A "The band
// and the bell", board 1; ADR-0073 decision 3, owner: "Yes, this is okay."; INV-12).
// - **Which changes:** an agent's change (either party an agent: `kind: agent`, as the list's filter) that was saved
//   (`applied`: a change not saved, saving or that cannot be told broke nothing the ledger shows), breaks one or more
//   reconciled balances (`breaks_reconciled`) and is not known to be reviewed (a mark that cannot be read counts as not
//   reviewed, as the list's "Not reviewed" does). "Not reviewed" alone is never counted here.
// - **The band:** one change: "An agent’s change broke a reconciled balance." then who, when (the computer's time,
//   ADR-0023) and each broken balance from the change's record, named by the end of the day its check confirms and
//   with the change the ledger would need, the same for every account kind (S0306, BL-0520; S-U2 Part A "The band",
//   UX-D8, MR14, JA-7; `balanceWords.needFigure`): "Liabilities:Card at the end of 2026-11-30: to agree, your ledger
//   would need +100.35 EUR" (EP-23: nothing added, compared or rounded), or "your ledger no longer agrees with the
//   statement" when the server has no number (Beancount may have rounded, shared-layer §3.4). Without the
//   record's balances (its read failed, or it holds none) the line says who and when only. Two or more: "N agent
//   changes broke reconciled balances."
// - **The bell:** one entry per change: the same title, then who, when and the change's summary.
// Every name and account is ledger or caller text, drawn as text (INV-09); who is `whoText`: the notices take text, so
// an agent's name is followed by the agent mark's words "(agent)" (S0269, BL-0444).
import type { ActivityRow, ListedChange, RecordedBreak } from '../../api/schemas'
import { checkDay, needFigure } from '../../components/app/change/balanceWords'
import { localMinute } from '../../domain/dates'
import { formatCount } from '../../domain/format'
import { whoText } from './rows'

export const ALERT_TITLE = 'An agent’s change broke a reconciled balance.'

/** A change the band and the bell tell, with its time. */
export interface FlaggedChange extends ListedChange {
  readonly at: string
}

const byAgent = (c: ListedChange) => c.proposer.kind === 'agent' || c.applier.kind === 'agent'

/** The changes of `rows` the band and the bell tell, in the list's order. */
export function flaggedAgentChanges(rows: readonly ActivityRow[]): FlaggedChange[] {
  const out: FlaggedChange[] = []
  for (const r of rows) {
    const c = r.change
    // S0280: an undone change no longer breaks the balance, so the band leaves on undo (Part A, the band and the bell)
    if (c === null || !byAgent(c) || c.status !== 'applied' || c.reviewed === true || c.undone === true) continue
    if (c.breaks_reconciled === null || c.breaks_reconciled < 1) continue
    out.push({ ...c, at: r.at })
  }
  return out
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

/** The band's line and the bell's entries for `changes`; `breaks` is the one change's broken balances (null: not
 * read). */
export function alertView(
  changes: readonly FlaggedChange[],
  timeZone: string,
  breaks: readonly RecordedBreak[] | null,
): AlertView {
  const lead = (c: FlaggedChange) => `${whoText(c)}, ${localMinute(c.at, timeZone) ?? c.at}`
  const entries = changes.map((c) => ({ changeId: c.change_id, title: ALERT_TITLE, body: `${lead(c)}: ${c.summary}` }))
  const [only] = changes
  if (only === undefined) return { band: null, entries }
  if (changes.length > 1)
    return {
      band: {
        title: `${formatCount(changes.length)} agent changes broke reconciled balances.`,
        body: '',
        changeId: null,
      },
      entries,
    }
  const words = (breaks ?? []).map(breakWords)
  const body = words.length === 0 ? `${lead(only)}.` : `${lead(only)}: ${words.join('; ')}.`
  return { band: { title: ALERT_TITLE, body, changeId: only.change_id }, entries }
}
