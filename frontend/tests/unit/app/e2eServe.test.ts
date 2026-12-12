// @vitest-environment node
// [BL-0481] The e2e web servers' warm-up (S0305, the orchestrator's option B after two blank-gallery runs):
// `scripts/e2e-serve.mjs` starts Vite on a port the kernel gives it, reads the port from Vite's Local line, asks the
// server for its page until it answers 200 (as Playwright's `url` probe did on the base, which started the dev
// server's dependency crawl before any test), and only then prints the line the config waits for.
// Must not pass: the ready line before the page answered 200; a port read from the Network line; the ready line
// unreadable by the config's pattern; a warm-up that gives up while the server still starts.
import { stripVTControlCharacters } from 'node:util'

import { describe, expect, it } from 'vitest'

import { GALLERY_PORT, printedPort } from '../../../e2e/harness/ports'
import { readyLine, vitePort, warmUp } from '../../../scripts/e2e-serve.mjs'

describe('[BL-0481] the e2e server wrapper', () => {
  it('reads the port from Vite`s Local line only, coloured or not', () => {
    const coloured =
      '  \x1b[32m➜\x1b[39m  \x1b[1mLocal\x1b[22m:   \x1b[36mhttp://localhost:\x1b[1m64023\x1b[22m/\x1b[39m\n'
    expect(vitePort(stripVTControlCharacters(coloured))).toBe(64023)
    expect(vitePort(coloured)).toBe(64023)
    expect(vitePort('  ➜  Network: http://192.168.1.2:51125/\n')).toBeNull()
    expect(vitePort('  VITE v8.3.4  ready in 153 ms\n')).toBeNull()
  })

  it('its ready line is read by the config`s pattern, and Vite`s own Local line is not', () => {
    const pattern = printedPort(GALLERY_PORT)
    expect(pattern.exec(readyLine(51125))?.groups).toEqual({ [GALLERY_PORT.toLowerCase()]: '51125' })
    expect(pattern.exec('  ➜  Local:   http://localhost:51125/\n')).toBeNull()
  })

  it('must not pass: ready before the page answered 200; the warm-up asks again while the server starts', async () => {
    const answers: (number | Error)[] = [new Error('ECONNREFUSED'), 503, 404, 200]
    const asked: string[] = []
    let waits = 0
    await warmUp('http://localhost:51125/dev/gallery', {
      fetch: (url: string) => {
        asked.push(url)
        const a = answers.shift()
        if (a === undefined) throw new Error('asked after the 200')
        return a instanceof Error ? Promise.reject(a) : Promise.resolve({ status: a })
      },
      pause: () => {
        waits += 1
        return Promise.resolve()
      },
    })
    expect(asked).toHaveLength(4)
    expect(new Set(asked)).toEqual(new Set(['http://localhost:51125/dev/gallery']))
    expect(waits).toBe(3)
  })
})
