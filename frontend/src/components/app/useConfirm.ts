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
  readonly resolve: (answer: boolean) => void
}

const current = shallowRef<Question | null>(null)
let host: symbol | null = null

/** The question on screen, for the one `ConfirmHost`: the question itself (not a readonly proxy of it), since an
 * answer is matched by identity. */
export const openQuestion = computed(() => current.value)

/** Answer `question` once; an answer to a question that is no longer open does nothing. */
export function answerQuestion(question: Question, answer: boolean): void {
  if (current.value !== question) return
  current.value = null
  question.resolve(answer)
}

/** A host claims the right to show questions; only the first mounted one gets it (a second renders nothing). */
export function claimHost(id: symbol): boolean {
  if (host !== null) {
    console.error('A second ConfirmHost is mounted; only the first one shows questions (ADR-0035).')
    return false
  }
  host = id
  return true
}

/** The host that claimed gives the right back (it unmounts): an open question is answered false. */
export function releaseHost(id: symbol): void {
  if (host !== id) return
  host = null
  if (current.value !== null) answerQuestion(current.value, false)
}

/** Ask one question; the promise resolves with the user's answer. Called in a component's setup, its open question is
 * answered false when that component unmounts. */
export function useConfirm(): (options: ConfirmOptions) => Promise<boolean> {
  const mine = new Set<Question>()
  if (getCurrentScope()) {
    onScopeDispose(() => {
      for (const q of mine) answerQuestion(q, false)
      mine.clear()
    })
  }
  return (options) =>
    new Promise<boolean>((resolve) => {
      if (host === null) {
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
        resolve: (answer) => {
          mine.delete(question)
          resolve(answer)
        },
      }
      mine.add(question)
      current.value = question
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
