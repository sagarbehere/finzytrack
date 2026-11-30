// [CAP-WS-SWITCH] The quit's screen per answer of `GET /api/app/quiesce` (S0195; the owner's pick C2, 2026-11-30;
// failure-modes S7, engine-jobs §9.3). Quit anyway acts only on the confirmation the user read: its facts are the
// shown answer's, and an answer of FINISHING to the press means "the confirmation changed: confirm again", never done.
import { describe, expect, it } from 'vitest'

import { confirmedFacts, pressResult, quitPollMs, quitScreen } from '../../../../src/app/quit/view'
import { quitAnswers as Q } from '../../fixtures/switch'

describe('[CAP-WS-SWITCH] the quit screen', () => {
  it('shows nothing before any quit', () => {
    expect(quitScreen(undefined)).toEqual({ kind: 'none' })
    expect(quitScreen(Q.IDLE)).toEqual({ kind: 'none' })
  })

  it("finishing: the server's text, and its confirmation split into a title and a body", () => {
    expect(quitScreen(Q.FINISHING_SAVE)).toEqual({
      kind: 'finishing',
      heading: 'Finishing your last change…',
      confirmation: {
        title: 'Quit now?',
        body:
          'The change being saved may be undone the next time Finzytrack starts. 2 more changes waiting to be saved ' +
          'will not be saved. Open Finzytrack again before you use your ledger files in another program.',
      },
    })
    expect(quitScreen(Q.FINISHING_RECOVERY)).toMatchObject({ heading: 'Checking for unfinished saves…' })
  })

  it("done: the closing card in the server's words (msg:unavailable.closing), never a copy of them (INV-12, V4)", () => {
    expect(quitScreen(Q.DONE)).toEqual({ kind: 'closing', heading: 'Finzytrack is closing.' })
    expect(quitScreen({ ...Q.DONE, text: 'The server says so.' })).toEqual({
      kind: 'closing',
      heading: 'The server says so.',
    })
  })

  it("the press carries exactly the shown answer's facts", () => {
    expect(confirmedFacts(Q.FINISHING_SAVE)).toEqual({ saving: true, waiting: 2, recovering: false, making: 0 })
    expect(confirmedFacts(Q.FINISHING_WAITING)).toEqual({ saving: false, waiting: 2, recovering: false, making: 0 })
  })

  // Must not pass: a FINISHING answer to Quit anyway taken as done (the shell would stop a save past its commit point).
  it('an answer of FINISHING to the press is "confirm again"; DONE is done; IDLE is no quit', () => {
    expect(pressResult(Q.FINISHING_SAVE_CHANGED)).toBe('again')
    expect(pressResult(Q.DONE)).toBe('done')
    expect(pressResult(Q.IDLE)).toBe('idle')
  })

  it('asks again every 500 ms only while finishing', () => {
    expect(quitPollMs(Q.FINISHING_SAVE)).toBe(500)
    expect(quitPollMs(Q.DONE)).toBe(false)
    expect(quitPollMs(Q.IDLE)).toBe(false)
    expect(quitPollMs(undefined)).toBe(false)
  })
})
