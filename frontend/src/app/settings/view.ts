// The "Allow AI agents" section's state, pure (S0248, BL-0392; shared-layer §4.2): the box shows the switch the
// server answered (never the press before its answer), it is disabled until the first answer and busy (a second
// press ignored, the focus kept) while a press is in flight, and the one-time Claude Desktop setup shows only while agents are allowed.
import type { AgentsData } from '../../api/schemas'

export interface AgentsView {
  /** The box: the switch in force, as the server last answered (off before any answer). */
  readonly checked: boolean
  /** No answer yet: the box takes no press (disabled). */
  readonly waiting: boolean
  /** A press is in flight: a second press is ignored; the box stays enabled, so it keeps the focus. */
  readonly busy: boolean
  /** Claude Desktop's config to paste, shown only while agents are allowed; null otherwise. */
  readonly config: string | null
}

export function agentsView(answer: AgentsData | undefined, pressing: boolean): AgentsView {
  if (answer === undefined) return { checked: false, waiting: true, busy: true, config: null }
  return {
    checked: answer.allowed,
    waiting: false,
    busy: pressing,
    config: answer.allowed ? answer.desktop_config : null,
  }
}

/** What the Copy press says after it: copied, or how to copy by hand (no "copied" claim it cannot back). */
export function copyNote(copied: boolean): string {
  return copied ? 'Copied.' : 'Finzytrack could not copy it. Select the text above and copy it.'
}
