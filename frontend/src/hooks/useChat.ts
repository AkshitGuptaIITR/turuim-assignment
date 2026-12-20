import { useCallback, useEffect, useState } from 'react'
import { askQuestion, clearMessages, errorMessage, listMessages } from '../api/client'
import type { Message } from '../api/types'

export function useChat() {
  const [messages, setMessages] = useState<Message[]>([])
  const [loaded, setLoaded] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)

  const load = useCallback(async () => {
    try {
      const response = await listMessages()
      setMessages((current) => addMessages(current, response))
      setLoaded(true)
      setLoadError(null)
    } catch (error) {
      setLoadError(errorMessage(error))
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  /** Throws if the question fails, so that the question box can show why. */
  async function ask(question: string) {
    const message = await askQuestion(question)
    setMessages((current) => addMessages(current, [message]))
  }

  async function clear() {
    await clearMessages()
    setMessages([])
  }

  return { messages, loaded, loadError, load, ask, clear }
}

/** Oldest first. A question can be answered while the history is still loading, so neither replaces the other. */
function addMessages(current: Message[], incoming: Message[]): Message[] {
  const byId = new Map([...current, ...incoming].map((message) => [message.id, message]))
  return [...byId.values()].sort((a, b) => a.id - b.id)
}
