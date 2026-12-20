import type { Item } from '../api/types'

/**
 * Adds and updates items, newest first. Responses and live updates can arrive in any order,
 * so for each item the version that changed last wins.
 */
export function mergeItems(current: Item[], incoming: Item[]): Item[] {
  const byId = new Map(current.map((item) => [item.id, item]))
  for (const item of incoming) {
    const existing = byId.get(item.id)
    // Times in the API all have the same length, so they can be compared as text.
    if (!existing || existing.updated_at < item.updated_at) byId.set(item.id, item)
  }
  return [...byId.values()].sort((a, b) => b.id - a.id)
}
