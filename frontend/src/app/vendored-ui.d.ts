// Attributes `strictTemplates` accepts on every component without a patch to the vendored shadcn-vue copies
// (src/components/ui; ADR-0035, amendments of 2026-11-28 and 2026-11-29). Vue passes an attribute a component does
// not declare as a prop to its root element, so these reach the rendered element.
// - The data-* attributes the copies set (S0169; `dataInset`, the dropdown menu's, S0233). Vue camelizes an attribute passed to a component, so the component
//   form is camelCase.
// - Every ARIA attribute (Vue's own `AriaAttributes`, typed) and `id`, `type`, `disabled`, `placeholder` (BL-0326;
//   owner, 2026-11-29: "Declare once (Recommended)"), so a screen writes `<Button disabled aria-label="Back">`. The
//   four are `unknown`, so a component's own prop of the same name keeps its own type (Reka's
//   `placeholder?: DateValue`; owner, 2026-11-29: "Declare as unknown (Recommended)").
// - `onClick` (S0175; owner, 2026-11-29: "Accept onClick (Recommended)"), so a screen writes `<Button @click="…">`: Vue
//   passes the listener to the root element. It is the one listener listed; any other is refused. Typed to take any
//   arguments (`never[]`), so a component that emits its own `click` with another payload keeps its own type (S0175
//   verifier F3). Stated limits: a component that neither declares `click` nor passes its attributes to a clickable
//   root gets no type error for `@click`, and a handler with the wrong event type (a `KeyboardEvent` handler on a
//   vendored Button) is accepted (S0175 round 2, R2-F4); only tests show either.
// Only these names: any other attribute, or a misspelt prop, is still refused (tests/unit/components/fixtures/
// VendoredAttrs.vue, checked by `vue-tsc`; the list is pinned in tests/unit/gates.test.ts).
import type { AriaAttributes } from 'vue'

declare module 'vue' {
  interface AllowedComponentProps extends AriaAttributes {
    dataSlot?: string
    dataVariant?: unknown
    dataSize?: unknown
    dataInset?: unknown
    id?: unknown
    type?: unknown
    disabled?: unknown
    placeholder?: unknown
    onClick?: (...args: never[]) => unknown
  }
  interface HTMLAttributes {
    'data-slot'?: string
  }
}
