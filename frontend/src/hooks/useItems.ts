import { useCallback, useEffect, useState } from 'react'
import { errorMessage, getItem, listItems, saveItem } from '../api/client'
import type { Item, NewItem } from '../api/types'

export function useItems() {
  const [items, setItems] = useState<Item[] | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)

  const load = useCallback(async () => {
    setLoadError(null)
    try {
      setItems(await listItems())
    } catch (error) {
      setLoadError(errorMessage(error))
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  /** Throws if the item can't be saved, so that the form can show why. */
  async function save(newItem: NewItem) {
    const saved = await saveItem(newItem)
    if (items === null) await load()
    else setItems((current) => mergeItem(current ?? [], saved))
  }

  /** Sends the same content again. The server recognises it and reuses the item. */
  async function retry(item: Item) {
    if (item.type === 'url') return save({ type: 'url', url: item.url ?? '' })
    // The list only has the start of a note.
    const { content } = await getItem(item.id)
    return save({ type: 'note', content: content ?? '' })
  }

  return { items, loadError, load, save, retry }
}

/** Adds an item at the top, or replaces its older version. */
function mergeItem(items: Item[], changed: Item): Item[] {
  const existing = items.find((item) => item.id === changed.id)
  if (!existing) return [changed, ...items]
  if (existing.updated_at >= changed.updated_at) return items
  return items.map((item) => (item.id === changed.id ? changed : item))
}
