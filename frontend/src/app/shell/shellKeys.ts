// The shell's part of the key registry (INV-33; S0233; A-transactions.md Part B, B.1.5, overflow O4): the `?` list's
// groups as the owner reviewed them (`SHELL_GROUPS`, the board `Shortcuts.dc.html`), written for this platform from the
// registry's actions (S0295), and the shell's chords, which no page key may take. AppShell provides it once; the
// gallery's shell harness does too. A mounted DataTable adds its group "This table" (`components/app/keyGroups.ts`), and ShortcutsDialog lists them all.
import { createKeyRegistry, keysText, provideKeyGroups, type KeyRegistry } from '../../components/app/keyGroups'
import { SHELL_CHORDS, SHELL_GROUPS } from './keymap'

export function shellKeyRegistry(apple: boolean): KeyRegistry {
  const groups = SHELL_GROUPS.map((g) => ({
    name: g.name,
    rows: g.rows.map((r) => ({ what: r.what, keys: keysText(r.action, apple) })),
  }))
  return createKeyRegistry(groups, SHELL_CHORDS)
}

/** Provides the shell's key registry to everything under the calling component. */
export function provideShellKeys(apple: boolean): KeyRegistry {
  const registry = shellKeyRegistry(apple)
  provideKeyGroups(registry)
  return registry
}
