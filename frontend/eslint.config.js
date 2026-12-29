// Lint for frontend/ (ARCHITECTURE.md §10; frontend/CLAUDE.md). Warnings fail: --max-warnings 0.
import prettierOff from 'eslint-config-prettier/flat'
import pluginVue from 'eslint-plugin-vue'
import vueA11y from 'eslint-plugin-vuejs-accessibility'
import globals from 'globals'
import tseslint from 'typescript-eslint'

import boundaries from './eslint.boundaries.js'
import { keysPlugin, LISTENER_FILES, REGISTRY_FILES } from './scripts/keys-rule.mjs'
import { plugin as rawColours } from './scripts/raw-colours.mjs'
import { capPlugin, SCRIPT_CAP, SCRIPT_EXEMPT } from './scripts/sfc-script-cap.mjs'

const today = 'INV-07: no system "today" or clock; use src/domain dates'
const floatParse = 'INV-06: money is never parsed as a float; parse it through src/domain'
// In src/ outside src/platform the Date class itself is refused (below, S0092), which closes aliasing there; in tests,
// e2e and tooling these selectors are the ban, and an alias (`const D = Date; new D()`) is left to review.
const systemTime = [
  { selector: "NewExpression[callee.name='Date'][arguments.length=0]", message: today },
  { selector: "CallExpression[callee.name='Date']", message: today },
  { selector: "CallExpression[callee.object.name='Date'][callee.property.name='now']", message: today },
  { selector: "NewExpression[callee.property.name='Date'][arguments.length=0]", message: today },
  { selector: "CallExpression[callee.property.name='Date']", message: today },
  { selector: "CallExpression[callee.object.property.name='Date'][callee.property.name='now']", message: today },
]

// S0092 verifier V3: a date formatter with no date formats now (the system clock), whatever its time zone; and the
// class reached by name through Reflect.
const clockByFormat = {
  selector: 'CallExpression[callee.property.name=/^(format|formatToParts)$/][arguments.length=0]',
  message: today,
}
const appClock = [
  clockByFormat,
  {
    selector: "CallExpression[callee.object.name='Reflect'][callee.property.name='get'][arguments.1.value='Date']",
    message: today,
  },
]

// L9.M-7: tests stub components by import (vi.mock of the module, findComponent(ImportedComponent)), never by
// name: a name-keyed stub or lookup keeps passing after the component is renamed and silently tests nothing.
const byName = 'L9.M-7: stub by import (vi.mock the module; findComponent(Imported)), never by component name'
// Deliberate indirection (a variable key, Reflect.set, Object.defineProperty, a selector held in a variable) is left
// to review, like the INV-07 aliasing above.
const finders = '/^(find|get)(All)?Components?$/'
const stubsByName = [
  { selector: "Property[key.name='stubs']", message: byName },
  { selector: "Property[key.type='TemplateLiteral'][key.quasis.0.value.raw='stubs']", message: byName },
  {
    selector: "MemberExpression[property.type='TemplateLiteral'][property.quasis.0.value.raw='stubs']",
    message: byName,
  },
  { selector: "Property[key.value='stubs']", message: byName },
  { selector: "MemberExpression[property.name='stubs']", message: byName },
  { selector: "MemberExpression[property.value='stubs']", message: byName },
  {
    selector: `CallExpression[callee.property.name=${finders}] > ObjectExpression > Property[key.name='name']`,
    message: byName,
  },
  {
    selector: `CallExpression[callee.property.name=${finders}] > ObjectExpression > Property[key.value='name']`,
    message: byName,
  },
]
// S0032 verifier F1: a fixme test passes only while its planned module is missing (tests/fixme.ts), which works only
// when a failed assertion throws inside the body. `expect.soft` records a failure and `expect.assertions` /
// `expect.hasAssertions` are checked after the body, so a buggy first implementation would still count as the expected
// failure. Unit tests assert with plain `expect`.
const deferred =
  'S0032: a failed assertion must throw in the test body; use plain expect (no soft or counted assertions)'
