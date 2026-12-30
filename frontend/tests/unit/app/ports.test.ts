// [INV-07] BL-1048 (S1041 verifier V4): the app's time zone port gives a zone Temporal knows; a system zone it does not
// know is replaced by UTC (a stated limit, `app/ports.ts`), so writing a time never throws.
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import { type App } from 'vue'

import { installPorts } from '../../../src/app/ports'
import { useTimeZone } from '../../../src/components/app/timeZone'
import { localClock } from '../../../src/domain/dates'

/** The zones a component reads from the installed port: `steps` runs between reads (it may change the source). */
function readZones(source: () => string, steps: (() => void)[] = []): string[] {
  const reads: string[] = []
  const Reader = {
    setup() {
      const zone = useTimeZone()
      reads.push(zone())
      for (const step of steps) {
        step()
        reads.push(zone())
      }
      localClock(0, zone())
      return () => null
    },
  }
  const plugin = {
    install: (app: App) => {
      installPorts(app, { timeZone: source })
    },
  }
  mount(Reader, { global: { plugins: [plugin] } }).unmount()
  return reads
}

describe('[INV-07] the time zone port', () => {
  it('gives a zone Temporal knows as it is', () => {
    expect(readZones(() => 'Asia/Tokyo')).toEqual(['Asia/Tokyo'])
  })

  it('must not pass: a zone Temporal does not know becomes UTC, and a time is still written', () => {
    expect(readZones(() => 'Etc/Unknown')).toEqual(['UTC'])
    expect(readZones(() => '')).toEqual(['UTC'])
  })

  it('follows a changed system zone on the next read', () => {
    let name = 'Etc/Unknown'
    const reads = readZones(
      () => name,
      [
        () => {
          name = 'Europe/Berlin'
        },
      ],
    )
    expect(reads).toEqual(['UTC', 'Europe/Berlin'])
  })
})
