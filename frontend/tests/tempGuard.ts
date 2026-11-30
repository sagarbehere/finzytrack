// S0193 (BL-0346): the unit tests run in a temp folder of their own, and a run that leaves anything in it fails.
// Vitest's global setup runs in the main process before any test worker starts, so every worker (and every process
// a test starts) inherits TMPDIR (and TEMP and TMP on Windows, which Node's `os.tmpdir()` reads there) and
// `os.tmpdir()` answers this folder. At the end the folder is listed, then removed (its folders made writable
// first, so a read-only folder a test left goes too; files are never changed: a hard link shares its mode with a
// file outside), and the run fails when it held an entry a test left behind. Node's own compile cache is not a
// test's entry.
// Limit: a process started with an environment without these variables writes to the shared temp folder, unseen here.
import { chmodSync, mkdtempSync, readdirSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

const NOT_A_LEAK = new Set(['node-compile-cache'])
const VARIABLES = process.platform === 'win32' ? ['TMPDIR', 'TEMP', 'TMP'] : ['TMPDIR']

function leftBehind(folder: string): string[] {
  return readdirSync(folder)
    .filter((name) => !NOT_A_LEAK.has(name))
    .sort()
}

/** Each folder writable before it is listed; links are never followed (a Dirent of a link is not a directory). */
function foldersWritable(folder: string): void {
  try {
    chmodSync(folder, 0o700)
    for (const entry of readdirSync(folder, { withFileTypes: true })) {
      if (entry.isDirectory()) foldersWritable(join(folder, entry.name))
    }
  } catch {
    // the removal below reports what it could not remove
  }
}

export default function setup(): () => void {
  const before = new Map(VARIABLES.map((name) => [name, process.env[name]]))
  const run = mkdtempSync(join(tmpdir(), 'ft-vitest-'))
  for (const name of VARIABLES) process.env[name] = run
  return () => {
    for (const [name, value] of before) {
      if (value === undefined) Reflect.deleteProperty(process.env, name)
      else process.env[name] = value
    }
    const left = leftBehind(run)
    let unremoved = ''
    try {
      foldersWritable(run)
      rmSync(run, { recursive: true, force: true })
    } catch (error) {
      unremoved = `; the folder could not be removed: ${String(error)}`
    }
    if (left.length > 0) {
      throw new Error(`the tests left entries in their temp folder (BL-0346): ${left.join(', ')}${unremoved}`)
    }
    if (unremoved !== '') throw new Error(`the run's temp folder (BL-0346)${unremoved}`)
  }
}
