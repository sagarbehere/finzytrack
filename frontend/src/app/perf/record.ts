// The perf specimen's recorder (S0242, BL-0413; A-transactions.md B.1.13): what the perf project
// (`e2e/perf/transactions.spec.ts`) reads back from `window.__ftPerf`. Perf build only (`perf.html`; the app's build
// leaves it out: tests/unit/app/galleryBuild.test.ts). It records, from the page's start:
// - each `transactions.list` answer's arrival at the API layer (`performance.now()`), with its cursor;
// - P5: from the first answer to after the frame that draws block 1 (a check each frame, then a message-channel task,
//   which runs after that frame's paint);
// - `longtask` entries (P7) and Event Timing `keydown` entries of 16 ms or more (P6: the press to the next presented
//   frame, as Chromium measures it);
// - for each keydown, its timestamp to after the next frame (P6's finer in-page time);
// - CSP violations (the specimen runs under the app's policy).
// The controls (`burnData`, `burnKey`, `burnScroll`, `burnLate`) make the page slow on purpose, so the perf project shows each measurement sees
// a slow page.

export interface PerfRecord {
  readonly answers: { at: number; cursor: string | null }[]
  firstPaintMs: number | null
  readonly longTasks: { start: number; duration: number }[]
  readonly keyEvents: { start: number; duration: number }[]
  readonly keyFrames: number[]
  /** For each keydown, the main thread's own work: its task (the first listener to the closing one, Vue's update
   * included) plus its next frame from the frame's start to after its paint (scroll handlers, animation-frame
   * callbacks, style, layout, paint); the wait for that frame left out. */
  readonly keyWork: number[]
  readonly violations: string[]
}

/** Runs `then` in a task after the current frame's paint: call it from a `requestAnimationFrame` callback. */
function afterThisFrame(then: () => void): void {
  const channel = new MessageChannel()
  channel.port1.onmessage = () => {
    channel.port1.close()
    then()
  }
  channel.port2.postMessage(null)
}

/** A busy wait of `ms` (the controls' slow page). */
export function burn(ms: number): void {
  const end = performance.now() + ms
  while (performance.now() < end) {
    // the control's slow page: nothing else may run meanwhile
  }
}

/** When the current press's task ended (its closing listener ran), or NaN. */
let taskEnd = Number.NaN

/** Adds the press task's closing listener; call it after the app has mounted (see `startRecord`). */
export function closeKeyTask(): void {
  window.addEventListener('keydown', () => {
    taskEnd = performance.now()
  })
}

/** Starts recording and exposes the record as `window.__ftPerf`. */
export function startRecord(controls: { burnKey: number }): PerfRecord {
  const record: PerfRecord = {
    answers: [],
    firstPaintMs: null,
    longTasks: [],
    keyEvents: [],
    keyFrames: [],
    keyWork: [],
    violations: [],
  }
  new PerformanceObserver((list) => {
    for (const e of list.getEntries()) record.longTasks.push({ start: e.startTime, duration: e.duration })
  }).observe({ type: 'longtask', buffered: true })
  // `durationThreshold` is Event Timing's (16 ms is its least); TypeScript's DOM types do not name it yet
  new PerformanceObserver((list) => {
    for (const e of list.getEntries())
      if (e.name === 'keydown') record.keyEvents.push({ start: e.startTime, duration: e.duration })
  }).observe({ type: 'event', durationThreshold: 16, buffered: true } as PerformanceObserverInit)
  // A press's work (P6): its task, from this first listener (capture, on the window, added before anything else) to
  // the closing listener `closeKeyTask` adds after the app has mounted (bubble, on the window, so after every listener
  // added at or before mount: the table's with Vue's update, the shell's `useShortcuts`); then its next frame, from the
  // frame's own start (the `requestAnimationFrame` timestamp: before the frame's scroll steps, where the table's scroll
  // handler and the new block's mount run, and before every animation-frame callback) to after its paint. A frame that
  // started before the task ended counts from the task's end, so no time is counted twice.
  window.addEventListener(
    'keydown',
    (event) => {
      const listening = performance.now()
      // NaN until the closing listener runs: a press whose propagation stopped is recorded as NaN (refused by the
      // perf project's arithmetic), never as another press's time
      taskEnd = Number.NaN
      if (controls.burnKey > 0) burn(controls.burnKey)
      const pressed = event.timeStamp
      requestAnimationFrame((frameStart) => {
        const ended = taskEnd
        afterThisFrame(() => {
          const now = performance.now()
          record.keyFrames.push(now - pressed)
          record.keyWork.push(ended - listening + (now - Math.max(frameStart, ended)))
        })
      })
    },
    { capture: true },
  )
  document.addEventListener('securitypolicyviolation', (event) => {
    record.violations.push(`${event.violatedDirective} ${event.blockedURI}`)
  })
  Object.defineProperty(window, '__ftPerf', { value: record })
  return record
}

/** Notes a list answer's arrival; from the first, watches each frame for block 1 drawn (`drawn`) for P5. */
export function noteAnswer(record: PerfRecord, cursor: string | null, drawn: () => boolean): void {
  record.answers.push({ at: performance.now(), cursor })
  if (record.answers.length !== 1) return
  const start = record.answers[0]?.at ?? 0
  const step = () => {
    if (drawn())
      afterThisFrame(() => {
        record.firstPaintMs = performance.now() - start
      })
    else requestAnimationFrame(step)
  }
  requestAnimationFrame(step)
}

/** Whether block 1 is drawn in the page's grid (its `#` cell). */
export function firstBlockDrawn(): boolean {
  for (const body of document.querySelectorAll('[role="grid"] tbody'))
    if (body.querySelector('tr td')?.textContent.trim() === '1') return true
  return false
}
