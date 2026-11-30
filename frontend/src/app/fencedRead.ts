// A read that is polled beside presses whose answers are the state after them (the switch's and the quit's routes;
// S0195 round 1, V1). A read sent before a press's answer arrived carries the state before the press; when it answers
// after the press, it must not overwrite the press's answer (after Stay, a stale "Checking…" would bring the card
// back). The answers carry no order of their own (no serial: a phase order cannot tell a new switch from a stale
// answer), so the fence counts the presses' answers it wrote: a read that was sent before the last one gives back
// what the cache holds (that answer, or a newer one) instead of its own. Nothing is aborted: a read cancelled in
// flight is a failed request to the acceptance harness and to the user's network log alike, and dropping its answer
// is all that is needed.
import type { QueryClient, QueryKey } from '@tanstack/vue-query'

interface Read<T> {
  readonly queryKey: QueryKey
  readonly queryFn: (context: { signal: AbortSignal }) => Promise<T>
}

export interface FencedRead<T> extends Read<T> {
  /** Write a press's answer: from now on a read sent earlier gives this answer back instead of its own. */
  write(data: T): void
}

export function fencedRead<T>(client: QueryClient, read: Read<T>): FencedRead<T> {
  let written = 0
  return {
    queryKey: read.queryKey,
    queryFn: async (context) => {
      const sent = written
      const data = await read.queryFn(context)
      return sent === written ? data : (client.getQueryData<T>(read.queryKey) ?? data)
    },
    write(data) {
      written += 1
      client.setQueryData(read.queryKey, data)
    },
  }
}
