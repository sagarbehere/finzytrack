// @vitest-environment node
// The edge's decoders (ADR-0038: "a generated decode.gen.ts lifts wire values to domain values at the edge";
// ARCHITECTURE.md §4.1; BL-0107, S0206). The contract's `x-ft-type` fields are found by the generator
// (frontend/scripts/gen-api-extras.mjs) in every 2xx answer's schema and in the envelope's `meta`; the API layer
// checks each of them on every answer, so a malformed `ledger_version`, a workspace id that is not a registry key or
// ledger text that is not text becomes CLIENT_DECODE (our words), never a value a screen uses. openapi-typescript's
// `transform` types the same fields as their brands.
import { spawnSync } from 'node:child_process'
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

import { afterAll, describe, expect, expectTypeOf, it } from 'vitest'

import { createApi } from '../../../src/api/client'
import { checkBrands } from '../../../src/api/decode'
import { AppError } from '../../../src/api/errors'
import { dataBrands, metaBrands } from '../../../src/api/generated/decode.gen'
import type { components } from '../../../src/api/generated/openapi'
import { BRANDS, type LedgerVersion, type UntrustedText, type WorkspaceKey } from '../../../src/domain/brands'

const root = fileURLToPath(new URL('../../..', import.meta.url))
const generator = join(root, 'scripts/gen-api-extras.mjs')
const scratch = mkdtempSync(join(tmpdir(), 'ft-gen-decode-'))
afterAll(() => {
  rmSync(scratch, { recursive: true, force: true })
})

function generate(doc: unknown) {
  const file = join(scratch, `contract-${String(Math.random()).slice(2)}.json`)
  writeFileSync(file, JSON.stringify(doc))
  return spawnSync(process.execPath, [generator, '--contract', file, '--stdout', 'decode'], { encoding: 'utf8' })
}

const errorUnion = {
  ErrorEnvelope: { properties: { error: { oneOf: [{ $ref: '#/components/schemas/InternalError' }] } } },
  InternalError: { properties: { code: { const: 'INTERNAL' }, class: { const: 'internal' } } },
}
const nullable = (extra: object) => ({ anyOf: [{ type: 'string' }, { type: 'null' }], ...extra })
const contract = (schemas: object, data: object) => ({
  paths: {
    '/api/w/{ws}/things': {
      get: {
        'x-ft-scope': 'ledger',
        'x-ft-writes': 'none',
        responses: {
          '200': {
            content: {
              'application/json': {
                schema: {
                  properties: { data, meta: { $ref: '#/components/schemas/Meta' } },
                  required: ['data', 'meta'],
                  type: 'object',
                },
              },
            },
          },
        },
      },
    },
  },
  components: {
    schemas: {
      ...errorUnion,
      Meta: { properties: { ledger_version: nullable({ 'x-ft-type': 'LedgerVersion' }) }, type: 'object' },
      ...schemas,
    },
  },
})

