// The neighbour rule (A-transactions.md Part B, B.1.5; the orchestrator's decision Q2, B.1.16; S0224): where the
// table's active position goes when new data arrives. Pure (INV-12): the table applies it and moves focus.
// - the active id, while the new data still has it (wherever it moved: a sort, a new page);
// - else the page's remapped id (`remapFocus`, a save that rewrote the id), when the new data has it;
// - else the block now at the active block's old index (the row that took its place);
// - else the last block (the active one was at or past the new end);
// - else none (nothing left, nothing was active, or the active id was not in the old data either).

/**
 * The id the active position takes after the blocks change from `before` to `after` (both in display order).
 * `remapped` is the page's answer for the active id, or null.
 */
export function restoreTarget(
  before: readonly string[],
  after: readonly string[],
  activeId: string | null,
  remapped: string | null,
): string | null {
  if (activeId === null || after.length === 0) return null
  const present = new Set(after)
  if (present.has(activeId)) return activeId
  if (remapped !== null && present.has(remapped)) return remapped
  const index = before.indexOf(activeId)
  if (index < 0) return null
  return after[Math.min(index, after.length - 1)] ?? null
}
