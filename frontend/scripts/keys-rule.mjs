// The keys rule (ADR-0075; S0295, BL-0508): every keyboard shortcut goes through the key registry
// (`src/components/app/keyGroups.ts`, its catalogue `keyActions.ts`, and the gallery's `app/gallery/galleryKeys.ts`),
// so no handler compares a key itself. `ft/keys-through-registry`, on in src outside those files (eslint.config.js),
// refuses:
// 1. reading `key`, `code`, `keyCode`, `which`, `charCode`, `altKey`, `ctrlKey`, `metaKey` or `shiftKey` (by name, by a
//    string-literal computed name, or by destructuring) from a value whose type is a key press: one with both `key`
//    and `ctrlKey` (`KeyboardEvent`, and the pure key maps' fact types). Read by type, so a workspace's `w.key`, an
//    error's `code` and a mouse event's `altKey` pass;
// 2. a key chord object literal: one whose contextual type is `KeyChord`, or a literal with a string `key` and a `mod`,
//    `alt` or `shift` (a chord held `as const` before it is passed);
// 3. a key modifier on a Vue template key listener (`@keydown.enter`, `@keyup.esc`); event modifiers (`.prevent`,
//    `.stop`, `.capture`, `.self`, `.once`, `.passive`) pass.
// A widget's own keys (its WAI-ARIA Authoring Practices pattern or HTML's: roving focus, a combobox, a splitter, Enter
// submitting a field) are native: each such read is marked on its line with
// `eslint-disable-next-line ft/keys-through-registry -- native: <the pattern>`, and tests/unit/keysRule.test.ts pins
// the list of those lines, so a new one is a reviewed change.
// Stated limits (left to review): a chord literal with only `key` and no contextual type (`const k = { key: 'Enter' }`
// passed later) is not seen; a key read through `any`, `Reflect.get` or a variable property name is not seen; a key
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
const propName = (node) =>
  node.computed ? (node.property.type === 'Literal' ? String(node.property.value) : null) : node.property.name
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
        },
      },
      handlers,
    )
  },
}

/** The ESLint plugin: `ft/keys-through-registry`. */
export const keysPlugin = { rules: { 'keys-through-registry': rule } }
