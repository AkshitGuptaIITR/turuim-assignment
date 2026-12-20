import { useState } from 'react'
import { askQuestion } from '../api/client'
import type { Message } from '../api/types'

export function useChat() {
  const [messages, setMessages] = useState<Message[]>([])

  /** Throws if the question fails, so that the question box can show why. */
  async function ask(question: string) {
    const message = await askQuestion(question)
    setMessages((current) => [...current, message])
  }

  return { messages, ask }
}
