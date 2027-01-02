// The shell's pages (CAP-UI-NAV; S0175): v0.3's areas in its order and with its paths, then Settings, pinned at the
// bottom of the sidebar. Each page lives at `/w/<workspace key><path>` (ADR-0018, S0220; `app/routes.ts`); a v0.3 path
// such as `/accounts?search=` is rehomed to the open workspace. Query is gone (ADR-0072 cut its screen; visual-language
// §5, S0220): Activity takes its ⌘7 (S0252; S-U2 Part A "The Activity page"). Each has its shortcut key
// (⌘ or Ctrl with it; the board `ShellChosen.dc.html`). The pages' content is each vertical's later slice; here they
// are empty page templates.

import { KEYS } from '../../components/app/keyActions'
import { chordOf } from '../../components/app/keyGroups'

export type PageId =
  | 'dashboards'
  | 'import'
  | 'transactions'
  | 'accounts'
  | 'budgets'
  | 'investments'
  | 'activity'
  | 'assistant'
  | 'settings'

export interface Page {
  readonly id: PageId
  readonly label: string
  readonly path: string
  /** The key pressed with ⌘ (Ctrl on Windows and Linux), from the key registry (`KEYS.shell.go`; S0295). */
  readonly key: string
  /** The one line under the page's title (S0175 verifier F8): v0.3's subtitle for seven pages; Dashboards had none, and
   * AI Assistant's v0.3 line is a trust warning with a "Data shared with AI" link, which its vertical's design step
   * carries forward (CAP-AI-CHAT's row; S0175 round 2, R2-F5), so its empty page has a plain description meanwhile. */
  readonly description: string
}

const goKey = (id: PageId): string => chordOf(KEYS.shell.go[id]).key

export const PAGES: readonly Page[] = [
  {
    id: 'dashboards',
    label: 'Dashboards',
    path: '/dashboards',
    key: goKey('dashboards'),
    description: 'Your dashboards of charts and tables',
  },
  {
    id: 'import',
    label: 'Import',
    path: '/import',
    key: goKey('import'),
    description: 'Import transactions from account statements in your configured formats, or with AI',
  },
  {
    id: 'transactions',
    label: 'Transactions',
    path: '/transactions',
    key: goKey('transactions'),
    description: 'Query and edit transactions from your ledger',
  },
  {
    id: 'accounts',
    label: 'Accounts',
    path: '/accounts',
    key: goKey('accounts'),
    description: 'Manage your Beancount accounts',
  },
  {
    id: 'budgets',
    label: 'Budgets',
    path: '/budgets',
    key: goKey('budgets'),
    description: 'Set a budget for any account, effective from a date',
  },
  {
    id: 'investments',
    label: 'Investments',
    path: '/investments',
    key: goKey('investments'),
    description: 'Record buys, sales, dividends and other investment activity, and manage prices',
  },
  {
    // S0252: the design's helper line without "each with Undo" until Undo exists (U2-10; S0252, Decisions)
    id: 'activity',
    label: 'Activity',
    path: '/activity',
    key: goKey('activity'),
    description: 'Every change Finzytrack saved, newest first',
  },
  {
    id: 'assistant',
    label: 'AI Assistant',
    path: '/assistant',
    key: goKey('assistant'),
    description: 'Ask about your finances and get help with your ledger',
  },
]

export const SETTINGS: Page = {
  id: 'settings',
  label: 'Settings',
  path: '/settings',
  key: goKey('settings'),
  description: 'Application preferences and configuration',
}

/** Every page the shell routes to: the areas, then Settings. */
export const ALL_PAGES: readonly Page[] = [...PAGES, SETTINGS]

export function pageById(id: PageId): Page {
  const page = ALL_PAGES.find((p) => p.id === id)
  if (!page) throw new Error(`no page ${id}`)
  return page
}
