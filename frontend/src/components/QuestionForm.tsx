import { useState, type FormEvent } from 'react'
import { useSubmit } from '../hooks/useSubmit'
import ErrorMessage from './ErrorMessage'

type Props = { onAsk: (question: string) => Promise<void> }

export default function QuestionForm({ onAsk }: Props) {
  const [question, setQuestion] = useState('')
  const [answered, setAnswered] = useState(false)
  const { pending, error, submit, clearError } = useSubmit()

  function handleSubmit(event: FormEvent) {
    event.preventDefault()
    setAnswered(false)
    void submit(async () => {
      await onAsk(question)
      setQuestion('')
      setAnswered(true)
    })
  }

  return (
    <form onSubmit={handleSubmit} className="space-y-3">
      <label htmlFor="question" className="label">
        Your question
      </label>
      <div className="flex gap-2">
        <input
          id="question"
          className="input"
          value={question}
          onChange={(event) => {
            setQuestion(event.target.value)
            clearError()
          }}
          readOnly={pending} // Unlike `disabled`, this keeps the keyboard focus.
          aria-invalid={error !== null}
          aria-describedby={error ? 'question-error' : undefined}
        />
        <button type="submit" aria-disabled={pending} className="button">
          Ask
        </button>
      </div>
      <ErrorMessage id="question-error" message={error} />
      <p role="status" className="text-slate-600">
        {pending && 'Searching your saved content…'}
        {answered && <span className="sr-only">The answer is below.</span>}
      </p>
    </form>
  )
}
