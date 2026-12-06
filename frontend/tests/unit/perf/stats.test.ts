// @vitest-environment node
// [BL-0413] The perf project's arithmetic (A-transactions.md B.1.13; S0242): the pass rules of P5-P7 and the
// baseline note, as pure functions, so they run in every suite even though the perf project runs only by hand.
// Must not pass: 11 of 200 presses over 16 ms passing P6; a missing measurement read as zero; a baseline regression
// failing a run (it is a note).
import { describe, expect, it } from 'vitest'

import {
  baselineNote,
  median,
  nearestRank,
  oneDecimal,
  P5_LIMIT_MS,
  P6_LIMIT_MS,
  p5Passes,
  p6Passes,
  p7Passes,
  reportedP95,
} from '../../../e2e/perf/stats'

describe('[BL-0413] nearest-rank percentiles', () => {
  it('takes the value at rank ceil(p × n), 1-based, of the sorted values', () => {
    expect(nearestRank([5, 1, 4, 2, 3], 0.5)).toBe(3)
    expect(nearestRank([5, 1, 4, 2, 3], 0.95)).toBe(5)
    expect(nearestRank([5, 1, 4, 2, 3], 0.2)).toBe(1)
    expect(nearestRank([7], 0.95)).toBe(7)
    const hundred = Array.from({ length: 100 }, (_, i) => i + 1)
    expect(nearestRank(hundred, 0.95)).toBe(95)
  })

  it('refuses no values and a share outside (0, 1] (must not pass: a missing measurement read as zero)', () => {
    expect(() => nearestRank([], 0.5)).toThrow(/no values/)
    expect(() => nearestRank([1], 0)).toThrow(/share/)
    expect(() => nearestRank([1], 1.5)).toThrow(/share/)
    expect(() => median([])).toThrow(/no values/)
    expect(() => nearestRank([1, Number.NaN], 0.5)).toThrow(/not a number/)
  })

  it('the median of five loads is the third smallest', () => {
    expect(median([90, 30, 300, 40, 50])).toBe(50)
  })
})

describe("[BL-0413] P6's report: Event Timing's 95th percentile when Chromium reports only presses of 16 ms or more", () => {
  it('counts the presses it did not report as under the threshold', () => {
    // 200 presses, none reported: every press was under 16 ms
    expect(reportedP95([], 200, 16)).toBeNull()
    // 10 slow presses of 200: rank 190 is still an unreported one
    expect(
      reportedP95(
        Array.from({ length: 10 }, () => 24),
        200,
        16,
      ),
    ).toBeNull()
    // 11: rank 190 is the smallest reported value
    expect(
      reportedP95(
        Array.from({ length: 11 }, () => 24),
        200,
        16,
      ),
    ).toBe(24)
    // 20 at exactly 16 and 10 at 24: rank 190 is a 16
    expect(
      reportedP95([...Array.from({ length: 20 }, () => 16), ...Array.from({ length: 10 }, () => 24)], 200, 16),
    ).toBe(16)
  })

  it("P6 checks the presses' own work: p95 ≤ 16 ms passes, over fails (must not pass)", () => {
    expect(P6_LIMIT_MS).toBe(16)
    const quick = Array.from({ length: 190 }, () => 2)
    // 10 heavy presses of 200: rank 190 is still a quick one
    expect(p6Passes([...quick, ...Array.from({ length: 10 }, () => 40)])).toBe(true)
    // 11: rank 190 is a heavy one
    expect(p6Passes([...quick.slice(1), ...Array.from({ length: 11 }, () => 40)])).toBe(false)
    expect(p6Passes(Array.from({ length: 200 }, () => 16))).toBe(true)
    expect(p6Passes(Array.from({ length: 200 }, () => 16.1))).toBe(false)
    // a press whose work was not recorded (NaN) or no presses at all is never a pass
    expect(() => p6Passes([...quick, Number.NaN])).toThrow(/not a number/)
    expect(() => p6Passes([])).toThrow(/no values/)
  })

  it('refuses more reports than presses, a report under the threshold and no presses', () => {
    expect(() => reportedP95([24, 24], 1, 16)).toThrow(/more reports/)
    expect(() => reportedP95([8], 200, 16)).toThrow(/under the threshold/)
    expect(() => reportedP95([], 0, 16)).toThrow(/no presses/)
  })
})

describe('[BL-0413] P5 and P7 pass rules', () => {
  it('P5: the median of the loads at most 100 ms', () => {
    expect(P5_LIMIT_MS).toBe(100)
    expect(p5Passes([40, 60, 101, 300, 500])).toBe(false)
    expect(p5Passes([40, 60, 100, 300, 500])).toBe(true)
    expect(p5Passes([40, 60, 100, 300, 20])).toBe(true)
    expect(p5Passes([101, 101, 101])).toBe(false)
    expect(() => p5Passes([])).toThrow(/no values/)
  })

  it('P7: no long task, and only when pages both left and came back (must not pass: an unmeasured run)', () => {
    expect(p7Passes({ longTasks: [], forwardReads: 99, backwardReads: 90, heldBound: 10 })).toBe(true)
    expect(p7Passes({ longTasks: [51], forwardReads: 99, backwardReads: 90, heldBound: 10 })).toBe(false)
    // the boundary: 10 pages read forwards after the first is 11 pages, one more than the bound holds
    expect(p7Passes({ longTasks: [], forwardReads: 10, backwardReads: 1, heldBound: 10 })).toBe(true)
    expect(() => p7Passes({ longTasks: [], forwardReads: 9, backwardReads: 1, heldBound: 10 })).toThrow(/not measured/)
    // pages never left (the run read fewer pages than the bound holds) or never came back
    expect(() => p7Passes({ longTasks: [], forwardReads: 5, backwardReads: 0, heldBound: 10 })).toThrow(/not measured/)
    expect(() => p7Passes({ longTasks: [], forwardReads: 99, backwardReads: 0, heldBound: 10 })).toThrow(/not measured/)
  })
})

describe('[BL-0413] the baseline comparison reports, never fails', () => {
  it('notes a value more than 20% worse than the baseline', () => {
    expect(baselineNote('P5 median', 121, 100)).toMatch(/P5 median: 121 ms against 100 ms in the baseline/)
    expect(baselineNote('P5 median', 120, 100)).toBeNull()
    expect(baselineNote('P5 median', 50, 100)).toBeNull()
  })

  it('prints one decimal', () => {
    expect(oneDecimal(12.345)).toBe('12.3')
    expect(oneDecimal(16)).toBe('16')
  })

  it('notes nothing without a baseline value, and a first long task over a baseline of none', () => {
    expect(baselineNote('P5 median', 500, undefined)).toBeNull()
    expect(baselineNote('P7 longest task', 0, 0)).toBeNull()
    expect(baselineNote('P7 longest task', 60, 0)).toMatch(/60 ms against 0 ms/)
  })
})
