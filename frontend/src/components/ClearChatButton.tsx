import { useSubmit } from '../hooks/useSubmit'
import ErrorMessage from './ErrorMessage'

export default function ClearChatButton({ onClear }: { onClear: () => Promise<void> }) {
  const { pending, error, submit } = useSubmit()

  function handleClick() {
    if (window.confirm('Clear all questions and answers? Your saved items will stay.')) void submit(onClear)
  }

  return (
    <div className="space-y-2">
      <button type="button" aria-disabled={pending} onClick={handleClick} className="button-secondary">
        Clear chat
      </button>
      <ErrorMessage message={error} />
    </div>
  )
}
