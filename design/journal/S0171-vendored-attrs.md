# S0171: Vendored components accept plain HTML attributes under the type gate (BL-0326)

## Brief
- **Goal:** a screen writes `<Button disabled aria-label="Back">` and `<Input type="search" id="q" placeholder="…">` as ordinary template attributes and `vue-tsc` (`strictTemplates`) accepts them. Every ARIA attribute (Vue's `AriaAttributes`) and `id`, `type`, `disabled`, `placeholder` are declared once in `frontend/src/app/vendored-ui.d.ts`, beside the copies' `data-*` names. The dev gallery's `v-bind` object workaround (S0170, TODO BL-0326) is removed.
- **Owner decision:** 2026-11-29, in session: "Declare once (Recommended)", option 1 of `design/inbox/answered/20261128-vendored-attrs-strict-templates.md`. It loosens a gate (rubric: "loosening any gate"), approved by that answer; kept to exactly the listed names and out of any batch (IMP-0072). BL-0327 and BL-0328 are out of scope.
- **Implements:** ADR-0035 and its amendment of 2026-11-28 (the `data-*` declaration, "only these names"), widened by a dated line in this slice; ARCHITECTURE.md §3.1 (the type gate).
- **Orient (2026-11-29):** no capability row (the type gate is tooling of the frontend, not a capability). ADR-0035's rejected alternatives (HeadlessUI with class strings, HeroIcons, free-text accounts, a segmented date field) are untouched. The note's options 2 (`fallthroughAttributes` plus typed wrappers) and 3 (`checkUnknownProps` off) are the rejected alternatives of this decision. Code: `src/app/vendored-ui.d.ts`, `src/app/gallery/GalleryPage.vue`, `tests/unit/gates.test.ts`, `tests/unit/components/ui.test.ts`. S0169 pinned the `data-*` names by the type gate alone (no test of its own); this slice adds the pin.
- **Invariants touched:** INV-18 / INV-33 (no change: the attributes reach the same root elements as before; nothing becomes mouse-only; the gallery's controls stay native buttons and inputs). EP-22 (the gate cannot be loosened silently): the declaration is pinned.
- **Keyboard-only flow (INV-33):** unchanged; the gallery's buttons and inputs are native elements reached by Tab, as before.
- **Kind:** product code (shipped), frontend; review row "other product code": verifier. No ledger write, no finance meaning; the bytes it protects: none (type checking only; the runtime output is unchanged).
- **Real setup / policy:** every screen of M2 passes these attributes; the policy is the owner's list. Family history: the vendored-types family had one round in S0169 (the `data-*` declaration, no finding).
- **Risk class / lane:** Low (no runtime change, a gate widening the owner chose) / light.
- **Acceptance tests** (fail on base ffcdcc6c as stated):
  - `tests/unit/components/fixtures/VendoredAttrs.vue`, checked by `pnpm typecheck` (tsconfig includes `tests`): must pass `<Button disabled aria-label aria-pressed>` and `<Input id type="search" placeholder aria-describedby aria-invalid disabled>` (on base: `vue-tsc` refuses `disabled` and `id`, TS2353); must refuse, each under a `@vue-expect-error` line, `<Button varient="ghost">`, `<Button title>` and `<Input name>` (an accepted case fails the gate as an unused directive).
  - `tests/unit/gates.test.ts` "[EP-22] the attributes the type gate accepts on every component": the declaration's code is exactly the reviewed one (fails on base), and each must-refuse case stays under its expect-error line.
  - `tests/unit/components/ui.test.ts` "[BL-0326] …": mounting the fixture puts the attributes on the root `<button>` and `<input>` (`@regression-guard`: Vue did this before too).
- **Expected doc impact:** ADR-0035 dated amendment line; ARCHITECTURE.md §3.1; `frontend/CLAUDE.md` (type gate line); `design/specs/visual-language.md` (Not built yet: BL-0326 removed); BL-0326 row `in-progress`. `components/ui/PATCHES.md` does not mention the declaration (it lists patches only): unchanged. No user docs.
- **Open questions:** none.

## Decisions
- **The HTML attributes are typed from Vue's own `InputHTMLAttributes`** (agent): `Pick<InputHTMLAttributes, 'id' | 'type' | 'disabled' | 'placeholder'>`, so `disabled` takes Vue's `Booleanish` and `type` Vue's input type union, like the elements themselves. On a component that declares one of these names as its own prop, the intersection keeps the component's narrower type.
- **The must-refuse cases live in a `.vue` fixture under `tests/`** (agent): a template is the only place `strictTemplates` checks attributes, and `@vue-expect-error` makes an accepted case fail the type gate. The vitest pin checks the declaration text and that each case still sits under its directive, so deleting a case with its directive is caught. The fixture is mounted by `ui.test.ts`, which keeps it in knip's reach.
- **A misspelt ARIA name is not a fixture case** (agent): `vue-tsc` refuses it, but lint's `vuejs-accessibility/aria-props` already refuses it in every template, and the fixture must pass lint.
- `export {}` dropped from the declaration file (agent): the type import makes it a module.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse, each with its must-not-pass test:
  - `vue-tsc` `strictTemplates` with the widened `AllowedComponentProps` (accepts the listed names on any component) → must-not-pass: `<Button varient="ghost">`, `<Button title>`, `<Input name>` in `fixtures/VendoredAttrs.vue`, each under `@vue-expect-error`.
  - The pin in `gates.test.ts` (refuses any change to the declaration's code, and a removed refusal case) → its own must-not-pass is the base commit's declaration (fails, checked) and a fixture with a case removed (fails the `findIndex` check).
- Self-mutation (manual, on the declaration; `scripts/mutants.py` not used, as the check guards no ledger data, finance, privacy or security): (1) adding `'title' | 'name'` to the picked names: `vue-tsc` fails with two unused directives; (2) an index signature `[k: string]: unknown`: all three directives unused. Both killed; the declaration restored and the gate green.
- Population: not claimed (the list is the owner's, not an inventory).
- Gates run before hand-off (from `frontend/`): `pnpm typecheck` green; `pnpm lint` green; `pnpm format:check` green; `pnpm test` 23 files, 473 passed, 9 expected fail; `pnpm knip` green (one pre-existing configuration hint on `.css`); `pnpm build` green. The acceptance suite is the coordinator's.
