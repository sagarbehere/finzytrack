// [L9-15] S0225: a workspace's settings in the browser's storage, under `ft/v1/ws/<workspace key>/<name>` (ARCHITECTURE.md
// §3.1's scoped keys; A-transactions.md B.1.4 "Per-table settings in scoped storage", fixes S.6): one key per table per
// workspace, beside the app's own `ft/v1/app/…` keys, which it never touches. Storage that is missing or refused reads
// nothing and keeps nothing, silently, as the app's settings do.
import { afterEach, describe, expect, it, vi } from 'vitest'

import { parseWorkspaceKey, type WorkspaceKey } from '../../../src/domain/brands'
import { browserStorage, workspaceStorage } from '../../../src/platform/storage'

const key = (wire: string): WorkspaceKey => {
  const k = parseWorkspaceKey(wire)
  if (k === null) throw new Error(wire)
  return k
}
const A = key('0123456789abcdef')
const B = key('fedcba9876543210')

afterEach(() => {
  vi.restoreAllMocks()
  window.localStorage.clear()
})

describe('[S0225] workspace storage', () => {
  it('keeps a value as JSON under ft/v1/ws/<key>/<name>', () => {
    workspaceStorage(A).write('table/transactions', { v: 1, density: 'compact' })
    expect(window.localStorage.getItem('ft/v1/ws/0123456789abcdef/table/transactions')).toBe(
      '{"v":1,"density":"compact"}',
    )
    expect(workspaceStorage(A).read('table/transactions')).toEqual({ v: 1, density: 'compact' })
  })

  it('one workspace never reads another’s key (S.6)', () => {
    workspaceStorage(A).write('table/transactions', { v: 1 })
    expect(workspaceStorage(B).read('table/transactions')).toBeUndefined()
  })

  it('removes only its own key; the app’s keys are untouched', () => {
    browserStorage().write('theme', 'dark')
    workspaceStorage(A).write('table/transactions', { v: 1 })
    workspaceStorage(A).write('table/import', { v: 1 })
    workspaceStorage(A).remove('table/transactions')
    expect(workspaceStorage(A).read('table/transactions')).toBeUndefined()
    expect(workspaceStorage(A).read('table/import')).toEqual({ v: 1 })
    expect(browserStorage().read('theme')).toBe('dark')
  })

  it('a value that is not JSON reads as nothing', () => {
    window.localStorage.setItem('ft/v1/ws/0123456789abcdef/table/transactions', '{not json')
    expect(workspaceStorage(A).read('table/transactions')).toBeUndefined()
  })

  it('refused storage reads nothing and throws nothing', () => {
    const refuse = () => {
      throw new DOMException('refused', 'SecurityError')
    }
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(refuse)
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(refuse)
    vi.spyOn(Storage.prototype, 'removeItem').mockImplementation(refuse)
    const s = workspaceStorage(A)
    expect(() => {
      s.write('table/transactions', { v: 1 })
      s.remove('table/transactions')
    }).not.toThrow()
    expect(s.read('table/transactions')).toBeUndefined()
  })
})
