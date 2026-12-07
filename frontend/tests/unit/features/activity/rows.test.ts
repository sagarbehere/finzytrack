// [CAP-ACT-PAGE] What a row of the Activity list says (S0252; S-U2 Part A "Words used on these screens", the table,
// "Outside-change rows"; boards 1, 3, 7). Must not pass: "You" from an agent's claimed name; a "Breaks balance" marker on
// a change that was not saved; a count of lines that leaves out the server's `net_effect_more`.
import { describe, expect, it } from 'vitest'

import type { ChangeParty, ListedChange, OutsideChange } from '../../../../src/api/schemas'
import {
  markers,
  moreText,
  outsideDetails,
  outsideText,
  partyName,
  reviewMark,
  whoText,
} from '../../../../src/features/activity/rows'

type T = ChangeParty['client']
const text = (s: string) => s as NonNullable<T>
const you: ChangeParty = { kind: 'window', client: null, conversation: null }
const agent = (name: string | null): ChangeParty => ({
  kind: 'agent',
  client: name === null ? null : text(name),
  conversation: null,
})
const assistant: ChangeParty = { kind: 'assistant', client: null, conversation: null }

function change(over: Partial<ListedChange> = {}): ListedChange {
  return {
    change_id: 'c1',
    status: 'applied',
    code: null,
    proposer: you,
    applier: you,
    reason: null,
    summary: text('Add 1 transaction dated 2026-12-02 with 2 postings.'),
    net_effect: [],
    net_effect_more: 0,
    breaks_reconciled: 0,
    entries: 1,
    reviewed: true,
    undone: false,
    undone_by: null,
    undo_refused: null,
    ...over,
  }
}

describe('who made a change', () => {
  it('the window is You, the assistant AI Assistant, an agent its claimed name', () => {
    expect(partyName(you)).toBe('You')
    expect(partyName(assistant)).toBe('AI Assistant')
    expect(partyName(agent('Claude Desktop'))).toBe('Claude Desktop')
    expect(partyName(agent(null))).toBe('An agent')
  })
  it('must not pass: an agent that calls itself You shown as You', () => {
    expect(partyName(agent('You'))).toBe('You (an agent)')
    expect(partyName(agent('AI Assistant'))).toBe('AI Assistant (an agent)')
  })
  it('"saved by" when another party saved it', () => {
    expect(whoText(change())).toBe('You')
    expect(whoText(change({ proposer: agent('Claude Desktop'), applier: agent('Claude Desktop') }))).toBe(
      'Claude Desktop',
    )
    expect(whoText(change({ proposer: agent('Claude Desktop'), applier: you }))).toBe('Claude Desktop, saved by You')
    expect(whoText(change({ proposer: agent('A'), applier: agent('B') }))).toBe('A, saved by B')
  })
})

// BL-0441 (S0255; the S0252 verifier's F3, repros W1, W2): a claimed name is free printable ASCII up to 100 characters
// (`claimed_client`), drawn where the browser folds white space. "You" comes only from the window and "AI Assistant"
// only from the built-in assistant (S-U2 Part A "Words used on these screens"): a claimed name that holds either, as the
// eye or a screen reader may read it, is followed by "(an agent)".
describe('[BL-0441] must not pass: a claimed name read as the window or the assistant', () => {
  // what the eye reads: HTML folds each run of white space in a text node into one space (white-space: normal)
  const shown = (s: string) => s.replace(/\s+/g, ' ').trim()
  const HOSTILE = [
    'You',
    'you',
    ' You ',
    'Y o u',
    'Y0u',
    'YOU.',
    'AI Assistant',
    'AI  Assistant',
    'ai assistant',
    'Al Assistant',
    'A1 Assistant',
    'AI\tAssistant',
    'AI-Assistant',
    'Claude Desktop, saved by You',
    'Claude Desktop, saved by AI Assistant',
    'Claude Desktop, saved by Y0u',
    'Claude Desktop saved by you',
    'Y\u043eu', // a Cyrillic o (the server takes ASCII only; the window does not rely on it)
    '\u202eYou',
  ]
  it('W1: an agent named "AI  Assistant" does not read as the built-in assistant', () => {
    expect(shown(partyName(agent('AI  Assistant')))).toBe('AI Assistant (an agent)')
  })
  it('W2: an agent named "Claude Desktop, saved by You" does not read as saved by the window', () => {
    const c = change({
      proposer: agent('Claude Desktop, saved by You'),
      applier: agent('Claude Desktop, saved by You'),
    })
    expect(whoText(c)).toBe('Claude Desktop, saved by You (an agent)')
    expect(whoText(c)).not.toBe(whoText(change({ proposer: agent('Claude Desktop'), applier: you })))
  })
  it.each(HOSTILE)('%j alone, or saving for another agent, never reads as You or AI Assistant', (name) => {
    for (const c of [
      change({ proposer: agent(name), applier: agent(name) }),
      change({ proposer: agent('Claude Desktop'), applier: agent(name) }),
      change({ proposer: agent(name), applier: agent('Claude Desktop') }),
    ]) {
      const t = shown(whoText(c))
      expect(t).not.toMatch(/^(You|AI Assistant)$/i)
      expect(t).not.toMatch(/saved by (You|AI Assistant)$/i)
      expect(t).toMatch(/\(an agent\)/)
    }
  })
  it('characters a name cannot hold are not drawn as they are (a direction mark could turn the words around)', () => {
    expect(partyName(agent('\u202eYou'))).not.toContain('\u202e')
    expect(partyName(agent('Y\u043eu'))).toBe('Y\ufffdu (an agent)')
  })
  // @regression-guard (S0255): the control beside the hostile names (the rows "You" and "AI Assistant" of the table
  // above held on the base too)
  it('control: an ordinary name is drawn as it was given, with nothing added', () => {
    for (const n of ['Claude Desktop', 'Budget Helper', 'Ledger Bot 2']) expect(partyName(agent(n))).toBe(n)
  })
})

