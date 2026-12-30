// The reads the shell makes for a workspace at every open, each with the answer of a workspace that has nothing to
// show (S1068): the load errors (S0207), the Activity alerts (S0257) and the sidebar's kept-draft dot (S1066). One
// list for the unit shell's fake server (`app/switch/shell.ts`) and the e2e specs that open the fixtures' workspaces,
// which the run's sidecar does not know (`e2e/loadErrors.ts`). `tests/unit/app/shell/openReads.test.ts` checks that the
// shell's reads at an open are exactly these, so a new one fails a unit test, not CI's e2e (it broke CI three times:
// S0207, S0257, S1068).
import type { DraftAnswer, LedgerErrorsData } from '../../../src/api/schemas'

/** An Activity list with no change (`changes.list`), as the sidecar answers an empty trail. */
const noChanges = {
  items: [],
  next_cursor: null,
  prev_cursor: null,
  total: 0,
  total_changes: 0,
  set_aside: 0,
  clients: [],
  clients_more: 0,
}

const noErrors: LedgerErrorsData = { total: 0, errors: [] }
const noDraft: DraftAnswer = { draft: null, damaged: [] }

/** Each per-open read by its operation name, with its "nothing to show" answer. */
export const OPEN_READS = {
  'ledger.errors': noErrors,
  'changes.list': noChanges,
  'transactions.drafts.get': noDraft,
} as const

export type OpenRead = keyof typeof OPEN_READS

export const OPEN_READ_OPS = Object.keys(OPEN_READS) as OpenRead[]
