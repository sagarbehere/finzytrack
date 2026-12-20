// Acceptance flows written before their capability exists (S0029; review:27 §1(d)). A spec calls
//   test.fixme(title, fixme({ id, due, reason }), body)
// so Playwright reports the spec's own file and line, with the backlog row as an annotation.
// `scripts/check_invariants.py` checks that `id` names an open backlog row whose milestone is `due`, and refuses any
// other test.fixme, test.fail or it.fails; the one condition it accepts is `fixmeOnLinuxWebkit` below (S1029).
import type { TestDetails } from '@playwright/test'

import { test } from './harness/fixtures'

export interface FixmeMeta {
  id: string
  due: string
  reason: string
}

export const ANNOTATION_TYPE = 'fixme'

export function fixme(meta: FixmeMeta): TestDetails {
  return { annotation: { type: ANNOTATION_TYPE, description: `${meta.id} due ${meta.due}: ${meta.reason}` } }
}

/** A test known to fail only in WebKit on Linux (S1029; owner, 2026-12-20: "B now"; IMP-0144): where it fails, the
 * next CI run must not stay red while its backlog row is worked on, and everywhere else it keeps running. Its first
 * statement, with the `browserName` fixture:
 *   fixmeOnLinuxWebkit({ id, due, until, reason }, browserName)
 * `scripts/check_invariants.py` accepts exactly that form: `id` an open row whose milestone is `due`, `until` a date
 * no later than 7 days ahead and not past (IMP-0123), and never in a file tagged with an invariant. */
// Kept while no test uses it (S1030: both BL-1075 uses removed), as IMP-0144's mechanism for the next Linux-WebKit-only
// failure; `@public` tells knip the unused export is meant.
/** @public */
export interface PlatformFixmeMeta extends FixmeMeta {
  until: string
}

/** @public */
export function fixmeOnLinuxWebkit(meta: PlatformFixmeMeta, browserName: string): void {
  test.fixme(
    process.platform === 'linux' && browserName === 'webkit',
    `${meta.id} due ${meta.due}, until ${meta.until}: ${meta.reason}`,
  )
}
