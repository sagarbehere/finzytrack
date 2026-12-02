// [CAP-WS-SWITCH] What the shell shows for each answer of `GET /api/switch` (S0195; the owner's picks A1, B2, D1 on
// the switch mock-up, 2026-11-30). Pure: the screens decide nothing the server decides (INV-12); every text is the
// server's, from its own answers (switch-answers.json), except the approved frontend words ("Checking <workspace>…",
// "Checking for unfinished saves…", "Opening <workspace>…", "Stay in <workspace>", "Back to <workspace>", Retry, Keep).
import { describe, expect, it } from 'vitest'

import type { SwitchData } from '../../../../src/api/schemas'
import { bootProblemScreen, splitSentence, switchPollMs, switchShell } from '../../../../src/app/switch/view'
import { bootAnswers, readyAnswer } from '../../fixtures/boot'
import { switchAnswers as S } from '../../fixtures/switch'

function screen(data: SwitchData, acknowledged = false) {
  const shell = switchShell(data, acknowledged)
  if (shell.kind !== 'screen') throw new Error(`no screen: ${shell.kind}`)
  return shell
}

function problem(data: SwitchData, acknowledged = false) {
  const s = screen(data, acknowledged).screen
  if (s.kind !== 'problem') throw new Error(`not a problem screen: ${s.kind}`)
  return s.problem
}

