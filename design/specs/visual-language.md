# The visual language: one theme, the shell and the parts every screen is drawn with

## Orientation
- **What this is:** the look of v0.4, chosen by the owner on 2026-11-28 from a design canvas (the board "v0.3 · 4 Synthesis": v0.3's sidebar and top bar, refined, with the table of option "v0.3 · 3"). Rules for presentation only: which token draws what, how the shell, tables, filters, badges, buttons, links and fields look, density, dark mode and the voice of short texts. What a screen shows (its information elements) is each vertical's design step (§2).
- **Where the code is:** the tokens in `frontend/src/app/theme.css` (the only place a colour, size or shadow value is written); the raw-colour lint `frontend/scripts/raw-colours.mjs` (ESLint rule `ft/no-raw-colour`); the destructive button `frontend/src/components/app/DestructiveButton.vue`; the vendored copies in `frontend/src/components/ui/` (button, input, checkbox); the dev-only gallery `frontend/src/app/gallery/` (§13).
- **Built since:** the app shell of S0175 (`frontend/src/app/shell/`; the owner's pick of 2026-11-29: v0.3's shell plus the notice band and the shortcut hints), the theme toggle following an OS switch live (`shell/theme.ts`), `components/app/IconButton.vue`; the dialogs (S0197), the toasts (S0198); fields, form errors, tabs and the popup layer (S0200: `FormField.vue`, `useFieldErrors.ts`, `PageTabs.vue`, `PopupLayer.vue`; the owner's picks F1-F11 of 2026-12-01); the notice band's cap and actions and the bell's list (S0207: `NoticeBand.vue`, `LedgerErrorsDialog.vue`, `NotificationPanel.vue`; the owner's picks P1a-P5a of 2026-12-02).
- **Not built yet:** a compact density (§10 says how it would be added); the primitives the gallery only shows as specimens (§13's table names each one's slice).
- **Decisions it applies:** ADR-0036's phone principle (desktop first, phone not precluded; §16 and EP-31), ADR-0035 and its amendments (two layers; recorded patches; the look, one theme file, no user theming: amendment of 2026-11-28, S0170), ADR-0043 (same capabilities, screens may be re-imagined), ADR-0040 (the CSP: no inline styles, fonts served by the app), ADR-0024 (account types come from the backend, never from a name).
- **Invariants:** INV-18 (WCAG 2.2 AA: every pair the look draws is checked in both modes), INV-12 (presentation in components, rules elsewhere), INV-23 (the gallery's figures are invented).
- **Sources:** the owner's words are quoted in `design/journal/S0170-design-foundations.md` and ADR-0035's amendment.
- **Traps:** a raw colour anywhere but `theme.css` fails lint, and so does a faded text token (`text-muted-foreground/70`), which would undo the contrast the tests check. A new token needs a value in both `:root` and `.dark`, a `--color-*` line in `@theme inline`, and its contrast pair in `tests/unit/app/theme.test.ts`. Tailwind builds only the classes it finds written in full in the source, so a class name is never assembled from parts (`bg-badge-${type}`). The vendored destructive button's focus ring is too faint; use `DestructiveButton` (BL-0325).
- **Main tests:** `frontend/tests/unit/app/theme.test.ts` (tokens, contrast, type and density), `tests/unit/rawColours.test.ts` (the lint), `tests/unit/app/gallery.test.ts` and `galleryBuild.test.ts` (the gallery and its absence from the build; Inter served from the build's own files), `tests/unit/components/app.test.ts` (the destructive ring).

## 1. One theme, no user theming
- `theme.css` defines the whole look as CSS variables: colours for light (`:root`) and dark (`.dark`), the type scale, spacing for the density, radii and shadows. Components use token names only (`bg-card`, `text-muted-foreground`, `shadow-card`). [ADR-0035 amendment of 2026-11-28]
- The user chooses light, dark or system; nothing else is themable: no theme files and no editor (owner: "it's a finance app after all, for serious users"). Dashboard colour themes (CAP-DASH-THEMES) colour charts only and are not this.
- The names are shadcn-vue's where it has one, so a vendored component draws with our values unchanged.

## 2. Visual language and information design are separate
- This spec is the look. It changes how things are drawn, never what a screen shows: no information element v0.3 shows is dropped without the owner (owner: "I'll need all the information elements").
- **Each vertical's brief starts with a design step** (roadmap §3.3): the owner sees two versions of its screens on a canvas, "faithful" (v0.3's information in this look) and "re-imagined" (the same capabilities, ADR-0043), and picks per screen.

## 3. Colour roles
| Role | Token | Light | Dark |
|---|---|---|---|
| Page | `background` | cool off-white | near black, blue cast |
| Text | `foreground` | gray-900 | light gray |
| Card, top bar, active segment | `card` | white | a step above the page |
| Sidebar | `sidebar` | white | between page and card |
| Current page in the sidebar | `sidebar-accent` with `sidebar-accent-foreground` | pale indigo, deep indigo text | dark indigo, light indigo text |
| Soft surface: top-bar search, segment track | `secondary`, `muted` | light slate | dark slate |
| Helper text, table headers, inactive segments | `muted-foreground` | slate gray | light slate |
| Accent: primary button, link, hovered balance link | `primary` | indigo-700 | indigo-300 |
| Error text, destructive button | `destructive` | red-700 | red-500 |
| A toast's success icon (S0198) | `success` | green-700 | green-400 |
| Field edge | `input` | mid gray, 3:1 or more | mid gray, 3:1 or more |
| Focus ring (drawn at 50%) | `ring` | deep indigo | pale indigo |
| Separators (decorative) | `border`, `sidebar-border`, `hairline`, `card-outline` | light grays | dark grays |
| A balance link's dots (decorative) | `link-underline` | gray | gray |
| Account-type badges | `badge-<type>`, `badge-<type>-foreground` | pale tone, dark text | dark tone, pale text |

Text reaches 4.5:1 on every surface it is drawn on, and the field edge and the focus ring 3:1, in both modes (INV-18; the test lists each pair).

## 4. Type
- The face is **Inter** (variable), served by the app itself: no font is fetched at run time (the CSP and offline use). `main.ts` imports `@fontsource-variable/inter/wght.css` (OFL-1.1; the weight axis, upright only, since the app draws no italic), so the build bundles the font files and the page loads them from its own origin under `default-src 'self'` (S0174, BL-0328). The package declares the family `'Inter Variable'`, which `--font-sans` names first (`'Inter Variable', Inter, system-ui, …`); the system font stands in only while the file loads. Each of the seven script subsets (Latin, Latin Extended, Cyrillic, Cyrillic Extended, Greek, Greek Extended, Vietnamese) is fetched only when the page draws a character from it; other scripts (Devanagari, for one) draw in the system font. `tests/unit/app/galleryBuild.test.ts` checks the production build serves the family from files it emitted.
- Figures are tabular everywhere, so amounts line up.
- Sizes: body 15 px; table 14 px; table header 12.5 px; secondary cells 13 px; badges 12 px; page title 26 px bold, tracking -0.02 em; the app name 20 px bold. Buttons and controls 14 px (the vendored `text-sm`).

## 5. The shell
- **Sidebar** (left, 240 px, resizable from 200 to 500 px by its edge): the app name, the workspace (a quiet button opening its menu), then one link per area with a Lucide icon (20 px, stroke 1.7): Dashboards, Import, Transactions, Accounts, Budgets, Investments, AI Assistant, each with its shortcut hint (`⌘1`) at the right in `muted-foreground`; **Query is dropped** (ADR-0072 cut the Query screen; removed in S-U1, roadmap S4, on the owner's note of 2026-12-03: "The shell opened. I'll note that it still has the Query sidebar item that we decided to remove."), and **Activity** takes its slot, ⌘7, when S-U2 (S9) adds it (`design/specs/shared-layer.md` §6), so AI Assistant keeps ⌘8; Settings pinned at the bottom with `⌘,`. The current area has `aria-current="page"` and the `sidebar-accent` pill; the others are plain text with an `accent` hover. While the boot has not ended READY the items are names only, in `muted-foreground` (S0175).
- **Notice band** (S0175, the owner's pick): one narrow line under the top bar per standing notice, `notice-warning` with its foreground, a warning icon, the title in semibold, then the text, the notice's action as an underlined link button (Show details) and a Dismiss button. At most three lines, then one line "N more notices" that shows the rest in place and reads "Show fewer" (S0207, the owner's pick P3a). **Order** (S0212; owner, 2026-12-03: "Data notices first (Recommended)"): notices about the ledger's data (load errors, a failed focus check, lost edits, an undone save, what a recovery action did) come before advisories (the drive notices: saves there are best effort); within each, arrival order; the three lines and "N more notices" apply after that order. Each notice states its rank (`NoticeRank` in `frontend/src/app/notices/index.ts`; no default). Show details of the load-errors notice opens the wide dialog of the first 100 errors, "file:line" in mono `muted-foreground` beside the message, with Copy and Close (P1a).
- **Bell's list** (S0207, the owner's pick P4a, v0.3's panel): a popover with the heading "Notifications" and the link buttons "Mark all as read" and "Clear"; each entry a tone icon (`destructive`, `notice-warning-foreground`, `success`, `primary`), the title (semibold while unread) and the time in `muted-foreground`; an entry's details (the next step, Code, Reference) open in place on `muted` under it.
- **Top bar** (on `card`, a `border` line below): Back, Forward and Refresh icon buttons, the global search on the soft surface (no border; its `⌘K` key cap inside it), and on the right Notifications (an unread count on `count` with its foreground) and Theme icon buttons. Every icon-only button is `IconButton` (L9-05; the lint refuses an icon-size `Button` elsewhere): an accessible name that carries its shortcut, and a tooltip (`foreground` on `background`) drawn in its landmark's popup layer (§15).
- **Page header:** the page title (h1) with one line of helper text under it, and the page's main action on the right (a primary button with an icon).

## 6. Page templates
- **List page:** page header, a filter row, then one card holding the table. Accounts, Transactions and the import history use it.
- **Detail page:** page header with Back, then cards stacked with the section gap (20 px), each with a short heading.
- **Dashboard:** page header and filter row, then a grid of cards.
- **Dialogs and sheets** follow the card's look (radius 12 px, `card` surface); their shells are ADR-0035's `DialogShell` and `SheetShell`. A dialog taller than the window scrolls its body; its title and buttons stay (S0200).
- **Toasts** (S0198; the owner's picks on the toasts canvas, 2026-12-01): bottom right, 24 px from the edges; a neutral card (`card`, `shadow-card`, radius 12 px, 356 px wide) with a 16 px icon in the tone's colour (info `primary`, success `success`, warning `notice-warning-foreground`, error `destructive`), the title semibold, a "×N" pill (`muted`) after it when it repeated, the body in `muted-foreground`, an outline action button and a ghost Dismiss (×). A collapsed stack, newest in front, that opens on hover, focus and ⌥T; "Dismiss all (N)" (outline, small) under it from two toasts on. Info and success close after 5 s (`TOAST_DURATION_MS`); errors and toasts with an action stay.
- **Loading, empty and error states** (S0203; the owner's picks on the batch 5 mock-up, 2026-12-01; ADR-0035's `QueryState`): on a list page they sit in the table's card, its header kept. Loading: nothing for 300 ms, then skeleton rows (`muted` bars that pulse only when motion is allowed) for at least 500 ms, and "Still working…" under them after 2 s. Reading again with data on screen: the numbers stay at full contrast, "Updating…" in `muted-foreground` beside the page title and a 3 px bar runs across the top of the card (`primary` on `primary`/15; still under reduced motion). Empty: a short title, one line and one outline button, centred in the card. A first read that fails: a card in place of the table with a `destructive` icon, the message in semibold, "Your ledger files are safe." when the server said so, the next step in `muted-foreground`, Try again (primary) and Copy diagnostics (outline). A re-read that fails: a `notice-warning` strip above the card, "Could not update the <things>. Showing what was read at 14:32.", with an outline Try again. The error dialog: a `card` dialog (max 448 px), the message as title, the next step, a ghost "Details" toggle over a `muted` monospace box, then Copy diagnostics, Reload (a conflict) and Close (primary, focused).

## 7. Tables
- A table sits in a **card defined by a faint outline**: `rounded-xl bg-card shadow-card` (a 1 px `card-outline` ring and a hint of lift), no heavy border. It scrolls sideways inside its card, never the page.
- **The transaction grid draws vertical lines** (the owner's pick of 2026-12-03, "grid variant B"; https://claude.ai/artifact/FfacXVjYGpTHWnptRi85Ei board 10): a hairline between every column, and a slightly stronger line between transactions than between a transaction's postings; the other tables keep horizontal hairlines only (`design/specs/verticals/A-transactions.md`). **As built (S0223, `components/app/table/`):** the header row on `table-header`; the column lines `grid-line` and the line above each transaction `block-line` (the grid only); a transaction's postings separated by `hairline`; a selected row on `row-selected` (the Bulk board's tint), on which text, helper text, both amount colours and the focus ring keep their ratios; a hovered row draws no tint; **the focused row is marked across the whole row** (owner, 2026-12-04: "Mark the whole row"): a 2 px line in the focus ring's colour (`ring` at 55%, the board's ring) inside the row's outer edge, around all its posting lines, so a focused row and a selected row look different and a row can be both.
- **Headers in sentence case** ("Account", not "ACCOUNT"), `muted-foreground`, 12.5 px, medium weight.
- Rows are separated by a **hairline** (`border-t border-hairline`); cells have 11 px vertical padding (comfortable), 22 px at the table's outer edges.
- **Amounts** are right-aligned, tabular, and never wrap; a multi-currency balance shows **one line per currency**, each its own link.
- A tree indents 22 px per level, a parent has a chevron, a root row is semibold and carries its type badge.
- **Balances are links to their transactions** (owner: "the balances ARE links"). They are **neutral**: the text's own colour with a dotted `link-underline`, turning `primary` with a solid underline on hover (owner: "Balance links should be neutral"). The dots are the cue that it is a link, so the link does not rely on colour (WCAG 1.4.1).

## 8. Filters
- **Segmented period control:** a `muted` track (8 px radius, 3 px padding) with buttons; the chosen one sits on `card` with a small shadow (`shadow-segment`) and `foreground` text, the others `muted-foreground`. Each segment is a toggle button with `aria-pressed`; the group has a name ("Period"). The last segment opens more periods. The chosen range is shown beside it in helper text ("1 Jan – 28 Nov 2026").
- **Filter field:** compact (240 px), a search icon inside, on `card` with the `input` edge.
- **Selects:** labelled ("Type"), 36 px, `input` edge, on `card`. One select family is L9-08.
- **Toggles:** a checkbox with its label to the right ("Show closed").

## 9. Badges, buttons, links, fields
- **Badges:** a pill (12 px semibold) in the tone of the account's Beancount type: assets green, liabilities red, equity violet, income blue, expenses amber. The type comes from the backend (ADR-0024), never from an account's name; the badge's text is the type's name as the ledger spells it.
- **Buttons:** primary (`primary`, the page's one main action), secondary, outline, ghost (icon buttons, segments), link, destructive (`DestructiveButton`: red, with the app's focus ring, BL-0325). Controls are 8 px radius; the page's main action is 40 px high and semibold.
- **Links in text:** `primary`, underline on hover.
- **Fields** (`FormField` + `useFieldErrors`, L9-06; the owner's picks of 2026-12-01): a visible label above (14 px medium), the field, one line of help in `muted-foreground` (F6a), then, while one stands, the error in `destructive` under the help, which stays (F1a); help and error are the field's description (`aria-describedby`), and an invalid field has `aria-invalid` and a red edge. An optional field says "(optional)" after its label in `muted-foreground`; required fields have no mark (F3a). Read-only: the `muted` surface with full-contrast text, still a Tab stop so it can be read and copied; disabled: the same surface with `muted-foreground` text at full opacity and a help line saying why (F7a). **When errors show (F2, refined b):** a field is checked when the user leaves it with content; an empty required field is flagged only on Save; once an error shows it follows the value live. A failed Save moves focus to the first field in error (F8a); Enter in a one-line field saves (F9a). A server's error on a field shows there while the field holds the value sent.
- **Dates in fields (F4c; `DateField`, BL-0360, M4):** ISO text `YYYY-MM-DD`, as in the tables, so a date is never ambiguous; a calendar button opens a calendar with Today. Never the computer's date format.
- **Money in fields (F5c; `MoneyInput`, BL-0360, M4):** right-aligned, tabular figures. While the user edits it shows exactly what was typed; after the user leaves it, the integer part is grouped by the currency, never by the computer's locale (ADR-0023 and its amendment of 2026-12-01; owner: "ADR-0023, no setting (Recommended)"): INR, NPR, PKR, BDT and LKR in lakhs and crores (`12,34,56,789.50`), every other currency in thousands (`12,345,678.50`); a share count or fund units like their price currency, and like the reporting currency when the price currency is not known; in a money field, no grouping before its currency is chosen. The decimal mark is always `.` and the separator always `,`; there is no setting. The digits after the decimal mark never change (the written scale). A pasted grouped number is accepted. One formatter, on decimal strings, never a float, used everywhere amounts are shown (L3-08).
- **Tabs** (`PageTabs`, L9-07; F10a): a row of tab names on a `border` line; the open tab in `foreground` with a 2 px `primary` line under it, the others `muted-foreground`. A tab changes what the page shows; a segmented control (§8) filters data, so the two never look alike.

## 10. Density
Comfortable (owner: "Density comfortable"): body 15 px, table 14 px, page padding 28 px × 32 px, section gap 20 px, cell padding 11 px. They are the `--density-*` tokens; a compact density would redefine only those (the board's compact: 14, 13.5, 20 × 28, 16, 6 px), with no component change. The compact density is offered on one table only, the transaction grid: a toggle in its column menu, remembered per table (owner, 2026-12-03: "All recommended."; `design/specs/verticals/A-transactions.md`). Every other screen stays comfortable.

## 11. Dark mode
Full support from day one (owner: "We want full support for Dark mode from Day 1"). Every colour token has a dark value; nothing hard-codes a light colour. `.dark` is set before the first paint (L9-11); `color-scheme` follows, so scrollbars and native controls match.

## 12. Voice: help, empty and error text
- Short sentences in plain words, for readers whose first language is not English. Say what happened, then what to do: "The ledger could not be read. Check the file, then try again."
- Empty states say why it is empty and the next step: "No accounts match this filter. Clear the filter to see all accounts."
- Helper text is one line under its field or title. No jargon where a plain word works; a finance term gets a short example in the docs, not in the label.
- Sentence case everywhere: titles, buttons, headers, menu items.

## 13. Parts and the gallery
The gallery (`pnpm --dir frontend dev`, then `http://localhost:5173/dev/gallery`; `?theme=light` or `?theme=dark` forces a theme on that page) draws every part below with the tokens. It is left out of the production build (`galleryBuild.test.ts`). Its pieces are specimens until the slice in the last column builds the primitive.

| Part | In the gallery | Primitive and its slice |
|---|---|---|
| Sidebar, top bar | `GalleryPage.vue` | built (S0175, `app/shell/`) |
| Page header | `GalleryPage.vue` | `PageHeader` (ADR-0035), M2 |
| Icon button | `IconButton` | built (S0175, `components/app/IconButton.vue`) |
| Accounts table | `AccountRow.vue` | `DataTable` (L9-15) and the accounts vertical (M4) |
| Type badge | `TypeBadge.vue` | the accounts vertical (M4) |
| Segmented period | vendored `Button` with `aria-pressed` | the first screen with a period filter (`DateRangeField`'s presets, ADR-0035) |
| Select | native `<select>` | L9-08 |
| Toggle | vendored `Checkbox` | built (S0170) |
| Destructive button | `DestructiveButton` | built (BL-0325, S0170) |
| Fields with help and error | vendored `Input` | built (S0200, `components/app/FormField.vue`, `useFieldErrors.ts`) |
| The "Add price" form, inline and in a dialog | `AddPriceForm.vue`, `FormSpecimens.vue` | its Date and Price are specimens of `DateField`/`MoneyInput` (BL-0360, M4) |
| Tabs | `FormSpecimens.vue` | built (S0200, `components/app/PageTabs.vue`) |
| Tooltips in a card that clips, a card that scrolls, a scrolling dialog | `FormSpecimens.vue` | built (S0200, the popup layer: `components/app/PopupLayer.vue`) |
| The DataTable: row mode, blocks of posting lines, virtualization, the Tab stop, selection, ⌘C | `TablePage.vue` at `/dev/gallery/table` (`?blocks=N`), its data in `tableSpecimen.ts` | built in part (S0223, `components/app/table/`; the rest BL-0394, S0224, S0225) |
| Loading, empty and error states; the error dialog | `StateSpecimens.vue`, `StatePage.vue` | built (S0203, `components/app/QueryState.vue`, `EmptyState.vue`, `ErrorState.vue`, `ErrorDialog.vue`) |
| Toasts | `ToastSpecimens.vue` | built (S0198, `components/app/ToastHost.vue`, `useToasts.ts`) |
| Unsaved changes: the question on a tab switch, a page leave, a switch and ⌘R; the lost-edits notice | `GuardSpecimens.vue`, `GuardedNote.vue` | built (S0202, `components/app/useUnsavedGuard.ts`, `app/shell/unsavedFlag.ts`) |

## 14. Where the theme differs from the board
The board's values are kept except where WCAG 2.2 AA needs more:
- Field edge: the board's `#9aa1ad` (2.4:1 on the page) and dark `#596075` (2.8:1 on a card) are darkened and lightened to 3.5:1 and 3.6:1.
- Destructive: the board has none; red-700 in light (error text 6:1 on the page) and red-500 in dark.
- Focus ring: the board draws none; the app's ring is deep indigo (light) and pale indigo (dark) at 50%, 3:1 or more on every surface.
- Top-bar search: as on the board it has no edge; its `secondary` fill is only 1.1:1 on the `card` top bar. The search icon inside it and its placeholder text (4.5:1 or more on `secondary`) identify it as a field (WCAG 1.4.11 asks 3:1 only for the visual information needed to identify the control). The filter field on the page keeps its 3:1 edge.
- Hovered balance link in dark: the board's `#b4c0fd` is replaced by `primary` (`#a5b4fc`), one token less, both over 8:1.

## 15. Keyboard
Keyboard use is part of the look (INV-33, ADR-0071). The focus ring of §14 is drawn on every focusable part and is never removed. A shortcut is shown where its action is: in the tooltip of its button or menu item, as a small key cap after the label, and in the shortcut list that `?` opens. Each screen's keys and focus order are chosen in its design step and shown on its mock-up (roadmap §3.3). Focus follows reading order: the shell's is the skip link, the sidebar, the top bar, then the page. **A link that must be a Tab stop carries `tabindex="0"`:** WebKit, and so the desktop app's macOS window, leaves links out of the Tab order by default (S0175). A popup (tooltip, list) is drawn inside its trigger's landmark and dialog, not at the end of the page: `IconButton` draws its tooltip in the region's popup layer (`PopupLayer`, given by each landmark of the shell and by every dialog, outside any scroller there), so a card that clips or scrolls never cuts it (L9.M-6, S0200). Tabs: ←/→, Home and End open a tab at once; the list is one Tab stop and Tab moves on to the open tab's panel (F11a). In a form, Enter in a one-line field saves and a failed Save moves focus to the first field in error. Toasts never take focus; ⌥T (Alt+T) moves focus to the newest one and Esc gives it back (S0198); the toasts' region is named "Messages" (the bell is "Notifications"). An inline error never takes focus (it is an alert); its Try again moves focus to the page heading while it reads and back to Try again when it fails again; Clear filter moves focus to the filter field; the error dialog opens on Close, Tab goes Details, Copy diagnostics, Reload, Close, and Esc gives focus back (S0203). ⌘R reads the page's data again and asks nothing (S0203, E10a). The notice band (S0207): Tab goes through each notice's action and Dismiss, then "N more notices" (Enter toggles it, focus stays); when a notice line that holds focus goes (Dismiss, or its source withdrew it), focus goes to the notice that took its place, else the one above, else the page heading (stated limit, BL-0369: when the source removes the "N more notices" line while it holds focus, or withdraws the load-errors notice while its details dialog is open, focus is lost); a notice that arrives never moves focus, except that a notice holding focus which a data notice ranked above it folds behind the cap gives focus to "N more notices" (S0212), and one that arrives behind the cap is read out by a polite live line. Show details opens its dialog on Close; Esc gives focus back. The bell's list: opening it focuses the first entry; the entries are one Tab stop (↑/↓ wrap, Home, End); Enter opens or folds an entry's details and marks it read; after Clear the list takes focus; Esc gives focus back to the bell.

## 16. Phone-ready
The look is for the desktop first; no phone or iPad layout is built before the desktop app is done, but nothing here may foreclose one (ADR-0036's phone principle; owner, 2026-12-01, S0201; EP-31 is the verifier's check):
- **Nothing hover-only.** What a hover or a tooltip reveals is also reachable by tap and by keyboard focus. A tooltip only repeats the control's own name or shows its shortcut (§15); help text, a value or a chart's hovered figure opens on tap and focus too (CAP-DASH-HELP's popover).
- **No right-click-only action.** Every action in a context menu also has a visible button or sits in a `⋯` menu.
- **Pointer events, not mouse-only events**: `pointer*` events or `click`, never `mouse*` events alone.
- **Primitives work at 400 px** without the page scrolling sideways: a primitive shrinks, wraps or scrolls inside its own box (a table inside its card, §7). The dev gallery does not meet this yet at 400 px (BL-0363).
