// S0193 (BL-0346): the unit tests run in a temp folder of their own, and a run that leaves anything in it fails.
// Vitest's global setup runs in the main process before any test worker starts, so every worker (and every process
// a test starts) inherits TMPDIR and `os.tmpdir()` answers this folder. At the end the folder is listed, removed,
// and the run fails when it held an entry a test left behind. Node's own compile cache is not a test's entry.
// Limit: a process started with an environment without TMPDIR writes to the shared temp folder, unseen here.
import { mkdtempSync, readdirSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

const NOT_A_LEAK = new Set(['node-compile-cache'])

function leftBehind(folder: string): string[] {
  return readdirSync(folder)
    .filter((name) => !NOT_A_LEAK.has(name))
    .sort()
}

export default function setup(): () => void {
  const before = process.env['TMPDIR']
  const run = mkdtempSync(join(tmpdir(), 'ft-vitest-'))
  process.env['TMPDIR'] = run
  return () => {
    if (before === undefined) delete process.env['TMPDIR']
    else process.env['TMPDIR'] = before
    const left = leftBehind(run)
    rmSync(run, { recursive: true, force: true })
    if (left.length > 0) {
      throw new Error(`the tests left entries in their temp folder (BL-0346): ${left.join(', ')}`)
    }
  }
}
