// The ledger version answers name (ADR-0037: "the response `meta.ledger_version` (monotonic, so a late response
// cannot roll the version back)"; mirror publish.md §3, §8; BL-0323, S0206). One tracker per app, holding the highest
// generation number seen in the workspace open now, and nothing else (INV-10: one number).
// - A request takes a ticket when it is sent (`begin`): the open it was sent in. Its answer is `observe`d with it:
//   - a number above the highest seen: the ledger changed since; the workspace's ledger queries are invalidated once,
//     except the query that brought the news (`invalidate`, the app's, given at creation): `newer`;
//   - the same number: `same`; a lower one: a late answer, pinned before the change (`older`); the highest stays;
//   - the open's first number is taken as it is (`first`); an answer with no version tells nothing (`ignored`);
//   - an answer to a request of an earlier open, or for a workspace that is not open, is `ignored` (INV-28).
// - Every open starts afresh (`setOpen`: the shell says which workspace is open; another key, or none, ends the open):
//   numbers are compared only within one open, and the workspace's ledger queries cached from an earlier open (A→B→A
//   within the cache's gcTime) are invalidated at once, since nothing tells their version. That covers publish.md §3's one exception (after the OS purged the
//   cache between sessions the next session's numbers may start lower: a new session is a new page, and so a new
//   tracker); within a session the server's floor keeps N from going back, so after A→B→A the numbers of A's new open
//   are not below the old ones, and starting afresh loses nothing. Stated limit: a sidecar restarted under a running
//   page (the shell's supervisor, BL-0095) after the OS purged the cache would answer lower numbers to the same open,
//   which are then `older` until they pass the old highest; no supervisor restarts the sidecar under a page yet.
// - Versions are ordered by N only (`generationOf`), never by their text: within a session a generation's number is
//   never reused (publish.md §3), so two versions with one N are the same generation.
import { generationOf, type LedgerVersion } from '../domain/brands'
import type { QueryKey } from './keys'

type Observation = 'first' | 'newer' | 'same' | 'older' | 'ignored'

/** The open a request was sent in. */
interface Ticket {
  readonly ws: string
  readonly open: number
}

export interface VersionTracker {
  /** The workspace open now (its registry key), or null; a change starts a new open. */
  setOpen(ws: string | null): void
  /** A ticket for a request of workspace `ws`, or null when `ws` is not the open one (nothing to track). */
  begin(ws: string): Ticket | null
  /** An answer to the request of `ticket`, with its `meta.ledger_version`; `key` is the query it read, if any. */
  observe(ticket: Ticket, version: LedgerVersion | null, key: QueryKey | null): Observation
}

/** Reads a workspace's ledger queries again: `except` brought the news; `cause` says why (`open`: a new open of the
 * workspace, whose cached data is of an unknown version; `newer`: an answer named a newer version, whose generation
 * number is `generation`; null for `open`). */
export type Invalidate = (
  ws: string,
  except: QueryKey | null,
  cause: 'open' | 'newer',
  generation: number | null,
) => void

export function createVersionTracker(invalidate: Invalidate): VersionTracker {
  let ws: string | null = null
  let open = 0
  let highest: number | null = null
  return {
    setOpen(next) {
      if (next === ws) return
      ws = next
      open += 1
      highest = null
      // What the cache still holds of this workspace was read in an earlier open (A→B→A within the cache's gcTime):
      // its version is unknown here, so it is read again before it is shown as current.
      if (next !== null) invalidate(next, null, 'open', null)
    },
    begin(of) {
      return of === ws ? { ws: of, open } : null
    },
    observe(ticket, version, key) {
      if (ticket.open !== open || ticket.ws !== ws || version === null) return 'ignored'
      const n = generationOf(version)
      if (highest === null) {
        highest = n
        return 'first'
      }
      if (n < highest) return 'older'
      if (n === highest) return 'same'
      highest = n
      invalidate(ticket.ws, key, 'newer', n)
      return 'newer'
    },
  }
}
