import { useState } from 'react'
import type { Source } from '../api/types'

const LONG_SNIPPET = 300

export default function SourceCard({ id, source }: { id: string; source: Source }) {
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
      {isLong && (
        <button type="button" aria-expanded={expanded} onClick={() => setExpanded(!expanded)} className="link">
          {expanded ? 'Show less' : 'Show more'}
        </button>
      )}
    </li>
  )
}
