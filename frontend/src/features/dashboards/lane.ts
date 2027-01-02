// One run at a time for a tab (S2538; B-boards BB1a; S2517 V4: a run that waits holds one of the window's few
// connections). Each of a tab's runs takes its turn in the order it asked; a run nobody wants any more leaves the queue
// and sends nothing. The next begins when the one before has ended, whatever ended it (EP-33: no clock, no race).
import { clientError } from '../../api/errors'

export interface Lane {
  run<T>(signal: AbortSignal, work: () => Promise<T>): Promise<T>
}

export function createLane(): Lane {
  let busy = false
  const waiting: (() => void)[] = []
  const next = () => {
    const go = waiting.shift()
    if (go === undefined) busy = false
    else go()
  }
  function turn(signal: AbortSignal): Promise<void> {
    if (signal.aborted) return Promise.reject(clientError('CLIENT_ABORTED'))
    if (!busy) {
      busy = true
      return Promise.resolve()
    }
    return new Promise((resolve, reject) => {
      const go = () => {
        signal.removeEventListener('abort', leave)
        resolve()
      }
      const leave = () => {
        waiting.splice(waiting.indexOf(go), 1)
        reject(clientError('CLIENT_ABORTED'))
      }
      waiting.push(go)
      signal.addEventListener('abort', leave, { once: true })
    })
  }
  return {
    async run(signal, work) {
      await turn(signal)
      try {
        // it was given the turn, then dropped before it began: nothing is sent
        if (signal.aborted) throw clientError('CLIENT_ABORTED')
        return await work()
      } finally {
        next()
      }
    },
  }
}
