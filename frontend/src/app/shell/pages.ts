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
  /** The one line under the page's title (v0.3's subtitle where it had one; S0175 verifier F8). */
  readonly description: string
}

export const PAGES: readonly Page[] = [
  {
    id: 'dashboards',
    label: 'Dashboards',
    path: '/dashboard',
    key: '1',
    description: 'Your dashboards of charts and tables',
  },
  {
    id: 'import',
    label: 'Import',
    path: '/import',
    key: '2',
    description: 'Import transactions from account statements in your configured formats, or with AI',
  },
  {
    id: 'transactions',
    label: 'Transactions',
    path: '/transactions',
    key: '3',
    description: 'Query and edit transactions from your ledger',
  },
  { id: 'accounts', label: 'Accounts', path: '/accounts', key: '4', description: 'Manage your Beancount accounts' },
  {
    id: 'budgets',
    label: 'Budgets',
    path: '/budgets',
    key: '5',
    description: 'Set a budget for any account, effective from a date',
  },
  {
    id: 'investments',
    label: 'Investments',
    path: '/investments',
    key: '6',
    description: 'Record buys, sales, dividends and other investment activity, and manage prices',
  },
  {
    id: 'query',
    label: 'Query',
    path: '/analyze',
    key: '7',
    description: 'Run SQL or BQL queries against your financial data',
  },
  {
    id: 'assistant',
    label: 'AI Assistant',
    path: '/assistant',
    key: '8',
    description: 'Ask about your finances and get help with your ledger',
  },
]

export const SETTINGS: Page = {
  id: 'settings',
  label: 'Settings',
  path: '/settings',
  key: ',',
  description: 'Application preferences and configuration',
}

/** Every page the shell routes to: the eight areas, then Settings. */
export const ALL_PAGES: readonly Page[] = [...PAGES, SETTINGS]

export function pageById(id: PageId): Page {
  const page = ALL_PAGES.find((p) => p.id === id)
  if (!page) throw new Error(`no page ${id}`)
  return page
}
