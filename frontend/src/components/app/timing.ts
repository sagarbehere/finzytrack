// The times a waiting screen keeps (S0203; the owner's pick E2a on the batch 5 mock-up, 2026-12-01). One place, so the
// loading look, the quit card and a later job's phase never drift apart. Nothing ends by these times: a slow read and
// a hung one look the same (engine-jobs §5.4, ADR-0064); they only change what the user sees.

/** A wait shorter than this shows nothing (no flash for a fast read). */
export const LOADING_DELAY_MS = 300
/** A loading look, once shown, stays at least this long (no flicker when the answer comes just after it). */
export const LOADING_MIN_MS = 500
/** engine-jobs §5.4's display delay: after it a wait says "Still working…" (the quit card's Quit anyway too). */
export const DISPLAY_DELAY_MS = 2000
/** The words after the display delay: engine-jobs §11's `msg:still_working`. */
export const STILL_WORKING = 'Still working…'
