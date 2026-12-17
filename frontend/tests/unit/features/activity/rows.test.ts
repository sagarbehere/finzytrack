// [CAP-ACT-PAGE] What a row of the Activity list says (S0252; S-U2 Part A "Words used on these screens", the table,
// "Outside-change rows"; boards 1, 3, 7). Must not pass: an agent's claimed name drawn without the agent mark; a "Breaks balance" marker on
// a change that was not saved; a count of lines that leaves out the server's `net_effect_more`.
import { describe, expect, it } from 'vitest'

import type { ChangeParty, ListedChange, OutsideChange } from '../../../../src/api/schemas'
import {
  markers,
  moreText,
  outsideDetails,
  outsideText,
  partyName,
  partyView,
  reviewMark,
  whoParts,
  whoText,
} from '../../../../src/features/activity/rows'

type T = ChangeParty['client']
const text = (s: string) => s as NonNullable<T>
const you: ChangeParty = { kind: 'window', client: null, conversation: null, key: null }
const agent = (name: string | null): ChangeParty => ({
  kind: 'agent',
  client: name === null ? null : text(name),
  conversation: null,
  key: 'AbCdEfGh-_1',
})
const assistant: ChangeParty = { kind: 'assistant', client: null, conversation: null, key: null }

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
  it('the window is You, the assistant AI Assistant, an agent its claimed name with the agent mark', () => {
    expect(partyView(you)).toEqual({ text: 'You', agent: null })
    expect(partyView(assistant)).toEqual({ text: 'AI Assistant', agent: null })
    expect(partyView(agent('Claude Desktop'))).toEqual({ text: 'Claude Desktop', agent: 'named' })
    expect(partyView(agent(null))).toEqual({ text: 'An agent', agent: 'nameless' })
    expect(partyView(agent(''))).toEqual({ text: 'An agent', agent: 'nameless' })
  })
  it('in plain text the mark is the words "(agent)" after the name; "An agent" already says it', () => {
    expect(partyName(you)).toBe('You')
    expect(partyName(assistant)).toBe('AI Assistant')
    expect(partyName(agent('Claude Desktop'))).toBe('Claude Desktop (agent)')
    expect(partyName(agent(null))).toBe('An agent')
  })
  it('"saved by" when another party saved it', () => {
    expect(whoText(change())).toBe('You')
    expect(whoText(change({ proposer: agent('Claude Desktop'), applier: agent('Claude Desktop') }))).toBe(
      'Claude Desktop (agent)',
    )
    expect(whoText(change({ proposer: agent('Claude Desktop'), applier: you }))).toBe(
      'Claude Desktop (agent), saved by You',
    )
    expect(whoText(change({ proposer: agent('A'), applier: agent('B') }))).toBe('A (agent), saved by B (agent)')
    expect(whoParts(change({ proposer: agent('Claude Desktop'), applier: you }))).toEqual({
      proposer: { text: 'Claude Desktop', agent: 'named' },
      applier: { text: 'You', agent: null },
    })
    expect(whoParts(change())).toEqual({ proposer: { text: 'You', agent: null }, applier: null })
  })
})

