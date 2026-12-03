// What the shell shows for one answer of `GET /api/switch` (CAP-WS-SWITCH; S0195; the owner's picks on the switch
// mock-up, 2026-11-30: "A1, B2, C2. The rest looks good." and "D1"). Pure (INV-12): the switch's table is the
// server's (S0188, `app.workspaces.switch`); these functions only say which card shows, with which of the answer's
// actions, and which workspace the shell has open once a switch has run (the boot's answer is no longer the open
// workspace then; ADR-0018: no server-side "current workspace", the switch's answer names it). Every text is the
// server's, except the approved frontend words: "Checking <workspace>…", "Checking for unfinished saves…",
// "Opening <workspace>…", "Stay in <workspace>", "Back to <workspace>", "Retry", "Keep the files as they are now", and
// the file list's descriptions of what stands at a path (its kind and size).
// "Open another workspace" (S0196, BL-0333; the boards BootInShell and the switch mock-up's boot variants) is the last
// choice on a boot problem of the workspace's own (never the app's problem, where no workspace may open, nor the boot's
// engine problem) and on a switch's end that left nothing open (no previous workspace, so no Back or Stay); it opens
// the switcher list. Not offered, for want of a route (BL-0347): Show both / Show it, so no delete either (B2 enables a
// delete only after its Show); "Choose its new place…" and "Forget" (BL-0342, BL-0333); Copy diagnostics (BL-0333).
import type { BlockedProblem, BootData, DriveNotice, SwitchData, WorkspaceProblem } from '../../api/schemas'
import { problemNextStep } from '../../components/app/errorFacts'
import { formatCount } from '../../domain/format'

/** A registered workspace the shell can name, and name in a press (`key`; null when the registry does not know it). */
interface Workspace {
  readonly name: string
  readonly path: string
  readonly key: string | null
}

/** `another`: Open another workspace (S0196, BL-0333): the shell opens the switcher list; it names no key. */
export type ChoiceAction = 'retry' | 'keep' | 'back' | 'stay' | 'another'

export interface Choice {
  readonly action: ChoiceAction
  readonly label: string
}

/** One line of the blocked screen's file list (B2: for reading; every action is a choice below it). */
interface FileRow {
  readonly name: string
  readonly detail: string
}

/** A server text split for a dialog: its first sentence the title, the rest the body. */
export interface Confirmation {
  readonly title: string
  readonly body: string
}

/** A line above a screen's message: an action's outcome or a refused press, in the server's words. */
export interface Strip {
  readonly tone: 'info' | 'warning' | 'error'
  readonly title: string
  readonly body: string | null
}

/** A screen that tells why a workspace did not open, with its ways on. `target` is the key Retry and Keep name,
 * `back` the key Back names; `files` non-null makes it the blocked screen (B2). */
export interface ProblemScreen {
  readonly heading: string
  readonly cause: string | null
  readonly nextStep: string | null
  readonly choices: readonly Choice[]
  readonly target: string | null
  readonly back: string | null
  readonly keep: (Confirmation & { readonly confirm: string }) | null
  readonly files: readonly FileRow[] | null
  readonly acted: Strip | null
  /** Where focus goes on arrival (the Keyboard board): Retry on a cancelled or not-opened screen, else the heading. */
  readonly focus: 'heading' | 'retry'
}

export type SwitchScreen =
  | { kind: 'progress'; heading: string; detail: string | null; stay: string | null; cancel: boolean }
  | { kind: 'problem'; problem: ProblemScreen; escStays: boolean }
  | { kind: 'broken'; heading: string; lead: string | null }

export type SwitchShell =
  /** No switch has run (or none to show): the boot's answer decides. */
  | { kind: 'none' }
  /** A switch ended with `workspace` open; `stayed`: the workspace that was open before stays (focus to its button);
   * `drives`: the open's drive notices (S0212), null when this answer opened nothing (the workspace stayed open). */
  | { kind: 'open'; workspace: Workspace; stayed: boolean; drives: readonly DriveNotice[] | null }
  /** A card in the main region (A1). `busy`: a switch is under way (shortcuts silent); `sidebar` the workspace the
   * sidebar names meanwhile (the open one until it closes, none after). */
  | { kind: 'screen'; screen: SwitchScreen; busy: boolean; sidebar: Workspace | null }

const UNDER_WAY = new Set<SwitchData['phase']>(['ASSESSING', 'CLOSING', 'RECOVERING', 'OPENING'])

