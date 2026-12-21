import { useCallback } from 'react'
import { getItem, listItems, saveItem } from '../api/client'
import type { Item, NewItem } from '../api/types'
import { mergeItems } from './mergeItems'
import { useLoadedList } from './useLoadedList'

export function useItems(loadOnMount = true) {
  const { list: items, loaded, loadError, load, add } = useLoadedList(listItems, mergeItems, loadOnMount)
  const update = useCallback((item: Item) => add([item]), [add])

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
