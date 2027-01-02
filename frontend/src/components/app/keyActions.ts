// The key registry's catalogue (ADR-0075; S0295, BL-0508): every shortcut of the window, once, with its id, words,
// scope, place and default chords; conventions.md §5 is the map it follows. A handler takes its actions from here and
// asks `keyGroups.ts` whether a press is one of them; a label writes its key with `keysText`/`ariaKeys`. A new page
// declares its keys here (the clash test, `tests/unit/components/keyActions.test.ts`, runs over the whole list). Words
// are the `?` list's row or the label's; where one key reads differently on two pages (Activity's list and a change's
// page) each page has its own action. Changing a chord here changes every label, menu hint and `?` row of it.
import type { KeyAction, KeyChord, KeyScope } from './keyGroups'

type Extra = Pick<KeyAction, 'text' | 'native'>
function act(id: string, words: string, scope: KeyScope, where: string, chords: KeyChord[], extra: Extra = {}) {
  return { id, words, scope, where, chords, ...extra } satisfies KeyAction
}
const mod = (key: string): KeyChord => ({ key, mod: true })
const alt = (key: string): KeyChord => ({ key, alt: true })
const plain = (key: string): KeyChord => ({ key })
const shift = (key: string): KeyChord => ({ key, shift: true })

const go = (page: string, label: string, key: string) =>
  act(`shell.go.${page}`, `Go to ${label}`, 'shell', 'app', [mod(key)])

