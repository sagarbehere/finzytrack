// Tags and links as the user types them (S1055, A-transactions TS15; Part A "Tags and links: chips; `#trip` or
// `^inv-12` then Space makes a chip; a word without `#` or `^` shows 'Start a tag with # or a link with ^.' instead of
// being dropped", 4.5; CAP-TXN-INLINE-EDIT: `#`, `^`, macOS `ˆ`). Pure.
// - A word is read by the character the user typed first: `#` a tag, `^` a link, and the caret a Mac's dead key types
//   (`ˆ`, U+02C6) a link. A word without one is refused with the words above, never guessed.
// - A tag's or link's own characters are not checked here: the grammar is the backend's (ADR-0024 rejects a window copy
//   of it); `txn.batch` refuses a name Beancount cannot read at its field when the draft is saved (TS19).
// - The chips travel as the ledger writes them, `#trip ^inv-12`: Beancount's names hold no white space, so splitting
//   on it is exact. A chip is kept once (a transaction's tags and links are sets).

export const START_WITH = 'Start a tag with # or a link with ^.'
export const NAME_AFTER = 'Write a name after # or ^.'

const MAC_CARET = '\u02c6'

export type WordReading = { readonly chip: string } | { readonly refused: string }

/** One typed word as a chip (`#trip`, `^inv-12`), or why it is not one. */
export function readWord(word: string): WordReading {
  const head = word.slice(0, 1)
  const name = word.slice(1)
  if (head !== '#' && head !== '^' && head !== MAC_CARET) return { refused: START_WITH }
  if (name === '') return { refused: NAME_AFTER }
  return { chip: `${head === '#' ? '#' : '^'}${name}` }
}

/** The chips of a cell's text (`#work ^exp-118`). */
export function chipsOf(text: string): string[] {
  return text.split(/\s+/).filter((w) => w !== '')
}

/** The cell's text of `chips`. */
export function chipsText(chips: readonly string[]): string {
  return chips.join(' ')
}

/** `text`'s words added to `chips` in order, each once, up to the first word that is refused: that word and the words
 * after it are given back as `rest`, with the reason. */
export function addWords(
  chips: readonly string[],
  text: string,
): { chips: string[]; rest: string; refused: string | null } {
  const out = [...chips]
  const words = chipsOf(text)
  for (const [i, word] of words.entries()) {
    const read = readWord(word)
    if ('refused' in read) return { chips: out, rest: words.slice(i).join(' '), refused: read.refused }
    if (!out.includes(read.chip)) out.push(read.chip)
  }
  return { chips: out, rest: '', refused: null }
}
