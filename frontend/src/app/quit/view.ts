// What the shell shows for one answer of `GET /api/app/quiesce` (S0195; the owner's pick C2 on the switch mock-up,
// 2026-11-30; engine-jobs §9.3 steps 2-3, failure-modes S7). Pure (INV-12): the quit's state is the server's (S0189).
// Quit anyway acts only on the confirmation the user read: its press carries the shown answer's facts, and an answer
// of FINISHING to it means the facts changed, so the screen shows the new confirmation and never re-sends (S0189
// round 1). At DONE the heading is the server's `msg:unavailable.closing` ("Finzytrack is closing.", S0195 round 1, V4);
// the shell's stop on DONE is BL-0095.
import type { QuitConfirmed, QuitData } from '../../api/schemas'
import { splitSentence, type Confirmation } from '../switch/view'

export type QuitScreen =
  | { kind: 'none' }
  | { kind: 'finishing'; heading: string; confirmation: Confirmation | null }
  | { kind: 'closing'; heading: string }

/** How often the shell asks again: only while the quit is finishing. */
const QUIT_POLL_MS = 500
/** §5.4's display delay: Quit anyway appears only once the wait is no longer instant (C2). */
export const DISPLAY_DELAY_MS = 2000

export function quitPollMs(data: QuitData | undefined): number | false {
  return data?.phase === 'FINISHING' ? QUIT_POLL_MS : false
}

export function quitScreen(data: QuitData | undefined): QuitScreen {
  if (data === undefined || data.phase === 'IDLE') return { kind: 'none' }
  if (data.phase === 'DONE') return { kind: 'closing', heading: data.text ?? '' }
  return {
    kind: 'finishing',
    heading: data.text ?? '',
    confirmation: data.quit_anyway && data.confirm !== null ? splitSentence(data.confirm) : null,
  }
}

/** The facts the Quit anyway press confirms: exactly those of the answer the confirmation was built from. */
export function confirmedFacts(shown: QuitData): QuitConfirmed {
  return { saving: shown.saving, waiting: shown.waiting, recovering: shown.recovering, making: shown.making }
}

/** What the answer to Quit anyway means: `done` (nothing left), `again` (the confirmation the user read is no
 * longer true: show the new one, never re-send), `idle` (no quit). */
export function pressResult(answer: QuitData): 'done' | 'again' | 'idle' {
  return answer.phase === 'DONE' ? 'done' : answer.phase === 'FINISHING' ? 'again' : 'idle'
}
