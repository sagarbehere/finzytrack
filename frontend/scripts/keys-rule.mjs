// The keys rule (ADR-0075; S0295, BL-0508): every keyboard shortcut goes through the key registry
// (`src/components/app/keyGroups.ts`, its catalogue `keyActions.ts`, and the gallery's `app/gallery/galleryKeys.ts`),
// so no handler compares a key itself. `ft/keys-through-registry`, on in src outside those files (eslint.config.js),
// refuses:
// 1. reading `key`, `code`, `keyCode`, `which`, `charCode`, `altKey`, `ctrlKey`, `metaKey` or `shiftKey` (by name, by a
//    string or template-literal computed name, or by destructuring) from a value whose type is a key press: one with
//    both `key` and `ctrlKey` (`KeyboardEvent`, and the pure key maps' fact types). Read by type, so a workspace's
//    `w.key`, an error's `code` and a mouse event's `altKey` pass. In a template, where no types are read, any of those
//    names read inside a key listener's expression (`@keydown="$event.key === 'Enter' && go()"`) is refused;
// 2. a key chord object literal: one whose contextual type is `KeyChord`, or a literal with a string `key` and a `mod`,
//    `alt` or `shift` (a chord held `as const` before it is passed);
// 3. a key modifier on a Vue template key listener (`@keydown.enter`, `@keyup.esc`); event modifiers (`.prevent`,
//    `.stop`, `.capture`, `.self`, `.once`, `.passive`) pass.
// A widget's own keys (its WAI-ARIA Authoring Practices pattern or HTML's: roving focus, a combobox, a splitter, Enter
// submitting a field) are native: each such read is marked on its line with
// `eslint-disable-next-line ft/keys-through-registry -- native: <the pattern>`, and tests/unit/keysRule.test.ts pins
// the list of those lines, so a new one is a reviewed change.
// Stated limits (left to review; S0295 verifier V2): a chord literal with only `key` and no contextual type
// (`const k = { key: 'Enter' }` passed later) is not seen; a key read through `any`, `Reflect.get`, a variable property
// name or a template literal with an expression is not seen; in a template, a key read outside a key listener's own
// expression (a `@click` that reads a stored event) is not seen; a key
// passed whole to a function that compares it inside (the native helpers `rovingIndex`, `widthAfterKey`) is seen only
// at the read that passes it, which is marked native.

/** The files that hold the registry: they read keys and write chords (paths relative to frontend/). */
export const REGISTRY_FILES = [
  'src/components/app/keyGroups.ts',
  'src/components/app/keyActions.ts',
  'src/app/gallery/galleryKeys.ts',
]

const KEY_PROPS = new Set(['key', 'code', 'keyCode', 'which', 'charCode', 'altKey', 'ctrlKey', 'metaKey', 'shiftKey'])
const EVENT_MODIFIERS = new Set(['prevent', 'stop', 'capture', 'self', 'once', 'passive'])
const CHORD_FLAGS = new Set(['mod', 'alt', 'shift'])
const KEY_EVENTS = new Set(['keydown', 'keyup', 'keypress'])
const MESSAGE = 'ADR-0075: ask the key registry (components/app/keyGroups.ts) which action a press is'

/** The type, or a member of its union, is a key press: it has both `key` and `ctrlKey`. */
function isKeyPress(type) {
  const parts = type.isUnion() ? type.types : [type]
  return parts.some((t) => t.getProperty('key') !== undefined && t.getProperty('ctrlKey') !== undefined)
}
function isChordType(type) {
  if (type === undefined) return false
  const parts = type.isUnion() ? type.types : [type]
  return parts.some((t) => (t.aliasSymbol ?? t.getSymbol())?.getName() === 'KeyChord')
}
function propName(node) {
  const p = node.property
  if (!node.computed) return p.name
  if (p.type === 'Literal') return String(p.value)
  if (p.type === 'TemplateLiteral' && p.expressions.length === 0) return p.quasis[0]?.value.cooked ?? null
  return null
}
/** Every member read in a template expression whose name is a key press's (no types in a template). */
function templateKeyReads(node, out = []) {
  if (node === null || typeof node !== 'object') return out
  if (Array.isArray(node)) {
    for (const n of node) templateKeyReads(n, out)
    return out
  }
  if (node.type === 'MemberExpression') {
    const name = propName(node)
    if (name !== null && KEY_PROPS.has(name)) out.push([node, name])
  }
  for (const [k, v] of Object.entries(node))
    if (k !== 'parent' && k !== 'loc' && k !== 'range') templateKeyReads(v, out)
  return out
}
const keyName = (prop) =>
  prop.type !== 'Property' ? null : prop.key.type === 'Identifier' ? prop.key.name : String(prop.key.value)