/** How often the shell asks again: only while a switch is under way (as the boot, S0184). */
const SWITCH_POLL_MS = 500

export function switchPollMs(data: SwitchData | undefined): number | false {
  return data !== undefined && UNDER_WAY.has(data.phase) ? SWITCH_POLL_MS : false
}

/** A server text split after its first sentence ("Quit now? The change…" → "Quit now?" and the rest). */
export function splitSentence(text: string): Confirmation {
  const m = /^(.+?[.?!])\s+(\S[\s\S]*)$/.exec(text)
  return m === null ? { title: text, body: '' } : { title: m[1] ?? text, body: m[2] ?? '' }
}

/** `acknowledged`: the user pressed Stay on a "needs the user" end (nothing on the server changes for it). */
export function switchShell(data: SwitchData | undefined, acknowledged: boolean): SwitchShell {
  if (data === undefined) return { kind: 'none' }
  const target = data.target
  const previous = data.previous
  switch (data.phase) {
    case 'ASSESSING':
    case 'CLOSING':
      return {
        kind: 'screen',
        busy: true,
        sidebar: previous,
        screen: {
          kind: 'progress',
          heading: data.text ?? `Checking ${target?.name ?? ''}…`,
          detail: null,
          stay: data.stay && previous !== null ? `Stay in ${previous.name}` : null,
          cancel: false,
        },
      }
    case 'RECOVERING':
    case 'OPENING':
      return {
        kind: 'screen',
        busy: true,
        sidebar: null,
        screen: {
          kind: 'progress',
          heading: data.phase === 'RECOVERING' ? 'Checking for unfinished saves…' : `Opening ${target?.name ?? ''}…`,
          detail: data.job?.text ?? null,
          stay: null,
          cancel: data.job?.cancel === true,
        },
      }
    case 'BROKEN': {
      const words = splitSentence(data.end?.message ?? '')
      return {
        kind: 'screen',
        busy: false,
        sidebar: null,
        screen: { kind: 'broken', heading: words.title, lead: words.body === '' ? null : words.body },
      }
    }
    case 'IDLE':
      break
  }
  const end = data.end
  if (end === null || target === null) return { kind: 'none' }
  switch (end.outcome) {
    case 'OPENED':
      return {
        kind: 'open',
        workspace: { name: end.workspace?.name ?? target.name, path: target.path, key: target.key },
        stayed: false,
        drives: end.workspace?.drive_notices ?? [],
      }
    case 'STAYED':
      return previous === null ? { kind: 'none' } : { kind: 'open', workspace: previous, stayed: true, drives: null }
    case 'NEEDS_USER':
      if (acknowledged && previous !== null && end.actions.includes('stay'))
        return { kind: 'open', workspace: previous, stayed: true, drives: null }
      break
    case 'BROKEN': // pragma: the phase is BROKEN then (above)
    case 'CANCELLED':
    case 'NOT_OPENED':
      break
  }
  const problem = end.workspace?.problem ?? null
  const choices: Choice[] = []
  // A press names a workspace by its key: no choice is shown whose press would name none (round 1).
  const named = nonEmpty(target.key)
  if (named && end.actions.includes('retry')) choices.push({ action: 'retry', label: 'Retry' })
  const blocked = problem?.code === 'RECOVERY_BLOCKED' ? problem : null
  const keep = blocked === null || !named ? null : keepOffer(blocked)
  if (keep !== null) choices.push({ action: 'keep', label: 'Keep the files as they are now' })
  const back = end.actions.includes('back') && previous !== null && nonEmpty(previous.key) ? previous : null
  if (back !== null) choices.push({ action: 'back', label: `Back to ${back.name}` })
  const stays = end.actions.includes('stay') && previous !== null
  if (stays) choices.push({ action: 'stay', label: `Stay in ${previous.name}` })
  if (previous === null) choices.push(ANOTHER)
  const retryFirst = (end.outcome === 'CANCELLED' || end.outcome === 'NOT_OPENED') && blocked === null
  return {
    kind: 'screen',
    busy: false,
    sidebar: end.outcome === 'NEEDS_USER' ? previous : null,
    screen: {
      kind: 'problem',
      escStays: stays,
      problem: {
        heading: end.message ?? problem?.message ?? '',
        cause: problem?.cause ?? null,
        nextStep: problem === null ? null : problemNextStep(problem), // S0203: the sentence only where the base had it
        choices,
        target: named ? target.key : null,
        back: back?.key ?? null,
        keep,
        files: blocked === null ? null : fileRows(blocked),
        acted: end.acted === null ? null : actedStrip(end.acted),
        focus: retryFirst && choices[0]?.action === 'retry' ? 'retry' : 'heading',
      },
    },
  }
}