const deferredAssertions = [
  {
    selector: "MemberExpression[object.name='expect'][property.name=/^(soft|assertions|hasAssertions)$/]",
    message: deferred,
  },
  {
    selector: "MemberExpression[object.name='expect'][property.value=/^(soft|assertions|hasAssertions)$/]",
    message: deferred,
  },
  {
    selector:
      "VariableDeclarator[init.name='expect'] > ObjectPattern > Property[key.name=/^(soft|assertions|hasAssertions)$/]",
    message: deferred,
  },
]
// EP-23, EP-03, INV-02 (S0104): ledger semantics come from the backend (ADR-0024: the frontend asks; a generated
// account regex was rejected). The frontend has no home for these concepts yet; the planned tolerance indicator
// (L3-09) adds its home here as an override and in scripts/concept_counters.py. These are the shapes
// scripts/concept_counters.py refuses in Python. Stated limits (EP-30; left to review): ESLint sees no names, so a
// pattern or a separator held in a variable, a template-literal `RegExp`, a sum held in a variable before it is
// tested, and a helper defined elsewhere are not seen.
const roots = '/^(Assets|Liabilities|Equity|Income|Expenses):?$/'
const ordering = '/^[<>]=?$/'
const kernel = (concept) => `EP-23: a second implementation of ${concept}; it comes from the backend (ADR-0024, INV-02)`
const numberFormat = 'EP-23: numbers are formatted by src/domain/format.ts only (ADR-0023, L3-08)'
const platformFormatters = '/^(toLocaleString|toPrecision|toExponential)$/'
const timeFormat = 'BL-1048: one time format: src/domain/dates.ts (localMinute, localClock)'
const localeTimes = '/^(toLocaleDateString|toLocaleTimeString)$/'
const oneClipboard = 'BL-1048: one clipboard route: useClipboard() (components/app/clipboard.ts)'
const kernelConcepts = [
  // account grammar: a regex on account names, a name taken apart or joined by hand
  {
    selector: String.raw`Literal[regex.pattern=/[^?]:|^:/][regex.pattern=/A-Z|p[\\]?[{]L|Assets|Liabilities|Equity|Income|Expenses/]`,
    message: kernel('the account grammar'),
  },
  {
    selector: String.raw`:matches(NewExpression, CallExpression)[callee.name='RegExp'][arguments.0.value=/[^?]:|^:/][arguments.0.value=/A-Z|p[\\]?[{]L|Assets|Liabilities|Equity|Income|Expenses/]`,
    message: kernel('the account grammar'),
  },
  {
    selector: "CallExpression[callee.property.name=/^(split|indexOf|lastIndexOf|join)$/][arguments.0.value=':']",
    message: kernel('the account grammar'),
  },
  // currency grammar: a regex of upper-case classes with a count
  {
    selector: String.raw`Literal[regex.pattern=/A-Z/][regex.pattern=/[{]/]:not([regex.pattern=/a-z/])`,
    message: kernel('the currency grammar'),
  },
  // account roots and kinds: a root name compared, matched or listed; a root option read
  { selector: `BinaryExpression > Literal[value=${roots}]`, message: kernel('account kinds') },
  { selector: `SwitchCase > Literal[value=${roots}]`, message: kernel('account kinds') },
  { selector: `ArrayExpression > Literal[value=${roots}]`, message: kernel('account kinds') },
  {
    selector: `CallExpression[callee.property.name=/^(startsWith|endsWith)$/] > Literal[value=${roots}]`,
    message: kernel('account kinds'),
  },
  {
    selector: 'Literal[value=/^name_(assets|liabilities|equity|income|expenses)$/]',
    message: kernel('the account roots'),
  },
  // tolerance: a power of ten from a scale, a tolerance option read
  {
    selector: "BinaryExpression[operator='**'][left.value=10]:not([right.type='Literal'])",
    message: kernel('the tolerance'),
  },
  {
    selector:
      "CallExpression[callee.object.name='Math'][callee.property.name='pow'][arguments.0.value=10]:not([arguments.1.type='Literal'])",
    message: kernel('the tolerance'),
  },
  {
    selector: 'Literal[value=/^(inferred_tolerance_default|inferred_tolerance_multiplier|infer_tolerance_from_cost)$/]',
    message: kernel('the tolerance'),
  },
  // balance check: a magnitude or a tolerance compared, a fraction as a fixed tolerance
  {
    selector: `BinaryExpression[operator=${ordering}] > CallExpression[callee.property.name='abs']`,
    message: kernel('the balance check'),
  },
  {
    selector: `BinaryExpression[operator=${ordering}] > Identifier[name=/^(tol|eps|epsilon)$|toleran/i]`,
    message: kernel('the balance check'),
  },
  {
    selector: `BinaryExpression[operator=${ordering}] > MemberExpression[property.name=/^(tol|eps|epsilon)$|toleran/i]`,
    message: kernel('the balance check'),
  },
  {
    selector: `BinaryExpression[operator=${ordering}] > Literal[value>0][value<1]`,
    message: kernel('the balance check'),
  },
  {
    selector:
      "CallExpression[callee.property.name=/^(lt|lte|gt|gte|lessThan|lessThanOrEqualTo|greaterThan|greaterThanOrEqualTo|cmp|comparedTo)$/][callee.object.callee.property.name='abs']",
    message: kernel('the balance check'),
  },
  // number parsing: a regex for digits and a point, grouping removed by hand
  {
    selector: String.raw`Literal[regex.pattern=/[\\][.]|[[][^\]]*[.][^\]]*[\]]/][regex.pattern=/[\\]d|0-9/]`,
    message: kernel('number parsing'),
  },
  {
    selector: "CallExpression[callee.property.name=/^replace(All)?$/][arguments.0.value=',']",
    message: kernel('number parsing'),
  },
  // S0104 verifier round 1 (F6): the decimal.js forms the planned tolerance indicator (L3-09) would be written in
  {
    selector: String.raw`CallExpression[callee.property.name=/^replace(All)?$/][arguments.0.regex.pattern=/^[[]?,[\]]?[+]?$/]`,
    message: kernel('number parsing'),
  },
  {
    selector:
      "CallExpression[callee.property.name='pow'][callee.object.type='NewExpression'][callee.object.arguments.0.value=10]:not([arguments.0.type='Literal'])",
    message: kernel('the tolerance'),
  },
  {
    selector: "CallExpression[callee.property.name='pow'][arguments.0.value=10]:not([arguments.1.type='Literal'])",
    message: kernel('the tolerance'),
  },
  {
    selector:
      ':matches(UnaryExpression, BinaryExpression, CallExpression[callee.property.name=/^(pow|shiftedBy|times|mul|div|toDecimalPlaces|toDP)$/]) > CallExpression[callee.property.name=/^(decimalPlaces|dp)$/]',
    message: kernel('the tolerance'),
  },
  {
    selector:
      "CallExpression[callee.property.name=/^(isZero|eq|equals)$/][callee.object.callee.property.name='reduce']",
    message: kernel('the balance check'),
  },
  {
    selector: "BinaryExpression[operator=/^[!=]==?$/] > CallExpression[callee.property.name='reduce']",
    message: kernel('the balance check'),
  },
  {
    selector: String.raw`Literal[regex.pattern=/^\^?([[]A-Z[^\]a-z]*[\]][*+?]?)+[$]?$/]`,
    message: kernel('the currency grammar'),
  },
  { selector: `Property[key.name=${roots}]`, message: kernel('account kinds') },
  { selector: `Property[key.value=${roots}]`, message: kernel('account kinds') },
  { selector: `Property[value.value=${roots}]`, message: kernel('account kinds') },
  { selector: `TSEnumMember[initializer.value=${roots}]`, message: kernel('account kinds') },
  // S0222 (BL-0250; ADR-0023): number formatting has one home in the frontend, src/domain/format.ts (`@concept
  // number-format`); elsewhere a platform number formatter is refused, by name and through any object
  // (`globalThis.Intl.NumberFormat`), and so are `toLocaleString`, `toPrecision` and `toExponential`, read by name or
  // by a literal key, called or not (`Number.prototype.toLocaleString.call(n)` included; S0222 verifier F2). Stated
  // limits (left to review): `const { NumberFormat } = Intl` and other destructuring, a key held in a variable,
  // `Reflect.get`, `Intl.PluralRules`/`Intl.Segmenter` (not formatters of numbers), and `String(n)` of a number.
  { selector: "MemberExpression[property.name='NumberFormat']", message: numberFormat },
  { selector: "MemberExpression[property.value='NumberFormat']", message: numberFormat },
  { selector: `MemberExpression[property.name=${platformFormatters}]`, message: numberFormat },
  { selector: `MemberExpression[property.value=${platformFormatters}]`, message: numberFormat },
]
// BL-1048 (G2 broad review R-61): times have one format, src/domain/dates.ts (`localMinute`, `localClock`, through
// Temporal in the app's time zone port); the computer's locale formatters of dates and times are refused outside
// src/platform (where the system's zone is read), by name or by a literal key. Stated limits as numberFormat's.
// S1041 verifier V3: also `Intl.RelativeTimeFormat`, and either taken out of `Intl` by destructuring.
// BL-1048 (S1041 verifier V2): the clipboard has one route, `components/app/clipboard.ts` over `platform/clipboard.ts`;
// `navigator.clipboard` (by name or a literal key) is refused outside src/platform.
const oneWaySyntax = [
  { selector: 'MemberExpression[property.name=/^(DateTimeFormat|RelativeTimeFormat)$/]', message: timeFormat },
  { selector: 'MemberExpression[property.value=/^(DateTimeFormat|RelativeTimeFormat)$/]', message: timeFormat },
  {
    selector:
      "VariableDeclarator[init.name='Intl'] > ObjectPattern > Property[key.name=/^(DateTimeFormat|RelativeTimeFormat)$/]",
    message: timeFormat,
  },
  { selector: "MemberExpression[property.name='clipboard']", message: oneClipboard },
  { selector: "MemberExpression[property.value='clipboard']", message: oneClipboard },
  { selector: `MemberExpression[property.name=${localeTimes}]`, message: timeFormat },
  { selector: `MemberExpression[property.value=${localeTimes}]`, message: timeFormat },
]
// L2-06 (S0166): src/api is the only code that talks HTTP (ARCHITECTURE.md §3.1, §6.4): elsewhere in src the
// network globals are refused, by name and through globalThis, window or self, and so is the HTTP client package.
// By syntax (S0166 verifier F4): a network name read as a property of anything (`document.defaultView.fetch`,
// `window.parent.WebSocket`), `sendBeacon`, and a dynamic `import('openapi-fetch')`.
// Stated limits (left to review): an alias made in src/api and exported, a property read through a key held in a
// variable or `Reflect.get(globalThis, 'fetch')` (a literal `window['fetch']` is refused), a network name taken by
// destructuring from an object other than globalThis, window or self (`const { sendBeacon } = navigator`; S0166
// round 2, V2-2), and a network API by another name (`<img src>`, a form).
const network = 'L2-06: only src/api talks HTTP; call it through src/api'
const networkNames = ['fetch', 'XMLHttpRequest', 'EventSource', 'WebSocket']
const networkGlobals = networkNames.map((name) => ({ name, message: network }))
const networkProperties = ['globalThis', 'window', 'self'].flatMap((object) =>
  networkNames.map((property) => ({ object, property, message: network })),
)
const networkSyntax = [
  {
    selector: `MemberExpression[computed=false][property.name=/^(${[...networkNames, 'sendBeacon'].join('|')})$/]`,
    message: network,
  },
  { selector: "ImportExpression[source.value='openapi-fetch']", message: network },
]
// L9-02 (S0197, ADR-0035): one confirmation pattern, `useConfirm` and its one `ConfirmHost`; the browser's own blocking
// dialogs (no safe focus, no styling, no keyboard rules of ours) are refused in src, by name and through globalThis,
// window or self, and by syntax through any window reference: `parent`, `top`, `opener`, `frames[i]` (bare or as a
// property: `window.top`, `globalThis.window`, `window.window`, `document.defaultView`), also behind `?.` or a
// TypeScript `!` (S0197 verifier V2). Stated limits (left to review): a property read through a key held in a
// variable, a window reference held in a variable (`const w = window.top; w.confirm()`), an alias made in a component
// layer and exported, `Reflect.get(window, 'confirm')`, and (S0197 round 2, F3) a computed key on another window
// (`window.top?.['confirm']`, `parent['alert']`), a window behind a cast (`(window.top as Window).confirm`), a name
// taken by destructuring from another window (`const { confirm } = window.parent`). A local `confirm` (what
// `useConfirm()` returns) is not the global and passes, and so does a field of that name on an object whose name is
// not a window's (`offer.confirm`); a field on an object or property named like one is refused (`node.parent.confirm()`,
// `tree.top.alert()`: a false positive, BL-0351).
const nativeDialog = 'L9-02: ask through useConfirm (components/app); no native confirm, alert or prompt'
const nativeDialogNames = ['confirm', 'alert', 'prompt']
const nativeDialogGlobals = nativeDialogNames.map((name) => ({ name, message: nativeDialog }))
const nativeDialogProperties = ['globalThis', 'window', 'self'].flatMap((object) =>
  nativeDialogNames.map((property) => ({ object, property, message: nativeDialog })),
)
const dialogMember = `MemberExpression[property.name=/^(${nativeDialogNames.join('|')})$/]`
const windowNames = '/^(parent|top|opener|frames|window|globalThis|self|defaultView)$/'
const nativeDialogSyntax = [
  `${dialogMember}[object.name=${windowNames}]`,
  `${dialogMember}[object.property.name=${windowNames}]`,
  `${dialogMember}[object.computed=true][object.object.name=${windowNames}]`,
  `${dialogMember}[object.computed=true][object.object.property.name=${windowNames}]`,
  `${dialogMember}[object.type='TSNonNullExpression'][object.expression.name=${windowNames}]`,
  `${dialogMember}[object.type='TSNonNullExpression'][object.expression.property.name=${windowNames}]`,
].map((selector) => ({ selector, message: nativeDialog }))
// L9-04 (S0197, ADR-0035): one dialog shell. Outside components/ui and components/app nothing opens a dialog of its own:
// the vendored dialog and Reka's dialog parts are refused, so a dialog is ConfirmDialog (through useConfirm) or
// DialogShell. Popovers are not dialogs here and stay allowed. Stated limits (left to review): a dialog made by hand
// (a div with role="dialog", a native <dialog>), and a deep import of Reka's own files. A dynamic `import('reka-ui')`
// is refused by syntax outside the component layers (S0197 verifier V2), whatever part it is for; one written as a
// template literal (import(`reka-ui`)) is not (S0197 round 2, F3, left to review).
const oneDialogShell = 'L9-04: use DialogShell or useConfirm (components/app), not the dialog parts'
const dialogImports = [
  { group: ['**/components/ui/dialog', '**/components/ui/dialog/**'], message: oneDialogShell },
  { group: ['reka-ui'], importNamePattern: '^(Alert)?Dialog', message: oneDialogShell },
]
const dialogSyntax = [{ selector: "ImportExpression[source.value='reka-ui']", message: oneDialogShell }]
// L2-03, INV-10 (S0166): the one QueryClient is made by src/app/queryClient.ts with its declared bound (gcTime and
// a cap on cached queries); elsewhere its classes are refused, and nowhere may a query or a client switch its
// garbage collection off. Stated limit (left to review): an Infinity held in a variable or computed (`1 / 0`).
const cacheBound = 'L2-03, INV-10: every cached query has a bound; gcTime is never Infinity'
const unboundedCache = [
  { selector: "Property[key.name='gcTime'][value.name='Infinity']", message: cacheBound },
  {
    selector: "Property[key.name='gcTime'] > MemberExpression[property.name='POSITIVE_INFINITY']",
    message: cacheBound,
  },
  { selector: "Property[key.name='gcTime'] > UnaryExpression > Identifier[name='Infinity']", message: cacheBound },
]
// L9-17 (S0169, ADR-0035): Lucide (`@lucide/vue`) is the one icon set; the names a copied snippet brings are refused.
const oneIconSet = 'L9-17: icons come from @lucide/vue only (ADR-0035)'
const restrictedImports = (apiAllowed, cacheAllowed, dialogsAllowed = false) => [
  'error',
  {
    patterns: [
      { group: ['@heroicons/*', 'lucide-vue-next', 'lucide-vue-next/*'], message: oneIconSet },
      ...(dialogsAllowed ? [] : dialogImports),
    ],
    paths: [
      ...(apiAllowed ? [] : [{ name: 'openapi-fetch', message: network }]),
      ...(cacheAllowed
        ? []
        : [
            {
              name: '@tanstack/vue-query',
              importNames: ['QueryClient', 'QueryCache', 'MutationCache', 'VueQueryPlugin'],
              message: 'L2-03, INV-10: the one QueryClient is src/app/queryClient.ts',
              allowTypeImports: true,
            },
          ]),
    ],
  },
]
// BL-1138 (S1048; the dependency review's T11): whether a party is an outside AI app over MCP (`kind: 'agent'`: its
// name as claimed, its key, its Undo chain) is `isAiApp` in components/app/party.ts; elsewhere the text 'agent' is
// refused where it would be compared (`===`, `!==`, `==`, `!=`, a `case`, `Object.is`, `startsWith`/`endsWith`), listed
// (an array: `['agent'].includes(k)`, `new Set(['agent']).has(k)`) or named (`const AGENT = 'agent'`), in script and
// template and in every folder of src (S1048 verifier F2: src/api and src/platform too), so the built-in assistant is
// never read as one by a new check, nor an AI app missed. Stated limits (left to review): the text built at run time
// or taken from another module's export, a lookup keyed by kind (`{ agent: true }[p.kind]`), and a test of the other
// two kinds (`p.kind !== 'window' && p.kind !== 'assistant'`; those words stay, they choose words and filter values).
const callerKind = 'BL-1138: an outside AI app is isAiApp (components/app/party.ts); compare no kind with agent'
const oneCallerKind = [
  { selector: "BinaryExpression[operator=/^[!=]==?$/] > Literal[value='agent']", message: callerKind },
  {
    selector:
      "BinaryExpression[operator=/^[!=]==?$/] > TemplateLiteral[expressions.length=0][quasis.0.value.cooked='agent']",
    message: callerKind,
  },
  { selector: "SwitchCase > Literal.test[value='agent']", message: callerKind },
  {
    selector: "CallExpression[callee.object.name='Object'][callee.property.name='is'] > Literal[value='agent']",
    message: callerKind,
  },
  {
    selector: "CallExpression[callee.property.name=/^(startsWith|endsWith)$/] > Literal[value='agent']",
    message: callerKind,
  },
  { selector: "ArrayExpression > Literal[value='agent']", message: callerKind },
  { selector: "VariableDeclarator > Literal.init[value='agent']", message: callerKind },
]
// The INV-06/INV-07/EP-23 bans inside Vue templates, where display formatting happens.
const templateBans = [
  ...systemTime,
  ...oneCallerKind,
  {
    selector: "CallExpression[callee.property.name='toFixed']",
    message: 'INV-06: format money through src/domain',
  },
  // INV-07 (S0092): templates may not name the Date class (a field `row.Date` is not it), nor format now;
  // INV-06: nor parse money as a float.
  {
    selector: "Identifier[name='Date']:not(MemberExpression[computed=false] > Identifier.property)",
    message: today,
  },
  clockByFormat,
  ...kernelConcepts,
  {
    selector: "Identifier[name='parseFloat']:not(MemberExpression[computed=false] > Identifier.property)",
    message: floatParse,
  },
]
// L9-16 (S0169, ADR-0035; verifier rounds 1 F4 and 2 F6, F8): buttons and fields come from the primitives; only
// components/ui (the vendored shadcn-vue copies) and components/app draw the raw elements, written in lower or upper
// case (`<Button>` and `<Input>` are the primitives), or make them through `as`/`is` (Reka's Primitive,
// <component>: a static value, a bound literal, or a branch of a bound ternary) or `h()`. <table> and confirm() join
// with their primitives. Stated limits (left to review): a tag computed at run time (`:is="tag"`, `h(tag)`), a
// template-literal tag (`` :is="`button`" ``), a `v-bind` object (`v-bind="{ is: 'input' }"`), a namespace or
// aliased `h` (`Vue.h(...)`, `import { h as el }`), a bound literal inside a logical or cast expression
// (`:is="a || 'button'"`, `:is="a ?? 'input'"`, `:is="('button' as const)"`; S0169 quick check F9), and `createVNode`
// or JSX, which src/ does not use. An unimported mixed-case tag (`<Button>` with no import, `<bUTTON>`) would render a
// native element (Vue falls back to the name and HTML lower-cases it); it is refused by vue-tsc's `strictTemplates`
// (pinned in tests/unit/gates.test.ts), not by this rule.
const rawElement = 'L9-16: use the Button or Input primitive (components/ui, components/app)'
const rawTag = '/^(button|input|BUTTON|INPUT)$/'
const boundAsIs =
  "VAttribute[directive=true][key.name.name='bind'][key.argument.name=/^(as|is)$/] > VExpressionContainer"
