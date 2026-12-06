// [CAP-ACT-PAGE] [BL-0440] [INV-10] The Activity list's refresh rule with the real paging adapter, API layer and version
// tracker against the invented server (S0255; S-U2 B.4, T6; the S0252 verifier's repro F1): one change and one scroll
// during the pause give two list reads, the scrolled page and then the first page alone, never a read of every held
// page. Must not pass: the adapter's mixed-generation re-read of every held page; the list left out as the bringer of
// the news while its first page is older.
import { flushPromises, mount } from '@vue/test-utils'
import { expect, it } from 'vitest'
import { defineComponent, h, type App } from 'vue'

import { useApi } from '../../../../src/api/client'
import { useCursorPages } from '../../../../src/api/pages'
import { createActivityServer } from '../../../../src/app/gallery/activityServer'
import { HARNESS_WORKSPACE } from '../../../../src/app/gallery/tableSpecimen'
import { installFoundations } from '../../../../src/app/install'

const settle = async () => {
  for (let i = 0; i < 8; i += 1) {
    await flushPromises()
    await new Promise((r) => setTimeout(r, 0))
  }
}

it('one change and one scroll during the pause: the scrolled page, then the first page alone', async () => {
  const server = createActivityServer({ count: 250 })
  let pages!: ReturnType<typeof useCursorPages<'/api/w/{ws}/ops/changes.list'>>
  const C = defineComponent({
    setup() {
      pages = useCursorPages(
        useApi(),
        '/api/w/{ws}/ops/changes.list',
        { path: { ws: HARNESS_WORKSPACE }, query: {} },
        { key: (r) => r.id, refresh: 'first-page' },
      )
      return () => h('div')
    },
  })
  const w = mount(C, {
    global: {
      plugins: [
        {
          install(app: App) {
            const f = installFoundations(app, {
              api: { baseUrl: 'http://127.0.0.1:9', token: null, fetch: server.respond },
            })
            f.versions.setOpen(HARNESS_WORKSPACE)
          },
        },
      ],
    },
  })
  try {
    await settle()
    pages.paging.value.loadNext()
    await settle()
    expect(pages.answers.value?.length).toBe(2)
    const reads = () => server.reads.filter((r) => r.path === 'changes.list').map((r) => r.query['cursor'] ?? 'first')
    const before = reads().length
    server.changeLedger() // an agent saved a change
    pages.paging.value.loadNext() // the person scrolls on during the pause
    await settle()
    expect(reads().slice(before)).toHaveLength(1)
    await new Promise((r) => setTimeout(r, 1100))
    await settle()
    const after = reads().slice(before)
    expect(after).toHaveLength(2)
    expect(after[1]).toBe('first')
    expect(pages.answers.value?.length).toBe(1)
    expect(pages.ledgerVersion.value).not.toBeNull()
  } finally {
    w.unmount()
  }
})
