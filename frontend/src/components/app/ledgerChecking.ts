// Whether the open workspace's focus check is waiting (BL-0323, S0206): the shell provides its flag
// (`app/focusCheck.ts`), and `useQueryState` shows S0203's E3 "Updating…" and bar while it is true, for a page with data
// on screen. The check is the first half of ⌘R's re-read, which the owner picked to look like any re-read (E3, "the
// same for ⌘R", S0203). With no provider (the dev gallery, a test) nothing is checking.
import { hasInjectionContext, inject, provide, shallowRef, type InjectionKey, type Ref } from 'vue'

const key: InjectionKey<Readonly<Ref<boolean>>> = Symbol('ft-ledger-checking')
const never: Readonly<Ref<boolean>> = shallowRef(false)

export function provideLedgerChecking(checking: Readonly<Ref<boolean>>): void {
  provide(key, checking)
}

export function useLedgerChecking(): Readonly<Ref<boolean>> {
  return hasInjectionContext() ? inject(key, never) : never
}