const rawElementTemplate = [
  { selector: `VElement[rawName=${rawTag}]`, message: rawElement },
  {
    selector: 'VAttribute[directive=false][key.name=/^(as|is)$/][value.value=/^(button|input)$/i]',
    message: rawElement,
  },
  { selector: `${boundAsIs} > Literal[value=/^(button|input)$/i]`, message: rawElement },
  {
    selector: `${boundAsIs} ConditionalExpression > Literal.consequent[value=/^(button|input)$/i]`,
    message: rawElement,
  },
  {
    selector: `${boundAsIs} ConditionalExpression > Literal.alternate[value=/^(button|input)$/i]`,
    message: rawElement,
  },
]
// L9-05 (S0200, ADR-0035's IconButton "label required"): an icon-only button is the IconButton primitive (a required,
// non-blank name, its shortcut in the name, a tooltip). Outside components/ui and components/app the vendored Button
// at an icon size is refused: `size` written as `icon…`; bound to a literal, a template literal or a branch of a
// ternary that starts with `icon`; or a `size` key in a `v-bind` object. Stated limits (left to review): a size held in
// a variable or computed (`:size="s"`), a ternary or a template literal as a `v-bind` object's `size`
// (`v-bind="{ size: a ? 'icon' : 'sm' }"`; S0200 verifier R2-5), a Button imported under another name, and an icon-only
// button drawn at a text size with no visible text.
const iconButton = 'L9-05: use IconButton (components/app) for an icon-only button'
const buttonAttr = "VElement[rawName='Button'] > VStartTag > VAttribute"
const sizeBinding = `${buttonAttr}[directive=true][key.argument.name='size'] > VExpressionContainer`
const vBindObject = `${buttonAttr}[directive=true][key.name.name='bind'][key.argument=null] > VExpressionContainer`
const iconButtonTemplate = [
  { selector: `${buttonAttr}[directive=false][key.name='size'][value.value=/^icon/]`, message: iconButton },
  { selector: `${sizeBinding} Literal[value=/^icon/]`, message: iconButton },
  { selector: `${sizeBinding} TemplateElement[value.raw=/^icon/]`, message: iconButton },
  { selector: `${vBindObject} Property[key.name='size'] > Literal[value=/^icon/]`, message: iconButton },
  { selector: `${vBindObject} Property[key.value='size'] > Literal[value=/^icon/]`, message: iconButton },
]
const rawElementScript = [
  { selector: "CallExpression[callee.name='h'][arguments.0.value=/^(button|input)$/i]", message: rawElement },
]
// The syntax bans of app code (the src/** block below), without the raw-element ban.
// BL-1043 (S1057; owner, 2026-12-29: "a lint stops ad-hoc refreshes"): after a write the screens are refreshed by the
// one `afterWrite` (src/api/afterWrite.ts) and the version tracker (src/app); a feature, a component or the catalog
// never invalidates, re-reads or resets the cache by hand, nor re-reads one query (`.refetch()`, verifier round 1, F3)
// except in a user's own Try again (`retryFiles` below). A computed name written as a literal (`c['refetchQueries']`)
// is refused too. Stated limits: a name computed from a variable (`c[name]()`) is not seen, and neither is a call in a
// template expression (today each is a Try again or Retry handler).
const cacheRefreshes = /^(invalidateQueries|refetchQueries|resetQueries)$/
const refreshMessage = 'BL-1043: refresh after a write through afterWrite (src/api/afterWrite.ts), never by hand'
const oneRefetch = {
  selector: "CallExpression[callee.property.name='refetch']",
  message: 'BL-1043: a query is read again by afterWrite or the version tracker; a Try again is on the retry list',
}
const oneRefresh = [
  { selector: `CallExpression[callee.property.name=${String(cacheRefreshes)}]`, message: refreshMessage },
  { selector: `CallExpression[callee.property.value=${String(cacheRefreshes)}]`, message: refreshMessage },
  { selector: "CallExpression[callee.property.value='refetch']", message: oneRefetch.message },
  oneRefetch,
]
// The script calls of `.refetch()` that are a user's own Try again or Retry (each named, BL-1043).
const retryFiles = [
  'src/components/app/useQueryState.ts', // QueryState's Try again and the stale strip's
  'src/components/app/accounts/AccountCombobox.vue', // its Try again, and opening the field after a failed read
  'src/features/activity/useActivityAlerts.ts', // the band's Retry after a failed read
]
const appSyntax = [
  ...oneRefresh,
  ...systemTime,
  ...appClock,
  ...kernelConcepts,
  ...oneWaySyntax,
  ...oneCallerKind,
  ...unboundedCache,
  ...networkSyntax,
  ...nativeDialogSyntax,
]
// Our own rules, one plugin (a flat config may name a plugin twice only as the same object).
const ft = { rules: { ...rawColours.rules, ...keysPlugin.rules, ...capPlugin.rules } }
const srcFiles = ['src/**/*.{ts,mts,cts,tsx,js,mjs,cjs,jsx,vue}']

