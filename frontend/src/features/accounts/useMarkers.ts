// The Accounts page's reconciliation markers (S0337, A-accounts UI1b; moved out of the page by S2007 to keep its script
// under the cap, unchanged): each account's own marker from the served marks (`marker.ts`), the rows under each row
// where a check fails, and the drawn rows' markers, a collapsed row saying what fails under it (MR2-6's "nothing that
// needs you hides").
import { computed, type ComputedRef } from 'vue'

import type { AccountItem, AccountMark } from '../../api/schemas'
import type { TreeNode } from '../../components/app/table/tree'
import type { CivilDate } from '../../domain/brands'
import { collapsedMarker, failingUnder, markerOf, type Marker, type MarkerFacts } from './marker'
import type { AccountRow } from './tree'

interface MarkerInputs {
  readonly accounts: () => readonly AccountItem[]
  readonly marks: () => ReadonlyMap<string, AccountMark> | undefined
  readonly precision: () => ReadonlyMap<string, number>
  readonly asOf: () => CivilDate
  readonly today: ComputedRef<CivilDate>
  readonly roots: () => readonly TreeNode<AccountRow>[]
  readonly inTree: () => ReadonlySet<string>
  /** The drawn rows' ids, in order. */
  readonly shown: () => readonly string[]
  /** Whether a drawn row is collapsed. */
  readonly collapsed: (id: string) => boolean
}

export function useMarkers(p: MarkerInputs) {
  const markerFacts = computed((): MarkerFacts => ({
    accounts: new Map(p.accounts().map((a): [string, AccountItem] => [a.name, a])),
    precision: p.precision(),
    asOf: p.asOf(),
    today: p.today.value,
  }))
  /** Each account's own marker (every row of the tree, collapsed ones included), from the served marks. */
  const ownMarkers = computed(() => {
    const out = new Map<string, Marker | null>()
    const m = p.marks()
    if (m === undefined) return out
    const facts = markerFacts.value
    for (const a of p.accounts()) if (p.inTree().has(a.name)) out.set(a.name, markerOf(a, m.get(a.name), facts))
    return out
  })
  const failing = computed(() => failingUnder(p.roots(), ownMarkers.value))
  /** The drawn rows' markers. */
  const markers = computed(() => {
    const out = new Map<string, Marker>()
    for (const id of p.shown()) {
      const own = ownMarkers.value.get(id) ?? null
      const m = p.collapsed(id) ? collapsedMarker(own, failing.value.get(id) ?? [], markerFacts.value) : own
      if (m !== null) out.set(id, m)
    }
    return out
  })
  return { ownMarkers, markers }
}
