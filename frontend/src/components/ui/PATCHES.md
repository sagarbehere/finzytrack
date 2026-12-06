# Patches to the vendored copies

The files in this folder are what the shadcn-vue CLI writes (style `new-york-v4`, shadcn-vue 2.9.0: the registry items
of the `v2.9.0` tag), byte for byte, except the patches below. A patch exists only to make a copy pass our type gate
and keeps its behaviour; re-apply it whenever the component is copied again (ADR-0035, amendment of 2026-11-28).
How a copy is made (S0169): each file's `content` from the registry item
`apps/v4/public/r/styles/new-york-v4/<name>.json` in `unovue/shadcn-vue` at the release tag, written to
`<name>/<file>` here unchanged. The CLI writes the same bytes for these items (its only transform rewrites `@/`
imports, which they do not have); it is not configured here, since it needs a `@/` path alias, which our layer map
refuses. Prettier skips this folder, and ESLint turns off `vue/multi-word-component-names` and `vue/require-default-prop` here
only (`tests/unit/gates.test.ts`).

## input/Input.vue

`exactOptionalPropertyTypes` refuses an option that is present with the value `undefined`; VueUse's `useVModel`
options do not allow it. The default is passed only when the caller gave one, which is what an absent default means.

```diff
 const modelValue = useVModel(props, "modelValue", emits, {
   passive: true,
-  defaultValue: props.defaultValue,
+  ...(props.defaultValue === undefined ? {} : { defaultValue: props.defaultValue }),
 })
```

## checkbox/Checkbox.vue (S0170)

The same `exactOptionalPropertyTypes` rule: the forwarded props carry optional values that may be `undefined`, which
`CheckboxRoot`'s declared props do not allow. The object is bound unchanged; only its type is narrowed (a template
`as`), so the emitted handlers and every prop still reach the root.

```diff
   <CheckboxRoot
     v-slot="slotProps"
     data-slot="checkbox"
-    v-bind="forwarded"
+    v-bind="forwarded as CheckboxRootProps"
```

## dialog, popover, tooltip (S0175)

The same `exactOptionalPropertyTypes` rule, in every copy that binds forwarded props to a Reka part: the object is
bound unchanged, only its type is narrowed to the Reka part's own props (a template `as`), as in the checkbox.

| File | Line as written by the CLI | Patched |
|---|---|---|
| `dialog/DialogClose.vue`, `dialog/DialogTrigger.vue` | `v-bind="props"` | `v-bind="props as DialogCloseProps"`, `… as DialogTriggerProps` |
| `dialog/DialogTitle.vue`, `dialog/DialogDescription.vue` | `v-bind="forwardedProps"` | `… as DialogTitleProps`, `… as DialogDescriptionProps` |
| `dialog/DialogOverlay.vue` | `v-bind="delegatedProps"` | `v-bind="delegatedProps as DialogOverlayProps"` |
| `dialog/DialogContent.vue`, `dialog/DialogScrollContent.vue` | `v-bind="{ ...$attrs, ...forwarded }"` | `v-bind="{ ...$attrs, ...(forwarded as DialogContentProps) }"` |
| `popover/PopoverTrigger.vue`, `popover/PopoverAnchor.vue` | `v-bind="props"` | `… as PopoverTriggerProps`, `… as PopoverAnchorProps` |
| `popover/PopoverContent.vue` | `v-bind="{ ...$attrs, ...forwarded }"` | `v-bind="{ ...$attrs, ...(forwarded as PopoverContentProps) }"` |
| `tooltip/Tooltip.vue` | `v-bind="forwarded"` | `v-bind="forwarded as TooltipRootProps"` |
| `tooltip/TooltipTrigger.vue` | `v-bind="props"` | `v-bind="props as TooltipTriggerProps"` |
| `tooltip/TooltipProvider.vue` | `<TooltipProvider v-bind="props">` | `<TooltipProvider v-bind="props as TooltipProviderProps">` |
| `tooltip/TooltipContent.vue` | `v-bind="{ ...forwarded, ...$attrs }"` | `v-bind="{ ...(forwarded as TooltipContentProps), ...$attrs }"` |

## dialog/DialogFooter.vue (S0175)

The registry item imports the button by the registry's own path, which the CLI rewrites to the project's alias; our
layer map has no `@/` alias, so the import is the relative path the CLI's rewrite would point at.

```diff
-import { Button } from "@/registry/new-york-v4/ui/button"
+import { Button } from "../button"
```

`kbd` (S0175) is unpatched.

## sonner/Sonner.vue (S0198)

The registry item `sonner` (shadcn-vue 2.9.0, `new-york-v4`), over `vue-sonner` 2.0.9. The same
`exactOptionalPropertyTypes` rule: the props are bound unchanged, only their type is narrowed to vue-sonner's own.

```diff
-    v-bind="props"
+    v-bind="props as ToasterProps"
```

`sonner/index.ts` is unpatched. The copy's `--normal-*` colours style vue-sonner's own toasts only; ours are drawn by
`components/app/ToastCard.vue` with the theme's tokens (the owner's pick D3a, S0198).

## tabs (S0200)

The registry item `tabs` (shadcn-vue 2.9.0, `new-york-v4`), under `components/app/PageTabs.vue`. The same
`exactOptionalPropertyTypes` rule: the props are bound unchanged, only their type is narrowed to the Reka part's own.

