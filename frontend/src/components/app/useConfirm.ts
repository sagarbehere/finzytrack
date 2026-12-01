// One confirmation pattern (ADR-0035, amendment of 2026-11-30; L9-01, L9-02, INV-16; S0197). `useConfirm()` returns
// `confirm(options)`, a promise of the user's answer; the one `ConfirmHost` shows the question with ConfirmDialog
// (an alert dialog, focus on the safe button). The answer is true only from a press of the action: Esc, an outside
// click, the safe button, the asking component unmounting, a second question while one is open and a missing host
// all answer false, and the caller then does nothing. One question at a time, app-wide: a second one is answered false
// at once and never shown or queued, since a queued question could appear after its context changed.
import { computed, getCurrentScope, onScopeDispose, shallowRef } from 'vue'

/** A question, in ConfirmDialog's own words: the title, an optional body, the action's label, the safe button's label
 * ("Cancel" when not given) and whether the action destroys something (the destructive button). */
export interface ConfirmOptions {
  title: string
  body?: string
  action: string
  safe?: string
  destructive?: boolean
}

interface Question {
  readonly options: ConfirmOptions
  readonly returnFocus?: () => HTMLElement | null
  readonly resolve: (answer: boolean) => void
}

const current = shallowRef<Question | null>(null)
/** The mounted hosts, in mount order; the first one shows questions, and the next takes over when it unmounts. */
const hosts = shallowRef<readonly symbol[]>([])

/** The question on screen, for the one `ConfirmHost`: the question itself (not a readonly proxy of it), since an
 * answer is matched by identity. */
export const openQuestion = computed(() => current.value)

/** Answer `question` once; an answer to a question that is no longer open does nothing. */
export function answerQuestion(question: Question, answer: boolean): void {
  if (current.value !== question) return
  current.value = null
  question.resolve(answer)
}

/** A host registers when it mounts; only the first registered one shows questions (a second is a mistake, logged). */
export function claimHost(id: symbol): void {
  if (hosts.value.length > 0)
    console.error('A second ConfirmHost is mounted; only the first one shows questions (ADR-0035).')
  hosts.value = [...hosts.value, id]
}

/** Whether `id` is the host that shows questions now. */
export const isShowingHost = (id: symbol): boolean => hosts.value[0] === id

/** A host leaves (it unmounts). If it was showing questions, an open question is answered false and the next
 * registered host, if any, shows the questions from then on (S0197 verifier V4). */
export function releaseHost(id: symbol): void {
  const showing = isShowingHost(id)
  hosts.value = hosts.value.filter((h) => h !== id)
  if (showing && current.value !== null) answerQuestion(current.value, false)
}

/** How a caller may end its own question: `signal` aborted answers it false and closes it (DialogShell, when its
 * caller closes the form under the question; S0197 verifier V3). `returnFocus`: where focus goes when the question
 * closes, read then (after the answer took effect), instead of back to the element that had it when it opened
 * (PageTabs: the open tab, which is the new one after Discard; S0202). */
export interface AskOptions {
  signal?: AbortSignal
  returnFocus?: () => HTMLElement | null
}

/** Ask one question; the promise resolves with the user's answer. Called in a component's setup, its open question is
 * answered false when that component unmounts. */
export function useConfirm(): (options: ConfirmOptions, ask?: AskOptions) => Promise<boolean> {
  const mine = new Set<Question>()
  if (getCurrentScope()) {
    onScopeDispose(() => {
      for (const q of mine) answerQuestion(q, false)
      mine.clear()
    })
  }
  return (options, ask = {}) =>
    new Promise<boolean>((resolve) => {
      if (ask.signal?.aborted === true) {
        resolve(false)
        return
      }
      if (hosts.value.length === 0) {
        console.error('confirm() was called with no ConfirmHost mounted; the answer is "no" (ADR-0035).')
        resolve(false)
        return
      }
      if (current.value !== null) {
        resolve(false)
        return
      }
      const question: Question = {
        options,
        ...(ask.returnFocus ? { returnFocus: ask.returnFocus } : {}),
        resolve: (answer) => {
          mine.delete(question)
          resolve(answer)
        },
      }
      mine.add(question)
      current.value = question
      ask.signal?.addEventListener(
        'abort',
        () => {
          answerQuestion(question, false)
        },
        { once: true },
      )
    })
}

/** The question a dialog with unsaved changes asks before it closes (DialogShell; the unsaved-change guard of batch 4
 * asks the same one). */
export const DISCARD_CHANGES: Readonly<ConfirmOptions> = Object.freeze({
  title: 'Discard unsaved changes?',
  body: 'Your changes are not saved yet.',
  action: 'Discard',
  safe: 'Cancel',
  destructive: true,
})
