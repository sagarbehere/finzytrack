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
