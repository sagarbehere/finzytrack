// @vitest-environment node
// Two checks on the real production build. (1) The design gallery (S0170) is a dev-server page only: it must not reach the shipped app. main.ts mounts it only
// when `import.meta.env.DEV` is true, which Vite makes false in a production build, so the branch and its chunk are
// dropped. Proved on the real config: `vite build` exactly as `pnpm build` runs it (NODE_ENV unset) emits no gallery
// code, and the same build with NODE_ENV=development (the must-not-pass control) does, so the search can see it.
// (2) S0174 (BL-0328): the app serves Inter itself. The built CSS declares an `@font-face` for the family the theme
// names first in `--font-sans`, and every `src` of it is a file the build emitted beside the page: never a `data:` URI
// (the CSP's `default-src 'self'` would refuse it) and never an outside URL (offline use; no font fetched at run time).
// It reuses the gallery check's production build.
// (3) S0242 (BL-0413): the perf specimen (`perf.html`, `src/app/perf/`) is in neither: the production build emits no
// `perf.html` and none of the specimen's code, and a `vite build --mode perf` (the control) emits `perf.html` with
// that code and no `index.html` (it is not the app). The third build runs beside the other two.
import { execFile } from 'node:child_process'
import { mkdtempSync, readdirSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { promisify } from 'node:util'

import { afterAll, beforeAll, describe, expect, it } from 'vitest'

const root = fileURLToPath(new URL('../../..', import.meta.url))
const out = mkdtempSync(join(tmpdir(), 'ft-gallery-build-'))
// The gallery's own heading, the table page's button (S0223) and the return page's figure (S0224), which survive
// minification as strings.
const RETURN_MARKER = 'gone when you come back'
const MARKERS = ['Design gallery', 'Drop the first block', RETURN_MARKER]
// The perf specimen's heading (S0242)
const PERF_MARKER = 'Performance specimen'

async function viteBuild(name: string, nodeEnv: string | undefined, extra: string[] = []): Promise<string[]> {
  const env: NodeJS.ProcessEnv = { ...process.env }
  delete env['NODE_ENV']
  delete env['VITEST']
  if (nodeEnv) env['NODE_ENV'] = nodeEnv
  const dir = join(out, name)
  await promisify(execFile)(
    process.execPath,
    [join(root, 'node_modules/vite/bin/vite.js'), 'build', ...extra, '--outDir', dir, '--logLevel', 'silent'],
    {
      cwd: root,
      env,
    },
  )
  return readdirSync(dir, { recursive: true, encoding: 'utf8' }).map((f) => join(dir, f))
}

interface FontFace {
  family: string
  urls: string[]
  /** Every `url(` token, parsed or not (round 1, L1: an unparsed one must not pass unseen). */
  tokens: number
}

const unquote = (value: string) => value.trim().replace(/^(["'])(.*)\1$/, '$2')

/** Every `@font-face` rule of `css`, with its family and the URLs of its `src`. */
function fontFaces(css: string): FontFace[] {
  return [...css.matchAll(/@font-face\s*\{([^}]*)\}/g)].map(([, body = '']) => ({
    family: unquote(/font-family:([^;}]+)/.exec(body)?.[1] ?? ''),
    urls: [...body.matchAll(/url\(\s*(["']?)([^"')]+)\1\s*\)/gi)].map((m) => m[2] ?? ''),
    tokens: body.match(/url\(/gi)?.length ?? 0,
  }))
}

/** The first family of the built `--font-sans`. */
function firstSansFamily(css: string): string {
  return unquote(/--font-sans:([^,;}]+)/.exec(css)?.[1] ?? '')
}

/** Why the built CSS does not serve `family` from the emitted `files` (paths relative to the output folder, with `/`),
 * or null when it does: at least one face, every `src` a same-origin path to an emitted file. */
function fontProblem(css: string, family: string, files: string[]): string | null {
  const faces = fontFaces(css).filter((f) => f.family === family)
  if (faces.length === 0) return `no @font-face for ${family}`
  for (const face of faces) {
    if (face.urls.length === 0) return `a face of ${family} has no font file`
    if (face.urls.length !== face.tokens) return `a face of ${family} has a url() this check cannot read`
  }
  for (const url of faces.flatMap((f) => f.urls)) {
    if (/^[a-z][a-z0-9+.-]*:/i.test(url) || url.startsWith('//')) return `not served by the app: ${url.slice(0, 40)}`
    if (!files.includes(url.replace(/^\.?\//, ''))) return `not emitted: ${url}`
  }
  return null
}

const containsGallery = (files: string[]) =>
  files.some(
    (f) =>
      /gallery/i.test(f.slice(out.length)) ||
      (/\.(js|css|html)$/.test(f) && MARKERS.some((m) => readFileSync(f, 'utf8').includes(m))),
  )

let production: string[] = []
let development: string[] = []
let perf: string[] = []
// Three real builds run here, side by side, in a hook with no time limit of its own (S0181).
beforeAll(async () => {
  ;[production, development, perf] = await Promise.all([
    viteBuild('production', undefined),
    viteBuild('development', 'development'),
    viteBuild('perf', undefined, ['--mode', 'perf']),
  ])
})
afterAll(() => {
  rmSync(out, { recursive: true, force: true })
})

describe('[S0170] the design gallery is left out of the production build', () => {
  it('emits no gallery chunk and no gallery text in a production build', () => {
    expect(production.some((f) => f.endsWith('index.html'))).toBe(true)
    expect(containsGallery(production)).toBe(false)
  })

  it('does emit the gallery in a development build (the search can see it)', () => {
    expect(containsGallery(development)).toBe(true)
  })

  it('[S0223] the table page too: absent from the production build, present in a development build', () => {
    const has = (files: string[]) =>
      files.some((f) => /\.js$/.test(f) && readFileSync(f, 'utf8').includes('Drop the first block'))
    expect(has(production)).toBe(false)
    expect(has(development)).toBe(true)
  })

  it('[S0224] the return page too: absent from the production build, present in a development build', () => {
    const has = (files: string[]) =>
      files.some((f) => /\.js$/.test(f) && readFileSync(f, 'utf8').includes(RETURN_MARKER))
    expect(has(production)).toBe(false)
    expect(has(development)).toBe(true)
  })
})

describe('[BL-0413] the perf specimen is left out of the production build', () => {
  const named = (files: string[], name: string) => files.some((f) => f.split(/[\\/]/).at(-1) === name)
  const hasSpecimen = (files: string[]) =>
    files.some((f) => /\.(js|html)$/.test(f) && readFileSync(f, 'utf8').includes(PERF_MARKER))

  it('the production build emits no perf.html and none of the specimen', () => {
    expect(named(production, 'index.html')).toBe(true)
    expect(named(production, 'perf.html')).toBe(false)
    expect(hasSpecimen(production)).toBe(false)
  })

  it('the perf build (the control) emits perf.html and the specimen, and not the app page', () => {
    expect(named(perf, 'perf.html')).toBe(true)
    expect(hasSpecimen(perf)).toBe(true)
    expect(named(perf, 'index.html')).toBe(false)
  })
})

describe('[S0174] the production build serves Inter itself', () => {
  const rel = (f: string) =>
    f
      .slice(join(out, 'production').length + 1)
      .split('\\')
      .join('/')
  const css = () =>
    production
      .filter((f) => f.endsWith('.css'))
      .map((f) => readFileSync(f, 'utf8'))
      .join('\n')

  it('serves the family the built font stack names first, Inter Variable, from font files the build emitted', () => {
    const family = firstSansFamily(css())
    expect(family).toBe('Inter Variable')
    expect(fontProblem(css(), family, production.map(rel))).toBeNull()
    expect(production.map(rel).some((f) => /^assets\/inter-latin-wght-normal-[\w-]+\.woff2$/.test(f))).toBe(true)
  })

  it('refuses a data: font, an outside URL, another family and no face (must not pass)', () => {
    const face = (family: string, url: string) => `@font-face{font-family:${family};src:url(${url}) format("woff2")}`
    const files = ['assets/a.woff2']
    expect(fontProblem(face('"Inter Variable"', '/assets/a.woff2'), 'Inter Variable', files)).toBeNull()
    expect(fontProblem(face("'Inter Variable'", './assets/a.woff2'), 'Inter Variable', files)).toBeNull()
    expect(fontProblem(face('"Inter Variable"', 'data:font/woff2;base64,AAAA'), 'Inter Variable', files)).toMatch(
      /not served/,
    )
    expect(fontProblem(face('"Inter Variable"', 'https://fonts.gstatic.com/a.woff2'), 'Inter Variable', files)).toMatch(
      /not served/,
    )
    expect(fontProblem(face('"Inter Variable"', '//fonts.gstatic.com/a.woff2'), 'Inter Variable', files)).toMatch(
      /not served/,
    )
    expect(fontProblem(face('"Inter Variable"', '/assets/b.woff2'), 'Inter Variable', files)).toMatch(/not emitted/)
    expect(fontProblem(face('Inter', '/assets/a.woff2'), 'Inter Variable', files)).toMatch(/no @font-face/)
    expect(fontProblem('body{color:red}', 'Inter Variable', files)).toMatch(/no @font-face/)
    // Round 1, L1: a face with no file of its own (local only, no src) and an upper-case URL( are refused too.
    const own = face('"Inter Variable"', '/assets/a.woff2')
    expect(
      fontProblem(own + '@font-face{font-family:"Inter Variable";src:local("Inter")}', 'Inter Variable', files),
    ).toMatch(/no font file/)
    expect(
      fontProblem(own + '@font-face{font-family:"Inter Variable";font-weight:400}', 'Inter Variable', files),
    ).toMatch(/no font file/)
    expect(
      fontProblem('@font-face{font-family:"Inter Variable";src:URL(https://x/a.woff2)}', 'Inter Variable', files),
    ).toMatch(/not served/)
    expect(
      fontProblem('@font-face{font-family:"Inter Variable";src:url(/assets/a.woff2),url()}', 'Inter Variable', files),
    ).toMatch(/cannot read/)
    expect(firstSansFamily(':root{--font-sans:system-ui,"Inter Variable"}')).toBe('system-ui')
  })
})