export const KEYS = {
  /** The shell's keys, one window listener (`app/shell/keymap.ts`, `useShortcuts`); silent while typing (but ⌘K and
   * ⌘R) and under an open dialog (but ⌘R). */
  shell: {
    go: {
      dashboards: go('dashboards', 'Dashboards', '1'),
      import: go('import', 'Import', '2'),
      transactions: go('transactions', 'Transactions', '3'),
      accounts: go('accounts', 'Accounts', '4'),
      budgets: go('budgets', 'Budgets', '5'),
      investments: go('investments', 'Investments', '6'),
      activity: go('activity', 'Activity', '7'),
      assistant: go('assistant', 'AI Assistant', '8'),
      settings: go('settings', 'Settings', ','),
    },
    search: act('shell.search', 'Search for a page', 'shell', 'app', [mod('k')]),
    back: act('shell.back', 'Go back', 'shell', 'app', [mod('[')]),
    forward: act('shell.forward', 'Go forward', 'shell', 'app', [mod(']')]),
    refresh: act('shell.refresh', 'Refresh the page', 'shell', 'app', [mod('r')]),
    workspace: act('shell.workspace', 'Open the workspace menu', 'shell', 'app', [mod('o')]),
    /** A plain Esc nothing else took: the shell gives it to its screen (Stay while a switch offers it; S0195). */
    escape: act('shell.escape', 'Stay in the current workspace while switching', 'shell', 'app', [plain('Escape')]),
    toasts: act('shell.toasts', 'Go to the newest message', 'shell', 'app', [alt('t')]),
    /** S1046 (A-transactions R2-D1, conventions §5): `?` off an editable cell (on one it types), ⌘/ everywhere, also
     * while typing in a field. */
    help: act('shell.help', 'Show this list', 'shell', 'app', [plain('?'), mod('/')]),
  },
  /** Esc in an open dialog, menu or popover, and the `?` list itself: Reka's own. */
  layer: {
    close: act('layer.close', 'Close a dialog, menu or this list', 'dialog', 'any', [plain('Escape')], {
      native: true,
    }),
  },
  /** The toasts' region (`ToastHost.vue`): Esc gives focus back. */
  messages: {
    leave: act('messages.leave', 'Leave the messages', 'dialog', 'messages', [plain('Escape')]),
  },
  /** The blocked screen of a switch (`app/switch/BlockedChoices.vue`): a number goes to its choice. */
  switch: {
    choice: act(
      'switch.choice',
      'Go to a choice on the blocked screen',
      'dialog',
      'switch',
      ['1', '2', '3', '4'].map(plain),
      {
        text: 'range',
      },
    ),
  },
  /** The DataTable (`table/gridKeys.ts`; A-transactions.md B.1.5): one key may mean more by mode (Enter opens a row,
   * sorts on a header, edits a cell). */
  table: {
    up: act('table.up', 'Previous row or line', 'table', 'table', [plain('ArrowUp')]),
    down: act('table.down', 'Next row or line', 'table', 'table', [plain('ArrowDown')]),
    left: act(
      'table.left',
      'Previous column or header; on a tree, close the row or go to its parent',
      'table',
      'table',
      [plain('ArrowLeft')],
    ),
    right: act(
      'table.right',
      'Next column or header; on a tree, open the row or go to its first child',
      'table',
      'table',
      [plain('ArrowRight')],
    ),
    home: act('table.home', 'First row, column or header', 'table', 'table', [plain('Home')]),
    end: act('table.end', 'Last row, column or header', 'table', 'table', [plain('End')]),
    first_row: act('table.first_row', 'First row', 'table', 'table', [mod('ArrowUp')]),
    last_row: act('table.last_row', 'Last row', 'table', 'table', [mod('ArrowDown')]),
    page_up: act('table.page_up', 'One screen up', 'table', 'table', [plain('PageUp')]),
    page_down: act('table.page_down', 'One screen down', 'table', 'table', [plain('PageDown')]),
    enter: act('table.enter', 'Open the row, sort by the column, or edit the cell', 'table', 'table', [plain('Enter')]),
    edit: act('table.edit', 'Edit the cell', 'table', 'table', [plain('F2')]),
    /** S1055 (A-transactions R2-D27; owner: "⌫ clears, ⌘⌫ removes (Recommended)"): cell mode, an editable cell. */
    clear_cell: act('table.clear_cell', 'Clear the cell and edit it', 'table', 'table', [plain('Backspace')]),
    /** S1058 (A-transactions TS16, conventions §5 JA-37): cell mode, a table with a posting editor (the Amount cell). */
    posting: act('table.posting', 'Edit the line’s amount, cost and price', 'table', 'table', [mod('e')]),
    select: act('table.select', 'Select or clear the row', 'table', 'table', [plain(' ')]),
    extend_up: act('table.extend_up', 'Extend the selection up', 'table', 'table', [shift('ArrowUp')]),
    extend_down: act('table.extend_down', 'Extend the selection down', 'table', 'table', [shift('ArrowDown')]),
    select_all: act('table.select_all', 'Select all loaded rows', 'table', 'table', [mod('a')]),
    copy: act('table.copy', 'Copy rows as text for a spreadsheet', 'table', 'table', [mod('c')]),
    // S1027 (the UX red team's UX-13; JA-24, conventions §5): ⌘F, never `/`; Shift+F10, never `.`
    filter: act('table.filter', 'Go to the filter bar', 'table', 'table', [mod('f')]),
    menu: act('table.menu', 'Open the row’s menu', 'table', 'table', [shift('F10')]),
    clear: act('table.clear', 'Clear the selection', 'table', 'table', [plain('Escape')]),
    /** S0313: a tree's `*` (WAI-ARIA tree; A-accounts.md keyboard map, conventions §5 JA-37). */
    expand_siblings: act('table.expand_siblings', 'Open every row beside it', 'table', 'table', [plain('*')]),
    /** S0313: a tree's ⇧← (A-accounts.md keyboard map: "collapse all"). */
    collapse_all: act('table.collapse_all', 'Close every row', 'table', 'table', [shift('ArrowLeft')]),
  },
  /** A table's open cell (`table/CellEditor.vue`, `editorKey`). */
  editor: {
    down: act('editor.down', 'Keep and move down', 'editor', 'editor', [plain('Enter')]),
    right: act('editor.right', 'Keep and move right', 'editor', 'editor', [plain('Tab')]),
    left: act('editor.left', 'Keep and move left', 'editor', 'editor', [shift('Tab')]),
    cancel: act('editor.cancel', 'Cancel the edit', 'editor', 'editor', [plain('Escape')]),
  },
  /** The table's column menu (`table/ColumnMenu.vue`): on a column's item; ↑ ↓ and Space are the menu's own. */
  columns: {
    move_up: act('columns.move_up', 'Move the column up', 'dialog', 'columns', [{ key: 'ArrowUp', alt: true }]),
    move_down: act('columns.move_down', 'Move the column down', 'dialog', 'columns', [{ key: 'ArrowDown', alt: true }]),
    // S1046 (R2-D33): the width stepper's ← and → on a column's item (− and + for a pointer), 16 px a step
    narrower: act('columns.narrower', 'Make the column narrower', 'dialog', 'columns', [plain('ArrowLeft')]),
    wider: act('columns.wider', 'Make the column wider', 'dialog', 'columns', [plain('ArrowRight')]),
  },
  /** The save or undo review (`features/changes/ProposalReview.vue`), caught before any page's listener. */
  review: {
    confirm: act('review.confirm', 'Save, or the review’s primary action', 'dialog', 'review', [mod('Enter')]),
    /** A page's ⌘S does nothing while the review is open: the review takes it first. */
    hold_save: act('review.hold_save', 'Save does nothing while the review is open', 'dialog', 'review', [mod('s')]),
  },
  /** The Transactions page's keys (`features/transactions/TransactionsPage.vue`; S1046, A-transactions TS12; the
   * keyboard map, conventions §5), on its table. */
  transactions: {
    next_unbalanced: act('transactions.next_unbalanced', 'Next unbalanced transaction', 'page', 'transactions', [
      alt('u'),
    ]),
    activity: act('transactions.activity', 'Show Activity', 'page', 'transactions', [alt('h')]),
    /** S1066 (TS18; Δ1): the bottom bar's Save, from anywhere on the page, a field included; in an open cell its edit
     * is kept first (R2-T8: the table's editors take it, with the review's ⌘↵, from `DataTable`'s `saveActions`). */
    save: act('transactions.save', 'Save the draft', 'page', 'transactions', [mod('s')]),
    /** S1067 (TS19a; R2-D32, conventions §5): marks the focused transaction deleted in the draft (no question: nothing
     * is written until Save, and Keep reverses it, INV-16). In a field ⌘⌫ is the text's (Ctrl+Backspace there). */
    delete: act('transactions.delete', 'Delete the transaction (in the draft)', 'page', 'transactions', [
      mod('Backspace'),
    ]),
    /** S1067 (R2-D15): keeps the focused transaction marked deleted (the same key as Import's Keep). */
    keep: act('transactions.keep', 'Keep a transaction marked for deletion', 'page', 'transactions', [alt('k')]),
    /** S1067 (Part A "Add posting (⌥A or the ⋯ menu)"). */
    add_line: act('transactions.add_line', 'Add a posting to the transaction', 'page', 'transactions', [alt('a')]),
    /** S1067 (J-D4, R2-T24): the draft's last step, with no cell open (in a field ⌘Z is the text's). */
    undo: act('transactions.undo', 'Undo the draft’s last step', 'page', 'transactions', [mod('z')]),
  },
  /** The Activity list's page keys (`features/activity/ActivityPage.vue`; S-U2, S0294), on its table and menus. */
  activity: {
    looks_right: act('activity.looks_right', 'Looks right: mark the change reviewed', 'page', 'activity', [alt('r')]),
    next_not_reviewed: act('activity.next_not_reviewed', 'Next change not reviewed', 'page', 'activity', [alt('j')]),
    undo: act('activity.undo', 'Undo the change', 'page', 'activity', [alt('z')]),
  },
  /** The Accounts page's keys (`features/accounts/AccountsPage.vue`; A-accounts.md "Keyboard maps"), on its tree. */
  accounts: {
    /** S0329 fix round 1 (INV-33): the "incl." words' list by keyboard (MR3-1's "Enter on those words": Enter is the
     * row's Show Transactions, and the words are no Tab stop in a one-stop table). */
    incl: act('accounts.incl', 'Show what the balance includes', 'page', 'accounts', [alt('i')]),
    /** S0337 (A-accounts UI1b; conventions §5's one ⌥J meaning, MR3-27): a failing check, expanding its branch. Board
     * 11's words; "or a reconciliation you left open" joins them with RC2a (BL-0601; fix round 1, V7). */
    next_needing_you: act(
      'accounts.next_needing_you',
      'Next account that needs you: a failing check',
      'page',
      'accounts',
      [alt('j')],
    ),
    /** S0337: the row's ⋯ menu item Show Activity (this account and its sub-accounts; JA-37). */
    activity: act('accounts.activity', 'Show Activity', 'page', 'accounts', [alt('h')]),
    /** S0337 (INV-33): "+3 more"'s list, every commodity of the balance (MR3-23; the words are no Tab stop). */
    breakdown: act('accounts.breakdown', 'Show every commodity of the balance', 'page', 'accounts', [alt('e')]),
    /** S2007 (A-accounts UI1c): the details panel, open or close; focus stays on the row (board 11's words). */
    details: act('accounts.details', 'Details panel', 'page', 'accounts', [alt('o')]),
  },
  /** A tab list whose tabs move and have a menu (`PageTabs.vue`; S2538, B-boards B.8 item 20), on a focused tab; a
   * dashboard's card opens its own menu with the same key (`features/dashboards/CardPlace.vue`). */
  tabs: {
    move_left: act('tabs.move_left', 'Move the tab left', 'tablist', 'tabs', [shift('ArrowLeft')]),
    move_right: act('tabs.move_right', 'Move the tab right', 'tablist', 'tabs', [shift('ArrowRight')]),
    menu: act('tabs.menu', 'Open the tab’s or the card’s menu', 'tablist', 'tabs', [shift('F10')]),
  },
  /** The dashboards page (`features/dashboards/`; S2538, B-boards "Keyboard map"): a month, or a year where the
   * dashboard has no month. */
  dashboards: {
    previous_period: act('dashboards.previous_period', 'Previous period', 'page', 'dashboards', [alt('[')]),
    next_period: act('dashboards.next_period', 'Next period', 'page', 'dashboards', [alt(']')]),
  },
  /** A change's page (`features/activity/ChangeDetailPage.vue`). */
  change: {
    looks_right: act('change.looks_right', 'Looks right: mark the change reviewed', 'page', 'change', [alt('r')]),
    next_not_reviewed: act('change.next_not_reviewed', 'Open the next change not reviewed', 'page', 'change', [
      alt('j'),
    ]),
    undo: act('change.undo', 'Undo this change', 'page', 'change', [alt('z')]),
  },
} as const

/** Every action in a nested catalogue, in its order. */
export function collectActions(tree: object): KeyAction[] {
  return Object.values(tree).flatMap((v: unknown): KeyAction[] => {
    if (typeof v !== 'object' || v === null) return []
    return 'id' in v && 'chords' in v ? [v as KeyAction] : collectActions(v)
  })
}

/** The product's actions (a later remapping screen lists these; ADR-0075 item 4, BL-0511). */
export const KEY_ACTIONS: readonly KeyAction[] = collectActions(KEYS)
