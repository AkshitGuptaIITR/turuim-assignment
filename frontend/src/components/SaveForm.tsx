import { useState, type FormEvent } from 'react'
import type { NewItem } from '../api/types'
import { useSubmit } from '../hooks/useSubmit'
import ErrorMessage from './ErrorMessage'

type Props = { onSave: (item: NewItem) => Promise<void> }

export default function SaveForm({ onSave }: Props) {
  const [type, setType] = useState<NewItem['type']>('note')
  // Kept apart, so switching between them loses nothing.
  const [note, setNote] = useState('')
  const [url, setUrl] = useState('')
  const [saved, setSaved] = useState(false)
  const { pending, error, submit, clearError } = useSubmit()

  function change(update: () => void) {
    update()
    clearError()
    setSaved(false)
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault()
    setSaved(false)
    void submit(async () => {
      if (type === 'note') {
        await onSave({ type, content: note })
        setNote('')
      } else {
        await onSave({ type, url })
        setUrl('')
      }
      setSaved(true)
    })
  }

  const field = {
    id: 'content',
    className: 'input',
    readOnly: pending, // Unlike `disabled`, this keeps the keyboard focus.
    'aria-invalid': error !== null,
    'aria-describedby': error ? 'save-error' : undefined,
  }

  return (
    <form onSubmit={handleSubmit} noValidate className="space-y-3">
      <fieldset disabled={pending} className="flex gap-4">
        <legend className="sr-only">What do you want to save?</legend>
        {(['note', 'url'] as const).map((option) => (
          <label key={option} className="flex items-center gap-2">
            <input type="radio" name="type" checked={type === option} onChange={() => change(() => setType(option))} />
            {option === 'note' ? 'Note' : 'Web page'}
          </label>
        ))}
      </fieldset>
      <label htmlFor="content" className="label">
        {type === 'note' ? 'Your note' : 'Web address'}
      </label>
      {type === 'note' ? (
        <textarea {...field} rows={4} value={note} onChange={(event) => change(() => setNote(event.target.value))} />
      ) : (
        <input
          {...field}
          type="url"
          placeholder="https://example.com/article"
          value={url}
          onChange={(event) => change(() => setUrl(event.target.value))}
        />
      )}
      <ErrorMessage id="save-error" message={error} />
      <div className="flex items-center gap-3">
        <button type="submit" aria-disabled={pending} className="button">
          {pending ? 'Saving…' : 'Save'}
        </button>
        <p role="status" className="text-sm text-slate-600">
          {saved && 'Saved. You can ask about it once it’s ready.'}
        </p>
      </div>
    </form>
  )
}
