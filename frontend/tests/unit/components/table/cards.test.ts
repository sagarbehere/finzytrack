// [L9-15] [EP-31] The DataTable's card layout options, pure (S0249; S-U2 D7, board 3, B.4): a card line names the
// page's columns; an unknown one (a typo would drop content silently) and cards on a cell-mode table (the card layout
// is a row-mode table's) are refused.
import { describe, expect, it } from 'vitest'

import { cardProblems } from '../../../../src/components/app/table/cards'

const COLUMNS = [{ id: 'when' }, { id: 'who' }, { id: 'what' }, { id: 'net' }]
const CARDS = { below: 640, lines: [{ columns: ['when', 'who'], meta: true }, { columns: ['what', 'net'] }] }

describe('cardProblems', () => {
  it('a layout over the page’s columns in row mode, or no layout, has no problem', () => {
    expect(cardProblems(CARDS, COLUMNS, 'row')).toEqual([])
    expect(cardProblems(null, COLUMNS, 'cell')).toEqual([])
  })

  it('must not pass: a card line naming a column the table does not have', () => {
    const cards = { below: 640, lines: [{ columns: ['when', 'whom'] }] }
    expect(cardProblems(cards, COLUMNS, 'row')).toEqual([
      'a card line names the column "whom", which the table does not have',
    ])
  })

  it('must not pass: cards on a cell-mode table', () => {
    expect(cardProblems(CARDS, COLUMNS, 'cell')).toEqual(['the card layout is for row mode only'])
  })

  it('must not pass: a layout with no line, or a width that is not a positive number', () => {
    expect(cardProblems({ below: 640, lines: [] }, COLUMNS, 'row')).toEqual(['a card needs at least one line'])
    expect(cardProblems({ below: 0, lines: CARDS.lines }, COLUMNS, 'row')).toEqual([
      'the card width must be a positive number of pixels',
    ])
  })
})
