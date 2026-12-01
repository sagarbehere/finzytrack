// One form's errors (ADR-0035's `useFieldErrors`, L9-06; S0200; visual-language §9). One per form, beside its `Field`s.
// Client checks come from the caller's pure `validate(values)`; when they show is the owner's pick F2 (2026-12-01,
// "Refined F2b (Recommended)"): a field is checked when the user leaves it with content, an empty required field is
// flagged only on Save, and an error that shows follows the field's value live until it is fixed; a field that shows no
// error is checked again only when the user leaves it with content, or on Save (S0200 verifier V1). A Save with an
// error (`submit()` → null) moves focus to the first field in error, in the fields' order (F8a). A Save that passes
// returns an attempt; the server's located issues (`AppError.issues`, JSON-pointer paths, ARCHITECTURE.md §6.2) come
// back through `present(thrown, { form: target(attempt) })` (`app/errors`), which marks a field only for the latest
// attempt of a form still open and only while the field holds the value that was sent; anything it cannot place is
// toasted there, so a failed save is never silent. Two issues on one field are shown together on it. Enter in a one-
// line field saves (F9a, `onEnter` on the form element), as the browser's own Enter does: never while the form's submit
// button is disabled (a save in flight), nor while text is being composed. It takes issues by their shape: this layer
// imports neither `src/api` nor `src/app` (eslint.boundaries.js). Values are compared with `Object.is`, so a field's
// value is its text (DateField's and MoneyInput's too, BL-0360).
import { computed, nextTick, onScopeDispose, shallowRef, useId, watch } from 'vue'

/** A located problem of an invalid request, as the API sends it (`api/errors.ts`'s `Issue`). */
interface Issue {
  readonly path: string
  readonly message: string
}

/** What `present(thrown, { form })` places an `invalid` answer's issues through. */
export interface FormTarget {
  /** Marks each issue on its field; true only when every issue was placed (none left for a toast). */
  place(issues: readonly Issue[]): boolean
}

export interface Attempt<V> {
  readonly token: number
  /** The values sent, as they were when Save was pressed. */
  readonly values: Readonly<V>
}

export interface FieldErrorsOptions<N extends string, V extends Record<N, unknown>> {
  /** The form's fields in reading order: the order focus looks for the first error in. */
  readonly fields: readonly N[]
  readonly values: () => V
  /** The client checks, pure: a message per field in error, null or absent otherwise. */
  readonly validate: (values: V) => Partial<Record<N, string | null>>
  /** A field's path in the server's issues, when it is not `/<name>`. */
  readonly paths?: Partial<Record<N, string>>
}

const hasContent = (value: unknown): boolean =>
  value !== null && value !== undefined && (typeof value !== 'string' || value.trim() !== '')

/** The input types whose Enter submits a form (a one-line text field). */
/** The key code a browser gives a key event that belongs to an IME composition. `keyCode` is deprecated, but WebKit
 * sends the Enter that ends a composition with `isComposing` false and only this code to tell it apart, so it is read
 * through a plain type (the one place it is read). */
const COMPOSING = 229
const imeKey = (event: KeyboardEvent): boolean => (event as { readonly keyCode?: number }).keyCode === COMPOSING
const LINE_INPUTS = new Set(['text', 'search', 'email', 'tel', 'url', 'password', 'number', 'date'])

export function useFieldErrors<N extends string, V extends Record<N, unknown>>(options: FieldErrorsOptions<N, V>) {
  const prefix = `ft-field-${useId()}`
  /** The fields whose client error shows: it follows the value live, and the field leaves this set once fixed. */
  const shown = shallowRef<ReadonlySet<N>>(new Set())
  const server = shallowRef<ReadonlyMap<N, { message: string; sent: unknown }>>(new Map())
  let token = 0
  let closed = false
  onScopeDispose(() => {
    closed = true
  })

  const client = computed(() => options.validate(options.values()))
  const clientError = (name: N): string | null => client.value[name] ?? null
  /** Show the client errors of these fields now (a field with none shows nothing and is not followed). */
  function check(names: readonly N[]): void {
    shown.value = new Set([...shown.value, ...names.filter((name) => clientError(name) !== null)])
  }
  // A shown error that is fixed stops being followed: the field is checked again when the user leaves it or saves.
  watch(client, () => {
    const still = [...shown.value].filter((name) => clientError(name) !== null)
    if (still.length !== shown.value.size) shown.value = new Set(still)
  })

  function error(name: N): string | null {
    const fromClient = shown.value.has(name) ? clientError(name) : null
    if (fromClient !== null) return fromClient
    const fromServer = server.value.get(name)
    return fromServer !== undefined && Object.is(options.values()[name], fromServer.sent) ? fromServer.message : null
  }

  const id = (name: N): string => `${prefix}-${name}`

  function focusFirstError(): void {
    void nextTick(() => {
      const first = options.fields.find((name) => error(name) !== null)
      if (first !== undefined) document.getElementById(id(first))?.focus()
    })
  }

  function leave(name: N): void {
    if (hasContent(options.values()[name])) check([name])
  }

  function submit(): Attempt<V> | null {
    server.value = new Map()
    check(options.fields)
    if (shown.value.size > 0) {
      focusFirstError()
      return null
    }
    token += 1
    return { token, values: { ...options.values() } }
  }

  function target(attempt: Attempt<V>): FormTarget {
    return {
      place(issues) {
        if (closed || attempt.token !== token || issues.length === 0) return false
        const marks = new Map(server.value)
        let all = true
        for (const issue of issues) {
          const name = options.fields.find((f) => (options.paths?.[f] ?? `/${f}`) === issue.path)
          if (name === undefined || !Object.is(options.values()[name], attempt.values[name])) {
            all = false
            continue
          }
          // two issues on one field are both shown, in the server's order (S0200 verifier V2)
          const before = marks.get(name)?.message
          marks.set(name, {
            message: before === undefined ? issue.message : `${before} ${issue.message}`,
            sent: attempt.values[name],
          })
        }
        server.value = marks
        focusFirstError()
        return all
      },
    }
  }

  /** The form opened again: every error and check is forgotten, and an answer still on its way marks nothing. */
  function reset(): void {
    token += 1
    shown.value = new Set()
    server.value = new Map()
  }

  /** The form element's keydown: Enter in a one-line field submits the form (F9a). Not in a multi-line field, not
   * while text is being composed (an IME: `isComposing`, or WebKit's key code 229 for the Enter that ends a
   * composition), not when something inside already took the key (an open list), and not while the form's submit
   * button is disabled (the browser's own Enter does not submit then either). A form with no submit button of its own
   * (its Save in a dialog's footer) must refuse a second save itself while one is in flight. */
  function onEnter(event: KeyboardEvent): void {
    if (event.key !== 'Enter' || event.isComposing || imeKey(event) || event.defaultPrevented) return
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return
    const field = event.target
    if (!(field instanceof HTMLInputElement) || !LINE_INPUTS.has(field.type) || field.form === null) return
    event.preventDefault()
    const submitter = [...field.form.elements].find(
      (el): el is HTMLButtonElement | HTMLInputElement =>
        (el instanceof HTMLButtonElement || el instanceof HTMLInputElement) && el.type === 'submit',
    )
    if (submitter?.disabled === true) return
    field.form.requestSubmit(submitter)
  }

  return { id, error, leave, submit, target, reset, onEnter }
}