describe('[BL-0107] the generated decoders', () => {
  it('are the committed file, generated from contracts/openapi.json', () => {
    const fresh = spawnSync(process.execPath, [generator, '--stdout', 'decode'], { encoding: 'utf8' })
    expect(fresh.status).toBe(0)
    expect(readFileSync(join(root, 'src/api/generated/decode.gen.ts'), 'utf8')).toBe(fresh.stdout)
    expect(fresh.stdout.split('\n')[0]).toContain('GENERATED')
  })

  it("name the contract's branded fields: meta's two, and the load errors' ledger text", () => {
    expect(metaBrands).toEqual([
      { brand: 'LedgerVersion', path: ['ledger_version'], nullAt: [0] },
      { brand: 'WorkspaceKey', path: ['workspace_id'], nullAt: [0] },
    ])
    expect(dataBrands['/api/w/{ws}/ledger/errors'].get).toEqual([
      { brand: 'UntrustedText', path: ['errors', '*', 'message'], nullAt: [] },
      { brand: 'UntrustedText', path: ['errors', '*', 'source_file'], nullAt: [2] },
    ])
    expect(dataBrands['/api/w/{ws}/version'].get).toEqual([
      { brand: 'LedgerVersion', path: ['ledger_version'], nullAt: [] },
    ])
  })

  // S0206 verifier F2 (golden change): the expectation was `nullAt: []`, which dropped that `data` itself may be null,
  // so a valid `data: null` answer was refused; -1 is the value itself
  it('follow references, array items and a nullable object on the way, the root included', () => {
    const out = generate(
      contract(
        {
          Item: { properties: { note: { type: 'string', 'x-ft-type': 'UntrustedText' } }, type: 'object' },
          Box: { properties: { items: { items: { $ref: '#/components/schemas/Item' }, type: 'array' } } },
        },
        { anyOf: [{ $ref: '#/components/schemas/Box' }, { type: 'null' }] },
      ),
    )
    expect(out.status).toBe(0)
    expect(out.stdout).toContain(
      "'/api/w/{ws}/things': {\n    get: [{ brand: 'UntrustedText', path: ['items', '*', 'note'], nullAt: [-1] }],",
    )
    expect(out.stdout).toContain('/** The fields of the envelope') // the meta table is there too
  })

  // must-not-pass: the generator stops rather than leave a branded field unchecked
  it.each([
    ['an unknown brand', { properties: { x: { type: 'string', 'x-ft-type': 'Money2' } } }],
    ['a brand on a number', { properties: { x: { type: 'integer', 'x-ft-type': 'LedgerVersion' } } }],
    [
      'a brand inside a union of two objects',
      { anyOf: [{ properties: { x: { type: 'string', 'x-ft-type': 'UntrustedText' } } }, { properties: {} }] },
    ],
    ['a brand under additionalProperties', { additionalProperties: { type: 'string', 'x-ft-type': 'UntrustedText' } }],
    ['an unresolved reference', { $ref: '#/components/schemas/Nowhere' }],
    // S0206 verifier F1: the types would brand these, so the walk must reach them or stop
    ['a brand under allOf, by reference', { properties: { note: { allOf: [{ $ref: '#/components/schemas/Note' }] } } }],
    [
      'a brand under allOf, inline',
      { properties: { note: { allOf: [{ type: 'string', 'x-ft-type': 'UntrustedText' }] } } },
    ],
    [
      'a brand under prefixItems',
      { properties: { pair: { type: 'array', prefixItems: [{ type: 'string', 'x-ft-type': 'UntrustedText' }] } } },
    ],
    [
      'an x-ft-type beside a $ref',
      { properties: { note: { $ref: '#/components/schemas/Plain', 'x-ft-type': 'UntrustedText' } } },
    ],
  ])('refuse %s', (_label, data) => {
    const out = generate(
      contract({ Note: { type: 'string', 'x-ft-type': 'UntrustedText' }, Plain: { type: 'string' } }, data),
    )
    expect(out.status).not.toBe(0)
    expect(out.stdout).toBe('')
  })
})

describe('[BL-0107] one list of brands', () => {
  // S0206 verifier F1: every field the types brand is a field the decoders check (the population of x-ft-type fields)
  it('the generated types brand exactly the fields the decoder table names', () => {
    const types = readFileSync(join(root, 'src/api/generated/openapi.ts'), 'utf8')
    const branded = (types.match(/__ftBrand: '/g) ?? []).length
    const ops: Readonly<Record<string, Readonly<Record<string, readonly unknown[]>>>> = dataBrands
    const checked = metaBrands.length + Object.values(ops).flatMap((op) => Object.values(op).flat()).length
    expect(branded).toBe(checked)
  })

  it('both generators know exactly the brands src/domain/brands.ts checks', () => {
    for (const script of ['gen-api-extras.mjs', 'gen-api-types.mjs']) {
      const text = readFileSync(join(root, 'scripts', script), 'utf8')
      const list = /const BRANDS = new Set\((\[[^\]]*\])\)/.exec(text)?.[1]
      expect(list === undefined ? null : (JSON.parse(list.replaceAll("'", '"')) as string[]).sort()).toEqual(
        Object.keys(BRANDS).sort(),
      )
    }
  })
})

describe('[BL-0107] [INV-09] the types carry the brands', () => {
  it('Meta and the load errors are typed with their brands', () => {
    type Meta = components['schemas']['Meta']
    type Item = components['schemas']['LedgerErrorItem']
    expectTypeOf<Meta['ledger_version']>().toEqualTypeOf<LedgerVersion | null>()
    expectTypeOf<Meta['workspace_id']>().toEqualTypeOf<WorkspaceKey | null>()
    expectTypeOf<Item['message']>().toEqualTypeOf<UntrustedText>()
    expectTypeOf<Item['source_file']>().toEqualTypeOf<UntrustedText | null>()
    // a plain string is not a brand: a screen cannot pass unchecked text where a brand is asked for
    expectTypeOf<string>().not.toExtend<LedgerVersion>()
  })
})

const HEX = 'b'.repeat(64)
const KEY = '0123456789abcdef'
const meta = (over: object = {}) => ({
  request_id: 'r',
  workspace_id: KEY,
  ledger_version: `7/sha256:${HEX}`,
  config_version: null,
  ...over,
})
const json = (body: unknown) =>
  new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })

