// A transaction's flag as the user types it (S1055, A-transactions TS15; Part A "Flag: one character, checked against
// Beancount's flags", S.9). The set is the engine's grammar, generated (`generated/flags.gen.ts`, from
// `text_rules.TXN_FLAGS`; B.2.3), so the window refuses exactly what Beancount would not read. Pure. A flag is one
// character of that set, compared as typed: a lower-case `a` is refused, never upper-cased.
import { TXN_FLAGS } from './generated/flags.gen'

/** The one line a refused flag shows (and the flag editor's help). */
export const FLAG_HELP = 'A flag is one character: * ! & # ? % or a capital letter A-Z.'

/** Null when `text` is a flag Beancount reads, else the reason. Every flag is one UTF-16 unit, so a length of 1 is one
 * character of the set; anything longer (a second character, a combining mark, an astral one) is refused. */
export function flagRefusal(text: string): string | null {
  return text.length === 1 && TXN_FLAGS.includes(text) ? null : FLAG_HELP
}
