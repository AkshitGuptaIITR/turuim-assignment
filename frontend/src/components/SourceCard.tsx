import { useState } from 'react'
import type { Source } from '../api/types'
import type { OpenedItem } from './ItemDialog'

const LONG_SNIPPET = 300

type Props = { id: string; source: Source; onOpen: (item: OpenedItem) => void }

export default function SourceCard({ id, source, onOpen }: Props) {
  const [expanded, setExpanded] = useState(false)
  const isLong = source.snippet.length > LONG_SNIPPET
  const snippet = isLong && !expanded ? source.snippet.slice(0, LONG_SNIPPET).trimEnd() + '…' : source.snippet
  const name = source.title ?? source.url

  return (
    <li id={id} className="space-y-1 rounded bg-slate-100 p-3 text-sm target:outline-2 target:outline-blue-700">
      <p className="font-medium wrap-anywhere">
        [{source.number}]{' '}
        {source.url ? (
          <a href={source.url} target="_blank" rel="noreferrer" className="link">
            {name}
          </a>
        ) : (
          name
        )}
      </p>
      <blockquote className="whitespace-pre-line wrap-anywhere text-slate-700">{snippet}</blockquote>
      <div className="flex gap-4">
        {isLong && (
          <button type="button" aria-expanded={expanded} onClick={() => setExpanded(!expanded)} className="link">
            {expanded ? 'Show less' : 'Show more'}
          </button>
        )}
        <button
          type="button"
          onClick={() => onOpen({ id: source.item_id, snippet: source.snippet })}
          className="link"
        >
          Show in full text
        </button>
      </div>
    </li>
  )
}