function apiAnswering(body: unknown) {
  return createApi({ baseUrl: 'http://127.0.0.1:9', token: null, fetch: () => Promise.resolve(json(body)) })
}

const errorsBody = (errors: unknown, over: object = {}) => ({ data: { total: 1, errors }, meta: meta(over) })
const item = (over: object = {}) => ({
  id: 1,
  source_file: 'main.beancount',
  line_number: 3,
  message: 'Invalid <b>token</b>',
  error_type: 'ParserError',
  ...over,
})

async function code(p: Promise<unknown>): Promise<string> {
  const e: unknown = await p.then(
    () => undefined,
    (thrown: unknown) => thrown,
  )
  return e instanceof AppError ? e.code : 'none'
}

describe('[BL-0107] the API layer decodes every answer', () => {
  it('passes a well-formed answer unchanged, ledger text and a missing file included', async () => {
    const body = errorsBody([item(), item({ id: 2, source_file: null, line_number: null })])
    const answer = await apiAnswering(body).get('/api/w/{ws}/ledger/errors', { path: { ws: KEY }, query: {} })
    expect(answer).toEqual({ data: body.data, meta: body.meta })
  })

  // must-not-pass: each malformed branded value is CLIENT_DECODE, never handed to a screen
  it.each([
    ['a malformed ledger_version', errorsBody([item()], { ledger_version: '07/sha256:x' })],
    ['a ledger_version that is a number', errorsBody([item()], { ledger_version: 7 })],
    ['a message that is not text', errorsBody([item({ message: 42 })])],
    ['a missing message', errorsBody([{ ...item(), message: undefined }])],
    ['a source_file that is an object', errorsBody([item({ source_file: { x: 1 } })])],
    ['errors that are not a list', { data: { total: 1, errors: { 0: item() } }, meta: meta() }],
    ['an item that is not an object', errorsBody(['x'])],
  ])('refuses %s', async (_label, body) => {
    expect(await code(apiAnswering(body).get('/api/w/{ws}/ledger/errors', { path: { ws: KEY }, query: {} }))).toBe(
      'CLIENT_DECODE',
    )
  })

  it("refuses a workspace id that is not a registry key, on any route (meta is every answer's)", async () => {
    const body = { data: { status: 'ok', version: '0.4.0', engine: null }, meta: meta({ workspace_id: 'ws-a' }) }
    expect(await code(apiAnswering(body).get('/health', {}))).toBe('CLIENT_DECODE')
  })

  it('refuses a version answer whose ledger_version is null (the route always names one)', async () => {
    const body = { data: { ledger_version: null }, meta: meta() }
    expect(await code(apiAnswering(body).get('/api/w/{ws}/version', { path: { ws: KEY } }))).toBe('CLIENT_DECODE')
  })
})

describe('[BL-0107] checkBrands', () => {
  // S0206 verifier F2 (its nullroot repro, read through the generator's fix): `data` that may be null is nullAt -1
  it('accepts data: null where the root may be null, and refuses it where it may not', () => {
    expect(checkBrands([{ brand: 'UntrustedText', path: ['note'], nullAt: [-1] }], null)).toBe(true)
    expect(checkBrands([{ brand: 'UntrustedText', path: ['note'], nullAt: [] }], null)).toBe(false)
  })

  const fields = [{ brand: 'UntrustedText', path: ['a', '*', 'b'], nullAt: [0] }] as const
  it('lets a container the schema allows to be null be null', () => {
    expect(checkBrands(fields, { a: null })).toBe(true)
  })
  it('refuses a null where none is allowed', () => {
    expect(checkBrands(fields, { a: [{ b: null }] })).toBe(false)
  })
  it('checks every item of a list', () => {
    expect(checkBrands(fields, { a: [{ b: 'x' }, { b: 'y' }] })).toBe(true)
    expect(checkBrands(fields, { a: [{ b: 'x' }, { b: 1 }] })).toBe(false)
  })
  it('refuses a missing field, an inherited name included', () => {
    expect(checkBrands(fields, { a: [{}] })).toBe(false)
    expect(checkBrands([{ brand: 'UntrustedText', path: ['toString'], nullAt: [] }], {})).toBe(false)
    // a string the value only inherits is not its field (JSON never gives one; the check still asks for its own)
    expect(checkBrands([{ brand: 'UntrustedText', path: ['b'], nullAt: [] }], Object.create({ b: 'x' }))).toBe(false)
  })
})
