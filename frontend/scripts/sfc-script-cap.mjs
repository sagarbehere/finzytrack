// The cap on a single-file component's script (S1049, BL-1046; the G2 broad review's R-24, C-7; INV-12): a component
// under src whose script runs past SCRIPT_CAP lines is refused by the lint (`ft/sfc-script-cap`, eslint.config.js), so
// its logic moves into composables, domain modules or machines before it grows a second "Markup only" header over
// sixty functions. The script is every top-level `<script>` block together (a `<script>` beside a `<script setup>`
// counts both; S1049 verifier F1), each block's lines between its opening and closing tag, blank and comment lines
// included.
// SCRIPT_EXEMPT lists the components over the cap when it came, each at its length then: the lint holds each to its
// ceiling, and tests/unit/sfcScriptCap.test.ts refuses an entry whose file is no longer over the cap or no longer at its
// ceiling, an entry that was not on the first list, and a ceiling above the first one, so the list only shrinks (a
// component that shrinks lowers its ceiling, or leaves the list once under the cap). The same test refuses a lint
// directive in src that could switch the cap off (one that names it, or one that names no rule).

/** The most lines a component's script (all its `<script>` blocks) may have. */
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

/** The length of each top-level `<script>` block of an SFC's text, as the lint counts it. */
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

/** `ft/sfc-script-cap`: the sum of a component's `<script>` blocks is at most `max` lines. */
const rule = {
  meta: {
    type: 'problem',
    schema: [{ type: 'object', properties: { max: { type: 'integer', minimum: 1 } }, additionalProperties: false }],
    messages: {
      over: "The component's script has {{lines}} lines; at most {{max}} (INV-12: move its logic into composables).",
    },
  },
  create(context) {
    const max = context.options[0]?.max ?? SCRIPT_CAP
    const fragment = context.sourceCode.parserServices?.getDocumentFragment?.()
    return {
      Program() {
        if (!fragment) return
        const scripts = fragment.children.filter((c) => c.type === 'VElement' && c.name === 'script')
        const lines = scripts.reduce((sum, s) => sum + s.loc.end.line - s.loc.start.line - 1, 0)
        if (lines > max && scripts[0])
          context.report({ loc: scripts[0].loc, messageId: 'over', data: { lines: String(lines), max: String(max) } })
      },
    }
  },
}

export const capPlugin = { rules: { 'sfc-script-cap': rule } }
