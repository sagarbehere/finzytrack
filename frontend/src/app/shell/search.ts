// The top bar's search (CAP-UI-GLOBAL-SEARCH; S0175): it finds pages to jump to. Account and transaction results
// need the accounts catalog and the transactions route, which do not exist yet (BL-0332); until then it offers pages
// and dashboards only, and says so in its placeholder. S2538 (B-boards C9): a dashboard by its title, once something is
// typed, as "Dashboards › Year Summary".
import { ALL_PAGES, pageById, type Page } from './pages'

/** A dashboard the search can open. */
export interface FoundDashboard {
  readonly id: string
  readonly label: string
}

/** The dashboards whose title contains `query`; none while nothing is typed (the picker lists them all). */
export function matchDashboards(
  query: string,
  dashboards: readonly { readonly id: string; readonly title: string }[],
): readonly FoundDashboard[] {
  const term = query.trim().toLowerCase()
  if (term === '') return []
  return dashboards
    .filter((d) => d.title.toLowerCase().includes(term))
    .map((d) => ({ id: d.id, label: `${pageById('dashboards').label} › ${d.title}` }))
}

/** The pages whose name contains `query` (ignoring case and surrounding spaces), in sidebar order; all for none. */
export function matchPages(query: string): readonly Page[] {
  const term = query.trim().toLowerCase()
  return ALL_PAGES.filter((p) => p.label.toLowerCase().includes(term))
}