/** The boot's problem screen with its ways out (S0195, BL-0333): Retry for a retryable problem of a workspace the
 * registry knows (the press names its key), and on the blocked screen Retry and Keep as its answer offers them; last,
 * Open another workspace (S0196). No Back or Stay at boot (nothing is open), and none of these for the app's own
 * problem or the boot's engine problem. Null when the boot shows no problem. */
export function bootProblemScreen(data: BootData): ProblemScreen | null {
  const app = data.app.problem
  const engine = data.engine
  const problem: WorkspaceProblem | null = data.workspace?.problem ?? null
  const shown = app ?? engine ?? problem
  if (shown === null) return null
  const key = app === null && engine === null ? (data.workspace?.key ?? null) : null
  const blocked = problem?.code === 'RECOVERY_BLOCKED' && shown === problem ? problem : null
  const choices: Choice[] = []
  let keep: ProblemScreen['keep'] = null
  if (key !== null && problem !== null) {
    const retry = blocked === null ? problem.retryable : blocked.actions.includes('retry')
    if (retry) choices.push({ action: 'retry', label: 'Retry' })
    keep = blocked === null ? null : keepOffer(blocked)
    if (keep !== null) choices.push({ action: 'keep', label: 'Keep the files as they are now' })
  }
  if (app === null && engine === null && problem !== null) choices.push(ANOTHER)
  return {
    heading: shown.message,
    cause: shown.cause,
    nextStep: shown === problem ? problemNextStep(problem) : shown.next_step,
    choices,
    target: key,
    back: null,
    keep,
    files: blocked === null ? null : fileRows(blocked),
    acted: null,
    focus: 'heading',
  }
}

const nonEmpty = (key: string | null): key is string => key !== null && key !== ''

const ANOTHER: Choice = { action: 'another', label: 'Open another workspace' }

function keepOffer(p: BlockedProblem): ProblemScreen['keep'] {
  if (!p.actions.includes('keep')) return null
  const offer = p.offers.find((o) => o.kind === 'keep')
  return offer === undefined ? null : { confirm: offer.confirm, ...splitSentence(offer.text) }
}

function actedStrip(acted: NonNullable<NonNullable<SwitchData['end']>['acted']>): Strip {
  const tone = acted.outcome === 'DONE' ? 'info' : acted.outcome === 'UNKNOWN' ? 'warning' : 'error'
  return { tone, title: acted.text, body: acted.cause }
}

const KINDS: Record<string, string> = { file: 'a file', dir: 'a folder', link: 'a link' }

function seen(entry: { kind: string; size: number | null } | null): string[] {
  if (entry === null) return ['nothing is there now']
  const kind = KINDS[entry.kind] ?? 'something else'
  return entry.size === null ? [kind] : [kind, `${formatCount(entry.size)} bytes`]
}

/** The last name of a path the engine sent (either separator: the engine's paths are the OS's own). */
function lastName(path: string): string {
  const cut = Math.max(path.lastIndexOf('/'), path.lastIndexOf('\\'))
  return cut < 0 ? path : path.slice(cut + 1)
}

function folderOf(path: string): string {
  const cut = Math.max(path.lastIndexOf('/'), path.lastIndexOf('\\'))
  return cut <= 0 ? path : path.slice(0, cut)
}

function fileRows(p: BlockedProblem): FileRow[] {
  return p.files.flatMap((f) => {
    const where = `In ${folderOf(f.path)}`
    const what = !f.reachable
      ? ['its folder could not be read']
      : f.created && f.now !== null
        ? [`${seen(f.now)[0] ?? ''} the save was creating`, ...seen(f.now).slice(1)]
        : seen(f.now)
    const rows: FileRow[] = [{ name: lastName(f.path), detail: [where, ...what].join(' · ') }]
    for (const k of f.kept) {
      rows.push({
        name: lastName(k.path),
        detail: ["Kept copy, the other program's version", ...seen(k.now)].join(' · '),
      })
    }
    return rows
  })
}
