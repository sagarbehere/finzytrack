// [CAP-TXN-STATUS] [INV-33] ⌥U never waits with no end (S1046 verifier F2; R2-T24): a list that does not start the
// next page's read (its shown pages' re-read failed, `loadNext` answers false), or a read that ends with the same last
// row while the list still says a page is left, stops the search and says the fact, never "no more". Invented data
// (INV-23); the paging is a hand-made `TablePaging`, as the DataTable reads it.
import { afterEach, describe, expect, it } from 'vitest'
import { nextTick, ref, type Ref } from 'vue'

import type { TablePaging } from '../../../../src/components/app/table/types'
import { dismissAllToasts, toastEntries } from '../../../../src/components/app/useToasts'
import type { LedgerVersion } from '../../../../src/domain/brands'
import {
  LIST_CHANGED,
  NO_MORE,
  NO_ROWS,
  PAGE_FAILED,
  useNextUnbalanced,
} from '../../../../src/features/transactions/useNextUnbalanced'
import type { TxnBlock } from '../../../../src/features/transactions/view'

const block = (id: string, unbalanced = false) =>
  ({
    id,
    block: {
      n: 0,
      item: { unbalanced: unbalanced ? [{ commodity: 'EUR', residual: '0.10', tolerance: '0.005' }] : null },
    },
  }) as unknown as TxnBlock

function rig(loadNext: (r: { paging: { value: TablePaging } }) => boolean) {
  const blocks = ref<TxnBlock[]>([block('a'), block('b')])
  const paging: Ref<TablePaging> = ref<TablePaging>({
    hasNext: true,
    hasPrevious: false,
    busy: false,
    next: 'idle',
    previous: 'idle',
    loadNext: (): boolean => loadNext({ paging }),
    loadPrevious: () => undefined,
  })
  const activated: string[] = []
  const ledgerVersion = ref<LedgerVersion | null>('1/x' as unknown as LedgerVersion)
  const n = useNextUnbalanced({
    blocks,
    paging,
    readKey: ref('k'),
    ledgerVersion,
    activate: (id) => {
      activated.push(id)
      return Promise.resolve(true)
    },
  })
  return { n, blocks, paging, activated, ledgerVersion }
}
const wait = async (ms = 0) => {
  await new Promise((r) => setTimeout(r, ms))
  for (let i = 0; i < 5; i++) await nextTick()
}
const toasts = () => toastEntries.value.map((t) => t.title)

afterEach(() => {
  dismissAllToasts()
})

describe('[CAP-TXN-STATUS] ⌥U stops with the fact when the list reads nothing (verifier F2)', () => {
  it('must not pass: a list that does not start the read (its re-read failed) leaves it searching', async () => {
    let asked = 0
    const { n } = rig(() => {
      asked += 1
      return false
    })
    void n.run('b')
    await wait(20)
    expect(asked).toBe(1)
    expect(n.searching.value).toBe(false)
    expect(toasts()).toEqual([PAGE_FAILED])
    expect(toasts()).not.toContain(NO_MORE)
  })

  it('must not pass: a page that adds no row while a page is still left leaves it searching, or says “no more”', async () => {
    let asked = 0
    const r = rig(({ paging }) => {
      asked += 1
      paging.value = { ...paging.value, busy: true, next: 'loading' }
      setTimeout(() => {
        paging.value = { ...paging.value, busy: false, next: 'idle', hasNext: true }
      }, 5)
      return true
    })
    void r.n.run('b')
    await wait(30)
    expect(asked).toBe(1)
    expect(r.n.searching.value).toBe(false)
    expect(toasts()).toEqual([NO_ROWS])
  })

  it('the read seen only later (the query tells of it after a tick) ends the same way', async () => {
    const r = rig(({ paging }) => {
      setTimeout(() => {
        paging.value = { ...paging.value, busy: true, next: 'loading' }
      }, 2)
      setTimeout(() => {
        paging.value = { ...paging.value, busy: false, next: 'idle', hasNext: true }
      }, 8)
      return true
    })
    void r.n.run('b')
    await wait(30)
    expect(toasts()).toEqual([NO_ROWS])
  })

  it('a page that brings rows reads on, and the server’s last page with none left is “no more”', async () => {
    const r = rig(({ paging }) => {
      paging.value = { ...paging.value, busy: true, next: 'loading' }
      setTimeout(() => {
        r.blocks.value = [...r.blocks.value, block('c')]
        paging.value = { ...paging.value, busy: false, next: 'idle', hasNext: false }
      }, 5)
      return true
    })
    void r.n.run('b')
    await wait(30)
    expect(toasts()).toEqual([NO_MORE])
  })

  it('a page that brings the unbalanced row focuses it', async () => {
    const r = rig(({ paging }) => {
      paging.value = { ...paging.value, busy: true, next: 'loading' }
      setTimeout(() => {
        r.blocks.value = [...r.blocks.value, block('c'), block('d', true)]
        paging.value = { ...paging.value, busy: false, next: 'idle' }
      }, 5)
      return true
    })
    void r.n.run('b')
    await wait(30)
    expect(r.activated).toEqual(['d'])
    expect(toasts()).toEqual([])
  })
})

describe('[CAP-TXN-STATUS] ⌥U stops when the list it searched is not the list any more (verifier F1)', () => {
  it('must not pass: the last searched row gone from the list never jumps to a row from the top', async () => {
    const r = rig(({ paging }) => {
      paging.value = { ...paging.value, busy: true, next: 'loading' }
      setTimeout(() => {
        // the same read and version, but the rows searched are gone: an unbalanced row now stands first
        r.blocks.value = [block('x', true), block('y')]
        paging.value = { ...paging.value, busy: false, next: 'idle' }
      }, 5)
      return true
    })
    void r.n.run('b')
    await wait(30)
    expect(r.activated).toEqual([])
    expect(r.n.searching.value).toBe(false)
    expect(r.n.said.value).toBe(LIST_CHANGED)
    expect(toasts()).not.toContain(NO_MORE)
  })

  it('must not pass: the list’s version gone while nothing is read (its data let go) is never searched on', async () => {
    const r = rig(() => true)
    void r.n.run('b')
    await wait()
    expect(r.n.searching.value).toBe(true)
    r.ledgerVersion.value = null
    await wait(10)
    expect(r.n.searching.value).toBe(false)
    expect(r.n.said.value).toBe(LIST_CHANGED)
  })
})
