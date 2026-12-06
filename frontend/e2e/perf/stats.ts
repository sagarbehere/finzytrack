// The perf project's arithmetic (A-transactions.md B.1.13; S0242, BL-0413): P5-P7's pass rules and the baseline
// note, pure, so `tests/unit/perf/stats.test.ts` checks them in every suite while the perf project runs only by hand.
// P5-P7's limits are B.1.13's acceptance checks (absolute, from D5) and fail a perf run; a value worse than the
// baseline by more than 20% is only a note (PROCESS.md §6: thresholds catch accidents; never a failure).

/** P5: 100 blocks painted within this many ms of the data arriving (the median of the loads). */
export const P5_LIMIT_MS = 100
/** P6 (restated by the orchestrator, 2026-12-05; A-transactions.md B.1.13): the press's own main-thread work (its
 * listeners, Vue's update and the next frame's render, without the wait for that frame), the 95th percentile, at most
 * this many ms. Event Timing's press-to-presented-frame p95 is printed beside it as a report only. */
export const P6_LIMIT_MS = 16
/** Event Timing's least `durationThreshold`: only presses of this many ms or more are reported. */
export const EVENT_THRESHOLD_MS = 16
/** P7: no long task over this many ms (a `longtask` entry is one by definition). */
export const P7_LIMIT_MS = 50
/** A 1-minute load at or over this marks a run "under load: rerun" (B.1.13: never reported). */
export const QUIET_LOAD = 4
/** A value worse than the baseline by more than this share is noted. */
const BASELINE_MARGIN = 0.2

function checked(values: readonly number[]): number[] {
  if (values.length === 0) throw new Error('no values: the measurement did not run')
  for (const v of values) if (!Number.isFinite(v)) throw new Error(`not a number among the values: ${String(v)}`)
  return [...values].sort((a, b) => a - b)
}

/** The nearest-rank percentile: the value at rank ceil(share × n), 1-based, of the sorted values. */
export function nearestRank(values: readonly number[], share: number): number {
  if (!(share > 0 && share <= 1)) throw new Error(`share must be in (0, 1], not ${String(share)}`)
  const sorted = checked(values)
  return sorted[Math.ceil(share * sorted.length) - 1] ?? Number.NaN
}

export const median = (values: readonly number[]): number => nearestRank(values, 0.5)

/** Event Timing's 95th percentile (P6's report, never its check) when Chromium reports only the presses at or over `threshold` ms (Event Timing's
 * `durationThreshold`): the `presses - reported.length` presses it did not report are under it. Null when rank 95% is
 * one of those (the percentile is under the threshold), else the reported value at that rank. */
export function reportedP95(reported: readonly number[], presses: number, threshold: number): number | null {
  if (!(presses > 0)) throw new Error('no presses: the measurement did not run')
  if (reported.length > presses) throw new Error(`more reports (${String(reported.length)}) than presses`)
  for (const v of reported)
    if (!(v >= threshold)) throw new Error(`a report under the threshold (${String(v)} < ${String(threshold)})`)
  const unreported = presses - reported.length
  const rank = Math.ceil(0.95 * presses)
  if (rank <= unreported) return null
  return checked(reported)[rank - unreported - 1] ?? Number.NaN
}

export const p5Passes = (loads: readonly number[]): boolean => median(loads) <= P5_LIMIT_MS

/** P6: the 95th percentile (nearest rank) of the presses' own work at most P6_LIMIT_MS. */
export const p6Passes = (work: readonly number[]): boolean => nearestRank(work, 0.95) <= P6_LIMIT_MS

/** P7: no long task over the limit, in a run that read past the page bound (pages left) and read backwards (pages
 * came back); a run that did neither measured nothing of what P7 is about and is refused, not passed. */
export function p7Passes(run: {
  longTasks: readonly number[]
  forwardReads: number
  backwardReads: number
  heldBound: number
}): boolean {
  if (run.forwardReads < run.heldBound || run.backwardReads < 1)
    throw new Error(
      `not measured: ${String(run.forwardReads)} pages read forwards (pages leave only past ${String(run.heldBound)}),` +
        ` ${String(run.backwardReads)} backwards`,
    )
  return run.longTasks.every((d) => d <= P7_LIMIT_MS)
}

/** A time or load to one decimal, for the run's printout (not money: INV-06's `toFixed` ban stays). */
export const oneDecimal = (value: number): string => String(Math.round(value * 10) / 10)

/** A note when `now` is worse than the baseline's value by more than BASELINE_MARGIN; null otherwise or with no
 * baseline value. Never a failure. */
export function baselineNote(what: string, now: number, base: number | undefined): string | null {
  if (base === undefined) return null
  if (now <= base * (1 + BASELINE_MARGIN)) return null
  return `${what}: ${oneDecimal(now)} ms against ${oneDecimal(base)} ms in the baseline (more than ${String(BASELINE_MARGIN * 100)}% worse)`
}