describe('[CAP-WS-SWITCH] the switch screen per answer', () => {
  it('shows nothing of its own before any switch: the boot decides', () => {
    expect(switchShell(undefined, false)).toEqual({ kind: 'none' })
    expect(switchShell(S.IDLE, false)).toEqual({ kind: 'none' })
  })

  it('assessing: "Checking <target>…" with Stay in the open workspace, which the sidebar still names', () => {
    const s = screen(S.ASSESSING)
    expect(s.busy).toBe(true)
    expect(s.sidebar).toEqual({ name: 'Personal', path: '/books/Personal', key: 'aaaaaaaaaaaaaaaa' })
    expect(s.screen).toEqual({
      kind: 'progress',
      heading: 'Checking Business…',
      detail: null,
      stay: 'Stay in Personal',
      cancel: false,
    })
  })

  it("closing: the server's switching text, in its finishing form while a save finishes; Stay until the close", () => {
    expect(screen(S.CLOSING).screen).toMatchObject({
      heading: 'Just a moment… switching workspaces.',
      stay: 'Stay in Personal',
    })
    expect(screen(S.CLOSING_FINISHING).screen).toMatchObject({
      heading: 'Finishing your change before switching…',
      stay: 'Stay in Personal',
    })
  })

  it("recovering: the job's own text, Cancel only while the answer offers it, never Stay after the close", () => {
    const queued = screen(S.RECOVERING_QUEUED)
    expect(queued.screen).toEqual({
      kind: 'progress',
      heading: 'Checking for unfinished saves…',
      detail: 'Waiting for: Saving…',
      stay: null,
      cancel: true,
    })
    expect(queued.sidebar).toBeNull()
    expect(screen(S.RECOVERING_RUNNING).screen).toMatchObject({ detail: 'Still working…', stay: null, cancel: false })
  })

  it('opening: "Opening <target>…" with the open\'s phase and Cancel; the sidebar names no workspace', () => {
    const s = screen(S.OPENING)
    expect(s.screen).toEqual({
      kind: 'progress',
      heading: 'Opening Business…',
      detail: 'Reading your ledger…',
      stay: null,
      cancel: true,
    })
    expect(s.sidebar).toBeNull()
  })

  it('opened: the shell opens the target, with its registry key, no screen', () => {
    expect(switchShell(S.OPENED, false)).toEqual({
      kind: 'open',
      workspace: { name: 'Business', path: '/books/Business', key: 'bbbbbbbbbbbbbbbb' },
      stayed: false,
      drives: [],
    })
  })

  // S0212 (BL-0166): the open's drive notices go with the opened workspace, as the server sent them
  it('opened: carries the drive notices of the workspace it opened', () => {
    const told = [{ key: 'save.best_effort_share' as const, text: 'Your ledger is on a network drive. More.' }]
    const end = S.OPENED.end
    if (end?.workspace == null) throw new Error('no opened workspace in the fixture')
    const data: SwitchData = { ...S.OPENED, end: { ...end, workspace: { ...end.workspace, drive_notices: told } } }
    expect(switchShell(data, false)).toMatchObject({ kind: 'open', drives: told })
  })

  it('stayed: the shell comes back to the workspace that stayed open', () => {
    expect(switchShell(S.STAYED, false)).toEqual({
      kind: 'open',
      workspace: { name: 'Personal', path: '/books/Personal', key: 'aaaaaaaaaaaaaaaa' },
      stayed: true,
      drives: null,
    })
  })

  it("cancelled: the server's message, Retry (focused) and Back to the previous workspace", () => {
    const s = screen(S.CANCELLED)
    expect(s.busy).toBe(false)
    expect(s.sidebar).toBeNull()
    expect(problem(S.CANCELLED)).toMatchObject({
      heading: 'Switch cancelled.',
      cause: null,
      nextStep: null,
      choices: [
        { action: 'retry', label: 'Retry' },
        { action: 'back', label: 'Back to Personal' },
      ],
      target: 'bbbbbbbbbbbbbbbb',
      back: 'aaaaaaaaaaaaaaaa',
      files: null,
      keep: null,
      focus: 'retry',
    })
  })

  it("not opened: the problem in the server's words; no Back when no workspace was open before", () => {
    const p = problem(S.NOT_OPENED)
    const words = S.NOT_OPENED.end?.workspace?.problem
    expect(words).toBeTruthy()
    expect(p).toMatchObject({
      heading: words?.message,
      cause: words?.cause,
      nextStep: words?.next_step,
      focus: 'retry',
    })
    expect(p.choices.map((c) => c.action)).toEqual(['retry', 'back'])
    const none = problem(S.NOT_OPENED_FROM_NONE)
    // S0196 (BL-0333): nothing is open to go back to, so the boot's way out is offered instead of Back
    expect(none.choices).toEqual([
      { action: 'retry', label: 'Retry' },
      { action: 'another', label: 'Open another workspace' },
    ])
    expect(none.back).toBeNull()
  })

  it('needs the user while the current workspace is open: Retry and Stay; Esc stays; Stay acknowledged opens it again', () => {
    const s = screen(S.NEEDS_USER)
    expect(s.sidebar?.name).toBe('Personal')
    const p = problem(S.NEEDS_USER)
    expect(p.choices).toEqual([
      { action: 'retry', label: 'Retry' },
      { action: 'stay', label: 'Stay in Personal' },
    ])
    expect(p.focus).toBe('heading')
    expect(s.screen).toMatchObject({ escStays: true })
    expect(switchShell(S.NEEDS_USER, true)).toEqual({
      kind: 'open',
      workspace: { name: 'Personal', path: '/books/Personal', key: 'aaaaaaaaaaaaaaaa' },
      stayed: true,
      drives: null,
    })
  })

  it('blocked (B2): the files as a list, then Retry, Keep and Back; no Show or Delete while no route shows a file', () => {
    const p = problem(S.BLOCKED)
    expect(p.files).toEqual([
      { name: '2026.bean', detail: 'In /books/Business · a file · 48,213 bytes' },
      { name: '2026.bean.kept-s1-j7', detail: "Kept copy, the other program's version · a file · 48,190 bytes" },
    ])
    expect(p.choices).toEqual([
      { action: 'retry', label: 'Retry' },
      { action: 'keep', label: 'Keep the files as they are now' },
      { action: 'back', label: 'Back to Personal' },
    ])
    expect(p.keep).toEqual({
      confirm: '<confirm id>',
      title: 'Keep the files as they are now?',
      body: expect.stringMatching(/^Finzytrack will stop trying to undo the unfinished save in Business/) as unknown,
    })
    expect(p.focus).toBe('heading')
    expect(p.acted).toBeNull()
  })

  it("blocked after a press: the action's outcome as a strip, in the server's words", () => {
    const refused = problem(S.BLOCKED_REFUSED)
    const acted = S.BLOCKED_REFUSED.end?.acted
    expect(refused.acted).toEqual({ tone: 'error', title: acted?.text, body: acted?.cause })
    expect(problem(S.BLOCKED_UNKNOWN).acted).toMatchObject({ tone: 'warning', body: null })
  })

  it('blocked while the current workspace is open: Stay, not Back', () => {
    expect(problem(S.BLOCKED_AT_NEEDS_USER).choices.map((c) => c.action)).toEqual(['retry', 'keep', 'stay'])
  })

  it("broken: the server's words, its first sentence the heading; no action, no workspace named", () => {
    const s = screen(S.BROKEN)
    expect(s.busy).toBe(false)
    expect(s.sidebar).toBeNull()
    expect(s.screen).toEqual({
      kind: 'broken',
      heading: 'Something went wrong inside Finzytrack.',
      lead: 'The switch did not finish. Quit Finzytrack and open it again.',
    })
  })

  // Must not pass: a choice the answer does not offer.
  it('never offers Back without the action, Keep without an offer, or anything on a broken switch', () => {
    const end = S.CANCELLED.end
    if (end === null) throw new Error('fixture')
    const noBack = { ...S.CANCELLED, end: { ...end, actions: ['retry' as const] } }
    expect(problem(noBack).choices.map((c) => c.action)).toEqual(['retry'])
    const blockedEnd = S.BLOCKED.end
    const blockedProblem = blockedEnd?.workspace?.problem
    if (blockedEnd === null || !blockedEnd.workspace || blockedProblem?.code !== 'RECOVERY_BLOCKED')
      throw new Error('fx')
    const noOffer = {
      ...S.BLOCKED,
      end: { ...blockedEnd, workspace: { ...blockedEnd.workspace, problem: { ...blockedProblem, offers: [] } } },
    }
    expect(problem(noOffer).choices.map((c) => c.action)).toEqual(['retry', 'back'])
    expect(problem(noOffer).keep).toBeNull()
  })

  it("never offers Keep when the screen's actions leave it out, even with an offer; never Stay once the answer says no", () => {
    const blockedEnd = S.BLOCKED.end
    const blockedProblem = blockedEnd?.workspace?.problem
    if (blockedEnd === null || !blockedEnd.workspace || blockedProblem?.code !== 'RECOVERY_BLOCKED')
      throw new Error('fx')
    const noKeepAction = {
      ...S.BLOCKED,
      end: {
        ...blockedEnd,
        workspace: {
          ...blockedEnd.workspace,
          problem: { ...blockedProblem, actions: blockedProblem.actions.filter((a) => a !== 'keep') },
        },
      },
    }
    expect(problem(noKeepAction).keep).toBeNull()
    expect(problem(noKeepAction).choices.map((c) => c.action)).toEqual(['retry', 'back'])
    expect(screen({ ...S.CLOSING, stay: false }).screen).toMatchObject({ stay: null })
  })

  it('asks again every 500 ms only while a switch is under way', () => {
    for (const k of ['ASSESSING', 'CLOSING', 'RECOVERING_QUEUED', 'OPENING'] as const)
      expect(switchPollMs(S[k])).toBe(500)
    for (const k of ['IDLE', 'OPENED', 'CANCELLED', 'BLOCKED', 'BROKEN'] as const)
      expect(switchPollMs(S[k])).toBe(false)
    expect(switchPollMs(undefined)).toBe(false)
  })
})

