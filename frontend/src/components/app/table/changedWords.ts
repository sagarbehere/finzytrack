// The words of a changed cell (S1067; R2-D34): what a screen reader hears for Show changes' old and new values. Pure.

/** An empty side of a change (3.22). */
export const EMPTY_SIDE_TEXT = '(empty)'

/** "Payee: Corner Bakery, was Corner Bkry" (R2-D34). */
export function changedWords(label: string, now: string, old: string): string {
  return `${label}: ${now === '' ? EMPTY_SIDE_TEXT : now}, was ${old === '' ? EMPTY_SIDE_TEXT : old}`
}