// BL-0444 (S0269; the owner's pick of 2026-12-07: "Agent icon on every agent (Recommended)"), replacing S0255's fold
// (BL-0441): every agent party carries the agent mark, after its name, and no fixed party ever does; a name is drawn as
// it was given. So a party drawn without the mark is the window or the assistant, whatever the name says, and the
// mark shows where a claimed name ends.
describe('[BL-0444] must not pass: a claimed name read as the window or the assistant', () => {
  const HOSTILE = [
    'You',
    'you',
    ' You ',
    'Y0u',
    'Y()u',
    'AI Assistant',
    'AI  Assistant',
    'AI Assis7ant',
    'AI Assistan+',
    'AI @ssistant',
    'AI A$$istant',
    '4I Assistant',
    'Claude Desktop, saved by You',
    'Claude Desktop, saved by AI Assistant',
    'Y\u043eu', // a Cyrillic o (the server takes ASCII only; the window does not rely on it)
    '\u202eYou',
  ]
  const parties = (c: ListedChange) => {
    const w = whoParts(c)
    return w.applier === null ? [w.proposer] : [w.proposer, w.applier]
  }
  it.each(HOSTILE)('%j alone, or with another agent, is marked as an agent in every part it fills', (name) => {
    for (const c of [
      change({ proposer: agent(name), applier: agent(name) }),
      change({ proposer: agent('Claude Desktop'), applier: agent(name) }),
      change({ proposer: agent(name), applier: agent('Claude Desktop') }),
    ])
      for (const p of parties(c)) expect(p.agent).toBe('named')
  })
  it('W2: an agent named "Claude Desktop, saved by You" differs from Claude Desktop saved by the window', () => {
    const spoof = change({
      proposer: agent('Claude Desktop, saved by You'),
      applier: agent('Claude Desktop, saved by You'),
    })
    const real = change({ proposer: agent('Claude Desktop'), applier: you })
    expect(whoText(spoof)).toBe('Claude Desktop, saved by You (agent)')
    expect(whoText(real)).toBe('Claude Desktop (agent), saved by You')
    expect(whoParts(spoof)).not.toEqual(whoParts(real))
  })
  it('a name that holds another agent’s name is drawn apart on screen only: its one icon ends it (S0255’s stated limit, S0269 verifier F2)', () => {
    const spoof = change({ proposer: agent('A, saved by B'), applier: agent('A, saved by B') })
    const real = change({ proposer: agent('A'), applier: agent('B') })
    expect(whoParts(spoof)).not.toEqual(whoParts(real))
    expect(whoText(spoof)).not.toBe(whoText(real))
    // stated limit (S-U2 spec): "(agent)" can be typed into a name, so in plain text, which is also what a screen
    // reader reads, such a name still reads as two agents
    const typed = change({ proposer: agent('A (agent), saved by B'), applier: agent('A (agent), saved by B') })
    expect(whoText(typed)).toBe(whoText(real))
    expect(whoParts(typed)).not.toEqual(whoParts(real))
  })
  it('characters a name cannot hold are not drawn as they are (a direction mark could turn the words around)', () => {
    expect(partyView(agent('\u202eYou')).text).toBe('\ufffdYou')
    expect(partyName(agent('Y\u043eu'))).toBe('Y\ufffdu (agent)')
  })
  it('a harmless name that holds a fixed party’s letters is drawn as given (BL-0444’s second half)', () => {
    for (const n of ['Toy Outlet', 'Money Out', 'Bayou Books', 'YouNeedABudget', 'Claude Desktop', 'Ledger Bot 2'])
      expect(partyView(agent(n))).toEqual({ text: n, agent: 'named' })
  })
  it('no screen draws the retired words "(an agent)"', () => {
    const sources = import.meta.glob('../../../../src/**/*.{ts,vue}', { query: '?raw', import: 'default', eager: true })
    const hits = Object.entries(sources).filter(([, s]) => s.includes('(an agent)'))
    expect(hits.map(([f]) => f)).toEqual([])
    expect(Object.keys(sources).length).toBeGreaterThan(100)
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

describe('S0280: whether a change is undone (the Status cell)', () => {
  it('"Undone" for an undone change, without "Breaks balance"; "Cannot tell whether undone" when it cannot be told', () => {
    expect(
      markers(change({ undone: true, undone_by: 'u1', undo_refused: 'undone', breaks_reconciled: 1 })).map(
        (m) => m.text,
      ),
    ).toEqual(['Undone'])
    expect(
      markers(change({ undone: null, undo_refused: 'cannot_tell', breaks_reconciled: 1 })).map((m) => m.text),
    ).toEqual(['Breaks balance', 'Cannot tell whether undone'])
    expect(markers(change()).map((m) => m.text)).toEqual([])
  })
})
