// [CAP-MCP-KEYS] The "Connect an AI app" form's rules (S0323, BL-0518 K1a; `design/specs/verticals/S-K-ai-app-keys.md`
// §3: a name of 1 to 40 printable characters, the two levels the owner picked on 2026-12-13, 1 to 1000 changes per
// hour with 60 by default). They say what to fix before a request is sent; the server checks again. Each refusal sits
// beside the value that must pass.
import { describe, expect, it } from 'vitest'

import {
  INITIAL,
  keyProblems,
  keyRequest,
  LEVELS,
  nameProblem,
  PER_HOUR_DEFAULT,
  perHourProblem,
} from '../../../../src/app/settings/keys'

describe('[CAP-MCP-KEYS] the connect form', () => {
  it('starts read only, with 60 changes per hour', () => {
    expect(INITIAL).toEqual({ name: '', may: 'read', perHour: '60' })
    expect(PER_HOUR_DEFAULT).toBe(60)
    expect(LEVELS.map((l) => [l.may, l.label])).toEqual([
      ['read', 'Read only'],
      ['change', 'Read and change'],
    ])
  })

  it('takes a name of 1 to 40 characters, trimmed', () => {
    expect(nameProblem('T')).toBeNull()
    expect(nameProblem('x'.repeat(40))).toBeNull()
    expect(nameProblem('  Tallyfox  ')).toBeNull()
    expect(nameProblem('Tallyfox ✓ 2')).toBeNull()
    expect(nameProblem('😀'.repeat(40))).toBeNull() // 40 code points, as the server counts
  })

  // Must not pass: a name the server refuses
  it.each([
    ['', 'empty'],
    ['   ', 'only spaces'],
    ['x'.repeat(41), '41 characters'],
    ['Tally\tfox', 'a tab'],
    ['Tally\nfox', 'a line break'],
    ['Tally fox', 'a line separator'],
    ['Tally fox', 'a no-break space'],
    ['Tally​fox', 'a zero-width space'],
    ['Tally\ud800fox', 'a lone surrogate'],
  ])('refuses %j (%s)', (name) => {
    expect(nameProblem(name)).not.toBeNull()
  })

  it('takes 1 to 1000 changes per hour', () => {
    expect(perHourProblem('1')).toBeNull()
    expect(perHourProblem('1000')).toBeNull()
    expect(perHourProblem(' 60 ')).toBeNull()
  })

  // Must not pass: a limit the server refuses
  it.each(['', '0', '1001', '-5', '6.5', '1e2', 'sixty', '00000'])('refuses the limit %j', (value) => {
    expect(perHourProblem(value)).not.toBeNull()
  })

  it('sends the trimmed name, the level and the limit as a number', () => {
    const values = { name: ' Tallyfox ', may: 'change' as const, perHour: '25' }
    expect(keyProblems(values)).toEqual({ name: null, perHour: null })
    expect(keyRequest(values, 'rid-1')).toEqual({ request_id: 'rid-1', name: 'Tallyfox', may: 'change', per_hour: 25 })
  })
})
