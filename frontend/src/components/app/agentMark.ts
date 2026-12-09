// The agent mark's words (S0269, BL-0444; owner, 2026-12-07: "Agent icon on every agent (Recommended)"): what a screen
// reader hears where `AgentMark` draws its icon, and what a place that holds only text (⌘C, a button's name, a notice)
// writes after an agent's name in its stead. A claimed name is free ASCII, so it can hold these words too; only the
// icon cannot be written by a name.
export const AGENT_WORDS = ' (agent)'

/** `name` as plain text, followed by the mark's words. */
export const withAgentWords = (name: string): string => `${name}${AGENT_WORDS}`