const appProperties = [
  { property: 'toFixed', message: 'INV-06: format money through src/domain' },
  { object: 'globalThis', property: 'Date', message: today },
  { object: 'window', property: 'Date', message: today },
  { object: 'self', property: 'Date', message: today },
  { property: 'Now', message: today },
  { object: 'Number', property: 'parseFloat', message: floatParse },
]
const srcTests = ['src/**/*.{test,spec}.{ts,mts,cts,tsx,js,mjs,cjs,jsx}']
const testFiles = ['tests/**/*.ts', 'src/**/*.test.ts', 'src/**/*.spec.ts']

// INV-18 (S0271): e2e runs axe only through `checkA11y` (e2e/harness/fixtures.ts); the axe packages, by any import
const axeEntry = 'INV-18: run axe through checkA11y from e2e/harness/fixtures'
const axeModule = String.raw`/^(@axe-core\/playwright|axe-core)(\/|$)/`

export default tseslint.config(
  { ignores: ['dist/**', 'playwright-report/**', 'test-results/**'] },
  ...tseslint.configs.strictTypeChecked,
  ...pluginVue.configs['flat/recommended'],
  ...vueA11y.configs['flat/recommended'],
  // prettier owns formatting: the presets' layout rules (vue/max-attributes-per-line and the like) are off, or
  // `eslint --fix` and `prettier --write` undo each other (S0032). Our own rules below are not formatting rules.
  prettierOff,
  {
    languageOptions: {
      globals: globals.browser,
      parserOptions: {
        parser: tseslint.parser,
        projectService: true,
        extraFileExtensions: ['.vue'],
        tsconfigRootDir: import.meta.dirname,
      },
    },
  },
  {
    files: ['**/*.js', '**/*.mjs'],
    ...tseslint.configs.disableTypeChecked,
  },
  {
    // Build tooling run by Node (frontend/CLAUDE.md: frontend/scripts/, .mjs; S0046: the API type generator).
    files: ['scripts/**/*.mjs'],
    languageOptions: { globals: globals.node },
  },
  // INV-12: the layer map (eslint.boundaries.js).
  ...boundaries,
  {
    rules: {
      // INV-07: there is no UTC or system "today"; dates come from src/domain (Temporal).
      'no-restricted-syntax': ['error', ...systemTime],
      // INV-06: money is never a float string.
      'no-restricted-properties': [
        'error',
        { property: 'toFixed', message: 'INV-06: format money through src/domain' },
      ],
      // The same bans inside Vue templates, where display formatting happens.
      'vue/no-restricted-syntax': ['error', ...templateBans],
      // INV-18 (S0170): the vendored checkbox (a Reka button with role="checkbox") is a form control, so a label
      // around it with a matching `for` passes; the rule's own requirement (nesting and `for`) is unchanged. The
      // vendored Input already counts, by its name.
      'vuejs-accessibility/label-has-for': ['error', { controlComponents: ['Checkbox'] }],
    },
  },
  {
    // INV-06, INV-07 (S0092, BL-0006, BL-0007): in app code the Date class itself is refused, so no alias of it
    // (`const D = Date; new D()`) can read the system clock; only src/platform, the clock adapter's home, names it
    // (the system-clock forms above stay refused there too). Temporal's system clock (`.Now`) and float parsing of
    // money are refused with it. Later config replaces a rule's options, so the toFixed ban is repeated.
    files: srcFiles,
    ignores: ['src/platform/**'],
    rules: {
      'no-restricted-syntax': ['error', ...appSyntax, ...rawElementScript, ...dialogSyntax],
      'no-restricted-globals': [
        'error',
        { name: 'Date', message: today },
        { name: 'parseFloat', message: floatParse },
        ...networkGlobals,
        ...nativeDialogGlobals,
      ],
      'no-restricted-properties': ['error', ...appProperties, ...networkProperties, ...nativeDialogProperties],
      '@typescript-eslint/no-restricted-imports': restrictedImports(false, false),
    },
  },
  {
    // L9-16 (S0169 verifier round 2 F8): the two primitive layers may make the raw elements with h() too; the other
    // app-code syntax bans stay (later config replaces a rule's options, so they are repeated).
    // L9-04 (S0197): they are also the two layers that may use the dialog parts.
    files: ['src/components/ui/**', 'src/components/app/**'],
    rules: {
      'no-restricted-syntax': ['error', ...appSyntax],
      '@typescript-eslint/no-restricted-imports': restrictedImports(false, false, true),
    },
  },
  {
    // BL-1043 (S1057): src/app holds the version tracker, the switch's, quit's and focus check's own reads, so it may
    // refresh the cache; the other bans stay (later config replaces a rule's options, so they are repeated).
    files: ['src/app/**/*.{ts,mts,cts,tsx,js,mjs,cjs,jsx,vue}'],
    rules: {
      'no-restricted-syntax': [
        'error',
        ...appSyntax.filter((ban) => !oneRefresh.includes(ban)),
        ...rawElementScript,
        ...dialogSyntax,
      ],
    },
  },
  {
    // BL-1043 (S1057): the user's own Try again may re-read its query (`retryFiles`); every other ban stays (later
    // config replaces a rule's options, so they are repeated, each file with its layer's list).
    files: retryFiles.filter((f) => f.startsWith('src/components/')),
    rules: { 'no-restricted-syntax': ['error', ...appSyntax.filter((ban) => ban !== oneRefetch)] },
  },
  {
    files: retryFiles.filter((f) => !f.startsWith('src/components/')),
    rules: {
      'no-restricted-syntax': [
        'error',
        ...appSyntax.filter((ban) => ban !== oneRefetch),
        ...rawElementScript,
        ...dialogSyntax,
      ],
    },
  },
  {
    // BL-1138 (S1048): party.ts is the one reader of the kind 'agent' (`isAiApp`); the other bans stay.
    files: ['src/components/app/party.ts'],
    rules: { 'no-restricted-syntax': ['error', ...appSyntax.filter((ban) => !oneCallerKind.includes(ban))] },
  },
  {
    // L2-06 (S0166): src/api may talk HTTP; the INV-06/INV-07 bans above are repeated (later config replaces options).
    files: ['src/api/**/*.{ts,mts,cts,tsx,js,mjs,cjs,jsx,vue}'],
    rules: {
      'no-restricted-syntax': [
        'error',
        ...systemTime,
        ...appClock,
        ...kernelConcepts,
        ...unboundedCache,
        ...oneCallerKind,
        ...nativeDialogSyntax,
        ...dialogSyntax,
      ],
      'no-restricted-globals': [
        'error',
        { name: 'Date', message: today },
        { name: 'parseFloat', message: floatParse },
        ...nativeDialogGlobals,
      ],
      'no-restricted-properties': ['error', ...appProperties, ...nativeDialogProperties],
      '@typescript-eslint/no-restricted-imports': restrictedImports(true, false),
    },
  },
  {
    // L9-16: the raw-element ban (rawElementTemplate above), and L9-05's icon-size Button ban (S0200); later config
    // replaces options, so the template bans are repeated.
    files: ['src/**/*.vue'],
    ignores: ['src/components/ui/**', 'src/components/app/**'],
    rules: { 'vue/no-restricted-syntax': ['error', ...templateBans, ...rawElementTemplate, ...iconButtonTemplate] },
  },
  {
    // L9-06 (S0200): the field primitive's label wraps a <slot> (the form's control); the rule's own option for that
    // case counts the slot as the nested control, in this one file only, and the label still needs its `for`. That
    // the slotted control is the label's (`for` = `id`, `control.labels`) is pinned by tests/unit/components/field.test.ts.
    files: ['src/components/app/FormField.vue'],
    rules: {
      'vuejs-accessibility/label-has-for': ['error', { controlComponents: ['Checkbox'], allowChildren: true }],
    },
  },
  {
    // ADR-0035, amendment of 2026-11-28 (owner: "Patch + record (Recommended)"): the vendored copies keep
    // shadcn-vue's names and optional props; only these two style rules are off there (tests/unit/gates.test.ts).
    files: ['src/components/ui/**'],
    rules: { 'vue/multi-word-component-names': 'off', 'vue/require-default-prop': 'off' },
  },
  {
    // S0170 (ADR-0035 amendment of 2026-11-28): the look has one source, src/app/theme.css; elsewhere in src a raw
    // colour or a Tailwind palette class is refused (scripts/raw-colours.mjs, with its stated limits). The vendored
    // copies are the CLI's bytes and keep shadcn-vue's own classes (`text-white` on the destructive button).
    files: srcFiles,
    ignores: ['src/components/ui/**'],
    plugins: { ft },
    rules: { 'ft/no-raw-colour': 'error' },
  },
  {
    // ADR-0075 (S0295, BL-0508): every key goes through the key registry; only its files read keys and write chords
    // (scripts/keys-rule.mjs, with its stated limits). A widget's own WAI-ARIA keys are marked native on their line.
    files: srcFiles,
    ignores: REGISTRY_FILES,
    plugins: { ft },
    rules: { 'ft/keys-through-registry': 'error' },
  },
  {
    // BL-1048 (G2 broad review R-58): one key listener; a page's keys go through usePageKeys (scripts/keys-rule.mjs)
    files: srcFiles,
    ignores: LISTENER_FILES,
    plugins: { ft },
    rules: { 'ft/one-key-listener': 'error' },
  },
  {
    // L2-03 (S0166): the home of the one QueryClient.
    files: ['src/app/queryClient.ts'],
    rules: { '@typescript-eslint/no-restricted-imports': restrictedImports(false, true) },
  },
  {
    // INV-24 (S0030): every e2e file but the harness's own fixtures module (and the nested self-test's config) takes
    // `test` and `expect` from the acceptance harness, so every flow runs against its own sidecar with the request
    // guard, the frozen clock and the hard failures armed, and no helper can hand out an unguarded `test`.
    files: ['e2e/**/*.ts'],
    ignores: ['e2e/harness/fixtures.ts', 'e2e/harness/selftest/playwright.config.ts'],
    rules: {
      '@typescript-eslint/no-restricted-imports': [
        'error',
        {
          paths: [
            {
              name: '@playwright/test',
              message: 'INV-24: import test and expect from e2e/harness/fixtures (types may come from here)',
              allowTypeImports: true,
            },
            // S0271 (BL-0478): one axe entry, which waits for resting colours and measures again if one moved
            { name: '@axe-core/playwright', message: axeEntry },
            { name: 'axe-core', message: axeEntry },
          ],
          patterns: [{ group: ['@axe-core/*', 'axe-core/*'], message: axeEntry }],
        },
      ],
      // S0271 fix round 1 (F3): nor a dynamic import or a require of either (a computed name is left to review)
      'no-restricted-syntax': [
        'error',
        ...systemTime,
        { selector: `ImportExpression[source.value=${axeModule}]`, message: axeEntry },
        { selector: `CallExpression[arguments.0.value=${axeModule}]`, message: axeEntry },
      ],
    },
  },
  {
    // INV-24 (S0030): specs do not open their own browser contexts or pages (the guard arms those it sees, but a
    // spec has no reason to); the harness's self-test opens them on purpose to prove the guard. Later config
    // replaces a rule's options, so the INV-06 ban is repeated.
    files: ['e2e/**/*.ts'],
    ignores: ['e2e/harness.spec.ts', 'e2e/harness/fixtures.ts'],
    rules: {
      'no-restricted-properties': [
        'error',
        { property: 'toFixed', message: 'INV-06: format money through src/domain' },
        { object: 'browser', property: 'newContext', message: 'INV-24: use the `context` fixture' },
        { object: 'browser', property: 'newPage', message: 'INV-24: use the `page` fixture or context.newPage()' },
      ],
    },
  },
  {
    // Later config replaces a rule's options, so the INV-07 bans are repeated here with the stub bans.
    files: testFiles,
    rules: { 'no-restricted-syntax': ['error', ...systemTime, ...stubsByName, ...deferredAssertions] },
  },
  {
    // EP-23 (S0104 verifier F5): every file under src, whatever its suffix, src/platform and src's own tests
    // included, gets the kernel bans. Later config replaces a rule's options, so each block repeats what it keeps.
    files: ['src/platform/**/*.{ts,mts,cts,tsx,js,mjs,cjs,jsx,vue}'],
    rules: {
      'no-restricted-syntax': [
        'error',
        ...systemTime,
        ...kernelConcepts,
        ...unboundedCache,
        ...networkSyntax,
        ...oneCallerKind,
        ...nativeDialogSyntax,
        ...dialogSyntax,
      ],
      // L2-06, L2-03 (S0166): src/platform may name Date, but neither talk HTTP nor make a QueryClient; nor open a
      // native dialog (L9-02, S0197).
      'no-restricted-globals': ['error', ...networkGlobals, ...nativeDialogGlobals],
      'no-restricted-properties': [
        'error',
        { property: 'toFixed', message: 'INV-06: format money through src/domain' },
        ...networkProperties,
        ...nativeDialogProperties,
      ],
      '@typescript-eslint/no-restricted-imports': restrictedImports(false, false),
    },
  },
  {
    // IMP-0101 (owner, 2026-12-02: "One clock file (Recommended)"): EP-10's Clock, the one file that may read the system
    // instant (`Date.now()`); a date of now and every other clock form stay refused there (later config replaces
    // options, so the platform block's bans are repeated).
    files: ['src/platform/clock.ts'],
    rules: {
      'no-restricted-syntax': [
        'error',
        ...systemTime.filter(
          (s) => s.selector !== "CallExpression[callee.object.name='Date'][callee.property.name='now']",
        ),
        ...kernelConcepts,
        ...unboundedCache,
        ...networkSyntax,
        ...oneCallerKind,
        ...nativeDialogSyntax,
        ...dialogSyntax,
      ],
      // S0207 verifier F6: Temporal's system clock too (IMP-0101 allows `Date.now()` only)
      'no-restricted-properties': [
        'error',
        { property: 'toFixed', message: 'INV-06: format money through src/domain' },
        { property: 'Now', message: today },
        ...networkProperties,
        ...nativeDialogProperties,
      ],
    },
  },
  {
    // S0222 (BL-0250): the two homes of the frontend's number concepts. src/domain/money.ts reads the wire's Money
    // (`@concept number-parsing`) and src/domain/format.ts writes numbers for display (`@concept number-format`); each
    // is let off its own concept's bans only (later config replaces options, so the src block's bans are repeated).
    files: ['src/domain/money.ts'],
    rules: {
      'no-restricted-syntax': [
        'error',
        ...appSyntax.filter((s) => s.message !== kernel('number parsing')),
        ...rawElementScript,
        ...dialogSyntax,
      ],
    },
  },
  {
    files: ['src/domain/format.ts'],
    rules: {
      'no-restricted-syntax': [
        'error',
        ...appSyntax.filter((s) => s.message !== numberFormat),
        ...rawElementScript,
        ...dialogSyntax,
      ],
    },
  },
  // INV-12 (S1049, BL-1046; R-24, C-7): a component's script (all its `<script>` blocks) holds its wiring, not its
  // logic: at most SCRIPT_CAP lines; the components over it when the cap came are held at their length
  // (`scripts/sfc-script-cap.mjs`), a list that only shrinks (tests/unit/sfcScriptCap.test.ts).
  {
    files: ['src/**/*.vue'],
    plugins: { ft },
    rules: { 'ft/sfc-script-cap': ['error', { max: SCRIPT_CAP }] },
  },
  ...Object.entries(SCRIPT_EXEMPT).map(([file, ceiling]) => ({
    files: [file],
    plugins: { ft },
    rules: { 'ft/sfc-script-cap': ['error', { max: ceiling }] },
  })),
  {
    files: srcTests,
    rules: {
      'no-restricted-syntax': [
        'error',
        ...systemTime,
        ...stubsByName,
        ...deferredAssertions,
        ...kernelConcepts,
        ...unboundedCache,
        ...networkSyntax,
      ],
    },
  },
)
