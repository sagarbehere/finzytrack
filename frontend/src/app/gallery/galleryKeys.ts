// The design gallery's specimen keys (dev only, left out of the build; S0295): the table and cards pages' page keys
// and the proposal harness's ⌘S, declared like the product's (`components/app/keyActions.ts`) and checked with them
// for clashes, but kept out of the product's list so a later remapping screen never shows them.
import { collectActions } from '../../components/app/keyActions'
import type { KeyAction, KeyChord } from '../../components/app/keyGroups'

const alt = (key: string): KeyChord => ({ key, alt: true })
const page = (id: string, words: string, where: string, chord: KeyChord) =>
  ({ id, words, scope: 'page', where, chords: [chord] }) satisfies KeyAction

export const GALLERY_KEYS = {
  table: {
    details: page('gallery.table.details', 'Show details', 'gallery.table', alt('o')),
    activity: page('gallery.table.activity', 'Show in Activity', 'gallery.table', alt('h')),
    /** ⌥U: a dead key on a US Mac, matched by its place (S0237). */
    mark: page('gallery.table.mark', 'Mark this row', 'gallery.table', alt('u')),
    drop: page('gallery.table.drop', 'Drop this row', 'gallery.table', alt('x')),
    drop_later: page('gallery.table.drop_later', 'Drop this row in a moment', 'gallery.table', alt('l')),
    reread: page('gallery.table.reread', 'Read the same rows again', 'gallery.table', alt('g')),
  },
  cards: {
    looks_right: page('gallery.cards.looks_right', 'Looks right', 'gallery.cards', alt('r')),
  },
  proposal: {
    save: page('gallery.proposal.save', 'Save', 'gallery.proposal', { key: 's', mod: true }),
  },
} as const

export const GALLERY_KEY_ACTIONS: readonly KeyAction[] = collectActions(GALLERY_KEYS)
