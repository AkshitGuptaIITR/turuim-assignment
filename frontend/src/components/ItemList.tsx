import type { Item } from '../api/types'
import ErrorMessage from './ErrorMessage'
import ItemCard from './ItemCard'

type Props = {
  items: Item[] | null
  loadError: string | null
  onReload: () => void
  onRetry: (item: Item) => Promise<void>
}

export default function ItemList({ items, loadError, onReload, onRetry }: Props) {
  if (loadError) {
    return (
      <div className="space-y-3">
        <ErrorMessage message={loadError} />
        <button type="button" onClick={onReload} className="button-secondary">
          Try again
        </button>
      </div>
    )
  }
  if (items === null) return <p className="text-slate-600">Loading…</p>
  if (items.length === 0) return <p className="text-slate-600">Nothing saved yet. Add a note or a web page above.</p>
  return (
    <ul className="space-y-3">
      {items.map((item) => (
        <ItemCard key={item.id} item={item} onRetry={onRetry} />
      ))}
    </ul>
  )
}
