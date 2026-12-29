// Who a party of a change is, in words (S0252, S0255, S0269 in `features/activity/rows.ts`; moved here in S0280 so the
// Undo preview of `features/changes` names who made the change it undoes the same way), pure (INV-12). A party is the
// window, the built-in assistant or an agent with the name it claimed (`changes.list`'s and `changes.get`'s `Party`,
// read here by its two fields only: this layer reaches no API type).
import { withAgentWords } from './agentMark'

/** A party as a change record names it (`Party`'s `kind` and `client`). */
export interface ChangePartyFacts {
  readonly kind: 'window' | 'agent' | 'assistant'
  readonly client: string | null
}

/** The names of the two fixed parties, Finzytrack's own words: never taken from a name an agent gave. */
export const YOU = 'You'
export const ASSISTANT = 'AI Assistant'
const AN_AGENT = 'An agent'
const PRINTABLE = /[^\x20-\x7e]/g

/** The words a claimed name is drawn with: as given, except that a character the server never sends (it takes 1 to 100
 * printable ASCII characters, `claimed_client`) is drawn as U+FFFD, so no direction mark turns the words around or
 * moves the agent mark. Nothing else is folded or added: the agent mark tells a claimed name apart (S0269, BL-0444,
 * which replaced S0255's list of look-alikes). */
export function claimedName(name: string): string {
  return name.replace(PRINTABLE, '\ufffd')
}

/** One party as drawn: its words, and the agent mark after them (`named`: the icon and its words "(agent)";
 * `nameless`: the icon alone, after "An agent"; null: the window or the assistant, which never carry it). */
export interface PartyView {
  readonly text: string
  readonly agent: 'named' | 'nameless' | null
}

/** Whether the party is an outside AI app over MCP (`kind: agent`; S1048, BL-1138): the one reading of that kind in
 * src. Its name is as claimed and its key makes its Undo chain; the window and the built-in assistant are never one.
 * The lint config refuses another comparison with 'agent' (eslint.config.js, `oneCallerKind`). */
export const isAiApp = (p: Pick<ChangePartyFacts, 'kind'>): boolean => p.kind === 'agent'

/** A party as the list draws it (S-U2 Part A "Words used on these screens"; S0269, the owner's pick on BL-0444): the
 * window is "You" (only `kind: window` is, never a claimed name); the built-in assistant "AI Assistant"; an agent the
 * name it gave (`claimedName`), or "An agent" when it gave none, followed by the agent mark. So a party without the
 * mark is the window or the assistant, whatever a name says, and the mark ends every name an agent gave. */
export function partyView(p: ChangePartyFacts): PartyView {
  if (p.kind === 'window') return { text: YOU, agent: null }
  if (p.kind === 'assistant') return { text: ASSISTANT, agent: null }
  const name = p.client
  return name === null || name === ''
    ? { text: AN_AGENT, agent: 'nameless' }
    : { text: claimedName(name), agent: 'named' }
}

/** A party's words as plain text (⌘C, a button's name, the band and the bell): the mark's words "(agent)" where the
 * icon is drawn; "An agent" already says it. */
export const plainParty = (v: PartyView): string => (v.agent === 'named' ? withAgentWords(v.text) : v.text)

/** A party in plain text (`partyView`, `plainParty`). */
export const partyName = (p: ChangePartyFacts): string => plainParty(partyView(p))
