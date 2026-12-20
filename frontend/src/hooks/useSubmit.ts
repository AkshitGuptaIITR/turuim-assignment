import { useState } from 'react'
import { errorMessage } from '../api/client'

/** Runs one action at a time, and keeps track of whether it's running or why it failed. */
export function useSubmit() {
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function submit(action: () => Promise<void>) {
    if (pending) return
    setPending(true)
    setError(null)
    try {
      await action()
    } catch (error) {
      setError(errorMessage(error))
    } finally {
      setPending(false)
    }
  }

  return { pending, error, submit, clearError: () => setError(null) }
}
