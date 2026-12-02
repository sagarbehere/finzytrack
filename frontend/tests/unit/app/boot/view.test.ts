// The boot screens read `GET /api/boot` and decide nothing the server decides (S0175; INV-12; S0173's states and
// texts). `bootView` turns one answer into what the shell shows: the shell itself once the workspace may open, a
// status while the boot checks for unfinished saves, and otherwise the server's own words (message, cause, next step),
// never a text of ours in their place. `bootPollMs` polls only while the boot is still recovering.
import { describe, expect, it } from 'vitest'

import type { BootData } from '../../../../src/api/schemas'
import { bootNotices, bootPollMs, bootView, BOOT_POLL_MS } from '../../../../src/app/boot/view'
import {
  bootAnswers,
  engineProblem,
  openingAnswer,
  readyAfterUndoAnswer,
  readyAnswer,
  recoveringAnswer,
} from '../../fixtures/boot'

describe('bootView', () => {
  it('shows the shell when the workspace may open', () => {
    expect(bootView(readyAnswer)).toEqual({
      kind: 'ready',
      workspace: { name: 'Personal', path: '/books/Personal' },
      drives: [],
    })
  })

  // S0212 (BL-0166): the open's drive notices go with the ready view, as the server sent them
  it('carries the drive notices of the workspace it opened', () => {
    const told = [{ key: 'save.best_effort_drive' as const, text: 'This drive can not. Keep it on your disk.' }]
    const answer: BootData = {
      ...readyAnswer,
      workspace: readyAnswer.workspace === null ? null : { ...readyAnswer.workspace, drive_notices: told },
    }
    expect(bootView(answer)).toMatchObject({ kind: 'ready', drives: told })
  })

  it('shows the recovering status while the boot checks for unfinished saves (no workspace is named yet)', () => {
    expect(bootView(recoveringAnswer)).toEqual({ kind: 'recovering' })
  })

  // S0184 (BL-0154): the boot opens its workspace
  it('shows that the workspace is opening while the open runs, naming it', () => {
    expect(bootView(openingAnswer)).toEqual({
      kind: 'opening',
      workspace: { name: 'Personal', path: '/books/Personal' },
    })
  })

  it.each(['NOT_OPENED', 'LEDGER_CHANGING'] as const)(
    "shows an open that did not open (%s) in the server's own words",
    (state) => {
      const answer = bootAnswers[state]
      const problem = answer.workspace?.problem
      if (!problem) throw new Error('fixture without a problem')
      expect(answer.workspace?.phase).toBe('NOT_OPENED')
      expect(bootView(answer)).toEqual({
        kind: 'problem',
        code: problem.code,
        message: problem.message,
        cause: problem.cause,
        nextStep: problem.next_step,
        workspace: { name: 'Personal', path: '/books/Personal' },
      })
    },
  )

  it('shows the welcome state when the app was started without a workspace', () => {
    expect(bootView(bootAnswers.NO_WORKSPACE)).toEqual({ kind: 'welcome' })
  })

  it.each(['LEDGER_UNAVAILABLE', 'WS_CONFIG_INVALID', 'NEWER_WORKSPACE', 'RECOVERY_BLOCKED'] as const)(
    "shows %s in the server's own words, with the workspace it names",
    (code) => {
      const answer = bootAnswers[code]
      const problem = answer.workspace?.problem
      if (!problem) throw new Error('fixture without a problem')
      expect(bootView(answer)).toEqual({
        kind: 'problem',
        code,
        message: problem.message,
        cause: problem.cause,
        nextStep: problem.next_step,
        workspace: { name: 'Personal', path: '/books/Personal' },
      })
    },
  )

  it('shows the engine problem before the workspace problem it caused', () => {
    const view = bootView(bootAnswers.ENGINE_UNAVAILABLE)
    expect(view).toEqual({
      kind: 'problem',
      code: 'ENGINE_UNAVAILABLE',
      message: engineProblem.message,
      cause: engineProblem.cause,
      nextStep: engineProblem.next_step,
      workspace: { name: 'Personal', path: '/books/Personal' },
    })
  })

  // S0183 (BL-0341): a refused workspace registry is the app's own phase; no workspace was assessed.
  it.each(['APP_CONFIG_INVALID', 'NEWER_APP_STATE', 'APP_CONFIG_UNREADABLE'] as const)(
    "shows the app's %s in the server's own words, with no workspace named",
    (code) => {
      const answer = bootAnswers[code]
      const problem = answer.app.problem
      if (!problem) throw new Error('fixture without an app problem')
      expect(answer.workspace).toBeNull()
      expect(bootView(answer)).toEqual({
        kind: 'problem',
        code,
        message: problem.message,
        cause: problem.cause,
        nextStep: problem.next_step,
        workspace: null,
      })
    },
  )

  it("shows the app's problem before the boot's engine problem", () => {
    const answer: BootData = { ...bootAnswers.APP_CONFIG_INVALID, engine: engineProblem }
    expect(bootView(answer)).toMatchObject({ kind: 'problem', code: 'APP_CONFIG_INVALID' })
  })

  it('shows the engine problem with no workspace named when the app had none to open', () => {
    const answer: BootData = { ...bootAnswers.NO_WORKSPACE, engine: engineProblem }
    expect(bootView(answer)).toMatchObject({ kind: 'problem', code: 'ENGINE_UNAVAILABLE', workspace: null })
  })

  it('never shows the shell for a workspace that is not READY, whatever the app phase says', () => {
    expect(bootView(openingAnswer).kind).not.toBe('ready')
    for (const answer of Object.values(bootAnswers)) {
      if (answer.workspace?.phase === 'READY' && answer.engine === null) continue
      expect(bootView(answer).kind, JSON.stringify(answer)).not.toBe('ready')
    }
    const readyButEngine: BootData = { ...readyAnswer, engine: engineProblem }
    expect(bootView(readyButEngine).kind).toBe('problem')
    // A phase that is not READY opens nothing even if an answer came without its problem (fail closed).
    const notReadyNoProblem: BootData = {
      ...readyAnswer,
      workspace: {
        name: 'Personal',
        path: '/books/Personal',
        key: null,
        phase: 'LEDGER_UNAVAILABLE',
        problem: null,
        drive_notices: [],
      },
    }
    expect(bootView(notReadyNoProblem).kind).not.toBe('ready')
    // An app phase other than APP_READY opens nothing, even beside a READY workspace and without its problem (S0183).
    for (const phase of ['APP_CONFIG_INVALID', 'NEWER_APP_STATE', 'APP_CONFIG_UNREADABLE', 'NO_WORKSPACE'] as const) {
      const refused: BootData = { ...readyAnswer, app: { ...readyAnswer.app, phase, problem: null } }
      expect(bootView(refused).kind, phase).not.toBe('ready')
    }
  })
})

describe('bootPollMs', () => {
  it('polls while the boot is recovering or opening, and stops once it has ended', () => {
    expect(bootPollMs(recoveringAnswer)).toBe(BOOT_POLL_MS)
    expect(bootPollMs(openingAnswer)).toBe(BOOT_POLL_MS)
    expect(bootPollMs(undefined)).toBe(false)
    for (const answer of [readyAnswer, readyAfterUndoAnswer, ...Object.values(bootAnswers)])
      expect(bootPollMs(answer)).toBe(false)
  })
})

describe('bootNotices', () => {
  it("gives the server's notices in its own words, and none when it sent none", () => {
    expect(bootNotices(readyAfterUndoAnswer)).toEqual(['Finzytrack undid an interrupted save in Personal.'])
    expect(bootNotices(openingAnswer)).toEqual(['Finzytrack undid an interrupted save in Personal.'])
    expect(bootNotices(readyAnswer)).toEqual([])
    expect(bootNotices(recoveringAnswer)).toEqual([])
    expect(bootNotices(undefined)).toEqual([])
  })
})
