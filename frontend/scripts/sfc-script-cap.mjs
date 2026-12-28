// The cap on a single-file component's script (S1049, BL-1046; the G2 broad review's R-24, C-7; INV-12): a component
// under src whose `<script>` block runs past SCRIPT_CAP lines (blank and comment lines counted, as eslint-plugin-vue's
// `vue/max-lines-per-block` counts them: the lines between the opening and the closing tag) is refused by the lint
// (eslint.config.js), so its logic moves into composables, domain modules or machines before it grows a second
// "Markup only" header over sixty functions.
// SCRIPT_EXEMPT lists the components over the cap when it came, each at its length then: the lint holds each to its
// ceiling, and tests/unit/sfcScriptCap.test.ts refuses an entry whose file is no longer over the cap or no longer at its
// ceiling, so the list only shrinks (a component that shrinks lowers its ceiling, or leaves the list once under the
// cap). A new entry is a reviewed change to this file; the test also pins the list's size.

/** The most lines a component's `<script>` block may have. */
export const SCRIPT_CAP = 250

/** The components over the cap (paths relative to frontend/), each with its ceiling: its script's length now. */
export const SCRIPT_EXEMPT = {
  // BL-1047 (one `useChangeActions`, AppShell's watchers into composables) takes these three under the cap
  'src/features/activity/ActivityPage.vue': 501,
  'src/app/shell/AppShell.vue': 479,
  'src/features/activity/ChangeDetailPage.vue': 254,
  'src/features/accounts/AccountsPage.vue': 312,
  'src/app/gallery/TablePage.vue': 260,
}

/** The length of each `<script>` block of an SFC's text, as the lint counts it. */
export function scriptLengths(text) {
  const lines = text.split(/\r?\n/)
  const out = []
  let start = null
  lines.forEach((line, i) => {
    if (start === null && /^<script[\s>]/.test(line)) start = i
    else if (start !== null && /^<\/script>/.test(line)) {
      out.push(i - start - 1)
      start = null
    }
  })
  return out
}
