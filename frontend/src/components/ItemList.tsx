import type { Item } from '../api/types'
import ItemCard from './ItemCard'
import type { OpenedItem } from './ItemDialog'
import LoadError from './LoadError'

type Props = {
  items: Item[] | null
  loadError: string | null
  onReload: () => void
  onRetry: (item: Item) => Promise<void>
  onOpen: (item: OpenedItem) => void
}

export default function ItemList({ items, loadError, onReload, onRetry, onOpen }: Props) {
  return (
    <>
      {loadError && <LoadError message={loadError} onReload={onReload} />}
      {items === null && !loadError && <p className="text-slate-600">Loading…</p>}
      {items?.length === 0 && <p className="text-slate-600">Nothing saved yet. Add a note or a web page above.</p>}
      <ul className="space-y-3">
        {items?.map((item) => (
          <ItemCard key={item.id} item={item} onRetry={onRetry} onOpen={onOpen} />
        ))}
      </ul>
    </>
  )
}
