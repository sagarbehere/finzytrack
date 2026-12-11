# ADR-0075: Every key goes through one registry; remapping comes later

This record decides that every keyboard shortcut is an action with an id and a default chord in one registry, which the handlers, the labels and the `?` list all read; a screen to change keys is deferred.

- **Status:** Accepted (owner, 2026-12-11, in session)
- **Date:** 2026-12-11
- **Deciders:** owner; written up by the orchestrator
- **Area:** frontend, keyboard (INV-33)

## Context

The owner asked (2026-12-11, in session): "are we baking in the keys for each command? Or is that a configurable layer so that if users want to change keys for certain actions, they could do so? And will the keys be sensible across Mac, Windows, and Linux?"

What exists: each key is matched in the code that uses it (the shell's `app/shell/keymap.ts`, the grid's `components/app/table/gridKeys.ts`, each page's constants such as Activity's `NEXT`). The key registry (`components/app/keyGroups.ts`, S0233) lists the `?` groups and refuses a page key that clashes with a table key or a shell chord (`pageKeyProblems`), but the handlers do not read it. ⌘ is Ctrl and ⌥ is Alt off Apple systems (`platform/os.ts`); ⌥+letter is matched by the key's place (`code`), so a Mac's ⌥ characters do not matter. Two gaps: on a non-US layout the place-matched ⌥J is not the key labelled J, while the `?` list says ⌥J; and ⌘-keys become Ctrl-keys that mean text edits on Windows and Linux (Ctrl+Backspace deletes a word), not yet checked there. v0.3 had no remapping, so it is not parity (ADR-0072).

## Decision

The options were put as: A, fixed keys, remapping a post-v0.4 backlog row (Cheapest); B, every key through one registry now, no remapping screen (Recommended); C, user remapping now (Cleanest end state, beyond parity). The owner: "For key remapping, let's do B one registry now."

1. **One registry of actions** (owner, 2026-12-11). Every shortcut is an action: an id (`activity.next_not_reviewed`), its words, its scope (shell, table, page, dialog), and its default chord. Handlers ask the registry which action a key press is; they never compare keys themselves. Labels, `aria-keyshortcuts`, menu hints and the `?` list are written from the registry, so a key is named in one place.
2. **The clash rules move into it** (agent). `pageKeyProblems`' rules (one meaning per key in a scope, conventions §5; a page's letters take ⌥ on a grid) are checked over the whole registry, in tests.
3. **The chord matching stays as decided** (agent): ⌘/Ctrl by platform, ⌥+letter by place, silent while typing (conventions §5, owner 2026-12-04).
4. **Deferred:** a Settings screen to change keys (post-v0.4); labels that name the key as printed on a non-US layout; the Ctrl-key check on Windows and Linux. Each has a backlog row.

## Alternatives considered and rejected

- **A: keep fixed keys, remap later.** Rejected: each page built until then keeps its own key code, so remapping later means rewiring every page; Accounts, Reconcile and Import's grid are about to be written.
- **C: user remapping now.** Rejected for v0.4.0: a feature v0.3 never had, ahead of parity (ADR-0072 decision 1); B leaves it a small later step (a list in Settings and a saved file read by the registry).

## Consequences

- A shared-layer slice moves the existing keys (shell, grid, Activity, the dialogs and pickers that bind keys) onto the registry before the first Accounts UI slice; every later page declares its keys there.
- A test refuses a key handler that matches a key outside the registry (by an architecture check or a lint rule, chosen in the slice).
- Backlog: the registry slice, layout-aware labels, the Windows/Linux Ctrl-key check, and the remapping screen (post-v0.4).
