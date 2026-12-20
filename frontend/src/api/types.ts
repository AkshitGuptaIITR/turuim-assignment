// Matches API.md. Update both together.

export type Item = {
  id: number
  type: 'note' | 'url'
  status: 'processing' | 'ready' | 'failed'
  title: string | null
  url: string | null
  preview: string | null
  error: { code: string; message: string } | null
  created_at: string
  updated_at: string
}

export type ItemDetail = Item & { content: string | null }

export type NewItem = { type: 'note'; content: string } | { type: 'url'; url: string }

export type Source = {
  number: number
  item_id: number
  type: Item['type']
  title: string | null
  url: string | null
  snippet: string
  score: number
}

export type Message = {
  id: number
  question: string
  answered: boolean
  answer: string
  sources: Source[]
  created_at: string
}