const rule = {
  meta: { type: 'problem', schema: [], messages: { key: `${MESSAGE}: {{what}}` } },
  create(context) {
    const services = context.sourceCode.parserServices
    const typed = services?.program !== undefined && services.program !== null
    const report = (node, what) => {
      context.report({ node, messageId: 'key', data: { what } })
    }
    const handlers = {}
    if (typed) {
      const checker = services.program.getTypeChecker()
      const typeOf = (node) => services.getTypeAtLocation(node)
      handlers.MemberExpression = (node) => {
        const name = propName(node)
        if (name === null || !KEY_PROPS.has(name)) return
        if (isKeyPress(typeOf(node.object))) report(node, `reads .${name} of a key press`)
      }
      handlers.ObjectPattern = (node) => {
        const names = node.properties.map(keyName).filter((n) => n !== null && KEY_PROPS.has(n))
        if (names.length > 0 && isKeyPress(typeOf(node))) report(node, `takes ${names.join(', ')} of a key press`)
      }
      handlers.ObjectExpression = (node) => {
        const names = node.properties.map(keyName)
        const shaped = names.includes('key') && names.some((n) => n !== null && CHORD_FLAGS.has(n))
        const contextual = checker.getContextualType(services.esTreeNodeToTSNodeMap.get(node))
        if (shaped || isChordType(contextual)) report(node, 'writes a key chord')
      }
    }
    const template = services?.defineTemplateBodyVisitor
    if (typeof template !== 'function') return handlers
    return template(
      {
        'VAttribute[directive=true]'(node) {
          const key = node.key
          if (key.name?.name !== 'on' || key.argument?.type !== 'VIdentifier') return
          if (!KEY_EVENTS.has(key.argument.name)) return
          const keys = key.modifiers.map((m) => m.name).filter((m) => !EVENT_MODIFIERS.has(m))
          if (keys.length > 0) report(node, `listens for .${keys.join('.')} in the template`)
          for (const [read, name] of templateKeyReads(node.value?.expression ?? null))
            report(read, `reads .${name} in a template key listener`)
        },
      },
      handlers,
    )
  },
}

// The one key listener (BL-1048; G2 broad review R-58): a page's keys go through `usePageKeys`, which the shell's one
// window listener runs (`src/app/shell/useShortcuts.ts`), so `ft/one-key-listener`, on in src outside `LISTENER_FILES`
// (eslint.config.js), refuses a call of `addEventListener` (by name, or by a string or template-literal computed name)
// whose first argument is `'keydown'`, `'keyup'` or `'keypress'` (a string or a template literal without an
// expression), on any object: the window, the document or an element (a part's own keys are a template `@keydown`).
// It also refuses (S1041 verifier V1) @vueuse/core's key listeners: an import of `onKeyStroke`, `onKeyDown`,
// `onKeyUp`, `onKeyPressed`, `useMagicKeys` or `useKeyModifier`, and a `useEventListener` call with a key event as its
// first or second argument.
// Stated limits (left to review): an event name held in a variable or built from an expression, `addEventListener`
// reached through a variable or `Reflect`, a vueuse function reached through a namespace import, and `onkeydown =`
// assignments are not seen.

/** The files that may add a key listener (paths relative to frontend/): the shell's one listener; ProposalReview,
 * whose ⌘S and ⌘↵ are the open dialog's own and must run before any page's (a capture listener only while it is
 * open); the Accounts tree's input-modality watch, which only records that the last input was a key (and whether it
 * was Esc) and runs no action; and the perf harness, whose listeners only burn time to measure the grid (never
 * shipped). */
export const LISTENER_FILES = [
  'src/app/shell/useShortcuts.ts',
  'src/features/changes/ProposalReview.vue',
  'src/features/accounts/modality.ts',
  'src/app/perf/**',
]

const literalText = (node) =>
  node?.type === 'Literal' && typeof node.value === 'string'
    ? node.value
    : node?.type === 'TemplateLiteral' && node.expressions.length === 0
      ? node.quasis[0].value.cooked
      : null

/** @vueuse/core's functions that listen for keys. */
const VUEUSE_KEYS = new Set(['onKeyStroke', 'onKeyDown', 'onKeyUp', 'onKeyPressed', 'useMagicKeys', 'useKeyModifier'])

const listenerRule = {
  meta: {
    type: 'problem',
    schema: [],
    messages: {
      listener:
        'BL-1048: one key listener: bind a page’s keys with usePageKeys (components/app/pageKeys.ts), a part’s with a template @keydown',
    },
  },
  create(context) {
    const isKey = (arg) => {
      const event = literalText(arg)
      return event !== null && KEY_EVENTS.has(event)
    }
    return {
      ImportDeclaration(node) {
        if (node.source.value !== '@vueuse/core') return
        for (const spec of node.specifiers)
          if (spec.type === 'ImportSpecifier' && VUEUSE_KEYS.has(spec.imported.name ?? spec.imported.value))
            context.report({ node: spec, messageId: 'listener' })
      },
      CallExpression(node) {
        const callee = node.callee
        if (callee.type === 'Identifier' && callee.name === 'useEventListener') {
          if (isKey(node.arguments[0]) || isKey(node.arguments[1])) context.report({ node, messageId: 'listener' })
          return
        }
        if (callee.type !== 'MemberExpression') return
        const name = callee.computed ? literalText(callee.property) : callee.property.name
        if (name === 'addEventListener' && isKey(node.arguments[0])) context.report({ node, messageId: 'listener' })
      },
    }
  },
}

/** The ESLint plugin: `ft/keys-through-registry` and `ft/one-key-listener`. */
export const keysPlugin = { rules: { 'keys-through-registry': rule, 'one-key-listener': listenerRule } }