| File | Line as written by the CLI | Patched |
|---|---|---|
| `tabs/Tabs.vue` | `v-bind="forwarded"` | `v-bind="forwarded as TabsRootProps"` |
| `tabs/TabsList.vue` | `v-bind="delegatedProps"` | `v-bind="delegatedProps as TabsListProps"` |
| `tabs/TabsTrigger.vue` | `v-bind="forwardedProps"` | `v-bind="forwardedProps as TabsTriggerProps"` |
| `tabs/TabsContent.vue` | `v-bind="delegatedProps"` | `v-bind="delegatedProps as TabsContentProps"` |

`tabs/index.ts` is unpatched. The registry's `label` and `field` items were read and not copied (S0200): the `label`
copy fails the accessibility rule `label-has-for` on its own (a `<Label>` with no control inside it), which stays on
here, and `field` wires no ids and announces its error as an alert on every change; `components/app/FormField.vue`
draws a native `<label>` instead.

## dropdown-menu (S0233)

The registry item `dropdown-menu` (shadcn-vue 2.9.0, `new-york-v4`). Only the parts the DataTable's ⋯ menu uses are
copied: `DropdownMenu.vue`, `DropdownMenuItem.vue` and `DropdownMenuShortcut.vue`, and for the DataTable's column menu
(S0225) `DropdownMenuCheckboxItem.vue`, `DropdownMenuRadioGroup.vue`, `DropdownMenuRadioItem.vue`,
`DropdownMenuLabel.vue`, `DropdownMenuSeparator.vue` and `DropdownMenuTrigger.vue`, with `index.ts` holding the
registry's export lines for those nine (the item's other files arrive unchanged when a later part first needs them).
The ⋯ menu's content is drawn by `components/app/table/RowMenu.vue`, and the column menu's by `ColumnMenu.vue`, with
Reka's own `DropdownMenuContent` and `DropdownMenuPortal`, as IconButton draws its tooltip, so it can be sent to the
popup layer (`popupLayer.ts`); its classes are the copy's.
The item's `data-inset` attribute is in the type gate's list (`dataInset`, `app/vendored-ui.d.ts`).

| File | Line as written by the CLI | Patched |
|---|---|---|
| `dropdown-menu/DropdownMenu.vue` | `v-bind="forwarded"` | `v-bind="forwarded as DropdownMenuRootProps"` |
| `dropdown-menu/DropdownMenuItem.vue` | `v-bind="forwardedProps"` | `v-bind="forwardedProps as DropdownMenuItemProps"` |
| `dropdown-menu/DropdownMenuCheckboxItem.vue` (S0225) | `v-bind="forwarded"` | `v-bind="forwarded as DropdownMenuCheckboxItemProps"` |
| `dropdown-menu/DropdownMenuRadioGroup.vue`, `DropdownMenuRadioItem.vue` (S0225) | `v-bind="forwarded"` | `… as DropdownMenuRadioGroupProps`, `… as DropdownMenuRadioItemProps` |
| `dropdown-menu/DropdownMenuLabel.vue`, `DropdownMenuTrigger.vue` (S0225) | `v-bind="forwardedProps"` | `… as DropdownMenuLabelProps`, `… as DropdownMenuTriggerProps` |
| `dropdown-menu/DropdownMenuSeparator.vue` (S0225) | `v-bind="delegatedProps"` | `v-bind="delegatedProps as DropdownMenuSeparatorProps"` |

`DropdownMenuShortcut.vue` is unpatched.

## combobox (S0241)

The registry item `combobox` (shadcn-vue 2.9.0, `new-york-v4`). Only the parts AccountCombobox uses are copied:
`Combobox.vue`, `ComboboxAnchor.vue`, `ComboboxEmpty.vue`, `ComboboxInput.vue`, `ComboboxItem.vue` and
`ComboboxTrigger.vue`, with `index.ts` holding the registry's export lines for those six (the item's other files arrive
unchanged when a later part first needs them). The popup is drawn by `components/app/accounts/AccountCombobox.vue` with
Reka's own `ComboboxContent` and `ComboboxPortal`, so it can be sent to the popup layer (`popupLayer.ts`), as the
dropdown menu's; its classes follow the copy's `ComboboxList`. The copy's `ComboboxViewport` is not used: Reka's
viewport adds an inline `<style>` element, which the CSP refuses; the virtualizer's scroll element is a plain `div`.

| File | Line as written by the CLI | Patched |
|---|---|---|
| `combobox/Combobox.vue` | `v-bind="forwarded"` | `v-bind="forwarded as ComboboxRootProps"` |
| `combobox/ComboboxAnchor.vue`, `ComboboxItem.vue` | `v-bind="forwarded"` | `… as ComboboxAnchorProps`, `… as ComboboxItemProps` |
| `combobox/ComboboxEmpty.vue` | `v-bind="delegatedProps"` | `v-bind="delegatedProps as ComboboxEmptyProps"` |
| `combobox/ComboboxInput.vue` | `v-bind="{ ...$attrs, ...forwarded }"` | `v-bind="{ ...$attrs, ...(forwarded as ComboboxInputProps) }"` |
| `combobox/ComboboxTrigger.vue` | `v-bind="forwarded"` and `tabindex="0"` | `v-bind="{ ...(forwarded as ComboboxTriggerProps), ...({ tabindex: 0 } as object) }"` (the type gate refuses `tabindex` on a Reka part; it still overrides Reka's `tabindex="-1"`, as the copy's attribute did) |

`combobox/index.ts` is unpatched (the six export lines of the registry's file).