describe("[CAP-DATA-BOOT] the boot screen's ways out (S0195; BL-0333)", () => {
  it('a retryable problem of a registered workspace offers Retry, naming its key', () => {
    const p = bootProblemScreen(bootAnswers.LEDGER_UNAVAILABLE)
    expect(p?.choices).toEqual([
      { action: 'retry', label: 'Retry' },
      { action: 'another', label: 'Open another workspace' },
    ])
    expect(p?.target).toBe('aaaaaaaaaaaaaaaa')
  })

  it('the blocked boot screen offers Retry and Keep, never Back or Stay (nothing is open)', () => {
    const p = bootProblemScreen(bootAnswers.RECOVERY_BLOCKED)
    expect(p?.choices.map((c) => c.action)).toEqual(['retry', 'keep', 'another'])
    expect(p?.files).toEqual([]) // the blocked layout; this answer's try saw no file (no inspection)
  })

  it("no Retry or Keep without a key, for the app's own problem, the engine's, or a problem that is not retryable", () => {
    const blocked = bootAnswers.RECOVERY_BLOCKED
    if (!blocked.workspace) throw new Error('fixture')
    const keyless = bootProblemScreen({ ...blocked, workspace: { ...blocked.workspace, key: null } })
    expect(keyless?.choices.map((c) => c.action)).toEqual(['another']) // S0196: it names no key
    expect(bootProblemScreen(bootAnswers.APP_CONFIG_INVALID)?.choices).toEqual([])
    expect(bootProblemScreen(bootAnswers.ENGINE_UNAVAILABLE)?.choices).toEqual([])
    expect(bootProblemScreen(bootAnswers.NEWER_WORKSPACE)?.choices.map((c) => c.action)).toEqual(['another'])
    expect(bootProblemScreen(readyAnswer)).toBeNull()
    // The boot's engine problem is what shows, even when the workspace has a key: no Retry from it.
    const withKey = bootAnswers.ENGINE_UNAVAILABLE
    const ws = withKey.workspace ?? {
      name: 'Personal',
      path: '/books/Personal',
      phase: 'LEDGER_UNAVAILABLE',
      problem: null,
      drive_notices: [],
    }
    expect(bootProblemScreen({ ...withKey, workspace: { ...ws, key: 'aaaaaaaaaaaaaaaa' } })?.choices).toEqual([])
  })
})

