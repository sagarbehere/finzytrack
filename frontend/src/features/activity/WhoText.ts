// Who made a change, drawn (S0269, BL-0444; S-U2 Part A "Words used on these screens"): the proposer, then ", saved by"
// the applier when another party saved it, each agent's name followed at once by the agent mark (`AgentMark`). Names
// are text nodes (INV-09). The element's text is `whoText`'s plain text, so a screen reader and a copy read the same
// words. A render function, so no template white space ever comes between a name and its mark.
import { h, type FunctionalComponent, type VNode } from 'vue'

import AgentMark from '../../components/app/AgentMark.vue'
import { SAVED_BY, type PartyView } from './rows'

const party = (v: PartyView): (VNode | string)[] =>
  v.agent === null ? [v.text] : [v.text, h(AgentMark, { spoken: v.agent === 'named' })]

export const WhoText: FunctionalComponent<{ proposer: PartyView; applier: PartyView | null }> = (props) =>
  h('span', [...party(props.proposer), ...(props.applier === null ? [] : [SAVED_BY, ...party(props.applier)])])
WhoText.props = ['proposer', 'applier']
