// The top bar's search (CAP-UI-GLOBAL-SEARCH; S0175): it finds pages to jump to. Account and transaction results
// need the accounts catalog and the transactions route, which do not exist yet (BL-0332); until then it offers pages
// only, and says so in its placeholder.
import { ALL_PAGES, type Page } from './pages'

/** The pages whose name contains `query` (ignoring case and surrounding spaces), in sidebar order; all for none. */
export function matchPages(query: string): readonly Page[] {
  const term = query.trim().toLowerCase()
  return ALL_PAGES.filter((p) => p.label.toLowerCase().includes(term))
}
