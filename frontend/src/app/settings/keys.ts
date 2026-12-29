// The "Connect an AI app" form's rules, pure (S0323, BL-0518 K1a; `design/specs/verticals/S-K-ai-app-keys.md` §3, §9
// boards 4 and 5): the name the user gives the app's key (1 to 40 printable characters, trimmed), its level ("Read
// only" or "Read and change", the owner's Q1 of 2026-12-13) and its changes per hour (1 to 1000, 60 by default, Q3).
// The server checks the same rules again; these only say what to fix before a request is sent.
import type { NewAgentKey } from '../../api/schemas'

const NAME_MOST = 40
export const PER_HOUR_MOST = 1000
export const PER_HOUR_DEFAULT = 60

export type May = NewAgentKey['may']

export const LEVELS: readonly { readonly may: May; readonly label: string; readonly help: string }[] = [
  { may: 'read', label: 'Read only', help: 'It can read your ledger but not change it.' },
  { may: 'change', label: 'Read and change', help: 'It can also save changes, which you review in Activity.' },
]

export interface KeyValues {
  name: string
  may: May
  perHour: string
}

export const INITIAL: KeyValues = { name: '', may: 'read', perHour: String(PER_HOUR_DEFAULT) }

/** What the server's `str.isprintable` refuses in a name: any "other" character (control, format, private use,
 * unassigned, a lone surrogate) and any separator but the plain space (a line break, a no-break space). */
const NOT_PRINTABLE = /[\p{C}\p{Z}]/u

export function nameProblem(raw: string): string | null {
  const name = raw.trim()
  if (name === '') return 'Enter a name for this AI app.'
  // Counted in code points, as the server counts.
  if (Array.from(name).length > NAME_MOST) return `Use at most ${String(NAME_MOST)} characters.`
  if (NOT_PRINTABLE.test(name.replaceAll(' ', ''))) return 'Use letters, digits, spaces and symbols only.'
  return null
}

export function perHourProblem(raw: string): string | null {
  const text = raw.trim()
  if (!/^\d{1,4}$/.test(text)) return `Enter a whole number from 1 to ${String(PER_HOUR_MOST)}.`
  const n = Number(text)
  return n < 1 || n > PER_HOUR_MOST ? `Enter a whole number from 1 to ${String(PER_HOUR_MOST)}.` : null
}

export function keyProblems(v: KeyValues): Partial<Record<keyof KeyValues, string | null>> {
  return { name: nameProblem(v.name), perHour: perHourProblem(v.perHour) }
}

/** The `agents.keys.create` request for values that passed `keyProblems`, with the press's request id (S1038). */
export function keyRequest(v: KeyValues, requestId: string): NewAgentKey {
  return { request_id: requestId, name: v.name.trim(), may: v.may, per_hour: Number(v.perHour.trim()) }
}
