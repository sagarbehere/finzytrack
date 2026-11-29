// The shell's pages (CAP-UI-NAV; S0175): v0.3's eight areas in its order and with its paths (route contracts such as
// `/accounts?search=` keep working), then Settings, pinned at the bottom of the sidebar. Each has its shortcut key
// (⌘ or Ctrl with it; the board `ShellChosen.dc.html`). The pages' content is each vertical's later slice; here they
// are empty page templates.

export type PageId =
  'dashboards' | 'import' | 'transactions' | 'accounts' | 'budgets' | 'investments' | 'query' | 'assistant' | 'settings'

export interface Page {
  readonly id: PageId
  readonly label: string
  readonly path: string
  /** The key pressed with ⌘ (Ctrl on Windows and Linux). */
  readonly key: string
}

export const PAGES: readonly Page[] = [
  { id: 'dashboards', label: 'Dashboards', path: '/dashboard', key: '1' },
  { id: 'import', label: 'Import', path: '/import', key: '2' },
  { id: 'transactions', label: 'Transactions', path: '/transactions', key: '3' },
  { id: 'accounts', label: 'Accounts', path: '/accounts', key: '4' },
  { id: 'budgets', label: 'Budgets', path: '/budgets', key: '5' },
  { id: 'investments', label: 'Investments', path: '/investments', key: '6' },
  { id: 'query', label: 'Query', path: '/analyze', key: '7' },
  { id: 'assistant', label: 'AI Assistant', path: '/assistant', key: '8' },
]

export const SETTINGS: Page = { id: 'settings', label: 'Settings', path: '/settings', key: ',' }

/** Every page the shell routes to: the eight areas, then Settings. */
export const ALL_PAGES: readonly Page[] = [...PAGES, SETTINGS]

export function pageById(id: PageId): Page {
  const page = ALL_PAGES.find((p) => p.id === id)
  if (!page) throw new Error(`no page ${id}`)
  return page
}
