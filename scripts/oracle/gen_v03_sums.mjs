// The answers of v0.3's own `groupBy`, `appendTotal`, `runningSum` and `pivot` for the calls of
// backend/tests/recipes/v03_sums.json (S2526, B-core BC8), written into that file beside each call.
//
// The code run is v0.3's, as it is on `origin/main`: `useRecipeTransforms.ts` and `utils/money.ts`, read with `git show`
// into a folder of their own, their types stripped by Node and nothing else changed but the two import paths. It needs
// decimal.js, which v0.4 does not have: give the folder of the version v0.3's lockfile pins. By hand, once: the file
// keeps the commit and the version, and is not part of check_generated.py (a clone may have no `origin/main`).
//
//   node scripts/oracle/gen_v03_sums.mjs <a node_modules/decimal.js folder>
import { execFileSync } from 'node:child_process'
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { stripTypeScriptTypes } from 'node:module'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { pathToFileURL } from 'node:url'

const ROOT = resolve(import.meta.dirname, '../..')
const TARGET = join(ROOT, 'backend/tests/recipes/v03_sums.json')
const decimalFolder = resolve(process.argv[2])
const git = (...args) => execFileSync('git', args, { cwd: ROOT, encoding: 'utf8' })
const commit = git('rev-parse', 'origin/main').trim()
const version = JSON.parse(readFileSync(join(decimalFolder, 'package.json'), 'utf8')).version
const lock = JSON.parse(git('show', `${commit}:frontend/package-lock.json`))
const pinned = lock.packages['node_modules/decimal.js'].version
if (version !== pinned) throw new Error(`v0.3 has decimal.js ${pinned}, not ${version}`)

const folder = mkdtempSync(join(tmpdir(), 'v03-sums-'))
try {
  const written = (name, path, from, to) => {
    const text = stripTypeScriptTypes(git('show', `${commit}:${path}`), { mode: 'strip' })
    if (!text.includes(from)) throw new Error(`${path} does not import ${from}`)
    writeFileSync(join(folder, name), text.replace(from, to))
  }
  written('money.mjs', 'frontend/src/utils/money.ts', "'decimal.js'", `'${pathToFileURL(join(decimalFolder, 'decimal.mjs'))}'`)
  written('transforms.mjs', 'frontend/src/composables/useRecipeTransforms.ts', "'@/utils/money'", "'./money.mjs'")
  const { applyTransform } = await import(pathToFileURL(join(folder, 'transforms.mjs')))
  const held = JSON.parse(readFileSync(TARGET, 'utf8'))
  held.v03 = { code: `origin/main at ${commit.slice(0, 8)}`, 'decimal.js': version }
  for (const call of held.calls) {
    const { columns, rows } = held.inputs[call.input]
    const records = rows.map((row) => Object.fromEntries(columns.map((name, i) => [name, row[i]])))
    call.v03 = applyTransform(call.fn, [records], call.args)
  }
  writeFileSync(TARGET, JSON.stringify(held, null, 1) + '\n')
} finally {
  rmSync(folder, { recursive: true })
}
