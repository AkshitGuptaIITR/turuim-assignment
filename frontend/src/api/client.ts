import type { Item, ItemDetail, Message, NewItem } from './types'

const UNREACHABLE = "Can't reach the server. Check that it's running, then try again."

async function request<T>(path: string, body?: object): Promise<T> {
  let response: Response
  let data
  try {
    response = await fetch(
      path,
      body && { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) },
    )
    data = await response.json()
  } catch {
    // When the backend is stopped, Vite still answers, but with an empty body instead of JSON.
    throw new Error(UNREACHABLE)
  }
  if (!response.ok) throw new Error(data.error?.message ?? UNREACHABLE)
  return data
}

export async function listItems(): Promise<Item[]> {
  return (await request<{ items: Item[] }>('/items')).items
}

export function getItem(id: number): Promise<ItemDetail> {
  return request(`/items/${id}`)
}

export function saveItem(item: NewItem): Promise<Item> {
  return request('/ingest', item)
}

export function askQuestion(question: string): Promise<Message> {
  return request('/query', { question })
}

/** Every error thrown above has a message that is safe to show. */
export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}