describe('the status markers, problems first', () => {
  it('nothing for a saved change', () => {
    expect(markers(change())).toEqual([])
    expect(markers(change({ breaks_reconciled: null }))).toEqual([])
  })
  it('a broken reconciled balance first, then the status', () => {
    expect(markers(change({ breaks_reconciled: 2 })).map((m) => m.text)).toEqual(['Breaks balance'])
    expect(markers(change({ status: 'unknown', breaks_reconciled: 1 })).map((m) => m.text)).toEqual([
      'Breaks balance',
      'Cannot tell',
    ])
    expect(markers(change({ status: 'pending' })).map((m) => m.text)).toEqual(['Saving…'])
    expect(markers(change({ status: 'queued' })).map((m) => m.text)).toEqual(['Saving…'])
  })
  it('must not pass: a change that was not saved shown as breaking a balance', () => {
    expect(markers(change({ status: 'not_applied', breaks_reconciled: 1 })).map((m) => m.text)).toEqual(['Not saved'])
  })
  it('the broken balance is red and spoken in full', () => {
    const [m] = markers(change({ breaks_reconciled: 1 }))
    expect(m).toMatchObject({ danger: true, spoken: 'Breaks a reconciled balance' })
  })
})

describe('the review mark', () => {
  it('Not reviewed, unreadable, or nothing', () => {
    expect(reviewMark(change({ reviewed: false }))).toEqual({ text: 'Not reviewed', help: null })
    expect(reviewMark(change({ reviewed: null }))).toEqual({
      text: 'Review mark unreadable',
      help: 'Finzytrack cannot read this change’s review mark.',
    })
    expect(reviewMark(change({ reviewed: true }))).toBeNull()
  })
})

describe('"+N more": the lines answered and not drawn, plus those the server did not answer', () => {
  const line = { account: text('A'), commodity: text('EUR'), delta: '1.00', account_kind: null }
  it('counts the server’s lines', () => {
    const three = change({ net_effect: [line, line, line] as ListedChange['net_effect'] })
    expect(moreText(three, 2)).toBe('+1 more')
    expect(moreText(three, 1)).toBe('+2 more')
    expect(moreText(three, 3)).toBeNull()
  })
  it('must not pass: leaving out the lines the server did not answer', () => {
    const c = change({ net_effect: [line, line] as ListedChange['net_effect'], net_effect_more: 1203 })
    expect(moreText(c, 2)).toBe('+1,203 more')
    expect(moreText(c, 1)).toBe('+1,204 more')
  })
})

describe('an outside row (board 1, 7)', () => {
  const found = new Map([
    ['c-old', { when: '2026-12-01 18:20', summary: 'Add 1 transaction dated 2026-12-01 with 2 postings.' }],
    ['c-new', { when: '2026-12-02 11:05', summary: 'Edit 1 transaction dated 2026-11-29.' }],
  ])
  const find = (id: string) => found.get(id) ?? null
  const one: OutsideChange = {
    files: [{ path: text('main.beancount'), last_change: 'c-old' }],
    next_change: 'c-new',
  }
  it('names the file and the change after which it was changed', () => {
    expect(outsideText(one, find)).toBe(
      'main.beancount was changed outside Finzytrack after the change of 2026-12-01 18:20.',
    )
  })
  it('without the change when it is not loaded, or the files follow different changes', () => {
    expect(outsideText(one, () => null)).toBe('main.beancount was changed outside Finzytrack.')
    const two: OutsideChange = {
      files: [
        { path: text('main.beancount'), last_change: 'c-old' },
        { path: text('food.beancount'), last_change: 'c-x' },
      ],
      next_change: 'c-new',
    }
    expect(outsideText(two, find)).toBe('main.beancount, food.beancount were changed outside Finzytrack.')
    expect(outsideDetails(two, find)).toEqual([
      'Files changed outside: main.beancount, food.beancount',
      'Last Finzytrack change before it (main.beancount): 2026-12-01 18:20, Add 1 transaction dated 2026-12-01 with 2 postings.',
      'Last Finzytrack change before it (food.beancount): a change not loaded here',
      'Next Finzytrack change: 2026-12-02 11:05',
      'Outside changes show only with no filter but the period. An edit made after the last change shows once the next change exists.',
    ])
  })
  it('the details: files, the change before, the change after, the stated limits', () => {
    expect(outsideDetails(one, find).slice(0, 3)).toEqual([
      'Files changed outside: main.beancount',
      'Last Finzytrack change before it: 2026-12-01 18:20, Add 1 transaction dated 2026-12-01 with 2 postings.',
      'Next Finzytrack change: 2026-12-02 11:05',
    ])
  })
})
