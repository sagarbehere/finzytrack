// The outcome a gallery or test server's refusal carries (S1052, BL-1041): the one its code's error carries in the
// contract (`serverOutcomes`), null for a code that carries none (or two: `WRITES_PAUSED`, which no fake server sends).
import { serverOutcomes } from '../../api/errors'

export function outcomeOf(code: string): string | null {
  const outcomes = serverOutcomes(code)
  return outcomes.length === 1 ? (outcomes[0] ?? null) : null
}
