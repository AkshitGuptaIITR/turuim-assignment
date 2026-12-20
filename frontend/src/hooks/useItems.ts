import { useCallback, useEffect, useState } from 'react'
import { errorMessage, getItem, listItems, saveItem } from '../api/client'
import type { Item, NewItem } from '../api/types'
import { mergeItems } from './mergeItems'

export function useItems() {
  const [items, setItems] = useState<Item[]>([])
  const [loaded, setLoaded] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)

  const load = useCallback(async () => {
    try {
      const response = await listItems()
      setItems((current) => mergeItems(current, response))
      setLoaded(true)
      setLoadError(null)
    } catch (error) {
      setLoadError(errorMessage(error))
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  const update = useCallback((item: Item) => setItems((current) => mergeItems(current, [item])), [])

  /** Throws if the item can't be saved, so that the form can show why. */
  async function save(newItem: NewItem) {
    update(await saveItem(newItem))
  }

  /** Sends the same content again. The server recognises it and reuses the item. */
  async function retry(item: Item) {
    if (item.type === 'url') return save({ type: 'url', url: item.url ?? '' })
    // The list only has the start of a note.
    const { content } = await getItem(item.id)
    return save({ type: 'note', content: content ?? '' })
  }

  // `null` until the first response, because an empty list means that nothing is saved.
  return { items: loaded ? items : null, loadError, load, update, save, retry }
}
