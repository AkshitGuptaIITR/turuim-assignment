import { askQuestion, clearMessages, listMessages } from '../api/client'
import type { Message } from '../api/types'
import { useLoadedList } from './useLoadedList'

export function useChat(loadOnMount = true) {
  const { list: messages, setList, loaded, loadError, load, add } = useLoadedList(
    listMessages,
    addMessages,
    loadOnMount,
  )

  /** Throws if the question fails, so that the question box can show why. */
  async function ask(question: string) {
    add([await askQuestion(question)])
  }

  async function clear() {
    await clearMessages()
    setList([])
  }

  return { messages, loaded, loadError, load, ask, clear }
}

/** Oldest first. Messages never change, so a repeated one simply replaces itself. */
function addMessages(current: Message[], incoming: Message[]): Message[] {
  const byId = new Map([...current, ...incoming].map((message) => [message.id, message]))
  return [...byId.values()].sort((a, b) => a.id - b.id)
}
