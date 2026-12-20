import type { Item } from '../api/types'
import { useSubmit } from '../hooks/useSubmit'
import ErrorMessage from './ErrorMessage'
import type { OpenedItem } from './ItemDialog'

const STATUS = {
  processing: { label: 'Processing…', style: 'bg-amber-100 text-amber-900' },
  ready: { label: 'Ready', style: 'bg-green-100 text-green-900' },
  failed: { label: 'Failed', style: 'bg-red-100 text-red-900' },
}

type Props = { item: Item; onRetry: (item: Item) => Promise<void>; onOpen: (item: OpenedItem) => void }

export default function ItemCard({ item, onRetry, onOpen }: Props) {
  const { pending, error, submit } = useSubmit()
  const { label, style } = STATUS[item.status]
  const name = item.title ?? item.url
  const link = item.url && (
    <a href={item.url} target="_blank" rel="noreferrer" className="link block truncate">
      {item.url}
    </a>
  )
  // Saved text usually starts with its own title.
  const repeatsTitle = item.title && item.preview?.startsWith(item.title)
  const preview = repeatsTitle ? item.preview?.slice(item.title?.length).trim() : item.preview

  return (
    <li className="space-y-2 rounded border border-slate-200 bg-white p-4">
      <div className="flex items-start justify-between gap-3">
        <h3 className="min-w-0 font-medium wrap-anywhere">{item.title ?? link}</h3>
        <span className={`shrink-0 rounded px-2 py-0.5 text-sm ${style}`}>{label}</span>
      </div>
      <p className="text-sm text-slate-600">
        {item.type === 'note' ? 'Note' : 'Web page'} · {new Date(item.created_at).toLocaleString()}
      </p>
      {item.title && link && <p className="text-sm">{link}</p>}
      {preview && <p className="line-clamp-3 text-sm wrap-anywhere text-slate-700">{preview}</p>}
      {item.preview && (
        <button
          type="button"
          aria-label={`Read full text of ${name}`}
          onClick={() => onOpen({ id: item.id })}
          className="link text-sm"
        >
          Read full text
        </button>
      )}
      {item.error && (
        <div className="space-y-2">
          <p className="text-sm text-red-700">{item.error.message}</p>
          <button
            type="button"
            aria-disabled={pending}
            aria-label={`Retry ${name}`}
            onClick={() => void submit(() => onRetry(item))}
            className="button-secondary"
          >
            {pending ? 'Retrying…' : 'Retry'}
          </button>
          <ErrorMessage message={error} />
        </div>
      )}
    </li>
  )
}
