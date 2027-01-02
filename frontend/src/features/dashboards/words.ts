// The page's words for what the backend says with a template and its values (S2538; B-core B.3: "the window composes its
// sentence from `template` and `args`"). Text only: the values are the recipe's own, and are never markup.
import type { DashboardIssue } from '../../api/schemas'

/** `template` with each `{name}` filled from `args`, in one pass, so a value that looks like a hole stays as it is. */
export const filled = (template: string, args: Readonly<Record<string, string | number>>): string =>
  template.replace(/\{([a-z_]+)\}/g, (hole, name: string) => (Object.hasOwn(args, name) ? String(args[name]) : hole))

/** The first error of `issues`, or null. */
export function firstError(issues: readonly DashboardIssue[]): string | null {
  const error = issues.find((i) => i.severity === 'error')
  return error === undefined ? null : filled(error.template, error.args)
}
