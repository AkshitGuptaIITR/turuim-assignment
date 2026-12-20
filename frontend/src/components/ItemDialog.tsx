import { useEffect, useRef, useState } from 'react'
import { errorMessage, getItem } from '../api/client'
import type { ItemDetail } from '../api/types'
import ErrorMessage from './ErrorMessage'

/** `snippet` is the cited part, when the item is opened from an answer. */
export type OpenedItem = { id: number; snippet?: string }

type Props = { opened: OpenedItem; onClose: () => void }

export default function ItemDialog({ opened, onClose }: Props) {
  const dialog = useRef<HTMLDialogElement>(null)
  const citedPart = useRef<HTMLElement>(null)
  const [item, setItem] = useState<ItemDetail | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    // The browser keeps the focus inside, closes it with Escape, and returns the focus afterwards.
    // No close() on unmount: its close event would unmount the dialog right after React's development double-run.
    dialog.current?.showModal()
  }, [])

  useEffect(() => {
    getItem(opened.id).then(setItem, (error) => setError(errorMessage(error)))
  }, [opened.id])

  useEffect(() => {
    citedPart.current?.scrollIntoView({ block: 'center' })
  }, [item])

  const content = item?.content ?? ''
  const start = opened.snippet ? content.indexOf(opened.snippet) : -1
  const end = start + (opened.snippet?.length ?? 0)

  return (
    <dialog
      ref={dialog}
      onClose={onClose}
      aria-labelledby="dialog-heading"
      className="m-auto max-h-[85dvh] w-full max-w-3xl flex-col rounded bg-white p-0 backdrop:bg-slate-900/50 open:flex"
    >
      <div className="flex items-start justify-between gap-3 border-b border-slate-200 p-4">
        <h2 id="dialog-heading" className="heading min-w-0 wrap-anywhere">
          {item ? (item.title ?? item.url) : 'Saved text'}
        </h2>
        <button type="button" onClick={() => dialog.current?.close()} className="button-secondary shrink-0">
          Close
        </button>
      </div>
      {/* Focusable, so that the arrow keys can scroll it. */}
      <div tabIndex={0} role="region" aria-label="Full text" className="overflow-y-auto p-4">
        <ErrorMessage message={error} />
        {!item && !error && <p className="text-slate-600">Loading…</p>}
        <p className="whitespace-pre-wrap wrap-anywhere">
          {start < 0 ? (
            content
          ) : (
            <>
              {content.slice(0, start)}
              <mark ref={citedPart} className="bg-amber-200">
                {content.slice(start, end)}
              </mark>
              {content.slice(end)}
            </>
          )}
        </p>
      </div>
    </dialog>
  )
}
