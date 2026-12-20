import ErrorMessage from './ErrorMessage'

export default function LoadError({ message, onReload }: { message: string; onReload: () => void }) {
  return (
    <div className="space-y-3">
      <ErrorMessage message={message} />
      <button type="button" onClick={onReload} className="button-secondary">
        Try again
      </button>
    </div>
  )
}
