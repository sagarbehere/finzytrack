// S0193 (BL-0346): the unit tests run in a temp folder of their own (tests/tempGuard.ts, vitest's global setup), and
// a run that leaves an entry there fails.
import { existsSync, mkdirSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { basename, dirname, join } from 'node:path'

import { afterEach, describe, expect, it } from 'vitest'

import setup from '../tempGuard'

const outer = process.env['TMPDIR']
afterEach(() => {
  process.env['TMPDIR'] = outer
})

describe('the temp folder guard', () => {
  it('runs this test in the run’s own temp folder', () => {
    expect(basename(tmpdir())).toMatch(/^ft-vitest-/)
  })

  it('fails a run that leaves an entry, and removes the folder', () => {
    const teardown = setup()
    const run = tmpdir()
    expect(dirname(run)).toBe(outer)
    mkdirSync(join(run, 'tmp-left'))
    writeFileSync(join(run, 'tmp-left', 'x.md'), 'x')
    expect(teardown).toThrow(/left entries in their temp folder \(BL-0346\): tmp-left/)
    expect(existsSync(run)).toBe(false)
    expect(process.env['TMPDIR']).toBe(outer)
  })

  it('passes a clean run and Node’s own compile cache, and removes the folder', () => {
    const teardown = setup()
    const run = tmpdir()
    mkdirSync(join(run, 'node-compile-cache'))
    expect(teardown).not.toThrow()
    expect(existsSync(run)).toBe(false)
  })
})