describe('[CAP-DATA-BOOT] Open another workspace (S0196; BL-0333; the boards BootInShell and the switch mock-up)', () => {
  const another = { action: 'another', label: 'Open another workspace' }

  it("is the last choice on every boot problem of the workspace's own, with or without its key", () => {
    const own = Object.entries(bootAnswers).filter(
      ([, a]) => a.app.problem === null && a.engine === null && a.workspace?.problem != null,
    )
    expect(own.map(([name]) => name).sort()).toEqual(
      [
        'LEDGER_CHANGING',
        'LEDGER_UNAVAILABLE',
        'NEWER_WORKSPACE',
        'NOT_OPENED',
        'RECOVERY_BLOCKED',
        'WS_CONFIG_INVALID',
      ].sort(),
    )
    for (const [, answer] of own) expect(bootProblemScreen(answer)?.choices.at(-1)).toEqual(another)
  })

  it("is never offered for the app's own problem (no workspace may open) nor the boot's engine problem", () => {
    for (const name of [
      'APP_CONFIG_INVALID',
      'NEWER_APP_STATE',
      'APP_CONFIG_UNREADABLE',
      'ENGINE_UNAVAILABLE',
    ] as const)
      expect(bootProblemScreen(bootAnswers[name])?.choices).not.toContainEqual(another)
  })

  it('on a switch end only when nothing was open before it: never beside Back or Stay', () => {
    for (const [name, answer] of Object.entries(S)) {
      const shell = switchShell(answer, false)
      if (shell.kind !== 'screen' || shell.screen.kind !== 'problem') continue
      const choices = shell.screen.problem.choices
      const offered = choices.some((c) => c.action === 'another')
      expect(offered, name).toBe(answer.previous === null)
      if (offered)
        expect(
          choices.some((c) => c.action === 'back' || c.action === 'stay'),
          name,
        ).toBe(false)
    }
    expect(problem(S.NOT_OPENED_FROM_NONE).choices.at(-1)).toEqual(another)
  })
})

describe('splitSentence', () => {
  it("splits a server text after its first sentence (a confirmation's title, the rest its body)", () => {
    expect(splitSentence('Quit now? Two more. Last.')).toEqual({ title: 'Quit now?', body: 'Two more. Last.' })
    expect(splitSentence('One sentence only.')).toEqual({ title: 'One sentence only.', body: '' })
    expect(splitSentence('Open /a/b.bean? Then.')).toEqual({ title: 'Open /a/b.bean?', body: 'Then.' })
  })
})

describe('[CAP-WS-SWITCH] a choice that would name no workspace is not shown (verifier round 1)', () => {
  // The contract gives every switch workspace a key; the screen still never shows a press that would name nothing
  // (Retry and Keep name the target, Back the previous workspace; the shell does nothing for a missing key).
  const keyless = (w: SwitchData['target']) => (w === null ? null : { ...w, key: null })
  // (a computed key: TypeScript widens the spread, so the contract's `key: string` does not refuse the null here)
  const withNoKey = (data: SwitchData, which: 'target' | 'previous'): SwitchData => ({
    ...data,
    [which]: keyless(data[which]),
  })

  it("no Retry or Keep without the target's key", () => {
    const choices = problem(withNoKey(S.BLOCKED, 'target')).choices.map((c) => c.action)
    expect(choices).toEqual(['back'])
    expect(problem(withNoKey(S.NEEDS_USER, 'target')).choices.map((c) => c.action)).toEqual(['stay'])
  })

  it("no Back without the previous workspace's key; Stay needs none", () => {
    expect(problem(withNoKey(S.CANCELLED, 'previous')).choices.map((c) => c.action)).toEqual(['retry'])
    expect(problem(withNoKey(S.NEEDS_USER, 'previous')).choices.map((c) => c.action)).toEqual(['retry', 'stay'])
  })
})
