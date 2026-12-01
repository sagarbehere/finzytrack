// [CAP-WS-SWITCH] [CAP-WS-REGISTRY] The switcher's list per answer of `GET /api/workspaces` (S0196; the switch mock-up,
// board "1 · Before", frame "1 · The switcher"; owner, 2026-11-30: "The rest looks good"). Pure (INV-12): the rows,
// their order and their status words are the server's (workspaces-answers.json, the backend's own answers); the view
// adds only the tag ("Pinned" or "Recent"), a tone per status code, where focus starts, and what Enter does.
import { describe, expect, it } from 'vitest'

import { switcherPress, switcherView } from '../../../../src/app/shell/switcher'
import { workspacesAnswers as W } from '../../fixtures/workspaces'

/** S0203 round 1, V1: "Your ledger files are safe." comes before the next step exactly when the server said data_safe. */
const safeThen = (p: { data_safe: boolean; next_step: string }): string =>
  p.data_safe ? `Your ledger files are safe. ${p.next_step}` : p.next_step

function rows(view: ReturnType<typeof switcherView>) {
  if (view.kind !== 'rows') throw new Error(`not rows: ${view.kind}`)
  return view
}

describe('[CAP-WS-SWITCH] the switcher list', () => {
  it("shows the server's rows in its order, each with its tag, folder, status words and tone", () => {
    const v = rows(switcherView(W.FOUR, null, false))
    expect(v.rows).toEqual([
      {
        key: 'aaaaaaaaaaaaaaaa',
        name: 'Personal',
        tag: 'Pinned',
        path: '/books/Personal',
        status: 'Open now',
        tone: 'muted',
        open: true,
      },
      {
        key: 'bbbbbbbbbbbbbbbb',
        name: 'Business',
        tag: 'Recent',
        path: '/books/Business',
        status: 'Available',
        tone: 'info',
        open: false,
      },
      {
        key: 'cccccccccccccccc',
        name: 'Archive',
        tag: 'Recent',
        path: '/books/Archive',
        status: 'Unavailable',
        tone: 'muted',
        open: false,
      },
      {
        key: 'dddddddddddddddd',
        name: 'Family 2025',
        tag: 'Pinned',
        path: '/books/Family',
        status: 'Blocked',
        tone: 'error',
        open: false,
      },
    ])
  })

  it("starts focus on the open workspace's row, else on the first row", () => {
    expect(rows(switcherView(W.FOUR, null, false)).focus).toBe(0)
    const reordered = { ...W.FOUR, workspaces: [...W.FOUR.workspaces.slice(1), ...W.FOUR.workspaces.slice(0, 1)] }
    expect(rows(switcherView(reordered, null, false)).focus).toBe(3)
    expect(rows(switcherView(W.NONE_OPEN, null, false)).focus).toBe(0)
  })

  it("Enter on the open workspace's row closes the list and starts nothing; on any other row it opens that key", () => {
    const v = rows(switcherView(W.FOUR, null, false))
    const [open, available, unavailable, blocked] = v.rows
    if (!open || !available || !unavailable || !blocked) throw new Error('fixture')
    expect(switcherPress(open)).toEqual({ kind: 'close' })
    // The status never decides for the server: an unavailable or blocked row is pressed too, and the switch says why.
    expect(switcherPress(available)).toEqual({ kind: 'open', key: 'bbbbbbbbbbbbbbbb' })
    expect(switcherPress(unavailable)).toEqual({ kind: 'open', key: 'cccccccccccccccc' })
    expect(switcherPress(blocked)).toEqual({ kind: 'open', key: 'dddddddddddddddd' })
  })

  it("the app's problem shows its words and no row", () => {
    const problem = W.APP_PROBLEM.problem
    if (problem === null) throw new Error('fixture')
    expect(switcherView(W.APP_PROBLEM, null, false)).toEqual({
      kind: 'problem',
      heading: problem.message,
      cause: problem.cause,
      nextStep: safeThen(problem),
    })
  })

  it('an empty registry says so; a read under way says it is loading; a failed read shows its words and no row', () => {
    expect(switcherView(W.EMPTY, null, false)).toEqual({ kind: 'empty' })
    expect(switcherView(undefined, null, true)).toEqual({ kind: 'loading' })
    // Must not pass: rows from an earlier read shown while the list is read again (they may be stale).
    expect(switcherView(W.FOUR, null, true)).toEqual({ kind: 'loading' })
    const failed = { message: 'The request failed.', nextStep: 'Try again.', dataSafe: false }
    expect(switcherView(undefined, failed, false)).toEqual({
      kind: 'failed',
      message: 'The request failed.',
      nextStep: 'Try again.',
    })
    expect(switcherView(W.FOUR, failed, false)).toEqual({
      kind: 'failed',
      message: 'The request failed.',
      nextStep: 'Try again.',
    })
  })

  // Must not pass (EP-27; round 1, V2): a failed read that says what happened and not what to do.
  it("a failed read shows the error's next step, not only its message", () => {
    const v = switcherView(
      undefined,
      { message: 'Finzytrack hit an unexpected problem.', nextStep: 'Reload.', dataSafe: false },
      false,
    )
    expect(v).toMatchObject({ kind: 'failed', nextStep: 'Reload.' })
  })

  it('[S0203 V1] says "Your ledger files are safe." exactly when the server said data_safe', () => {
    const safe = switcherView(undefined, { message: 'm.', nextStep: 'Try again.', dataSafe: true }, false)
    expect(safe).toMatchObject({ nextStep: 'Your ledger files are safe. Try again.' })
  })
})
