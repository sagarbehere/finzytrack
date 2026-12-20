// The web font, loaded at the app's start (S1030, BL-1075; owner, 2026-12-20, question dialog: "Preload the font
// (Rec.)"). The face (`@fontsource-variable/inter`, imported first in main.ts) was fetched only when text first
// needed it, so a list's rows could be laid out in the system font and grow when Inter arrived (locally they do, by
// 21 to 42 px a row; on CI's Linux WebKit such growth, measured after a script's scroll, moved the view). Asking the
// font set for the face here starts its Latin file's fetch with the app's first code, before anything is drawn.
// Not a `<link rel="preload">`: WebKit fetches a same-origin font in no-cors mode and Chromium in cors mode, so a
// preload link matches one engine's request and is fetched twice in the other (measured on the dev server, S1030);
// the font set fetches exactly what the face names, once, in each engine, and there is no second URL to drift from
// the CSS. `font-display` stays `swap` (the face's own): `block` would hide every word for up to 3 s when the file is
// slow; `optional` could keep the system font for a whole visit.

/** The face and a Latin letter: the file of the face whose range holds it. */
export const PRELOADED_FONT = '1em "Inter Variable"'

/** Starts loading the face now; a failure (no font set, a file that cannot load) leaves the system font, as before. */
export function preloadFont(
  fonts: Pick<FontFaceSet, 'load'> | null = 'fonts' in document ? document.fonts : null,
): void {
  if (fonts === null) return
  fonts.load(PRELOADED_FONT, 'A').catch(() => undefined)
}
